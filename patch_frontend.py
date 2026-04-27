"""patch_frontend.py — Replace page_upload() in frontend/app.py"""
import sys

path = r'd:\reddit_scraper\frontend\app.py'
with open(path, 'rb') as f:
    raw = f.read()

# Normalise to LF for reliable matching, will write back as-is
content = raw.decode('utf-8').replace('\r\n', '\n')

# Locate the page_upload function using reliable boundary markers
START_MARKER = '\ndef page_upload():'
END_MARKER   = '\n# ── Page 3:'

start = content.find(START_MARKER)
end   = content.find(END_MARKER, start)

print(f'start={start} end={end}', file=sys.stderr)
if start == -1 or end == -1:
    # Try alternate marker (HTML entity variant)
    END_MARKER = '\n# \u2500\u2500 Page 3:'
    end = content.find(END_MARKER, start)
    print(f'retry end={end}', file=sys.stderr)
if start == -1 or end == -1:
    raise RuntimeError(f'Markers not found: start={start} end={end}')

NEW_FUNC = r'''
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
                    d = r.json()
                    st.session_state.active_vid = d["video_id"]
                    st.success(f"Uploaded! video_id = `{d['video_id']}`")
                else:
                    st.error(r.json().get("detail", "Upload failed."))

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

'''

new_content = content[:start] + NEW_FUNC + content[end:]
with open(path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(new_content)

print(f"Done. Original={len(content)} New={len(new_content)} start={start} end={end}")

