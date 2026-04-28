import sqlite3
conn = sqlite3.connect("antigravity.db")
cursor = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = [r[0] for r in cursor.fetchall()]
print("Tables:", tables)
assert "match_results" in tables, "match_results table not found!"
cols = conn.execute("PRAGMA table_info(match_results)").fetchall()
print("match_results columns:")
for c in cols:
    print(f"  {c[1]} ({c[2]})")
conn.close()
print("\nDatabase verification PASSED")
