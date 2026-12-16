# Data licences

The code is MIT-licensed (`LICENSE`). The data in this repository is licensed **per component**:

| Component | Files | Licence | Attribution / conditions |
|---|---|---|---|
| **TR-SQL Spider-500** (Turkish translations of 500 Spider dev questions, paired with the original English questions and gold SQL) | `data/turkish/spider_500.all_human_verified.jsonl`, `data/processed/spider_500.jsonl`, model outputs on these questions in `results/` | **CC BY-SA 4.0** (ShareAlike, as required by Spider) | Derivative of Spider (Yu et al., EMNLP 2018), distributed under CC BY-SA 4.0 (https://yale-lily.github.io/spider). Translations © 2026 Muhammed Emir Ömür and Ecesu Aracı; human review: Muhammed Emir Ömür. Changes: questions translated into Turkish; English questions and gold SQL unchanged. |
| **TR-SQL Native-200** (original Turkish questions and gold SQL) | `data/turkish/sorular_v1.1.xlsx`, `data/turkish/versions/native_200_v1.0/`, `data/processed/native_200.jsonl`, `data/turkish/native_drift_review_decisions.json` | **CC BY 4.0** | © 2026 Muhammed Emir Ömür and Ecesu Aracı (author: Ecesu Aracı; reviewer: Muhammed Emir Ömür). The `plan_veri` column and gold results contain values taken from the open data below, which keep their own attribution. |
| **Native database snapshots** (3 SQLite files) and **raw source files** | GitHub Release asset `native_snapshot_2026-12-15.zip` (not in the git tree) | Original licences of the sources (CC BY 4.0-based, see below) | Built from İzmir and İstanbul open data; the per-file URL, licence, download date and SHA-256 are in `SOURCES.csv` inside the archive. |
| İzmir Büyükşehir Belediyesi open data (25 source files) | inside the release asset | İzmir Büyükşehir Belediyesi Açık Veri Lisansı = **CC BY 4.0** (https://acikveri.bizizmir.com/tr/license) | "Kaynak: İzmir Büyükşehir Belediyesi Açık Veri Portalı (acikveri.bizizmir.com), CC BY 4.0." Data adapted (normalised into SQLite tables, see `CONSTRUCTION.md`). |
| İstanbul Büyükşehir Belediyesi open data (31 source files) | inside the release asset | **İBB Açık Veri Lisansı v1.0** (CC BY 4.0 / ODC-By compatible, https://data.ibb.gov.tr/license) | "Kaynak: İstanbul Büyükşehir Belediyesi Açık Veri Portalı (data.ibb.gov.tr), İBB Açık Veri Lisansı v1.0." Data adapted (normalised into SQLite tables). |
| Spider databases, Spider JSON, test-suite databases | **not redistributed** | CC BY-SA 4.0 (Spider) | Download from the Spider project (see README). |
| Experiment outputs (predictions, metrics, figures, report) | `results/`, `figures/`, `report/` | CC BY 4.0, except outputs on Spider-500 questions, which inherit CC BY-SA 4.0 | Model outputs were produced with Qwen2.5-Coder-7B-Instruct (Apache 2.0 model licence). |

Notes
* The native databases contain aggregated statistics and public infrastructure/transport records. The only
  name/contact fields are pharmacy listings (pharmacy name, business phone, address) exactly as published by
  İzmir Büyükşehir Belediyesi for the public duty-pharmacy service; no other data about individuals is included.
* The 19 Native-200 items whose answers depend on republished source data are documented in
  `databases/native/README.md` and `data/turkish/native_drift_review_decisions.json`.
* If you redistribute a modified Spider-500, it must remain under CC BY-SA 4.0.
