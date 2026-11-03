//! Offline draft computation primitive. Supported provenance entrypoint:
//! python scripts/oracles/regenerate_baseline_quality.py --output <new-temp-directory>
//! No file writes, no tests, no mathematical certification. Historical sensitivity
//! ledger text is retained as attribution only; no mutation experiment runs here.

#[path = "../tests/support/mod.rs"]
mod support;

use std::fmt::Write as _;
use support::harness::{self, baseline_pipeline, evaluate_gate, seed_metrics, BandReport};
use support::regression::{
    applied_band_row, band_rationale, oracle_problem, registry_sha256_hex, repo_root,
    strict_band_row, CORPUS_SEEDS, REGISTRY_FILES, SAME_BUILD_EXACT_TOLERANCE,
};

fn main() {
    if std::env::args().skip(1).collect::<Vec<_>>() != ["--draft-stdout"] {
        eprintln!("Use scripts/oracles/regenerate_baseline_quality.py --output <new-temp-directory> for a draft with provenance");
        std::process::exit(2);
    }
    print!("{}", generate_baseline_quality_json());
}

fn escape(input: &str) -> String {
    let mut out = String::with_capacity(input.len() + 2);
    for ch in input.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            other => out.push(other),
        }
    }
    out
}

fn jstr(input: &str) -> String {
    format!("\"{}\"", escape(input))
}

fn jnum(value: f64) -> String {
    if value.fract() == 0.0 && value.abs() < 1e15 {
        format!("{value:.1}")
    } else {
        format!("{value:?}")
    }
}

fn generate_baseline_quality_json() -> String {
    let mut out = String::new();
    out.push_str("{\n");
    out.push_str("  \"schema_version\": 1,\n");
    out.push_str("  \"fixture_name\": \"vv001_baseline_quality\",\n");
    out.push_str(
        "  \"generated_by\": \"examples/baseline_quality_draft.rs::generate_baseline_quality_json()\",\n",
    );
    out.push_str(
        "  \"problem_config\": {\"population\": 92, \"generations\": 99, \"eval_budget\": 9200, \
         \"n_obj\": 3, \"divisions\": 12, \"reference_directions\": 91, \
         \"source_loop\": \"support/harness.rs (pymoo-faithful composition)\"},\n",
    );
    let _ = writeln!(
        out,
        "  \"same_build_exact_tolerance\": {},",
        jnum(SAME_BUILD_EXACT_TOLERANCE)
    );
    out.push_str(
        "  \"feasibility_semantics_note\": \"The per-seed HV/IGD+ values are honest only for \
         admissibility-filtered lanes: the quality loop evaluates the unconstrained DTLZ surface, \
         and the infeasibility filter is exercised separately in conformance_quality.rs. These \
         numbers are a same-build determinism anchor and a distributional quality band, not a \
         feasible-rate claim.\",\n",
    );
    let strict = strict_band_row();
    let _ = writeln!(
        out,
        "  \"strict_band\": {{\"hv_min_ratio\": {}, \"hv_degenerate_floor\": {}, \
         \"hv_abs_floor\": {}, \"igd_floor\": {}}},",
        jnum(strict.hv_min_ratio),
        jnum(strict.hv_degenerate_floor),
        jnum(strict.hv_abs_floor),
        jnum(strict.igd_floor)
    );

    let problems = ["dtlz1", "dtlz2", "dtlz7"];
    out.push_str("  \"problems\": {\n");
    for (pi, name) in problems.iter().enumerate() {
        let problem = support::dtlz::problem(name);
        let (hv_reference, reference_front, oracle_hv, oracle_igd) = oracle_problem(name);
        let mut ours = Vec::new();
        for &seed in &CORPUS_SEEDS {
            ours.push(seed_metrics(
                &problem,
                seed,
                &hv_reference,
                &reference_front,
                &baseline_pipeline(),
            ));
        }
        let report = BandReport {
            problem: problem.name,
            ours: ours.clone(),
            oracle_hv: oracle_hv.clone(),
            oracle_igd: oracle_igd.clone(),
        };
        let band = applied_band_row(name);
        let verdict = evaluate_gate(&report, band.spec());
        let strict_verdict = evaluate_gate(&report, strict.spec());

        let _ = writeln!(out, "    {}: {{", jstr(name));
        let _ = writeln!(
            out,
            "      \"hv_reference_point\": [{}],",
            hv_reference
                .iter()
                .map(|v| jnum(*v))
                .collect::<Vec<_>>()
                .join(", ")
        );
        let _ = writeln!(
            out,
            "      \"applied_band\": {{\"hv_min_ratio\": {}, \"hv_degenerate_floor\": {}, \
             \"hv_abs_floor\": {}, \"igd_floor\": {}}},",
            jnum(band.hv_min_ratio),
            jnum(band.hv_degenerate_floor),
            jnum(band.hv_abs_floor),
            jnum(band.igd_floor)
        );
        let _ = writeln!(
            out,
            "      \"band_rationale\": {},",
            jstr(band_rationale(name))
        );
        let _ = writeln!(
            out,
            "      \"strict_hv_shortfall_disclosed\": {},",
            !strict_verdict.ok
        );
        out.push_str("      \"per_seed\": [\n");
        for (i, &seed) in CORPUS_SEEDS.iter().enumerate() {
            let comma = if i + 1 == CORPUS_SEEDS.len() { "" } else { "," };
            let _ = writeln!(
                out,
                "        {{\"seed\": {seed}, \"hv\": {}, \"igd_plus\": {}}}{comma}",
                jnum(ours[i].hv),
                jnum(ours[i].igd_plus)
            );
        }
        out.push_str("      ],\n");
        let _ = writeln!(
            out,
            "      \"median_hv\": {},",
            jnum(harness::median(
                &ours.iter().map(|m| m.hv).collect::<Vec<_>>()
            ))
        );
        let _ = writeln!(
            out,
            "      \"max_igd_plus\": {},",
            jnum(
                ours.iter()
                    .map(|m| m.igd_plus)
                    .fold(f64::NEG_INFINITY, f64::max)
            )
        );
        let _ = writeln!(
            out,
            "      \"oracle_median_hv\": {},",
            jnum(harness::median(&oracle_hv))
        );
        let _ = writeln!(
            out,
            "      \"oracle_median_igd_plus\": {},",
            jnum(harness::median(&oracle_igd))
        );
        let _ = writeln!(out, "      \"band_pass\": {},", verdict.ok);
        let _ = writeln!(out, "      \"band_detail\": {}", jstr(&verdict.detail));
        let comma = if pi + 1 == problems.len() { "" } else { "," };
        let _ = writeln!(out, "    }}{comma}");
    }
    out.push_str("  },\n");

    // Fixture SHA-256 registry (self excluded: hashing the file that contains the
    // registry would be circular).
    out.push_str("  \"fixture_registry\": [\n");
    for (i, path) in REGISTRY_FILES.iter().enumerate() {
        let comma = if i + 1 == REGISTRY_FILES.len() {
            ""
        } else {
            ","
        };
        let _ = writeln!(
            out,
            "    {{\"path\": {}, \"sha256\": {}}}{comma}",
            jstr(path),
            jstr(
                &registry_sha256_hex(
                    path,
                    &std::fs::read(repo_root().join(path)).expect("registry input readable")
                )
                .expect("registry comparison policy")
            )
        );
    }
    out.push_str("  ],\n");

    // Sensitivity evidence (filled from the real one-off local mutation
    // experiments performed during the ticket; the mutated files were restored
    // byte-exact and never committed; see the ledger notes and the disclosed
    // invalid applied-band probe).
    out.push_str("  \"sensitivity_evidence\": {\n");
    out.push_str(
        "    \"method\": \"local one-off mutations, each re-run against the affected lane and \
         restored byte-exact before commit: (1) category A expected-hash flip; (2) category C \
         committed per-seed HV digit flip (real experiment, see ledger notes)\",\n",
    );
    out.push_str("    \"ledger\": [\n");
    out.push_str(
        "      {\"target\": \"support/regression.rs LEGACY_EXPECTED_HASHES[0]\", \
         \"expected_failure\": true, \"observed_failure\": true, \
         \"failing_test\": \"regression_legacy_parity::seed_replay_matches_committed_hashes\", \
         \"restored\": true},\n",
    );
    out.push_str(
        "      {\"target\": \"baseline_quality.json problems.dtlz2.per_seed[0].hv\", \
         \"expected_failure\": true, \"observed_failure\": true, \
         \"failing_test\": \"regression_quality_fast::dtlz2_fast_slice_matches_committed_exactly\", \
         \"restored\": true, \"note\": \"real experiment 2026-10-01: one 1e-9 digit flipped \
         0.737850666411017 -> 0.737850667411017 (delta 1e-9 > the 1e-12 same-build tolerance); \
         exactly one test failed, dtlz2_fast_slice_matches_committed_exactly at seed 0 HV, while \
         dtlz2_fast_slice_band_passes still passed; fixture restored byte-exact to SHA-256 \
         c74f4b1a9fd649e75a5aa36ba0617fff0af5ad5ea0f3671a1dcec8e469fe4297, LastWriteTime \
         touched, fast lane re-run green; this recorded digest is the fixture digest taken at probe \
         time - the sensitivity_evidence block was edited afterwards, so the current committed \
         file digest differs from it by exactly those later ledger edits\"}\n",
    );
    out.push_str("    ],\n");
    out.push_str(
        "    \"disclosed_limitation\": \"the earlier probe that mutated baseline_quality.json \
         problems.dtlz2.applied_band.hv_min_ratio did NOT detect corruption and is withdrawn as \
         invalid evidence: applied_band fixture rows are registry duplicates and are NOT \
         currently the source of the runtime band gate for regression_quality_fast, which reads \
         the pre-registered constants in support/regression.rs applied_band_row; constants and \
         fixture rows are kept equal today (the report-path fast_quality_status does read the \
         fixture band rows via band_from_json). Wiring applied_band_row to read the fixture \
         directly is a documented follow-up outside this ticket.\"\n",
    );
    out.push_str("  }\n");
    out.push_str("}\n");
    out
}
