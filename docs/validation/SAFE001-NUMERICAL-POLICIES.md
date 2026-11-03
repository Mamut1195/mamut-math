# SAFE-001: opt-in numerical policies, version 2

`mamut_nsga3::safety_v2` is a separate, explicit opt-in. The existing checked,
raw IEEE, session, codec, RNG and default routes retain V1 behavior. Raw IEEE
callers remain responsible for non-finite values and all associated results.
V2 is not implicitly selected by any existing consumer.

| Operation | V2 policy and precedence |
| --- | --- |
| Lattice | Zero dimensions or divisions, depth, checked binomial count, work and byte limits precede allocation and recursion. Count is C(m+p-1,p), calculated by GCD reduction with checked native-width arithmetic. Work is count times dimensions. Vector-byte estimate includes coordinates, current integers and doubled row-header capacity. Depth is also capped at 128. |
| Exact HV | Input validation, depth, checked conservative recursive-tree work and vector-byte estimates precede allocation. A range certificate scans contributing boxes before slicing. Exact slicing only; no approximation. Each difference, product and sum is checked for non-finite values. |
| IGD+ | Input validation and checked m × front × reference work precede calculation. Every subtraction (even a clipped or losing distance), square and accumulation is checked. |
| Configuration/operators | Finite strictly positive eta, then categorical representability; configuration then runs V1 validation. Operator guards precede allocation and draws. Categorical counts are 1..=2^53 and must fit native usize, ensuring all generated indices and legacy category bounds are exactly representable as f64. |
| Selection | Both matrices must be nonempty, then fitness and reference rows are validated in that order, even for zero or full selection; V1 kernel follows. |

Resource work units are conservative operation proxies, not a wall-time limit;
bytes estimate requested vector storage, excluding allocator metadata, input
storage, stack and transient reallocation peaks. Input validation is outside
the work proxy. Caller limits do not guarantee successful allocation under
system pressure. Arithmetic overflow is a typed `ArithmeticOverflow`, including
an intermediate that a later min or clipping operation could otherwise hide.
For HV, each rounded positive normal width with binary exponent e bounds the
exact difference strictly below 2^(e+1), including subtraction rounding. The
sum of the resulting box bounds is at most 2^(max box exponent + ceil(log2(n)))
for n contributing boxes, and bounds the union regardless of overlap. The
integer certificate requires that exponent to be at most 1023, so the exact
union is safely below f64::MAX. It is conservative: overlapping boxes, values
near the limit, and representable results can be refused as `NumericRange`.
Subnormal widths and positive products rounding to zero or subnormal are also
`NumericRange`; for example the exact unit box with widths 2^-600, 2^-600,
2^600, 2^600 is refused when its early product underflows. Empty and wholly
noncontributing fronts retain geometric zero. The scan allocates nothing and
its two row/coordinate passes are added to the checked work estimate. Ordinary rounding is not
bounded, and IGD+ underflow remains undetected. V2 uses no
numerical tolerance for overflow detection. For accepted ordinary cases the
writer tests use exact equality with V1 and small analytic controls; this is not
an independent numerical review. IGD+ reference-front suitability remains a
caller responsibility.

The canonical gate additionally requires independent numerical verification,
independent L3 review and actual 32-bit runtime execution when supported.
