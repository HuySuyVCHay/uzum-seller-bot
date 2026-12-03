import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "bot.db"


class Storage:
    def __init__(self, path: Path | str = DB_PATH):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS notified_orders (order_id TEXT PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS low_alerts (sku_id INTEGER PRIMARY KEY);
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
            """
        )

    def is_notified(self, order_id: str) -> bool:
        return self.conn.execute("SELECT 1 FROM notified_orders WHERE order_id = ?", (order_id,)).fetchone() is not None

    def mark_notified(self, order_id: str):
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO notified_orders VALUES (?)", (order_id,))

    def alerted_skus(self) -> set[int]:
        return {r[0] for r in self.conn.execute("SELECT sku_id FROM low_alerts")}

    def set_alerted(self, sku_ids: set[int]):
        with self.conn:
            self.conn.execute("DELETE FROM low_alerts")
            self.conn.executemany("INSERT INTO low_alerts VALUES (?)", [(s,) for s in sku_ids])

    def get(self, key: str, default: str) -> str:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set(self, key: str, value: str):
        with self.conn:
            self.conn.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, value))
