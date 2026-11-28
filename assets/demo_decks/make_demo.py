"""Writes demo lecture files (Photosynthesis.pptx / .pdf / .docx) next to this script."""
from __future__ import annotations

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent / "tests"))

from fixtures import make_docx, make_pdf, make_pptx  # noqa: E402

if __name__ == "__main__":
    make_pptx(HERE / "Photosynthesis.pptx")
    make_pdf(HERE / "Photosynthesis.pdf")
    make_docx(HERE / "Photosynthesis notes.docx")
    print(f"✔ Demo decks written to {HERE}")
