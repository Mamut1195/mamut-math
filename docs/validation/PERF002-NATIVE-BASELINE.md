# PERF002 native pre-boundary baseline

This is the reusable native subset for PERF-001 and later before/after boundary
measurements. It uses the shipping checked public imports in `mamut_nsga3` and
the actual `Nsga3Session`, never the historical test harness. Algorithms,
default RNG, public contracts, fixtures and numerical acceptance bands are
unchanged. The integrated starting point is commit
`44ee70229b93ab4af65839546cd24e1b14e72c9c`, tree
`aeecebc69b10c581bf07d1b055e0d22b85af70f1`. New sibling SAFE opt-ins are absent.
This is a candidate with MATH_VERIFY OFF, not ticket closure, a new stochastic
quality certification, a release gate, or a second performance framework.

## Run and identities

Python is an offline evidence runner, never a production dependency. Rust uses
only existing crates and std, with an implicit Cargo example and no manifest
changes. Choose fresh external evidence/target directories; do not put outputs
or universal timing budgets in the repository.

```powershell
$env:CARGO_HOME = 'C:/Users/Jonnathan/AppData/Local/Mamut/proofs/MATH-E2E-001/resume-20261102/cargo-home'
$env:CARGO_TARGET_DIR = '<external-unique-target>/gates'
$env:MATH_E2E_BASELINE_UPDATE = '0'
$env:PYTHONDONTWRITEBYTECODE = '1'
cargo fmt --all -- --check
cargo check --locked --offline --workspace --all-targets
cargo clippy --locked --offline --workspace --all-targets -- -D warnings
cargo test --locked --offline --workspace
python -m unittest discover -s scripts/performance -p 'test_*.py' -v
python -O -m unittest discover -s scripts/performance -p 'test_*.py' -v
python scripts/performance/native_baseline.py --cargo-home $env:CARGO_HOME --target '<external-unique-target>' --evidence '<external-evidence>' --stage build
python scripts/performance/native_baseline.py --cargo-home $env:CARGO_HOME --target '<external-unique-target>' --evidence '<external-evidence>' --stage measure --repeats 3 --warmup 2 --reps 7 --iterations 16
```

Build finishes before measuring. `--smoke --repeats 2 --warmup 1 --reps 3
--iterations 2` uses the same instruments with small workloads. Split build and
measure stages permit other workers to finish compilation. The runner makes
up to ten one-second observations before each repeat when cargo/rustc/clippy
processes are present, then proceeds with explicit contention records.

`source-build.json` inventories SHA-256 of every tracked/untracked nonignored
source file, including dirty instrumentation, plus HEAD/tree/branch/status.
The canonical sorted JSON file map is itself SHA-256 hashed. Each worker's
receipt binds this source identity to binary SHA-256, full argv, config, repeat,
timestamps, exit and counter method. `build-*.json` records build argv and an
explicit nonsecret environment allowlist. `machine.json` records compiler,
target inventory, CPU, cores, RAM, OS and profile. The base SHA alone is never
the identity of an instrumented run. Source and binary hashes must still match
before/after measurement. Build binaries are native release profile, Cargo
defaults (opt-level 3), with any inherited profile/RUSTFLAGS overrides recorded.

`identity-before-build-*.json`, `identity-after-build-*.json` and
`identity-after-build.json` record source identity and the binaries available at
each build boundary. `identity-before-measure.json` and
`identity-after-measure.json` compare the complete HEAD/tree/branch/status/file
map and both actual executable SHA-256 values, including after the last worker.
The after-measure observation also runs on worker/analysis failure. These are
point observations: they cannot prove uninterrupted identity, transient edits
restored between observations, or compiler provenance from binary bytes alone.

### Protocol, complete coverage and archive trust

Before workers start, `requested-plan.json` freezes the requested suite,
configurations, repeats, both modes and the two controlled-sort requests per
mode/repeat. `run.json` records its digest. Expected coverage never comes from
worker-reported configuration or the rows supplied to the analyzer. Ready must
declare exactly schema `PERF002-native/1` and the requested allocation mode.
Each worker must emit exactly the requested phases, each with unique integer
sample indices `0..reps-1`: session has `session_new`, `ask_initial`,
`evaluator_initial`, `tell_initial`, `ask_offspring`, `evaluator_offspring`,
`tell_terminal`; probe has `empty` and `probe`; kernels have their case name.
Every row's N/M/p/seed/iterations, boolean regression/mode, fingerprint syntax,
output count and finite scalar are checked. Active metrics are nonnegative
integers, and inactive metrics must be null. Extra/missing fields, malformed
handshakes, trailing output, duplicate/missing/unexpected phases or samples,
stderr and nonzero exits fail. Warmup/reps are bound by requested argv and the
expected index matrix; the unchanged native stream does not independently echo
warmup. Python validation uses explicit exceptions and remains active under `-O`.

`validate_archive` is the complete acceptance path used by authoritative
`main`/`measure`. It requires every requested receipt/raw stream, exact argv,
source/binary/config/repeat bindings, raw-to-aggregate equality and a time/alloc
counterpart with equal answers for every sample. Probe values must hold for
every observation. Repeat fingerprints and control answers must agree, and
both controls must separate under the existing descriptive policy. `summarize`
alone is a composable statistical helper: empty/partial inputs are possible and
its result is never complete-archive acceptance.

Raw stdout and stderr plus failure receipts remain when a worker is rejected.
`measurement-status.json` records VERIFIED only after complete validation and
the post-measure identity check; exceptions make the CLI exit nonzero. Partial
raw files or even a generated summary are not success. Fresh evidence directories
are required; failed runs are retained and cannot be silently overwritten.

`archive-digests.json` retains raw/receipt/stderr digests captured at collection
boundaries and the aggregate digest. The validator requires an explicit trusted
digest map; merely recalculating matching statistics is insufficient. During a
run the in-memory collection map is the trust anchor. For later verification,
retain the manifest/plan/source/binary records independently and trust that frozen
reference explicitly. These local hashes are not signatures or tamper-proof logs;
joint alteration of an archive and its alleged trust anchor is outside this
guarantee. A historical r0 archive may be checked with its separately frozen
manifest, original requested plan and original r0 source/binary identities.
Such a check does not relabel its measurements as corrected-candidate execution,
nor invent historical post-run identity observations or validation receipts.

## Workloads and output checks

Default sweeps are bounded: population 32/96, objective count 2/3, metric front
size 8/16/32, lattice dimensions 2/3/5 and divisions 2/4/6. Session also runs
seed 7, main sweep seed 42, controlled sort seed 123. Every public call uses
the current default MamutRng v1 contract where applicable; no RNG replacement
or retuning occurs. The synthetic one-variable evaluator returns
`[x, 1-x, 0.5, ...]`, all minimized and feasible. It is a workload, not a
domain model. No meaningful engineering quality claim follows from it.

Each operation is repeated at fixed config after warmup. Every invocation is
checked outside timing, with FNV-1a 64-bit output fingerprint (noncryptographic),
output count and scalar metadata emitted per sample. Same answers are required
across iterations, warmups, repeats, timed/allocation builds and positive control.
FNV pins repeatability; analytical assertions and existing regression tests
provide the correctness evidence. Fingerprints alone are not an oracle.

- Sort: analytical tradeoff line, exactly one front in original index order.
- Environmental selection: same nondominated line, partial-front niching,
  exact survivor count, unique in-range indices and deterministic order.
  There is no new independent oracle for the exact niching choice here.
- Lattice: binomial cardinality, unique vectors, nonnegative components,
  correct arity and simplex sum within 1e-12.
- Exact HV: tradeoff staircase union integrated independently over 2D strips;
  constant extra axes extrude it. Front size <=32 and dimension <=3; analytical
  absolute check 1e-11, not a modification to existing acceptance bands.
- IGD+: line shifted by 1/8 on every axis against the original optimal line,
  analytical value `sqrt(M)/8`, absolute check 1e-12. A performance check on
  this synthetic front is not certification on the historical corpus.
- Session: constructor, initial/offspring `ask`, initial/offspring evaluator,
  initial `tell` (offspring production), terminal `tell` (2N pool selection).
  Preparation replays the first generation outside timing for terminal phases.
  Positional public ask/tell completes one offspring generation. Checks enforce
  bounded candidates, objective shape/values, feasibility, evaluation count N/2N,
  generation 1, unique selected indices, no failure, budget exhaustion and empty
  terminal ask. Survivor objective values are not publicly exposed by this
  session; progress/selection metadata does not certify final-front quality.

CLI: `case n m p seed warmup reps iterations regression handshake`. Hard limits
are N=2..256, M=2..5, p=1..8, warmup=0..5, reps=3..31, iterations=1..128;
HV additionally N<=32 and M<=3. Regression=1 is restricted to sort. Direct runs
use handshake=0; runner uses 1 for ready/done rendezvous with OS counters.

## What is measured

**Elapsed time:** timing binary builds with `PERF002_ALLOC_PROBE` absent.
Its allocator forwarding has compile-time false counter branches: no atomic
counter loads/increments inside timed library calls. `Instant` brackets each
public operation with black-box inputs/outputs, summing per-invocation elapsed
nanoseconds per sample. Input setup, validation, fingerprints, formatting and
output destruction occur outside the timed region. Destruction of internal
temporaries/consumed tell outcomes belongs to the public call. Session constructor
config is moved into `new`. Timer/black-box overhead remains; `empty` reports
it without subtracting an estimate. Kernel CPU is not inferred from wall time.

**Allocations:** second release binary builds with compile-time
`PERF002_ALLOC_PROBE=1`, separate target and binary identity. Its timings are
deliberately emitted as null. The example-only global allocator forwards the
original pointer/layout/size exactly once to `System`. Successful alloc,
alloc_zeroed and realloc requests count once; realloc requested bytes are the
full new requested size and the old requested size is counted as freed.
Requested bytes are cumulative traffic, not retained memory, actual heap size,
RSS, or allocator overhead. Counting is active only across the public call.
`peak_live_delta_bytes` is the largest positive net live requested-byte change
relative to the region start, maximum over invocations, never an absolute heap
peak. Deallocating input allocated outside the region can make live delta
negative. System realloc's internal transient copies and direct OS allocations
are invisible. Single-thread execution is required. Atomic counters and OS
allocator effects perturb the allocation binary, so it is not the timing source.

The small known probe checks 64-byte alloc then 128-byte realloc: two successful
requests, 192 requested bytes, 64 freed inside, 128 peak delta; final output
drop outside. A zeroed 256-byte allocation/drop checks alloc_zeroed/dealloc.
Empty checks zero requests. Forwarding is the only Rust unsafe code added,
confined to example support, with explicit safety invariant; neither library's
`forbid(unsafe_code)` changes. No Miri/sanitizer/failed-allocation simulation
is claimed. Allocator ABI safety and allocation behavior remain review items.

**CPU and peak memory:** Windows runner holds an OpenProcess handle while the
child pauses at done. GetProcessTimes kernel+user difference from ready to done
is actual process CPU, including warmup, preparation, validation and output;
it is not phase CPU. 100ns storage units do not imply 100ns accounting resolution;
short runs may report zero or quantized CPU. GetProcessMemoryInfo
PeakWorkingSetSize is the real process-lifetime high-water resident working set,
including startup/setup/checks/warmup. Current WorkingSetSize is also archived.
Process peaks are per fresh worker/config, never a per-kernel RSS claim. Windows
API failure or other OS yields null with explicit reason; no invented estimates.
The Rust elapsed/allocation suite is portable, but only Windows OS-counter
adapter is supplied. Other OS/targets and MSRV runtime are not validated by a
current-host run. No sampling profiler, cache misses, energy, GPU, WASM or parallel
acceptance is claimed.

## Noise, controlled regression and future reuse

`samples.jsonl` and individual stdout files preserve raw sample totals and
iteration count; divide totals by iterations for per-call values. Summary uses
min, p10, median, p90, max, MAD/median and each repeat's median/span. Memory/CPU
are in individual process receipts. Toolhelp process names/IDs before/after each
worker and bounded pre-repeat observations identify possible cargo/test workers.
These snapshots miss transient work and do not observe all competing CPU/I/O,
thermal, frequency or scheduler effects. No quiet-machine precision is asserted.

The positive control at fixed N=96/M=3/p=4/seed=123 performs seven discarded
extra public sorts plus one explicit initialized 64KiB allocation, then returns
the ordinary eighth sort answer. Production kernels/expected answers stay
unchanged. Baseline/control order alternates across repeats. Detection requires
control p10 > baseline p90 for elapsed time and requested bytes, with identical
output metadata. Actual ratios and allocation deltas are computed from raw
measurements. Overlap fails detection rather than inventing a ratio. This
descriptive policy only demonstrates sensitivity to this deliberate regression;
it is not an inferential test or a general regression threshold. No universal
budget follows from these shared-machine observations.

Future boundary changes rerun this same native subset with their own frozen
source/build/config identities and output checks, preserving this pre-change
archive. PERF-001 may extend this runner for its authorized targets. This ticket
does not implement a boundary change, additional backend, optimization or V0.4 gate.
Independent review, integration, Notion and closure remain primary-owned.
