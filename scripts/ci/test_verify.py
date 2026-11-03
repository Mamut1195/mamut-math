import copy
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location('ci001', Path(__file__).with_name('verify.py'))
ci = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci)


def metadata():
    packages = []
    for name in ('mamut-math-core', 'mamut-nsga3'):
        deps = [] if name == 'mamut-math-core' else [{'name': 'mamut-math-core', 'source': None, 'optional': False, 'kind': None, 'target': None}]
        packages.append({'id': name, 'name': name, 'source': None, 'version': '0.1.0', 'rust_version': ci.MSRV, 'license': 'MIT', 'features': {}, 'dependencies': deps})
    return {'packages': packages, 'workspace_members': [p['id'] for p in packages]}


def synthetic_evd():
    """Helper input only: real seven reference records, synthetic executions.

    The pinned LF threshold identity models a blob-preserving checkout. This
    does not claim that the current threshold checkout or any EVD run passed.
    """
    artifacts, _ = ci.EVD.integrity()
    source = {'revision': 'a' * 40, 'files': {item['path']: item['observed_raw_digest'] for item in artifacts}, 'errors': []}
    source['files'][ci.EVD.THRESHOLDS] = ci.EVD.THRESHOLD_SHA256
    outcomes = {name: {'status': 'PASS', 'selected_tests': ci.EVD.EXPECTED_TESTS[name], 'list': {'exit': 0}, 'execution': {'exit': 0}} for name in ci.EVD.SUITES}
    envelope = {'schema_version': 'MAMUT-EVD002/1', 'errors': [], 'identity_ok': True, 'integrity_ok': True,
                'source_before': source, 'source_after_build': source, 'source_after': source,
                'outcomes': outcomes, 'result': {'complete': True, 'status': 'PASS', 'required_policy': list(outcomes), 'checks': outcomes},
                'receipts': [{'exit': 0}], 'artifacts': artifacts,
                'threshold': {'status': 'PASS', 'path': ci.EVD.THRESHOLDS, 'observed_digest': ci.EVD.THRESHOLD_SHA256, 'expected_digest': ci.EVD.THRESHOLD_SHA256},
                'binaries': {name: {'sha256': 'c' * 64, 'sha256_after': 'c' * 64} for name, _ in ci.EVD.SUITES.values()}}
    return envelope, source


class Controls(unittest.TestCase):
    def test_real_failed_command_and_missing_executable_are_not_success(self):
        result = ci.EVD.run([sys.executable, '-c', 'import sys; sys.exit(9)'], dict(os.environ))
        self.assertEqual(result['exit'], 9)
        self.assertIsNone(ci.EVD.run(['ci001-no-such-executable'], dict(os.environ))['exit'])

    def test_graph_rejects_future_adoption_optional_deps_and_claimed_features(self):
        ci.graph_policy(metadata())
        for mutate in (
            lambda m: m['packages'][0]['dependencies'].append({'name': 'rand', 'optional': True}),
            lambda m: m['packages'][0]['features'].update(serde=[]),
            lambda m: m['packages'][1].update(rust_version='1.99.0'),
            lambda m: m['packages'].append({'name': 'faer'}),
        ):
            value = metadata()
            mutate(value)
            with self.assertRaises(ValueError):
                ci.graph_policy(value)

    def test_selection_allowlist_excludes_generators_and_extra_ignored_tests(self):
        self.assertEqual(ci.selection(ci.SLOW_TEST + ': test\n', True), [ci.SLOW_TEST])
        for listing in ('', 'regenerate_fixture: test\n', ci.SLOW_TEST + ': test\nextra: test\n'):
            with self.assertRaises(ValueError):
                ci.selection(listing, True)

    def test_unknown_environment_override_rejected_known_names_recorded(self):
        for key in ('GIT_DIR', 'GIT_CONFIG_COUNT', 'RUSTC', 'CARGO_BUILD_RUSTFLAGS', 'CC'):
            with mock.patch.dict(os.environ, {key: 'DO-NOT-RECORD'}, clear=True):
                with self.assertRaisesRegex(ValueError, key) as failure:
                    ci.environment('/cargo', Path('/target'))
                self.assertNotIn('DO-NOT-RECORD', str(failure.exception))
        with mock.patch.dict(os.environ, {'GIT_PAGER': 'value'}, clear=True):
            env, removed = ci.environment('/cargo', Path('/target'))
            self.assertEqual(removed, ['GIT_PAGER'])
            self.assertNotIn('GIT_PAGER', env)

    def test_evd_success_requires_all_actual_outcomes_and_provenance(self):
        envelope, source = synthetic_evd()
        self.assertEqual(len(envelope['artifacts']), 7)
        ci.evd_policy(envelope, source)
        for mutate in (
            lambda r: r['outcomes'].pop('components'),
            lambda r: r['result'].update(complete=False),
            lambda r: r['source_after'].update(revision='d' * 40),
            lambda r: r['outcomes']['legacy']['execution'].update(exit=4),
            lambda r: r['binaries'].clear(),
            lambda r: r['artifacts'][0].update(observed_raw_digest='e' * 64),
            lambda r: r['threshold'].update(observed_digest='e' * 64),
            lambda r: r.update(schema_version='VV001RegressionReport/2'),
            lambda r: r['outcomes']['slow_quality'].update(selected_tests=['regenerate_fixture']),
        ):
            candidate = copy.deepcopy(envelope)
            mutate(candidate)
            with self.assertRaises(ValueError):
                ci.evd_policy(candidate, source)

    def test_evd_each_reference_omission_duplicate_substitution_and_addition(self):
        envelope, source = synthetic_evd()
        for index, artifact in enumerate(envelope['artifacts']):
            for operation in ('omit', 'duplicate', 'substitute', 'add'):
                with self.subTest(path=artifact['path'], operation=operation):
                    candidate = copy.deepcopy(envelope)
                    items = candidate['artifacts']
                    if operation == 'omit':
                        items.pop(index)
                    elif operation == 'duplicate':
                        items[index] = copy.deepcopy(items[(index + 1) % len(items)])
                    elif operation == 'substitute':
                        items[index]['path'] = 'unregistered-reference.json'
                    else:
                        items.append(dict(artifact, path='unregistered-reference.json'))
                    with self.assertRaisesRegex(ValueError, 'reference inventory'):
                        ci.evd_policy(candidate, source)
        for invalid in (None, {}, [], [None] * 7):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ci.evd_policy(dict(envelope, artifacts=invalid), source)

    def test_evd_each_reference_expectation_policy_and_raw_source_binding(self):
        envelope, source = synthetic_evd()
        for index, artifact in enumerate(envelope['artifacts']):
            for changes in (
                {'expected_digest': 'e' * 64},
                {'computed_policy_digest': 'e' * 64},
                {'expected_digest': 'e' * 64, 'computed_policy_digest': 'e' * 64},
                {'policy': 'canonical-crlf-v1' if artifact['policy'] == 'raw-sha256' else 'raw-sha256'},
                {'policy': None}, {'observed_raw_digest': 'e' * 64},
                {'observed_raw_digest': envelope['artifacts'][(index + 1) % 7]['observed_raw_digest']},
                {'status': 'FAIL'},
            ):
                with self.subTest(path=artifact['path'], changes=changes):
                    candidate = copy.deepcopy(envelope)
                    candidate['artifacts'][index].update(changes)
                    with self.assertRaises(ValueError):
                        ci.evd_policy(candidate, source)
            for replacement in (None, 'not-a-digest'):
                with self.subTest(path=artifact['path'], source_digest=replacement):
                    candidate, identity = copy.deepcopy((envelope, source))
                    identity['files'][artifact['path']] = replacement
                    candidate['artifacts'][index]['observed_raw_digest'] = replacement
                    with self.assertRaises(ValueError):
                        ci.evd_policy(candidate, identity)

    def test_evd_baseline_must_bind_pinned_bytes_and_source_identity(self):
        envelope, source = synthetic_evd()
        for error in (FileNotFoundError('synthetic unavailable baseline'), PermissionError('synthetic unreadable baseline')):
            with mock.patch.object(Path, 'read_bytes', side_effect=error), self.assertRaisesRegex(ValueError, 'immutable baseline'):
                ci.evd_policy(envelope, source)
        with mock.patch.object(Path, 'read_bytes', return_value=b'{}'), self.assertRaisesRegex(ValueError, 'immutable baseline'):
            ci.evd_policy(envelope, source)
        candidate, identity = copy.deepcopy((envelope, source))
        identity['files'][ci.EVD.BASELINE] = 'e' * 64
        candidate['artifacts'][0].update(observed_raw_digest='e' * 64, expected_digest='e' * 64, computed_policy_digest='e' * 64)
        with self.assertRaisesRegex(ValueError, 'immutable baseline'):
            ci.evd_policy(candidate, identity)

    def test_evd_raw_and_canonical_digest_semantics(self):
        envelope, source = synthetic_evd()
        canonical = next(i for i, item in enumerate(envelope['artifacts']) if item['policy'] == 'canonical-crlf-v1')
        item = envelope['artifacts'][canonical]
        data = (ci.ROOT / item['path']).read_bytes()
        lf = data.replace(b'\r\n', b'\n')
        self.assertNotIn(b'\r', lf)
        self.assertNotEqual(ci.EVD.digest(lf), item['expected_digest'])
        self.assertEqual(ci.EVD.digest(lf.replace(b'\n', b'\r\n')), item['expected_digest'])
        candidate, identity = copy.deepcopy((envelope, source))
        identity['files'][item['path']] = ci.EVD.digest(lf)
        candidate['artifacts'][canonical]['observed_raw_digest'] = ci.EVD.digest(lf)
        # Synthetic LF checkout: raw identity differs from canonical policy.
        ci.evd_policy(candidate, identity)
        candidate['artifacts'].reverse()
        ci.evd_policy(candidate, identity)
        provenance = next(i for i, entry in enumerate(envelope['artifacts'])
                          if entry['path'].endswith('legacy_provenance.json'))
        candidate, identity = copy.deepcopy((envelope, source))
        path = candidate['artifacts'][provenance]['path']
        identity['files'][path] = 'e' * 64
        candidate['artifacts'][provenance]['observed_raw_digest'] = 'e' * 64
        # A raw reference cannot claim a distinct raw hash but a passing pin.
        with self.assertRaisesRegex(ValueError, 'fixture/source digest'):
            ci.evd_policy(candidate, identity)

    def test_evd_invalid_registry_is_rejected_without_changing_pin_or_fixtures(self):
        envelope, source = synthetic_evd()
        baseline = json.loads((ci.ROOT / ci.EVD.BASELINE).read_bytes())
        registry = baseline['fixture_registry']
        invalid = [None, {}, registry[:-1], registry + [registry[0]], [registry[0]] * 6,
                   [None] + registry[1:], [dict(registry[0], path=ci.EVD.BASELINE)] + registry[1:]]
        invalid += [[dict(registry[0], **change)] + registry[1:] for change in (
            {'path': '../escape'}, {'path': '/absolute'}, {'path': 'C:/escape'}, {'path': 'a\\b'},
            {'path': 'a//b'}, {'path': 'a/./b'}, {'path': None}, {'sha256': None}, {'sha256': 'x' * 64})]
        # Isolate parser validation after the immutable-byte check. The real
        # pin and bytes stay intact; only this synthetic JSON decoder is mocked.
        for value in invalid:
            with self.subTest(registry=value), mock.patch.object(ci.json, 'loads', return_value={'fixture_registry': value}):
                with self.assertRaisesRegex(ValueError, 'registry'):
                    ci.evd_policy(envelope, source)
        for value in ({}, None, [], {'fixture_registry': 'invalid'}):
            with self.subTest(decoded=value), mock.patch.object(ci.json, 'loads', return_value=value):
                with self.assertRaises(ValueError):
                    ci.evd_policy(envelope, source)

    def test_bundle_missing_report_artifact_command_and_digest_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = {'revision': 'a' * 40, 'files': {'source': 'b' * 64}, 'errors': [], 'dirty_status': ''}
            report = {'schema': 'MAMUT-CI001/1', 'lane': 'native', 'run_id': '123', 'run_attempt': '1',
                      'status': 'PASS', 'source_before': source, 'source_after': source, 'toolchain': ci.SUPPORTED,
                      'cargo_identity': {'sha256': 'c' * 64, 'version': {'exit': 0}},
                      'rustc_identity': {'sha256': 'd' * 64, 'version': {'exit': 0}},
                      'host': 'x86_64-pc-windows-msvc',
                      'checks': {name: {'status': 'PASS', 'receipt': {'exit': 0}} for name in ci.REQUIRED['native']}}

            def write(value):
                (folder / 'report.json').write_text(json.dumps(value))
                (folder / 'artifact-map.json').write_text(json.dumps({'report.json': ci.sha(folder / 'report.json')}))

            def validate():
                ci.validate_bundle(folder, 'native', source['revision'], '123', '1', source['files'])

            write(report)
            validate()
            with self.assertRaisesRegex(ValueError, 'host/target mismatch'):
                ci.validate_bundle(folder, 'native', source['revision'], '123', '1', source['files'], 'x86_64-unknown-linux-gnu')
            for mutate in (lambda r: r['checks'].pop('test'), lambda r: r['checks']['test']['receipt'].update(exit=7),
                           lambda r: r['checks']['test'].pop('receipt'),
                           lambda r: r.update(run_id='old-run'), lambda r: r.update(status='FAIL'),
                           lambda r: r.pop('rustc_identity'),
                           lambda r: r['source_after'].update(files={})):
                candidate = copy.deepcopy(report)
                mutate(candidate)
                write(candidate)
                with self.assertRaises(ValueError):
                    validate()
            write(report)
            (folder / 'report.json').write_text('{}')
            with self.assertRaises(ValueError):
                validate()
            (folder / 'report.json').unlink()
            with self.assertRaises(ValueError):
                validate()

    def test_collector_requires_all_jobs_and_artifacts_even_if_needs_success(self):
        from types import SimpleNamespace
        source = {'errors': [], 'revision': 'a' * 40, 'dirty_status': '', 'files': {'source': 'b' * 64}}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'CI001_NEEDS': json.dumps({'native': {'result': 'success'}}), 'GITHUB_RUN_ID': '123', 'GITHUB_RUN_ATTEMPT': '1'}, clear=True), mock.patch.object(ci.EVD, 'source_identity', return_value=source):
            args = SimpleNamespace(slow=False, output=str(Path(tmp) / 'required.json'), artifacts=tmp, revision='a' * 40, cargo_home=tmp)
            self.assertEqual(ci.collect(args), 1)
            report = json.loads(Path(args.output).read_text())
            self.assertTrue(any('job absent/not successful: msrv' in e for e in report['errors']))
            self.assertTrue(any('security:' in e for e in report['errors']))
            self.assertEqual(len(report['expected']), 5)

    def test_complete_collector_fixture_and_each_job_or_artifact_omission(self):
        from types import SimpleNamespace
        source = {'errors': [], 'revision': 'a' * 40, 'dirty_status': '', 'files': {'source': 'b' * 64}}
        jobs = {name: {'result': 'success'} for name in ('native', 'msrv', 'security')}
        bundles = {'native-windows-2022': 'native', 'native-ubuntu-24.04': 'native',
                   'msrv-windows-2022': 'msrv', 'msrv-ubuntu-24.04': 'msrv', 'security': 'security'}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {'CI001_NEEDS': json.dumps(jobs), 'GITHUB_RUN_ID': '123', 'GITHUB_RUN_ATTEMPT': '1'}, clear=True), mock.patch.object(ci.EVD, 'source_identity', return_value=source):
            for name, lane in bundles.items():
                folder = Path(tmp) / ('ci001-' + name)
                folder.mkdir()
                report = {'schema': 'MAMUT-CI001/1', 'lane': lane, 'run_id': '123', 'run_attempt': '1', 'status': 'PASS',
                          'source_before': source, 'source_after': source, 'toolchain': ci.MSRV if lane == 'msrv' else ci.SUPPORTED,
                          'cargo_identity': {'sha256': 'c' * 64, 'version': {'exit': 0}},
                          'rustc_identity': {'sha256': 'd' * 64, 'version': {'exit': 0}},
                          'host': 'x86_64-pc-windows-msvc' if 'windows' in name else 'x86_64-unknown-linux-gnu',
                          'checks': {k: {'status': 'PASS', 'receipt': {'exit': 0}} for k in ci.REQUIRED[lane]}}
                ci.save(folder / 'report.json', report)
                ci.save(folder / 'artifact-map.json', {'report.json': ci.sha(folder / 'report.json')})
            serial = 0

            def collect(slow=False):
                nonlocal serial
                serial += 1
                args = SimpleNamespace(slow=slow, output=str(Path(tmp) / (str(serial) + '.json')), artifacts=tmp,
                                       revision=source['revision'], cargo_home=tmp)
                return ci.collect(args)

            self.assertEqual(collect(), 0)
            for job in jobs:
                changed = copy.deepcopy(jobs)
                del changed[job]
                os.environ['CI001_NEEDS'] = json.dumps(changed)
                self.assertEqual(collect(), 1)
                changed[job] = {'result': 'failure'}
                os.environ['CI001_NEEDS'] = json.dumps(changed)
                self.assertEqual(collect(), 1)
            os.environ['CI001_NEEDS'] = json.dumps(jobs)
            for name in bundles:
                path = Path(tmp) / ('ci001-' + name) / 'report.json'
                held = path.read_bytes()
                path.unlink()
                self.assertEqual(collect(), 1)
                path.write_bytes(held)
            self.assertEqual(collect(slow=True), 1)


if __name__ == '__main__':
    unittest.main()
