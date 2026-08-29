"""Pinned upstream checkout inspection and disposable local server lifecycle."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Any

import httpx

from .models import ConformanceError


@dataclass(frozen=True, slots=True)
class UpstreamLock:
    repository: str
    commit_sha: str
    inspection_date: str
    compatibility_notes: str


def load_upstream_lock(path: Path) -> UpstreamLock:
    try:
        return _parse_upstream_lock(path.read_text(encoding="utf-8"))
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise ConformanceError(f"cannot load upstream lock {path}: {error}") from error


def bundled_upstream_lock() -> UpstreamLock:
    """Load the upstream contract embedded in both source and wheel distributions."""
    try:
        source_lock = Path(__file__).resolve().parents[2] / "upstream.lock.json"
        if source_lock.is_file():
            return load_upstream_lock(source_lock)
        contents = (
            files("technocore_conformance")
            .joinpath("upstream.lock.json")
            .read_text(encoding="utf-8")
        )
        return _parse_upstream_lock(contents)
    except (FileNotFoundError, KeyError, TypeError, json.JSONDecodeError) as error:
        raise ConformanceError(f"cannot load bundled upstream lock: {error}") from error


def _parse_upstream_lock(contents: str) -> UpstreamLock:
    payload: dict[str, Any] = json.loads(contents)
    return UpstreamLock(
        repository=str(payload["repository"]),
        commit_sha=str(payload["commit_sha"]),
        inspection_date=str(payload["inspection_date"]),
        compatibility_notes=str(payload["compatibility_notes"]),
    )


def upstream_sha(checkout: Path) -> str:
    if not (checkout / ".git").exists():
        raise ConformanceError(f"upstream checkout is not a Git repository: {checkout}")
    try:
        return subprocess.check_output(
            ["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True, stderr=subprocess.PIPE
        ).strip()
    except (OSError, subprocess.CalledProcessError) as error:
        raise ConformanceError(f"cannot determine upstream SHA: {error}") from error


def verify_upstream_checkout(checkout: Path) -> str:
    """Reject a checkout whose revision differs from this harness's inspected contract."""
    actual = upstream_sha(checkout)
    expected = bundled_upstream_lock().commit_sha
    if actual != expected:
        raise ConformanceError(
            f"upstream checkout revision mismatch: expected {expected}, found {actual}"
        )
    return actual


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class LocalUpstreamServer:
    """A disposable, subprocess-backed upstream instance for local tests and doctor."""

    def __init__(self, checkout: Path, *, startup_timeout: float = 120.0) -> None:
        self.checkout = checkout.resolve()
        self.startup_timeout = startup_timeout
        self.port = find_free_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._workdir: tempfile.TemporaryDirectory[str] | None = None
        self._process: subprocess.Popen[str] | None = None

    def __enter__(self) -> LocalUpstreamServer:
        self.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.stop()

    def start(self) -> None:
        if self._process is not None:
            raise RuntimeError("local upstream server is already running")
        if not (self.checkout / "pyproject.toml").is_file():
            raise ConformanceError(
                f"upstream checkout does not contain pyproject.toml: {self.checkout}"
            )
        uv = shutil.which("uv")
        if os.name != "nt" and uv is None:
            raise ConformanceError("uv is required to launch the upstream checkout")

        self._workdir = tempfile.TemporaryDirectory(prefix="technocore-conformance-")
        scratch = Path(self._workdir.name)
        command, env = self._command(uv, scratch)
        self._process = subprocess.Popen(
            command,
            cwd=self.checkout,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            self._wait_for_health()
        except Exception:
            self.stop()
            raise

    def stop(self) -> None:
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if self._workdir is not None:
            self._workdir.cleanup()
            self._workdir = None

    def _wait_for_health(self) -> None:
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._process is not None and self._process.poll() is not None:
                stderr = self._process.stderr.read() if self._process.stderr else ""
                raise ConformanceError(f"upstream server exited during startup: {stderr.strip()}")
            try:
                response = httpx.get(f"{self.base_url}/healthz", timeout=0.5)
                if response.status_code == 200 and response.text.strip() == "ok":
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        raise ConformanceError(f"upstream server did not become healthy at {self.base_url}/healthz")

    def _minimal_environment(self, scratch: Path) -> dict[str, str]:
        """Provide only process/runtime variables; no caller secrets are inherited."""
        environment = {
            "CHAT_ROOT": str(scratch / "chat-data"),
            "UV_PROJECT_ENVIRONMENT": str(self._environment_dir()),
            "UV_CACHE_DIR": str(Path(tempfile.gettempdir()) / "technocore-conformance-uv-cache"),
            "PYTHONUNBUFFERED": "1",
        }
        for name in ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP"):
            value = os.environ.get(name)
            if value:
                environment[name] = value
        return environment

    def _command(self, uv: str | None, scratch: Path) -> tuple[list[str], dict[str, str]]:
        common = [
            "run",
            "--directory",
            str(self.checkout),
            "--frozen",
            "uvicorn",
            "--app-dir",
            "src",
            "app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
        ]
        if os.name != "nt":
            assert uv is not None
            return [uv, *common], self._minimal_environment(scratch)
        return self._wsl_command(scratch)

    def _wsl_command(self, scratch: Path) -> tuple[list[str], dict[str, str]]:
        """Run the POSIX-only upstream in an already provisioned WSL distribution."""
        wsl = shutil.which("wsl.exe")
        if wsl is None:
            raise ConformanceError("upstream requires POSIX fcntl; install a Linux runtime or WSL")
        try:
            completed = subprocess.run(
                [
                    wsl,
                    "--exec",
                    "sh",
                    "-lc",
                    (
                        'command -v uv || { test -x "$HOME/.local/bin/uv" '
                        '&& printf "%s\\n" "$HOME/.local/bin/uv"; }'
                    ),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
        except (OSError, subprocess.CalledProcessError) as error:
            raise ConformanceError(
                "upstream requires POSIX fcntl; WSL is available but has no usable uv installation"
            ) from error
        uv = completed.stdout.strip().splitlines()[-1]
        if not uv or not uv.startswith("/"):
            raise ConformanceError(
                "upstream requires POSIX fcntl; provision uv in WSL before running local checks"
            )
        checkout = self._wsl_path(wsl, self.checkout)
        working = self._wsl_path(wsl, scratch)
        environment_dir = self._wsl_path(wsl, self._environment_dir())
        environment = [
            "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            f"HOME={working}/home",
            f"CHAT_ROOT={working}/chat-data",
            f"UV_PROJECT_ENVIRONMENT={environment_dir}",
            "UV_CACHE_DIR=/tmp/technocore-conformance-uv-cache",
            "PYTHONUNBUFFERED=1",
        ]
        command = [
            wsl,
            "--cd",
            checkout,
            "--exec",
            "env",
            "-i",
            *environment,
            uv,
            "run",
            "--directory",
            checkout,
            "--frozen",
            "uvicorn",
            "--app-dir",
            "src",
            "app:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(self.port),
        ]
        return command, self._minimal_environment(scratch)

    @staticmethod
    def _environment_dir() -> Path:
        """A reusable harness-owned dependency environment, never inside upstream."""
        return Path(tempfile.gettempdir()) / "technocore-conformance-upstream-venv"

    @staticmethod
    def _wsl_path(wsl: str, path: Path) -> str:
        try:
            return subprocess.check_output(
                [wsl, "--exec", "wslpath", "-a", str(path)], text=True, stderr=subprocess.PIPE
            ).strip()
        except (OSError, subprocess.CalledProcessError) as error:
            raise ConformanceError(f"cannot translate Windows path for WSL: {path}") from error


def python_is_compatible() -> bool:
    return sys.version_info[:2] == (3, 12)
