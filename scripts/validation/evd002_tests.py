import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location('evd002_verify', Path(__file__).with_name('evd002_verify.py'))
verify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify)


class ReportTests(unittest.TestCase):
    def test_omitted_and_failed_checks_are_not_complete(self):
        good = {name: {'status': 'PASS'} for name in verify.SUITES}
        self.assertTrue(verify.aggregate(good, True, True)['complete'])
        for key in good:
            omitted = dict(good)
            del omitted[key]
            result = verify.aggregate(omitted, True, True)
            self.assertEqual(result['checks'][key]['status'], 'NOT_RUN')
            self.assertFalse(result['complete'])
            failed = dict(good, **{key: {'status': 'FAIL'}})
            self.assertFalse(verify.aggregate(failed, True, True)['complete'])
        self.assertFalse(verify.aggregate(good, False, True)['complete'])
        self.assertFalse(verify.aggregate(good, True, False)['complete'])
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_process_start_and_nonzero_are_observed(self):
        missing = verify.run(['evd002-definitely-not-an-executable'], {})
        self.assertIsNone(missing['exit'])
        self.assertTrue(missing['stderr'])
        import sys
        failed = verify.run([sys.executable, '-c', 'import sys; sys.exit(7)'], {})
        self.assertEqual(failed['exit'], 7)

    def test_real_timeout_retains_output_and_cleans_owned_child(self):
        import os
        import sys
        result = verify.run([sys.executable, '-u', '-c',
                             "import time; print('started', flush=True); time.sleep(30)"],
                            dict(os.environ), timeout=0.5)
        self.assertTrue(result['timed_out'])
        self.assertIn('started', result['stdout'])
        self.assertIsNone(result['exit'])
        self.assertIsNotNone(result['observed_exit'])
        self.assertIsNotNone(result['cleanup'])

    def test_real_hung_build_produces_partial_report(self):
        import os
        import sys
        from types import SimpleNamespace
        real_run = verify.run

        def inject(argv, env, **kwargs):
            if 'test' in argv and '--no-run' in argv:
                return real_run([sys.executable, '-u', '-c',
                                 "import time; print('hung-build', flush=True); time.sleep(30)"],
                                env, timeout=0.5)
            return real_run(argv, env, **kwargs)

        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / 'home'
            home.mkdir()
            args = SimpleNamespace(target_root=tmp, report=str(Path(tmp) / 'report.json'),
                                   profile='debug', omit=None)
            with mock.patch.dict(os.environ, {'CARGO_HOME': str(home)}), mock.patch.object(verify, 'run', side_effect=inject):
                self.assertEqual(verify.execute(args), 1)
            report = json.loads(Path(args.report).read_text())
            self.assertFalse(report['result']['complete'])
            self.assertTrue(report['receipts'][0]['timed_out'])
            self.assertIn('hung-build', report['receipts'][0]['stdout'])
            self.assertEqual(report['result']['checks']['legacy']['status'], 'NOT_RUN')

    def test_configuration_presence_and_override_are_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'root'
            root.mkdir()
            home = Path(tmp) / 'cargo-home'
            home.mkdir()
            env = {'CARGO_HOME': str(home)}
            with mock.patch.object(verify, 'ROOT', root):
                before = verify.config_snapshot(env)
                config = home / 'config.toml'
                config.write_text('[build]\ntarget = "fake"\n')
                after = verify.config_snapshot(env)
                self.assertNotEqual(before, after)
                self.assertIn('RUSTC_WRAPPER', verify.config_snapshot(
                    dict(env, RUSTC_WRAPPER='wrapper'))['unsupported_environment_names'])

    def test_report_destination_is_never_overwritten(self):
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / 'existing.json'
            report.write_bytes(b'preserve me')
            argv = ['runner', '--report', str(report), '--target-root', tmp]
            with mock.patch.object(sys, 'argv', argv):
                self.assertEqual(verify.main(), 1)
            self.assertEqual(report.read_bytes(), b'preserve me')

    def test_cargo_running_line_removes_environment_assignments(self):
        import os
        compiler = r'C:\toolchain\rustc.exe' if os.name == 'nt' else '/toolchain/rustc'
        line = (f'Running `set SECRET=hidden&& {compiler} --target host`' if os.name == 'nt'
                else f'Running `SECRET=hidden {compiler} --target host`')
        clean, matched = verify.sanitize_cargo_line(line, compiler)
        self.assertTrue(matched)
        self.assertNotIn('hidden', clean)
        self.assertIn('--target host', clean)
        clean, matched = verify.sanitize_cargo_line('Running `SECRET=hidden other`', compiler)
        self.assertFalse(matched)
        self.assertNotIn('hidden', clean)

    def test_integrity_detects_mutations_in_temporary_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / verify.BASELINE
            baseline.parent.mkdir(parents=True)
            registry = []
            for i in range(6):
                path = f"item{i}/legacy_provenance.json"
                (root / f'item{i}').mkdir()
                data = f"fixture{i}".encode()
                (root / path).write_bytes(data)
                registry.append({'path': path, 'sha256': verify.digest(data)})
            baseline.write_text(json.dumps({'fixture_registry': registry}))
            threshold = root / verify.THRESHOLDS
            threshold.parent.mkdir(parents=True)
            threshold.write_bytes(b'threshold')
            with mock.patch.object(verify, 'ROOT', root), mock.patch.object(verify, 'THRESHOLD_SHA256', verify.digest(b'threshold')), mock.patch.object(verify, 'BASELINE_SHA256', verify.digest(baseline.read_bytes())):
                artifacts, pin = verify.integrity()
                self.assertTrue(all(x['status'] == 'PASS' for x in artifacts))
                self.assertEqual(pin['status'], 'PASS')
                (root / 'item0/legacy_provenance.json').write_bytes(b'mutated')
                self.assertTrue(any(x['status'] == 'FAIL' for x in verify.integrity()[0]))
                threshold.write_bytes(b'mutated')
                self.assertEqual(verify.integrity()[1]['status'], 'FAIL')

    def test_git_overrides_fail_before_any_git_probe_without_values(self):
        names = ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE',
                 'GIT_OBJECT_DIRECTORY', 'GIT_ALTERNATE_OBJECT_DIRECTORIES',
                 'GIT_NAMESPACE', 'GIT_CEILING_DIRECTORIES', 'GIT_DISCOVERY_ACROSS_FILESYSTEM',
                 'GIT_CONFIG', 'GIT_CONFIG_COUNT', 'GIT_CONFIG_KEY_0', 'GIT_CONFIG_VALUE_0',
                 'GIT_CONFIG_PARAMETERS', 'GIT_CONFIG_GLOBAL', 'GIT_CONFIG_SYSTEM',
                 'GIT_CONFIG_NOSYSTEM', 'GIT_OPTIONAL_LOCKS', 'GIT_FUTURE_SELECTOR')
        for name in names:
            with self.subTest(name=name), mock.patch.object(verify, 'run') as probe:
                identity = verify.source_identity({name: 'secret-control-value'})
                self.assertTrue(identity['errors'])
                self.assertEqual(identity['unsupported_git_environment_names'], [name])
                self.assertNotIn('secret-control-value', json.dumps(identity))
                probe.assert_not_called()

    def test_ordinary_linked_worktree_provenance(self):
        import os
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith('GIT_')}
        identity = verify.source_identity(env)
        self.assertFalse(identity['errors'], identity['errors'])
        self.assertEqual(Path(identity['git_metadata']['worktree']), verify.ROOT)
        self.assertTrue(identity['revision'])

    def test_missing_revision_is_explicit(self):
        with mock.patch.object(verify, 'run', return_value={'exit': 1, 'stdout': '', 'stderr': 'unavailable'}):
            identity = verify.source_identity({})
        self.assertIsNone(identity['revision'])
        self.assertTrue(identity['errors'])


    def test_lying_revision_and_source_drift(self):
        env = dict(__import__('os').environ, MAMUT_GIT_SHA='0' * 40)
        identity = verify.source_identity(env)
        self.assertIn('MAMUT_GIT_SHA conflicts with observed revision', identity['errors'])
        good = {name: {'status': 'PASS'} for name in verify.SUITES}
        self.assertFalse(verify.aggregate(good, identity == dict(identity, revision='different'), True)['complete'])

    def test_build_exception_writes_incomplete_report(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(target_root=tmp, report=str(Path(tmp) / 'report.json'), profile='debug', omit=None)
            with mock.patch.object(verify, 'integrity', side_effect=RuntimeError('injected')):
                self.assertEqual(verify.execute(args), 1)
            report = json.loads(Path(args.report).read_text())
            self.assertFalse(report['result']['complete'])
            self.assertEqual(report['result']['checks']['legacy']['status'], 'NOT_RUN')
            self.assertIn('injected', report['errors'][0])

if __name__ == '__main__':
    unittest.main()
