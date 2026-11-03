"""PERF002 native runner: stdlib only, external evidence, no fixture writes."""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes as wt
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = "native_perf_baseline"
ENV_KEYS = ("CARGO_HOME", "CARGO_TARGET_DIR", "MATH_E2E_BASELINE_UPDATE",
            "PYTHONDONTWRITEBYTECODE",
            "PERF002_ALLOC_PROBE", "RUSTFLAGS", "CARGO_ENCODED_RUSTFLAGS",
            "RUSTUP_TOOLCHAIN", "CARGO_BUILD_TARGET", "CARGO_PROFILE_RELEASE_OPT_LEVEL",
            "CARGO_PROFILE_RELEASE_LTO", "CARGO_PROFILE_RELEASE_CODEGEN_UNITS",
            "CARGO_PROFILE_RELEASE_DEBUG", "CARGO_INCREMENTAL")

SCHEMA = "PERF002-native/1"
PHASES = {"session": ("session_new", "ask_initial", "evaluator_initial", "tell_initial",
                      "ask_offspring", "evaluator_offspring", "tell_terminal"),
          "probe": ("empty", "probe"),
          **{case: (case,) for case in ("sort", "selection", "lattice", "hv", "igd")}}
CONFIG_KEYS = ("n", "m", "p", "seed", "warmup", "reps", "iterations")
ALLOC_METRICS = ("allocation_calls", "requested_bytes", "freed_bytes", "peak_live_delta_bytes")
SAMPLE_KEYS = {"type", "phase", "sample", "n", "m", "p", "seed", "iterations",
               "regression", "allocation_probe", "wall_ns", "checksum", "output_count",
               "value", *ALLOC_METRICS}


class ValidationError(ValueError):
    """Evidence fails the requested protocol/identity, also under python -O."""


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def worker_id(mode, case, repeat, c, regression):
    return f"r{repeat}-{mode}-{case}-n{c['n']}-m{c['m']}-p{c['p']}-s{c['seed']}-control{regression}"


def worker_argv(binary, case, c, regression):
    return [binary["path"], case] + [str(c[k]) for k in CONFIG_KEYS] + [str(regression), "1"]


def validate_config(c, case, mode, regression):
    require(case in PHASES and mode in ("time", "alloc"), "unknown case/mode")
    require(set(c) == set(CONFIG_KEYS) and all(type(c[k]) is int for k in CONFIG_KEYS), "config integer fields")
    require(2 <= c["n"] <= 256 and 2 <= c["m"] <= 5 and 1 <= c["p"] <= 8 and
            0 <= c["seed"] < 2**64 and 0 <= c["warmup"] <= 5 and
            3 <= c["reps"] <= 31 and 1 <= c["iterations"] <= 128, "config outside native bounds")
    require(type(regression) is int and regression in (0, 1) and
            (not regression or case == "sort"), "invalid regression request")
    require(case != "hv" or (c["n"] <= 32 and c["m"] <= 3), "HV bounds")


def validate_ready(ready, mode):
    require(type(ready) is dict and set(ready) == {"type", "schema", "allocation_probe"}, "ready fields")
    require(ready["type"] == "ready" and ready["schema"] == SCHEMA and
            type(ready["allocation_probe"]) is bool and
            ready["allocation_probe"] == (mode == "alloc"), "ready schema/mode")


def validate_worker_rows(rows, mode, case, c, regression):
    validate_config(c, case, mode, regression)
    expected = {(phase, i) for phase in PHASES[case] for i in range(c["reps"])}
    seen = set()
    for row in rows:
        require(type(row) is dict and set(row) == SAMPLE_KEYS, "sample fields")
        require(row["type"] == "sample" and type(row["phase"]) is str and
                type(row["sample"]) is int, "sample type/phase/index")
        key = (row["phase"], row["sample"])
        require(key in expected and key not in seen, f"unexpected/duplicate phase/sample: {key}")
        seen.add(key)
        for field in ("n", "m", "p", "seed", "iterations"):
            require(type(row[field]) is int and row[field] == c[field], f"wrong config: {field}")
        require(type(row["regression"]) is bool and row["regression"] == bool(regression), "wrong regression")
        require(type(row["allocation_probe"]) is bool and
                row["allocation_probe"] == (mode == "alloc"), "wrong sample mode")
        for field in ("wall_ns", *ALLOC_METRICS):
            active = (mode == "time") if field == "wall_ns" else (mode == "alloc")
            value = row[field]
            require((type(value) is int and value >= 0) if active else value is None,
                    f"invalid metric/null/type: {field}")
        require(type(row["checksum"]) is str and re.fullmatch("[0-9a-f]{16}", row["checksum"]) is not None,
                "invalid output fingerprint")
        require(type(row["output_count"]) is int and row["output_count"] >= 0, "invalid output count")
        require(type(row["value"]) in (int, float) and math.isfinite(row["value"]), "invalid output value")
    require(seen == expected, f"missing phase/sample: {sorted(expected - seen)}")


def read_stream(path, mode, case, c, regression):
    stream = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
    require(len(stream) >= 2, "truncated worker stream")
    validate_ready(stream[0], mode)
    require(stream[-1] == {"type": "done"}, "missing/faulty done handshake")
    validate_worker_rows(stream[1:-1], mode, case, c, regression)
    return stream[1:-1]


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def output(argv, env=None):
    return subprocess.check_output(argv, cwd=ROOT, env=env, text=True, encoding="utf-8").strip()


def source_identity():
    paths = output(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"]).split("\0")
    files = {p: digest(ROOT / p) for p in sorted(paths) if p and (ROOT / p).is_file()}
    packed = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    return {"head": output(["git", "rev-parse", "HEAD"]),
            "tree": output(["git", "rev-parse", "HEAD^{tree}"]),
            "branch": output(["git", "branch", "--show-current"]),
            "status": output(["git", "status", "--porcelain=v1", "--untracked-files=all"]),
            "files": files, "source_inventory_sha256": hashlib.sha256(packed).hexdigest()}


def observe_identity(evidence, label, expected_source, binaries):
    """Persist point observations even on mismatch; no continuous-identity claim."""
    observed = {"utc_ns": time.time_ns(), "source": None, "binaries": {}, "errors": []}
    try:
        observed["source"] = source_identity()
        if observed["source"] != expected_source:
            observed["errors"].append("source HEAD/tree/branch/status/content identity changed")
    except Exception as exc:
        observed["errors"].append(f"source observation failed: {exc}")
    for mode, binary in binaries.items():
        try:
            observed["binaries"][mode] = {"path": binary["path"], "sha256": digest(binary["path"])}
            if observed["binaries"][mode] != binary:
                observed["errors"].append(f"binary changed: {mode}")
        except OSError as exc:
            observed["errors"].append(f"binary observation failed: {mode}: {exc}")
    save(evidence / f"identity-{label}.json", observed)
    require(not observed["errors"], "; ".join(observed["errors"]))
    return observed


class WindowsCounters:
    """Real Win32 process counters; handle held through completion handshake."""
    def __init__(self, pid):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.psapi = ctypes.WinDLL("psapi", use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
        self.kernel.OpenProcess.restype = wt.HANDLE
        self.kernel.CloseHandle.argtypes = [wt.HANDLE]
        self.kernel.GetProcessTimes.argtypes = [wt.HANDLE] + [ctypes.POINTER(wt.FILETIME)] * 4
        self.psapi.GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD]
        self.handle = self.kernel.OpenProcess(0x0410, False, pid)
        if not self.handle:
            raise ctypes.WinError(ctypes.get_last_error())

    def read(self):
        class Memory(ctypes.Structure):
            _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD)] + [
                (name, ctypes.c_size_t) for name in
                ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
                 "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                 "PagefileUsage", "PeakPagefileUsage")]
        times = [wt.FILETIME() for _ in range(4)]
        cpu_ok = self.kernel.GetProcessTimes(self.handle, *[ctypes.byref(t) for t in times])
        mem = Memory()
        mem.cb = ctypes.sizeof(mem)
        mem_ok = self.psapi.GetProcessMemoryInfo(self.handle, ctypes.byref(mem), mem.cb)
        ticks = lambda t: (t.dwHighDateTime << 32) | t.dwLowDateTime
        return {"cpu_ns": (ticks(times[2]) + ticks(times[3])) * 100 if cpu_ok else None,
                "cpu_method": "GetProcessTimes kernel+user; 100ns units, scheduler accounting granularity",
                "peak_working_set_bytes": mem.PeakWorkingSetSize if mem_ok else None,
                "working_set_bytes": mem.WorkingSetSize if mem_ok else None,
                "memory_method": "GetProcessMemoryInfo PeakWorkingSetSize; OS process-lifetime high-water resident working set",
                "cpu_error": None if cpu_ok else "GetProcessTimes unavailable",
                "memory_error": None if mem_ok else "GetProcessMemoryInfo unavailable"}

    def close(self):
        self.kernel.CloseHandle(self.handle)


def contention():
    """Point-in-time process inventory, not a quiet-machine certificate."""
    if os.name != "nt":
        return {"utc_ns": time.time_ns(), "method": "unsupported", "processes": None}
    # Toolhelp uses no shell and reads names/IDs only, never process arguments.
    class Entry(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD),
                    ("th32ProcessID", wt.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
                    ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", wt.LONG),
                    ("dwFlags", wt.DWORD), ("szExeFile", wt.WCHAR * 260)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
    k.CreateToolhelp32Snapshot.restype = wt.HANDLE
    k.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(Entry)]
    k.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(Entry)]
    k.CloseHandle.argtypes = [wt.HANDLE]
    handle = k.CreateToolhelp32Snapshot(2, 0)
    if handle == ctypes.c_void_p(-1).value:
        return {"utc_ns": time.time_ns(), "processes": None, "error": ctypes.get_last_error()}
    names = []
    entry = Entry()
    entry.dwSize = ctypes.sizeof(entry)
    ok = k.Process32FirstW(handle, ctypes.byref(entry))
    while ok:
        name = entry.szExeFile.lower()
        if any(s in name for s in ("cargo", "rustc", "clippy", "mamut", "regression_", "conformance_", "session-")) and name != EXAMPLE + ".exe":
            names.append({"pid": entry.th32ProcessID, "name": name})
        ok = k.Process32NextW(handle, ctypes.byref(entry))
    k.CloseHandle(handle)
    return {"utc_ns": time.time_ns(), "method": "Toolhelp32 names/IDs; point samples can miss transient work", "processes": names}


def build(target, cargo_home, evidence, identity):
    binaries = {}
    for mode in ("time", "alloc"):
        observe_identity(evidence, f"before-build-{mode}", identity, binaries)
        env = os.environ.copy()
        env.update(CARGO_HOME=str(cargo_home), CARGO_TARGET_DIR=str(target / mode), MATH_E2E_BASELINE_UPDATE="0")
        env.pop("PERF002_ALLOC_PROBE", None)
        if mode == "alloc":
            env["PERF002_ALLOC_PROBE"] = "1"
        argv = ["cargo", "build", "--locked", "--offline", "--release", "-p", "mamut-nsga3", "--example", EXAMPLE]
        started = time.time_ns()
        result = subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, text=True, encoding="utf-8")
        (evidence / f"build-{mode}.stdout").write_text(result.stdout, encoding="utf-8")
        (evidence / f"build-{mode}.stderr").write_text(result.stderr, encoding="utf-8")
        save(evidence / f"build-{mode}.json", {"argv": argv, "environment": {k: env.get(k) for k in ENV_KEYS},
                                             "started_ns": started, "ended_ns": time.time_ns(), "exit_code": result.returncode})
        if result.returncode:
            observe_identity(evidence, f"after-build-{mode}", identity, binaries)
        result.check_returncode()
        binary = target / mode / "release" / "examples" / (EXAMPLE + (".exe" if os.name == "nt" else ""))
        binaries[mode] = {"path": str(binary), "sha256": digest(binary)}
        observe_identity(evidence, f"after-build-{mode}", identity, binaries)
    return binaries


def run_worker(binary, mode, case, repeat, c, regression, evidence, identity):
    validate_config(c, case, mode, regression)
    require(type(repeat) is int and repeat >= 0, "invalid repeat")
    name = worker_id(mode, case, repeat, c, regression)
    argv = worker_argv(binary, case, c, regression)
    for suffix in ("jsonl", "receipt.json", "stderr"):
        require(not (evidence / f"{name}.{suffix}").exists(), f"refuse worker evidence overwrite: {name}")
    before = contention()
    started = time.time_ns()
    env = os.environ.copy()
    env["MATH_E2E_BASELINE_UPDATE"] = "0"
    # stdout handshake lets us query actual OS high-water memory while the
    # child is still alive, without estimating RSS from requested allocations.
    proc = None
    counters = None
    rows = []
    raw = []
    initial = final = None
    counter_error = None
    errors = ""
    failure = None
    communicated = False
    try:
        proc = subprocess.Popen(argv, cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8")
        ready = proc.stdout.readline()
        raw.append(ready)
        ready_value = json.loads(ready)
        validate_ready(ready_value, mode)
        if os.name == "nt":
            try:
                counters = WindowsCounters(proc.pid)
            except OSError as exc:
                counter_error = str(exc)
        else:
            counter_error = "OS process CPU/RSS adapter unavailable on this target; no estimate substituted"
        initial = counters.read() if counters else None
        proc.stdin.write("\n")
        proc.stdin.flush()
        for line in proc.stdout:
            raw.append(line)
            row = json.loads(line)
            if row == {"type": "done"}:
                break
            rows.append(row)
        else:
            raise RuntimeError("worker exited without completion handshake")
        final = counters.read() if counters else None
        proc.stdin.write("\n")
        proc.stdin.flush()
        tail, errors = proc.communicate(timeout=30)
        communicated = True
        raw.append(tail)
        require(not tail.strip(), "unexpected output after done")
        if proc.returncode or errors:
            raise RuntimeError(f"worker {name} exit={proc.returncode}: {errors}")
        validate_worker_rows(rows, mode, case, c, regression)
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        if counters:
            counters.close()
        if proc is not None and not communicated:
            if proc.poll() is None:
                proc.kill()
            tail, errors = proc.communicate(timeout=30)
            raw.append(tail)
        (evidence / f"{name}.jsonl").write_text("".join(raw), encoding="utf-8")
        (evidence / f"{name}.stderr").write_text(errors, encoding="utf-8")
        cpu = final["cpu_ns"] - initial["cpu_ns"] if final and final["cpu_ns"] is not None and initial["cpu_ns"] is not None else None
        receipt = {"id": name, "argv": argv, "repeat": repeat, "mode": mode, "config": c,
                   "case": case, "regression": regression, "source_inventory_sha256": identity,
                   "binary": binary, "started_ns": started, "ended_ns": time.time_ns(),
                   "environment": {k: env.get(k) for k in ENV_KEYS},
                   "exit_code": proc.returncode if proc else None,
                   "validation": "FAILED" if failure else "VERIFIED", "failure": failure,
                   "raw_sha256": digest(evidence / f"{name}.jsonl"),
                   "stderr_sha256": digest(evidence / f"{name}.stderr"),
                   "counters_initial": initial, "counters_final": final, "cpu_interval_ns": cpu,
                   "counter_unavailable_reason": counter_error, "contention_before": before, "contention_after": contention(),
                   "cpu_scope": "ready-to-done process CPU: includes preparation, validation, warmup, output, probes; NOT phase CPU",
                   "memory_scope": "process-lifetime OS peak, including startup/setup/warmup/validation; NOT kernel RSS or allocation sum"}
        save(evidence / f"{name}.receipt.json", receipt)
    return [{**r, "receipt": name, "repeat": repeat, "case": case} for r in rows]


def quantile(values, q):
    values = sorted(values)
    index = (len(values) - 1) * q
    lo = int(index)
    hi = min(lo + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (index - lo)


def distribution(values):
    median = statistics.median(values)
    mad = statistics.median(abs(v - median) for v in values)
    return {"n": len(values), "min": min(values), "p10": quantile(values, .1), "median": median,
            "p90": quantile(values, .9), "max": max(values), "mad": mad,
            "relative_mad": mad / median if median else None}


def summarize(rows):
    """Composable statistics only. Authoritative acceptance uses validate_archive."""
    groups = {}
    for r in rows:
        key = tuple(r[k] for k in ("phase", "n", "m", "p", "seed", "regression", "allocation_probe"))
        groups.setdefault(key, []).append(r)
    summary = []
    for key, values in sorted(groups.items()):
        answers = {(v["checksum"], v["output_count"], v["value"]) for v in values}
        require(len(answers) == 1, f"non-repeatable output: {key}")
        item = dict(zip(("phase", "n", "m", "p", "seed", "regression", "allocation_probe"), key))
        item["answer"] = list(next(iter(answers)))
        for field in ("wall_ns", "allocation_calls", "requested_bytes", "freed_bytes", "peak_live_delta_bytes"):
            observed = [v[field] / v["iterations"] if field != "peak_live_delta_bytes" else v[field]
                        for v in values if v[field] is not None]
            item[field] = distribution(observed) if observed else None
        if not key[-1]:
            medians = [statistics.median(v["wall_ns"] / v["iterations"] for v in values if v["repeat"] == rep)
                       for rep in sorted({v["repeat"] for v in values})]
            item["repeat_medians_ns"] = medians
            item["between_repeat_relative_span"] = ((max(medians) - min(medians)) / statistics.median(medians)
                                                    if statistics.median(medians) else None)
        summary.append(item)
    # Time and allocation builds must agree on all output fingerprints/metadata.
    pairs = {}
    for item in summary:
        key = tuple(item[k] for k in ("phase", "n", "m", "p", "seed", "regression"))
        if key in pairs:
            require(item["answer"] == pairs[key], "time/allocation output mismatch")
        pairs[key] = item["answer"]
    return summary


def detect(summary):
    controls = [s for s in summary if s["regression"]]
    results = []
    for changed in controls:
        base = next(s for s in summary if not s["regression"] and
                    all(s[k] == changed[k] for k in ("phase", "n", "m", "p", "seed", "allocation_probe")))
        require(base["answer"] == changed["answer"], "positive control changed answers")
        alloc = changed["allocation_probe"]
        metric = "requested_bytes" if alloc else "wall_ns"
        a, b = base[metric], changed[metric]
        result = {"mode": "alloc" if alloc else "time", "metric": metric,
                  "baseline": a, "control": b, "same_answer": True,
                  "median_ratio": b["median"] / a["median"] if a["median"] else None,
                  "detected": b["p10"] > a["p90"],
                  "policy": "control p10 > baseline p90; descriptive fixed-workload control only, never a universal budget"}
        if alloc:
            result["additional_calls_per_operation"] = changed["allocation_calls"]["median"] - base["allocation_calls"]["median"]
            result["additional_requested_bytes_per_operation"] = b["median"] - a["median"]
        results.append(result)
    return results


def suite(smoke):
    if smoke:
        return [(case, 8, 2, 2, 42) for case in ("probe", "sort", "selection", "lattice", "hv", "igd", "session")]
    cases = [("probe", 8, 2, 2, 42)]
    cases += [(case, n, m, 4, 42) for case in ("sort", "selection", "session") for n in (32, 96) for m in (2, 3)]
    cases += [(case, n, m, 4, 42) for case in ("hv", "igd") for n in (8, 16, 32) for m in (2, 3)]
    cases += [("lattice", 8, m, p, 42) for m in (2, 3, 5) for p in (2, 4, 6)]
    cases += [("session", 32, 3, 4, 7)]
    return cases


def expected_plan(smoke, repeats, warmup, reps, iterations):
    """Freeze requested coverage before spawning workers, never infer it from rows."""
    require(type(smoke) is bool and type(repeats) is int and 2 <= repeats <= 5, "invalid suite/repeats")
    plan = []
    for repeat in range(repeats):
        for mode in ("time", "alloc"):
            requests = [(case, n, m, p, seed, 0) for case, n, m, p, seed in suite(smoke)]
            requests += [("sort", 96, 3, 4, 123, control)
                         for control in ((0, 1) if repeat % 2 == 0 else (1, 0))]
            for case, n, m, p, seed, regression in requests:
                c = dict(n=n, m=m, p=p, seed=seed, warmup=warmup, reps=reps, iterations=iterations)
                validate_config(c, case, mode, regression)
                plan.append(dict(id=worker_id(mode, case, repeat, c, regression), mode=mode,
                                 case=case, repeat=repeat, config=c, regression=regression))
    return plan


def validate_archive(rows, plan, binaries, source_sha256, evidence, trusted_digests):
    """Validate a complete requested matrix using an explicitly trusted digest map.

    The caller retains that map at collection time or supplies a separately frozen
    historical manifest. Rehashing the archive to manufacture its own trust anchor
    is not verification. No signature or resistance to joint log/manifest edits.
    """
    require(bool(plan) and set(binaries) == {"time", "alloc"}, "empty plan/missing build counterpart")
    expected_ids = {w["id"] for w in plan}
    require(len(expected_ids) == len(plan), "duplicate requested worker")
    require({w["mode"] for w in plan} == {"time", "alloc"} and
            any(w["case"] == "probe" for w in plan), "plan lacks modes/probe")
    require({p.name for p in evidence.glob("*.receipt.json")} ==
            {f"{name}.receipt.json" for name in expected_ids}, "missing/extra worker receipts")

    def trusted_read(name):
        require(name in trusted_digests, f"missing trusted digest: {name}")
        path = evidence / name
        require(digest(path) == trusted_digests[name], f"archive integrity mismatch: {name}")
        return path

    aggregate = [json.loads(line) for line in trusted_read("samples.jsonl").read_text(encoding="utf-8").splitlines()]
    require(rows == aggregate, "aggregate argument/file mismatch")
    raw_rows = []
    paired = {}
    for worker in plan:
        name, mode, case, repeat, c, regression = (worker[k] for k in
                                                 ("id", "mode", "case", "repeat", "config", "regression"))
        validate_config(c, case, mode, regression)
        require(name == worker_id(mode, case, repeat, c, regression), "plan ID mismatch")
        receipt = json.loads(trusted_read(f"{name}.receipt.json").read_text(encoding="utf-8"))
        for key, value in worker.items():
            require(json.dumps(receipt.get(key), sort_keys=True) == json.dumps(value, sort_keys=True),
                    f"receipt request mismatch: {name}/{key}")
        require(receipt["argv"] == worker_argv(binaries[mode], case, c, regression) and
                receipt["binary"] == binaries[mode] and
                receipt["source_inventory_sha256"] == source_sha256 and
                type(receipt["exit_code"]) is int and receipt["exit_code"] == 0 and
                receipt.get("validation", "VERIFIED") == "VERIFIED" and not receipt.get("failure"),
                f"receipt argv/binary/source/exit mismatch: {name}")
        raw = trusted_read(f"{name}.jsonl")
        if "raw_sha256" in receipt:
            require(receipt["raw_sha256"] == trusted_digests[raw.name], "receipt/raw digest mismatch")
            stderr = trusted_read(f"{name}.stderr")
            require(receipt["stderr_sha256"] == trusted_digests[stderr.name] and
                    not stderr.read_text(encoding="utf-8"), "worker stderr mismatch/nonempty")
        samples = read_stream(raw, mode, case, c, regression)
        for row in samples:
            raw_rows.append({**row, "receipt": name, "repeat": repeat, "case": case})
            key = (repeat, case, *[c[k] for k in CONFIG_KEYS], regression, row["phase"], row["sample"])
            answers = paired.setdefault(key, {})
            require(mode not in answers, "duplicate matrix sample")
            answers[mode] = (row["checksum"], row["output_count"], row["value"])
    # Exact list equality also prevents aggregate duplication, relabeling or omission.
    require(raw_rows == rows, "requested raw/aggregate coverage mismatch")
    require(bool(paired) and all(set(v) == {"time", "alloc"} and v["time"] == v["alloc"]
                                for v in paired.values()), "missing time/alloc counterpart or output drift")
    summary = summarize(rows)
    for s in summary:
        if s["allocation_probe"] and s["phase"] == "probe":
            for metric, expected in (("allocation_calls", 2), ("requested_bytes", 192),
                                     ("freed_bytes", 64), ("peak_live_delta_bytes", 128)):
                require(s[metric]["min"] == s[metric]["max"] == expected, f"allocator probe: {metric}")
        if s["allocation_probe"] and s["phase"] == "empty":
            require(all(s[field]["max"] == 0 for field in ALLOC_METRICS), "empty allocation probe")
    detection = detect(summary)
    require(len(detection) == 2 and {d["mode"] for d in detection} == {"time", "alloc"} and
            all(d["detected"] for d in detection),
            "controlled regression below observed noise separation; retain raw evidence, no PASS")
    return summary, detection


def measure(plan, binaries, identity, evidence):
    """Authoritative orchestration; partial runs have raw receipts but never success."""
    rows = []
    trusted = {}
    failure = None
    try:
        observe_identity(evidence, "before-measure", identity, binaries)
        last_repeat = None
        for w in plan:
            if w["repeat"] != last_repeat:
                waits = []
                for _ in range(10):
                    state = contention()
                    waits.append(state)
                    if state["processes"] is None or not any(
                            any(s in x["name"] for s in ("rustc", "cargo", "clippy")) for x in state["processes"]):
                        break
                    time.sleep(1)
                save(evidence / f"r{w['repeat']}-contention-wait.json", waits)
                last_repeat = w["repeat"]
            rows += run_worker(binaries[w["mode"]], w["mode"], w["case"], w["repeat"],
                               w["config"], w["regression"], evidence, identity["source_inventory_sha256"])
            # Retain digests at the collection boundary, before later validation.
            for suffix in ("jsonl", "receipt.json", "stderr"):
                name = f"{w['id']}.{suffix}"
                trusted[name] = digest(evidence / name)
        aggregate = evidence / "samples.jsonl"
        aggregate.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
        trusted[aggregate.name] = digest(aggregate)
        save(evidence / "archive-digests.json", trusted)
        summary, detection = validate_archive(rows, plan, binaries, identity["source_inventory_sha256"], evidence, trusted)
        save(evidence / "summary.json", summary)
        save(evidence / "controlled-regression.json", detection)
    except Exception as exc:
        failure = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        try:
            observe_identity(evidence, "after-measure", identity, binaries)
        except Exception as exc:
            failure = (failure + "; " if failure else "") + f"{type(exc).__name__}: {exc}"
            raise
        finally:
            save(evidence / "measurement-status.json", {"status": "FAILED" if failure else "VERIFIED",
                                                       "failure": failure, "requested_workers": len(plan),
                                                       "collected_rows": len(rows)})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--target", type=Path, required=True)
    p.add_argument("--cargo-home", type=Path, required=True)
    p.add_argument("--stage", choices=("build", "measure", "all"), default="all")
    p.add_argument("--smoke", action="store_true")
    p.add_argument("--repeats", type=int, default=3)
    p.add_argument("--warmup", type=int, default=2)
    p.add_argument("--reps", type=int, default=7)
    p.add_argument("--iterations", type=int, default=16)
    a = p.parse_args()
    plan = expected_plan(a.smoke, a.repeats, a.warmup, a.reps, a.iterations)
    for path in (a.evidence, a.target):
        require(not path.resolve().is_relative_to(ROOT), "evidence/target must be external")
    # A unique fresh output directory prevents accidental evidence overwrite.
    a.evidence.mkdir(parents=True, exist_ok=True)
    if a.stage in ("build", "all"):
        require(not any(a.evidence.iterdir()), "use a fresh evidence directory")
        identity = source_identity()
        save(a.evidence / "source-build.json", identity)
        machine = {"platform": platform.platform(), "machine": platform.machine(), "processor": platform.processor(),
                   "logical_cpus": os.cpu_count(), "rustc": output(["rustc", "-Vv"]), "cargo": output(["cargo", "-V"]),
                   "rustup_targets": output(["rustup", "target", "list", "--installed"]),
                   "profile": "release; Cargo default opt-level=3 unless explicit recorded environment override",
                   "python": platform.python_version(), "utc_ns": time.time_ns()}
        if os.name == "nt":
            machine["windows_hardware"] = output(["powershell", "-NoProfile", "-Command",
                "[pscustomobject]@{cpu=@(Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed);ram=(Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory;os=(Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber)} | ConvertTo-Json -Depth 4"])
        save(a.evidence / "machine.json", machine)
        binaries = build(a.target, a.cargo_home, a.evidence, identity)
        save(a.evidence / "binaries.json", binaries)
        observe_identity(a.evidence, "after-build", identity, binaries)
    if a.stage == "build":
        return
    require(not (a.evidence / "run.json").exists() and not list(a.evidence.glob("*.receipt.json")),
            "use a fresh measurement evidence directory")
    binaries = json.loads((a.evidence / "binaries.json").read_text(encoding="utf-8"))
    identity = json.loads((a.evidence / "source-build.json").read_text(encoding="utf-8"))
    require(set(binaries) == {"time", "alloc"}, "missing build counterpart")
    save(a.evidence / "requested-plan.json", plan)
    save(a.evidence / "run.json", {"argv": sys.argv,
                                   "environment": {k: os.environ.get(k) for k in ENV_KEYS},
                                   "source_inventory_sha256": identity["source_inventory_sha256"],
                                   "rng": "MamutRng mamut.chacha20-std v1; root Seed::from_u64; session child generation index, legacy draws unchanged",
                                   "math_verify": "OFF", "suite": suite(a.smoke),
                                   "plan_sha256": digest(a.evidence / "requested-plan.json"),
                                   "trust_policy": "collection-time digests; retain manifest independently for later archive verification"})
    measure(plan, binaries, identity, a.evidence)
    print("VERIFIED: requested matrix, receipts, fingerprints, probes, controls and point identities; independent review pending")


if __name__ == "__main__":
    main()
