import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    def __init__(self, db_path: str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row

    def close(self) -> None:
        self.conn.close()

    def init(self) -> None:
        self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repo_name TEXT NOT NULL,
                repo_url TEXT NOT NULL,
                description TEXT,
                stars INTEGER NOT NULL,
                forks INTEGER NOT NULL,
                open_issues INTEGER NOT NULL,
                language TEXT,
                topics TEXT NOT NULL,
                contributors_count INTEGER NOT NULL,
                commits_count_recent INTEGER NOT NULL,
                created_at TEXT,
                updated_at TEXT,
                readme_url TEXT,
                readme_excerpt TEXT,
                fetched_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_snapshots_repo_fetched
            ON snapshots(repo_name, fetched_at);

            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                repo_name TEXT NOT NULL,
                repo_url TEXT NOT NULL,
                buzz_score REAL NOT NULL,
                notified_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_notifications_repo_notified
            ON notifications(repo_name, notified_at);
            """
        )
        self.conn.commit()

    def save_snapshots(self, repos: list[dict], fetched_at: str) -> None:
        rows = []
        for repo in repos:
            rows.append(
                (
                    repo["repo_name"],
                    repo["repo_url"],
                    repo.get("description"),
                    repo["stars"],
                    repo["forks"],
                    repo["open_issues"],
                    repo.get("language"),
                    json.dumps(repo.get("topics", []), ensure_ascii=False),
                    repo.get("contributors_count", 0),
                    repo.get("commits_count_recent", 0),
                    repo.get("created_at"),
                    repo.get("updated_at"),
                    repo.get("readme_url"),
                    repo.get("readme_excerpt", ""),
                    fetched_at,
                )
            )

        self.conn.executemany(
            """
            INSERT INTO snapshots (
                repo_name, repo_url, description, stars, forks, open_issues,
                language, topics, contributors_count, commits_count_recent,
                created_at, updated_at, readme_url, readme_excerpt, fetched_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows,
        )
        self.conn.commit()

    def has_previous_snapshots(self, current_fetched_at: str) -> bool:
        row = self.conn.execute(
            "SELECT COUNT(*) AS count FROM snapshots WHERE fetched_at < ?",
            (current_fetched_at,),
        ).fetchone()
        return row["count"] > 0

    def latest_previous_snapshot(self, repo_name: str, current_fetched_at: str) -> dict | None:
        row = self.conn.execute(
            """
            SELECT * FROM snapshots
            WHERE repo_name = ? AND fetched_at < ?
            ORDER BY fetched_at DESC
            LIMIT 1
            """,
            (repo_name, current_fetched_at),
        ).fetchone()
        return self._row_to_snapshot(row) if row else None

    def latest_current_snapshots(self, fetched_at: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM snapshots WHERE fetched_at = ? ORDER BY stars DESC",
            (fetched_at,),
        ).fetchall()
        return [self._row_to_snapshot(row) for row in rows]

    def was_notified_recently(self, repo_name: str, cooldown_days: int) -> bool:
        since = datetime.now(timezone.utc) - timedelta(days=cooldown_days)
        row = self.conn.execute(
            """
            SELECT COUNT(*) AS count FROM notifications
            WHERE repo_name = ? AND notified_at >= ?
            """,
            (repo_name, since.isoformat(timespec="seconds")),
        ).fetchone()
        return row["count"] > 0

    def save_notifications(self, repos: list[dict]) -> None:
        notified_at = utc_now_iso()
        self.conn.executemany(
            """
            INSERT INTO notifications (repo_name, repo_url, buzz_score, notified_at)
            VALUES (?, ?, ?, ?)
            """,
            [
                (repo["repo_name"], repo["repo_url"], repo["buzz_score"], notified_at)
                for repo in repos
            ],
        )
        self.conn.commit()

    @staticmethod
    def _row_to_snapshot(row: sqlite3.Row) -> dict:
        data = dict(row)
        data["topics"] = json.loads(data.get("topics") or "[]")
        return data
