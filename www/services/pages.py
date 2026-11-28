"""Pictures of a PDF deck's pages for the Slides tab, rendered on this laptop with PDFium (pypdfium2) and
cached in the data folder, so a page looks exactly like the lecturer's slide. PowerPoint and Word decks
can't be drawn offline without LibreOffice, so they are shown as text."""
from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Callable, Optional

from .. import config
from ..storage import Repository

log = logging.getLogger(__name__)

MAX_PAGES = 300
WIDTH_PX = 1400  # sharp on a Retina screen at the Slides tab's width


def page_number(label: str) -> Optional[int]:
    """'Page 12' or 'Page 12 (part 2)' -> 12."""
    m = re.match(r"Page (\d+)\b", label)
    return int(m.group(1)) if m else None


class PageImages:
    def __init__(self, repo: Repository):
        self.repo = repo

    def _cache_dir(self, deck: dict) -> Path:
        return config.PAGE_CACHE / (deck.get("file_hash") or f"deck{deck['id']}")[:16]

    def _source(self, deck: dict) -> Optional[Path]:
        path = self.repo.get_setting(f"source_path:{deck['id']}")
        return Path(path) if path and Path(path).exists() else None

    def status(self, deck_id: int) -> str:
        """'ready' (pictures cached), 'can_render' (the PDF is on this laptop), 'missing' (the PDF has moved)
        or 'text_only' (not a PDF)."""
        deck = self.repo.get_deck(deck_id)
        if not deck or deck["source_type"] != "pdf":
            return "text_only"
        if (self._cache_dir(deck) / "done").exists():
            return "ready"
        return "can_render" if self._source(deck) else "missing"

    def render(self, deck_id: int, progress: Optional[Callable[[float, str], None]] = None) -> dict[int, Path]:
        """{page number: PNG path} for every page, rendering any that aren't cached yet."""
        deck = self.repo.get_deck(deck_id)
        folder = self._cache_dir(deck)
        if (folder / "done").exists():
            return {int(p.stem[1:]): p for p in folder.glob("p*.png")}
        source = self._source(deck)
        if source is None:
            return {}
        import pypdfium2 as pdfium  # imported here: only needed for PDF decks

        folder.mkdir(parents=True, exist_ok=True)
        out: dict[int, Path] = {}
        pdf = pdfium.PdfDocument(str(source))
        try:
            n = min(len(pdf), MAX_PAGES)
            for i in range(n):
                if progress:
                    progress(i / n, f"Drawing page {i + 1} of {n}…")
                page = pdf[i]
                try:
                    image = page.render(scale=WIDTH_PX / page.get_width()).to_pil()
                finally:
                    page.close()
                path = folder / f"p{i + 1}.png"
                image.save(path, optimize=True)
                out[i + 1] = path
        finally:
            pdf.close()
        (folder / "done").write_text(str(len(out)))
        return out
