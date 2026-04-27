"""syntax_check.py — Check all modified files compile cleanly"""
import py_compile, sys

PY = sys.executable
files = [
    "frontend/app.py",
    "backend/services/keyword_generator.py",
    "backend/services/reddit_scraper.py",
    "backend/services/post_validator.py",
    "backend/services/candidate_ranker.py",
    "backend/services/media_fetcher.py",
    "backend/services/orchestrator.py",
    "backend/routes/discovery.py",
    "backend/db/models.py",
]

errors = []
for f in files:
    try:
        py_compile.compile(f, doraise=True)
        print(f"  OK  {f}")
    except py_compile.PyCompileError as e:
        print(f"  ERR {f}: {e}")
        errors.append(f)

print()
if errors:
    print(f"FAILED: {errors}")
    sys.exit(1)
else:
    print("All files syntax-clean.")
