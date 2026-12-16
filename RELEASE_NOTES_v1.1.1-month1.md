# TR-SQL v1.1.1-month1 — Month-1 release

Authors: Muhammed Emir Ömür (Department of Computer Engineering) and Ecesu Aracı (Department of Artificial Intelligence and Data Engineering), Hacettepe University, Ankara, Türkiye.

Supersedes `v1.1-month1`, which is kept unchanged. Same datasets (Native-200 v1.1), results and native snapshot;
this release is cut from the latest commit, which adds the repository/release URLs to the report, README and
`CITATION.cff`, uses the plain MIT licence text, and writes the snapshot checksum files with LF line endings
(so `sha256sum -c` works on Linux/macOS). Databases and source files in the snapshot are byte-identical.

## Contents
* **Spider-500 EN/TR** (CC BY-SA 4.0): 500 Spider dev questions with human-verified Turkish translations
  (reviewer: Muhammed Emir Ömür); schemas, databases and gold SQL unchanged.
* **Native-200 v1.1** (CC BY 4.0): 200 questions written in Turkish with gold SQL over three Turkish open-data
  databases; authored by Ecesu Aracı, human-verified by Muhammed Emir Ömür. v1.1 revises tr_029 ('KARAYA'→'KARYA',
  same stop); v1.0 is included unchanged.
* Evaluation framework (MIT), all saved predictions and metrics, the Month-1 progress report (PDF + Overleaf ZIP).

## Release asset
`native_snapshot_2026-12-15.zip` — frozen native database snapshot: 56 raw source files downloaded on 2026-12-15
(URL, licence, download date and SHA-256 per file in `SOURCES.csv`), the three SQLite databases used in the
experiments, construction scripts, question workbooks and `SHA256SUMS`. SHA-256 of the ZIP: `5c97668e1a541599c8fb1179508bd093c9c15d7377acaba5911e338e027ff542`. Verify and rebuild offline:

    sha256sum -c native_snapshot_2026-12-15.zip.sha256
    unzip native_snapshot_2026-12-15.zip && python native_snapshot_2026-12-15/scripts/verify_snapshot.py

Licences of the asset: İzmir Büyükşehir Belediyesi Açık Veri Lisansı (CC BY 4.0) and İBB Açık Veri Lisansı v1.0
for the source data and the derived databases (attribution notice in the archive README); CC BY 4.0 for the
question workbooks.

## Month-1 results (Qwen2.5-Coder-7B-Instruct, Q4_K_M, greedy, zero-shot)
Spider-500 EX: EN 77.2, TR 59.8 (gap 17.4 pp, 95 % CI [13.4, 21.4], McNemar p = 2.0e-16); official TS: EN 74.0,
TR 52.4. Native-200 v1.1 EX: 31.5 (own schemas; not a controlled comparison). Baseline check: OmniSQL TS 73.4
published vs. 72.2 reproduced on Spider dev.

## Known limitations
19 native items depend on daily-republished source data; the authoring-time databases were not preserved, so
these databases are reconstructions (181/200 items reproduce their authoring-time results). All 19 were reviewed
and approved; tr_042 does not count time-dependent ring services.
