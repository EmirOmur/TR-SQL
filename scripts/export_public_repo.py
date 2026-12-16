"""Export a clean copy of the repository for public release (GitHub).

    python scripts/export_public_repo.py [--out release/tr-sql-public]

* Copies exactly the files git would publish (tracked + untracked, honouring .gitignore), nothing else.
* Redacts absolute local paths (repository root, Python executable, user home) in text files to
  `<REPO>` / `<PYTHON>` / `<HOME>`; no other byte is changed. Binary files (xlsx, pdf, zip, sqlite) are copied as is.
* Fails if a forbidden file type or a file > 50 MB would be published, or if a credential pattern is found.
* Writes release/RELEASE_ASSETS/ with the native snapshot ZIP and its .sha256 (GitHub Release asset, not in git).
* Writes EXPORT_MANIFEST.txt (sha256 of every exported file) into the export root.
The export is a new folder; the working repository is not modified.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_EXT = {".py", ".md", ".txt", ".json", ".jsonl", ".csv", ".log", ".yaml", ".yml", ".tex", ".bib", ".sh",
            ".cfg", ".toml", ".cff", ".sql", ".gitignore", ""}
FORBIDDEN_EXT = {".gguf", ".safetensors", ".bin", ".pt", ".pth", ".ckpt", ".env", ".pem", ".key", ".sqlite", ".db"}
SECRET = re.compile(r"(sk-[A-Za-z0-9]{20,}|hf_[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|"
                    r"AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
                    r"(?i:(api[_-]?key|secret|password|passwd|token)\s*[:=]\s*['\"][A-Za-z0-9_\-]{12,}))")
MAX_BYTES = 50 * 1024 * 1024


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def publishable() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode("utf-8")
    return sorted(f for f in out.split("\0") if f)


def redactions() -> list[tuple[str, str]]:
    home = Path.home()
    pairs = []
    for p, tag in ((ROOT, "<REPO>"), (Path(sys.executable), "<PYTHON>"), (home, "<HOME>")):
        s = str(p)
        for v in {s, s.replace("\\", "\\\\"), s.replace("\\", "/"), p.as_posix()}:
            pairs.append((v, tag))
    pairs.sort(key=lambda x: -len(x[0]))  # longest first: repo root before home
    return pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="release/tr-sql-public")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    out = (ROOT / a.out).resolve()
    if out.exists():
        raise SystemExit(f"{out} exists; remove it first (the export is always rebuilt from scratch)")
    files = publishable()
    problems, redacted = [], []
    pairs = redactions()
    for rel in files:
        src = ROOT / rel
        ext = src.suffix.lower()
        if ext in FORBIDDEN_EXT or src.name.startswith(".env"):
            problems.append(f"forbidden file type: {rel}")
        if src.stat().st_size > MAX_BYTES:
            problems.append(f"file > 50 MB: {rel}")
    if problems:
        raise SystemExit("refusing to export:\n  " + "\n  ".join(problems))
    for rel in files:
        src, dst = ROOT / rel, out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() in TEXT_EXT or src.name == ".gitignore":
            try:
                text = src.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                shutil.copy2(src, dst)
                continue
            if SECRET.search(text):
                problems.append(f"credential-like pattern: {rel}")
            new = text
            for old, tag in pairs:
                new = new.replace(old, tag)
            if new != text:
                redacted.append(rel)
            dst.write_bytes(new.encode("utf-8"))
        else:
            shutil.copy2(src, dst)
    if problems:
        shutil.rmtree(out)
        raise SystemExit("credential check failed (export removed):\n  " + "\n  ".join(problems))
    # leftover local identifiers after redaction
    leftovers = [rel for rel in files if (out / rel).suffix.lower() in TEXT_EXT
                 and re.search(r"[A-Za-z]:[\\/]+Users[\\/]", (out / rel).read_text(encoding="utf-8", errors="ignore"))]
    assets = out.parent / "RELEASE_ASSETS"
    assets.mkdir(parents=True, exist_ok=True)
    for f in ("native_snapshot_2026-12-15.zip", "native_snapshot_2026-12-15.zip.sha256"):
        shutil.copy2(ROOT / "archive" / f, assets / f)
    zsha = sha256(assets / "native_snapshot_2026-12-15.zip")
    recorded = (assets / "native_snapshot_2026-12-15.zip.sha256").read_text(encoding="utf-8").split()[0]
    if zsha != recorded:
        raise SystemExit("release asset checksum mismatch")
    manifest = "".join(f"{sha256(out / r)}  {r}\n" for r in files)
    (out / "EXPORT_MANIFEST.txt").write_text(manifest, encoding="utf-8")
    total = sum((out / r).stat().st_size for r in files)
    print(f"exported {len(files)} files ({total / 1e6:.1f} MB) -> {out}")
    print(f"local paths redacted in {len(redacted)} files; remaining local paths: {leftovers or 'none'}")
    print(f"release asset: {assets / 'native_snapshot_2026-12-15.zip'} sha256 {zsha}")


if __name__ == "__main__":
    main()
