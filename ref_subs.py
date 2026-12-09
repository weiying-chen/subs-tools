#!/usr/bin/env python3
"""Build paired pre-edit/post-edit subtitle reference bundles."""

from __future__ import annotations

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from thumbnail_subs import english_youtube_title, sanitize_filename


DEFAULT_ROOT = Path.home() / "text" / "subs"
DEFAULT_LATEST_BATCH_COUNT = 6
SERIES_SLUGS = json.loads(
    Path(__file__).with_name("programmes.json").read_text(encoding="utf-8")
)
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = f"{{{W_NS}}}"
DATE_RE = re.compile(r"(?<!\d)(20\d{6})(?!\d)")
ARCHIVE_YEAR_RE = re.compile(r"20\d{2}")
LABELS = {
    "youtube": {"建議YT標題：", "建議YT標題:", "YT_TITLE_SUGGESTED:"},
    "title": {"建議標題：", "建議標題:", "TITLE_SUGGESTED:"},
    "intro": {"簡介：", "簡介:", "INTRO:"},
    "thumbnail": {"選圖：", "選圖:", "縮圖：", "縮圖:", "THUMBNAIL:"},
    "body": {"字幕：", "字幕:", "BODY:"},
}


@dataclass(frozen=True)
class Pair:
    key: str
    pre: Path
    post: Path


def discover_sources(root: Path) -> list[Path]:
    sources = []
    for folder in root.iterdir():
        if not folder.is_dir() or folder.name.startswith(".") or folder.name == "refs":
            continue
        if (folder / "output").is_dir() and (folder / "edited").is_dir():
            sources.append(folder)
            continue
        for batch in folder.iterdir():
            if (batch / "output").is_dir() and (batch / "edited").is_dir():
                sources.append(batch)
            elif batch.is_dir() and ARCHIVE_YEAR_RE.fullmatch(batch.name):
                sources.extend(
                    archived for archived in batch.iterdir()
                    if (archived / "output").is_dir() and (archived / "edited").is_dir()
                )
    return sorted(sources)


def normalized_stem(path: Path, suffix: str) -> str:
    stem = path.stem
    return stem[: -len(suffix)] if stem.endswith(suffix) else stem


def discover_pairs(
    sources: Path | list[Path], series: str | None = None
) -> list[Pair]:
    if isinstance(sources, Path):
        sources = [sources]
    pairs: list[Pair] = []
    for source in sources:
        pairs.extend(discover_source_pairs(source, series))
    return sorted(pairs, key=lambda pair: pair.key)


def discover_batches(
    sources: list[Path], series: str | None = None
) -> list[tuple[Path, list[Pair]]]:
    """Return one batch per folder, retaining every matched file in it."""
    batches: list[tuple[Path, list[Pair]]] = []
    for source in sources:
        pairs = discover_source_pairs(source, series)
        expected = {
            normalized_stem(path, "_al")
            for path in (source / "output").glob("*_al.docx")
            if not path.name.startswith("~$")
            and (series is None or series in normalized_stem(path, "_al"))
        }
        if pairs and expected == {pair.key for pair in pairs}:
            batches.append((source, pairs))
    return batches


def discover_source_pairs(source: Path, series: str | None = None) -> list[Pair]:
    output = source / "output"
    edited = source / "edited"
    pre_by_key = {
        normalized_stem(path, "_al"): path
        for path in output.glob("*_al.docx")
        if not path.name.startswith("~$")
    }
    post_by_key = {
        normalized_stem(path, "_final"): path
        for path in edited.glob("*_final.docx")
        if not path.name.startswith("~$")
    }
    return [
        Pair(key, pre_by_key[key], post_by_key[key])
        for key in sorted(pre_by_key.keys() & post_by_key.keys())
        if series is None or series in key
    ]


def pair_date(pair: Pair) -> tuple[int, str]:
    match = DATE_RE.search(pair.key)
    return (int(match.group(1)) if match else 0, pair.key)


def source_order(source: Path) -> tuple[str, int, str]:
    date = re.fullmatch(r"(20\d{2})-(\d{2})-(\d{2})(?:-(\d+))?", source.name)
    if date:
        year, month, day, suffix = date.groups()
        return ("~date", int(year + month + day), f"{int(suffix or 1):08d}")
    short = re.fullmatch(r"(\d{4})(?:-(\d+))?", source.name)
    if short:
        year = source.parent.name
        if not ARCHIVE_YEAR_RE.fullmatch(year):
            year = str(datetime.now(ZoneInfo("Asia/Taipei")).year)
        month_day, suffix = short.groups()
        return ("~date", int(year + month_day), f"{int(suffix or 1):08d}")
    match = re.fullmatch(r"([^0-9]*)([0-9]+)", source.name)
    if match:
        return (match.group(1), int(match.group(2)), source.name)
    return (source.name, 0, source.name)


def latest_batches(
    batches: list[tuple[Path, list[Pair]]],
    limit: int = DEFAULT_LATEST_BATCH_COUNT,
) -> list[tuple[Path, list[Pair]]]:
    ordered = sorted(batches, key=lambda batch: source_order(batch[0]))
    return ordered[-limit:]


def docx_paragraphs(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    paragraphs: list[str] = []
    for paragraph in root.iter(W + "p"):
        parts: list[str] = []
        for node in paragraph.iter():
            if node.tag == W + "t":
                parts.append(node.text or "")
            elif node.tag == W + "tab":
                parts.append("\t")
            elif node.tag in {W + "br", W + "cr"}:
                parts.append("\n")
        paragraphs.append("".join(parts).strip())
    return paragraphs


def label_index(lines: list[str], kind: str) -> int:
    for index, line in enumerate(lines):
        if line in LABELS[kind]:
            return index
    raise ValueError(f"missing {kind} label")


def next_nonempty(lines: list[str], start: int) -> str:
    for line in lines[start + 1 :]:
        if line:
            return line
    return ""


def normalized_lines(lines: list[str]) -> list[str]:
    output: list[str] = []
    for line in lines:
        if not line and (not output or not output[-1]):
            continue
        output.append(line)
    while output and not output[-1]:
        output.pop()
    return output


def docx_to_txt(path: Path) -> str:
    lines = docx_paragraphs(path)
    youtube_index = label_index(lines, "youtube")
    title_index = label_index(lines, "title")
    intro_index = label_index(lines, "intro")
    thumbnail_index = label_index(lines, "thumbnail")
    body_index = label_index(lines, "body")
    youtube_title = next_nonempty(lines, youtube_index)
    title = next_nonempty(lines, title_index)
    intro = [line for line in lines[intro_index + 1 : thumbnail_index] if line]
    body = normalized_lines(lines[body_index + 1 :])
    thumbnail = sanitize_filename(english_youtube_title(youtube_title)) + ".png"
    rendered = [
        f"YT_TITLE_SUGGESTED: {youtube_title}",
        "",
        f"TITLE_SUGGESTED: {title}",
        "",
        "INTRO:",
        "",
        *sum(([line, ""] for line in intro), []),
        f"THUMBNAIL: {thumbnail}",
        "",
        "BODY:",
        "",
        *body,
    ]
    return "\n".join(rendered).rstrip() + "\n"


def render_bundle(series: str, batches: list[tuple[Path, list[Pair]]], *, all_pairs: bool = False) -> str:
    label = "All edited folders" if all_pairs else f"Latest {len(batches)}"
    scope = "全部" if all_pairs else "最近"
    lines = [
        f"# {series} — {label}",
        "",
        f"{scope} {len(batches)} 個有配對的{series}資料夾。每個資料夾內的所有配對檔案，"
        "均依序收錄 `output/` 的 pre-edit 與 `edited/` 的 post-edit，內容保留標準 TXT 欄位格式。",
    ]
    for source, pairs in batches:
        label = (
            f"{source.parent.name}/{source.name}"
            if ARCHIVE_YEAR_RE.fullmatch(source.parent.name)
            else source.name
        )
        lines.extend(["", "---", "", f"# {label}"])
        for pair in pairs:
            lines.extend(
                [
                    "",
                    f"## {pair.key}",
                    "",
                    "### Pre-edit (`output/`)",
                    "",
                    docx_to_txt(pair.pre).rstrip(),
                    "",
                    "### Post-edit (`edited/`)",
                    "",
                    docx_to_txt(pair.post).rstrip(),
                ]
            )
    return "\n".join(lines).rstrip() + "\n"


def refresh_all(root: Path, series: str, *, check: bool = False, dry_run: bool = False) -> int:
    batches = [
        (source, pairs)
        for source in sorted(discover_sources(root), key=source_order)
        if (pairs := discover_source_pairs(source, series))
    ]
    if not batches:
        print(f"[refs] no matched draft/final pairs for {series}", file=sys.stderr)
        return 1
    output = root / "refs" / f"{SERIES_SLUGS.get(series, series)}.md"
    content = render_bundle(series, batches, all_pairs=True)
    if output.exists() and output.read_text(encoding="utf-8") == content:
        print(f"[refs] up to date: {output}")
        return 0
    if check or dry_run:
        print(f"[refs] {'stale' if check else 'would update'}: {output}")
        return int(check)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(content, encoding="utf-8")
    print(f"[refs] updated: {output}")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", required=True, help="series name used for the reference folder and heading")
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT, help=f"subtitle root (default: {DEFAULT_ROOT})")
    parser.add_argument(
        "--latest",
        type=int,
        default=DEFAULT_LATEST_BATCH_COUNT,
        help=f"maximum number of latest batches to include (default: {DEFAULT_LATEST_BATCH_COUNT})",
    )
    parser.add_argument("--check", action="store_true", help="report a stale reference without rewriting it")
    parser.add_argument("--all", action="store_true", help="write one flat reference file with every matched pair")
    parser.add_argument("--dry-run", action="store_true", help="show the target without rewriting it")
    args = parser.parse_args(argv)
    if args.latest < 1:
        parser.error("--latest must be at least 1")
    return args


def main() -> int:
    args = parse_args()

    root = args.root.expanduser().resolve()
    if not root.is_dir():
        print(f"[error] subtitle root not found: {root}", file=sys.stderr)
        return 2
    if args.all:
        return refresh_all(root, args.series, check=args.check, dry_run=args.dry_run)
    sources = discover_sources(root)
    batches = latest_batches(
        discover_batches(sources, series=args.series), limit=args.latest
    )
    if not batches:
        print("[error] no complete folders found", file=sys.stderr)
        return 1
    output = root / "refs" / args.series / f"latest-{len(batches)}.md"
    content = render_bundle(args.series, batches)
    changed = not output.exists() or output.read_text(encoding="utf-8") != content
    if args.check:
        if changed:
            print(f"stale: {output}", file=sys.stderr)
            return 1
        print("reference file is up to date")
        return 0
    if args.dry_run:
        print(f"would update: {output}" if changed else "reference file is up to date")
        return 0
    output.parent.mkdir(parents=True, exist_ok=True)
    if changed:
        output.write_text(content, encoding="utf-8")
        print(f"updated: {output}")
    else:
        print("reference file is up to date")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
