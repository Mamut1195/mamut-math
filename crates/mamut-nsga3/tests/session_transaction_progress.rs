use mamut_math_core::{
    Candidate, Diagnostics, ErrorKind, EvaluationOutcome, Feasibility, MathError, ObjectiveValues,
    Seed, StopReason, ValidFloat, Variable, VariableId, VariableKind,
};
use mamut_nsga3::{Nsga3Config, Nsga3Session};

fn config(crossover: f64, mutation: f64, seed: u64) -> Nsga3Config {
    Nsga3Config::new(
        8,
        3,
        crossover,
        mutation,
        5.0,
        50.0,
        4,
        Seed::from_u64(seed),
        vec![Variable::new(
            VariableId(0),
            VariableKind::continuous(ValidFloat::new(0.0).unwrap(), ValidFloat::new(1.0).unwrap())
                .unwrap(),
        )
        .unwrap()],
    )
    .unwrap()
}
fn success(c: &Candidate, n: usize) -> EvaluationOutcome {
    let x = c.as_slice()[0].get();
    EvaluationOutcome::Success {
        objectives: ObjectiveValues::new(
            (0..n)
                .map(|i| ValidFloat::new(x + i as f64).unwrap())
                .collect(),
        )
        .unwrap(),
        constraints: vec![],
        feasibility: Feasibility::Feasible,
        diagnostics: Diagnostics::new(vec![]),
    }
}
fn outcomes(cs: &[Candidate], n: usize) -> Vec<EvaluationOutcome> {
    cs.iter().map(|c| success(c, n)).collect()
}
fn snapshot(s: &Nsga3Session) -> String {
    format!(
        "{:?}|{}|{}|{:?}|{:?}|{:?}|{:?}",
        s.ask(),
        s.generation(),
        s.evaluations(),
        s.objectives(),
        s.selected_indices(),
        s.stop_reason(),
        s.failure()
    )
}

#[test]
fn late_invalid_batch_is_atomic_and_retry_matches_control() {
    for failure_first in [false, true] {
        let mut s = Nsga3Session::new(config(0.9, 0.1, 42)).unwrap();
        let mut control = Nsga3Session::new(config(0.9, 0.1, 42)).unwrap();
        let before = snapshot(&s);
        let cs = s.ask();
        let mut bad = outcomes(&cs, 2);
        if failure_first {
            bad[0] = EvaluationOutcome::Failure {
                error: MathError::new(ErrorKind::Reserved, "failure"),
            };
        }
        bad[cs.len() - 1] = success(&cs[cs.len() - 1], 3);
        assert_eq!(
            s.tell(bad).unwrap_err().kind(),
            ErrorKind::DimensionMismatch
        );
        assert_eq!(snapshot(&s), before);
        s.tell(outcomes(&cs, 2)).unwrap();
        control.tell(outcomes(&cs, 2)).unwrap();
        assert_eq!(snapshot(&s), snapshot(&control));
        for _ in 0..4 {
            if s.stop_reason().is_some() {
                break;
            }
            s.step(&mut |c| outcomes(c, 2)).unwrap();
            control.step(&mut |c| outcomes(c, 2)).unwrap();
            assert_eq!(snapshot(&s), snapshot(&control));
        }
    }
}

#[test]
fn cached_reproduction_progresses_without_empty_evaluations() {
    let mut s = Nsga3Session::new(config(0.0, 0.0, 42)).unwrap();
    let mut calls = 0;
    for _ in 0..5 {
        if s.stop_reason().is_some() {
            break;
        }
        s.step(&mut |cs| {
            assert!(!cs.is_empty());
            calls += 1;
            outcomes(cs, 2)
        })
        .unwrap();
    }
    assert_eq!(s.stop_reason(), Some(StopReason::IterationBudgetExhausted));
    assert_eq!(s.generation(), 3);
    assert_eq!(s.evaluations(), 8);
    assert_eq!(calls, 1);
}

#[test]
fn seeded_normal_and_mixed_trace() {
    for (cross, mutation, seed) in [(0.9, 0.1, 42), (0.4, 0.3, 17)] {
        let mut s = Nsga3Session::new(config(cross, mutation, seed)).unwrap();
        for _ in 0..5 {
            println!("{seed}: {}", snapshot(&s));
            if s.stop_reason().is_some() {
                break;
            }
            s.step(&mut |cs| outcomes(cs, 2)).unwrap();
        }
        assert_eq!(s.stop_reason(), Some(StopReason::IterationBudgetExhausted));
    }
}

#[test]
fn valid_failures_record_all_successes_and_last_failure() {
    let mut s = Nsga3Session::new(config(0.9, 0.1, 7)).unwrap();
    let cs = s.ask();
    let mut batch = outcomes(&cs, 2);
    batch[0] = EvaluationOutcome::Failure {
        error: MathError::new(ErrorKind::Reserved, "first"),
    };
    batch[3] = EvaluationOutcome::Failure {
        error: MathError::new(ErrorKind::Reserved, "last"),
    };
    s.tell(batch).unwrap();
    assert_eq!(s.evaluations(), 6);
    assert_eq!(s.objectives(), Some(2));
    assert_eq!(s.ask().len(), 2);
    assert_eq!(s.stop_reason(), Some(StopReason::Failed));
    assert_eq!(s.failure().unwrap().message(), "last");
}

#[test]
fn established_arity_rejects_late_mismatch_without_mutation() {
    let mut s = Nsga3Session::new(config(0.9, 0.1, 42)).unwrap();
    s.step(&mut |cs| outcomes(cs, 2)).unwrap();
    let before = snapshot(&s);
    let cs = s.ask();
    assert!(cs.len() > 1);
    let mut bad = outcomes(&cs, 2);
    bad[cs.len() - 1] = success(&cs[cs.len() - 1], 3);
    assert_eq!(
        s.tell(bad).unwrap_err().kind(),
        ErrorKind::DimensionMismatch
    );
    assert_eq!(snapshot(&s), before);
}
