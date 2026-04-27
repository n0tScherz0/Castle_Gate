"""migrate_db.py — Add missing columns to existing SQLite database.
Run once after the discovery layer upgrade. Safe to re-run (uses IF NOT EXISTS logic).
"""
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "antigravity.db"

MIGRATIONS = [
    # uploads table
    ("uploads",    "discovery_constraints", "TEXT"),
    # candidates table
    ("candidates", "reddit_url",            "TEXT"),
    ("candidates", "media_url",             "TEXT"),
    ("candidates", "upvotes",               "INTEGER DEFAULT 0"),
    ("candidates", "created_utc",           "REAL"),
    ("candidates", "source_validated",      "INTEGER DEFAULT 1"),   # SQLite stores bool as int
    ("candidates", "relevance_score",       "REAL DEFAULT 0.0"),
    # jobs table
    ("jobs",       "discovery_constraints", "TEXT"),
]


def column_exists(cursor, table: str, column: str) -> bool:
    cursor.execute(f"PRAGMA table_info({table})")
    return any(row[1] == column for row in cursor.fetchall())


def main():
    conn = sqlite3.connect(str(DB_PATH))
    cur = conn.cursor()
    applied = 0

    for table, col, col_type in MIGRATIONS:
        if column_exists(cur, table, col):
            print(f"  SKIP  {table}.{col}  (already exists)")
        else:
            sql = f"ALTER TABLE {table} ADD COLUMN {col} {col_type}"
            cur.execute(sql)
            print(f"  ADD   {table}.{col}  ({col_type})")
            applied += 1

    conn.commit()
    conn.close()
    print(f"\nMigration complete. {applied} column(s) added.")


if __name__ == "__main__":
    main()
