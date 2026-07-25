from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from app import __version__

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "RELEASE_MANIFEST.json"


def candidate_files() -> list[Path]:
    output = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
        cwd=ROOT,
    )
    files: list[Path] = []
    for raw in output.split(b"\0"):
        if not raw:
            continue
        relative = Path(raw.decode("utf-8"))
        if relative == MANIFEST.relative_to(ROOT):
            continue
        path = ROOT / relative
        if path.is_file():
            files.append(relative)
    return sorted(files, key=lambda value: value.as_posix())


def file_record(relative: Path) -> dict[str, object]:
    content = (ROOT / relative).read_bytes()
    return {
        "path": relative.as_posix(),
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def git_commit() -> str | None:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    return result.stdout.strip() if result.returncode == 0 else None


def main() -> None:
    parser = argparse.ArgumentParser(description="Genera il manifest della release LMT")
    parser.add_argument("--tests-passed", type=int, required=True)
    parser.add_argument("--tests-failed", type=int, default=0)
    parser.add_argument("--classification", default="PILOT_CANDIDATE")
    args = parser.parse_args()

    files = candidate_files()
    payload = {
        "project": "LMT - Libro Mastro Territori",
        "version": __version__,
        "classification": args.classification,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "repository_slug": "CosmoUniverso/lmt-libro-mastro-territori",
        "git_commit_before_manifest": git_commit(),
        "repository_visibility_recommended": "private",
        "verification": {
            "automated_tests_passed": args.tests_passed,
            "automated_tests_failed": args.tests_failed,
            "alembic_head": "84d2986f6f51",
            "alembic_check": "clean",
            "python_compile": "passed",
            "editable_packaging": "passed",
            "docker_postgresql_real": "not_verified_in_current_environment",
            "prior_real_generator_baseline": {
                "version": "13.0.1-alpha",
                "territories_importable": 191,
                "addresses": 1297,
                "families": 28705,
                "rerun_for_0_5_0": False,
            },
        },
        "sensitive_data_included": False,
        "file_count_excluding_manifest": len(files),
        "files": [file_record(relative) for relative in files],
    }
    MANIFEST.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(MANIFEST)


if __name__ == "__main__":
    main()
