#!/usr/bin/env python3
"""Offline EVD-002 verification. JSON is written even on a failed gate."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
THRESHOLDS = 'crates/mamut-nsga3/tests/support/evd002_thresholds.rs'
# Independent pin, deliberately outside the threshold file.
THRESHOLD_SHA256 = '5ec61e699a6fe05e91ebe52f46f91cf4105e589a9645d3d03d2d418397d8ebd8'
BASELINE = 'crates/mamut-nsga3/tests/fixtures/regression/baseline_quality.json'
SUITES = {
    'legacy': ('regression_legacy_parity', None),
    'components': ('conformance_components', None),
    'report': ('regression_report', None),
    'fast_quality': ('regression_quality_fast', None),
    'corruption': ('regression_corruption_sensitivity', None),
    'mutant_checks': ('conformance_corruption', None),
    'slow_quality': ('regression_quality_slow', 'full_corpus_bands_and_certified_reference'),
}
EXPECTED_TESTS = {'legacy': ['seed_replay_matches_committed_hashes', 'seed_replay_is_repeatable_and_seed_sensitive', 'rng_metadata_matches_frozen_contract', 'legacy_provenance_fixture_labels_semantics', 'legacy_sha_is_recorded_in_committed_artifacts', 'validation_doc_states_legacy_semantics_and_categories'], 'components': ['reference_lattices_match_pymoo', 'nondominated_sort_matches_deap', 'normalize_matches_pymoo', 'hypervolume_matches_deap_exact', 'igd_plus_matches_independent', 'sbx_crossover_matches_deap_on_matched_stream', 'polynomial_mutation_matches_deap_on_matched_stream'], 'report': ['fast_report_validates_schema_categories_and_registry', 'fixture_registry_hashes_are_current', 'registry_policy_canonical_crlf_v1_accepts_only_eol_equivalence', 'registry_policy_canonical_crlf_v1_rejects_lone_cr', 'registry_policy_sixth_and_future_paths_keep_raw_bytes', 'report_reuses_core_evidence_types'], 'fast_quality': ['dtlz2_fast_slice_matches_committed_exactly', 'dtlz2_fast_slice_band_passes'], 'corruption': ['corruption_suite_is_referenced_not_duplicated', 'fast_report_marks_corruption_as_sensitivity_evidence', 'committed_sensitivity_ledger_is_non_vacuous'], 'mutant_checks': ['honest_baseline_passes_dtlz2_strict_band', 'corrupted_components_fail_the_gate'], 'slow_quality': ['full_corpus_bands_and_certified_reference']}
BASELINE_SHA256 = 'f1bb9c63c84cff2907e26145f5611b9d989509581c19b9dc35b14a0ca3a9cbc3'
ENV_KEYS = ('CARGO_HOME', 'CARGO_TARGET_DIR',
            'MATH_E2E_BASELINE_UPDATE', 'MAMUT_GIT_SHA', 'PYTHONDONTWRITEBYTECODE')


def digest(data):
    return hashlib.sha256(data).hexdigest()


# Every external process has a finite deadline. Windows taskkill is limited to
# the still-running owned process tree; POSIX children start in a new session.
DEADLINES = {'probe': 30, 'build': 1800, 'test': 600, 'cleanup': 10}


def run(argv, env, cwd=ROOT, timeout=None):
    timeout = DEADLINES['probe'] if timeout is None else timeout
    started = time.time()
    result = {'argv': list(map(str, argv)), 'exit': None, 'stdout': '',
              'stderr': '', 'timeout_seconds': timeout, 'timed_out': False,
              'cleanup': None}
    try:
        kwargs = {'cwd': cwd, 'env': env, 'stdout': subprocess.PIPE,
                  'stderr': subprocess.PIPE, 'text': True, 'errors': 'replace'}
        if os.name == 'nt':
            kwargs['creationflags'] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs['start_new_session'] = True
        proc = subprocess.Popen(argv, **kwargs)
        try:
            out, err = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            result['timed_out'] = True
            if os.name == 'nt':
                try:
                    kill = subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'],
                                          capture_output=True, text=True, errors='replace',
                                          timeout=DEADLINES['cleanup'])
                    result['cleanup'] = {'exit': kill.returncode, 'stdout': kill.stdout, 'stderr': kill.stderr}
                except (OSError, subprocess.TimeoutExpired) as exc:
                    result['cleanup'] = {'error': repr(exc)}
                    proc.kill()
            else:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                    result['cleanup'] = {'signal': 'SIGKILL'}
                except OSError as exc:
                    result['cleanup'] = {'error': repr(exc)}
            try:
                out, err = proc.communicate(timeout=DEADLINES['cleanup'])
            except subprocess.TimeoutExpired as exc:
                out = exc.stdout or ''
                err = exc.stderr or ''
                if isinstance(out, bytes): out = out.decode(errors='replace')
                if isinstance(err, bytes): err = err.decode(errors='replace')
                result['cleanup']['reap_timeout'] = True
        result.update(exit=None if result['timed_out'] else proc.returncode,
                      observed_exit=proc.returncode, stdout=out, stderr=err)
    except (OSError, ValueError) as exc:
        result['stderr'] = repr(exc)
    result['seconds'] = time.time() - started
    return result


def config_snapshot(env):
    """Fail closed on any config: it is not parsed or exposed, only hashed."""
    locations = set()
    for ancestor in (ROOT, *ROOT.parents):
        locations.update((ancestor / '.cargo/config', ancestor / '.cargo/config.toml',
                          ancestor / 'rust-toolchain', ancestor / 'rust-toolchain.toml'))
    home = env.get('CARGO_HOME')
    if not home or not Path(home).is_absolute():
        raise ValueError('absolute CARGO_HOME required')
    locations.update((Path(home) / 'config', Path(home) / 'config.toml'))
    files = {}
    for path in sorted(locations, key=str):
        if path.exists():
            if not path.is_file():
                raise ValueError('configuration path is not a file: ' + str(path))
            files[str(path)] = digest(path.read_bytes())
        else:
            files[str(path)] = None
    # Only names are retained: these variables can contain credentials.
    forbidden = sorted(k for k in env if (k.startswith('CARGO_') and k not in
                       ('CARGO_HOME', 'CARGO_TARGET_DIR')) or k.startswith('RUST')
                       or k == 'CARGO' or k in ('CC', 'CXX', 'CFLAGS', 'CXXFLAGS', 'AR')
                       or k.startswith(('CC_', 'CXX_', 'CFLAGS_', 'CXXFLAGS_', 'AR_')))
    settings = Path.home() / '.rustup' / 'settings.toml'
    if not settings.is_file():
        raise ValueError('default rustup settings unavailable')
    return {'files': files, 'rustup_settings': {'path': str(settings),
            'sha256': digest(settings.read_bytes())},
            'unsupported_environment_names': forbidden}


def tool_identity(path, env):
    path = Path(path).resolve(strict=True)
    version = run([str(path), '-vV'], env)
    return {'path': str(path), 'sha256': digest(path.read_bytes()), 'version': version}


def same_tool(first, second):
    return bool(first and second and first['path'] == second['path'] and
                first['sha256'] == second['sha256'] and
                first['version']['exit'] == second['version']['exit'] == 0 and
                first['version']['stdout'] == second['version']['stdout'])


def sanitize_cargo_line(line, compiler):
    if 'Running `' not in line:
        return line, False
    command = line.split('Running `', 1)[1].rstrip('`')
    if os.name == 'nt':
        command = command.rsplit('&& ', 1)[-1]
        plain = command.lstrip('"')
        expected = compiler.lower()
        matched = plain.lower().startswith(expected) and plain[len(compiler):len(compiler)+1] in (' ', '"')
    else:
        try:
            parts = shlex.split(command)
            while parts and re.match(r'^[A-Za-z_][A-Za-z0-9_]*=', parts[0]):
                parts.pop(0)
            matched = bool(parts and parts[0] == compiler)
            command = shlex.join(parts)
        except ValueError:
            matched = False
    return ('Running `' + command + '`', True) if matched else ('Running [other command redacted]', False)


def git_override_names(env):
    # Reject every inherited Git variable, including empty values and optional locks.
    # Their values can contain credentials and must never enter a receipt.
    return sorted(k for k in env if k.upper().startswith('GIT_'))


def source_identity(env):
    result = {'revision': None, 'dirty_status': None, 'files': {}, 'errors': [],
              'git_metadata': None, 'index_entries': None, 'unsupported_git_environment_names': git_override_names(env)}
    if result['unsupported_git_environment_names']:
        result['errors'].append('unsupported inherited Git environment; refusing Git provenance')
        return result
    try:
        marker = ROOT / '.git'
        if marker.is_file():
            text = marker.read_text(encoding='utf-8').strip()
            if not text.startswith('gitdir: '):
                raise ValueError('invalid linked worktree metadata')
            gitdir = (ROOT / text[8:]).resolve(strict=True)
            backlink = Path((gitdir / 'gitdir').read_text(encoding='utf-8').strip()).resolve(strict=True)
            if backlink != marker.resolve(strict=True):
                raise ValueError('linked worktree metadata backlink mismatch')
        elif marker.is_dir():
            gitdir = marker.resolve(strict=True)
        else:
            raise ValueError('repository metadata missing')
        common_marker = gitdir / 'commondir'
        common = (gitdir / common_marker.read_text(encoding='utf-8').strip()).resolve(strict=True) if common_marker.is_file() else gitdir
        probes = [run(['git', '-C', str(ROOT), 'rev-parse', option], env) for option in
                  ('--absolute-git-dir', '--show-toplevel', '--git-common-dir')]
        if any(p['exit'] != 0 for p in probes):
            raise ValueError('Git repository identity probe unavailable')
        effective_gitdir = Path(probes[0]['stdout'].strip()).resolve(strict=True)
        effective_root = Path(probes[1]['stdout'].strip()).resolve(strict=True)
        effective_common = (ROOT / probes[2]['stdout'].strip()).resolve(strict=True)
        if effective_gitdir != gitdir or effective_root != ROOT.resolve(strict=True) or effective_common != common:
            raise ValueError('Git repository identity conflicts with worktree metadata')
        result['git_metadata'] = {'gitdir': str(gitdir), 'worktree': str(effective_root),
                                  'common_dir': str(common), 'linked': marker.is_file()}
        head = run(['git', '-C', str(ROOT), 'rev-parse', '--verify', 'HEAD'], env)
        status = run(['git', '-C', str(ROOT), 'status', '--porcelain=v1', '--untracked-files=all'], env)
        files = run(['git', '-C', str(ROOT), 'ls-files', '-z', '--cached', '--others', '--exclude-standard'], env)
        index = run(['git', '-C', str(ROOT), 'ls-files', '--stage', '-z'], env)
        result['index_entries'] = index['stdout'] if index['exit'] == 0 else None
        if index['exit'] != 0:
            result['errors'].append('Git index inventory unavailable')
        result['revision'] = head['stdout'].strip() if head['exit'] == 0 else None
        result['dirty_status'] = status['stdout'] if status['exit'] == 0 else None
        if not re.fullmatch(r'[0-9a-f]{40,64}', result['revision'] or ''):
            result['errors'].append('revision unavailable')
        if status['exit'] != 0 or files['exit'] != 0:
            result['errors'].append('git status or inventory unavailable')
        if files['exit'] == 0:
            for name in sorted(set(files['stdout'].split('\0')) - {''}):
                try:
                    result['files'][name] = digest((ROOT / name).read_bytes())
                except OSError as exc:
                    result['errors'].append(f'{name}: {exc}')
        assertion = env.get('MAMUT_GIT_SHA')
        if assertion and assertion != result['revision']:
            result['errors'].append('MAMUT_GIT_SHA conflicts with observed revision')
    except (OSError, ValueError) as exc:
        result['errors'].append('Git identity unavailable: ' + str(exc))
    return result


def integrity():
    entries = []
    try:
        registry = json.loads((ROOT / BASELINE).read_text(encoding='utf-8'))['fixture_registry']
        if len(registry) != 6 or len({x['path'] for x in registry}) != 6:
            raise ValueError('invalid registry coverage')
        baseline_raw = digest((ROOT / BASELINE).read_bytes())
        entries.append({'path': BASELINE, 'policy': 'raw-sha256', 'expected_digest': BASELINE_SHA256,
                        'observed_raw_digest': baseline_raw, 'computed_policy_digest': baseline_raw,
                        'status': 'PASS' if baseline_raw == BASELINE_SHA256 else 'FAIL'})
        for item in registry:
            path, expected = item['path'], item['sha256']
            data = (ROOT / path).read_bytes()
            policy = 'raw-sha256' if path.endswith('legacy_provenance.json') else 'canonical-crlf-v1'
            canonical = data
            if policy == 'canonical-crlf-v1':
                canonical = data.replace(b'\r\n', b'\n')
                if b'\r' in canonical:
                    raise ValueError(f'lone CR in {path}')
                canonical = canonical.replace(b'\n', b'\r\n')
            calculated = digest(canonical)
            entries.append({'path': path, 'expected_digest': expected, 'policy': policy,
                            'observed_raw_digest': digest(data), 'computed_policy_digest': calculated,
                            'status': 'PASS' if calculated == expected else 'FAIL'})
    except (OSError, ValueError, KeyError, TypeError) as exc:
        entries.append({'status': 'FAIL', 'error': repr(exc)})
    try:
        actual = digest((ROOT / THRESHOLDS).read_bytes())
        threshold = {'path': THRESHOLDS, 'version': 'NSGA004-BANDS/1', 'expected_digest': THRESHOLD_SHA256,
                     'observed_digest': actual, 'status': 'PASS' if actual == THRESHOLD_SHA256 else 'FAIL'}
    except OSError as exc:
        threshold = {'status': 'FAIL', 'error': repr(exc)}
    return entries, threshold


def aggregate(outcomes, identity_ok, integrity_ok):
    required = list(SUITES)
    checks = {name: outcomes.get(name, {'status': 'NOT_RUN', 'reason': 'required check omitted'})
              for name in required}
    complete = identity_ok and integrity_ok and all(x['status'] == 'PASS' for x in checks.values())
    return {'required_policy': required, 'checks': checks, 'complete': complete,
            'status': 'PASS' if complete else 'FAIL'}


def write_report(path, report):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as output:
        json.dump(report, output, indent=2)
        output.write('\n')


def execute(args):
    env = os.environ.copy()
    env['MATH_E2E_BASELINE_UPDATE'] = '0'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    report = {'schema_version': 'MAMUT-EVD002/1', 'scope': 'historical test-local harness; public session quality is VV005',
              'profile': args.profile, 'environment': {k: env[k] for k in ENV_KEYS if k in env},
              'outcomes': {}, 'receipts': [], 'errors': [], 'deadlines_seconds': DEADLINES}
    before = {'errors': ['source identity not observed']}
    try:
        target = Path(tempfile.mkdtemp(prefix='evd002-', dir=args.target_root)).resolve()
        env['CARGO_TARGET_DIR'] = str(target)
        report['target'] = str(target)
        report['environment']['CARGO_TARGET_DIR'] = str(target)
        before = source_identity(env)
        report['source_before'] = before
        if before['errors']:
            raise ValueError('source identity unavailable; refusing build')
        config_before = config_snapshot(env)
        report['configuration_before'] = config_before
        if any(x is not None for x in config_before['files'].values()) or config_before['unsupported_environment_names']:
            raise ValueError('unsupported configuration file or selection environment; refusing unknown effective selection')
        # rustup resolves a toolchain once; Cargo is then launched by direct path,
        # with the direct compiler forced by RUSTC, and an explicit host target.
        rustc_select = run(['rustup', 'which', 'rustc'], env)
        cargo_select = run(['rustup', 'which', 'cargo'], env)
        report['selection_probes'] = [rustc_select, cargo_select]
        if rustc_select['exit'] != 0 or cargo_select['exit'] != 0:
            raise ValueError('rustup selection unavailable')
        compiler = tool_identity(rustc_select['stdout'].strip(), env)
        cargo = tool_identity(cargo_select['stdout'].strip(), env)
        report['compiler'], report['cargo'] = compiler, cargo
        match = re.search(r'^host: (\S+)$', compiler['version']['stdout'], re.M)
        if compiler['version']['exit'] != 0 or cargo['version']['exit'] != 0 or not match:
            raise ValueError('compiler/target identity unavailable')
        target_triple = match.group(1)
        env['RUSTC'] = compiler['path']
        report['selection'] = {'compiler': compiler['path'], 'cargo': cargo['path'],
                               'target_triple': target_triple, 'wrappers': 'none',
                               'flags': 'none from environment or cargo config'}
        fixtures, threshold = integrity()
        report['artifacts'], report['threshold'] = fixtures, threshold
        argv = [cargo['path'], 'test', '-vv', '-p', 'mamut-nsga3', '--locked', '--offline', '--no-run', '--message-format=json', '--target', target_triple]
        for binary, _ in SUITES.values():
            argv.extend(['--test', binary])
        if args.profile == 'release':
            argv.append('--release')
        build = run(argv, env, timeout=DEADLINES['build'])
        # Cargo -vv may print environment assignments (including PATH); retain
        # only the executed command on Running lines, never those assignments.
        lines, compiler_invocations = [], []
        for line in build['stderr'].splitlines():
            sanitized, matched = sanitize_cargo_line(line, compiler['path'])
            lines.append(sanitized)
            if matched:
                compiler_invocations.append(sanitized)
        build['stderr'] = '\n'.join(lines) + '\n'
        report['receipts'].append(build)
        report['compiler_invocation_lines'] = compiler_invocations
        if not compiler_invocations:
            report['errors'].append('Cargo verbose output did not establish compiler invocation')
        binaries = {}
        for line in build['stdout'].splitlines():
            try:
                obj = json.loads(line)
                if obj.get('reason') == 'compiler-artifact' and obj.get('executable'):
                    binaries[obj['target']['name']] = obj['executable']
            except (ValueError, KeyError, TypeError):
                continue
        report['binaries'] = {}
        config_env = dict(env)
        config_env.pop('RUSTC', None)
        report['configuration_after_build'] = config_snapshot(config_env)
        after_build = source_identity(env)
        report['source_after_build'] = after_build
        if build['exit'] == 0:
            for name, (binary, selector) in SUITES.items():
                if args.omit == name:
                    continue
                executable = binaries.get(binary)
                if not executable:
                    report['outcomes'][name] = {'status': 'NOT_RUN', 'reason': 'binary absent from Cargo receipt'}
                    continue
                path = Path(executable)
                report['binaries'][binary] = {'path': str(path), 'sha256': digest(path.read_bytes())}
                flags = ['--ignored'] if selector else []
                listing = run([str(path), *flags, '--list'], env)
                names = [line[:-6] for line in listing['stdout'].splitlines() if line.endswith(': test')]
                selected = [n for n in names if not selector or n == selector]
                invocation = [str(path), *flags] + ([selector, '--exact'] if selector else [])
                result = run(invocation, env, timeout=DEADLINES['test']) if set(selected) == set(EXPECTED_TESTS[name]) and listing['exit'] == 0 else None
                match = re.search(r'test result: \w+\. (\d+) passed; (\d+) failed;', result['stdout']) if result else None
                passed = bool(result and result['exit'] == 0 and match and int(match.group(1)) == len(selected) and int(match.group(2)) == 0 and set(selected) == set(EXPECTED_TESTS[name]))
                after_binary = digest(path.read_bytes())
                passed = passed and after_binary == report['binaries'][binary]['sha256']
                report['binaries'][binary]['sha256_after'] = after_binary
                report['outcomes'][name] = {'status': 'PASS' if passed else 'FAIL', 'selected_tests': selected,
                                            'list': listing, 'execution': result,
                                            'reason': 'executed selected tests' if passed else 'selection or execution failed'}
        else:
            report['errors'].append('cargo build failed')
    except Exception as exc:
        report['errors'].append(repr(exc))
    finally:
        try:
            after = source_identity(env)
        except Exception as exc:
            after = {'errors': [repr(exc)]}
        try:
            config_env = dict(env)
            config_env.pop('RUSTC', None)
            report['configuration_after'] = config_snapshot(config_env)
            report['compiler_after'] = tool_identity(report['compiler']['path'], config_env) if 'compiler' in report else None
            report['cargo_after'] = tool_identity(report['cargo']['path'], config_env) if 'cargo' in report else None
        except Exception as exc:
            report['errors'].append('final identity probe: ' + repr(exc))
        report['source_after'] = after
        identity_ok = (not before['errors'] and before == report.get('source_after_build') == after
                       and report.get('configuration_before') == report.get('configuration_after_build') == report.get('configuration_after')
                       and same_tool(report.get('compiler'), report.get('compiler_after'))
                       and same_tool(report.get('cargo'), report.get('cargo_after'))
                       and bool(report.get('compiler_invocation_lines')) and not report['errors'])
        integrity_ok = (bool(report.get('artifacts')) and all(x['status'] == 'PASS' for x in report['artifacts'])
                        and report.get('threshold', {}).get('status') == 'PASS')
        report['result'] = aggregate(report['outcomes'], identity_ok, integrity_ok)
        report['identity_ok'], report['integrity_ok'] = identity_ok, integrity_ok
        write_report(args.report, report)
    return 0 if report['result']['complete'] else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--report', required=True)
    parser.add_argument('--target-root', required=True)
    parser.add_argument('--profile', choices=('debug', 'release'), default='release')
    parser.add_argument('--omit', choices=SUITES)
    args = parser.parse_args()
    try:
        if Path(args.report).exists():
            raise FileExistsError('report destination already exists')
        Path(args.target_root).mkdir(parents=True, exist_ok=True)
        return execute(args)
    except Exception as exc:
        report = {'schema_version': 'MAMUT-EVD002/1', 'errors': [repr(exc)],
                  'result': aggregate({}, False, False)}
        try:
            write_report(args.report, report)
        except OSError as write_error:
            print('could not create partial report: ' + repr(write_error), file=sys.stderr)
        return 1

if __name__ == '__main__':
    sys.exit(main())

