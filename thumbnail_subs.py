#!/usr/bin/env python3
"""Export a subtitle DOCX thumbnail image using its English YouTube title."""

from __future__ import annotations

import argparse
from io import BytesIO
import os
import posixpath
import re
import sys
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile
import xml.etree.ElementTree as ET

from PIL import Image, ImageOps


WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
VML_NS = "urn:schemas-microsoft-com:vml"
NS = {"w": WORD_NS, "a": DRAWING_NS, "r": REL_NS, "rel": PKG_REL_NS, "v": VML_NS}
YT_TITLE_LABELS = (
    "建議YT標題：",
    "建議YT標題:",
    "YT_TITLE_SUGGESTED:",
)
TRAILING_PAREN_RE = re.compile(r"\s*[\(（][^()（）]*[\)）]\s*$")
UNSAFE_FILENAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
THUMBNAIL_RATIO_WIDTH = 16
THUMBNAIL_RATIO_HEIGHT = 9


def _paragraph_texts(docx_path: Path) -> list[str]:
    with ZipFile(docx_path) as docx:
        root = ET.fromstring(docx.read("word/document.xml"))

    texts: list[str] = []
    for paragraph in root.findall(".//w:body/w:p", NS):
        text = "".join(node.text or "" for node in paragraph.findall(".//w:t", NS))
        texts.append(text.strip())
    return texts


def english_youtube_title(title: str) -> str:
    title = TRAILING_PAREN_RE.sub("", title.strip()).strip()
    if not title:
        raise ValueError("YouTube title has no English portion.")
    return title


def youtube_title_for_docx(docx_path: Path) -> str:
    texts = _paragraph_texts(docx_path)
    for idx, text in enumerate(texts):
        for label in YT_TITLE_LABELS:
            if text == label:
                for candidate in texts[idx + 1 :]:
                    if candidate:
                        return candidate
            if text.startswith(label):
                candidate = text[len(label) :].strip()
                if candidate:
                    return candidate
    raise ValueError(f"no YouTube title found in {docx_path}")


def thumbnail_stem_for_docx(docx_path: Path) -> str:
    return sanitize_filename(english_youtube_title(youtube_title_for_docx(docx_path)))


def sanitize_filename(value: str) -> str:
    cleaned = UNSAFE_FILENAME_RE.sub("", value)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        raise ValueError("thumbnail filename is empty after sanitizing.")
    return cleaned


def _relationships_by_id(docx: ZipFile) -> dict[str, str]:
    try:
        root = ET.fromstring(docx.read("word/_rels/document.xml.rels"))
    except KeyError:
        return {}

    relationships: dict[str, str] = {}
    for rel in root.findall(".//rel:Relationship", NS):
        rel_id = rel.get("Id")
        target = rel.get("Target")
        if rel_id and target:
            relationships[rel_id] = target
    return relationships


def _first_document_image_name(docx: ZipFile) -> str | None:
    root = ET.fromstring(docx.read("word/document.xml"))
    relationships = _relationships_by_id(docx)
    for element, attribute in [
        *[(blip, f"{{{REL_NS}}}embed") for blip in root.findall(".//a:blip", NS)],
        *[(image_data, f"{{{REL_NS}}}id") for image_data in root.findall(".//v:imagedata", NS)],
    ]:
        rel_id = element.get(attribute)
        if not rel_id:
            continue
        target = relationships.get(rel_id)
        if not target:
            continue
        image_name = posixpath.normpath(posixpath.join("word", target))
        if image_name in docx.namelist():
            return image_name
    return None


def _center_crop_16_by_9(image_bytes: bytes) -> bytes | None:
    with Image.open(BytesIO(image_bytes)) as source:
        image = ImageOps.exif_transpose(source)
        width, height = image.size
        if width * THUMBNAIL_RATIO_HEIGHT == height * THUMBNAIL_RATIO_WIDTH:
            return None

        scale = min(
            width // THUMBNAIL_RATIO_WIDTH,
            height // THUMBNAIL_RATIO_HEIGHT,
        )
        if scale <= 0:
            return None

        crop_width = THUMBNAIL_RATIO_WIDTH * scale
        crop_height = THUMBNAIL_RATIO_HEIGHT * scale
        left = (width - crop_width) // 2
        top = (height - crop_height) // 2
        cropped = image.crop((left, top, left + crop_width, top + crop_height))
        output = BytesIO()
        image_format = source.format or "PNG"
        if image_format.upper() in {"JPEG", "JPG"} and cropped.mode not in {"RGB", "L"}:
            cropped = cropped.convert("RGB")
        cropped.save(output, format=image_format)
        return output.getvalue()


def crop_thumbnail_in_docx(docx_path: Path) -> bool:
    """Center-crop the first referenced DOCX image to 16:9 in place."""
    with ZipFile(docx_path, "r") as source:
        image_name = _first_document_image_name(source)
        if image_name is None:
            return False
        cropped_bytes = _center_crop_16_by_9(source.read(image_name))
        if cropped_bytes is None:
            return False
        entries = [(info, source.read(info.filename)) for info in source.infolist()]

    fd, temp_name = tempfile.mkstemp(
        prefix=f".{docx_path.name}.", suffix=".tmp", dir=docx_path.parent
    )
    os.close(fd)
    temp_path = Path(temp_name)
    try:
        with ZipFile(temp_path, "w", compression=ZIP_DEFLATED) as destination:
            for info, data in entries:
                if info.filename == image_name:
                    data = cropped_bytes
                destination.writestr(info, data)
        temp_path.chmod(docx_path.stat().st_mode)
        temp_path.replace(docx_path)
    finally:
        temp_path.unlink(missing_ok=True)
    return True


def export_thumbnail_from_docx(docx_path: Path, output_dir: Path | None = None) -> Path:
    output_dir = output_dir or docx_path.parent
    stem = thumbnail_stem_for_docx(docx_path)
    with ZipFile(docx_path) as docx:
        image_name = _first_document_image_name(docx)
        if image_name is None:
            raise ValueError(f"no document image found in {docx_path}")
        suffix = Path(image_name).suffix.lower()
        output_path = output_dir / f"{stem}{suffix}"
        output_path.write_bytes(docx.read(image_name))
    return output_path


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="thumbnail_subs.py",
        description="Export the first DOCX image using the English YouTube title.",
    )
    parser.add_argument("paths", nargs="+", type=Path, help="DOCX files to process.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    exit_code = 0
    for path in args.paths:
        try:
            output_path = export_thumbnail_from_docx(path)
        except ValueError as exc:
            print(f"[skip] {exc}", file=sys.stderr)
            exit_code = 1
            continue
        print(f"[thumbnail] {output_path}")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
