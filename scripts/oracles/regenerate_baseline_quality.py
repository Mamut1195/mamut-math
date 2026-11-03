"""Explicit draft generator; never invoked by Rust verification selectors."""

import json
import subprocess
import sys

import draft_output as draft


def main() -> None:
    output = draft.output_directory()
    source = draft.source_identity()
    # This example only emits bytes to stdout; it cannot write a fixture.
    command = ["cargo", "run", "--locked", "--offline", "-p", "mamut-nsga3", "--example", "baseline_quality_draft", "--", "--draft-stdout"]
    artifact = subprocess.check_output(command, cwd=draft.ROOT)
    payload = json.loads(artifact)
    fixture_root = draft.ROOT / "crates/mamut-nsga3/tests/fixtures"
    oracle = json.loads((fixture_root / "conformance/pymoo_dtlz_oracle.json").read_bytes())
    draft.write_draft(
        output, "baseline_quality.json", artifact, source,
        inputs={
            "seeds": list(range(8)),
            "problem_config": payload["problem_config"],
            "rng": {"algorithm": "mamut.chacha20-std", "version": 1},
            "fixtures_sha256_raw": {p.relative_to(draft.ROOT).as_posix(): draft.sha256(p.read_bytes()) for p in sorted(fixture_root.rglob("*")) if p.is_file()},
        },
        tools={"python": sys.version, "python_executable": sys.executable, "cargo": draft.version("cargo"), "rustc": draft.version("rustc"), "crate_version": "0.1.0"},
        historical_attribution={"committed_pymoo_oracle": oracle["provenance"], "sensitivity_evidence": "Historical VV-001 ledger copied into draft payload; no mutation experiment is run here."},
        commands=[command],
    )


if __name__ == "__main__":
    main()
