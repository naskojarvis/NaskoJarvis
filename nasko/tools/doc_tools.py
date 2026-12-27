"""Ask questions about documents, summarise web pages, work on the clipboard."""
from __future__ import annotations

from pathlib import Path

from .. import llm
from ..secrets_guard import is_secret_path
from .file_tools import _resolve
from .registry import tool
from .web_tools import read_webpage

_MAX_CHARS = 300_000


def _extract(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        return "\n".join((page.extract_text() or "") for page in PdfReader(str(path)).pages)
    if ext == ".docx":
        from docx import Document

        doc = Document(str(path))
        text = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            text += [" | ".join(c.text for c in row.cells) for row in table.rows]
        return "\n".join(text)
    if ext in (".xlsx", ".xlsm"):
        from .office_tools import sheet_text

        book = sheet_text(path, max_rows=2000)
        return "\n\n".join(f"Sheet {n}:\n{sheet_text(path, n, 2000)['rows']}" for n in book["sheets"])
    return path.read_text(encoding="utf-8", errors="replace")


@tool(category="documents", timeout=90)
def ask_document(path: str, question: str = "Summarise this document in a few sentences.") -> str:
    """Read a PDF, Word, text, markdown, CSV or code file and answer a question about it.

    Args:
        path: File path (or a shortcut like 'downloads' plus the name via search_files first).
        question: What to find out.
    """
    p = _resolve(path)
    if not p.is_file():
        return f"No file at '{p}'. Use search_files to find it."
    if is_secret_path(p):
        return "That file holds Nasko's secrets, so I won't read it."
    text = _extract(p)[:_MAX_CHARS]
    if not text.strip():
        return "I couldn't read any text from that file (is it a scan?)."
    return llm.ask(f"Document: {p.name}\n\n{text}\n\n---\nQuestion: {question}\nAnswer concisely and only from the document.")


@tool(category="documents", timeout=60)
def summarize_webpage(url: str, focus: str = "") -> str:
    """Open a web page and summarise it.

    Args:
        url: Page address.
        focus: Optional angle, e.g. 'the price and reviews'.
    """
    page = read_webpage(url, max_chars=20000)
    return llm.ask(f"Summarise this web page in 4 short sentences. {('Focus on ' + focus) if focus else ''}\n\n"
                   f"Title: {page['title']}\n\n{page['text']}")


@tool(category="documents", timeout=60)
def summarize_clipboard() -> str:
    """Summarise whatever text is on the clipboard."""
    import pyperclip

    text = pyperclip.paste().strip()
    if not text:
        return "The clipboard is empty."
    return llm.ask(f"Summarise this in 3 short sentences:\n\n{text[:50000]}")


@tool(category="documents", timeout=60)
def transform_clipboard(instruction: str) -> str:
    """Change the clipboard text (translate, fix grammar, make formal, shorten...) and put the result back on the clipboard.

    Args:
        instruction: What to do, e.g. 'translate to German' or 'fix spelling and grammar'.
    """
    import pyperclip

    text = pyperclip.paste().strip()
    if not text:
        return "The clipboard is empty."
    out = llm.ask(f"{instruction}\n\nReturn only the resulting text, nothing else.\n\n{text[:30000]}")
    pyperclip.copy(out)
    return f"Done and copied to your clipboard. Result: {out[:400]}"
