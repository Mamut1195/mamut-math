//! PERF002 native subset: public kernels and the actual positional session.
//! See docs/validation/PERF002-NATIVE-BASELINE.md for measurement semantics.
mod native_perf_support;

use mamut_math_core::{
    Candidate, Diagnostics, EvaluationOutcome, Feasibility, MamutRng, ObjectiveValues, Seed,
    StopReason, ValidFloat, Variable, VariableId, VariableKind,
};
use mamut_nsga3::{
    fast_nondominated_sort, hypervolume, igd_plus, select_environmental, uniform_reference_points,
    Nsga3Config, Nsga3Session,
};
use native_perf_support::{Counts, ENABLED};
use std::hint::black_box;
use std::io::{self, Write};
use std::time::Instant;

#[global_allocator]
static ALLOCATOR: native_perf_support::Probe = native_perf_support::Probe;

#[derive(Clone, Copy)]
struct Config {
    n: usize,
    m: usize,
    p: usize,
    seed: u64,
    warmup: usize,
    reps: usize,
    iterations: usize,
    regression: bool,
}

#[derive(Clone, Copy, Debug, PartialEq)]
struct Answer {
    checksum: u64,
    count: usize,
    value: f64,
}

fn hash(values: impl IntoIterator<Item = u64>) -> u64 {
    values.into_iter().fold(0xcbf29ce484222325, |h, x| {
        x.to_le_bytes()
            .into_iter()
            .fold(h, |h, b| (h ^ u64::from(b)).wrapping_mul(0x100000001b3))
    })
}

fn indices(values: &[usize]) -> Answer {
    Answer {
        checksum: hash(values.iter().map(|&i| i as u64)),
        count: values.len(),
        value: values.iter().sum::<usize>() as f64,
    }
}

fn matrix(values: &[Vec<f64>]) -> Answer {
    assert!(values.iter().flatten().all(|x| x.is_finite()));
    Answer {
        checksum: hash(values.iter().flat_map(|row| {
            std::iter::once(row.len() as u64).chain(row.iter().map(|x| x.to_bits()))
        })),
        count: values.len(),
        value: values.iter().flatten().sum(),
    }
}

// Preparation, assertions, checksum, formatting and output destruction are
// outside the timed/probed region. Inputs stay alive until after validation.
fn measure<I, O>(
    phase: &str,
    c: Config,
    mut prepare: impl FnMut() -> I,
    mut operation: impl FnMut(&mut I) -> O,
    mut validate: impl FnMut(&I, &O) -> Answer,
) {
    let mut expected = None;
    for sample in 0..c.warmup + c.reps {
        let mut elapsed = 0;
        let mut counts = Counts::default();
        let mut answer = None;
        for _ in 0..c.iterations {
            let mut input = prepare();
            native_perf_support::begin();
            let start = Instant::now();
            let output = black_box(operation(black_box(&mut input)));
            let ns = start.elapsed().as_nanos();
            let observed = native_perf_support::end();
            elapsed += ns;
            counts.calls += observed.calls;
            counts.bytes += observed.bytes;
            counts.freed += observed.freed;
            counts.peak_delta = counts.peak_delta.max(observed.peak_delta);
            let result = validate(&input, &output);
            assert!(result.value.is_finite());
            if let Some(previous) = expected {
                assert_eq!(result, previous, "non-repeatable answer in {phase}");
            }
            expected = Some(result);
            answer = Some(result);
        }
        if sample >= c.warmup {
            let answer = answer.unwrap();
            let wall = if ENABLED {
                "null".into()
            } else {
                elapsed.to_string()
            };
            let calls = if ENABLED {
                counts.calls.to_string()
            } else {
                "null".into()
            };
            let bytes = if ENABLED {
                counts.bytes.to_string()
            } else {
                "null".into()
            };
            let freed = if ENABLED {
                counts.freed.to_string()
            } else {
                "null".into()
            };
            let peak = if ENABLED {
                counts.peak_delta.to_string()
            } else {
                "null".into()
            };
            println!(
                "{{\"type\":\"sample\",\"phase\":\"{phase}\",\"sample\":{},\"n\":{},\"m\":{},\"p\":{},\"seed\":{},\"iterations\":{},\"regression\":{},\"allocation_probe\":{},\"wall_ns\":{wall},\"allocation_calls\":{calls},\"requested_bytes\":{bytes},\"freed_bytes\":{freed},\"peak_live_delta_bytes\":{peak},\"checksum\":\"{:016x}\",\"output_count\":{},\"value\":{}}}",
                sample - c.warmup, c.n, c.m, c.p, c.seed, c.iterations,
                c.regression, ENABLED, answer.checksum, answer.count, answer.value
            );
        }
    }
}

// Analytic nondominated line: first two coordinates trade off, extra axes 1/2.
fn front(n: usize, m: usize) -> Vec<Vec<f64>> {
    (0..n)
        .map(|i| {
            let x = i as f64 / (n - 1) as f64;
            let mut row = vec![0.5; m];
            row[0] = x;
            row[1] = 1.0 - x;
            row
        })
        .collect()
}

fn check_unique(values: &[usize], len: usize, upper: usize) {
    assert_eq!(values.len(), len);
    let mut seen = vec![false; upper];
    for &i in values {
        assert!(i < upper && !seen[i]);
        seen[i] = true;
    }
}

fn kernels(case: &str, c: Config) {
    let f = front(c.n, c.m);
    match case {
        "sort" => measure(
            "sort",
            c,
            || (),
            |_| {
                if c.regression {
                    // Benchmark-only positive control. Same answer, deliberately
                    // repeated public work and one explicit additional allocation.
                    let extra = black_box(vec![7u8; 65_536]);
                    for _ in 0..7 {
                        black_box(fast_nondominated_sort(black_box(&f)).unwrap());
                    }
                    black_box(extra);
                }
                fast_nondominated_sort(&f).unwrap()
            },
            |_, out| {
                assert_eq!(out.len(), 1);
                assert_eq!(out[0], (0..c.n).collect::<Vec<_>>());
                indices(&out[0])
            },
        ),
        "selection" => {
            let refs = uniform_reference_points(c.m, c.p).unwrap();
            measure(
                "selection",
                c,
                || MamutRng::root(&Seed::from_u64(c.seed)),
                |rng| select_environmental(&f, c.n / 2, &refs, rng).unwrap(),
                |_, out| {
                    check_unique(out, c.n / 2, c.n);
                    indices(out)
                },
            );
        }
        "lattice" => measure(
            "lattice",
            c,
            || (),
            |_| uniform_reference_points(c.m, c.p).unwrap(),
            |_, out| {
                let count = (1..c.m).fold(1, |v, k| v * (c.p + k) / k);
                assert_eq!(out.len(), count);
                for row in out {
                    assert_eq!(row.len(), c.m);
                    assert!(row.iter().all(|&x| (0.0..=1.0).contains(&x)));
                    assert!((row.iter().sum::<f64>() - 1.0).abs() < 1e-12);
                }
                // Check uniqueness as well as simplex membership/cardinality.
                for (i, row) in out.iter().enumerate() {
                    assert!(!out[..i].contains(row));
                }
                matrix(out)
            },
        ),
        "hv" => {
            let reference = vec![2.0; c.m];
            // Exact 2D staircase union; additional constant axes extrude it.
            let expected = (0..c.n)
                .map(|i| {
                    let x = i as f64 / (c.n - 1) as f64;
                    let next = if i + 1 == c.n {
                        2.0
                    } else {
                        (i + 1) as f64 / (c.n - 1) as f64
                    };
                    (next - x) * (1.0 + x)
                })
                .sum::<f64>()
                * 1.5_f64.powi((c.m - 2) as i32);
            measure(
                "hv",
                c,
                || (),
                |_| hypervolume(&f, &reference).unwrap(),
                |_, &out| {
                    assert!((out - expected).abs() < 1e-11);
                    Answer {
                        checksum: hash([out.to_bits()]),
                        count: c.n,
                        value: out,
                    }
                },
            );
        }
        "igd" => {
            let shifted: Vec<Vec<f64>> = f
                .iter()
                .map(|r| r.iter().map(|x| x + 0.125).collect())
                .collect();
            let expected = 0.125 * (c.m as f64).sqrt();
            measure(
                "igd",
                c,
                || (),
                |_| igd_plus(&shifted, &f).unwrap(),
                |_, &out| {
                    // The matching line point minimizes the clipped squared
                    // distance: shifts on the tradeoff axes cancel cross terms.
                    assert!((out - expected).abs() < 1e-12);
                    Answer {
                        checksum: hash([out.to_bits()]),
                        count: c.n,
                        value: out,
                    }
                },
            );
        }
        _ => panic!("unknown kernel case"),
    }
}

fn config(c: Config) -> Nsga3Config {
    let variables = vec![Variable::new(
        VariableId(0),
        VariableKind::continuous(ValidFloat::new(0.0).unwrap(), ValidFloat::new(1.0).unwrap())
            .unwrap(),
    )
    .unwrap()];
    Nsga3Config::new(
        c.n,
        1,
        0.9,
        0.1,
        5.0,
        50.0,
        c.p,
        Seed::from_u64(c.seed),
        variables,
    )
    .unwrap()
}

fn evaluate(candidates: &[Candidate], m: usize) -> Vec<EvaluationOutcome> {
    candidates
        .iter()
        .map(|candidate| {
            let x = candidate.as_slice()[0].get();
            let mut values = vec![ValidFloat::new(0.5).unwrap(); m];
            values[0] = ValidFloat::new(x).unwrap();
            values[1] = ValidFloat::new(1.0 - x).unwrap();
            EvaluationOutcome::Success {
                objectives: ObjectiveValues::new(values).unwrap(),
                constraints: Vec::new(),
                feasibility: Feasibility::Feasible,
                diagnostics: Diagnostics::new(Vec::new()),
            }
        })
        .collect()
}

fn candidates_answer(candidates: &[Candidate], c: Config) -> Answer {
    assert_eq!(candidates.len(), c.n);
    assert!(candidates
        .iter()
        .all(|v| v.len() == 1 && (0.0..=1.0).contains(&v.as_slice()[0].get())));
    Answer {
        checksum: hash(candidates.iter().map(|v| v.as_slice()[0].get().to_bits())),
        count: candidates.len(),
        value: candidates.iter().map(|v| v.as_slice()[0].get()).sum(),
    }
}

fn prepared(c: Config, offspring: bool) -> Nsga3Session {
    let mut session = Nsga3Session::new(config(c)).unwrap();
    if offspring {
        let outcomes = evaluate(&session.ask(), c.m);
        session.tell(outcomes).unwrap();
        assert_eq!(session.generation(), 1);
        assert!(session.stop_reason().is_none());
    }
    session
}

fn session(c: Config) {
    measure(
        "session_new",
        c,
        || Some(config(c)),
        |cfg| Nsga3Session::new(cfg.take().unwrap()).unwrap(),
        |_, out| candidates_answer(&out.ask(), c),
    );
    for offspring in [false, true] {
        let ask_phase = if offspring {
            "ask_offspring"
        } else {
            "ask_initial"
        };
        measure(
            ask_phase,
            c,
            || prepared(c, offspring),
            |s| s.ask(),
            |_, out| candidates_answer(out, c),
        );
        let eval_phase = if offspring {
            "evaluator_offspring"
        } else {
            "evaluator_initial"
        };
        measure(
            eval_phase,
            c,
            || prepared(c, offspring).ask(),
            |pending| evaluate(pending, c.m),
            |pending, out| {
                assert_eq!(out.len(), c.n);
                let rows: Vec<Vec<f64>> = out
                    .iter()
                    .map(|v| match v {
                        EvaluationOutcome::Success {
                            objectives,
                            feasibility,
                            ..
                        } => {
                            assert_eq!(*feasibility, Feasibility::Feasible);
                            objectives.as_slice().iter().map(|x| x.get()).collect()
                        }
                        _ => panic!("unexpected failure"),
                    })
                    .collect();
                assert_eq!(rows.len(), pending.len());
                for (row, candidate) in rows.iter().zip(pending) {
                    assert_eq!(row.len(), c.m);
                    assert_eq!(row[0], candidate.as_slice()[0].get());
                    assert_eq!(row[1], 1.0 - row[0]);
                    assert!(row[2..].iter().all(|&x| x == 0.5));
                }
                matrix(&rows)
            },
        );
        let tell_phase = if offspring {
            "tell_terminal"
        } else {
            "tell_initial"
        };
        measure(
            tell_phase,
            c,
            || {
                let s = prepared(c, offspring);
                let outcomes = evaluate(&s.ask(), c.m);
                (s, Some(outcomes))
            },
            |(s, outcomes)| s.tell(outcomes.take().unwrap()).unwrap(),
            |(s, _), out| {
                assert_eq!(s.objectives(), Some(c.m));
                assert_eq!(out.generation, 1);
                assert_eq!(out.evaluations, c.n as u64 * if offspring { 2 } else { 1 });
                assert_eq!(
                    out.stop_reason,
                    if offspring {
                        Some(StopReason::IterationBudgetExhausted)
                    } else {
                        None
                    }
                );
                assert!(s.failure().is_none());
                check_unique(
                    &out.selected_indices,
                    c.n,
                    c.n * if offspring { 2 } else { 1 },
                );
                if offspring {
                    assert!(s.ask().is_empty());
                }
                let a = indices(&out.selected_indices);
                Answer {
                    checksum: hash([
                        a.checksum,
                        out.evaluations,
                        out.generation as u64,
                        u64::from(offspring),
                    ]),
                    count: a.count,
                    value: out.evaluations as f64,
                }
            },
        );
    }
}

fn probe(c: Config) {
    measure(
        "empty",
        c,
        || (),
        |_| black_box(1u64),
        |_, &x| Answer {
            checksum: x,
            count: 0,
            value: 0.0,
        },
    );
    measure(
        "probe",
        c,
        || (),
        |_| {
            let mut bytes = black_box(Vec::<u8>::with_capacity(64));
            bytes.resize(64, 9);
            bytes.reserve_exact(64);
            bytes.resize(128, 9);
            black_box(bytes)
        },
        |_, out| {
            assert_eq!(out.len(), 128);
            assert!(out.iter().all(|&x| x == 9));
            Answer {
                checksum: hash(out.iter().map(|&v| u64::from(v))),
                count: out.len(),
                value: out.len() as f64,
            }
        },
    );
    // Direct alloc_zeroed/dealloc branch check, outside measurement. No unsafe
    // caller is needed: Box uses the allocator through its safe standard API.
    native_perf_support::begin();
    let zeroed = black_box(vec![0u64; 32]);
    black_box(&zeroed);
    drop(zeroed);
    let counts = native_perf_support::end();
    if ENABLED {
        assert_eq!(
            (counts.calls, counts.bytes, counts.freed, counts.peak_delta),
            (1, 256, 256, 256)
        );
    }
}

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    assert_eq!(
        args.len(),
        10,
        "case n m p seed warmup reps iterations regression handshake(0/1)"
    );
    let number = |i: usize| args[i].parse::<usize>().expect("unsigned integer argument");
    let c = Config {
        n: number(1),
        m: number(2),
        p: number(3),
        seed: args[4].parse().unwrap(),
        warmup: number(5),
        reps: number(6),
        iterations: number(7),
        regression: number(8) == 1,
    };
    assert!((2..=256).contains(&c.n) && (2..=5).contains(&c.m) && (1..=8).contains(&c.p));
    assert!(c.warmup <= 5 && (3..=31).contains(&c.reps) && (1..=128).contains(&c.iterations));
    assert!(number(8) <= 1 && number(9) <= 1);
    assert!(!c.regression || args[0] == "sort");
    assert!(args[0] != "hv" || (c.n <= 32 && c.m <= 3));
    if number(9) == 1 {
        println!(
            "{{\"type\":\"ready\",\"schema\":\"PERF002-native/1\",\"allocation_probe\":{ENABLED}}}"
        );
        io::stdout().flush().unwrap();
        io::stdin().read_line(&mut String::new()).unwrap();
    }
    match args[0].as_str() {
        "session" => session(c),
        "probe" => probe(c),
        "sort" | "selection" | "lattice" | "hv" | "igd" => kernels(&args[0], c),
        _ => panic!("unknown case"),
    }
    println!("{{\"type\":\"done\"}}");
    io::stdout().flush().unwrap();
    if number(9) == 1 {
        io::stdin().read_line(&mut String::new()).unwrap();
    }
}
