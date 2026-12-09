#!/usr/bin/env python3
"""Move subtitle inputs, run setup, and copy the dated batch path."""

import subprocess
import sys
from pathlib import Path

import move_subs


SETUP_SCRIPT = Path(__file__).resolve().with_name("setup_subs.py")


def setup_and_copy(plan: dict[Path, list[Path]], root: Path) -> int:
    status = 0
    failed_batches: set[Path] = set()
    for destination, sources in plan.items():
        if destination.name == "edited":
            continue
        if not any(path.suffix.lower() == ".docx" for path in sources):
            print(f"[skip] no DOCX to set up in {destination}")
            continue
        try:
            subprocess.run(
                [sys.executable, str(SETUP_SCRIPT), "--video-source", str(sources[0].parent.resolve()), str(destination)],
                cwd=destination,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as exc:
            print(f"[error] setup failed for {destination}: {exc}", file=sys.stderr)
            failed_batches.add(destination)
            status = 1

    for destination in plan:
        label = "partial" if destination in failed_batches else "ready"
        print(f"[{label}] {destination.relative_to(root).as_posix()}")
    clipboard_path = str(next(iter(plan)).resolve())
    try:
        subprocess.run(["wl-copy"], input=clipboard_path, text=True, check=True)
        print(f"[copied] {clipboard_path}")
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f"[warn] could not copy the batch path: {exc}", file=sys.stderr)
        status = 1
    return status


if __name__ == "__main__":
    raise SystemExit(move_subs.main(after_move=setup_and_copy, description=__doc__))
