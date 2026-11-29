"""Builds small lecture files (.pptx, .pdf, .docx) for tests and the demo deck."""
from __future__ import annotations

from pathlib import Path

SLIDES = [
    ("Photosynthesis", ["How plants turn light into food"],
     "Today we cover how plants make glucose from sunlight, water and carbon dioxide."),
    ("What is photosynthesis?", [
        "Photosynthesis is the process by which plants use light energy to make glucose.",
        "It takes place in the chloroplasts of leaf cells.",
        "The equation: carbon dioxide + water -> glucose + oxygen."],
     "Stress that oxygen is a by-product, released through the stomata."),
    ("Chlorophyll", [
        "Chlorophyll is a green pigment that absorbs red and blue light.",
        "Chlorophyll reflects green light, which is why leaves look green.",
        "Chloroplasts contain stacks of thylakoids where chlorophyll sits."],
     "Mention that autumn colours appear when chlorophyll breaks down."),
    ("Light-dependent reactions", [
        "The light-dependent reactions happen in the thylakoid membranes.",
        "Water is split by photolysis, releasing oxygen.",
        "ATP and NADPH are produced and passed to the Calvin cycle."],
     "Photolysis means splitting with light."),
    ("The Calvin cycle", [
        "The Calvin cycle is a series of reactions in the stroma that fix carbon dioxide.",
        "The enzyme RuBisCO fixes carbon dioxide onto RuBP.",
        "ATP and NADPH from the light reactions power the cycle to make glucose."],
     "RuBisCO is probably the most abundant protein on Earth."),
    ("Limiting factors", [
        "A limiting factor is the factor in shortest supply that restricts the rate of photosynthesis.",
        "Light intensity, carbon dioxide concentration and temperature can all be limiting factors.",
        "Greenhouses raise carbon dioxide and temperature to increase crop yields."],
     "Draw the graph where the rate plateaus."),
    ("Stomata", [
        "Stomata are small pores on the underside of leaves that let gases in and out.",
        "Guard cells open and close the stomata.",
        "Closing stomata reduces water loss but also slows carbon dioxide uptake."],
     ""),
    ("Mycorrhizal networks", [
        "Mycorrhizal fungi form networks that connect the roots of different trees.",
        "Trees exchange sugars and nutrients through these fungal networks.",
        "This network is nicknamed the Wood Wide Web."],
     "A nice link to the name of our app."),
]


def make_pptx(path: Path, extra: str = "") -> Path:
    """The photosynthesis deck. `extra` adds a final slide, so two decks made in the same second
    aren't byte-identical (the importer would treat the second as a re-import of the first)."""
    from pptx import Presentation
    prs = Presentation()
    for i, (title, bullets, notes) in enumerate(SLIDES):
        layout = prs.slide_layouts[0 if i == 0 else 1]
        s = prs.slides.add_slide(layout)
        s.shapes.title.text = title
        body = s.placeholders[1].text_frame
        body.text = bullets[0]
        for b in bullets[1:]:
            body.add_paragraph().text = b
        if notes:
            s.notes_slide.notes_text_frame.text = notes
    if extra:
        s = prs.slides.add_slide(prs.slide_layouts[1])
        s.shapes.title.text = extra
        s.placeholders[1].text_frame.text = f"{extra} is covered on this slide."
    prs.save(path)
    return path


def make_docx(path: Path) -> Path:
    import docx
    d = docx.Document()
    d.add_heading("Photosynthesis notes", 0)
    for title, bullets, _ in SLIDES[1:]:
        d.add_heading(title, 1)
        for b in bullets:
            d.add_paragraph(b)
    d.save(path)
    return path


def make_pdf(path: Path, pages: list[list[str]] | None = None) -> Path:
    """A minimal text PDF written by hand (no extra libraries)."""
    pages = pages if pages is not None else [b for _, b, _ in SLIDES[1:4]]
    objs: list[bytes] = []
    kids = []
    font_id = 3 + 2 * len(pages)
    for i, lines in enumerate(pages):
        page_id, content_id = 3 + 2 * i, 4 + 2 * i
        kids.append(f"{page_id} 0 R")
        text = "BT /F1 12 Tf 50 750 Td 16 TL " + " ".join(
            "(" + l.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ") '" for l in lines) + " ET"
        stream = text.encode("latin-1", "replace")
        objs.append((page_id, f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {content_id} 0 R "
                              f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>".encode()))
        objs.append((content_id, b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream"))
    objs = [(1, b"<< /Type /Catalog /Pages 2 0 R >>"),
            (2, f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(pages)} >>".encode())] + objs + \
           [(font_id, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")]
    objs.sort()
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for oid, body in objs:
        offsets[oid] = len(out)
        out += f"{oid} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    n = max(offsets) + 1
    out += f"xref\n0 {n}\n0000000000 65535 f \n".encode()
    for i in range(1, n):
        out += f"{offsets[i]:010d} 00000 n \n".encode()
    out += f"trailer << /Size {n} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))
    return path
