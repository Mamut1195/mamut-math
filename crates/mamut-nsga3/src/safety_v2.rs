//! Opt-in numerical safety policy, version 2. Existing APIs remain unchanged.
//!
//! Resource ceilings count conservative logical work and requested vector bytes;
//! allocator overhead and machine stack size are outside these ceilings.

use mamut_math_core::{ErrorKind, MathError, RngPort, Variable, VariableKind};

use crate::{internal, operators, Nsga3Config};

/// Failure of an opt-in safety operation.
#[derive(Debug)]
pub enum SafetyError {
    /// Invalid input from the existing checked API.
    Input(MathError),
    /// A checked integer size or work estimate overflowed.
    SizeOverflow,
    /// A caller-supplied resource budget was exceeded.
    BudgetExceeded,
    /// A finite-input floating-point intermediate was not finite.
    ArithmeticOverflow,
    /// Hypervolume cannot be certified in range, or a positive intermediate underflows.
    NumericRange,
    /// An eta must be finite and strictly positive.
    InvalidEta,
    /// A category count is zero, does not fit `usize`, or exceeds 2^53.
    InvalidCardinality,
}

impl From<MathError> for SafetyError {
    fn from(value: MathError) -> Self {
        Self::Input(value)
    }
}

/// Explicit limits for work units, requested vector bytes, and recursion depth.
#[derive(Clone, Copy, Debug)]
pub struct Budget {
    /// Maximum conservative work estimate.
    pub work: usize,
    /// Maximum conservative requested vector bytes.
    pub bytes: usize,
    /// Maximum recursion depth; an additional implementation cap applies.
    pub depth: usize,
}

fn mul(a: usize, b: usize) -> Result<usize, SafetyError> {
    a.checked_mul(b).ok_or(SafetyError::SizeOverflow)
}
fn add(a: usize, b: usize) -> Result<usize, SafetyError> {
    a.checked_add(b).ok_or(SafetyError::SizeOverflow)
}
fn limit(work: usize, bytes: usize, depth: usize, b: Budget) -> Result<(), SafetyError> {
    if work > b.work
        || bytes > b.bytes
        || bytes > isize::MAX as usize
        || depth > b.depth
        || depth > 128
    {
        Err(SafetyError::BudgetExceeded)
    } else {
        Ok(())
    }
}
fn gcd(mut a: usize, mut b: usize) -> usize {
    while b != 0 {
        let r = a % b;
        a = b;
        b = r;
    }
    a
}

/// Enumerate the simplex lattice after checked count, byte and work preflight.
///
/// # Errors
/// Rejects zero dimensions/divisions, overflow, and exceeded budgets before allocation.
pub fn uniform_reference_points(
    m: usize,
    p: usize,
    budget: Budget,
) -> Result<Vec<Vec<f64>>, SafetyError> {
    if m == 0 || p == 0 {
        return Err(MathError::new(
            ErrorKind::EmptyCollection,
            "dimensions and divisions must be nonzero",
        )
        .into());
    }
    // Reject impossible depth before potentially lengthy combinatorial counting.
    limit(0, 0, m, budget)?;
    let n = add(m - 1, p)?;
    let k = (m - 1).min(p);
    let mut count = 1usize;
    for i in 1..=k {
        let mut numerator = n - k + i;
        let mut denominator = i;
        let g = gcd(numerator, denominator);
        numerator /= g;
        denominator /= g;
        let g = gcd(count, denominator);
        count /= g;
        denominator /= g;
        debug_assert_eq!(denominator, 1);
        count = mul(count, numerator)?;
        if count > budget.work {
            return Err(SafetyError::BudgetExceeded);
        }
    }
    let work = mul(count, m)?;
    // Include the lattice output, row headers, current integer vector and
    // geometric Vec growth of the unchanged legacy enumerator (at most 2x,
    // with a minimum initial capacity of four).
    let bytes = add(
        mul(mul(count, m)?, 8)?,
        mul(mul(count, 2)?.max(4), std::mem::size_of::<Vec<f64>>())?,
    )?;
    let bytes = add(bytes, mul(m, std::mem::size_of::<usize>())?)?;
    limit(work, bytes, m, budget)?;
    crate::reference_points::uniform_reference_points(m, p).map_err(Into::into)
}

/// Check a categorical count for the native index width and exact f64 indices.
///
/// # Errors
/// Rejects zero, native `usize` narrowing, and counts above 2^53.
pub fn category_count(cardinality: u64) -> Result<usize, SafetyError> {
    if cardinality == 0 || cardinality > (1u64 << 53) {
        return Err(SafetyError::InvalidCardinality);
    }
    usize::try_from(cardinality).map_err(|_| SafetyError::InvalidCardinality)
}
fn variables_ok(vars: &[Variable]) -> Result<(), SafetyError> {
    for v in vars {
        if let VariableKind::Categorical { cardinality } = v.kind() {
            category_count(*cardinality)?;
        }
    }
    Ok(())
}
fn eta_ok(eta: f64) -> Result<(), SafetyError> {
    if eta.is_finite() && eta > 0.0 {
        Ok(())
    } else {
        Err(SafetyError::InvalidEta)
    }
}

/// Validate configuration using V2 eta and category policy, then V1 validation.
///
/// # Errors
/// V2 eta errors precede categorical errors, which precede V1 validation errors.
pub fn validate_config(config: &Nsga3Config) -> Result<(), SafetyError> {
    eta_ok(config.eta_min)?;
    eta_ok(config.eta_max)?;
    variables_ok(&config.variables)?;
    config.validate().map_err(Into::into)
}

/// Initialize a population after checking categorical representability.
///
/// # Errors
/// Category errors precede allocation and RNG draws; V1 input errors follow.
pub fn init_population(
    vars: &[Variable],
    size: usize,
    rng: &mut dyn RngPort,
) -> Result<Vec<operators::Individual>, SafetyError> {
    variables_ok(vars)?;
    operators::init_population(vars, size, rng).map_err(Into::into)
}

/// Apply checked V2 crossover using the unchanged V1 arithmetic and RNG.
///
/// # Errors
/// Invalid eta or categories are rejected before allocation or RNG draws.
pub fn sbx_crossover(
    a: &mut operators::Individual,
    b: &mut operators::Individual,
    vars: &[Variable],
    eta: f64,
    rng: &mut dyn RngPort,
) -> Result<(), SafetyError> {
    eta_ok(eta)?;
    variables_ok(vars)?;
    operators::sbx_crossover(a, b, vars, eta, rng).map_err(Into::into)
}

/// Apply checked V2 polynomial mutation using the unchanged V1 arithmetic and RNG.
///
/// # Errors
/// Invalid eta or categories are rejected before allocation or RNG draws.
pub fn polynomial_mutation(
    a: &mut operators::Individual,
    vars: &[Variable],
    eta: f64,
    rng: &mut dyn RngPort,
) -> Result<(), SafetyError> {
    eta_ok(eta)?;
    variables_ok(vars)?;
    operators::polynomial_mutation(a, vars, eta, rng).map_err(Into::into)
}

/// Produce offspring after applying V2 eta and category checks.
///
/// # Errors
/// Invalid eta or categories are rejected before allocation or RNG draws.
#[allow(clippy::too_many_arguments)]
pub fn var_or(
    population: &[operators::Individual],
    vars: &[Variable],
    lambda: usize,
    cxpb: f64,
    mutpb: f64,
    eta: f64,
    rng: &mut dyn RngPort,
) -> Result<Vec<operators::Individual>, SafetyError> {
    eta_ok(eta)?;
    variables_ok(vars)?;
    operators::var_or(population, vars, lambda, cxpb, mutpb, eta, rng).map_err(Into::into)
}

/// Validate both matrices before every environmental-selection return.
///
/// # Errors
/// Empty fitness or reference matrices are rejected first, then fitness
/// arity/finiteness, then reference arity/finiteness, then the V1 kernel.
pub fn select_environmental(
    fitnesses: &[Vec<f64>],
    n: usize,
    refs: &[Vec<f64>],
    rng: &mut dyn RngPort,
) -> Result<Vec<usize>, SafetyError> {
    if fitnesses.is_empty() || refs.is_empty() {
        return Err(MathError::new(
            ErrorKind::EmptyCollection,
            "fitness and reference matrices must be nonempty",
        )
        .into());
    }
    let m = internal::arity(fitnesses);
    internal::validate_fitness_matrix(fitnesses, m)?;
    internal::validate_fitness_matrix(refs, m)?;
    crate::selection::select_environmental(fitnesses, n, refs, rng).map_err(Into::into)
}

fn finite(x: f64) -> Result<f64, SafetyError> {
    if x.is_finite() {
        Ok(x)
    } else {
        Err(SafetyError::ArithmeticOverflow)
    }
}

/// Compute exact slicing hypervolume with checked intermediate arithmetic.
///
/// # Errors
/// Input errors precede resource errors; non-finite intermediate arithmetic is
/// `ArithmeticOverflow`. An uncertifiable range or positive subnormal product
/// is `NumericRange`; this may conservatively reject representable results.
/// No approximation is substituted.
pub fn hypervolume(
    front: &[Vec<f64>],
    reference: &[f64],
    budget: Budget,
) -> Result<f64, SafetyError> {
    if reference.is_empty() {
        return Err(MathError::new(ErrorKind::EmptyCollection, "empty reference").into());
    }
    if reference.iter().any(|v| !v.is_finite()) {
        return Err(MathError::new(ErrorKind::InvalidNotFinite, "non-finite reference").into());
    }
    let m = reference.len();
    internal::validate_fitness_matrix(front, m)?;
    limit(0, 0, m, budget)?;
    let n = front.len();
    // Upper bound on the recursive tree and on work in every node. The max(1)
    // handles an empty front without overflow or a zero-base special case.
    let mut nodes = 1usize;
    let mut level = 1usize;
    for _ in 1..m {
        level = mul(level, n)?;
        nodes = add(nodes, level)?;
        if nodes > budget.work {
            return Err(SafetyError::BudgetExceeded);
        }
    }
    let per_node = mul(add(n, 1)?, add(m, 1)?)?;
    // Certification scans each row for contribution and then its widths.
    let work = add(mul(nodes, per_node)?, mul(mul(n, m)?, 2)?)?;
    // Conservative simultaneous active vectors at all depths, including row
    // headers, levels, and possible geometric Vec capacity growth.
    let row_bytes = add(mul(m, 8)?, std::mem::size_of::<Vec<f64>>())?;
    let per_depth = add(
        mul(mul(n, 2)?.max(4), row_bytes)?,
        mul(add(n, 1)?.max(4), 16)?,
    )?;
    let bytes = mul(add(m, 1)?, per_depth)?;
    limit(work, bytes, m, budget)?;
    certify_hv_range(front, reference)?;
    let points: Vec<Vec<f64>> = front
        .iter()
        .filter(|p| p.iter().zip(reference).all(|(x, r)| x < r))
        .cloned()
        .collect();
    hv_slices(&points, reference)
}

// Each positive exact width is strictly below 2^(floor(log2(rounded width))+1),
// including subtraction rounding. Sum of box bounds bounds the union, even
// with overlap. Integer exponents avoid underflow/overflow in the certificate.
fn certify_hv_range(front: &[Vec<f64>], reference: &[f64]) -> Result<(), SafetyError> {
    let mut max_box_exp = i32::MIN;
    let mut count = 0usize;
    for point in front {
        if !point.iter().zip(reference).all(|(x, r)| x < r) {
            continue;
        }
        count += 1;
        let mut exponent = 0i32;
        for (&x, &r) in point.iter().zip(reference) {
            let width = finite(r - x)?;
            if !width.is_normal() {
                return Err(SafetyError::NumericRange);
            }
            let biased = ((width.to_bits() >> 52) & 0x7ff) as i32;
            exponent += biased - 1023 + 1;
        }
        max_box_exp = max_box_exp.max(exponent);
    }
    if count != 0 {
        let count_exp = usize::BITS - (count - 1).leading_zeros();
        if max_box_exp + count_exp as i32 > 1023 {
            return Err(SafetyError::NumericRange);
        }
    }
    Ok(())
}

fn hv_slices(points: &[Vec<f64>], reference: &[f64]) -> Result<f64, SafetyError> {
    if points.is_empty() {
        return Ok(0.0);
    }
    if reference.len() == 1 {
        let min = points.iter().map(|p| p[0]).fold(reference[0], f64::min);
        return Ok(finite(reference[0] - min)?.max(0.0));
    }
    let axis = reference.len() - 1;
    let mut levels: Vec<f64> = points.iter().map(|p| p[axis]).collect();
    levels.sort_by(f64::total_cmp);
    levels.dedup_by(|a, b| a.total_cmp(b).is_eq());
    levels.push(reference[axis]);
    let mut volume = 0.0;
    for bounds in levels.windows(2) {
        let lower = bounds[0];
        let upper = bounds[1];
        if upper <= lower {
            continue;
        }
        let active: Vec<Vec<f64>> = points
            .iter()
            .filter(|p| p[axis] <= lower)
            .map(|p| p[..axis].to_vec())
            .collect();
        let slice = hv_slices(&active, &reference[..axis])?;
        let width = finite(upper - lower)?;
        let product = finite(slice * width)?;
        if slice > 0.0 && width > 0.0 && !product.is_normal() {
            return Err(SafetyError::NumericRange);
        }
        volume = finite(volume + product)?;
    }
    Ok(volume)
}

/// Compute IGD+ with checked intermediate arithmetic and explicit work budget.
///
/// # Errors
/// Input errors precede budget errors; every subtraction, square, sum and
/// final accumulation is checked, including distances that do not win a minimum.
pub fn igd_plus(
    front: &[Vec<f64>],
    reference: &[Vec<f64>],
    budget: Budget,
) -> Result<f64, SafetyError> {
    if front.is_empty() || reference.is_empty() {
        return Err(MathError::new(ErrorKind::EmptyCollection, "empty front").into());
    }
    let m = internal::arity(front);
    internal::validate_fitness_matrix(front, m)?;
    internal::validate_fitness_matrix(reference, m)?;
    let work = mul(mul(front.len(), reference.len())?, m)?;
    limit(work, 0, 0, budget)?;
    let mut total = 0.0;
    for r in reference {
        let mut best = f64::INFINITY;
        for a in front {
            let mut sq = 0.0;
            for (&x, &y) in a.iter().zip(r) {
                let diff = finite(x - y)?;
                if diff > 0.0 {
                    sq = finite(sq + finite(diff * diff)?)?;
                }
            }
            best = best.min(sq.sqrt());
        }
        total = finite(total + best)?;
    }
    finite(total / reference.len() as f64)
}
