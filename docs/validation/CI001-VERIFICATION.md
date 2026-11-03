# CI001 immutable verification candidate

This implements local preparation for MATH-CI-001 under WORKFLOW-2. It does not
activate hosted CI, certify public-session quality, change SAFE APIs, or close
the ticket. The primary must authorize publication/hosted quota separately and
obtain independent L2 review. Existing EVD002 code and numerical references are
consumed unchanged.

## Adopted graph versus DEP001 research freeze

The actual workspace contains `mamut-math-core 0.1.0` (std-only) and
`mamut-nsga3 0.1.0` (only a path dependency on core), both MIT, MSRV 1.86.0.
There are no Cargo features or external runtime/dev dependencies. The complete
locked metadata graph, including optional, development and target-specific
edges, must retain this boundary. An adoption or feature change requires an
explicit reviewed update to this CI policy; it must not silently inherit a
research pin.

DEP001's serde 1.0.229, thiserror 2.0.21, faer 0.24.4, argmin 0.11.0,
rand 0.10.3, rand_chacha 0.10.0, rand_xoshiro 0.8.1, rayon 1.12.0,
wasm-bindgen 0.2.129, criterion 0.8.2, proptest 1.11.0 and approx 0.5.1
are historical non-adopted proposals. Tracing is excluded; Burn is research-only.
No such crates are added here. The successor ADR explicitly reconciles the
historical freeze to the two shipping crates. Core/API isolation is enforced
here through the stronger current condition of no third-party dependency edges;
this is not a general Rust public-API analyzer or proof about future adapters.
The all-features graph is the same graph today; no invented feature matrix runs.

## Executable policy

`.github/workflows/verification.yml` uses read-only `contents` permission,
`pull_request` (never `pull_request_target`), checkout without persisted
credentials, no caches, no repository/environment secrets, and same-run artifact
downloads. There is no privileged artifact-triggered workflow chain. Artifact
contents are parsed as data and are never executed by the collector. The Rust
test binaries retained for provenance are likewise never executed on readback.
Untrusted PR source still executes on disposable GitHub-hosted machines; this
does not establish sandbox security against a malicious runner or malicious
toolchain.

| Lane | Required execution |
| --- | --- |
| native | Windows MSVC x64 and Linux GNU x64; Rust 1.95.0; fmt, check/clippy all targets, default workspace tests; locked/offline; list inventory before execution; CI helper tests |
| msrv | Windows/Linux; exact 1.86.0; locked/offline workspace check including all targets |
| security | cargo-audit 0.22.2 and cargo-deny 0.19.9 on real Cargo.lock; license, advisory, banned dependency and source policy |
| slow | Explicit workflow dispatch `slow=true` only; both native hosts; unchanged EVD002 release runner with its own exact list-to-allowlist validation before each suite; includes full historical corpus |
| wasm | Informational Rust 1.95.0 check of the two actual libraries, no default features, wasm32-unknown-unknown; no testkit, bindings, WASM runtime or canonical WASM certification claim |

Only `CI001 required` aggregates acceptance. Native/MSRV/security jobs and their
five artifacts are mandatory even when a failed or cancelled prerequisite would
otherwise skip downstream work. Dispatch with `slow=true` additionally requires
both slow jobs/artifacts and complete `MAMUT-EVD002/1` envelopes. A default fast
run deliberately makes no complete-EVD claim. WASM retains its observed failing
or passing check independently and cannot silently become a native success.

The default test inventory excludes ignored verification; the only accepted
ignored inventory is `full_corpus_bands_and_certified_reference`. Empty or
generator-like inventories fail. No command runs reference generators, draft
examples or adoption tooling. All source files (including fixtures) are raw
hashed before/after; evidence and unique Cargo target directories live outside
the checkout. Existing fragments written beneath external targets are copied
into the bundle even when produced before a later failure.

Security gates use the locked graph with no advisory exceptions. The RustSec DB
is fetched per run; fetch status, exact commit/date and advisory markdown hashes
are recorded before and after both scanners. Audit uses that DB with no second
fetch and its default stale-DB rejection (no `--stale`); deny disables fetching
after the recorded fetch. Audit denies warnings, deny rejects advisory classes,
unapproved licenses, unreviewed sources, bans and wildcards. The Apache-2.0
allowance is explicit from DEP001; its absence from today's MIT-only graph can
produce `license-not-encountered`, an informational policy warning, not a license
exception. No GPL-family or other additional license is allowed. A future
transitive MIT-0/CC0/Unicode adoption requires explicit review; it is not enabled
speculatively.

## Tool and environment provenance

Rustup selects exact 1.95.0 or 1.86.0, installs only in disposable hosted runners,
and disables self-update. Python is exact 3.13.7. Scanner installs use exact
versions, their own published lockfiles and external runner storage; no project
Cargo dependency changes. Missing versions/components/network/scanners fail;
there is no mock scanner success or continue-on-error. Setup failures remain
failed jobs, and a missing bundle cannot satisfy the collector.

The local writer must not install into user/global toolchains. Local missing
toolchains are UNAVAILABLE, not evidence of hosted success. `rustup`, Git,
linkers, hosted image contents and OS are trust prerequisites, not immutable
image artifacts; OS release labels are explicit and effective versions/host and
resolved Cargo/rustc executable hashes are retained. Rustup verifies downloaded
distribution checksums. This is sampled provenance, not continuous attestation.

Action commits and scanner release refs were resolved through official GitHub
commit APIs on 2026-11-03. The workflow uses the literal commits below, never
the floating refs. Exact Rust manifests were checked against official
[1.95.0](https://static.rust-lang.org/dist/channel-rust-1.95.0.toml.sha256) and
[1.86.0](https://static.rust-lang.org/dist/channel-rust-1.86.0.toml.sha256) metadata.

| Upstream reference | Verified immutable commit |
| --- | --- |
| [actions/checkout v4](https://github.com/actions/checkout/commit/11d5960a326750d5838078e36cf38b85af677262) | `11d5960a326750d5838078e36cf38b85af677262` |
| [actions/setup-python v5](https://github.com/actions/setup-python/commit/a26af69be951a213d495a4c3e4e4022e16d87065) | `a26af69be951a213d495a4c3e4e4022e16d87065` |
| [actions/upload-artifact v4](https://github.com/actions/upload-artifact/commit/ea165f8d65b6e75b540449e92b4886f43607fa02) | `ea165f8d65b6e75b540449e92b4886f43607fa02` |
| [actions/download-artifact v4](https://github.com/actions/download-artifact/commit/d3f86a106a0bac45b974a628896c90dbdf5c8093) | `d3f86a106a0bac45b974a628896c90dbdf5c8093` |
| [cargo-deny 0.19.9](https://github.com/EmbarkStudios/cargo-deny/tree/1c9ca2b643ee15722178c1350501aabb024dd6f3) | `1c9ca2b643ee15722178c1350501aabb024dd6f3` |
| [cargo-audit 0.22.2](https://github.com/rustsec/rustsec/tree/281452c35cf0870969042374110f099a411bc185) | `281452c35cf0870969042374110f099a411bc185` |

The helper rejects inherited Git selection variables and Cargo/Rust/compiler
overrides. Only known non-selection `GIT_PAGER` and `GIT_TERMINAL_PROMPT` controls
are removed, and only their names are recorded. It does not dump environment
values. EVD002 itself receives no Git overrides. An absolute private CARGO_HOME
is passed by CLI, with no Cargo config or rust-toolchain files in ancestors.
Rustup default settings and direct tool paths/hashes are observed. EVD002 adds
its own explicit compiler/target selection and command receipts unchanged.

Hosted checkout explicitly sets `core.autocrlf=false` before checkout. This
preserves Git blob bytes rather than rewriting references: EVD002's pinned
threshold raw hash describes the LF blob. A local checkout expanding that file
to CRLF will fail the unchanged EVD integrity check; the writer must retain that
result without editing protected sources or claiming numerical failure/success
from it. Cross-host aggregation compares the raw blob-preserving source maps.

## Reports, failure controls and hosted acceptance plan

Each lane requires a new external output directory and records exact commands,
exit codes, stdout/stderr, deadlines, tool/host identity, locked metadata and raw
source inventories. `artifact-map.json` binds all delivered report files and
copied EVD executables. The collector rejects missing/extra files, digest drift,
wrong run/attempt/revision/lane/host/toolchain, changed sources, omitted required
checks, nonzero receipts and incomplete or mismatching EVD outcomes. Partial Rust
`VV001RegressionReport/2` fragments can never substitute for an EVD envelope.
EVD references must be exactly the raw baseline plus its six distinct registry
paths. The collector reads baseline bytes bound to `EVD.BASELINE_SHA256` and the
source map, derives each expected digest from that immutable registry, and
requires the unchanged EVD policy: raw SHA-256 for baseline/legacy provenance,
canonical CRLF v1 for the other five references. Each observed raw digest must
match that path's source identity; each computed policy digest and reported
expectation must match the pinned expectation. Missing, extra, duplicate or
substituted references, altered expectations/policies, invalid registry or an
unavailable/unbound baseline fail. Raw and canonical digests need not coincide
for canonical references. Complete helper specimens use real reference records
with synthetic execution/threshold fields; they are never actual EVD results.
Reports are retained for 30 days with failing/partial results; missing report
creation/upload is itself a failure. Setup logs and upload artifact IDs/digests
remain in the associated workflow run for primary readback.

Local entrypoints (prepared supported environment, no selection overrides):

```text
actionlint .github/workflows/verification.yml
python -B -m unittest discover -s scripts/ci -p "test_*.py"
python -B scripts/ci/verify.py lane --lane native --toolchain 1.95.0 --cargo-home <absolute-private-home> --output <fresh-external-output>
python -B scripts/ci/verify.py lane --lane security --toolchain 1.95.0 --cargo-home <absolute-private-home> --output <fresh-external-output>
```

Helper tests exercise an actual exit-9 subprocess and a missing executable;
graph/feature/unsafe-selection rejection; EVD omissions and execution/source
mismatch; missing job/artifact/report/command; wrong run/host and digest drift.
These controls validate policy behavior, not hosted operation.

After primary review, local integration and explicit hosted authorization:

1. Record the integrated SHA/tree and frozen patch/source identities. Publishing
   this workflow with push/PR triggers can consume hosted quota, so publication
   itself must wait for that authorization. No writer push is permitted.
2. Run the default fast policy on that exact integrated revision. Confirm both
   native and both MSRV jobs, real security scans, informational WASM status,
   and `CI001 required`; download the five mandatory artifacts from that run.
3. Dispatch the same revision with `slow=true`. Read back both complete EVD
   envelopes, exact selections, compiled/executed binaries and fixture/threshold
   digests. Check the historical harness scope; this is not VV005 certification.
4. Dispatch that revision with `negative_control=true`: the explicit exit-19
   step must fail native jobs and the required collector despite retained passing
   pre-injection lane receipts. Keep this deliberate failing run distinct from
   acceptance. Local missing-artifact/job controls must remain failing; do not
   delete successful hosted artifacts just to simulate omission.
5. Download retained artifacts using their workflow run and artifact IDs; verify
   transport digests and internal raw maps against the integrated sources. Record
   run/attempt, platform, action/tool identities, DB identity/currentness, all
   statuses and any unavailable runners/scanners. Missing runs/readback remain
   NOT RUN, never PASS. Independent L2 review plus primary consolidation controls
   closure; no branch-protection/settings changes are part of this assignment.
