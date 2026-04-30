import os
import time
import uuid
import streamlit as st
from downloader import DownloadManager, DownloadTask, DownloadStatus

st.set_page_config(
    page_title="Simple Download Manager",
    page_icon="⬇️",
    layout="wide",
)

# Custom CSS 
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;700&family=Syne:wght@400;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Syne', sans-serif;
}
code, .stCode { font-family: 'JetBrains Mono', monospace; }

/* Dark industrial theme */
[data-testid="stAppViewContainer"] {
    background: #0d0f14;
    color: #e8eaf0;
}
[data-testid="stSidebar"] {
    background: #111318;
    border-right: 1px solid #1e2230;
}
[data-testid="stHeader"] { background: transparent; }

h1, h2, h3 { font-family: 'Syne', sans-serif; font-weight: 800; }

/* Cards */
.dl-card {
    background: #13161f;
    border: 1px solid #1e2230;
    border-radius: 8px;
    padding: 16px 20px;
    margin-bottom: 12px;
    position: relative;
}
.dl-card.completed { border-left: 3px solid #22c55e; }
.dl-card.downloading { border-left: 3px solid #3b82f6; }
.dl-card.paused { border-left: 3px solid #f59e0b; }
.dl-card.failed { border-left: 3px solid #ef4444; }
.dl-card.cancelled { border-left: 3px solid #6b7280; }
.dl-card.pending { border-left: 3px solid #8b5cf6; }

.dl-filename { font-weight: 700; font-size: 0.95rem; color: #f0f2ff; margin-bottom: 4px; }
.dl-url { font-size: 0.72rem; color: #555d78; margin-bottom: 10px; font-family: 'JetBrains Mono'; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 90%; }
.dl-meta { display: flex; gap: 18px; font-size: 0.78rem; color: #8892b0; margin-top: 8px; flex-wrap: wrap; }
.dl-meta span { display: flex; align-items: center; gap: 4px; }
.status-badge {
    display: inline-block;
    padding: 2px 10px;
    border-radius: 4px;
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
}
.badge-completed { background: #14532d; color: #22c55e; }
.badge-downloading { background: #1e3a5f; color: #60a5fa; }
.badge-paused { background: #451a03; color: #fbbf24; }
.badge-failed { background: #450a0a; color: #f87171; }
.badge-cancelled { background: #1c1c1c; color: #9ca3af; }
.badge-pending { background: #2e1065; color: #a78bfa; }

/* Inputs */
.stTextInput > div > div > input {
    background: #1a1d28 !important;
    border: 1px solid #2a2f45 !important;
    border-radius: 6px !important;
    color: #e8eaf0 !important;
    font-family: 'JetBrains Mono', monospace !important;
    font-size: 0.85rem !important;
}
.stNumberInput > div > div > input {
    background: #1a1d28 !important;
    border: 1px solid #2a2f45 !important;
    color: #e8eaf0 !important;
}

/* Progress bar */
.stProgress > div > div > div > div {
    background: linear-gradient(90deg, #3b82f6, #8b5cf6) !important;
    border-radius: 4px !important;
}
.stProgress > div > div > div {
    background: #1a1d28 !important;
    border-radius: 4px !important;
}

/* Buttons */
.stButton > button {
    background: #1a1d28;
    color: #8892b0;
    border: 1px solid #2a2f45;
    border-radius: 5px;
    font-family: 'Syne', sans-serif;
    font-size: 0.8rem;
    font-weight: 700;
    padding: 4px 14px;
    transition: all 0.15s;
}
.stButton > button:hover {
    background: #22273a;
    color: #e8eaf0;
    border-color: #3b82f6;
}

/* Primary add button */
div[data-testid="column"] .stButton > button:has-text("Add") {
    background: #1d3461;
    color: #60a5fa;
    border-color: #3b82f6;
}

/* Section headers */
.section-title {
    font-family: 'Syne', sans-serif;
    font-weight: 800;
    font-size: 0.72rem;
    letter-spacing: 0.12em;
    text-transform: uppercase;
    color: #555d78;
    margin: 20px 0 10px;
    border-bottom: 1px solid #1e2230;
    padding-bottom: 6px;
}

/* Metric */
[data-testid="metric-container"] {
    background: #13161f;
    border: 1px solid #1e2230;
    border-radius: 8px;
    padding: 12px 16px;
}
[data-testid="stMetricLabel"] { color: #555d78 !important; font-size: 0.75rem !important; }
[data-testid="stMetricValue"] { color: #e8eaf0 !important; font-size: 1.4rem !important; font-weight: 800 !important; }

/* Empty state */
.empty-state {
    text-align: center;
    padding: 60px 20px;
    color: #2a2f45;
    font-size: 0.9rem;
}
.empty-icon { font-size: 3rem; margin-bottom: 12px; }

/* Expander */
[data-testid="stExpander"] {
    background: #13161f;
    border: 1px solid #1e2230;
    border-radius: 8px;
}
</style>
""", unsafe_allow_html=True)



if "manager" not in st.session_state:
    st.session_state.manager = DownloadManager()

manager: DownloadManager = st.session_state.manager


def fmt_size(b: int) -> str:
    if b <= 0:
        return "—"
    for unit in ("B", "KB", "MB", "GB"):
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} TB"


def fmt_speed(bps: float) -> str:
    if bps <= 0:
        return "—"
    return fmt_size(int(bps)) + "/s"


def fmt_eta(sec: float) -> str:
    if sec <= 0 or sec > 86400:
        return "—"
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


def badge(status: DownloadStatus) -> str:
    cls = status.name.lower()
    return f'<span class="status-badge badge-{cls}">{status.value}</span>'


def status_icon(status: DownloadStatus) -> str:
    return {
        DownloadStatus.PENDING: "🟣",
        DownloadStatus.DOWNLOADING: "🔵",
        DownloadStatus.PAUSED: "🟡",
        DownloadStatus.COMPLETED: "🟢",
        DownloadStatus.FAILED: "🔴",
        DownloadStatus.CANCELLED: "⚫",
    }.get(status, "⚪")


# Sidebar: 
with st.sidebar:
    st.markdown("## ⬇️ SDM")
    st.markdown("<div style='color:#555d78;font-size:0.78rem;margin-bottom:20px;'>Simple Download Manager</div>", unsafe_allow_html=True)

    st.markdown('<div class="section-title">New Download</div>', unsafe_allow_html=True)

    url_input = st.text_input("URL", placeholder="https://example.com/file.zip", label_visibility="collapsed")

    col1, col2 = st.columns(2)
    with col1:
        threads_input = st.number_input("Threads", min_value=1, max_value=16, value=4, step=1)
    with col2:
        retries_input = st.number_input("Retries", min_value=0, max_value=10, value=3, step=1)

    save_dir = st.text_input("Save to", value=os.path.expanduser("~/Downloads"), label_visibility="visible")
    custom_name = st.text_input("Filename (optional)", placeholder="leave blank to auto-detect", label_visibility="visible")

    if st.button("➕ Add & Start Download", use_container_width=True):
        if url_input.strip():
            raw_url = url_input.strip()
            if custom_name.strip():
                fname = custom_name.strip()
            else:
                fname = raw_url.split("?")[0].rstrip("/").split("/")[-1] or f"download_{uuid.uuid4().hex[:6]}"

            task = DownloadTask(
                id=uuid.uuid4().hex,
                url=raw_url,
                filename=fname,
                save_dir=save_dir.strip() or ".",
                num_threads=int(threads_input),
                max_retries=int(retries_input),
            )
            manager.add(task)
            manager.start(task.id)
            st.success(f"Started: {fname}")
            time.sleep(0.3)
            st.rerun()
        else:
            st.warning("Please enter a URL.")

    st.markdown("---")
    st.markdown('<div class="section-title">Filter</div>', unsafe_allow_html=True)
    filter_status = st.selectbox(
        "Show",
        ["All", "Downloading", "Paused", "Completed", "Failed", "Cancelled", "Pending"],
        label_visibility="collapsed",
    )

    auto_refresh = st.checkbox("Auto-refresh (2s)", value=True)


#  Main area 
st.markdown("# Simple Download Manager")

all_tasks = manager.get_all()
active = [t for t in all_tasks if t.status == DownloadStatus.DOWNLOADING]
completed = [t for t in all_tasks if t.status == DownloadStatus.COMPLETED]
failed = [t for t in all_tasks if t.status == DownloadStatus.FAILED]
total_downloaded = sum(t.downloaded for t in all_tasks)

mc1, mc2, mc3, mc4 = st.columns(4)
mc1.metric("Total Downloads", len(all_tasks))
mc2.metric("Active", len(active))
mc3.metric("Completed", len(completed))
mc4.metric("Data Downloaded", fmt_size(total_downloaded))

st.markdown("")

# Filter tasks
filtered = all_tasks
if filter_status != "All":
    target = DownloadStatus(filter_status)
    filtered = [t for t in all_tasks if t.status == target]


filtered.sort(key=lambda t: (
    0 if t.status == DownloadStatus.DOWNLOADING else
    1 if t.status == DownloadStatus.PAUSED else
    2 if t.status == DownloadStatus.PENDING else
    3,
    -t.start_time
))

if not filtered:
    st.markdown("""
    <div class="empty-state">
        <div class="empty-icon">📭</div>
        <div>No downloads here. Add one from the sidebar.</div>
    </div>
    """, unsafe_allow_html=True)
else:
    st.markdown(f'<div class="section-title">{filter_status} Downloads — {len(filtered)}</div>', unsafe_allow_html=True)

    for task in filtered:
        status_cls = task.status.name.lower()

        with st.container():
            st.markdown(f"""
            <div class="dl-card {status_cls}">
                <div style="display:flex;justify-content:space-between;align-items:flex-start;">
                    <div style="flex:1;min-width:0;">
                        <div class="dl-filename">{status_icon(task.status)} {task.filename}</div>
                        <div class="dl-url">{task.url}</div>
                    </div>
                    <div>{badge(task.status)}</div>
                </div>
            </div>
            """, unsafe_allow_html=True)

            # Progress bar for active/paused
            if task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PAUSED):
                st.progress(task.progress / 100)
                m1, m2, m3, m4 = st.columns(4)
                m1.markdown(f"**{task.progress:.1f}%**")
                m2.markdown(f"⬇ {fmt_size(task.downloaded)} / {fmt_size(task.total_size)}")
                m3.markdown(f"🚀 {fmt_speed(task.speed)}")
                m4.markdown(f"⏱ ETA {fmt_eta(task.eta)}")
            elif task.status == DownloadStatus.COMPLETED:
                st.progress(1.0)
                duration = (task.end_time or time.time()) - task.start_time
                avg_speed = task.downloaded / duration if duration > 0 else 0
                c1, c2, c3 = st.columns(3)
                c1.markdown(f"✅ {fmt_size(task.total_size)}")
                c2.markdown(f"⏱ {fmt_eta(duration)}")
                c3.markdown(f"📁 `{task.filepath}`")
            elif task.status == DownloadStatus.FAILED:
                st.error(f"Error: {task.error or 'Unknown error'}")
            elif task.status == DownloadStatus.PENDING:
                st.progress(0.0)

            # Action buttons
            btn_cols = st.columns([1, 1, 1, 1, 4])
            with btn_cols[0]:
                if task.status == DownloadStatus.DOWNLOADING:
                    if st.button("⏸ Pause", key=f"pause_{task.id}"):
                        manager.pause(task.id)
                        st.rerun()
                elif task.status == DownloadStatus.PAUSED:
                    if st.button("▶ Resume", key=f"resume_{task.id}"):
                        manager.resume(task.id)
                        st.rerun()

            with btn_cols[1]:
                if task.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PAUSED, DownloadStatus.PENDING):
                    if st.button("✖ Cancel", key=f"cancel_{task.id}"):
                        manager.cancel(task.id)
                        st.rerun()

            with btn_cols[2]:
                if st.button("🗑 Remove", key=f"remove_{task.id}"):
                    manager.cancel(task.id)
                    manager.remove(task.id)
                    st.rerun()

            with btn_cols[3]:
                if task.status == DownloadStatus.FAILED:
                    if st.button("🔄 Retry", key=f"retry_{task.id}"):
                        new_task = DownloadTask(
                            id=uuid.uuid4().hex,
                            url=task.url,
                            filename=task.filename,
                            save_dir=task.save_dir,
                            num_threads=task.num_threads,
                            max_retries=task.max_retries,
                        )
                        manager.remove(task.id)
                        manager.add(new_task)
                        manager.start(new_task.id)
                        st.rerun()

            st.markdown("<div style='margin-bottom:4px'></div>", unsafe_allow_html=True)

if auto_refresh and any(t.status in (DownloadStatus.DOWNLOADING, DownloadStatus.PENDING) for t in all_tasks):
    time.sleep(2)
    st.rerun()
