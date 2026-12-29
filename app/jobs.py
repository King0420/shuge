"""Download queue: downloads directly from the CDN, with the CLI as a fallback."""

from __future__ import annotations

import json
import queue
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path

from . import downloader, zlibcli
from .zlibcli import PROGRESS_RE, BYTES_RE, Zlib, ZlibError, clean_text


def fmt_mb(value: int | float) -> str:
    if not value:
        return ""
    mb = float(value) / 1048576
    return f"{mb:.2f}" if mb < 1 else f"{mb:.1f}"


class Job:
    def __init__(self, book: dict, directory: Path, *, weread: bool):
        self.id = uuid.uuid4().hex[:12]
        self.book = book
        self.directory = directory
        self.weread = weread
        self.status = "queued"  # queued | running | done | failed | canceled
        self.percent: float | None = None
        self.mb_done: str = ""
        self.mb_total: str = ""
        self.speed: float = 0.0  # bytes per second
        self.eta: float | None = None  # seconds
        self.path: str = ""
        self.error: str = ""
        self.detail: str = ""
        self.note: str = ""
        self.created = time.time()
        self.finished: float | None = None
        self._proc: subprocess.Popen | None = None
        self._cancel = False

    def snapshot(self) -> dict:
        book = self.book
        return {
            "id": self.id,
            "book_id": book.get("id", ""),
            "title": book.get("name", ""),
            "authors": book.get("authors", []),
            "cover": book.get("cover", ""),
            "extension": book.get("extension", ""),
            "size": book.get("size", ""),
            "status": self.status,
            "percent": self.percent,
            "mb_done": self.mb_done,
            "mb_total": self.mb_total,
            "speed": self.speed,
            "eta": self.eta,
            "path": self.path,
            "error": self.error,
            "detail": self.detail,
            "note": self.note,
            "created": self.created,
            "finished": self.finished,
        }


class DownloadManager:
    def __init__(self, cli: Zlib, prefs_provider, notify):
        self.cli = cli
        self.prefs = prefs_provider
        self.notify = notify  # callable(event_dict) used to push updates to the UI
        self.jobs: dict[str, Job] = {}
        self.order: list[str] = []
        self._lock = threading.Lock()
        self._queue: queue.Queue[Job] = queue.Queue()
        self._workers = [
            threading.Thread(target=self._worker, name=f"dl-{i}", daemon=True) for i in range(2)
        ]
        for worker in self._workers:
            worker.start()

    # ------------------------------------------------------------------ public
    def add(self, book: dict, directory: str, *, weread: bool = False) -> dict:
        target = Path(directory).expanduser()
        job = Job(book, target, weread=weread)
        with self._lock:
            self.jobs[job.id] = job
            self.order.insert(0, job.id)
        self._queue.put(job)
        self._emit(job)
        return job.snapshot()

    def cancel(self, job_id: str) -> None:
        job = self.jobs.get(job_id)
        if not job or job.status in ("done", "failed", "canceled"):
            return
        job._cancel = True
        proc = job._proc
        if proc and proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        elif job.status == "queued":
            job.status = "canceled"
            job.finished = time.time()
            self._emit(job)

    def clear_finished(self) -> None:
        with self._lock:
            for job_id in list(self.order):
                job = self.jobs[job_id]
                if job.status in ("done", "failed", "canceled"):
                    self.order.remove(job_id)
                    self.jobs.pop(job_id, None)

    def snapshot(self) -> list[dict]:
        with self._lock:
            ids = list(self.order)
        return [self.jobs[i].snapshot() for i in ids if i in self.jobs]

    # ------------------------------------------------------------------ worker
    def _worker(self) -> None:
        while True:
            job = self._queue.get()
            try:
                if job.status == "canceled":
                    continue
                self._run(job)
            except Exception as exc:  # never let a worker die
                job.status = "failed"
                job.error = f"下载器异常：{exc}"
                job.finished = time.time()
                self._emit(job)

    def _run(self, job: Job) -> None:
        if job._cancel:
            job.status = "canceled"
            job.finished = time.time()
            self._emit(job)
            return

        prefs = self.prefs()
        job.status = "running"
        job.note = "准备下载"
        self._emit(job)

        try:
            job.directory.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            job.status = "failed"
            job.error = f"无法使用下载文件夹：{exc}"
            job.finished = time.time()
            self._emit(job)
            return

        tmp_dir = job.directory / f".shuge-{job.id}"
        try:
            # 内置下载器不会自己建目录，缺了这一层它连 .part 文件都写不出来。
            tmp_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            job.status = "failed"
            job.error = f"无法创建下载临时目录：{exc}"
            job.finished = time.time()
            self._emit(job)
            return

        # 优先直连下载：省掉内核对镜像的逐个探测，进度按字节实时刷新。
        try:
            self._run_direct(job, prefs, tmp_dir)
            return
        except downloader.Cancelled:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            job.status = "canceled"
            job.finished = time.time()
            job.note = ""
            self._emit(job)
            return
        except Exception as exc:
            job.detail = f"直连失败：{exc}"
            shutil.rmtree(tmp_dir, ignore_errors=True)
            try:
                tmp_dir.mkdir(parents=True, exist_ok=True)
            except OSError as mkdir_exc:
                job.status = "failed"
                job.error = f"无法创建下载临时目录：{mkdir_exc}"
                job.finished = time.time()
                self._emit(job)
                return
            job.percent = None
            job.speed = 0.0
            job.eta = None
            job.note = "正在用备用方式下载"
            self._emit(job)

        self._run_cli(job, prefs, tmp_dir)

    # ------------------------------------------------------------------ direct
    def _run_direct(self, job: Job, prefs: dict, tmp_dir: Path) -> None:
        session = downloader.load_session()
        domains = []
        for candidate in (prefs.get("domain", ""), session.get("domain", "")):
            if candidate and candidate.rstrip("/") not in domains:
                domains.append(candidate.rstrip("/"))

        gate = {"last": 0.0}

        def phase(kind: str) -> None:
            if kind == "link":
                job.note = "正在获取下载链接"
                job.percent = None
            elif kind == "retry":
                job.note = "网络有点慢，正在重试"
            else:
                job.note = "正在下载"
                job.percent = 0.0
            job.speed = 0.0
            job.eta = None
            self._emit(job)

        def progress(done: int, total: int, speed: float, _elapsed: float) -> None:
            job.mb_done = fmt_mb(done)
            job.mb_total = fmt_mb(total) if total else ""
            job.percent = round(done * 100.0 / total, 1) if total else None
            job.speed = speed
            job.eta = (total - done) / speed if (total and speed > 0) else None
            now = time.time()
            if now - gate["last"] >= 0.2:
                gate["last"] = now
                self._emit(job)

        produced = downloader.fetch(
            session,
            job.book,
            tmp_dir,
            proxy=prefs.get("proxy", ""),
            domains=domains,
            on_progress=progress,
            is_cancelled=lambda: job._cancel,
            on_phase=phase,
        )
        final_path = self._place(job, produced)

        job.percent = 100.0
        job.speed = 0.0
        job.eta = 0.0
        job.mb_total = job.mb_total or fmt_mb(produced.stat().st_size)
        job.mb_done = job.mb_total
        job.path = str(final_path)
        job.status = "done"
        job.note = ""
        job.finished = time.time()
        self._emit(job)

        if job.weread:
            job.note = "正在导入微信读书"
            self._emit(job)
            ok, reason = self._import_weread(final_path)
            job.note = "已导入微信读书" if ok else f"微信读书导入失败：{reason}"
            self._emit(job)

    def _place(self, job: Job, produced: Path) -> Path:
        final_path = produced
        if produced.is_file():
            final_path = self._unique(job.directory / produced.name)
            try:
                shutil.move(str(produced), str(final_path))
            except OSError as exc:
                raise RuntimeError(f"文件已下载，但移动到下载文件夹失败：{exc}") from exc
        if produced.parent.name.startswith(".shuge-"):
            shutil.rmtree(produced.parent, ignore_errors=True)
        return final_path

    def _import_weread(self, path: Path) -> tuple[bool, str]:
        try:
            code, out, err = self.cli.run(
                ["weread", "import", str(path), "--json"], timeout=300
            )
        except ZlibError as exc:
            return False, exc.message
        if code != 0:
            return False, zlibcli.weread_hint(err or out)
        return True, ""

    # --------------------------------------------------------------------- cli
    def _run_cli(self, job: Job, prefs: dict, tmp_dir: Path) -> None:
        args = ["download", job.book.get("id", ""), "--json", "--dir", str(tmp_dir)]
        if job.weread:
            args.append("--send-to-weread")

        try:
            proc = self.cli.popen(args, domain=prefs.get("domain", ""), proxy=prefs.get("proxy", ""))
        except OSError as exc:
            job.status = "failed"
            job.error = f"无法启动下载组件：{exc}"
            job.finished = time.time()
            self._emit(job)
            return

        job._proc = proc
        stdout_chunks: list[str] = []
        reader = threading.Thread(target=lambda: stdout_chunks.append(proc.stdout.read() if proc.stdout else ""), daemon=True)
        reader.start()

        # Keep the tail of stderr so a failure can be explained instead of
        # collapsing into "错误码 1". Progress lines are noise, skip them.
        stderr_tail: list[str] = []

        for raw_line in proc.stderr or []:
            line = clean_text(raw_line).strip()
            if not line:
                continue
            match = PROGRESS_RE.search(line)
            if match:
                job.percent = min(100.0, float(match.group(1)))
                job.mb_done, job.mb_total = match.group(2), match.group(3)
                if job.note in ("正在获取下载链接", "正在用备用方式下载"):
                    job.note = "下载中"
            else:
                single = BYTES_RE.match(line)
                if single:
                    job.mb_done = single.group(1)
                    job.percent = None
                else:
                    stderr_tail.append(line)
                    del stderr_tail[:-40]
                    if line.startswith("Downloading:"):
                        job.note = "正在获取下载链接"
                    elif line.startswith("Warning"):
                        job.note = line
            self._emit(job)

        code = proc.wait()
        reader.join(timeout=5)

        if job._cancel:
            job.status = "canceled"
            shutil.rmtree(tmp_dir, ignore_errors=True)
            job.finished = time.time()
            self._emit(job)
            return

        payload = None
        raw_out = (stdout_chunks[0] if stdout_chunks else "") or ""
        for line in raw_out.splitlines():
            line = line.strip()
            if line.startswith("{"):
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    payload = None

        # 内核把「发送到微信读书失败」也算成非零退出，可书其实已经下好了：
        # 只要结果里有真实文件就先把文件留住，不能连下载成果一起删掉。
        salvaged = Path(payload.get("path") or "") if isinstance(payload, dict) else None
        if salvaged is not None and not salvaged.is_file():
            salvaged = None

        if salvaged is None:
            err_text = "\n".join(stderr_tail)
            text = err_text or raw_out
            job.status = "failed"
            if "weread" in text.lower():
                job.error = "微信读书拒绝了导入，文件也没能留下：" + zlibcli.weread_hint(text)
            else:
                job.error = zlibcli.humanize(text, code)
            job.detail = clean_text(text)[-1200:].strip()
            job.note = "可在「设置 → 网络」里换一条线路后重试" if any(
                hint in text.lower()
                for hint in ("timeout", "timed out", "no such host", "connection", "tls", "cloudflare", "challenged", "502", "503")
            ) else ""
            shutil.rmtree(tmp_dir, ignore_errors=True)
            job.finished = time.time()
            self._emit(job)
            return

        produced = salvaged
        final_path = produced
        if produced.is_file():
            final_path = self._unique(job.directory / produced.name)
            try:
                shutil.move(str(produced), str(final_path))
            except OSError as exc:
                job.status = "failed"
                job.error = f"文件已下载，但移动到下载文件夹失败：{exc}"
                job.finished = time.time()
                self._emit(job)
                return
        shutil.rmtree(tmp_dir, ignore_errors=True)

        job.percent = 100.0
        job.speed = 0.0
        job.eta = 0.0
        job.path = str(final_path)
        job.status = "done"
        notes = []
        weread = payload.get("weread") if isinstance(payload.get("weread"), dict) else None
        if weread:
            if weread.get("imported"):
                notes.append("已导入微信读书")
            else:
                notes.append("微信读书导入失败：" + zlibcli.weread_hint(str(weread.get("error", ""))))
        if code != 0 and not weread:
            notes.append("下载组件报了错，但文件已经完整保存")
        if payload.get("isbn"):
            notes.append("已写入 ISBN")
        job.note = "；".join(notes)
        job.finished = time.time()
        self._emit(job)

    @staticmethod
    def _unique(target: Path) -> Path:
        if not target.exists():
            return target
        stem, suffix = target.stem, target.suffix
        for index in range(1, 200):
            candidate = target.with_name(f"{stem} ({index}){suffix}")
            if not candidate.exists():
                return candidate
        return target.with_name(f"{stem}-{int(time.time())}{suffix}")

    def _emit(self, job: Job) -> None:
        try:
            self.notify({"type": "job", "job": job.snapshot()})
        except Exception:
            pass
