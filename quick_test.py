"""quick_test.py — Smoke test the HTTP scraper against one real query."""
import sys
sys.path.insert(0, r'd:\reddit_scraper')

from backend.services.reddit_scraper import _scrape_via_http

constraints = {
    "sport": "soccer",
    "min_upvotes": 0,
    "only_media_posts": True,
    "include_crossposts": True,
}

queries = ["Messi goal highlight", "soccer goal clip"]
print(f"Testing HTTP scraper with queries: {queries}")
print(f"Subreddits: soccer, football\n")

results = _scrape_via_http(
    queries=queries,
    subreddits=["soccer", "football"],
    sort_mode="relevance",
    include_crossposts=True,
    constraints=constraints,
)

print(f"\n{'='*60}")
print(f"TOTAL VALID POSTS FOUND: {len(results)}")
print(f"{'='*60}")
for i, r in enumerate(results[:5], 1):
    print(f"\n[{i}] {r['title'][:70]}")
    print(f"    subreddit : r/{r['subreddit']}")
    print(f"    upvotes   : {r['upvotes']}")
    print(f"    is_video  : {r['is_video']}")
    print(f"    media_url : {(r['media_url'] or '')[:80]}")
    print(f"    reddit_url: {r['reddit_url'][:80]}")
