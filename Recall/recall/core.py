import csv
import sqlite3
from datetime import date, timedelta

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS decks(id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL);
CREATE TABLE IF NOT EXISTS cards(id INTEGER PRIMARY KEY,
  deck INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
  front TEXT NOT NULL, back TEXT NOT NULL,
  ease REAL DEFAULT 2.5, interval INTEGER DEFAULT 0, due TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS reviews(day TEXT NOT NULL, grade INTEGER NOT NULL);
"""


def schedule(ease, interval, grade):
    """Simplified SM-2. grade: 0 again, 1 hard, 2 good, 3 easy. Returns (ease, days)."""
    ease = max(1.3, ease + (-0.2, -0.15, 0.0, 0.15)[grade])
    if grade == 0:
        return ease, 0
    if interval == 0:
        return ease, (1, 1, 4)[grade - 1]
    factor = (1.2, ease, ease * 1.3)[grade - 1]
    return ease, max(interval + 1, round(interval * factor))


class Store:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def _run(self, sql, *args):
        with self.db:
            return self.db.execute(sql, args)

    def decks(self):
        return self._run("SELECT id, name FROM decks ORDER BY name").fetchall()

    def add_deck(self, name):
        self._run("INSERT OR IGNORE INTO decks(name) VALUES(?)", name)
        return self._run("SELECT id FROM decks WHERE name=?", name).fetchone()[0]

    def delete_deck(self, deck):
        self._run("DELETE FROM decks WHERE id=?", deck)

    def save_card(self, deck, front, back, card=None, today=None):
        if card:
            self._run("UPDATE cards SET front=?, back=? WHERE id=?", front, back, card)
        else:
            self._run("INSERT INTO cards(deck, front, back, due) VALUES(?,?,?,?)",
                      deck, front, back, (today or date.today()).isoformat())

    def delete_card(self, card):
        self._run("DELETE FROM cards WHERE id=?", card)

    def cards(self, deck, query="", limit=500):
        like = f"%{query}%"
        return self._run("SELECT id, front, back, due, interval FROM cards WHERE deck=? "
                         "AND (front LIKE ? OR back LIKE ?) ORDER BY id DESC LIMIT ?",
                         deck, like, like, limit).fetchall()

    def due(self, deck, today=None):
        return self._run("SELECT id, front, back, ease, interval FROM cards WHERE deck=? AND due<=? "
                         "ORDER BY due, id", deck, (today or date.today()).isoformat()).fetchall()

    def review(self, card, grade, today=None):
        today = today or date.today()
        ease, interval = self._run("SELECT ease, interval FROM cards WHERE id=?", card).fetchone()
        ease, days = schedule(ease, interval, grade)
        self._run("UPDATE cards SET ease=?, interval=?, due=? WHERE id=?",
                  ease, days, (today + timedelta(days)).isoformat(), card)
        self._run("INSERT INTO reviews VALUES(?,?)", today.isoformat(), grade)

    def history(self):
        return dict(self._run("SELECT day, COUNT(*) FROM reviews GROUP BY day"))

    def summary(self, today=None):
        today = today or date.today()
        one = lambda sql, *a: self._run(sql, *a).fetchone()[0]
        total = one("SELECT COUNT(*) FROM reviews")
        forecast = []
        for i in range(7):
            day = (today + timedelta(i)).isoformat()
            op = "<=" if i == 0 else "="
            forecast.append((today + timedelta(i), one(f"SELECT COUNT(*) FROM cards WHERE due{op}?", day)))
        history, streak = self.history(), 0
        day = today if today.isoformat() in history else today - timedelta(1)
        while day.isoformat() in history:
            streak, day = streak + 1, day - timedelta(1)
        return {"cards": one("SELECT COUNT(*) FROM cards"), "due": forecast[0][1], "streak": streak,
                "recall": one("SELECT COUNT(*) FROM reviews WHERE grade>0") / total if total else None,
                "forecast": forecast}

    def import_csv(self, deck, path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            rows = [(deck, r[0].strip(), r[1].strip(), date.today().isoformat())
                    for r in csv.reader(f) if len(r) >= 2 and r[0].strip() and r[1].strip()]
        with self.db:
            self.db.executemany("INSERT INTO cards(deck, front, back, due) VALUES(?,?,?,?)", rows)
        return len(rows)

    def export_csv(self, deck, path):
        with open(path, "w", newline="", encoding="utf-8-sig") as f:
            csv.writer(f).writerows(r[1:3] for r in reversed(self.cards(deck, limit=-1)))
