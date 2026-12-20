"""Small PDFs for tests, written with pypdf: real text layers, chosen metadata."""

from __future__ import annotations

from pathlib import Path

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


def _escape(line: str) -> str:
    return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


Line = str | tuple[float, str]


def make_pdf(
    path: Path,
    pages: list[list[Line]],
    metadata: dict[str, str] | None = None,
) -> Path:
    """One page per list of lines (an empty list makes a page without text).

    A line is its text (11 pt) or a ``(font size, text)`` pair.
    """
    writer = PdfWriter()
    font = writer._add_object(
        DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
    )
    for lines in pages:
        page = writer.add_blank_page(612, 792)
        if not lines:
            continue
        ops = ["BT", "72 740 Td", "14 TL"]
        for line in lines:
            size, text = line if isinstance(line, tuple) else (11, line)
            ops.append(f"/F1 {size} Tf ({_escape(text)}) Tj T*")
        ops.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(ops).encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
    if metadata:
        writer.add_metadata(metadata)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


LOREM = (
    "Orbital transfers between circular orbits are usually computed with impulsive burns. "
    "The Hohmann transfer is optimal among two-impulse transfers for coplanar circular orbits. "
)


def paper_pages(title: str, body: str = LOREM, n_pages: int = 2) -> list[list[Line]]:
    lines = [body[i : i + 80] for i in range(0, len(body), 80)]
    return [[title, *lines * 3] for _ in range(n_pages)]
