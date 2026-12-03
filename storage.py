import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "uzum_bot.db"


class Storage:
    def __init__(self, path: Path | str = DB_PATH):
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                name TEXT,
                token TEXT,
                low_stock INTEGER NOT NULL DEFAULT 3,
                last_report TEXT,
                created TEXT
            );
            CREATE TABLE IF NOT EXISTS notified_orders (
                user_id INTEGER, order_id TEXT, PRIMARY KEY (user_id, order_id)
            );
            CREATE TABLE IF NOT EXISTS low_alerts (
                user_id INTEGER, sku_id INTEGER, PRIMARY KEY (user_id, sku_id)
            );
            """
        )

    def add_user(self, user_id: int, name: str, low_stock: int) -> bool:
        with self.conn:
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO users (user_id, name, low_stock, created) VALUES (?, ?, ?, ?)",
                (user_id, name, low_stock, datetime.now().isoformat(timespec="seconds")),
            )
        return cur.rowcount == 1

    def user(self, user_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def update(self, user_id: int, **fields):
        columns = ", ".join(f"{key} = ?" for key in fields)
        with self.conn:
            self.conn.execute(f"UPDATE users SET {columns} WHERE user_id = ?", (*fields.values(), user_id))

    def connected_users(self) -> list[int]:
        return [r[0] for r in self.conn.execute("SELECT user_id FROM users WHERE token IS NOT NULL")]

    def count_users(self) -> tuple[int, int]:
        row = self.conn.execute("SELECT COUNT(*), COUNT(token) FROM users").fetchone()
        return row[0], row[1]

    def reset_tracking(self, user_id: int):
        with self.conn:
            self.conn.execute("DELETE FROM notified_orders WHERE user_id = ?", (user_id,))
            self.conn.execute("DELETE FROM low_alerts WHERE user_id = ?", (user_id,))

    def is_notified(self, user_id: int, order_id: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM notified_orders WHERE user_id = ? AND order_id = ?", (user_id, order_id)
        ).fetchone() is not None

    def mark_notified(self, user_id: int, order_id: str):
        with self.conn:
            self.conn.execute("INSERT OR IGNORE INTO notified_orders VALUES (?, ?)", (user_id, order_id))

    def alerted_skus(self, user_id: int) -> set[int]:
        return {r[0] for r in self.conn.execute("SELECT sku_id FROM low_alerts WHERE user_id = ?", (user_id,))}

    def set_alerted(self, user_id: int, sku_ids: set[int]):
        with self.conn:
            self.conn.execute("DELETE FROM low_alerts WHERE user_id = ?", (user_id,))
            self.conn.executemany("INSERT INTO low_alerts VALUES (?, ?)", [(user_id, s) for s in sku_ids])
