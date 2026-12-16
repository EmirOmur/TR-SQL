# Native Turkish databases — sources, construction and validation

The 200 native questions (`data/turkish/sorular (4).xlsx`, sheet `sorular`; harness form
`data/processed/native_200.jsonl`, verified identical: 200/200 question, gold SQL and
`db_id` matches) were authored against three SQLite databases that were **not shipped**
with the repository and could not be found anywhere in the project or the Downloads
folder (no `.sqlite`/`.db`, SQL dump or build script existed; the Wayback Machine has no
copy of the source files either). They were therefore **reconstructed on 2026-12-15 from
the original public open datasets**. No record is synthetic: every row comes from a
source file; derived values are limited to the aggregations listed below and to the
imputed district of 198 pharmacies, which the original schema itself flags
(`ilçe_kaynağı = 'tahmin'`).

| db_id | questions | tables | file |
|---|---|---|---|
| `izmir_ulasim`   | 70 | hat, durak, durak_hat, bağlantı_tipi, hat_bağlantı, duyuru, duyuru_hat | `izmir_ulasim/izmir_ulasim.sqlite` |
| `izmir_ilce`     | 70 | ilçe, mahalle, nöbet_bölgesi, eczane, nüfus, abone_tipi, su_abone, askıda_fatura_başvuru | `izmir_ilce/izmir_ilce.sqlite` |
| `istanbul_rayli` | 60 | ilçe, hat, istasyon, aktarma, hat_ilçe_uzunluk, doğalgaz_abone, okuryazarlık, yaşlı_nüfus | `istanbul_rayli/istanbul_rayli.sqlite` |

Table and column names are exactly those used by the gold SQL (Turkish characters
preserved, UTF-8). Cell values keep the source spelling and casing (e.g. `IZBAN`,
`TINAZTEPE`, `KIRSAL İŞYERİI (BELDE)`), which is what the case-folding / dotless-ı traps
in the questions rely on.

## Reproduce

**Exact experiment databases (offline, recommended).** The 2026-12-15 snapshot is frozen in
`archive/native_snapshot_2026-12-15/` (and `archive/native_snapshot_2026-12-15.zip`, SHA-256 in
`.zip.sha256`): 56 raw source files with URL, dataset title, licence, download date and SHA-256
(`SOURCES.csv`), the build/fidelity scripts, the three SQLite files, `build_manifest.json` and
`SHA256SUMS`. Verified on 2026-12-15: an offline rebuild from the archived sources gives byte-identical
databases (also after unzipping to a fresh folder).

```bash
python archive/native_snapshot_2026-12-15/scripts/verify_snapshot.py   # checksums + byte-identical rebuild
python scripts/build_native_dbs.py --src archive/native_snapshot_2026-12-15/sources --out databases/native_build
```

**Fresh download (will NOT reproduce the experiments exactly; daily-updated sources drift):**

```bash
python scripts/fetch_native_sources.py --snapshot <today>
python scripts/build_native_dbs.py --snapshot <today> --out databases/native_build
python scripts/check_native_fidelity.py --db-dir databases/native_build --out results/native_db_fidelity.csv
cp databases/native_build/*/*.sqlite -> databases/native/<db_id>/   # install
python -m trsql validate --dataset native_200
```

`databases/native/build_manifest.json` records row counts, the derived district-code map
and SHA-256 hashes of every source file and output database.

## Sources (retrieved 2026-12-15)

İzmir Büyükşehir Belediyesi Açık Veri Portalı (acikveri.bizizmir.com) — *İzmir BB Açık
Veri Lisansı* (CC BY 4.0). İstanbul Büyükşehir Belediyesi Açık Veri Portalı
(data.ibb.gov.tr) — *İBB Açık Veri Lisansı v1.0* (CC BY 4.0 / ODC-By compatible). Both
permit copying, adaptation and redistribution, including commercial use, **with
attribution**; no share-alike. Required notice when the provider gives none: "Atıf 4.0
Uluslararası (CC BY 4.0) kapsamında lisanslanan kamu sektörü bilgilerini içerir."
Several TÜİK-derived tables are republished by the portals under these licences.

| table(s) | dataset (portal package) | file |
|---|---|---|
| hat | ESHOT Otobüs Hatları (`eshot-otobus-hat-listesi`) | `eshot-otobus-hatlari.csv` |
| hat.gidiş/dönüş_ilk/son_sefer, hat_bağlantı | Metro, İzban, Vapur, Havaalanı ve Otogar Bağlantılı Otobüs Hatları | `eshot-otobus-baglantili-hatlar.csv` |
| bağlantı_tipi | Otobüs Hatlarının Bağlantı Tipleri (API) | `eshot_baglanti_tipleri.json` |
| durak, durak_hat | ESHOT Otobüs Durakları (`DURAKTAN_GECEN_HATLAR`) | `eshot-otobus-duraklari.csv` |
| duyuru, duyuru_hat | Otobüs Hattına Ait Duyurular | `eshot-otobus-hat-duyurulari.csv` |
| eczane, nöbet_bölgesi | Nöbetçi Eczaneler ve Eczane Listesi | `eczane-listesi.csv` |
| ilçe (code→name), imputation fallback | Muhtarlıklar | `izbb-muhtarliklar.csv` |
| abone_tipi, su_abone | İZSU Yıllık İlçe Bazında Abone Sayıları (XLSX edition) | `yillik-ilce-abone-sayilari.xlsx` |
| mahalle, askıda_fatura_başvuru | İZSU Askıda Fatura — Yapılan Başvurular | `izsu-askidafatura-yapilan-basvurular.csv` |
| nüfus (erkek/kadın) | İzmir İlçelerinin Cinsiyete Göre Nüfus Bilgileri (TÜİK) | `ilcelerin-cinsiyet-dagilimi.csv` |
| nüfus.yıllık_artış_hızı | İzmir İlçelerinin Nüfus Artış Hızları (TÜİK, XLSX full precision) | `ilcelere-gore-nufus-artis-hizlari-1.xlsx` |
| istasyon, hat, aktarma, hat_ilçe_uzunluk | İBB Raylı Sistemler hat bilgileri: M7 Kabataş–Mahmutbey; M8 Dudullu–Bostancı (2025); M12 Ümraniye–Göztepe (2025); M5 Çekmeköy–Sultanbeyli (2025); Pendik–Kaynarca–Hastane (2025); Kaynarca–Tuzla (2023) | `istanbul/rayli-sistemler-*.xlsx` |
| doğalgaz_abone | İlçelere Göre İGDAŞ Abone Sayıları (2023, 2024, 2025 files) | `istanbul/ilcelere-gore-abone-sayilari__*.xlsx` |
| okuryazarlık | İlçe Bazında Okuryazar/Okuryazar Olmayan Kişi Sayısı (2024, 15+) | `istanbul/ilce-bazli-okuma-yazma-*__1*.xlsx` |
| ilçe, yaşlı_nüfus | İBB Nüfus Bilgileri (2024, ages 65-69 … 90+) | `istanbul/nufus-bilgileri__0*.xlsx` |

Raw files: `data/raw/native_sources/2026-12-15/{izmir,istanbul}/` with `_download_log.txt`
(URL, HTTP status, size). Some additional downloaded files (route geometry, timetables,
other editions) were used only to identify the matching edition and are not read by the builder.

## Construction rules (all in `scripts/build_native_dbs.py`)

* **izmir_ulasim** — `hat` = line list; working hours parsed from `"HH:MM - HH:MM"` of the
  connected-lines file (constant per line, 0 conflicts); lines absent from it or with an
  empty field get NULL (78 + 11 = 89 lines, = workbook value). `durak_hat` = split of
  `DURAKTAN_GECEN_HATLAR` on `-`. An announcement = distinct (title, start, end), numbered
  in first-appearance order; `duyuru_hat` links it to each line.
* **izmir_ilce** — `ilçe_id` is the national district code carried by the pharmacy file.
  The code→name map is derived by majority vote of the nearest muhtarlık (by coordinates)
  over the pharmacies of each code (purity 0.89–1.00, one-to-one for all 30 districts); it
  agrees with independent workbook evidence (KÜÇÜK ÇİĞLİ→2007, ONUR→2056 BAYRAKLI).
  198 pharmacies with an invalid code (−1, or 6/21) get `ilçe_kaynağı='tahmin'` and the
  majority district of their duty region; this rule was chosen because it reproduces all
  imputation-dependent workbook values exactly (alternatives: nearest muhtarlık,
  nearest pharmacy, region-name matching — all failed). `su_abone` sums the source's
  multiple rows per (district, type, year). `mahalle` = the 653 (district, neighbourhood)
  pairs that occur in the askıda-fatura data (as the workbook notes state).
* **istanbul_rayli** — `ilçe_id` = rank of the 39 district names in code-point order
  (reproduces every workbook id: Ataşehir 3, Kadıköy 21, Ümraniye 36 …). Six lines with
  station data (59 stations; M7 depot row excluded) + 12 lines referenced only through
  the free-text integration column, mapped to line entities by a documented regex table
  (`INTEGRATION_MAP`); integration with the station's own line is not a transfer.
  `hat_ilçe_uzunluk`: km values per (line, district); for M7 (per-station metres) the
  distinct values per district are summed and divided by 1000.

## Validation

`scripts/check_native_fidelity.py` re-runs each item's authoring hint query
(`plan_ipucu_sql`) and compares it with the result recorded in the workbook at authoring
time (`plan_veri`: row count + shown rows). Results (`results/native_db_fidelity.csv`):

| db | gold SQL executes | hint output == authoring output |
|---|---|---|
| izmir_ulasim | 70/70 | 55/70 |
| izmir_ilce | 70/70 | 66/70 |
| istanbul_rayli | 60/60 | 60/60 |
| **total** | **200/200** | **181/200** |

All 19 residual differences are explained by **source drift after authoring**, not by
the construction: ESHOT republishes announcements, stops and working hours daily (stops
12,012 → 12,023; announcements changed; `KARAYA` title now spelled `KARYA`), and one
pharmacy was added (2,066 → 2,067, region KARŞIYAKA 4). The database construction never alters
gold SQL; since gold and predictions are executed on the same reconstructed database, scoring is
internally consistent. One item, **tr_029**, had an **empty gold result** under v1.0 (the stop is now
spelled `KARYA`); it was revised in the versioned **Native-200 v1.1** (same stop; 16 rows, equal to the
authoring-time result). v1.0 is archived unchanged in `data/turkish/versions/native_200_v1.0/`. The 19 drift-affected items are listed in
`results/native_db_fidelity.csv` (`rowcount_ok`/`shown_rows_ok` = False); results are
reported on all 200 items and, as a sensitivity check, on the 181 fidelity-verified items.

## Missing resource, limitation and manual action

* **Limitation (19 source-data differences).** The original authoring-time SQLite files are not
  available, so the experiments use the reconstructed databases. 19 items (izmir_ulasim: tr_013, 017,
  029, 032, 036, 039, 042, 045, 048, 054, 055, 062, 063, 065, 066; izmir_ilce: tr_086, 113, 120, 124)
  do not reproduce their authoring-time results because their sources were republished (tr_029 revised in
  v1.1). Native EX is reported on all 200 items and on the 181 verified items. All 19 were reviewed on the
  rebuilt databases and approved by Muhammed Emir Ömür (final approval 2026-12-16;
  `data/turkish/native_drift_review_decisions.json`). tr_042: "ring line" means a route described as a
  ring service; route 566, a ring only 06:00–09:00, is not counted (time-dependent attributes are not modelled).
* The exact authoring-time snapshot of the daily-updated ESHOT files
  (`eshot-otobus-hat-duyurulari.csv`, `eshot-otobus-duraklari.csv`,
  `eshot-otobus-baglantili-hatlar.csv`) and of `eczane-listesi.csv` (≈ 2026-12-10…14) is not
  retrievable. If the original authors still have the original `.sqlite` files, drop them into
  this folder (they take precedence) and re-run the fidelity check.
* Frozen snapshot: `archive/native_snapshot_2026-12-15.zip`, published as the GitHub Release asset of
  `v1.1-month1` (with `SOURCES.csv`, licences, attribution notice and SHA-256 checksums) — fresh downloads will differ.
* Authorship and human verification: all 200 native questions and their original gold SQL queries were
  authored by **Ecesu Aracı** and human-verified by **Muhammed Emir Ömür** (workbook columns `yazan` /
  `dogrulayan`; `data/processed/native_200.jsonl`: `source_metadata.author`, `reviewer`,
  `verification_status = human_verified`). This is a human attestation by the authors; the automated checks
  above (execution, fidelity) are reported separately.
