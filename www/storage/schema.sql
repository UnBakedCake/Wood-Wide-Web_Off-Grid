-- Wood Wild Web SQLite schema. One file in the data folder (NFR-04).
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS decks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    subject       TEXT NOT NULL DEFAULT 'General',
    file_hash     TEXT,
    source_type   TEXT NOT NULL,            -- pptx | pdf | docx | pack | custom
    source_name   TEXT,
    created_at    REAL NOT NULL,
    updated_at    REAL NOT NULL,
    shared_by     TEXT                      -- display name of the peer who sent it
);
CREATE UNIQUE INDEX IF NOT EXISTS decks_hash ON decks(file_hash) WHERE file_hash IS NOT NULL;

CREATE TABLE IF NOT EXISTS chunks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id       INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    slide_or_page TEXT NOT NULL,            -- e.g. "Slide 3", "Page 2", "Section: Intro"
    position      INTEGER NOT NULL,
    text          TEXT NOT NULL,
    notes         TEXT NOT NULL DEFAULT ''  -- pptx speaker notes (IMP-04)
);
CREATE INDEX IF NOT EXISTS chunks_deck ON chunks(deck_id, position);

CREATE TABLE IF NOT EXISTS summaries (
    deck_id       INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    kind          TEXT NOT NULL,            -- deck:short | deck:medium | deck:detailed | part:<chunk id>
    text          TEXT NOT NULL,
    created_at    REAL NOT NULL,
    PRIMARY KEY (deck_id, kind)
);

CREATE TABLE IF NOT EXISTS key_terms (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id       INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    term          TEXT NOT NULL,
    definition    TEXT NOT NULL,
    source_ref    TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS questions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    deck_id       INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
    stem          TEXT NOT NULL,
    options_json  TEXT NOT NULL,
    correct_index INTEGER NOT NULL,
    explanation   TEXT NOT NULL,
    source_ref    TEXT NOT NULL,
    difficulty    TEXT NOT NULL DEFAULT 'medium',
    generator     TEXT NOT NULL DEFAULT 'ai',   -- ai | fallback | pack
    leitner_box   INTEGER NOT NULL DEFAULT 1,
    due_at        REAL NOT NULL DEFAULT 0,
    flagged       INTEGER NOT NULL DEFAULT 0,
    created_at    REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS questions_deck ON questions(deck_id, flagged);

CREATE TABLE IF NOT EXISTS answers (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    question_id   INTEGER NOT NULL REFERENCES questions(id) ON DELETE CASCADE,
    deck_id       INTEGER,
    chosen_index  INTEGER NOT NULL,
    correct       INTEGER NOT NULL,
    answered_at   REAL NOT NULL,
    time_taken_ms INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS answers_q ON answers(question_id);
CREATE INDEX IF NOT EXISTS answers_time ON answers(answered_at);

CREATE TABLE IF NOT EXISTS tree (
    id                INTEGER PRIMARY KEY CHECK (id = 1),
    seed              INTEGER NOT NULL,
    growth_points     INTEGER NOT NULL DEFAULT 0,
    water             REAL NOT NULL DEFAULT 80,
    last_water_update REAL NOT NULL,
    name              TEXT NOT NULL,
    planted_at        REAL NOT NULL,
    holiday_until     REAL NOT NULL DEFAULT 0
);

-- Growth points per subject, so subjects can colour branches (TREE-09)
CREATE TABLE IF NOT EXISTS subject_growth (
    subject       TEXT PRIMARY KEY,
    points        INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS ledger (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    delta         INTEGER NOT NULL,
    reason        TEXT NOT NULL,
    created_at    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS items (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    category      TEXT NOT NULL,            -- accessory | ground | palette | background | creature | water
    slot          TEXT NOT NULL,            -- branch | ground | sky | palette | background | consumable
    price         INTEGER NOT NULL,
    unlock_stage  INTEGER NOT NULL DEFAULT 0,
    description   TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS inventory (
    item_id       TEXT PRIMARY KEY REFERENCES items(id),
    equipped      INTEGER NOT NULL DEFAULT 0,
    bought_at     REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key           TEXT PRIMARY KEY,
    value         TEXT NOT NULL
);
