# frontend/app.py
# Purpose: Streamlit entry point — auth gate + 6-page dark-theme SaaS dashboard.

import time
import requests
import streamlit as st

API = "http://localhost:8000"

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="AntiGravity · Sports Discovery",
    page_icon="⚡",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Global CSS ────────────────────────────────────────────────────────────────
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif; }

/* Dark background */
.stApp { background: #0a0e1a; color: #e2e8f0; }
section[data-testid="stSidebar"] { background: #0f1623 !important; border-right: 1px solid #1e2a3a; }

/* Metric cards */
.metric-card {
    background: linear-gradient(135deg, #131c2e 0%, #1a2540 100%);
    border: 1px solid #1e3a5f;
    border-radius: 14px;
    padding: 22px 20px;
    text-align: center;
    transition: transform .2s, box-shadow .2s;
}
.metric-card:hover { transform: translateY(-3px); box-shadow: 0 8px 32px rgba(59,130,246,.2); }
.metric-card .val { font-size: 2.4rem; font-weight: 800; color: #60a5fa; line-height: 1; }
.metric-card .lbl { font-size: .78rem; color: #94a3b8; margin-top: 6px; letter-spacing: .05em; text-transform: uppercase; }

/* Status badges */
.badge {
    display: inline-block; padding: 3px 10px; border-radius: 20px;
    font-size: .72rem; font-weight: 600; letter-spacing: .04em;
}
.badge-ok    { background:#064e3b; color:#34d399; }
.badge-warn  { background:#451a03; color:#fb923c; }
.badge-info  { background:#1e3a5f; color:#60a5fa; }
.badge-mock  { background:#312e81; color:#a5b4fc; }
.badge-fail  { background:#450a0a; color:#f87171; }

/* Candidate card */
.cand-card {
    background: #131c2e; border: 1px solid #1e2a3a; border-radius: 12px;
    padding: 18px; margin-bottom: 12px;
    transition: border-color .2s;
}
.cand-card:hover { border-color: #3b82f6; }

/* Pipeline step */
.step {
    display:flex; align-items:center; gap:12px;
    padding:10px 14px; border-radius:8px; margin-bottom:6px;
    background:#0f1623; border:1px solid #1e2a3a;
}
.step-done  { border-color:#065f46; }
.step-active{ border-color:#1e3a5f; background:#131c2e; }
.dot { width:10px;height:10px;border-radius:50%; flex-shrink:0; }
.dot-done   { background:#34d399; }
.dot-active { background:#60a5fa; animation:pulse 1.2s infinite; }
.dot-wait   { background:#374151; }
@keyframes pulse { 0%,100%{opacity:1} 50%{opacity:.3} }

/* Section headers */
.sec-title {
    font-size:1.5rem; font-weight:700; color:#f1f5f9;
    border-bottom:1px solid #1e2a3a; padding-bottom:10px; margin-bottom:20px;
}

/* Sidebar nav items */
[data-testid="stSidebarNav"] { display:none; }

/* Inputs dark override */
input, textarea, select { background:#0f1623 !important; color:#e2e8f0 !important; }

/* Roadmap list */
.roadmap-item { padding:8px 0; border-bottom:1px solid #1e2a3a; color:#94a3b8; font-size:.9rem; }
.roadmap-item span { color:#60a5fa; font-weight:600; }
</style>
""", unsafe_allow_html=True)

# ── API helpers ───────────────────────────────────────────────────────────────

def _headers():
    return {"Authorization": f"Bearer {st.session_state.get('token', '')}"}

def api_get(path, **kw):
    try:
        r = requests.get(f"{API}{path}", headers=_headers(), timeout=10, **kw)
        return r
    except Exception as e:
        return None

def api_post(path, **kw):
    try:
        r = requests.post(f"{API}{path}", headers=_headers(), timeout=30, **kw)
        return r
    except Exception as e:
        return None

def badge(status):
    cls = {
        "completed": "badge-ok", "completed_mock": "badge-mock",
        "failed": "badge-fail", "uploading": "badge-info",
        "scraping": "badge-info", "filtering": "badge-info",
        "downloading": "badge-info", "generating_queries": "badge-info",
        "uploaded": "badge-warn",
    }.get(status, "badge-info")
    return f'<span class="badge {cls}">{status.upper()}</span>'

# ── Session defaults ──────────────────────────────────────────────────────────
for k, v in [("token", None), ("username", None), ("active_vid", None)]:
    if k not in st.session_state:
        st.session_state[k] = v

# ─────────────────────────────────────────────────────────────────────────────
# AUTH GATE
# ─────────────────────────────────────────────────────────────────────────────
def show_auth():
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        st.markdown("""
        <div style="text-align:center;margin:40px 0 30px">
          <div style="font-size:3rem">⚡</div>
          <h1 style="color:#f1f5f9;font-size:2.2rem;margin:0">AntiGravity</h1>
          <p style="color:#64748b;margin-top:6px">Sports Content Discovery & Protection</p>
        </div>
        """, unsafe_allow_html=True)

        tab_login, tab_signup = st.tabs(["🔑 Login", "✨ Sign Up"])

        with tab_login:
            u = st.text_input("Username", key="li_user")
            p = st.text_input("Password", type="password", key="li_pass")
            if st.button("Login", use_container_width=True, key="btn_login"):
                r = requests.post(f"{API}/auth/login", json={"username": u, "password": p}, timeout=10)
                if r.status_code == 200:
                    d = r.json()
                    st.session_state.token = d["token"]
                    st.session_state.username = d["username"]
                    st.rerun()
                else:
                    st.error(r.json().get("detail", "Login failed."))

        with tab_signup:
            nu = st.text_input("Username", key="su_user")
            ne = st.text_input("Email", key="su_email")
            np_ = st.text_input("Password", type="password", key="su_pass")
            if st.button("Create Account", use_container_width=True, key="btn_signup"):
                r = requests.post(f"{API}/auth/signup",
                    json={"username": nu, "email": ne, "password": np_}, timeout=10)
                if r.status_code == 201:
                    d = r.json()
                    st.session_state.token = d["token"]
                    st.session_state.username = d["username"]
                    st.rerun()
                else:
                    st.error(r.json().get("detail", "Signup failed."))

# ─────────────────────────────────────────────────────────────────────────────
# PAGES
# ─────────────────────────────────────────────────────────────────────────────

STAGES = [
    ("📥", "Intake"), ("🧠", "Keyword Gen"), ("🔍", "Reddit Scrape"),
    ("🔽", "Filter"), ("⬇️", "Download"), ("✅", "Complete"),
]
STAGE_KEYS = ["uploaded","generating_queries","scraping","filtering","downloading","completed"]

def stage_index(s):
    try: return STAGE_KEYS.index(s)
    except ValueError: return len(STAGE_KEYS)-1

# ── Page 1: Dashboard ─────────────────────────────────────────────────────────
def page_dashboard():
    st.markdown(f'<div class="sec-title">Dashboard</div>', unsafe_allow_html=True)
    st.markdown(f"Welcome back, **{st.session_state.username}** 👋")

    # Health
    h = api_get("/health")
    if h and h.status_code == 200:
        st.markdown('<span class="badge badge-ok">● API ONLINE</span>', unsafe_allow_html=True)
    else:
        st.markdown('<span class="badge badge-fail">● API OFFLINE</span>', unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)

    # Metrics
    hist = api_get("/history/")
    jobs = hist.json().get("jobs", []) if hist and hist.status_code == 200 else []
    total_uploads = len(jobs)
    completed = sum(1 for j in jobs if j["status"] in ("completed", "completed_mock"))
    total_candidates = sum(j.get("candidates_found", 0) for j in jobs)

    c1, c2, c3, c4 = st.columns(4)
    for col, val, lbl in [
        (c1, total_uploads, "Total Uploads"),
        (c2, len(jobs), "Jobs Run"),
        (c3, completed, "Completed"),
        (c4, total_candidates, "Candidates Found"),
    ]:
        with col:
            st.markdown(f"""
            <div class="metric-card">
              <div class="val">{val}</div>
              <div class="lbl">{lbl}</div>
            </div>""", unsafe_allow_html=True)

    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("### Recent Jobs")
    if not jobs:
        st.info("No jobs yet. Head to Upload & Analyze to get started.")
        return
    for j in jobs[:5]:
        with st.container():
            c1, c2, c3 = st.columns([3,2,1])
            c1.write(f"**{j['video_id']}** — {j.get('filename','')}")
            c2.write(f"Sport: {j.get('sport') or '—'}")
            c3.markdown(badge(j["status"]), unsafe_allow_html=True)
            st.divider()

# ── Page 2: Upload & Analyze ──────────────────────────────────────────────────
def page_upload():
    st.markdown('<div class="sec-title">Upload &amp; Analyze</div>', unsafe_allow_html=True)
    col_form, col_status = st.columns([1, 1])

    with col_form:
        st.markdown("#### 🎬 Step 1 — Upload Video")
        vid_file = st.file_uploader(
            "Choose a video", type=["mp4","mov","avi","mkv","webm"], key="upload_file"
        )

        if st.button("⬆️ Upload Video", use_container_width=True, key="btn_upload"):
            if not vid_file:
                st.warning("Please select a video file first.")
            else:
                _sport   = st.session_state.get("f_sport", "")
                _team1   = st.session_state.get("f_team1", "")
                _team2   = st.session_state.get("f_team2", "")
                _players = st.session_state.get("f_players", "")
                _league  = st.session_state.get("f_league", "")
                _evtype  = st.session_state.get("f_event_type", "")
                _teams   = ", ".join(t for t in [_team1, _team2] if t)
                _evkw    = " ".join(t for t in [_league, _evtype] if t)
                with st.spinner("Uploading…"):
                    r = requests.post(
                        f"{API}/upload/",
                        headers=_headers(),
                        files={"file": (vid_file.name, vid_file.getvalue(), "video/mp4")},
                        data={"sport": _sport, "teams": _teams,
                              "players": _players, "event_keywords": _evkw},
                        timeout=60,
                    )
                if r.status_code == 200:
                    try:
                        d = r.json()
                        st.session_state.active_vid = d["video_id"]
                        st.success(f"Uploaded! video_id = `{d['video_id']}`")
                    except Exception as _e:
                        st.error(f"Upload succeeded but response parse failed: {_e}")
                else:
                    try:
                        detail = r.json().get("detail", "Upload failed.")
                    except Exception:
                        detail = f"Upload failed (HTTP {r.status_code}): {r.text[:200]}"
                    st.error(detail)

        manual_vid = st.text_input("Or enter existing video_id:", key="manual_vid_upload")
        if manual_vid:
            st.session_state.active_vid = manual_vid.strip()

        st.markdown("<br>", unsafe_allow_html=True)
        st.markdown("#### 🔍 Step 2 — Configure Discovery")
        with st.form("discovery_form"):
            fc1, fc2 = st.columns(2)
            with fc1:
                st.text_input("Sport", placeholder="e.g. cricket", key="f_sport")
                st.text_input("League / Tournament", placeholder="e.g. IPL 2024", key="f_league")
                st.text_input("Team 1", placeholder="e.g. India", key="f_team1")
                st.text_input("Team 2", placeholder="e.g. Australia", key="f_team2")
                st.text_input("Players Involved",
                    placeholder="e.g. Virat Kohli, Rohit Sharma", key="f_players")
                st.selectbox("Event Type", options=[
                    "", "goal", "century", "wicket", "touchdown", "home run",
                    "slam dunk", "knockout", "penalty", "free kick", "try",
                    "ace", "hat trick", "highlight reel", "other",
                ], key="f_event_type")
                st.text_input("Event Minute / Over / Quarter",
                    placeholder="e.g. 88, over 47, Q4", key="f_event_minute")
                st.text_input("Scoreline", placeholder="e.g. 2-1, 103-98", key="f_scoreline")
                st.text_input("Approximate Event Time",
                    placeholder="e.g. 21:30 UTC", key="f_approx_time")
            with fc2:
                st.date_input("Match Date", key="f_match_date")
                st.slider("Search Window (days)", min_value=1, max_value=30,
                    value=7, key="f_search_window")
                st.radio("Search Mode",
                    options=["relevance", "new", "top", "hot"], key="f_search_mode")
                st.slider("Maximum Results", min_value=5, max_value=50,
                    value=20, key="f_max_results")
                st.number_input("Minimum Upvotes", min_value=0, step=50,
                    value=0, key="f_min_upvotes")
                st.checkbox("Include Crossposts", value=True, key="f_include_crossposts")
                st.checkbox("Only Media Posts", value=True, key="f_only_media")
                st.text_input("Approx. Clip Duration",
                    placeholder="e.g. 0:30, 2 minutes", key="f_clip_duration")
                st.checkbox("Viral Clip Expected", value=False, key="f_viral")
                st.text_input("Preferred Subreddits",
                    placeholder="e.g. cricket,IPL  (leave blank for auto)",
                    key="f_subreddits")
            submitted = st.form_submit_button(
                "🚀 Start Discovery Pipeline", use_container_width=True
            )

        if submitted:
            vid = st.session_state.active_vid
            if not vid:
                st.warning("Upload a video first (Step 1), or enter a video_id above.")
            else:
                raw_subs = st.session_state.get("f_subreddits", "") or ""
                preferred_subs = [s.strip() for s in raw_subs.split(",") if s.strip()]
                match_date_val = st.session_state.get("f_match_date")
                match_date_str = str(match_date_val) if match_date_val else None
                payload = {
                    "video_id":             vid,
                    "sport":                st.session_state.get("f_sport") or None,
                    "league":               st.session_state.get("f_league") or None,
                    "team1":                st.session_state.get("f_team1") or None,
                    "team2":                st.session_state.get("f_team2") or None,
                    "players":              st.session_state.get("f_players") or None,
                    "event_type":           st.session_state.get("f_event_type") or None,
                    "event_minute":         st.session_state.get("f_event_minute") or None,
                    "scoreline":            st.session_state.get("f_scoreline") or None,
                    "match_date":           match_date_str,
                    "approx_time":          st.session_state.get("f_approx_time") or None,
                    "search_window_days":   st.session_state.get("f_search_window", 7),
                    "search_mode":          st.session_state.get("f_search_mode", "relevance"),
                    "max_results":          st.session_state.get("f_max_results", 20),
                    "min_upvotes":          st.session_state.get("f_min_upvotes", 0),
                    "include_crossposts":   st.session_state.get("f_include_crossposts", True),
                    "only_media_posts":     st.session_state.get("f_only_media", True),
                    "approx_clip_duration": st.session_state.get("f_clip_duration") or None,
                    "viral_expected":       st.session_state.get("f_viral", False),
                    "preferred_subreddits": preferred_subs,
                }
                r = api_post("/discover", json=payload)
                if r and r.status_code == 200:
                    st.success("Pipeline started! Monitor progress in the right panel. ➡️")
                else:
                    err = r.json().get("detail", "Failed to start.") if r else "API unreachable."
                    st.error(err)

    with col_status:
        st.markdown("#### 📊 Pipeline Progress")
        vid = st.session_state.active_vid
        if not vid:
            st.info("Upload a video to see live pipeline progress.")
        else:
            st.caption(f"Tracking: `{vid}`")
            status_box = st.empty()
            progress_bar = st.progress(0)
            stats_box = st.empty()
            r = api_get(f"/status/{vid}")
            if r and r.status_code == 200:
                d = r.json()
                cur_status = d.get("status", "uploaded")
                idx = stage_index(cur_status)
                progress_bar.progress(min((idx+1) / len(STAGES), 1.0))
                steps_html = ""
                for i, (icon, name) in enumerate(STAGES):
                    if i < idx:
                        cls, dcls = "step-done", "dot-done"
                    elif i == idx:
                        cls, dcls = "step-active", "dot-active"
                    else:
                        cls, dcls = "", "dot-wait"
                    steps_html += f'<div class="step {cls}"><div class="dot {dcls}"></div>{icon} {name}</div>'
                status_box.markdown(steps_html, unsafe_allow_html=True)
                stats_box.markdown(f"""
                | Stat | Value |
                |---|---|
                | Status | `{cur_status}` |
                | Scraped | {d.get('total_scraped',0)} |
                | Filtered | {d.get('total_filtered',0)} |
                | Downloaded | {d.get('total_downloaded',0)} |
                """)
                if cur_status not in ("completed", "failed"):
                    if st.button("🔄 Refresh Status"):
                        st.rerun()
                else:
                    if cur_status == "completed":
                        st.success("Pipeline complete! Go to Results page.")
                    else:
                        st.error(f"Pipeline failed: {d.get('error','Unknown error')}")


# ── Page 3: Results ───────────────────────────────────────────────────────────
def page_results():
    st.markdown('<div class="sec-title">Results</div>', unsafe_allow_html=True)

    vid = st.text_input("Video ID:", value=st.session_state.active_vid or "", key="res_vid")
    if vid:
        st.session_state.active_vid = vid.strip()

    if not vid:
        st.info("Enter a video_id above or upload a video first.")
        return

    r = api_get(f"/results/{vid}")
    if not r:
        st.error("API unreachable.")
        return
    if r.status_code != 200:
        st.error(r.json().get("detail", "Not found."))
        return

    d = r.json()
    st.markdown(f"**Status:** {badge(d['status'])}", unsafe_allow_html=True)

    # Stats row
    m = d.get("metadata", {})
    c1, c2, c3 = st.columns(3)
    c1.metric("Scraped", m.get("total_scraped", 0))
    c2.metric("Filtered", m.get("filtered", 0))
    c3.metric("Downloaded", m.get("downloaded", 0))

    # Queries
    with st.expander(f"🔍 Queries Used ({len(d.get('queries_used',[]))})", expanded=False):
        for q in d.get("queries_used", []):
            st.markdown(f"- `{q}`")

    # Candidates
    cands = d.get("candidates", [])
    st.markdown(f"### 🎬 Candidates ({len(cands)})")
    if not cands:
        st.info("No candidates found yet.")
    else:
        for c in cands:
            local = c.get("local_path","")
            is_stub = local.endswith(".stub.txt")
            dl_badge = '<span class="badge badge-warn">STUB</span>' if is_stub else '<span class="badge badge-ok">DOWNLOADED</span>'
            st.markdown(f"""
            <div class="cand-card">
              <div style="display:flex;justify-content:space-between;align-items:start">
                <div>
                  <div style="font-weight:600;color:#f1f5f9;margin-bottom:6px">{c.get('title','')}</div>
                  <div style="color:#64748b;font-size:.82rem">r/{c.get('subreddit','')} &nbsp;·&nbsp;
                    <a href="{c.get('source_url','#')}" target="_blank" style="color:#60a5fa">View Source ↗</a>
                  </div>
                  <div style="color:#475569;font-size:.75rem;margin-top:4px">{local}</div>
                </div>
                <div>{dl_badge}</div>
              </div>
            </div>""", unsafe_allow_html=True)

    # Placeholder future cards
    st.markdown("### 🔮 Coming Soon")
    pc1, pc2, pc3 = st.columns(3)
    for col, title, icon in [
        (pc1,"Match Score","🎯"),
        (pc2,"Decision Engine","⚖️"),
        (pc3,"Risk Analytics","📊"),
    ]:
        with col:
            st.markdown(f"""
            <div class="metric-card" style="opacity:.55">
              <div style="font-size:2rem">{icon}</div>
              <div style="font-weight:600;margin:8px 0 4px">{title}</div>
              <span class="badge badge-warn">COMING SOON</span>
            </div>""", unsafe_allow_html=True)

# ── Page 4: History ───────────────────────────────────────────────────────────
def page_history():
    st.markdown('<div class="sec-title">Job History</div>', unsafe_allow_html=True)
    r = api_get("/history/")
    if not r:
        st.error("API unreachable."); return
    jobs = r.json().get("jobs", [])
    if not jobs:
        st.info("No jobs found. Upload a video to get started."); return

    for j in jobs:
        col1, col2, col3, col4, col5 = st.columns([2,2,1,1,1])
        col1.write(f"`{j['video_id']}`")
        col2.write(j.get("filename","")[:30])
        col3.write(j.get("sport") or "—")
        col4.write(str(j.get("candidates_found",0)))
        col5.markdown(badge(j["status"]), unsafe_allow_html=True)
        if st.button(f"Load {j['video_id']}", key=f"hist_{j['video_id']}"):
            st.session_state.active_vid = j["video_id"]
            st.success(f"Active video set to `{j['video_id']}`")
        st.divider()

# ── Page 5: About ─────────────────────────────────────────────────────────────
def page_about():
    st.markdown('<div class="sec-title">About AntiGravity</div>', unsafe_allow_html=True)
    st.markdown("""
AntiGravity is a **Sports Content Discovery & Protection System** that automates
the detection of unauthorized use of sports footage across social media.

Upload your original video, provide metadata, and let AntiGravity search Reddit
for similar clips — returning structured results ready for rights enforcement.
    """)
    st.markdown("### 🔄 How It Works")
    for i, (icon, title, desc) in enumerate([
        ("📥","Upload","Submit your video file with sport, team, player and event metadata."),
        ("🔍","Discover","AntiGravity generates search queries and scrapes Reddit for candidates."),
        ("🎬","Analyze","Candidates are filtered, downloaded, and catalogued for review."),
        ("⚖️","Act","Results feed into rights enforcement workflows (future module)."),
    ], 1):
        st.markdown(f"**{i}. {icon} {title}** — {desc}")

    st.markdown("### 🛠 Tech Stack")
    st.markdown("""
| Layer | Technology |
|---|---|
| Frontend | Streamlit |
| Backend | FastAPI |
| Database | SQLite + SQLAlchemy |
| Scraper | PRAW (Reddit API) |
| Downloader | yt-dlp |
| Storage | Local filesystem |
    """)

    st.markdown("### 🗺 Roadmap")
    for item, done in [
        ("Upload intake + metadata", True), ("Keyword generation", True),
        ("Reddit scraping", True), ("Media filtering + download", True),
        ("OpenCV frame analysis", False), ("Perceptual hashing (pHash)", False),
        ("ML similarity scoring", False), ("Decision engine", False),
        ("Risk analytics dashboard", False), ("Cloud storage integration", False),
    ]:
        icon = "✅" if done else "🔲"
        status_txt = "Live" if done else "Future"
        st.markdown(f"""<div class="roadmap-item">{icon} {item} &nbsp; <span>{status_txt}</span></div>""",
                    unsafe_allow_html=True)

# ── Page 6: Settings ──────────────────────────────────────────────────────────
def page_settings():
    st.markdown('<div class="sec-title">Settings</div>', unsafe_allow_html=True)
    st.text_input("Username", value=st.session_state.username or "", disabled=True)
    st.text_input("API Base URL", value=API, disabled=True)
    st.markdown("### 🔌 Future Integrations")
    for item in ["YouTube Content ID API","DMCA Notification Service","AWS S3 Storage",
                 "Slack Alerts","Email Notifications"]:
        st.markdown(f"""<div class="roadmap-item">🔲 {item} &nbsp; <span>Future</span></div>""",
                    unsafe_allow_html=True)
    st.markdown("<br>", unsafe_allow_html=True)
    if st.button("🚪 Logout", use_container_width=True, key="btn_logout"):
        for k in ["token","username","active_vid"]:
            st.session_state[k] = None
        st.rerun()

# ─────────────────────────────────────────────────────────────────────────────
# MAIN ROUTER
# ─────────────────────────────────────────────────────────────────────────────
if not st.session_state.token:
    show_auth()
else:
    with st.sidebar:
        st.markdown("""
        <div style="padding:16px 0 24px;text-align:center">
          <div style="font-size:2rem">⚡</div>
          <div style="font-weight:700;color:#f1f5f9;font-size:1.1rem">AntiGravity</div>
          <div style="color:#64748b;font-size:.75rem">Sports Discovery</div>
        </div>
        """, unsafe_allow_html=True)

        page = st.radio("Navigation", [
            "🏠 Dashboard", "⬆️ Upload & Analyze", "🎬 Results",
            "📜 History", "ℹ️ About", "⚙️ Settings",
        ], key="nav")

        if st.session_state.active_vid:
            st.markdown(f"<div style='margin-top:20px;padding:10px;background:#0f1623;border-radius:8px;font-size:.78rem;color:#64748b'>Active:<br><b style='color:#60a5fa'>{st.session_state.active_vid}</b></div>", unsafe_allow_html=True)

    dispatch = {
        "🏠 Dashboard": page_dashboard,
        "⬆️ Upload & Analyze": page_upload,
        "🎬 Results": page_results,
        "📜 History": page_history,
        "ℹ️ About": page_about,
        "⚙️ Settings": page_settings,
    }
    dispatch[page]()
