#!/usr/bin/env python3
"""CI001 command receipts and fail-closed artifact policy (stdlib only)."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('evd002', ROOT / 'scripts/validation/evd002_verify.py')
EVD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EVD)
SUPPORTED = '1.95.0'
MSRV = '1.86.0'
SCANNERS = {'cargo-audit': '0.22.2', 'cargo-deny': '0.19.9'}
SLOW_TEST = 'full_corpus_bands_and_certified_reference'
REQUIRED = {
    'native': ['cargo-version', 'rustc-version', 'metadata', 'graph', 'fmt', 'check', 'clippy', 'inventory', 'ignored-inventory', 'test', 'helper-tests'],
    'msrv': ['cargo-version', 'rustc-version', 'metadata', 'graph', 'check'],
    'security': ['cargo-version', 'rustc-version', 'metadata', 'graph', 'audit-version', 'deny-version', 'db-fetch', 'db-before', 'audit', 'deny', 'db-after'],
    'slow': ['cargo-version', 'rustc-version', 'metadata', 'graph', 'evd', 'evd-policy'],
    'wasm': ['cargo-version', 'rustc-version', 'metadata', 'graph', 'wasm-check'],
}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    with Path(path).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')


def environment(cargo_home, target):
    env = dict(os.environ)
    # Known UI/credential-prompt controls do not select repository/build inputs.
    # Unknown Git/tool overrides are rejected, never silently stripped.
    removed = sorted(k for k in ('GIT_PAGER', 'GIT_TERMINAL_PROMPT') if k in env)
    for key in removed:
        env.pop(key)
    forbidden = EVD.git_override_names(env)
    forbidden += [k for k in env if k.startswith(('RUST', 'CARGO_', 'CC_', 'CXX_', 'CFLAGS_', 'CXXFLAGS_', 'AR_'))
                  or k in ('CARGO', 'CC', 'CXX', 'CFLAGS', 'CXXFLAGS', 'AR')]
    if forbidden:
        raise ValueError('unsupported environment names: ' + ', '.join(sorted(set(forbidden))))
    env.update(CARGO_HOME=str(Path(cargo_home).resolve()), CARGO_TARGET_DIR=str(target.resolve()),
               MATH_E2E_BASELINE_UPDATE='0', PYTHONDONTWRITEBYTECODE='1')
    return env, removed


def graph_policy(metadata):
    """Current adopted graph, including optional/dev/target-specific edges."""
    packages = {p['name']: p for p in metadata['packages']}
    if set(packages) != {'mamut-math-core', 'mamut-nsga3'}:
        raise ValueError('unreviewed crate adoption in locked graph')
    for name, package in packages.items():
        if package['source'] is not None or package['version'] != '0.1.0' or package['rust_version'] != MSRV:
            raise ValueError('package/source/MSRV drift: ' + name)
        if package['license'] != 'MIT' or package['features']:
            raise ValueError('license/feature drift: ' + name)
        deps = package['dependencies']
        if name == 'mamut-math-core' and deps:
            raise ValueError('core must remain std-only')
        if name == 'mamut-nsga3' and (len(deps) != 1 or deps[0]['name'] != 'mamut-math-core'
                                     or deps[0]['source'] is not None or deps[0]['optional']
                                     or deps[0]['kind'] is not None or deps[0]['target'] is not None):
            raise ValueError('NSGA dependency boundary drift')
    if set(metadata['workspace_members']) != {p['id'] for p in packages.values()}:
        raise ValueError('workspace membership drift')


def selection(output, ignored=False):
    names = [line[:-6] for line in output.splitlines() if line.endswith(': test')]
    if not names or any(re.search(r'regenerat|draft|update.*fixture', n, re.I) for n in names):
        raise ValueError('empty or unsafe test inventory')
    if ignored and names != [SLOW_TEST]:
        raise ValueError('ignored selection differs from explicit verifier allowlist')
    return names


def evd_references(identity):
    """Use the EVD pin, never report-supplied expectations, as registry authority."""
    try:
        baseline = (ROOT / EVD.BASELINE).read_bytes()
        if (EVD.digest(baseline) != EVD.BASELINE_SHA256
                or identity['files'].get(EVD.BASELINE) != EVD.BASELINE_SHA256):
            raise ValueError('EVD immutable baseline/source digest mismatch')
        registry = json.loads(baseline)['fixture_registry']
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError('EVD immutable baseline unavailable or invalid') from exc
    if not isinstance(registry, list) or len(registry) != 6:
        raise ValueError('EVD invalid registry coverage')
    expected = {EVD.BASELINE: ('raw-sha256', EVD.BASELINE_SHA256)}
    for item in registry:
        if not isinstance(item, dict):
            raise ValueError('EVD invalid registry entry')
        path, digest = item.get('path'), item.get('sha256')
        if (not isinstance(path, str) or not path or '\\' in path or ':' in path
                or any(part in ('', '.', '..') for part in path.split('/'))
                or path in expected or not isinstance(digest, str)
                or not re.fullmatch('[0-9a-f]{64}', digest)):
            raise ValueError('EVD invalid registry path/digest')
        # Match the unchanged EVD integrity policy: provenance stays raw;
        # the other five references allow only canonical CRLF equivalence.
        policy = 'raw-sha256' if path.endswith('legacy_provenance.json') else 'canonical-crlf-v1'
        expected[path] = (policy, digest)
    return expected


def evd_policy(report, identity):
    if report.get('schema_version') != 'MAMUT-EVD002/1' or report.get('errors'):
        raise ValueError('missing/invalid EVD envelope')
    if report.get('identity_ok') is not True or report.get('integrity_ok') is not True:
        raise ValueError('EVD identity/integrity failed')
    for key in ('source_before', 'source_after_build', 'source_after'):
        if report.get(key) != identity:
            raise ValueError('EVD source identity mismatch')
    result = report.get('result', {})
    if result.get('complete') is not True or result.get('status') != 'PASS' or set(result.get('required_policy', [])) != set(EVD.SUITES):
        raise ValueError('EVD policy incomplete')
    if set(report.get('outcomes', {})) != set(EVD.SUITES) or set(result.get('checks', {})) != set(EVD.SUITES):
        raise ValueError('EVD omitted required suite')
    for name in EVD.SUITES:
        outcome = report['outcomes'][name]
        if outcome.get('status') != 'PASS' or result['checks'][name] != outcome:
            raise ValueError('EVD result mismatch: ' + name)
        if set(outcome.get('selected_tests', [])) != set(EVD.EXPECTED_TESTS[name]):
            raise ValueError('EVD test selection mismatch')
        if any(outcome.get(k, {}).get('exit') != 0 for k in ('list', 'execution')):
            raise ValueError('EVD missing execution receipt')
    if not report.get('receipts') or any(x.get('exit') != 0 for x in report['receipts']):
        raise ValueError('EVD build receipt missing/failed')
    expected = evd_references(identity)
    artifacts = report.get('artifacts')
    if (not isinstance(artifacts, list) or len(artifacts) != len(expected)
            or any(not isinstance(item, dict) or not isinstance(item.get('path'), str) for item in artifacts)):
        raise ValueError('EVD reference inventory incomplete/invalid')
    paths = [item['path'] for item in artifacts]
    if len(set(paths)) != len(paths) or set(paths) != set(expected):
        raise ValueError('EVD reference inventory missing/extra/duplicate')
    if any(x.get('status') != 'PASS' for x in artifacts) or report.get('threshold', {}).get('status') != 'PASS':
        raise ValueError('EVD reference integrity incomplete')
    for item in artifacts:
        policy, digest = expected[item['path']]
        observed = item.get('observed_raw_digest')
        if (item.get('policy') != policy or item.get('expected_digest') != digest
                or item.get('computed_policy_digest') != digest
                or not isinstance(observed, str) or not re.fullmatch('[0-9a-f]{64}', observed)
                or observed != identity['files'].get(item['path'])
                or (policy == 'raw-sha256' and observed != digest)):
            raise ValueError('EVD fixture/source digest mismatch')
    threshold = report['threshold']
    if (threshold.get('path') != EVD.THRESHOLDS or threshold.get('observed_digest') != EVD.THRESHOLD_SHA256
            or threshold.get('expected_digest') != EVD.THRESHOLD_SHA256
            or identity['files'].get(EVD.THRESHOLDS) != EVD.THRESHOLD_SHA256):
        raise ValueError('EVD threshold/source digest mismatch')
    if set(report.get('binaries', {})) != {binary for binary, _ in EVD.SUITES.values()}:
        raise ValueError('EVD binary inventory incomplete')
    for binary in report['binaries'].values():
        if not re.fullmatch('[0-9a-f]{64}', binary.get('sha256', '')) or binary['sha256'] != binary.get('sha256_after'):
            raise ValueError('EVD binary identity mismatch')


class Lane:
    def __init__(self, args):
        self.args = args
        self.output = Path(args.output).resolve()
        if self.output == ROOT or ROOT in self.output.parents:
            raise ValueError('evidence must be outside checkout')
        self.output.mkdir(parents=True, exist_ok=False)
        self.report = {'schema': 'MAMUT-CI001/1', 'lane': args.lane, 'toolchain': args.toolchain,
                       'run_id': os.environ.get('GITHUB_RUN_ID', 'local'),
                       'run_attempt': os.environ.get('GITHUB_RUN_ATTEMPT', 'local'),
                       'platform': platform.platform(), 'checks': {}, 'errors': [], 'started': time.time()}

    def command(self, name, argv, timeout=1800):
        receipt = EVD.run(argv, self.env, timeout=timeout)
        self.report['checks'][name] = {'status': 'PASS' if receipt['exit'] == 0 else 'FAIL', 'receipt': receipt}
        print(name + ': ' + self.report['checks'][name]['status'], flush=True)
        return receipt

    def assertion(self, name, callback):
        try:
            detail = callback()
            self.report['checks'][name] = {'status': 'PASS', 'detail': detail}
        except Exception as exc:
            self.report['checks'][name] = {'status': 'FAIL', 'error': str(exc)}

    def database(self):
        roots = list((Path(self.env['CARGO_HOME']) / 'advisory-dbs').glob('*/.git'))
        if len(roots) != 1:
            raise ValueError('expected one freshly fetched RustSec DB')
        db = roots[0].parent
        commit = EVD.run(['git', '-C', str(db), 'rev-parse', 'HEAD'], self.env)
        status = EVD.run(['git', '-C', str(db), 'status', '--porcelain'], self.env)
        date = EVD.run(['git', '-C', str(db), 'log', '-1', '--format=%cI'], self.env)
        if commit['exit'] != 0 or status['exit'] != 0 or status['stdout'] or date['exit'] != 0 or not re.fullmatch('[0-9a-f]{40}', commit['stdout'].strip()):
            raise ValueError('advisory DB identity unavailable/dirty')
        return {'path': str(db), 'revision': commit['stdout'].strip(), 'date': date['stdout'].strip(),
                'files': {str(p.relative_to(db)).replace('\\', '/'): sha(p) for p in db.rglob('*.md') if '.git' not in p.parts}}

    def execute(self):
        try:
            self.env, removed = environment(self.args.cargo_home, self.output / 'target')
            self.report['removed_environment_names'] = removed
            self.report['environment_names'] = ['CARGO_HOME', 'CARGO_TARGET_DIR', 'MATH_E2E_BASELINE_UPDATE', 'PYTHONDONTWRITEBYTECODE']
            before = EVD.source_identity(self.env)
            self.report['source_before'] = before
            config = EVD.config_snapshot(self.env)
            self.report['configuration'] = config
            if before['errors'] or any(v is not None for v in config['files'].values()) or config['unsupported_environment_names']:
                raise ValueError('unsupported source/configuration selection')
            for tool in ('cargo', 'rustc'):
                result = self.command(tool + '-version', [tool, '-vV'], 30)
                if not re.search(r'^(?:release: |cargo )' + re.escape(self.args.toolchain) + r'(?: |$)', result['stdout'], re.M):
                    raise ValueError('effective toolchain differs from requested exact version')
                selected = EVD.run(['rustup', 'which', tool], self.env)
                if selected['exit'] != 0:
                    raise ValueError('resolved tool unavailable: ' + tool)
                self.report[tool + '_identity'] = EVD.tool_identity(selected['stdout'].strip(), self.env)
                if self.report[tool + '_identity']['version']['stdout'] != result['stdout']:
                    raise ValueError('proxy/resolved tool identity mismatch')
                if tool == 'rustc':
                    self.report['host'] = re.search(r'^host: (\S+)$', result['stdout'], re.M).group(1)
            metadata = self.command('metadata', ['cargo', 'metadata', '--locked', '--offline', '--format-version', '1'])
            save(self.output / 'metadata.json', json.loads(metadata['stdout']))
            self.assertion('graph', lambda: graph_policy(json.loads(metadata['stdout'])))
            cargo = ['cargo']
            flags = ['--workspace', '--locked', '--offline']
            if self.args.lane == 'native':
                self.command('fmt', cargo + ['fmt', '--all', '--', '--check'])
                self.command('check', cargo + ['check', *flags, '--all-targets'])
                self.command('clippy', cargo + ['clippy', *flags, '--all-targets', '--', '-D', 'warnings'])
                inventory = self.command('inventory', cargo + ['test', *flags, '--', '--list'])
                ignored = self.command('ignored-inventory', cargo + ['test', *flags, '--', '--ignored', '--list'])
                selection(inventory['stdout'])
                selection(ignored['stdout'], ignored=True)
                self.command('test', cargo + ['test', *flags])
                self.command('helper-tests', [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'scripts/ci', '-p', 'test_*.py'])
            elif self.args.lane == 'msrv':
                self.command('check', cargo + ['check', *flags, '--all-targets'])
            elif self.args.lane == 'wasm':
                self.command('wasm-check', cargo + ['check', *flags, '--lib', '--no-default-features', '--target', 'wasm32-unknown-unknown'])
            elif self.args.lane == 'security':
                for tool, version in SCANNERS.items():
                    probe = self.command(tool[6:] + '-version', [tool, '--version'], 30)
                    if not re.search(r'\b' + re.escape(version) + r'\b', probe['stdout']):
                        raise ValueError('scanner exact version unavailable: ' + tool)
                self.command('db-fetch', ['cargo-deny', '--locked', 'fetch'], 300)
                db = self.database()
                self.report['checks']['db-before'] = {'status': 'PASS', 'detail': db}
                self.command('audit', ['cargo-audit', 'audit', '--file', 'Cargo.lock', '--db', db['path'], '--no-fetch', '--json', '--deny', 'warnings'], 300)
                self.command('deny', ['cargo-deny', '--locked', '--offline', '--format', 'json', 'check', '--disable-fetch', '--deny', 'unmaintained', '--deny', 'unsound', '--deny', 'notice', '--deny', 'yanked'], 300)
                after_db = self.database()
                self.report['checks']['db-after'] = {'status': 'PASS' if db == after_db else 'FAIL', 'detail': after_db}
            elif self.args.lane == 'slow':
                self.command('evd', [sys.executable, '-B', 'scripts/validation/evd002_verify.py', '--target-root', str(self.output / 'evd-target'), '--report', str(self.output / 'evd.json'), '--profile', 'release'], 3600)
                envelope = json.loads((self.output / 'evd.json').read_text())
                self.assertion('evd-policy', lambda: evd_policy(envelope, before))
                # Retain the executed artifacts and partial fragments, including on failure.
                for name, item in envelope.get('binaries', {}).items():
                    dest = self.output / 'executed-binaries' / name
                    dest.parent.mkdir(exist_ok=True)
                    shutil.copyfile(item['path'], dest)
                for fragment in Path(envelope.get('target', self.output / 'absent')).glob('vv001*_v2.json'):
                    shutil.copyfile(fragment, self.output / fragment.name)
        except Exception as exc:
            self.report['errors'].append(str(exc))
        finally:
            if hasattr(self, 'env'):
                self.report['source_after'] = EVD.source_identity(self.env)
                for fragment in Path(self.env['CARGO_TARGET_DIR']).glob('vv001*_v2.json'):
                    shutil.copyfile(fragment, self.output / fragment.name)
            checks = self.report['checks']
            self.report['status'] = 'PASS' if (not self.report['errors'] and self.report.get('source_before') == self.report.get('source_after')
                and bool(self.report.get('source_before', {}).get('files'))
                and all(checks.get(k, {}).get('status') == 'PASS' for k in REQUIRED[self.args.lane])) else 'FAIL'
            self.report['finished'] = time.time()
            save(self.output / 'report.json', self.report)
            # Cargo intermediates are not the artifact contract. All reports and
            # copied executed EVD binaries are; no recursively mutable target trees.
            files = {str(p.relative_to(self.output)).replace('\\', '/'): sha(p)
                     for p in self.output.rglob('*') if p.is_file()
                     and not any(x in ('target', 'evd-target') for x in p.relative_to(self.output).parts)}
            save(self.output / 'artifact-map.json', files)
        return 0 if self.report['status'] == 'PASS' else 1


def validate_bundle(folder, lane, revision, run_id, attempt, current, host=None):
    folder = Path(folder)
    files = json.loads((folder / 'artifact-map.json').read_text())
    actual = {str(p.relative_to(folder)).replace('\\', '/') for p in folder.rglob('*') if p.is_file()} - {'artifact-map.json'}
    if set(files) != actual or 'report.json' not in files:
        raise ValueError('artifact missing, extra or incomplete')
    for name, digest in files.items():
        path = (folder / name).resolve()
        if folder.resolve() not in path.parents or sha(path) != digest:
            raise ValueError('artifact digest/path mismatch')
    report = json.loads((folder / 'report.json').read_text())
    if (report.get('schema'), report.get('lane'), report.get('run_id'), report.get('run_attempt'), report.get('status')) != ('MAMUT-CI001/1', lane, run_id, attempt, 'PASS'):
        raise ValueError('job report identity/status mismatch')
    source = report.get('source_before', {})
    if source.get('revision') != revision or source.get('errors') or source.get('dirty_status') != '' or source.get('files') != current or source != report.get('source_after'):
        raise ValueError('source/revision mismatch')
    checks = report['checks']
    assertions = {'graph', 'db-before', 'db-after', 'evd-policy'}
    if any(checks.get(k, {}).get('status') != 'PASS' or (k not in assertions and checks[k].get('receipt', {}).get('exit') != 0) for k in REQUIRED[lane]):
        raise ValueError('required command omitted/failed')
    if report['toolchain'] != (MSRV if lane == 'msrv' else SUPPORTED):
        raise ValueError('toolchain mismatch')
    if host and report.get('host') != host:
        raise ValueError('native host/target mismatch')
    for tool in ('cargo', 'rustc'):
        identity = report.get(tool + '_identity', {})
        if not re.fullmatch('[0-9a-f]{64}', identity.get('sha256', '')) or identity.get('version', {}).get('exit') != 0:
            raise ValueError('tool executable identity missing')
    if lane == 'slow':
        envelope = json.loads((folder / 'evd.json').read_text())
        evd_policy(envelope, source)
        for name, binary in envelope['binaries'].items():
            if sha(folder / 'executed-binaries' / name) != binary['sha256']:
                raise ValueError('executed artifact mismatch')
    return report


def collect(args):
    errors = []
    required_jobs = {'native': 'native', 'msrv': 'msrv', 'security': 'security'}
    expected = {'native-windows-2022': 'native', 'native-ubuntu-24.04': 'native',
                'msrv-windows-2022': 'msrv', 'msrv-ubuntu-24.04': 'msrv', 'security': 'security'}
    if args.slow:
        required_jobs['slow'] = 'slow'
        expected.update({'slow-windows-2022': 'slow', 'slow-ubuntu-24.04': 'slow'})
    needs = json.loads(os.environ['CI001_NEEDS'])
    for job in required_jobs:
        if needs.get(job, {}).get('result') != 'success':
            errors.append('job absent/not successful: ' + job)
    env, _ = environment(args.cargo_home, Path(args.output).resolve().parent / 'collector-target')
    current = EVD.source_identity(env)
    if current['errors'] or current['revision'] != args.revision or current['dirty_status']:
        errors.append('collector checkout identity unavailable/dirty')
    for name, lane in expected.items():
        try:
            host = 'x86_64-pc-windows-msvc' if 'windows' in name else 'x86_64-unknown-linux-gnu'
            validate_bundle(Path(args.artifacts) / ('ci001-' + name), lane, args.revision,
                            os.environ['GITHUB_RUN_ID'], os.environ['GITHUB_RUN_ATTEMPT'], current['files'], host)
        except Exception as exc:
            errors.append(name + ': ' + str(exc))
    save(args.output, {'schema': 'MAMUT-CI001-required/1', 'revision': args.revision,
                       'run_id': os.environ['GITHUB_RUN_ID'], 'run_attempt': os.environ['GITHUB_RUN_ATTEMPT'],
                       'expected': expected, 'needs': needs, 'errors': errors,
                       'status': 'FAIL' if errors else 'PASS', 'wasm': 'INFORMATIONAL'})
    return 1 if errors else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('lane')
    run.add_argument('--lane', choices=REQUIRED, required=True)
    run.add_argument('--toolchain', choices=(SUPPORTED, MSRV), required=True)
    run.add_argument('--output', required=True)
    run.add_argument('--cargo-home', required=True)
    aggregate = sub.add_parser('collect')
    for name in ('artifacts', 'output', 'revision', 'cargo-home'):
        aggregate.add_argument('--' + name, required=True)
    aggregate.add_argument('--slow', action='store_true')
    args = parser.parse_args()
    return Lane(args).execute() if args.command == 'lane' else collect(args)


if __name__ == '__main__':
    sys.exit(main())
