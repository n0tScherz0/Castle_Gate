# AntiGravity — Sports Content Discovery & Protection System

> **MVP backend + Streamlit dashboard** for discovering unauthorized
> sports footage on Reddit using PRAW, yt-dlp, FastAPI, and SQLAlchemy.

---

## Quick Start

### 1. Clone & install
```bash
cd reddit_scraper
pip install -r requirements.txt
```

### 2. Configure environment
```bash
cp .env.example .env
# Edit .env — add your Reddit API credentials (optional, mock mode works without them)
```

### 3. Run the backend
```bash
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```
API docs: http://localhost:8000/docs

### 4. Run the frontend (new terminal)
```bash
streamlit run frontend/app.py
```
Dashboard: http://localhost:8501

---

## Reddit API Credentials (Optional)

Without credentials the pipeline runs in **mock mode** (`status: completed_mock`).

To enable live scraping:
1. Go to https://www.reddit.com/prefs/apps and create a **script** app.
2. Copy `client_id`, `client_secret` into your `.env` file.

---

## API Reference

| Method | Endpoint | Auth | Description |
|--------|----------|------|-------------|
| POST | `/auth/signup` | None | Register new user |
| POST | `/auth/login` | None | Login, returns session token |
| GET | `/auth/me` | Bearer | Get current user info |
| POST | `/upload/` | Bearer | Upload video + metadata (Stage 1) |
| POST | `/discover` | Bearer | Start 6-stage pipeline |
| GET | `/status/{video_id}` | Bearer | Poll pipeline stage status |
| GET | `/results/{video_id}` | Bearer | Get final JSON results |
| GET | `/history/` | Bearer | List user's past jobs |
| GET | `/health` | None | API liveness check |

### Results JSON Schema
```json
{
  "video_id": "vid_abc12345",
  "queries_used": ["cricket IPL 2024 highlight", "Virat Kohli century"],
  "candidates": [
    {
      "title": "Post title",
      "source_url": "https://reddit.com/r/...",
      "local_path": "storage/candidates/candidate_xxxx.mp4",
      "subreddit": "cricket"
    }
  ],
  "metadata": { "total_scraped": 42, "filtered": 18, "downloaded": 12 },
  "status": "completed"
}
```

---

## Pipeline Stages

| # | Status | Description |
|---|--------|-------------|
| 1 | `uploaded` | File saved, rows created |
| 2 | `generating_queries` | 5–10 search query strings built |
| 3 | `scraping` | Reddit searched across 13 subreddits |
| 4 | `filtering` | Posts filtered by domain / is_video / title |
| 5 | `downloading` | yt-dlp + HTTP stream fallback (cap: 20) |
| 6 | `completed` / `completed_mock` | Results ready |

---

## Project Structure
```
reddit_scraper/
├── backend/
│   ├── main.py
│   ├── db/          database.py  models.py
│   ├── routes/      auth.py  upload.py  discovery.py  history.py
│   └── services/    keyword_generator.py  reddit_scraper.py
│                    media_fetcher.py  orchestrator.py
├── frontend/
│   └── app.py
├── storage/
│   ├── uploads/
│   └── candidates/
├── requirements.txt
├── .env.example
└── README.md
```

## What's NOT included (future modules)
- OpenCV frame analysis
- Perceptual hashing / fingerprinting
- ML similarity scoring
- Decision engine / takedown automation
- JWT authentication
- Cloud storage
