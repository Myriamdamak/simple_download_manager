# Simple Download Manager (SDM)

A simplified, multi-threaded download manager built in Python with a Streamlit UI — inspired by IDM and XDM.

---

## Quick Start

```bash
pip install -r requirements.txt
streamlit run app.py
```

---

## Architecture

SDM follows a **Layered Architecture** with three clear layers:

```
┌─────────────────────────────────────────────┐
│               UI Layer (app.py)             │  Streamlit web interface
├─────────────────────────────────────────────┤
│          Core Layer (downloader.py)         │  Business logic & orchestration
│  ┌─────────────┐  ┌──────────────────────┐  │
│  │DownloadMgr  │  │   DownloadTask       │  │
│  │ (registry)  │  │ (state + control)    │  │
│  └─────────────┘  └──────────────────────┘  │
│  ┌──────────────────────────────────────┐   │
│  │     Thread Pool (per download)       │   │
│  │  Worker  Worker  Worker  Worker      │   │
│  │   [seg0] [seg1]  [seg2]  [seg3]     │   │
│  └──────────────────────────────────────┘   │
├─────────────────────────────────────────────┤
│         Persistence Layer                   │  JSON history file
└─────────────────────────────────────────────┘
```

---

## Components

### 1. UI Layer — `app.py`

The Streamlit frontend. Reads state from `DownloadManager` and renders it on each refresh cycle. Provides:

- Form to submit new download URLs with configurable threads, retries, and save path
- Per-task cards showing status, progress bar, speed, ETA, file size
- Action buttons: Pause, Resume, Cancel, Remove, Retry
- Status filter and summary metrics
- Auto-refresh every 2 seconds while active downloads exist

The UI never owns download logic — it only calls manager methods and reads task state.

---

### 2. Download Manager Core — `downloader.py`

#### `DownloadManager`
The central registry. Holds a dictionary of all `DownloadTask` objects. Responsible for:
- Adding and removing tasks
- Spawning background threads to run downloads
- Delegating pause/resume/cancel signals to individual tasks
- Loading and saving history to `download_history.json`

#### `DownloadTask`
A dataclass representing a single download job. Holds all mutable state:
- URL, filename, save directory
- Status (`PENDING`, `DOWNLOADING`, `PAUSED`, `COMPLETED`, `FAILED`, `CANCELLED`)
- `downloaded` bytes counter (updated atomically via a `threading.Lock`)
- Real-time `speed` (bytes/sec) and `eta` (seconds)
- A `threading.Event` for pause control (`_pause_event`) — workers block on `.wait()` when cleared
- A `threading.Event` for cancellation (`_cancel_event`) — workers check this between chunks

#### Thread Controller — `run_download()`
Orchestrates the download lifecycle:
1. Sends an HTTP HEAD request to determine `Content-Length` and `Accept-Ranges` support
2. If the server supports range requests and more than one thread is requested, splits the file into N equal byte segments
3. Spawns one `threading.Thread` per segment, each running `_download_segment()`
4. Tracks speed and ETA in a polling loop while threads are alive
5. After all threads finish, calls `_merge_segments()` to assemble the final file

#### Segment Downloader Workers — `_download_segment()`
Each worker:
- Sends an HTTP GET request with a `Range: bytes=start-end` header
- Streams the response in 64 KB chunks
- Checks `_cancel_event` and blocks on `_pause_event` between chunks — enabling pause/resume without killing the thread
- Writes its chunk to a temporary `.partN` file
- Retries on failure with exponential backoff (up to `max_retries` attempts)

#### File Assembler — `_merge_segments()`
After all workers complete successfully, reads each `.partN` file in order and writes them sequentially into the final output file, then deletes the part files.

#### Persistence Module
`DownloadManager` serializes all task metadata to `download_history.json` after each download completes or fails. On startup, it reloads completed, failed, and cancelled entries so history survives application restarts. Active downloads that were interrupted are not replayed automatically (would require resume-from-offset support).

---

## Communication Mechanism

All communication between components is **in-process** using Python threading primitives:

| Mechanism | Purpose |
|---|---|
| `threading.Thread` | One thread per segment per download |
| `threading.Event` | Pause and cancel signalling to worker threads |
| `threading.Lock` | Atomic update of the shared `downloaded` byte counter |
| Shared object state | UI reads `DownloadTask` fields directly (no IPC needed) |
| HTTP Range requests | Segmented downloading from remote servers |
| JSON file | Persisting history across process restarts |

---

## Thread Model

```
Main Thread (Streamlit)
    │
    └─► DownloadManager.start(task_id)
            │
            └─► threading.Thread → run_download(task)
                    │
                    ├─► threading.Thread → _download_segment(task, seg0)
                    ├─► threading.Thread → _download_segment(task, seg1)
                    ├─► threading.Thread → _download_segment(task, seg2)
                    └─► threading.Thread → _download_segment(task, seg3)
                    │         (all workers run concurrently)
                    │
                    └─► _merge_segments(task)  [after all workers join]
```

Each download spawns one coordinator thread plus N segment worker threads. The coordinator blocks until all workers finish, then merges parts and updates the final status. The UI thread is never blocked.

---

## Evaluation Criteria Mapping

| Criterion | Implementation |
|---|---|
| **Architecture design** | Layered architecture with clear separation of UI, core, and persistence |
| **Correct implementation** | Full download lifecycle: HEAD → segment → concurrent fetch → merge |
| **Multithreading efficiency** | N threads per download using `threading.Thread`; pause/resume via `Event` |
| **Code quality** | Dataclasses, type hints, modular functions, atomic counter updates |
| **Report & explanation** | This document |

---


