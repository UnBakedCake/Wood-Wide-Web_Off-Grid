"""The only module that knows SQL. Services call it; the UI never does (NFR-18)."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Iterable, Optional

from .db import Database


@dataclass
class ChunkIn:
    slide_or_page: str
    text: str
    notes: str = ""


class InsufficientAcorns(Exception):
    pass


class Repository:
    def __init__(self, db: Database):
        self.db = db
        self._offset_cache: Optional[float] = None

    # ------------------------------------------------------------------ clock
    def now(self) -> float:
        """Real time plus the demo fast-forward offset (HLT-08)."""
        if self._offset_cache is None:
            self._offset_cache = float(self.get_setting("time_offset", "0"))
        return time.time() + self._offset_cache

    def add_time_offset(self, seconds: float) -> None:
        offset = float(self.get_setting("time_offset", "0")) + seconds
        self.set_setting("time_offset", str(offset))
        self._offset_cache = offset

    # --------------------------------------------------------------- settings
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        v = self.db.scalar("SELECT value FROM settings WHERE key=?", (key,))
        return default if v is None else v

    def set_setting(self, key: str, value: Any) -> None:
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
        if key == "time_offset":
            self._offset_cache = None

    def all_settings(self) -> dict[str, str]:
        return {r["key"]: r["value"] for r in self.db.query("SELECT key,value FROM settings")}

    # ------------------------------------------------------------------ decks
    def find_deck_by_hash(self, file_hash: str) -> Optional[dict]:
        r = self.db.one("SELECT * FROM decks WHERE file_hash=?", (file_hash,))
        return dict(r) if r else None

    def create_deck(
        self,
        title: str,
        subject: str,
        file_hash: Optional[str],
        source_type: str,
        source_name: str,
        chunks: Iterable[ChunkIn],
        shared_by: Optional[str] = None,
    ) -> int:
        now = self.now()
        with self.db.tx() as c:
            cur = c.execute(
                "INSERT INTO decks(title,subject,file_hash,source_type,source_name,created_at,updated_at,shared_by)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (title, subject, file_hash, source_type, source_name, now, now, shared_by),
            )
            deck_id = cur.lastrowid
            self._insert_chunks(c, deck_id, chunks)
        return deck_id

    def replace_deck_content(self, deck_id: int, chunks: Iterable[ChunkIn]) -> None:
        """Re-import of the same file (IMP-08): refresh text, drop stale summaries."""
        with self.db.tx() as c:
            c.execute("DELETE FROM chunks WHERE deck_id=?", (deck_id,))
            c.execute("DELETE FROM summaries WHERE deck_id=?", (deck_id,))
            self._insert_chunks(c, deck_id, chunks)
            c.execute("UPDATE decks SET updated_at=? WHERE id=?", (self.now(), deck_id))

    @staticmethod
    def _insert_chunks(c, deck_id: int, chunks: Iterable[ChunkIn]) -> None:
        c.executemany(
            "INSERT INTO chunks(deck_id,slide_or_page,position,text,notes) VALUES(?,?,?,?,?)",
            [(deck_id, ch.slide_or_page, i, ch.text, ch.notes) for i, ch in enumerate(chunks)],
        )

    def get_deck(self, deck_id: int) -> Optional[dict]:
        r = self.db.one("SELECT * FROM decks WHERE id=?", (deck_id,))
        return dict(r) if r else None

    def list_decks(self) -> list[dict]:
        """Library rows with question count, accuracy and last studied (IMP-09)."""
        rows = self.db.query(
            """
            SELECT d.*,
              (SELECT COUNT(*) FROM questions q WHERE q.deck_id=d.id AND q.flagged=0) AS question_count,
              (SELECT COUNT(*) FROM questions q WHERE q.deck_id=d.id AND q.flagged=1) AS flagged_count,
              (SELECT COUNT(*) FROM answers a WHERE a.deck_id=d.id) AS answered,
              (SELECT SUM(a.correct) FROM answers a WHERE a.deck_id=d.id) AS correct,
              (SELECT MAX(a.answered_at) FROM answers a WHERE a.deck_id=d.id) AS last_studied,
              (SELECT COUNT(*) FROM chunks c WHERE c.deck_id=d.id) AS chunk_count,
              (SELECT COUNT(*) FROM summaries s WHERE s.deck_id=d.id AND s.kind LIKE 'deck:%') AS summary_count
            FROM decks d ORDER BY d.updated_at DESC
            """
        )
        out = []
        for r in rows:
            d = dict(r)
            d["accuracy"] = (d["correct"] or 0) / d["answered"] if d["answered"] else None
            out.append(d)
        return out

    def update_deck(self, deck_id: int, title: Optional[str] = None, subject: Optional[str] = None) -> None:
        with self.db.tx() as c:
            if title is not None:
                c.execute("UPDATE decks SET title=? WHERE id=?", (title.strip() or "Untitled deck", deck_id))
            if subject is not None:
                c.execute("UPDATE decks SET subject=? WHERE id=?", (subject.strip() or "General", deck_id))

    def delete_deck(self, deck_id: int) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM decks WHERE id=?", (deck_id,))

    def subjects(self) -> list[str]:
        return [r[0] for r in self.db.query("SELECT DISTINCT subject FROM decks ORDER BY subject")]

    def get_chunks(self, deck_id: int) -> list[dict]:
        return [dict(r) for r in self.db.query(
            "SELECT * FROM chunks WHERE deck_id=? ORDER BY position", (deck_id,))]

    # -------------------------------------------------------------- summaries
    def get_summary(self, deck_id: int, kind: str) -> Optional[str]:
        return self.db.scalar("SELECT text FROM summaries WHERE deck_id=? AND kind=?", (deck_id, kind))

    def save_summary(self, deck_id: int, kind: str, text: str) -> None:
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO summaries(deck_id,kind,text,created_at) VALUES(?,?,?,?) "
                "ON CONFLICT(deck_id,kind) DO UPDATE SET text=excluded.text, created_at=excluded.created_at",
                (deck_id, kind, text, self.now()),
            )

    def list_summaries(self, deck_id: int) -> dict[str, str]:
        return {r["kind"]: r["text"] for r in self.db.query(
            "SELECT kind,text FROM summaries WHERE deck_id=?", (deck_id,))}

    # -------------------------------------------------------------- key terms
    def get_key_terms(self, deck_id: int) -> list[dict]:
        return [dict(r) for r in self.db.query(
            "SELECT term,definition,source_ref FROM key_terms WHERE deck_id=? ORDER BY id", (deck_id,))]

    def replace_key_terms(self, deck_id: int, terms: list[dict]) -> None:
        with self.db.tx() as c:
            c.execute("DELETE FROM key_terms WHERE deck_id=?", (deck_id,))
            c.executemany(
                "INSERT INTO key_terms(deck_id,term,definition,source_ref) VALUES(?,?,?,?)",
                [(deck_id, t["term"], t["definition"], t.get("source_ref", "")) for t in terms],
            )

    # -------------------------------------------------------------- questions
    def add_questions(self, deck_id: int, questions: list[dict], generator: str = "ai") -> int:
        now = self.now()
        with self.db.tx() as c:
            c.executemany(
                "INSERT INTO questions(deck_id,stem,options_json,correct_index,explanation,source_ref,"
                "difficulty,generator,leitner_box,due_at,flagged,created_at) VALUES(?,?,?,?,?,?,?,?,1,0,0,?)",
                [
                    (deck_id, q["stem"], json.dumps(q["options"]), int(q["correct_index"]),
                     q.get("explanation", ""), q.get("source_ref", ""), q.get("difficulty", "medium"),
                     q.get("generator", generator), now)
                    for q in questions
                ],
            )
        return len(questions)

    @staticmethod
    def _q(row) -> dict:
        d = dict(row)
        d["options"] = json.loads(d.pop("options_json"))
        return d

    def list_questions(self, deck_id: int, include_flagged: bool = False) -> list[dict]:
        sql = "SELECT * FROM questions WHERE deck_id=?" + ("" if include_flagged else " AND flagged=0")
        return [self._q(r) for r in self.db.query(sql + " ORDER BY id", (deck_id,))]

    def get_question(self, qid: int) -> Optional[dict]:
        r = self.db.one("SELECT * FROM questions WHERE id=?", (qid,))
        return self._q(r) if r else None

    def all_stems(self, deck_id: int) -> list[str]:
        return [r[0] for r in self.db.query("SELECT stem FROM questions WHERE deck_id=?", (deck_id,))]

    def set_flag(self, qid: int, flagged: bool) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE questions SET flagged=? WHERE id=?", (1 if flagged else 0, qid))

    def delete_flagged(self, deck_id: int) -> int:
        with self.db.tx() as c:
            return c.execute("DELETE FROM questions WHERE deck_id=? AND flagged=1", (deck_id,)).rowcount

    def flagged_count(self, deck_id: int) -> int:
        return self.db.scalar("SELECT COUNT(*) FROM questions WHERE deck_id=? AND flagged=1", (deck_id,), 0)

    def questions_for_quiz(
        self, deck_ids: Optional[list[int]] = None, subject: Optional[str] = None
    ) -> list[dict]:
        sql = "SELECT q.* FROM questions q JOIN decks d ON d.id=q.deck_id WHERE q.flagged=0"
        params: list[Any] = []
        if deck_ids:
            sql += f" AND q.deck_id IN ({','.join('?' * len(deck_ids))})"
            params += deck_ids
        if subject:
            sql += " AND d.subject=?"
            params.append(subject)
        return [self._q(r) for r in self.db.query(sql, tuple(params))]

    def mistake_question_ids(self, deck_ids: Optional[list[int]] = None) -> set[int]:
        """Questions whose most recent answer was wrong (QZ-08)."""
        rows = self.db.query(
            """
            SELECT a.question_id, a.correct FROM answers a
            JOIN (SELECT question_id, MAX(id) AS mid FROM answers GROUP BY question_id) last
              ON last.mid = a.id
            """
        )
        ids = {r["question_id"] for r in rows if not r["correct"]}
        if deck_ids:
            allowed = {r[0] for r in self.db.query(
                f"SELECT id FROM questions WHERE deck_id IN ({','.join('?' * len(deck_ids))})", tuple(deck_ids))}
            ids &= allowed
        return ids

    # ---------------------------------------------------------------- answers
    def record_answer(
        self,
        question_id: int,
        deck_id: int,
        chosen_index: int,
        correct: bool,
        time_taken_ms: int,
        new_box: int,
        due_at: float,
        acorn_entries: list[tuple[int, str]],
        growth: int,
        subject: str,
        water_add: float,
    ) -> None:
        """Log an answer and apply every side effect in one transaction (QZ-10, NFR-12)."""
        now = self.now()
        with self.db.tx() as c:
            c.execute(
                "INSERT INTO answers(question_id,deck_id,chosen_index,correct,answered_at,time_taken_ms)"
                " VALUES(?,?,?,?,?,?)",
                (question_id, deck_id, chosen_index, 1 if correct else 0, now, time_taken_ms),
            )
            c.execute("UPDATE questions SET leitner_box=?, due_at=? WHERE id=?", (new_box, due_at, question_id))
            for delta, reason in acorn_entries:
                c.execute("INSERT INTO ledger(delta,reason,created_at) VALUES(?,?,?)", (delta, reason, now))
            if growth:
                c.execute("UPDATE tree SET growth_points = growth_points + ? WHERE id=1", (growth,))
                c.execute(
                    "INSERT INTO subject_growth(subject,points) VALUES(?,?) "
                    "ON CONFLICT(subject) DO UPDATE SET points = points + excluded.points",
                    (subject, growth),
                )
            if water_add:
                c.execute("UPDATE tree SET water = MIN(100, water + ?) WHERE id=1", (water_add,))

    def finish_quiz(self, acorn_entries: list[tuple[int, str]], water_add: float) -> None:
        now = self.now()
        with self.db.tx() as c:
            for delta, reason in acorn_entries:
                c.execute("INSERT INTO ledger(delta,reason,created_at) VALUES(?,?,?)", (delta, reason, now))
            if water_add:
                c.execute("UPDATE tree SET water = MIN(100, water + ?) WHERE id=1", (water_add,))

    # ------------------------------------------------------------------- tree
    def get_tree(self) -> Optional[dict]:
        r = self.db.one("SELECT * FROM tree WHERE id=1")
        return dict(r) if r else None

    def create_tree(self, seed: int, name: str) -> None:
        now = self.now()
        with self.db.tx() as c:
            c.execute(
                "INSERT OR REPLACE INTO tree(id,seed,growth_points,water,last_water_update,name,planted_at)"
                " VALUES(1,?,0,80,?,?,?)",
                (seed, now, name, now),
            )

    def rename_tree(self, name: str) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE tree SET name=? WHERE id=1", (name,))

    def set_water(self, water: float, last_update: float) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE tree SET water=?, last_water_update=? WHERE id=1",
                      (max(0.0, min(100.0, water)), last_update))

    def set_holiday(self, until: float) -> None:
        with self.db.tx() as c:
            c.execute("UPDATE tree SET holiday_until=? WHERE id=1", (until,))

    def demo_add_acorns(self, amount: int, reason: str) -> None:
        """Demo/testing only: credit acorns through the ledger, so the balance stays its sum (ECO-11)."""
        with self.db.tx() as c:
            c.execute("INSERT INTO ledger(delta,reason,created_at) VALUES(?,?,?)", (amount, reason, self.now()))

    def demo_set_growth(self, points: int) -> None:
        """Demo/testing only: set the tree's growth directly. Back to 0 also clears subject colours."""
        with self.db.tx() as c:
            c.execute("UPDATE tree SET growth_points=? WHERE id=1", (max(0, points),))
            if points <= 0:
                c.execute("DELETE FROM subject_growth")

    def subject_growth(self) -> dict[str, int]:
        return {r["subject"]: r["points"] for r in self.db.query("SELECT * FROM subject_growth")}

    # ----------------------------------------------------------------- ledger
    def balance(self) -> int:
        return int(self.db.scalar("SELECT COALESCE(SUM(delta),0) FROM ledger", default=0))

    def ledger(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self.db.query("SELECT * FROM ledger ORDER BY id DESC LIMIT ?", (limit,))]

    def acorns_earned(self) -> int:
        return int(self.db.scalar("SELECT COALESCE(SUM(delta),0) FROM ledger WHERE delta>0", default=0))

    def spend(self, amount: int, reason: str, then=None) -> None:
        """Spend acorns atomically; refuses to go below zero (ECO-10).
        `then(conn)` runs inside the same transaction."""
        with self.db.tx() as c:
            bal = c.execute("SELECT COALESCE(SUM(delta),0) FROM ledger").fetchone()[0]
            if amount > bal:
                raise InsufficientAcorns(f"Need {amount} acorns, you have {bal}.")
            c.execute("INSERT INTO ledger(delta,reason,created_at) VALUES(?,?,?)", (-amount, reason, self.now()))
            if then:
                then(c)

    # ------------------------------------------------------------------ items
    def seed_items(self, catalog: list[dict]) -> None:
        with self.db.tx() as c:
            c.executemany(
                "INSERT INTO items(id,name,category,slot,price,unlock_stage,description) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name, category=excluded.category, slot=excluded.slot,"
                " price=excluded.price, unlock_stage=excluded.unlock_stage, description=excluded.description",
                [(i["id"], i["name"], i["category"], i["slot"], i["price"], i.get("unlock_stage", 0),
                  i.get("description", "")) for i in catalog],
            )

    def list_items(self) -> list[dict]:
        return [dict(r) for r in self.db.query(
            """SELECT i.*, (inv.item_id IS NOT NULL) AS owned, COALESCE(inv.equipped,0) AS equipped
               FROM items i LEFT JOIN inventory inv ON inv.item_id=i.id ORDER BY i.category, i.price""")]

    def get_item(self, item_id: str) -> Optional[dict]:
        r = self.db.one("SELECT * FROM items WHERE id=?", (item_id,))
        return dict(r) if r else None

    def owns(self, item_id: str) -> bool:
        return self.db.one("SELECT 1 FROM inventory WHERE item_id=?", (item_id,)) is not None

    def add_to_inventory(self, conn, item_id: str) -> None:
        conn.execute("INSERT OR IGNORE INTO inventory(item_id,equipped,bought_at) VALUES(?,0,?)",
                     (item_id, self.now()))

    def set_equipped(self, item_id: str, equipped: bool, exclusive_slot: Optional[str] = None) -> None:
        with self.db.tx() as c:
            if equipped and exclusive_slot:
                c.execute(
                    "UPDATE inventory SET equipped=0 WHERE item_id IN (SELECT id FROM items WHERE slot=?)",
                    (exclusive_slot,),
                )
            c.execute("UPDATE inventory SET equipped=? WHERE item_id=?", (1 if equipped else 0, item_id))

    def equipped_items(self) -> list[str]:
        return [r[0] for r in self.db.query("SELECT item_id FROM inventory WHERE equipped=1")]

    def add_water_direct(self, conn, amount: float) -> None:
        conn.execute("UPDATE tree SET water = MIN(100, water + ?) WHERE id=1", (amount,))

    # ------------------------------------------------------------------ stats
    def stats(self) -> dict:
        total = self.db.scalar("SELECT COUNT(*) FROM answers", default=0)
        correct = self.db.scalar("SELECT COALESCE(SUM(correct),0) FROM answers", default=0)
        days = self.db.query("SELECT answered_at FROM answers")
        import datetime as _dt
        study_days = len({_dt.date.fromtimestamp(r[0]) for r in days})
        return {"answered": total, "correct": correct, "accuracy": (correct / total) if total else None,
                "study_days": study_days, "acorns_earned": self.acorns_earned()}

    def per_day(self) -> list[dict]:
        """Questions answered and accuracy per calendar day (PRF-03)."""
        import datetime as _dt
        buckets: dict[_dt.date, list[int]] = {}
        for r in self.db.query("SELECT answered_at, correct FROM answers ORDER BY answered_at"):
            d = _dt.date.fromtimestamp(r[0])
            b = buckets.setdefault(d, [0, 0])
            b[0] += 1
            b[1] += r[1]
        return [{"day": d, "answered": v[0], "correct": v[1]} for d, v in sorted(buckets.items())]

    def counts(self) -> dict:
        return {
            "decks": self.db.scalar("SELECT COUNT(*) FROM decks", default=0),
            "questions": self.db.scalar("SELECT COUNT(*) FROM questions WHERE flagged=0", default=0),
        }
