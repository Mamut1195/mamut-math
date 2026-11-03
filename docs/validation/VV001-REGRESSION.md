# MATH-VV-001 — NSGA-III parity and quality regression suite

This document maps the VV-001 regression suite: its five evidence categories
(A..E), the fast and slow lanes, the machine-readable reports, and what each
gate protects. It is the human-readable companion to the executable tests under
`crates/mamut-nsga3/tests/` and the fixture
`crates/mamut-nsga3/tests/fixtures/regression/baseline_quality.json`.

> **EVD002 applicability.** The current-use reporting instructions below describe
> the EVD002 candidate and apply when its reporting code and runner are present
> together with this document. This documentary delta alone does not add that
> implementation to an older checkout or establish candidate acceptance.
> Historical VV001 `/1` reports and frozen fixture provenance retain their
> original meaning; see [Reports](#reports).

> **Legacy parity vs conformance.** Category A is a *same-build determinism*
> lane, not a correctness proof. The verbatim semantic distinction is:
>
> **legacy parity means we preserve what we decided to preserve, NOT mathematical authority**
>
> The mathematical expected values are the external fixtures: the NSGA-002 ported
> goldens (frozen Hydraulics SHA `6db4862d7a4035de8d494cdc62607b12b4edb103`) and
> the NSGA-004 oracle JSONs (`pymoo_dtlz_oracle.json`, `component_oracle.json`).
> Category A answers "did the code change between builds?"; the conformance
> categories (B/C) own "is the algorithm right against an independent oracle?".

## Categories A..E

| Tag | Category | Owns | Executable evidence |
|---|---|---|---|
| **Category A** | Legacy parity | Same-build bit-exact seed replay + frozen provenance | `tests/regression_legacy_parity.rs` (reuses NSGA-002 `ported_golden.rs`/`scripted_parity.rs`/`session.rs`) |
| **Category B** | Component fixtures parity old↔new | Component kernels vs DEAP/independent oracles; certified DTLZ7 reference | existing `conformance_components.rs`, `ported_golden.rs`; slow: `certified_dtlz7_checks()` |
| **Category C** | Stochastic quality from the baseline distribution | HV/IGD+ distribution vs pre-registered oracle bands | `tests/regression_quality_fast.rs` (fast), `tests/regression_quality_slow.rs` (slow) |
| **Category D** | Machine-readable regression report | `VV001RegressionReport/2` partial-fragment schema, fixture SHA-256 registry | `tests/regression_report.rs` |
| **Category E** | Corruption / sensitivity | Gate sensitivity to corrupted components and to flipped pins | existing `conformance_corruption.rs`; `tests/regression_corruption_sensitivity.rs` |

### Category A — self-generated hashes are determinism pins only

`LEGACY_EXPECTED_HASHES` in `tests/support/regression.rs` are SHA-256 digests of a
canonical byte trace produced by the crate itself
(`init_population -> evaluate -> sbx_crossover -> polynomial_mutation ->
select_environmental` under the frozen `MamutRng`). Per ticket note (i), those
expected values are **self-generated same-build determinism regression pins**.
They are acceptable for category A *only* in that role. Any claim of mathematical
validity continues to trace to the external fixtures listed above. The
seed set is the ticket slice `0..=3` plus the frozen NSGA-002 seeds
`{1, 7, 42, 99, 100, 123}`.

## Lanes and commands

Run commands from the repository root. The FAST/SLOW Cargo commands execute local
tests and emit partial Rust report fragments; they do not create the authoritative
EVD002 execution envelope.

### EVD002 executed evidence

Use the candidate's [EVD002 entrypoint and supported environment](EVD002-REPORT-TRUTH.md)
for execution evidence. It requires an absolute private offline `CARGO_HOME`,
the supported rustup toolchain selection, no inherited `GIT_*` variables (even
empty ones), and no unsupported Cargo/Rust configuration or selection overrides.
The linked entrypoint documents the full restrictions and provenance limits.
Choose a fresh external report path for every invocation; existing reports are
refused rather than overwritten. For example, in that prepared environment:

```powershell
$evdRun = Join-Path ([System.IO.Path]::GetTempPath()) ("mamut-evd002-" + [guid]::NewGuid().ToString("N"))
python scripts/validation/evd002_verify.py --target-root "$evdRun/target" --report "$evdRun/report.json" --profile release
```

The runner creates the external target root and a unique target subdirectory,
forces `MATH_E2E_BASELINE_UPDATE=0`, builds with `--locked --offline`, and executes
the selected test binaries. Read the requested `report.json` (`MAMUT-EVD002/1`),
its executed outcomes, receipts and aggregate result. Missing/failed required
checks, identity or integrity failures prevent a complete PASS and return
nonzero. Report creation can itself fail; a missing report is not success.
This is historical test-local harness evidence, not VV005 public-session quality
certification or overall EVD002 acceptance.

### FAST lane (every commit / PR)

```text
cargo test --locked --offline --workspace
```

Runs all existing suites plus:

* `regression_legacy_parity.rs` (Category A);
* `regression_quality_fast.rs` (Category C fast slice: DTLZ2 `seeds 0..=1`,
  exact `1e-12` same-build replay and band check);
* `regression_report.rs` (Category D; writes `target/vv001_fast_report_v2.json`);
* `regression_corruption_sensitivity.rs` (Category E).

### SLOW lane (explicit, not in the default run)

```text
cargo test --locked --offline -p mamut-nsga3 --test regression_quality_slow -- --ignored --list
```

Inspect the list to confirm only verification is selected, then run the exact test:

```text
cargo test --locked --offline -p mamut-nsga3 --test regression_quality_slow -- --ignored --exact full_corpus_bands_and_certified_reference
```

The slow test is annotated `#[ignore = "..."]`. `#[ignore]` is the mechanism by
which the default `cargo test --workspace` **compiles but does not execute** it
(cargo reports it as `ignored`); this is the first `#[ignore]` use in the
repository, chosen precisely so the slow lane cannot silently join the default
run. The slow lane runs the full frozen `seeds 0..=7` DTLZ1/2/7 corpus against
the pymoo oracle bands, the DTLZ2 strict band, the NSGA-004 certified DTLZ7
reference at full `n_per_interval` resolution, and writes
`target/vv001_slow_report_v2.json` after its assertions succeed. The slow binary
contains only verification.
The former ignored `regenerate_baseline_quality_fixture` test has been removed:
it was selected by the broad `--ignored` command and could overwrite the very
reference being verified. No fixture generator is compiled into test support.

Workspace-wide ignored verification is also fixture-read-only. Inventory before
execution:

```text
cargo test --locked --offline --workspace -- --ignored --list
```

Inspect the inventory for generators before executing the broad selector:

```text
cargo test --locked --offline --workspace -- --ignored
```

All verification commands above read committed numerical references. Rust report
fragments are written under `CARGO_TARGET_DIR` when set, otherwise the repository's
`target/`. The EVD002 runner sets its unique external target directory and records
it in the envelope's `target` field. Fixtures, oracles and goldens must remain
byte-identical.

### Separate draft regeneration (never verification)

From the repository root, choose a **new** directory under the system temporary
directory, outside the repository, and pass it explicitly:

```powershell
python scripts/oracles/regenerate_baseline_quality.py --output "$env:TEMP/mamut-vv001-draft"
```

This is the supported provenance entrypoint. It runs the implicit Cargo example
`baseline_quality_draft` with locked/offline dependencies. The example only
emits computed JSON to stdout; no Rust test calls it or writes a reference.
The Python wrapper creates `baseline_quality.json` and `provenance.json` in the
new temporary directory, refusing repository destinations and existing drafts.
No manifest or dependency changes are needed.

The bundle is `DRAFT_REQUIRES_HUMAN_REVIEW`, never a verification reference. It
records inputs and seeds, current Python/Cargo/Rust versions, exact command,
HEAD/tree/branch/dirty state and raw content identity (including untracked
source), raw fixture/input digests and the actual draft artifact digest. It
rejects a source change during generation. Historical pymoo/DEAP attribution
and the original VV-001 sensitivity ledger are explicitly historical; neither
Python oracles nor mutation experiments are re-executed by this Rust generator.
The registry rows use the existing comparison policy below; the provenance
artifact/input/source digests always describe actual raw bytes.

Generation can demonstrate recomputability/provenance only. It provides no new
mathematical certification and cannot make a failing verification pass. Any
future adoption requires separate human review of outputs and provenance; this
ticket adopts nothing. Independent Python oracle generation follows the same
draft-only separation in [`scripts/oracles/README.md`](../../scripts/oracles/README.md).

## Reports

| Producer | Path | Schema and meaning |
|---|---|---|
| EVD002 runner | The fresh external path passed to `--report` | `MAMUT-EVD002/1`, authoritative executed envelope |
| Fast test | `target/vv001_fast_report_v2.json` | `VV001RegressionReport/2`, partial fragment |
| Slow test | `target/vv001_slow_report_v2.json` | `VV001RegressionReport/2`, partial fragment |

The two Rust paths use `CARGO_TARGET_DIR` instead of `target/` when set, including
the external directory recorded by the EVD002 runner. Those fragments contain
only their locally computed gate information. Unsupplied suite outcomes remain
`NOT_RUN`; even a slow fragment written after successful test assertions does
not receive that test's executed full-corpus outcome. Structural A..E coverage
does not mean that every required suite ran or passed.

Each `/2` fragment records `code_sha` as
`UNKNOWN: partial report has no independently observed build identity`,
`algorithm` (`mamut-nsga3` version), `rng` (`mamut.chacha20-std` v1),
`corpus`, `oracle_provenance` (pymoo/DEAP/numpy/python versions,
`mamut_crate_used = false`, DTLZ7 PF certification), `gates` (each with category,
lane, status, thresholds, observed, rationale) and `artifact_hashes` (the
actual raw on-disk fixture SHA-256 hashes). It reuses the MATH-EVD-001 evidence types
(`ArtifactHash`, `RngSpec`, `SolverVersion`).

The envelope independently observes Git revision and dirty/source inventories
before build, after build and after execution, and records tool/configuration
identity, binary hashes, commands, process results and fixture/threshold integrity.
`MAMUT_GIT_SHA` is only an assertion: a contradiction with the observed revision
fails identity. It is neither an identity source for `/2` fragments nor a
substitute for the envelope. These are sampled provenance checks under the
entrypoint's documented trust assumptions.

### Historical `/1` reports

`target/vv001_fast_report.json` and `target/vv001_slow_report.json` belong to
`VV001RegressionReport/1`. That earlier implementation used `MAMUT_GIT_SHA` or
the committed historical base SHA as `code_sha`; this was not independently
observed build identity. Preserve those files with their original run provenance
and interpretation. Current tests write distinct `_v2.json` names and can leave
old `/1` files in place. Neither an old file nor a leftover `/2` fragment proves
the current execution; consume the requested fresh EVD002 envelope and its
receipts for current execution evidence.

### Historical registry comparison policy

The committed registry retains its existing digests. Exactly these five paths
use `canonical-crlf-v1` for registry comparison (relative to the repository root):

* `crates/mamut-nsga3/tests/fixtures/conformance/component_oracle.json`
* `crates/mamut-nsga3/tests/fixtures/conformance/pymoo_dtlz_oracle.json`
* `crates/mamut-nsga3/tests/fixtures/conformance/LITERATURE_CHECKLIST.md`
* `crates/mamut-nsga3/tests/fixtures/conformance/provenance.md`
* `crates/mamut-nsga3/tests/fixtures/metrics_5d_golden.json`

This policy maps LF and CRLF (including mixtures) to CRLF, rejects lone CR,
and preserves every other byte, including whitespace, BOM and final-newline
presence. `legacy_provenance.json`, the sixth registry entry, and all future or
unknown paths use strict raw-byte SHA-256. The allowlist is explicit, not based
on position, extension or directory.

The historical raw-byte registry check failed on the LF Cargo Git checkout at
`b0f4fcd2740109a1e52f9f7fc699588e90d379fd`: five stored digests described CRLF
bytes. That observed failure remains part of the evidence. This test-side policy
corrects comparison without changing fixtures, registry digests, numerical data
or thresholds. Report `artifact_hashes` retain `sha256-v1` and always hash actual
raw disk bytes; on LF checkouts those five report digests intentionally differ
from the historical comparison digests. That registry-policy correction did not
change the then-current report schema and established no numerical parity or
platform-release claim; the EVD002 `/2` schema change is described separately above.

## What each gate protects

* **A.legacy-seed-replay** — any change to the core RNG, init, operators or
  selection changes the trace digest; catches accidental behavioral drift.
* **A.legacy-provenance** — the committed provenance still names the frozen SHA
  and the `legacy-parity` label.
* **B.component-fixtures-parity** — existing NSGA-002/004 component parity
  (DEAP/independent oracles) stays green; **B.certified-reference** re-checks the
  certified DTLZ7 front at full resolution (R1/R2/R3).
* **C.baseline-exact-replay / C.full-corpus-bands** — same-build per-seed HV/IGD+
  equals the committed baseline (`1e-12`) and the pre-registered per-problem
  bands (DTLZ2 strict 5%/2×, DTLZ1 degenerate-absolute, DTLZ7 applied 0.85) still
  pass. Thresholds are reused from NSGA-004 and are **not retuned**.
* **D.report-schema** — raw artifact hashes, policy-checked registry coverage and the A..E structure stay complete
  and machine-checkable.
* **E.corruption-sensitivity** — the corruption suite still fails the gate for
  mutated components. In the historical VV001 evidence, two real one-off local
  mutations each failed their
  lane before being restored byte-exact: (category A) a flipped digit of
  `LEGACY_EXPECTED_HASHES[0]` failed `seed_replay_matches_committed_hashes`;
  (category C) a flipped 1e-9 digit of `problems.dtlz2.per_seed[0].hv` in the
  baseline fixture failed `dtlz2_fast_slice_matches_committed_exactly` and only
  that test. These are preserved historical observations, not new executions.
  **Disclosed historical probe:** mutating the fixture's
  `applied_band.hv_min_ratio` did not detect corruption and that probe remains
  withdrawn. The older report path read fixture rows while the fast test used
  constants; that explanation describes the earlier implementation only.

### Current threshold source (EVD002 candidate)

`tests/support/evd002_thresholds.rs`, version `NSGA004-BANDS/1`, is the shared
source for the pre-registered bands, without retuning. The regression wrappers
`applied_band_row` and `strict_band_row` delegate to it; both the fast/slow tests
and the report's `fast_quality_status` consume those shared rows. Conformance
quality/corruption checks use the same source. The EVD002 envelope records its
version and compares its raw SHA-256 with an independent pin in the runner.
Frozen fixture `applied_band` rows, rationale and the sensitivity ledger remain
historical data; they are not the selected runtime threshold source. This
correction neither rewrites those values nor adopts a regenerated fixture.

## Determinism and feasibility caveats

* The distributional bands are **distributional**: a different RNG stream and
  operator order make per-seed identity vs pymoo impossible and were never
  claimed.
* The per-seed HV/IGD+ values are honest only for **admissibility-filtered**
  lanes; the quality loop evaluates the unconstrained DTLZ surface. Infeasibility
  mechanics are covered separately in `conformance_quality.rs`.
