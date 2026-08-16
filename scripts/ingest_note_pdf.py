#!/usr/bin/env python3
"""Batch-ingest note preview PDFs into data/hyena/extracted/."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PDF_DIR = PROJECT_ROOT / "data" / "hyena" / "pdfs"
EXTRACT_DIR = PROJECT_ROOT / "data" / "hyena" / "extracted"
SOURCES_DIR = PROJECT_ROOT / "config" / "hyena" / "sources"
TEMPLATE = SOURCES_DIR / "_template.yaml"


def _slugify(name: str) -> str:
    name = Path(name).stem
    name = re.sub(r"[^\w\u3000-\u9fff-]+", "_", name, flags=re.UNICODE)
    name = re.sub(r"_+", "_", name).strip("_")
    return name[:80] or "note_article"


def _guess_title(text: str) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("【") and "】" in line:
            inner = line.strip("【】")
            if "プレビュー" not in inner and len(inner) > 4:
                return inner
        if "】" in line and len(line) < 120:
            part = line.split("】", 1)[-1].strip()
            if part and "note" not in part.lower():
                return part[:100]
    return ""


def _extract_pdf(pdf_path: Path, out_dir: Path) -> dict:
    import fitz  # pymupdf

    doc = fitz.open(pdf_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    pages: list[dict] = []
    all_text: list[str] = []

    for i, page in enumerate(doc):
        text = page.get_text("text")
        imgs = len(page.get_images())
        png = out_dir / f"page_{i + 1:02d}.png"
        pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
        pix.save(str(png))
        pages.append({"page": i + 1, "text_len": len(text), "images": imgs, "png": png.name})
        all_text.append(f"===== PAGE {i + 1} =====\n{text}")

    text_path = out_dir / "extract.txt"
    text_path.write_text("\n".join(all_text), encoding="utf-8")
    full = "\n".join(all_text)
    return {
        "pdf": str(pdf_path),
        "pages": doc.page_count,
        "title_guess": _guess_title(full),
        "text_path": str(text_path),
        "pages_meta": pages,
    }


def _write_source_stub(slug: str, meta: dict) -> Path | None:
    SOURCES_DIR.mkdir(parents=True, exist_ok=True)
    out = SOURCES_DIR / f"{slug}.yaml"
    if out.exists():
        return out
    if slug.startswith("sao2_"):
        return None
    stub = TEMPLATE.read_text(encoding="utf-8")
    stub = stub.replace("article_id: example", f"article_id: {slug}")
    stub = stub.replace('title: ""', f'title: "{meta.get("title_guess", "")}"')
    stub = stub.replace("status: extracted", "status: extracted")
    out.write_text(stub, encoding="utf-8")
    return out


def ingest_one(pdf_path: Path, *, force: bool = False) -> dict:
    slug = _slugify(pdf_path.name)
    out_dir = EXTRACT_DIR / slug
    manifest_path = out_dir / "manifest.json"
    if manifest_path.exists() and not force:
        return json.loads(manifest_path.read_text(encoding="utf-8"))

    meta = _extract_pdf(pdf_path, out_dir)
    meta["slug"] = slug
    meta["ingested_at"] = datetime.now(timezone.utc).isoformat()
    meta["source_stub"] = str(stub) if (stub := _write_source_stub(slug, meta)) else ""
    manifest_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest note PDFs for hyena rule curation")
    parser.add_argument("pdfs", nargs="*", help="PDF paths (default: data/hyena/pdfs/*.pdf)")
    parser.add_argument(
        "--dir",
        type=Path,
        default=None,
        help="Ingest all PDFs in this directory (e.g. data/hyena/pdfs/sao2)",
    )
    parser.add_argument("--all", action="store_true", help="Ingest all PDFs in data/hyena/pdfs/")
    parser.add_argument("--force", action="store_true", help="Re-extract even if manifest exists")
    args = parser.parse_args()

    paths: list[Path] = [Path(p) for p in args.pdfs]
    if args.dir is not None:
        paths = sorted(Path(args.dir).glob("*.pdf"))
    elif args.all or not paths:
        PDF_DIR.mkdir(parents=True, exist_ok=True)
        paths = sorted(PDF_DIR.glob("*.pdf"))
    if not paths:
        print(f"No PDFs found. Drop files into {PDF_DIR}", file=sys.stderr)
        return 1

    try:
        import fitz  # noqa: F401
    except ImportError:
        print("Install pymupdf: python -m pip install pymupdf", file=sys.stderr)
        return 1

    for pdf in paths:
        if not pdf.exists():
            print(f"skip missing: {pdf}", file=sys.stderr)
            continue
        meta = ingest_one(pdf, force=args.force)
        print(f"OK {pdf.name} -> {meta['slug']} ({meta['pages']}p) title={meta['title_guess']!r}")

    print(f"\nExtracted -> {EXTRACT_DIR}")
    print(f"Source stubs -> {SOURCES_DIR}")
    print("Next: curate sources/*.yaml then run scripts/merge_hyena_rules.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
