"""Document previews for uploads and saved web passages.

Every text field is plain text for the client to insert with textContent. The only
HTML is Markdown rendered with raw HTML disabled.
"""
from pathlib import Path
from urllib.parse import unquote

from markdown_it import MarkdownIt

from groundwork import research
from groundwork.documents import table_preview
from groundwork.rag import quote_spans

md = MarkdownIt("commonmark", {"html": False}).enable("table")
KINDS = {".pdf": "pdf", ".txt": "text", ".md": "markdown", ".docx": "docx",
         ".csv": "table", ".xlsx": "table", ".xls": "table"}


def _focus(blocks, location, quote):
    """Index and highlight spans of the cited block: by location first, then by quote text."""
    candidates = [i for i, b in enumerate(blocks) if location and b["location"] == location] or range(len(blocks))
    for i in candidates:
        spans = quote_spans(quote, blocks[i]["text"]) if quote else []
        if spans or (location and blocks[i]["location"] == location):
            return dict(index=i, spans=spans)
    return None


def _row_number(location):
    """'Sheet · Row 12' -> ('Sheet', 12); 'Row 3' -> ('', 3)."""
    sheet, _, row = location.rpartition("Row ")
    return sheet.removesuffix(" · "), int(row) if row.isdigit() else None


def build(source, session=None, location="", quote=""):
    """Preview payload, or None when the source is unknown or has no saved text."""
    if source.startswith("/api/"):
        name = unquote(source.rsplit("/", 1)[-1])
        ext = Path(name).suffix.lower()
        parts = research.document(source)
        if parts is None:
            return None
        blocks = [dict(location=loc, text=text) for loc, text in parts]
        result = dict(source=source, name=name, kind=KINDS.get(ext, "text"), download=source,
                      blocks=blocks, focus=_focus(blocks, location, quote))
        if ext == ".md" and blocks:
            result["html"] = md.render(blocks[0]["text"])
        if result["kind"] == "table":
            result["sheets"] = table_preview(research.document(source, original=True), ext)
            if result["focus"]:
                sheet, row = _row_number(blocks[result["focus"]["index"]]["location"])
                result["focus"].update(sheet=sheet, row=row)
        return result
    texts = research.snapshot(session, source) if session else None
    if not texts:
        return None
    blocks = [dict(location=f"Passage {i}", text=t) for i, t in enumerate(texts, 1)]
    return dict(source=source, name=source, kind="web", download=None, blocks=blocks,
                focus=_focus(blocks, "", quote))
