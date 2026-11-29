"""Export a deck as a study pack: a .www.json file, or the same pack hidden in a tree picture.
Used by the Export button on each Library deck and by a deck's Share tab."""
from __future__ import annotations

from pathlib import Path

import customtkinter as ctk

from .. import config
from ..tree.render import tree_filename
from . import theme as T
from .widgets import Btn, Dialog, Label

KINDS = {
    "json": (".json", "Wood Wild Web study pack", "Study pack saved to {}", 4200),
    "png": (".png", "PNG", "Saved. Anyone with Wood Wild Web can open this picture to get the deck: {}", 7000),
}


def source_file(app, deck_id: int) -> str | None:
    """The deck's original lecture file, if it is still on this laptop."""
    path = app.core.repo.get_setting(f"source_path:{deck_id}")
    return path if path and Path(path).exists() else None


def save_pack(app, deck: dict, kind: str, include_source: bool = False) -> None:
    """Ask where to save, then build and write the pack in the background."""
    ext, label, message, ms = KINDS[kind]
    name = (f"{deck['title']}{config.PACK_EXT}" if kind == "json"
            else tree_filename(app.core.repo.get_setting("display_name", "")))
    path = ctk.filedialog.asksaveasfilename(defaultextension=ext, filetypes=[(label, f"*{ext}")], initialfile=name)
    if not path:
        return
    packs = app.core.packs
    save = packs.save_json if kind == "json" else packs.save_png
    src = source_file(app, deck["id"]) if include_source else None
    app.run(f"pack-{kind}", lambda: save(packs.build(deck["id"], src), path),
            on_done=lambda p: app.toast.show(message.format(p), "ok", ms))


def export_dialog(app, parent, deck: dict) -> None:
    """Choose how to export one deck, from the Library."""
    d = Dialog(parent, "Export study pack", width=520)
    Label(d.body, f"Export “{deck['title']}”", "h2", wrap=470).pack(anchor="w")
    Label(d.body, "A study pack holds this deck's summary, key terms, slide text and questions. Send it to "
                  "anyone: they open it with Open study pack in their Library.", "small",
          wrap=470).pack(anchor="w", pady=(4, 12))
    src = source_file(app, deck["id"])
    include = ctk.BooleanVar(value=False)
    cb = ctk.CTkCheckBox(d.body, text="Include the original lecture file" + (f" ({Path(src).name})" if src else
                                                                            " (not available for this deck)"),
                         variable=include, font=T.font("body"), text_color=T.TEXT, fg_color=T.PRIMARY,
                         hover_color=T.PRIMARY_HOVER)
    cb.pack(anchor="w", pady=(0, 12))
    if not src:
        cb.configure(state="disabled")
    first = Btn(d.body, "💾 Save as a file (.www.json)", lambda: d.close("json"))
    first.pack(fill="x", pady=3)
    Label(d.body, "Small, and works anywhere: email, USB stick, Teams.", "small").pack(anchor="w", padx=4)
    Btn(d.body, "🌳 Save as a tree picture (.png)", lambda: d.close("png"), "secondary").pack(fill="x", pady=(10, 3))
    Label(d.body, "The pack hidden in a picture of your tree. Send it as a file: chat apps that shrink "
                  "pictures break it.", "small", wrap=470).pack(anchor="w", padx=4)
    Btn(d.body, "Cancel", lambda: d.close(None), "ghost", width=100).pack(anchor="e", pady=(14, 0))
    d.focus_target = first._canvas
    kind = d.show()
    if kind:
        save_pack(app, deck, kind, bool(include.get()))
