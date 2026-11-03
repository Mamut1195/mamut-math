# MATH-NSGA-005 session behavior

`tell` validates the entire submitted batch, including successful outcomes after a failure, before recording any outcome or discovering the objective dimension. A count mismatch, arity mismatch, or prospective reference-point error rejects the batch without changing session state. The caller can retry the same pending candidates. Once a batch is valid, existing semantics apply: every success is recorded, failures stop the session, and the last failure in the batch is retained. This validation precedence means a late invalid success rejects even a batch containing an earlier failure.

`step` advances at most one generation transition per call. When all candidates already have cached fitness, it advances without invoking the evaluator or increasing the evaluation count. From initial evaluation, a pure-reproduction session with generation budget `G` requires at most `G + 1` successful calls to `step` to reach its budget, assuming selection succeeds; already-terminal sessions are no-ops. Selection or variation errors retain their existing semantics.

Tests compare seeded ordinary and mixed variation traces against the pre-change run, and check rejection/retry and bounded cached progress. These are finite behavioral checks, not a proof of stochastic solution quality. Independent numerical/state verification and L3 review remain required.
