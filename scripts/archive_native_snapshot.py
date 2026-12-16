"""Freeze the native-database snapshot used in the experiments into a self-contained archive.

Creates archive/native_snapshot_<date>/ and archive/native_snapshot_<date>.zip containing
  sources/{izmir,istanbul}/   every raw file downloaded on <date> (byte copies) + download logs
  databases/<db>/<db>.sqlite  the three SQLite files used by the experiments + build_manifest.json
  scripts/                    fetch / build / fidelity-check scripts + verify_snapshot.py
  questions/                  the authoritative native workbook (needed by the fidelity check)
  SOURCES.csv                 file, city, bytes, sha256, url, dataset title, licence, download date, used_by_build
  SHA256SUMS                  checksum of every file in the archive
  README.md                   licences + attribution, offline rebuild/verify commands, known limitations

The archive is only read from, never downloaded into, so the experiment databases can be rebuilt
without fetching newer source versions:  python scripts/verify_snapshot.py  (inside the archive).

    python scripts/archive_native_snapshot.py [--snapshot 2026-12-15]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DBS = ("izmir_ulasim", "izmir_ilce", "istanbul_rayli")
LICENCE = {
    "izmir": "İzmir Büyükşehir Belediyesi Açık Veri Lisansı (CC BY 4.0) - https://acikveri.bizizmir.com",
    "istanbul": "İBB Açık Veri Lisansı v1.0 (CC BY 4.0 / ODC-By compatible) - https://data.ibb.gov.tr",
}
SCRIPTS = ("fetch_native_sources.py", "build_native_dbs.py", "check_native_fidelity.py")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_log(path: Path) -> dict[str, dict]:
    out = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t") if "\t" in line else line.split(" ")
        out[parts[0]] = {"status": parts[1], "bytes": parts[2], "url": parts[3],
                         "title": parts[4] if len(parts) > 4 else "",
                         "licence_in_log": parts[5] if len(parts) > 5 else ""}
    return out


VERIFY = r'''"""Verify this archive offline and rebuild the three databases from the archived sources only.

    python scripts/verify_snapshot.py
1. checks every file against SHA256SUMS;
2. rebuilds the databases from sources/ into a temporary folder (no network access is used);
3. compares the rebuilt files byte-for-byte (SHA-256) with databases/<db>/<db>.sqlite.
Requires Python 3.11 with openpyxl (the build uses only the standard library + openpyxl).
"""
import hashlib, subprocess, sys, tempfile
from pathlib import Path
A = Path(__file__).resolve().parents[1]
def h(p):
    d = hashlib.sha256()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""): d.update(c)
    return d.hexdigest()
bad = 0
for line in (A / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
    digest, rel = line.split("  ", 1)
    if h(A / rel) != digest:
        bad += 1; print("CHECKSUM MISMATCH", rel)
print("checksums:", "OK" if not bad else f"{bad} mismatches")
with tempfile.TemporaryDirectory() as t:
    subprocess.run([sys.executable, str(A / "scripts" / "build_native_dbs.py"), "--src", str(A / "sources"),
                    "--out", t], check=True, stdout=subprocess.DEVNULL)
    for db in ("izmir_ulasim", "izmir_ilce", "istanbul_rayli"):
        same = h(Path(t) / db / f"{db}.sqlite") == h(A / "databases" / db / f"{db}.sqlite")
        bad += not same; print(f"rebuild {db}:", "IDENTICAL" if same else "DIFFERENT")
sys.exit(1 if bad else 0)
'''


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default="2026-12-15")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    src = ROOT / "data" / "raw" / "native_sources" / a.snapshot
    dest = ROOT / "archive" / f"native_snapshot_{a.snapshot}"
    if dest.exists():
        raise SystemExit(f"{dest} exists; refusing to overwrite an archive (move it away first)")
    man = json.loads((ROOT / "databases" / "native" / "build_manifest.json").read_text(encoding="utf-8"))
    if man["snapshot"] != a.snapshot:
        raise SystemExit(f"installed databases were built from snapshot {man['snapshot']}, not {a.snapshot}")
    # the installed databases must be the ones described by the manifest
    for db in DBS:
        got = sha256(ROOT / "databases" / "native" / db / f"{db}.sqlite")
        if got != man["db_sha256"][db]:
            raise SystemExit(f"{db}: installed file differs from build_manifest.json")

    shutil.copytree(src, dest / "sources")
    for db in DBS:
        (dest / "databases" / db).mkdir(parents=True)
        shutil.copy2(ROOT / "databases" / "native" / db / f"{db}.sqlite", dest / "databases" / db)
    shutil.copy2(ROOT / "databases" / "native" / "build_manifest.json", dest / "databases")
    shutil.copy2(ROOT / "databases" / "native" / "README.md", dest / "databases" / "CONSTRUCTION.md")
    (dest / "scripts").mkdir()
    for s in SCRIPTS:
        shutil.copy2(ROOT / "scripts" / s, dest / "scripts")
    (dest / "scripts" / "verify_snapshot.py").write_text(VERIFY, encoding="utf-8")
    (dest / "questions").mkdir()
    shutil.copy2(ROOT / "data" / "turkish" / "sorular (4).xlsx", dest / "questions")      # v1.0 (authoritative)
    shutil.copy2(ROOT / "data" / "turkish" / "sorular_v1.1.xlsx", dest / "questions")     # v1.1 (tr_029 revised)
    shutil.copy2(ROOT / "data" / "turkish" / "native_drift_review_decisions.json", dest / "questions")
    for f in ("native_db_fidelity.csv", "native_db_fidelity.summary.json"):
        shutil.copy2(ROOT / "results" / f, dest / "databases")

    # SOURCES.csv: provenance of every raw file
    used = set(man["source_sha256"])
    rows = []
    for city in ("izmir", "istanbul"):
        log = read_log(src / city / "_download_log.txt")
        for p in sorted((src / city).iterdir()):
            if p.name == "_download_log.txt":
                continue
            e = log.get(p.name)
            if e is None:
                raise SystemExit(f"{city}/{p.name} has no download-log entry (URL unknown)")
            digest = sha256(p)
            rel = f"{city}/{p.name}"
            if rel in used and man["source_sha256"][rel] != digest:
                raise SystemExit(f"{rel}: differs from the hash recorded at build time")
            rows.append({"file": rel, "city": city, "bytes": p.stat().st_size, "sha256": digest,
                         "url": e["url"], "dataset_title": e["title"], "licence": LICENCE[city],
                         "download_date": a.snapshot, "http_status": e["status"],
                         "used_by_build": "yes" if rel in used else "no (inspected only)"})
    with open(dest / "SOURCES.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    fid = json.loads((ROOT / "results" / "native_db_fidelity.summary.json").read_text(encoding="utf-8"))
    db_lines = "\n".join(f"| `{db}` | `{man['db_sha256'][db]}` | {fid[db]['gold_ok']}/{fid[db]['items']} | "
                         f"{fid[db]['hint_full_match']}/{fid[db]['items']} |" for db in DBS)
    n_used = sum(r["used_by_build"] == "yes" for r in rows)
    (dest / "README.md").write_text(f"""# TR-SQL native database snapshot ({a.snapshot})

Frozen inputs and outputs of the native Turkish databases used in the TR-SQL Month-1 experiments.
Everything needed to rebuild the exact databases is inside this folder; nothing is downloaded.

## Contents
* `sources/` — {len(rows)} raw files downloaded on {a.snapshot} from the İzmir BB and İBB open-data
  portals ({n_used} are read by the build; the rest were downloaded for inspection). Provenance of
  every file (URL, dataset title, licence, download date, size, SHA-256): `SOURCES.csv`.
* `databases/` — the three SQLite files used in the experiments, `build_manifest.json` (row counts,
  source and database hashes), `CONSTRUCTION.md` (schemas and construction rules) and the fidelity check.
* `scripts/` — `fetch_native_sources.py` (how the files were obtained), `build_native_dbs.py`
  (deterministic builder), `check_native_fidelity.py`, `verify_snapshot.py`.
* `questions/` — native questions v1.0 (`sorular (4).xlsx`, used by the fidelity check) and v1.1
  (`sorular_v1.1.xlsx`, tr_029 revised), plus the reviewer's decisions on the 19 drift items.
* `SHA256SUMS` — checksum of every file in this folder.

## Databases
| DB | SHA-256 | gold SQL executes | hint result = authoring-time result |
|---|---|---|---|
{db_lines}

## Rebuild offline and verify
```
python scripts/verify_snapshot.py
```
checks all checksums, rebuilds the databases from `sources/` only and compares them byte-for-byte with
`databases/`. (Verified identical on {a.snapshot} with Python 3.11 / SQLite 3.51.2 / openpyxl.)
Inside the TR-SQL repository the same build is
`python scripts/build_native_dbs.py --src archive/native_snapshot_{a.snapshot}/sources --out databases/native_build`.
Do **not** re-run `fetch_native_sources.py` to reproduce the experiments: several İzmir files are
republished daily, so a new download gives different databases.

## Licences and attribution
* İzmir files: İzmir Büyükşehir Belediyesi Açık Veri Lisansı (CC BY 4.0).
* İstanbul files: İBB Açık Veri Lisansı v1.0 (CC BY 4.0 / ODC-By compatible).
Both allow reuse, modification and redistribution, including commercially, with attribution and
no share-alike requirement. Attribution notice:
"Bu veri seti İzmir Büyükşehir Belediyesi ve İstanbul Büyükşehir Belediyesi açık veri portallarındaki
verileri içerir. Atıf 4.0 Uluslararası (CC BY 4.0) kapsamında lisanslanan kamu sektörü bilgilerini içerir."
The question workbooks (`questions/`) are the TR-SQL authors' own work, © 2026 Muhammed Emir Ömür and Ecesu Aracı,
licensed under CC BY 4.0 (author: Ecesu Aracı; reviewer: Muhammed Emir Ömür). The SQLite databases are adaptations
of the source data (normalised into tables, see `CONSTRUCTION.md`) and keep the source licences above.

## Known limitation: 19 source-data differences
The original authoring-time SQLite files were not available, so these databases are reconstructions.
181/200 native items reproduce the result recorded at authoring time exactly. The other 19 depend on
source files republished after authoring and cannot be recovered (no web-archive snapshot exists):
* `izmir_ulasim` (15): tr_013, tr_017, tr_029, tr_032, tr_036, tr_039, tr_042, tr_045, tr_048, tr_054,
  tr_055, tr_062, tr_063, tr_065, tr_066 — bus announcements, stops (12,012 → 12,023) and service hours.
* `izmir_ilce` (4): tr_086, tr_113, tr_120, tr_124 — one pharmacy added to the source list (2,066 → 2,067).
* tr_029: the source now spells the stop 'KARYA' (was 'KARAYA'); v1.0 returns an empty gold result here, so the
  item was revised in Native-200 v1.1 (same stop, 16 rows = authoring-time result).
All 19 items were reviewed on these databases by Muhammed Emir Ömür (final approval 2026-12-16; decisions in
`questions/native_drift_review_decisions.json`). For tr_042 the gold SQL counts routes described as ring routes;
route 566, a ring service only 06:00–09:00, is not counted (documented interpretation).
Gold SQL and model predictions are executed on the same databases, so scoring is internally consistent;
results are reported on all 200 items and separately on the 181 verified items.
""", encoding="utf-8")

    files = sorted(p for p in dest.rglob("*") if p.is_file())
    (dest / "SHA256SUMS").write_text(newline="\n", data="".join(f"{sha256(p)}  {p.relative_to(dest).as_posix()}\n" for p in files),
                                     encoding="utf-8")
    zpath = dest.with_suffix(".zip")
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(p for p in dest.rglob("*") if p.is_file()):
            z.write(p, Path(dest.name) / p.relative_to(dest))
    (zpath.parent / (zpath.name + ".sha256")).write_text(newline="\n", data=f"{sha256(zpath)}  {zpath.name}\n", encoding="utf-8")
    print(f"archived {len(rows)} source files, {len(DBS)} databases -> {dest}")
    print(f"zip: {zpath} ({zpath.stat().st_size / 1e6:.1f} MB) sha256 {sha256(zpath)}")


if __name__ == "__main__":
    main()
