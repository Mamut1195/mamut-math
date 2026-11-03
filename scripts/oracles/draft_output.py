"""Draft-only output and current provenance for offline generators (stdlib only)."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", *args], cwd=ROOT)


def source_identity() -> dict:
    """Bind HEAD and dirty state to raw contents, including untracked source."""
    paths = sorted(set(git("ls-files", "-co", "--exclude-standard", "-z").decode().split("\0")) - {""})
    files = {
        path: sha256((ROOT / path).read_bytes()) if (ROOT / path).is_file() else "MISSING"
        for path in paths
    }
    return {
        "worktree": str(ROOT),
        "head": git("rev-parse", "HEAD").decode().strip(),
        "base_revision": git("rev-parse", "HEAD").decode().strip(),
        "head_tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "branch": git("branch", "--show-current").decode().strip(),
        "dirty": bool(git("status", "--porcelain=v1", "--untracked-files=all")),
        "status": git("status", "--porcelain=v1", "--untracked-files=all").decode(),
        "content_sha256_raw": sha256(json.dumps(files, sort_keys=True).encode()),
        "files_sha256_raw": files,
    }


def output_directory() -> Path:
    parser = argparse.ArgumentParser(description="Generate a draft only; human review required before any future adoption.")
    parser.add_argument("--output", required=True, type=Path, help="New directory under the system temporary directory, outside the repository")
    output = parser.parse_args().output.resolve()
    if not output.is_relative_to(Path(tempfile.gettempdir()).resolve()) or output.is_relative_to(ROOT):
        parser.error("--output must be under the system temporary directory and outside the repository")
    if not output.parent.is_dir():
        parser.error("--output parent directory must already exist")
    if output.exists():
        parser.error("--output must not exist; drafts are never overwritten")
    return output


def write_draft(output: Path, filename: str, artifact: bytes, source: dict, *, inputs: dict, tools: dict, historical_attribution: dict, commands: list | None = None) -> None:
    """Write a new bundle, never a verification reference or an existing file."""
    if source_identity() != source:
        raise RuntimeError("source changed during generation; discard this run")
    provenance = {
        "schema": "MAMUT-DraftGeneration/1",
        "status": "DRAFT_REQUIRES_HUMAN_REVIEW",
        "adopted_as_verification_reference": False,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "argv": sys.argv,
        "commands": commands or [],
        "source": source,
        "inputs": inputs,
        "current_generator_tools": tools,
        "historical_attribution": historical_attribution,
        "historical_attribution_note": "Committed input attribution only; these historical tools/experiments were not re-executed by this generator.",
        "artifact": {"path": filename, "bytes": len(artifact), "sha256_raw": sha256(artifact)},
        "digest_policy": "Artifact/source/input digests are raw SHA-256. Registry comparison alone uses the existing explicit five-path canonical-crlf-v1 allowlist.",
    }
    output.mkdir(exist_ok=False)
    with (output / filename).open("xb") as handle:
        handle.write(artifact)
    with (output / "provenance.json").open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(provenance, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print(f"DRAFT_REQUIRES_HUMAN_REVIEW: {output}")


def version(command: str) -> str:
    return subprocess.check_output([command, "--version"], cwd=ROOT).decode().strip()
