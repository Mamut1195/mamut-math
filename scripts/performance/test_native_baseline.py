"""Deterministic negative checks for PERF002 evidence analysis (no workloads)."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import native_baseline as native
from native_baseline import ValidationError, detect, distribution, summarize


class AnalysisChecks(unittest.TestCase):
    def row(self, probe=False):
        return dict(phase="sort", n=8, m=2, p=2, seed=42, regression=0,
                    allocation_probe=probe, checksum="same", output_count=8, value=28,
                    wall_ns=None if probe else 100, allocation_calls=3 if probe else None,
                    requested_bytes=80 if probe else None, freed_bytes=0 if probe else None,
                    peak_live_delta_bytes=80 if probe else None, iterations=1, repeat=0)

    def test_corrupt_cross_build_result_is_rejected(self):
        a, b = self.row(), self.row(True)
        b["checksum"] = "wrong-fast"
        with self.assertRaises(ValidationError):
            summarize([a, b])

    def test_corrupt_repeat_is_rejected(self):
        a = self.row()
        b = {**a, "value": 27, "repeat": 1}
        with self.assertRaises(ValidationError):
            summarize([a, b])

    def test_noise_overlap_does_not_claim_detection(self):
        base = dict(phase="sort", n=8, m=2, p=2, seed=42, regression=0,
                    allocation_probe=False, answer=["same", 8, 28],
                    wall_ns=distribution([50, 100, 200]))
        changed = copy.deepcopy(base)
        changed.update(regression=1, wall_ns=distribution([60, 110, 210]))
        self.assertFalse(detect([base, changed])[0]["detected"])
        changed["answer"][0] = "wrong"
        with self.assertRaises(ValidationError):
            detect([base, changed])

    def test_descriptive_noise_values(self):
        d = distribution([1, 2, 3, 4, 5])
        self.assertEqual((d["median"], d["mad"], d["relative_mad"]), (3, 1, 1 / 3))
        self.assertAlmostEqual(d["p10"], 1.4)
        self.assertAlmostEqual(d["p90"], 4.6)


def samples(mode, case, c, regression):
    """Synthetic protocol fixture only, never measured native evidence."""
    result = []
    for phase in native.PHASES[case]:
        for index in range(c["reps"]):
            alloc = mode == "alloc"
            calls, requested, freed, peak = (3, 80, 0, 80)
            if regression:
                calls, requested = 10, 1000
            if phase == "empty":
                calls, requested, freed, peak = (0, 0, 0, 0)
            if phase == "probe":
                calls, requested, freed, peak = (2, 192, 64, 128)
            result.append(dict(type="sample", phase=phase, sample=index,
                               **{k: c[k] for k in ("n", "m", "p", "seed", "iterations")},
                               regression=bool(regression), allocation_probe=alloc,
                               checksum="0123456789abcdef", output_count=c["n"], value=28.0,
                               wall_ns=None if alloc else c["iterations"] * (1000 if regression else 100),
                               allocation_calls=calls * c["iterations"] if alloc else None,
                               requested_bytes=requested * c["iterations"] if alloc else None,
                               freed_bytes=freed * c["iterations"] if alloc else None,
                               peak_live_delta_bytes=peak if alloc else None))
    return result


class FakeProcess:
    """Mock subprocess stream; actual run_worker and authoritative main execute."""
    def __init__(self, argv, mutation=None):
        self.pid = 123
        self.returncode = 0
        self.stdin = io.StringIO()
        c = dict(zip(native.CONFIG_KEYS, map(int, argv[2:9])))
        mode = "alloc" if "alloc" in Path(argv[0]).name else "time"
        stream = [dict(type="ready", schema=native.SCHEMA, allocation_probe=mode == "alloc"),
                  *samples(mode, argv[1], c, int(argv[9])), {"type": "done"}]
        if mutation:
            mutation(stream, argv)
        self.stdout = io.StringIO("".join(json.dumps(row) + "\n" for row in stream))

    def poll(self):
        return self.returncode

    def communicate(self, timeout=None):
        return self.stdout.read(), ""


class ProtocolChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.evidence = Path(self.tmp.name)
        self.config = dict(n=8, m=2, p=2, seed=42, warmup=1, reps=3, iterations=2)
        self.binary = dict(path="mock-time", sha256="mock")
        self.enterContext(patch.object(native, "contention", return_value={"processes": []}))
        self.enterContext(patch.object(native, "WindowsCounters", side_effect=OSError("mock counters unavailable")))

    def run_stream(self, mutation=None, mode="time", case="session"):
        with patch.object(native.subprocess, "Popen", side_effect=lambda argv, **kw: FakeProcess(argv, mutation)):
            return native.run_worker(self.binary, mode, case, 0, self.config, 0, self.evidence, "mock-source")

    def reject(self, mutation):
        with self.assertRaises((ValidationError, RuntimeError, json.JSONDecodeError)):
            self.run_stream(mutation)
        receipt = json.loads(next(self.evidence.glob("*.receipt.json")).read_text())
        self.assertEqual(receipt["validation"], "FAILED")
        self.assertTrue(receipt["failure"])
        self.assertTrue(next(self.evidence.glob("*.jsonl")).exists())

    def test_valid_worker_exact_phase_sample_matrix(self):
        self.assertEqual(len(self.run_stream()), 21)

    def test_original_wrong_n_missing_terminal_duplicate_ask(self):
        def corrupt(stream, argv):
            asks = [row for row in stream if row.get("phase") == "ask_initial"]
            for index, row in enumerate(stream):
                if row.get("phase") == "tell_terminal":
                    stream[index] = copy.deepcopy(asks[row["sample"]])
                if stream[index].get("type") == "sample":
                    stream[index]["n"] = 9
        self.reject(corrupt)

    def test_wrong_ready_schema_mode_and_extra_fields(self):
        for field, value in (("schema", "PERF002-native/999"), ("allocation_probe", True),
                             ("allocation_probe", 0), ("type", "sample"), ("extra", 1)):
            with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as temp:
                self.evidence = Path(temp)
                self.reject(lambda s, a: s[0].update({field: value}))

    def test_wrong_config_fields_mode_regression(self):
        for field, value in (("n", 9), ("m", 3), ("p", 3), ("seed", 7), ("iterations", 1),
                             ("n", 8.0), ("regression", True), ("regression", 0),
                             ("allocation_probe", True), ("allocation_probe", 0)):
            with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as temp:
                self.evidence = Path(temp)
                self.reject(lambda s, a: s[1].update({field: value}))

    def test_missing_duplicate_extra_and_invalid_samples(self):
        mutations = [lambda s, a: s.pop(1), lambda s, a: s.insert(2, copy.deepcopy(s[1])),
                     lambda s, a: s[1].update(sample=-1), lambda s, a: s[1].update(sample=3),
                     lambda s, a: s[1].update(sample=False), lambda s, a: s[1].update(phase="foreign"),
                     lambda s, a: s[2].update(sample=0), lambda s, a: s.clear(),
                     lambda s, a: s.pop(), lambda s, a: s.append({"type": "done"}),
                     lambda s, a: s.__setitem__(slice(1, -1), [])]
        for index, mutation in enumerate(mutations):
            with self.subTest(index=index), tempfile.TemporaryDirectory() as temp:
                self.evidence = Path(temp)
                self.reject(mutation)

    def test_invalid_metric_and_fingerprint_fields(self):
        bad = [("wall_ns", v) for v in (None, "100", True, -1, 1.5, float("nan"), float("inf"))]
        bad += [("allocation_calls", 0), ("requested_bytes", 0), ("freed_bytes", 0),
                ("peak_live_delta_bytes", 0), ("checksum", "wrong"), ("checksum", 1),
                ("output_count", True), ("output_count", -1), ("value", None),
                ("value", "28"), ("value", True), ("value", float("nan")), ("value", float("inf"))]
        for field, value in bad:
            with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as temp:
                self.evidence = Path(temp)
                self.reject(lambda s, a: s[1].update({field: value}))
        with tempfile.TemporaryDirectory() as temp:
            self.evidence = Path(temp)
            self.reject(lambda s, a: s[1].pop("checksum"))

    def test_invalid_allocation_metrics(self):
        self.binary["path"] = "mock-alloc"
        for field in native.ALLOC_METRICS:
            for value in (None, "3", True, -1, 1.25, float("nan"), float("inf")):
                with self.subTest(field=field, value=value), tempfile.TemporaryDirectory() as temp:
                    self.evidence = Path(temp)
                    with patch.object(native.subprocess, "Popen", side_effect=lambda argv, **kw: FakeProcess(
                            argv, lambda s, a: s[1].update({field: value}))):
                        with self.assertRaises(ValidationError):
                            native.run_worker(self.binary, "alloc", "probe", 0, self.config, 0, self.evidence, "mock")


class OrchestrationChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.evidence = self.root / "evidence"
        self.evidence.mkdir()
        self.binaries = {}
        for mode in ("time", "alloc"):
            path = self.root / f"mock-{mode}"
            path.write_bytes(b"mock executable; no real timing")
            self.binaries[mode] = dict(path=str(path), sha256=native.digest(path))
        self.identity = dict(head="mock-head", tree="mock-tree", branch="mock-branch", status="mock-dirty",
                             files={"mock": "digest"}, source_inventory_sha256="mock-source")
        self.enterContext(patch.object(native, "source_identity", side_effect=lambda: copy.deepcopy(self.identity)))
        self.enterContext(patch.object(native, "contention", return_value={"processes": []}))
        self.enterContext(patch.object(native, "WindowsCounters", side_effect=OSError("mock counters")))
        self.mutation = None
        self.enterContext(patch.object(native.subprocess, "Popen", side_effect=lambda argv, **kw: FakeProcess(argv, self.mutation)))
        native.save(self.evidence / "binaries.json", self.binaries)
        native.save(self.evidence / "source-build.json", self.identity)
        self.argv = ["native_baseline.py", "--evidence", str(self.evidence), "--target", str(self.root / "target"),
                     "--cargo-home", str(self.root / "cargo-home"), "--stage", "measure", "--smoke",
                     "--repeats", "2", "--warmup", "1", "--reps", "3", "--iterations", "2"]

    def main(self):
        with patch.object(native.sys, "argv", self.argv):
            native.main()

    def status(self):
        return json.loads((self.evidence / "measurement-status.json").read_text())

    def archived(self, plan=None, rows=None, trusted=None):
        plan = plan if plan is not None else json.loads((self.evidence / "requested-plan.json").read_text())
        rows = rows if rows is not None else [json.loads(s) for s in (self.evidence / "samples.jsonl").read_text().splitlines()]
        trusted = trusted if trusted is not None else json.loads((self.evidence / "archive-digests.json").read_text())
        return native.validate_archive(rows, plan, self.binaries, "mock-source", self.evidence, trusted)

    def test_positive_main_and_complete_matrix(self):
        self.main()
        self.assertEqual(self.status()["status"], "VERIFIED")
        self.assertEqual(self.status()["requested_workers"], 36)
        self.assertEqual(self.status()["collected_rows"], 192)
        summary, detection = self.archived()
        self.assertEqual(len(detection), 2)
        self.assertEqual(len(summary), 32)

    def test_authoritative_main_rejects_worker_protocol(self):
        self.mutation = lambda s, a: s[1].update(n=9)
        with self.assertRaises(ValidationError):
            self.main()
        self.assertEqual(self.status()["status"], "FAILED")

    def test_authoritative_main_rejects_zero_truncated_and_missing_mode(self):
        actual = native.run_worker
        for variant in ("zero", "truncated", "alloc"):
            with self.subTest(variant=variant), tempfile.TemporaryDirectory() as temp:
                self.evidence = Path(temp)
                native.save(self.evidence / "binaries.json", self.binaries)
                native.save(self.evidence / "source-build.json", self.identity)
                self.argv[2] = str(self.evidence)
                def incomplete(*args):
                    rows = actual(*args)
                    return [] if variant == "zero" or (variant == "alloc" and args[1] == "alloc") else rows[:-1]
                with patch.object(native, "run_worker", side_effect=incomplete), self.assertRaises(ValidationError):
                    self.main()
                self.assertEqual(self.status()["status"], "FAILED")

    def test_authoritative_main_rejects_output_drift(self):
        self.mutation = lambda s, a: s[1].update(checksum="fedcba9876543210") if "alloc" in a[0] else None
        with self.assertRaises(ValidationError):
            self.main()
        self.assertEqual(self.status()["status"], "FAILED")

    def test_authoritative_main_rejects_overlap_noise(self):
        def overlap(stream, argv):
            if "time" in argv[0]:
                for row in stream[1:-1]:
                    row["wall_ns"] = 200
        self.mutation = overlap
        with self.assertRaisesRegex(ValidationError, "noise separation"):
            self.main()
        self.assertEqual(self.status()["status"], "FAILED")

    def test_post_run_revision_dirty_source_and_both_binary_changes(self):
        actual = native.validate_archive
        for field in ("head", "tree", "branch", "status", "files", "source_inventory_sha256", "time", "alloc"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as temp:
                self.evidence = Path(temp)
                native.save(self.evidence / "binaries.json", self.binaries)
                original_identity = copy.deepcopy(self.identity)
                native.save(self.evidence / "source-build.json", self.identity)
                self.argv[2] = str(self.evidence)
                def drift(*args):
                    result = actual(*args)
                    if field in self.binaries:
                        Path(self.binaries[field]["path"]).write_bytes(b"tampered after last worker")
                    else:
                        self.identity[field] = {"changed": "content"} if field == "files" else "changed"
                    return result
                with patch.object(native, "validate_archive", side_effect=drift), self.assertRaisesRegex(ValidationError, "changed"):
                    self.main()
                self.assertEqual(self.status()["status"], "FAILED")
                observed = json.loads((self.evidence / "identity-after-measure.json").read_text())
                self.assertTrue(observed["errors"])
                self.identity = original_identity
                for binary in self.binaries.values():
                    Path(binary["path"]).write_bytes(b"mock executable; no real timing")

    def test_pre_run_revision_change_rejected_before_workers(self):
        self.identity["head"] = "different revision; identical source files"
        with self.assertRaisesRegex(ValidationError, "identity changed"):
            self.main()
        self.assertFalse(list(self.evidence.glob("*.receipt.json")))

    def test_authoritative_main_raw_integrity_even_when_statistics_unchanged(self):
        actual = native.validate_archive
        def tamper(*args):
            raw = next(self.evidence.glob("r0-time-probe*.jsonl"))
            raw.write_text(raw.read_text() + "\n")
            return actual(*args)
        with patch.object(native, "validate_archive", side_effect=tamper), self.assertRaisesRegex(ValidationError, "integrity mismatch"):
            self.main()
        self.assertEqual(self.status()["status"], "FAILED")

    def test_archive_rejects_empty_single_mode_truncated_and_untrusted_inputs(self):
        self.main()
        plan = json.loads((self.evidence / "requested-plan.json").read_text())
        for kwargs in (dict(plan=[]), dict(rows=[]), dict(plan=[w for w in plan if w["mode"] == "time"]),
                       dict(plan=plan[:-1]), dict(trusted={})):
            with self.subTest(kwargs=list(kwargs)), self.assertRaises(ValidationError):
                self.archived(**kwargs)

    def test_receipt_argv_source_binary_config_and_exit_bindings(self):
        self.main()
        receipt_path = next(self.evidence.glob("*.receipt.json"))
        original = json.loads(receipt_path.read_text())
        trust = json.loads((self.evidence / "archive-digests.json").read_text())
        for field, value in (("argv", ["wrong"]), ("binary", {}), ("source_inventory_sha256", "wrong"),
                             ("config", {**original["config"], "seed": 7}), ("exit_code", 1), ("exit_code", False),
                             ("validation", "FAILED"), ("case", "session"), ("repeat", 99)):
            with self.subTest(field=field):
                native.save(receipt_path, {**original, field: value})
                # Trusted fixture mutation tests semantic binding separately from tampering.
                trust[receipt_path.name] = native.digest(receipt_path)
                with self.assertRaises(ValidationError):
                    self.archived(trusted=trust)

    def test_build_boundary_detects_revision_and_previous_binary_drift(self):
        identity = copy.deepcopy(self.identity)
        target = self.root / "build-target"
        calls = []
        def build_result(argv, **kwargs):
            mode = "time" if not calls else "alloc"
            calls.append(mode)
            binary = target / mode / "release/examples" / (native.EXAMPLE + (".exe" if native.os.name == "nt" else ""))
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"mock compiled binary")
            self.identity["head"] = "revision drift with identical files"
            return native.subprocess.CompletedProcess(argv, 0, "", "")
        with patch.object(native.subprocess, "run", side_effect=build_result), self.assertRaisesRegex(ValidationError, "identity changed"):
            native.build(target, self.root / "cargo", self.evidence, identity)
        self.assertEqual(calls, ["time"])
        self.assertTrue((self.evidence / "identity-after-build-time.json").exists())

    def test_second_build_boundary_rechecks_first_binary(self):
        identity = copy.deepcopy(self.identity)
        target = self.root / "build-target"
        calls = []
        def build_result(argv, **kwargs):
            mode = "time" if not calls else "alloc"
            calls.append(mode)
            suffix = native.EXAMPLE + (".exe" if native.os.name == "nt" else "")
            binary = target / mode / "release/examples" / suffix
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b"mock compiled binary")
            if mode == "alloc":
                (target / "time/release/examples" / suffix).write_bytes(b"previous binary changed")
            return native.subprocess.CompletedProcess(argv, 0, "", "")
        with patch.object(native.subprocess, "run", side_effect=build_result), self.assertRaisesRegex(ValidationError, "binary changed: time"):
            native.build(target, self.root / "cargo", self.evidence, identity)
        self.assertEqual(calls, ["time", "alloc"])


if __name__ == "__main__":
    unittest.main()
