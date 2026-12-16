"""Environment / reproducibility information."""
from __future__ import annotations

import hashlib
import importlib.metadata as md
import os
import platform
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone

from trsql import ROOT, __version__

TRACKED_PACKAGES = [
    "numpy", "openpyxl", "PyYAML", "sqlglot", "sqlparse", "nltk", "matplotlib",
    "requests", "pytest", "torch", "transformers", "vllm", "accelerate",
]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def package_versions() -> dict:
    out = {}
    for name in TRACKED_PACKAGES:
        try:
            out[name] = md.version(name)
        except md.PackageNotFoundError:
            out[name] = None
    return out


def _run(cmd: list[str], timeout: float = 15) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return r.stdout.strip() if r.returncode == 0 else None
    except (subprocess.SubprocessError, OSError):
        return None


def gpu_info() -> list[dict]:
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total,memory.used,driver_version",
                "--format=csv,noheader,nounits"])
    gpus = []
    for line in (out or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 4:
            gpus.append({"name": parts[0], "memory_total_mib": int(parts[1]),
                         "memory_used_mib": int(parts[2]), "driver": parts[3]})
    return gpus


def memory_gb() -> float | None:
    try:
        if sys.platform == "win32":
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("sullAvailExtendedVirtual", ctypes.c_ulonglong)]
            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return round(st.ullTotalPhys / 1024 ** 3, 2)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024 ** 3, 2)
    except Exception:
        return None


def torch_info() -> dict:
    try:
        import torch  # noqa: F401
    except Exception:
        return {"installed": False}
    import torch
    return {"installed": True, "version": torch.__version__, "cuda_available": torch.cuda.is_available(),
            "cuda_version": torch.version.cuda,
            "devices": [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())]}


def ollama_info(base_url: str = "http://localhost:11434") -> dict:
    try:
        import requests
        r = requests.get(base_url.rstrip("/") + "/api/tags", timeout=3)
        r.raise_for_status()
        models = [{"name": m.get("name"), "digest": m.get("digest"), "size_gb": round((m.get("size") or 0) / 1e9, 2)}
                  for m in r.json().get("models", [])]
        ver = requests.get(base_url.rstrip("/") + "/api/version", timeout=3).json().get("version")
        return {"reachable": True, "version": ver, "models": models}
    except Exception as e:  # noqa: BLE001
        return {"reachable": False, "error": type(e).__name__}


def hf_cache_models() -> list[str]:
    hub = os.environ.get("HF_HUB_CACHE") or os.path.join(
        os.environ.get("HF_HOME", os.path.join(os.path.expanduser("~"), ".cache", "huggingface")), "hub")
    if not os.path.isdir(hub):
        return []
    return sorted(d for d in os.listdir(hub) if d.startswith("models--"))


def source_tree_hash() -> str:
    """Hash of all tracked Python/config sources (used because the project is not a git repo)."""
    h = hashlib.sha256()
    for sub in ("trsql", "configs", "evaluation"):
        base = ROOT / sub
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if p.suffix in (".py", ".yaml", ".yml") and "__pycache__" not in p.parts:
                h.update(str(p.relative_to(ROOT)).replace("\\", "/").encode())
                h.update(p.read_bytes())
    return h.hexdigest()[:16]


def git_state() -> dict:
    if not (ROOT / ".git").exists():
        return {"is_git_repo": False, "source_tree_hash": source_tree_hash()}
    commit = _run(["git", "-C", str(ROOT), "rev-parse", "HEAD"])
    dirty = _run(["git", "-C", str(ROOT), "status", "--porcelain"])
    return {"is_git_repo": True, "commit": commit, "dirty": bool(dirty), "source_tree_hash": source_tree_hash()}


def system_info(include_slow: bool = True) -> dict:
    disk = shutil.disk_usage(ROOT)
    info = {
        "timestamp": now_iso(),
        "trsql_version": __version__,
        "platform": platform.platform(),
        "python": sys.version.split()[0],
        "python_executable": sys.executable,
        "conda_env": os.environ.get("CONDA_DEFAULT_ENV"),
        "sqlite_version": sqlite3.sqlite_version,
        "cpu_count": os.cpu_count(),
        "ram_gb": memory_gb(),
        "disk_free_gb": round(disk.free / 1024 ** 3, 1),
        "disk_total_gb": round(disk.total / 1024 ** 3, 1),
        "packages": package_versions(),
        "code": git_state(),
    }
    if include_slow:
        info["gpus"] = gpu_info()
        info["torch"] = torch_info()
        info["ollama"] = ollama_info()
        info["hf_cache_models"] = hf_cache_models()
    return info
