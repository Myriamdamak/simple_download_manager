import os
import time
import threading
import requests
from enum import Enum
from dataclasses import dataclass, field
from typing import Optional
import json


class DownloadStatus(Enum):
    PENDING = "Pending"
    DOWNLOADING = "Downloading"
    PAUSED = "Paused"
    COMPLETED = "Completed"
    FAILED = "Failed"
    CANCELLED = "Cancelled"


@dataclass
class SegmentInfo:
    index: int
    start: int
    end: int
    downloaded: int = 0
    done: bool = False


@dataclass
class DownloadTask:
    id: str
    url: str
    filename: str
    save_dir: str
    num_threads: int = 4
    max_retries: int = 3

    status: DownloadStatus = DownloadStatus.PENDING
    total_size: int = 0
    downloaded: int = 0
    speed: float = 0.0
    eta: float = 0.0
    error: str = ""
    start_time: float = field(default_factory=time.time)
    end_time: Optional[float] = None
    segments: list = field(default_factory=list)

    _pause_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _cancel_event: threading.Event = field(default_factory=threading.Event, repr=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self):
        self._pause_event.set()  

    @property
    def progress(self) -> float:
        if self.total_size == 0:
            return 0.0
        return min(self.downloaded / self.total_size * 100, 100.0)

    @property
    def filepath(self) -> str:
        return os.path.join(self.save_dir, self.filename)

    def pause(self):
        self._pause_event.clear()
        self.status = DownloadStatus.PAUSED

    def resume(self):
        self._pause_event.set()
        self.status = DownloadStatus.DOWNLOADING

    def cancel(self):
        self._cancel_event.set()
        self._pause_event.set()
        self.status = DownloadStatus.CANCELLED

    def add_downloaded(self, amount: int):
        with self._lock:
            self.downloaded += amount


def _download_segment(task: DownloadTask, seg: SegmentInfo, retries: int):
    headers = {"Range": f"bytes={seg.start + seg.downloaded}-{seg.end}"}
    attempt = 0
    while attempt <= retries:
        try:
            resp = requests.get(task.url, headers=headers, stream=True, timeout=30)
            resp.raise_for_status()
            tmp_path = task.filepath + f".part{seg.index}"
            mode = "ab" if seg.downloaded > 0 else "wb"
            with open(tmp_path, mode) as f:
                for chunk in resp.iter_content(chunk_size=65536):
                    if task._cancel_event.is_set():
                        return
                    task._pause_event.wait()
                    if task._cancel_event.is_set():
                        return
                    if chunk:
                        f.write(chunk)
                        seg.downloaded += len(chunk)
                        task.add_downloaded(len(chunk))
            seg.done = True
            return
        except Exception as e:
            attempt += 1
            if attempt > retries:
                task.error = str(e)
                task.status = DownloadStatus.FAILED
                return
            time.sleep(2 ** attempt)


def _merge_segments(task: DownloadTask):
    with open(task.filepath, "wb") as out:
        for seg in task.segments:
            part = task.filepath + f".part{seg.index}"
            if os.path.exists(part):
                with open(part, "rb") as f:
                    out.write(f.read())
                os.remove(part)


def run_download(task: DownloadTask):
    os.makedirs(task.save_dir, exist_ok=True)
    try:
        
        resp = requests.head(task.url, timeout=15, allow_redirects=True)
        resp.raise_for_status()
        total = int(resp.headers.get("Content-Length", 0))
        task.total_size = total
        supports_range = "bytes" in resp.headers.get("Accept-Ranges", "")

        task.status = DownloadStatus.DOWNLOADING
        task.start_time = time.time()

        if total == 0 or not supports_range or task.num_threads == 1:
            # Single-threaded fallback
            seg = SegmentInfo(0, 0, total - 1 if total > 0 else 0)
            task.segments = [seg]
            _download_segment(task, seg, task.max_retries)
            if task.status not in (DownloadStatus.CANCELLED, DownloadStatus.FAILED):
                # rename part0 to final
                part = task.filepath + ".part0"
                if os.path.exists(part):
                    os.rename(part, task.filepath)
        else:
            # Multi-threaded segmented download
            seg_size = total // task.num_threads
            task.segments = []
            for i in range(task.num_threads):
                start = i * seg_size
                end = (start + seg_size - 1) if i < task.num_threads - 1 else total - 1
                task.segments.append(SegmentInfo(i, start, end))

            threads = []
            for seg in task.segments:
                t = threading.Thread(target=_download_segment, args=(task, seg, task.max_retries), daemon=True)
                threads.append(t)
                t.start()

            # Speed tracker
            prev_dl = 0
            prev_time = time.time()
            while any(t.is_alive() for t in threads):
                if task._cancel_event.is_set():
                    break
                time.sleep(0.5)
                now = time.time()
                elapsed = now - prev_time
                if elapsed > 0:
                    task.speed = (task.downloaded - prev_dl) / elapsed
                    prev_dl = task.downloaded
                    prev_time = now
                    remaining = task.total_size - task.downloaded
                    task.eta = remaining / task.speed if task.speed > 0 else 0

            for t in threads:
                t.join()

            if task.status not in (DownloadStatus.CANCELLED, DownloadStatus.FAILED):
                _merge_segments(task)

        if task.status not in (DownloadStatus.CANCELLED, DownloadStatus.FAILED):
            task.status = DownloadStatus.COMPLETED
            task.end_time = time.time()
            task.speed = 0.0
            task.eta = 0.0

    except Exception as e:
        task.error = str(e)
        task.status = DownloadStatus.FAILED


class DownloadManager:
    HISTORY_FILE = "download_history.json"

    def __init__(self):
        self.tasks: dict[str, DownloadTask] = {}
        self._lock = threading.Lock()
        self._load_history()

    def add(self, task: DownloadTask):
        with self._lock:
            self.tasks[task.id] = task

    def start(self, task_id: str):
        task = self.tasks.get(task_id)
        if task and task.status in (DownloadStatus.PENDING,):
            t = threading.Thread(target=self._run_and_save, args=(task,), daemon=True)
            t.start()

    def _run_and_save(self, task: DownloadTask):
        run_download(task)
        self._save_history()

    def pause(self, task_id: str):
        task = self.tasks.get(task_id)
        if task and task.status == DownloadStatus.DOWNLOADING:
            task.pause()

    def resume(self, task_id: str):
        task = self.tasks.get(task_id)
        if task and task.status == DownloadStatus.PAUSED:
            task.resume()

    def cancel(self, task_id: str):
        task = self.tasks.get(task_id)
        if task:
            task.cancel()

    def remove(self, task_id: str):
        with self._lock:
            self.tasks.pop(task_id, None)
        self._save_history()

    def get_all(self) -> list[DownloadTask]:
        return list(self.tasks.values())

    def _save_history(self):
        records = []
        for t in self.tasks.values():
            records.append({
                "id": t.id,
                "url": t.url,
                "filename": t.filename,
                "save_dir": t.save_dir,
                "status": t.status.value,
                "total_size": t.total_size,
                "downloaded": t.downloaded,
                "start_time": t.start_time,
                "end_time": t.end_time,
                "error": t.error,
            })
        try:
            with open(self.HISTORY_FILE, "w") as f:
                json.dump(records, f, indent=2)
        except Exception:
            pass

    def _load_history(self):
        if not os.path.exists(self.HISTORY_FILE):
            return
        try:
            with open(self.HISTORY_FILE) as f:
                records = json.load(f)
            for r in records:
                status = DownloadStatus(r.get("status", "Failed"))
                if status in (DownloadStatus.COMPLETED, DownloadStatus.FAILED, DownloadStatus.CANCELLED):
                    task = DownloadTask(
                        id=r["id"],
                        url=r["url"],
                        filename=r["filename"],
                        save_dir=r["save_dir"],
                    )
                    task.status = status
                    task.total_size = r.get("total_size", 0)
                    task.downloaded = r.get("downloaded", 0)
                    task.start_time = r.get("start_time", time.time())
                    task.end_time = r.get("end_time")
                    task.error = r.get("error", "")
                    self.tasks[task.id] = task
        except Exception:
            pass
