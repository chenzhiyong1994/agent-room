"""Manage one on-demand Cloudflare Quick Tunnel for a loopback room listener."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlsplit


STARTUP_SECONDS = 75
PUBLIC_BANNER = re.compile(
    r"\|\s*(https://(?!api\.)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)"
    r"\.trycloudflare\.com)\s*\|\s*$"
)


def cloudflared_path():
    explicit = os.environ.get("AGENT_ROOM_CLOUDFLARED")
    if explicit:
        return str(Path(explicit).resolve()) if Path(explicit).is_file() else None
    name = "cloudflared.exe" if os.name == "nt" else "cloudflared"
    bundled = Path(__file__).resolve().parent / ".tools" / name
    return str(bundled) if bundled.is_file() else shutil.which(name)


def terminate(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def run_guard(executable, origin):
    """An OS pipe loses its last writer even when the room server is killed."""
    with tempfile.TemporaryDirectory(prefix="meeting-tunnel-") as directory:
        config = Path(directory) / "config.yml"
        config.write_text("{}\n", encoding="utf-8")
        keep = {"PATH", "SYSTEMROOT", "WINDIR", "TMPDIR", "TEMP", "TMP", "LANG",
                "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "SSL_CERT_FILE",
                "SSL_CERT_DIR"}
        env = {k: v for k, v in os.environ.items() if k.upper() in keep}
        env.update(HOME=directory, USERPROFILE=directory)
        tunnel = subprocess.Popen(
            [executable, "tunnel", "--config", str(config), "--no-autoupdate",
             "--metrics", "127.0.0.1:0", "--url", origin],
            env=env, cwd=directory, stdin=subprocess.DEVNULL,
            stdout=sys.stdout, stderr=sys.stderr, close_fds=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )

        def on_parent_close():
            try:
                os.read(sys.stdin.fileno(), 1)
            finally:
                terminate(tunnel)

        try:
            threading.Thread(target=on_parent_close, daemon=True).start()
            return tunnel.wait()
        finally:
            terminate(tunnel)


def close_guard(process):
    # Closing the only write end signals the guard. Wait for its child to be
    # fully reaped before the caller may publish a new room on another port.
    process.stdin.close()
    process.wait()


class MeetingTunnel:
    def __init__(self):
        self._lock = threading.RLock()
        self._process = None
        self._status = "offline"
        self._url = None
        self._error = None

    def snapshot(self):
        with self._lock:
            if self._process is not None and self._process.poll() is not None:
                self._failed("临时连接已退出，可重新开始。")
            return {"status": self._status, "url": self._url, "error": self._error}

    def _failed(self, message):
        self._process = None
        self._status = "error"
        self._error = message
        self._url = None

    def start(self, origin):
        local = urlsplit(origin)
        if (local.scheme != "http" or local.hostname != "127.0.0.1" or not local.port
                or local.username is not None or local.password is not None
                or local.path not in ("", "/") or local.query or local.fragment):
            raise ValueError("临时连接必须指向本机房间监听端口")
        with self._lock:
            if self.snapshot()["status"] in ("starting", "online"):
                return self.snapshot()
            executable = cloudflared_path()
            if not executable:
                self._failed("找不到 cloudflared，请按本机运行说明安装。")
                return self.snapshot()
            try:
                process = subprocess.Popen(
                    [sys.executable, "-I", str(Path(__file__).resolve()), "--guard", executable, origin],
                    stdin=subprocess.PIPE, close_fds=True, start_new_session=os.name != "nt",
                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, encoding="utf-8", errors="replace",
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except OSError:
                self._failed("cloudflared 启动失败，请检查可执行文件和本机权限。")
                return self.snapshot()
            self._process = process
            self._status, self._url, self._error = "starting", None, None
            timer = threading.Timer(STARTUP_SECONDS, self._timeout, args=(process,))
            timer.daemon = True
            timer.start()
            threading.Thread(target=self._watch, args=(process, timer), daemon=True).start()
            return self.snapshot()

    def _timeout(self, process):
        with self._lock:
            if self._process is process and self._status == "starting":
                close_guard(process)
                self._failed("连接 Cloudflare 超时，请检查网络后重试。")

    def _watch(self, process, timer):
        url = None
        connected = False
        try:
            with process.stdout:
                for line in process.stdout:
                    banner = PUBLIC_BANNER.search(line)
                    if banner:
                        url = banner.group(1)
                    elif "Registered tunnel connection" in line:
                        connected = True
                    else:
                        continue
                    if url and connected:
                        with self._lock:
                            if self._process is process:
                                self._status, self._url = "online", url
                                timer.cancel()
            process.wait()
        finally:
            timer.cancel()
            with self._lock:
                process.stdin.close()
                if self._process is process:
                    process.wait()
                    self._failed("临时连接已退出，请检查 Cloudflare 网络连通性后重试。")

    def stop(self):
        with self._lock:
            if self._process is not None:
                close_guard(self._process)
            self._process = None
            self._status, self._url, self._error = "offline", None, None
            return self.snapshot()


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != "--guard":
        raise SystemExit("Start the room server to open a meeting.")
    raise SystemExit(run_guard(sys.argv[2], sys.argv[3]))
