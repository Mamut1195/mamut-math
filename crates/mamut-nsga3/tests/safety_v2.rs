use mamut_math_core::{
    MamutRng, RngMetadata, RngPort, Seed, Variable, VariableId, VariableKind, RNG_ALGORITHM_ID,
    RNG_ALGORITHM_VERSION,
};
#[path = "support/rng.rs"]
mod scripted_rng;
use mamut_nsga3::{
    metrics, reference_points,
    safety_v2::{self as v2, Budget, SafetyError},
};

struct NoDraw;
impl RngPort for NoDraw {
    fn next_u32(&mut self) -> u32 {
        panic!("unexpected draw")
    }
    fn next_u64(&mut self) -> u64 {
        panic!("unexpected draw")
    }
    fn next_unit_f64(&mut self) -> f64 {
        panic!("unexpected draw")
    }
    fn fill_bytes(&mut self, _: &mut [u8]) {
        panic!("unexpected draw")
    }
    fn metadata(&self) -> RngMetadata {
        RngMetadata::new(RNG_ALGORITHM_ID, RNG_ALGORITHM_VERSION, [0; 8], vec![], 0).unwrap()
    }
    fn derive_child_port(&self, _: u64) -> Box<dyn RngPort> {
        Box::new(NoDraw)
    }
}

const B: Budget = Budget {
    work: 1_000_000,
    bytes: 10_000_000,
    depth: 32,
};

#[test]
fn lattice_counts_parity_and_limits() {
    let got = v2::uniform_reference_points(3, 4, B).unwrap();
    assert_eq!(got.len(), 15);
    assert_eq!(
        got,
        reference_points::uniform_reference_points(3, 4).unwrap()
    );
    assert!(matches!(
        v2::uniform_reference_points(129, 1, B),
        Err(SafetyError::BudgetExceeded)
    ));
    assert!(matches!(
        v2::uniform_reference_points(3, usize::MAX, B),
        Err(SafetyError::SizeOverflow)
    ));
    assert!(matches!(
        v2::uniform_reference_points(3, 4, Budget { work: 44, ..B }),
        Err(SafetyError::BudgetExceeded)
    ));
    assert!(matches!(
        v2::uniform_reference_points(3, 4, Budget { bytes: 0, ..B }),
        Err(SafetyError::BudgetExceeded)
    ));
}

#[test]
fn exact_metrics_and_intermediate_overflow() {
    let front = vec![vec![1.0, 2.0], vec![2.0, 1.0]];
    let r = vec![3.0, 3.0];
    assert_eq!(v2::hypervolume(&front, &r, B).unwrap(), 3.0);
    assert_eq!(
        v2::hypervolume(&front, &r, B).unwrap(),
        metrics::hypervolume(&front, &r).unwrap()
    );
    let reference = vec![vec![0.0, 0.0]];
    assert_eq!(v2::igd_plus(&front, &reference, B).unwrap(), 5.0_f64.sqrt());
    assert_eq!(
        v2::igd_plus(&front, &reference, B).unwrap(),
        metrics::igd_plus(&front, &reference).unwrap()
    );
    assert!(matches!(
        v2::hypervolume(&[vec![-f64::MAX]], &[f64::MAX], B),
        Err(SafetyError::ArithmeticOverflow)
    ));
    // Overflow in a losing candidate is still rejected rather than hidden by min.
    assert!(matches!(
        v2::igd_plus(&[vec![0.0], vec![f64::MAX]], &[vec![-f64::MAX]], B),
        Err(SafetyError::ArithmeticOverflow)
    ));
    assert!(matches!(
        v2::hypervolume(&front, &r, Budget { work: 0, ..B }),
        Err(SafetyError::BudgetExceeded)
    ));
}

#[test]
fn categories_are_portable_without_truncation() {
    assert!(v2::category_count(0).is_err());
    assert!(v2::category_count((1u64 << 53) + 1).is_err());
    assert_eq!(
        v2::category_count(u32::MAX as u64).unwrap(),
        u32::MAX as usize
    );
    assert_eq!(v2::category_count(1u64 << 32).is_ok(), usize::BITS > 32);
}

#[test]
fn guards_precede_draws_and_early_returns() {
    let bad = Variable::new(
        VariableId(0),
        VariableKind::categorical((1u64 << 53) + 1).unwrap(),
    )
    .unwrap();
    assert!(matches!(
        v2::init_population(&[bad], 2, &mut NoDraw),
        Err(SafetyError::InvalidCardinality)
    ));
    assert!(matches!(
        v2::var_or(&[], &[], 0, 0.0, 0.0, f64::INFINITY, &mut NoDraw),
        Err(SafetyError::InvalidEta)
    ));
    for n in [0, 2] {
        assert!(
            v2::select_environmental(&[vec![1.0], vec![]], n, &[vec![1.0]], &mut NoDraw).is_err()
        );
        assert!(v2::select_environmental(&[vec![1.0]], n, &[vec![f64::NAN]], &mut NoDraw).is_err());
    }
    let vars = vec![Variable::new(VariableId(0), VariableKind::categorical(7).unwrap()).unwrap()];
    let mut a = MamutRng::root(&Seed::from_u64(7));
    let mut b = MamutRng::root(&Seed::from_u64(7));
    assert_eq!(
        v2::init_population(&vars, 5, &mut a).unwrap(),
        mamut_nsga3::init_population(&vars, 5, &mut b).unwrap()
    );
    assert_eq!(a.next_u64(), b.next_u64());
}

#[test]
fn eta_policy_and_scripted_accepted_parity() {
    use mamut_math_core::{Candidate, ValidFloat};
    use mamut_nsga3::Individual;
    let vars = vec![Variable::new(
        VariableId(0),
        VariableKind::continuous(ValidFloat::new(0.0).unwrap(), ValidFloat::new(1.0).unwrap())
            .unwrap(),
    )
    .unwrap()];
    let individual = Individual::new(Candidate::new(vec![ValidFloat::new(0.4).unwrap()]).unwrap());
    for eta in [f64::NAN, f64::INFINITY, f64::NEG_INFINITY, 0.0, -1.0] {
        let mut candidate = individual.clone();
        assert!(matches!(
            v2::polynomial_mutation(&mut candidate, &vars, eta, &mut NoDraw),
            Err(SafetyError::InvalidEta)
        ));
        assert_eq!(candidate, individual);
    }
    let mut a = individual.clone();
    let mut b = individual;
    let mut ra = scripted_rng::ScriptedUniform::new(vec![0.2, 0.7, 0.3]);
    let mut rb = scripted_rng::ScriptedUniform::new(vec![0.2, 0.7, 0.3]);
    v2::polynomial_mutation(&mut a, &vars, 20.0, &mut ra).unwrap();
    mamut_nsga3::polynomial_mutation(&mut b, &vars, 20.0, &mut rb).unwrap();
    assert_eq!(a, b);
    assert_eq!(ra.next_unit_f64(), rb.next_unit_f64());
}

#[test]
fn b1_exact_out_of_range_is_never_finite_success() {
    let a = 2.0_f64.powi(-600);
    let b = 2.0_f64.powi(800);
    let result = v2::hypervolume(
        &[vec![0.0; 5]],
        &[a, a, b, b, b],
        Budget {
            work: 1000,
            bytes: 10000,
            depth: 128,
        },
    );
    assert!(
        result.is_err(),
        "exact volume 2^1200 exceeds f64::MAX; got {result:?}"
    );
}

#[test]
fn hv_range_permutations_and_underflow() {
    let a = 2.0_f64.powi(-600);
    let b = 2.0_f64.powi(800);
    // Every ordering of the two small and three large axes.
    for i in 0..5 {
        for j in i + 1..5 {
            let mut widths = vec![b; 5];
            widths[i] = a;
            widths[j] = a;
            assert!(matches!(
                v2::hypervolume(&[vec![0.0; 5]], &widths, B),
                Err(SafetyError::NumericRange)
            ));
        }
    }
    let unit = [a, a, 2.0_f64.powi(600), 2.0_f64.powi(600)];
    assert!(matches!(
        v2::hypervolume(&[vec![0.0; 4]], &unit, B),
        Err(SafetyError::NumericRange)
    ));
    for i in 0..4 {
        for j in i + 1..4 {
            let mut widths = vec![2.0_f64.powi(600); 4];
            widths[i] = a;
            widths[j] = a;
            match v2::hypervolume(&[vec![0.0; 4]], &widths, B) {
                Ok(value) => assert_eq!(value, 1.0),
                Err(SafetyError::NumericRange | SafetyError::ArithmeticOverflow) => {}
                other => panic!("unexpected unit box outcome: {other:?}"),
            }
        }
    }
    for widths in [
        [2.0_f64.powi(-600), 2.0_f64.powi(-600)],
        [2.0_f64.powi(-600), 2.0_f64.powi(-450)],
    ] {
        assert!(matches!(
            v2::hypervolume(&[vec![0.0; 2]], &widths, B),
            Err(SafetyError::NumericRange)
        ));
    }
    assert!(matches!(
        v2::hypervolume(&[vec![0.0]], &[f64::from_bits(1)], B),
        Err(SafetyError::NumericRange)
    ));
    assert!(matches!(
        v2::hypervolume(&[vec![0.0]], &[f64::MAX], B),
        Err(SafetyError::NumericRange)
    ));
    assert_eq!(
        v2::hypervolume(&[vec![0.0]], &[2.0_f64.powi(1021)], B).unwrap(),
        2.0_f64.powi(1021)
    );
}

#[test]
fn hv_true_zero_and_union_controls() {
    assert_eq!(v2::hypervolume(&[], &[f64::MAX, f64::MAX], B).unwrap(), 0.0);
    assert_eq!(
        v2::hypervolume(&[vec![f64::MAX, -f64::MAX]], &[f64::MAX, f64::MAX], B).unwrap(),
        0.0
    );
    let front = vec![
        vec![1.0, 2.0],
        vec![2.0, 1.0],
        vec![1.0, 2.0],
        vec![2.5, 2.5],
    ];
    assert_eq!(v2::hypervolume(&front, &[3.0, 3.0], B).unwrap(), 3.0);
    assert!(matches!(
        v2::hypervolume(&[vec![-f64::MAX]], &[f64::MAX], B),
        Err(SafetyError::ArithmeticOverflow)
    ));
    let front = vec![vec![-2.0_f64.powi(1020)], vec![-2.0_f64.powi(1020)]];
    assert_eq!(
        v2::hypervolume(&front, &[0.0], B).unwrap(),
        2.0_f64.powi(1020)
    );
    // Two boxes whose conservative sum reaches 2^1024 are refused, even
    // though these duplicates have a representable union of 2^1022.
    let large = vec![vec![-2.0_f64.powi(1022)]; 2];
    assert!(matches!(
        v2::hypervolume(&large, &[0.0], B),
        Err(SafetyError::NumericRange)
    ));
}
