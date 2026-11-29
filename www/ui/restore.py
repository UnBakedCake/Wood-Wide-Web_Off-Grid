"""Restore everything from a backup file or a tree picture (PRF-05). Used by Settings and by the
welcome screen, so a new laptop can pick up exactly where an old one left off."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

import customtkinter as ctk

from .. import config
from ..services.profile import ProfileService
from ..workers import FriendlyError
from .widgets import confirm


def restore_backup(app, parent) -> None:
    """Pick a .wwwbackup or tree picture, check it, confirm, then replace the data and restart."""
    path = ctk.filedialog.askopenfilename(title="Restore from a backup or tree picture",
                                          filetypes=[("Backup or tree picture", "*.wwwbackup *.png"),
                                                     ("All files", "*")])
    if not path:
        return
    from_picture = Path(path).suffix.lower() == ".png"
    unpacked = config.DATA_DIR / "restore-from-picture.wwwbackup"
    try:
        if from_picture:
            path = ProfileService.backup_from_picture(path, unpacked)
        meta = ProfileService.check_backup(path)
    except FriendlyError as exc:
        unpacked.unlink(missing_ok=True)
        app.toast.show(str(exc), "error", 7000)
        return
    when = dt.datetime.fromtimestamp(meta.get("created_at", 0)).strftime("%d %b %Y, %H:%M")
    source = "tree picture" if from_picture else "backup"
    if app.core.economy.has_tree():
        ok = confirm(parent, "Restore backup?", f"This {source} was saved on {when}. Restoring replaces everything "
                                                "on this device with it, then restarts the app.",
                     ok="Restore", danger=True)
    else:  # first run: there's nothing here yet to lose
        ok = confirm(parent, "Restore your library?", f"This {source} was saved on {when}. The app will restart "
                                                      "with your tree, decks and progress from it.", ok="Restore")
    if not ok:
        unpacked.unlink(missing_ok=True)
        return
    app.core.close()
    try:
        ProfileService.restore_backup_file(path)
    finally:
        unpacked.unlink(missing_ok=True)
        app.restart()
