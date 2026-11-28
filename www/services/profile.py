"""Stats, backup/restore and data ownership (PRF-02..07)."""
from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path

from .. import __version__, config
from ..workers import FriendlyError
from . import treepic

BACKUP_FORMAT = "woodwildweb.backup"
PICTURE_WIDTHS = (1600, 2200, 3000, 4000)  # a bigger backup is hidden in a bigger picture
PICTURE_NOTE = "Wood Wild Web backup: this picture holds a whole study library. Keep it private."


def folder_size(path: Path) -> int:
    total = 0
    if path.exists():
        for p in path.rglob("*"):
            try:
                if p.is_file():
                    total += p.stat().st_size
            except OSError:
                pass
    return total


def human_size(n: int) -> str:
    for unit in ("bytes", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "bytes" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} bytes"


class ProfileService:
    def __init__(self, repo, economy):
        self.repo = repo
        self.economy = economy

    def stats(self) -> dict:
        s = self.repo.stats()
        s["tree_age_days"] = self.economy.tree_age_days()
        s["per_deck"] = [{"title": d["title"], "subject": d["subject"], "answered": d["answered"],
                          "accuracy": d["accuracy"]} for d in self.repo.list_decks()]
        s["per_day"] = self.repo.per_day()
        s.update(self.repo.counts())
        return s

    def data_info(self) -> dict:
        """'Where is my data?' (PRF-07)."""
        return {
            "folder": str(config.DATA_DIR),
            "total": human_size(folder_size(config.DATA_DIR)),
            "database": human_size(sum(folder_size(p) if p.is_dir() else (p.stat().st_size if p.exists() else 0)
                                       for p in config.DATA_DIR.glob(config.DB_PATH.name + "*"))),
            "audio": human_size(folder_size(config.AUDIO_CACHE)),
            "voices": human_size(folder_size(config.VOICES_DIR)),
        }

    def export_backup(self, dest: str | Path) -> Path:
        """Everything (database + settings) in one file (PRF-04)."""
        dest = Path(dest)
        if dest.suffix.lower() != ".wwwbackup":
            dest = dest.with_suffix(".wwwbackup")
        with tempfile.TemporaryDirectory(dir=config.DATA_DIR) as tmp:
            snap = Path(tmp) / "woodwildweb.sqlite3"
            with self.repo.db._lock:  # consistent snapshot via the SQLite backup API
                out = sqlite3.connect(snap)
                self.repo.db.conn.backup(out)
                out.close()
            meta = {"format": BACKUP_FORMAT, "app_version": __version__, "created_at": time.time(),
                    "settings": self.repo.all_settings()}
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(snap, "woodwildweb.sqlite3")
                z.writestr("backup.json", json.dumps(meta, indent=2))
        return dest

    def export_backup_picture(self, dest: str | Path, scene, caption: str) -> Path:
        """The whole backup hidden in the pixels of a picture of the tree (PNG only: JPEG would destroy it)."""
        from ..tree.render import render_png
        dest = Path(dest)
        if dest.suffix.lower() != ".png":
            dest = dest.with_suffix(".png")
        with tempfile.TemporaryDirectory(dir=config.DATA_DIR) as tmp:
            payload = self.export_backup(Path(tmp) / "picture.wwwbackup").read_bytes()
        for width in PICTURE_WIDTHS:
            img = render_png(scene, width, caption=caption)
            if len(payload) <= treepic.capacity(*img.size):
                break
        else:
            raise FriendlyError("Your library is too big to hide in a picture. Use Export backup instead.")
        from PIL.PngImagePlugin import PngInfo
        info = PngInfo()
        info.add_text("Comment", PICTURE_NOTE)
        treepic.hide(img, payload).save(dest, pnginfo=info)
        return dest

    @staticmethod
    def backup_from_picture(src: str | Path, dest: str | Path) -> Path:
        """Take the backup hidden in a tree picture out to dest (a .wwwbackup file) and check it."""
        from PIL import Image, UnidentifiedImageError
        try:
            with Image.open(src) as img:
                payload = treepic.reveal(img)
        except treepic.DamagedPicture as exc:
            raise FriendlyError("The backup hidden in this picture is damaged — it was probably resized or "
                                "converted (for example by a chat app). Use the original PNG file.") from exc
        except (OSError, UnidentifiedImageError) as exc:
            raise FriendlyError("That picture couldn't be opened.") from exc
        if payload is None:
            raise FriendlyError("This picture doesn't have a backup hidden in it. Make one in Settings → "
                                "Save backup as tree picture.")
        dest = Path(dest)
        dest.write_bytes(payload)
        ProfileService.check_backup(dest)
        return dest

    @staticmethod
    def check_backup(src: str | Path) -> dict:
        src = Path(src)
        try:
            with zipfile.ZipFile(src) as z:
                names = set(z.namelist())
                if not {"woodwildweb.sqlite3", "backup.json"} <= names:
                    raise FriendlyError("That file isn't a Wood Wild Web backup.")
                meta = json.loads(z.read("backup.json"))
                if meta.get("format") != BACKUP_FORMAT:
                    raise FriendlyError("That file isn't a Wood Wild Web backup.")
                info = z.getinfo("woodwildweb.sqlite3")
                if info.file_size > 2 * 1024**3:
                    raise FriendlyError("That backup is too large.")
        except zipfile.BadZipFile as exc:
            raise FriendlyError("That backup file is damaged.") from exc
        return meta

    @staticmethod
    def restore_backup_file(src: str | Path) -> None:
        """Replace the database with the backup's (PRF-05). Call with the database closed."""
        ProfileService.check_backup(src)
        with zipfile.ZipFile(src) as z, tempfile.TemporaryDirectory(dir=config.DATA_DIR) as tmp:
            z.extract("woodwildweb.sqlite3", tmp)
            extracted = Path(tmp) / "woodwildweb.sqlite3"
            con = sqlite3.connect(extracted)
            try:
                ok = con.execute("PRAGMA integrity_check").fetchone()[0]
                con.execute("SELECT seed FROM tree LIMIT 1")
            except sqlite3.DatabaseError as exc:
                raise FriendlyError("That backup's database is damaged.") from exc
            finally:
                con.close()
            if ok != "ok":
                raise FriendlyError("That backup's database is damaged.")
            for p in config.DATA_DIR.glob(config.DB_PATH.name + "*"):
                p.unlink(missing_ok=True)
            shutil.move(str(extracted), config.DB_PATH)

    @staticmethod
    def delete_all_data() -> None:
        """Remove the database, cached audio and settings (PRF-06). Call with the database closed.
        Downloaded voice models are kept, as they are part of setup, not personal data."""
        for p in config.DATA_DIR.glob(config.DB_PATH.name + "*"):
            p.unlink(missing_ok=True)
        for d in (config.AUDIO_CACHE, config.SOURCES_DIR, config.PAGE_CACHE):
            shutil.rmtree(d, ignore_errors=True)
        for p in config.DATA_DIR.glob("*.log"):
            p.unlink(missing_ok=True)
        config.ensure_dirs()
