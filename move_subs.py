#!/usr/bin/env python3
"""Move subtitle inputs from Downloads into dated programme folders."""

import argparse
import json
import re
import shutil
import sys
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import rename_subs


DOWNLOADS = Path("/mnt/c/Users/026422/Downloads")
SUBTITLE_ROOT = Path.home() / "text" / "subs"
PROGRAMMES = json.loads(
    Path(__file__).resolve().with_name("programmes.json").read_text(encoding="utf-8")
)
NAME_ALIASES = {
    "看中醫": "大愛學漢醫",
    "大愛全紀錄": "大愛全紀實",
    "靜思書軒心靈講座": "心靈講座",
    "格師父": "精舍日常",
}


def normalized_name(name: str) -> str:
    return re.sub(r"[^\w]+|_", " ", re.sub(r"['’]", "", name.casefold())).strip()


def match_programme(name: str) -> str | None:
    normalized = f" {normalized_name(name)} "
    matches = {slug for slug in PROGRAMMES.values() if f" {normalized_name(slug)} " in normalized}
    matches.update(slug for chinese, slug in PROGRAMMES.items() if chinese in name)
    matches.update(PROGRAMMES[chinese] for alias, chinese in NAME_ALIASES.items() if alias in name)
    return next(iter(matches)) if len(matches) == 1 else None


def edited_destination(path: Path, root: Path, programme: str | None) -> Path | None:
    final_name = rename_subs.final_name_for(path)
    draft_name = final_name.stem.removesuffix(rename_subs.FINAL_SUFFIX) + "_al.docx"
    drafts = []
    for pattern in ("*/output", "*/*/output", "*/20[0-9][0-9]/*/output"):
        for output in root.glob(pattern):
            parts = output.relative_to(root).parts
            if any(part.startswith(".") for part in parts):
                continue
            if programme and parts[0] != programme and match_programme(path.stem) != programme:
                continue
            if (output / draft_name).is_file():
                drafts.append(output)
    if len(drafts) != 1:
        reason = "no matching draft" if not drafts else "multiple matching drafts"
        print(f"[skip] {reason}: {path.name}")
        return None
    destination = drafts[0].parent / "edited"
    for name in (path.name, final_name.name):
        target = destination / name
        if target.exists() or target.is_symlink():
            print(f"[skip] edit already exists: {target}")
            return None
    return destination


def build_plan(source: Path, root: Path, date: str, programme: str | None = None) -> dict[Path, list[Path]]:
    groups: dict[str, list[Path]] = {}
    plan: dict[Path, list[Path]] = {}
    for path in sorted(source.iterdir()):
        if (
            path.name.startswith((".", "~$"))
            or path.suffix.lower() not in {".txt", ".docx"}
            or path.is_symlink()
            or not path.is_file()
        ):
            continue
        if rename_subs.is_rename_candidate(path):
            destination = edited_destination(path, root, programme)
            if destination is not None:
                plan.setdefault(destination, []).append(path)
            continue
        slug = match_programme(path.stem)
        if slug is not None and (programme is None or slug == programme):
            groups.setdefault(slug, []).append(path)

    for slug, paths in groups.items():
        programme_dir = root / slug
        destination = programme_dir / date
        suffix = 2
        while destination.exists() or destination.is_symlink():
            destination = programme_dir / f"{date}-{suffix}"
            suffix += 1
        plan[destination] = paths
    return plan


def move_batches(plan: dict[Path, list[Path]]) -> None:
    for destination, files in plan.items():
        if destination.is_symlink():
            raise OSError(f"refusing to move into symlink: {destination}")
        destination.mkdir(parents=True, exist_ok=destination.name == "edited")
        for source in files:
            target = destination / source.name
            if target.exists() or target.is_symlink():
                raise FileExistsError(f"destination already exists: {target}")
            try:
                shutil.move(source, target)
            except OSError as exc:
                raise OSError(f"could not move {source} to {destination}: {exc}") from exc
            print(f"[moved] {destination / source.name}")


def main(
    *,
    after_move: Callable[[dict[Path, list[Path]], Path], int] | None = None,
    description: str | None = __doc__,
) -> int:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("source", nargs="?", type=Path, default=DOWNLOADS)
    parser.add_argument("--root", type=Path, default=SUBTITLE_ROOT)
    parser.add_argument("--programme", help="limit the move to one Chinese name or English folder name")
    parser.add_argument("--dry-run", action="store_true", help="show matches without moving files")
    args = parser.parse_args()
    programme = match_programme(args.programme) if args.programme else None
    if args.programme and programme is None:
        parser.error(f"unknown or ambiguous programme: {args.programme}")
    date = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%m%d")
    try:
        root = args.root.expanduser().resolve()
        plan = build_plan(args.source.expanduser(), root, date, programme)
        if not plan:
            print(f"[skip] no matching subtitle files in {args.source.expanduser()}")
            return 0
        if args.dry_run:
            for destination, files in plan.items():
                for source in files:
                    print(f"[target] {source} -> {destination / source.name}")
            return 0
        move_batches(plan)
        if after_move is not None:
            return after_move(plan, root)
    except OSError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
