"""Merge, split, extract pages from and rotate PDF files."""
from __future__ import annotations

from pathlib import Path

from .. import undo
from ..secrets_guard import is_secret_path
from .common import ask_output, free_target
from .file_tools import _resolve
from .registry import tool


def _pages(spec: str, total: int) -> list[int]:
    """'1-3,5' -> zero-based [0,1,2,4], within range."""
    out: list[int] = []
    for part in spec.replace(" ", "").split(","):
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return [p - 1 for p in out if 1 <= p <= total]


@tool(confirm=ask_output, category="documents", timeout=90)
def pdf_tool(action: str, path: str = "", paths: str = "", output: str = "", pages: str = "", degrees: int = 90) -> str:
    """Work with PDF files: merge several into one, split one into pages, pull out some pages, or rotate.

    Args:
        action: merge, split, extract, rotate or info.
        path: The PDF (for split, extract, rotate, info).
        paths: For merge: the PDFs to join, separated by '|', in order.
        output: Where to save the result (a file, or for split a folder).
        pages: For extract/rotate: which pages, like '1-3,5' (1-based).
        degrees: For rotate: 90, 180 or 270 clockwise.
    """
    from pypdf import PdfReader, PdfWriter

    action = action.lower().strip()
    try:
        if action == "merge":
            srcs = [_resolve(p) for p in paths.split("|") if p.strip()]
            if len(srcs) < 2:
                return "Give at least two PDFs in paths, separated by '|'."
            writer = PdfWriter()
            for s in srcs:
                for pg in PdfReader(str(s)).pages:
                    writer.add_page(pg)
            dest = _resolve(output) if output else free_target(srcs[0].with_name("merged.pdf"))
            return _save(writer, dest)

        src = _resolve(path)
        if not src.is_file():
            return f"No PDF at '{src}'."
        reader = PdfReader(str(src))
        n = len(reader.pages)
        if action == "info":
            meta = reader.metadata or {}
            return f"{src.name}: {n} pages. Title: {meta.get('/Title', '—')}. Author: {meta.get('/Author', '—')}."
        if action == "split":
            folder = _resolve(output) if output else free_target(src.with_suffix(""))
            folder.mkdir(parents=True, exist_ok=True)
            for i, pg in enumerate(reader.pages, 1):
                w = PdfWriter()
                w.add_page(pg)
                _save(w, folder / f"{src.stem}_p{i}.pdf")
            return f"Split into {n} files in {folder}."
        if action == "extract":
            want = _pages(pages, n)
            if not want:
                return "Give the pages to extract, like '1-3,5'."
            w = PdfWriter()
            for i in want:
                w.add_page(reader.pages[i])
            dest = _resolve(output) if output else free_target(src.with_name(f"{src.stem}_pages.pdf"))
            return _save(w, dest)
        if action == "rotate":
            want = set(_pages(pages, n)) if pages else set(range(n))
            w = PdfWriter()
            for i, pg in enumerate(reader.pages):
                if i in want:
                    pg.rotate(degrees)
                w.add_page(pg)
            dest = _resolve(output) if output else free_target(src.with_name(f"{src.stem}_rotated.pdf"))
            return _save(w, dest)
    except Exception as exc:
        return f"PDF error: {exc}"
    return "action must be merge, split, extract, rotate or info."


def _save(writer, dest: Path) -> str:
    if is_secret_path(dest):
        return "That location is private."
    dest.parent.mkdir(parents=True, exist_ok=True)
    undo.before_write(dest)
    with dest.open("wb") as fh:
        writer.write(fh)
    return f"Saved {dest}."
