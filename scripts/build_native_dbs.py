"""Reconstruct the three native Turkish SQLite databases from the ORIGINAL open datasets.

The original databases used to author the 200 native questions
(data/turkish/sorular (4).xlsx) were not shipped with the repository.  This script
rebuilds them deterministically from the public open-data files that the schema
and the workbook's recorded results (`plan_veri`) point to:

  izmir_ulasim   ESHOT (İzmir BB) bus lines, stops, connection types, connected
                 lines (with working hours), line announcements
  izmir_ilce     İzmir BB pharmacies (eczane + nöbet bölgesi), İZSU water
                 subscribers by district/type/year, İZSU askıda-fatura applications,
                 TÜİK district population by sex and annual growth rate
  istanbul_rayli İBB Rail Systems line datasets (M7, M8, M12, M5 ext., M10,
                 Kaynarca-Tuzla), İGDAŞ subscribers by district (2023-2025),
                 TÜİK literacy (15+, 2024) and population by age (65+, 2024)

No record is invented.  Every row comes from a source file; the only derived values
are (a) aggregations/normalisations documented inline and (b) the district of
pharmacies whose source district id is missing/invalid, which is imputed and
explicitly flagged ilçe_kaynağı='tahmin' exactly as in the original schema.

Raw inputs: data/raw/native_sources/<snapshot>/{izmir,istanbul}/  (see the
_download_log.txt files and databases/native/SOURCES.md).

Usage:
  python scripts/build_native_dbs.py [--snapshot 2026-12-15] [--out databases/native_build]
Then validate with scripts/check_native_fidelity.py --db-dir <out> and install.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import os
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parents[1]


# ----------------------------------------------------------------------------- helpers
def tr_upper(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def read_csv(path: Path, delimiter=";"):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def read_json(path: Path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def xlsx_rows(path: Path, sheet_pred=None):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheets = [ws for ws in wb.worksheets if not ws.title.lower().startswith("metadat")]
    ws = next((w for w in sheets if sheet_pred is None or sheet_pred(w.title)), sheets[0])
    rows = [r for r in ws.iter_rows(values_only=True) if any(c is not None for c in r)]
    return rows[0], rows[1:]


def find(dirpath: Path, prefix: str) -> Path:
    hits = sorted(p for p in dirpath.iterdir() if p.name.startswith(prefix))
    if not hits:
        raise FileNotFoundError(f"missing source file {dirpath}/{prefix}*")
    return hits[0]


def haversine(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def num(s):
    if s is None:
        return None
    if isinstance(s, (int, float)):
        return s
    s = str(s).strip().replace(",", ".")
    return float(s) if s else None


def new_db(path: Path, ddl: str) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    con = sqlite3.connect(path)
    con.executescript("PRAGMA foreign_keys=ON;\n" + ddl)
    return con


# ----------------------------------------------------------------------------- izmir_ulasim
ULASIM_DDL = """
CREATE TABLE hat (
  hat_no INTEGER PRIMARY KEY,
  hat_adı TEXT NOT NULL,
  başlangıç_noktası TEXT,
  bitiş_noktası TEXT,
  açıklama TEXT,
  gidiş_ilk_sefer TEXT,
  gidiş_son_sefer TEXT,
  dönüş_ilk_sefer TEXT,
  dönüş_son_sefer TEXT
);
CREATE TABLE durak (
  durak_id INTEGER PRIMARY KEY,
  durak_adı TEXT NOT NULL,
  enlem REAL,
  boylam REAL
);
CREATE TABLE durak_hat (
  durak_id INTEGER NOT NULL REFERENCES durak(durak_id),
  hat_no INTEGER NOT NULL,
  PRIMARY KEY (durak_id, hat_no)
);
CREATE TABLE bağlantı_tipi (
  bağlantı_tipi_id INTEGER PRIMARY KEY,
  tip_adı TEXT NOT NULL
);
CREATE TABLE hat_bağlantı (
  hat_no INTEGER NOT NULL REFERENCES hat(hat_no),
  bağlantı_tipi_id INTEGER NOT NULL REFERENCES bağlantı_tipi(bağlantı_tipi_id),
  PRIMARY KEY (hat_no, bağlantı_tipi_id)
);
CREATE TABLE duyuru (
  duyuru_id INTEGER PRIMARY KEY,
  başlık TEXT NOT NULL,
  başlangıç_zamanı TEXT,
  bitiş_zamanı TEXT
);
CREATE TABLE duyuru_hat (
  duyuru_id INTEGER NOT NULL REFERENCES duyuru(duyuru_id),
  hat_no INTEGER NOT NULL,
  PRIMARY KEY (duyuru_id, hat_no)
);
"""


def split_hours(s):
    s = (s or "").strip()
    m = re.fullmatch(r"(\d\d:\d\d)\s*-\s*(\d\d:\d\d)", s)
    return (m.group(1), m.group(2)) if m else (None, None)


def build_izmir_ulasim(src: Path, out: Path, log: dict):
    con = new_db(out, ULASIM_DDL)
    hatlar = read_csv(src / "eshot-otobus-hatlari.csv")
    bag = read_csv(src / "eshot-otobus-baglantili-hatlar.csv")
    hours = {}
    for r in bag:  # working hours are constant per line (verified: 0 conflicts)
        hours.setdefault(int(r["HAT_NO"]), (split_hours(r["GIDIS_CALISMA_SAATI"]), split_hours(r["DONUS_CALISMA_SAATI"])))
    for r in hatlar:
        no = int(r["HAT_NO"])
        (gi, gs), (di, ds) = hours.get(no, ((None, None), (None, None)))
        con.execute("INSERT INTO hat VALUES (?,?,?,?,?,?,?,?,?)", (
            no, r["HAT_ADI"].strip(), r["HAT_BASLANGIC"].strip() or None, r["HAT_BITIS"].strip() or None,
            r["ACIKLAMA"].strip() or None, gi, gs, di, ds))
    hat_nos = {int(r["HAT_NO"]) for r in hatlar}

    duraklar = read_csv(src / "eshot-otobus-duraklari.csv")
    pairs = set()
    for r in duraklar:
        did = int(r["DURAK_ID"])
        con.execute("INSERT INTO durak VALUES (?,?,?,?)", (did, r["DURAK_ADI"], num(r["ENLEM"]), num(r["BOYLAM"])))
        for h in re.split(r"-", r["DURAKTAN_GECEN_HATLAR"] or ""):
            h = h.strip()
            if h.isdigit():
                pairs.add((did, int(h)))
    con.executemany("INSERT INTO durak_hat VALUES (?,?)", sorted(pairs))

    bt = read_json(src / "eshot_baglanti_tipleri.json")["Data"]
    con.executemany("INSERT INTO bağlantı_tipi VALUES (?,?)", [(int(r["Id"]), r["Adi"]) for r in bt])
    hb = sorted({(int(r["HAT_NO"]), int(r["BAGLANTI_TIP_ID"])) for r in bag})
    con.executemany("INSERT INTO hat_bağlantı VALUES (?,?)", hb)

    # Announcements: one source row per (line, announcement); an announcement is
    # identified by (title, start, end) and numbered in first-appearance order.
    duy = read_csv(src / "eshot-otobus-hat-duyurulari.csv")
    ids, links = {}, set()
    for r in duy:
        key = (r["BASLIK"], r["BASLAMA_TARIHI"], r["BITIS_TARIHI"])
        if key not in ids:
            ids[key] = len(ids) + 1
            con.execute("INSERT INTO duyuru VALUES (?,?,?,?)", (ids[key], key[0], key[1] or None, key[2] or None))
        if r["HAT_NO"].strip().isdigit():
            links.add((ids[key], int(r["HAT_NO"])))
    con.executemany("INSERT INTO duyuru_hat VALUES (?,?)", sorted(links))
    con.commit()
    log["izmir_ulasim"] = {
        "hat": len(hatlar), "durak": len(duraklar), "durak_hat": len(pairs), "bağlantı_tipi": len(bt),
        "hat_bağlantı": len(hb), "duyuru": len(ids), "duyuru_hat": len(links),
        "durak_hat_lines_not_in_hat": len({h for _, h in pairs} - hat_nos),
    }
    con.close()


# ----------------------------------------------------------------------------- izmir_ilce
ILCE_DDL = """
CREATE TABLE ilçe (
  ilçe_id INTEGER PRIMARY KEY,
  ilçe_adı TEXT NOT NULL
);
CREATE TABLE mahalle (
  mahalle_id INTEGER PRIMARY KEY,
  mahalle_adı TEXT NOT NULL,
  ilçe_id INTEGER NOT NULL REFERENCES ilçe(ilçe_id)
);
CREATE TABLE nöbet_bölgesi (
  bölge_id INTEGER PRIMARY KEY,
  bölge_adı TEXT NOT NULL
);
CREATE TABLE eczane (
  eczane_id INTEGER PRIMARY KEY,
  eczane_adı TEXT NOT NULL,
  telefon TEXT,
  adres TEXT,
  enlem REAL,
  boylam REAL,
  bölge_id INTEGER REFERENCES nöbet_bölgesi(bölge_id),
  ilçe_id INTEGER REFERENCES ilçe(ilçe_id),
  ilçe_kaynağı TEXT
);
CREATE TABLE nüfus (
  ilçe_id INTEGER NOT NULL REFERENCES ilçe(ilçe_id),
  yıl INTEGER NOT NULL,
  erkek_nüfus INTEGER,
  kadın_nüfus INTEGER,
  yıllık_artış_hızı REAL,
  PRIMARY KEY (ilçe_id, yıl)
);
CREATE TABLE abone_tipi (
  abone_tipi_id INTEGER PRIMARY KEY,
  tip_adı TEXT NOT NULL
);
CREATE TABLE su_abone (
  ilçe_id INTEGER NOT NULL REFERENCES ilçe(ilçe_id),
  abone_tipi_id INTEGER NOT NULL REFERENCES abone_tipi(abone_tipi_id),
  yıl INTEGER NOT NULL,
  abone_sayısı INTEGER NOT NULL,
  PRIMARY KEY (ilçe_id, abone_tipi_id, yıl)
);
CREATE TABLE askıda_fatura_başvuru (
  başvuru_id INTEGER PRIMARY KEY,
  mahalle_id INTEGER NOT NULL REFERENCES mahalle(mahalle_id),
  tarih TEXT NOT NULL,
  başvuru_sayısı INTEGER NOT NULL
);
"""


def build_izmir_ilce(src: Path, out: Path, log: dict):
    con = new_db(out, ILCE_DDL)
    ecz = read_csv(src / "eczane-listesi.csv")
    muh = read_csv(src / "izbb-muhtarliklar.csv")
    muh_pts = [((num(r["ENLEM"]), num(r["BOYLAM"])), r["ILCE"].strip()) for r in muh if r["ENLEM"] and r["BOYLAM"]]

    def nearest_ilce(pt):
        return min(muh_pts, key=lambda m: haversine(pt, m[0]))[1]

    def ecz_pt(r):  # source columns are swapped: LOKASYON_X holds latitude, LOKASYON_Y longitude
        return (num(r["LOKASYON_X"]), num(r["LOKASYON_Y"]))

    # The portal publishes this table as CSV (2024-09) and XLSX (2024-05); the values
    # differ slightly and the XLSX edition reproduces the authoring-time results exactly.
    ah, arows = xlsx_rows(src / "yillik-ilce-abone-sayilari.xlsx")
    abone = [{k: ("" if v is None else str(v)) for k, v in zip(ah, r)} for r in arows]
    district_names = sorted({r["ILCE_ADI"].strip() for r in abone})  # the 30 İzmir districts

    # (1) national district code -> name: majority vote of the nearest muhtarlık
    #     district over all pharmacies carrying that code.
    votes = defaultdict(Counter)
    for r in ecz:
        code = int(r["ILCE_ID"])
        pt = ecz_pt(r)
        if code >= 1000 and None not in pt and 35 < pt[0] < 40 and 25 < pt[1] < 29:
            votes[code][nearest_ilce(pt)] += 1
    code2name = {c: v.most_common(1)[0][0] for c, v in votes.items()}
    name2code = {}
    for c, n in code2name.items():
        if n in name2code:
            raise RuntimeError(f"district name {n} maps to two codes {name2code[n]} and {c}")
        name2code[n] = c
    missing = [n for n in district_names if n not in name2code]
    if missing:
        raise RuntimeError(f"no national code derived for districts {missing}")
    con.executemany("INSERT INTO ilçe VALUES (?,?)", sorted((c, n) for n, c in name2code.items()))

    # (2) duty regions
    regions = sorted({(int(r["BOLGE_ID"]), r["BOLGE"].strip()) for r in ecz})
    con.executemany("INSERT INTO nöbet_bölgesi VALUES (?,?)", regions)

    # (3) pharmacies; invalid district ids (-1, or ids that are not national codes)
    #     are imputed from the nearest muhtarlık and flagged 'tahmin'.
    region_major = defaultdict(Counter)
    for r in ecz:
        if int(r["ILCE_ID"]) in code2name:
            region_major[int(r["BOLGE_ID"])][int(r["ILCE_ID"])] += 1
    n_imp, imp_method = 0, Counter()
    for r in ecz:
        code = int(r["ILCE_ID"])
        if code in code2name:
            ilce_id, kaynak = code, "kaynak"
        else:
            # Imputation rule: majority district among the source-coded pharmacies of the
            # same duty region.  Selected because it reproduces every imputation-dependent
            # value recorded in the workbook (tr_090/103/109/113/128/132; see
            # databases/native/README.md); nearest-muhtarlık / nearest-pharmacy variants did not.
            maj = region_major[int(r["BOLGE_ID"])]
            pt = ecz_pt(r)
            if maj:
                ilce_id = maj.most_common(1)[0][0]
                imp_method["region_majority"] += 1
            elif None not in pt and 35 < pt[0] < 40 and 25 < pt[1] < 29:
                ilce_id = name2code[nearest_ilce(pt)]
                imp_method["nearest_muhtarlik_fallback"] += 1
            else:
                raise RuntimeError(f"cannot impute district for pharmacy {r['ECZANE_ID']}")
            kaynak = "tahmin"
            n_imp += 1
        lat, lon = ecz_pt(r)
        con.execute("INSERT INTO eczane VALUES (?,?,?,?,?,?,?,?,?)", (
            int(r["ECZANE_ID"]), r["ADI"], r["TELEFON"] or None, r["ADRES"] or None, lat, lon,
            int(r["BOLGE_ID"]), ilce_id, kaynak))

    # (4) population: sex counts (TÜİK via İzmir BB) + annual growth rate (full precision xlsx)
    sex = read_csv(src / "ilcelerin-cinsiyet-dagilimi.csv")
    _, growth = xlsx_rows(src / "ilcelere-gore-nufus-artis-hizlari-1.xlsx")
    g = {(int(r[0]), tr_upper(r[1].strip())): r[3] for r in growth}
    nrows = 0
    for r in sex:
        yr, name = int(r["TARIH"]), r["ILCE_ADI"].strip()
        con.execute("INSERT INTO nüfus VALUES (?,?,?,?,?)", (name2code[name], yr, int(r["ERKEK"]), int(r["KADIN"]), g.get((yr, name))))
        nrows += 1

    # (5) water subscribers: source has several rows per (year, type, district); summed.
    types = sorted({r["ABONE_TIPI_ADI"] for r in abone})
    type_id = {t: i + 1 for i, t in enumerate(types)}
    con.executemany("INSERT INTO abone_tipi VALUES (?,?)", [(i, t) for t, i in type_id.items()])
    agg = Counter()
    for r in abone:
        agg[(name2code[r["ILCE_ADI"].strip()], type_id[r["ABONE_TIPI_ADI"]], int(float(r["YIL"])))] += int(float(r["ABONE_SAYISI"]))
    con.executemany("INSERT INTO su_abone VALUES (?,?,?,?)", sorted((a, b, c, n) for (a, b, c), n in agg.items()))

    # (6) askıda fatura: mahalle = (district, neighbourhood) pairs that have applications
    ask = read_csv(src / "izsu-askidafatura-yapilan-basvurular.csv")
    mah = {}
    for r in ask:
        key = (r["ILCE"].strip(), r["MAHALLE"].strip())
        if key not in mah:
            mah[key] = len(mah) + 1
    con.executemany("INSERT INTO mahalle VALUES (?,?,?)", [(i, k[1], name2code[k[0]]) for k, i in mah.items()])
    con.executemany("INSERT INTO askıda_fatura_başvuru (mahalle_id, tarih, başvuru_sayısı) VALUES (?,?,?)", [
        (mah[(r["ILCE"].strip(), r["MAHALLE"].strip())], r["TARIH"][:10], int(r["BASVURU_SAYISI"])) for r in ask])
    con.commit()
    log["izmir_ilce"] = {
        "ilçe": len(name2code), "national_code_map": {n: c for n, c in sorted(name2code.items())},
        "code_vote_purity": {code2name[c]: round(v.most_common(1)[0][1] / sum(v.values()), 3) for c, v in votes.items()},
        "nöbet_bölgesi": len(regions), "eczane": len(ecz), "eczane_imputed_tahmin": n_imp, "imputation_method": dict(imp_method),
        "nüfus": nrows, "abone_tipi": len(types), "su_abone": len(agg), "mahalle": len(mah), "askıda_fatura_başvuru": len(ask),
    }
    con.close()


# ----------------------------------------------------------------------------- istanbul_rayli
RAYLI_DDL = """
CREATE TABLE ilçe (
  ilçe_id INTEGER PRIMARY KEY,
  ilçe_adı TEXT NOT NULL
);
CREATE TABLE hat (
  hat_id INTEGER PRIMARY KEY,
  hat_kodu TEXT,
  hat_adı TEXT NOT NULL,
  istasyon_verisi_var INTEGER NOT NULL
);
CREATE TABLE istasyon (
  istasyon_id INTEGER PRIMARY KEY,
  istasyon_adı TEXT NOT NULL,
  hat_id INTEGER NOT NULL REFERENCES hat(hat_id),
  ilçe_id INTEGER NOT NULL REFERENCES ilçe(ilçe_id),
  istasyon_tipi TEXT,
  asansör_sayısı INTEGER,
  yürüyen_merdiven_sayısı INTEGER,
  derinlik_m REAL
);
CREATE TABLE aktarma (
  istasyon_id INTEGER NOT NULL REFERENCES istasyon(istasyon_id),
  hat_id INTEGER NOT NULL REFERENCES hat(hat_id),
  PRIMARY KEY (istasyon_id, hat_id)
);
CREATE TABLE hat_ilçe_uzunluk (
  hat_id INTEGER NOT NULL REFERENCES hat(hat_id),
  ilçe_id INTEGER NOT NULL REFERENCES ilçe(ilçe_id),
  uzunluk_km REAL NOT NULL,
  PRIMARY KEY (hat_id, ilçe_id)
);
CREATE TABLE doğalgaz_abone (
  ilçe_id INTEGER NOT NULL REFERENCES ilçe(ilçe_id),
  yıl INTEGER NOT NULL,
  abone_sayısı INTEGER NOT NULL,
  PRIMARY KEY (ilçe_id, yıl)
);
CREATE TABLE okuryazarlık (
  ilçe_id INTEGER PRIMARY KEY REFERENCES ilçe(ilçe_id),
  okuma_yazma_bilen INTEGER,
  okuma_yazma_bilmeyen INTEGER,
  bilinmeyen INTEGER
);
CREATE TABLE yaşlı_nüfus (
  ilçe_id INTEGER PRIMARY KEY REFERENCES ilçe(ilçe_id),
  erkek_65_üstü INTEGER,
  kadın_65_üstü INTEGER
);
"""

# Lines with station-level data: (source file prefix, hat_kodu, hat_adı).  Codes/names
# for the station-data lines follow the İBB dataset titles; the M5 dataset covers the
# Çekmeköy-Sultanbeyli extension of line M5.
STATION_LINES = [
    ("rayli-sistemler-kabatas-mecidiykoy-mahmutbey-metro-hatti-bilgileri__0", "M7", "Kabataş-Mecidiyeköy-Mahmutbey Metro Hattı"),
    ("rayli-sistemler-dudullu-bostanci-metro-hatti-bilgileri__5", "M8", "Dudullu-Bostancı Metro Hattı"),
    ("rayli-sistemler-umraniye-atasehir-goztepe-metro-hatti-bilgileri__2", "M12", "Ümraniye-Ataşehir-Göztepe Metro Hattı"),
    ("rayli-sistemler-cekmekoy-sultanbeyli-metro-hatti-bilgileri__3", "M5", "Üsküdar-Ümraniye-Çekmeköy-Sultanbeyli Metro Hattı"),
    ("rayli-sistemler-pendik-kaynarca-hastane-metro-hatti-bilgileri__4", None, "Pendik Merkez-Kaynarca Merkez-Fevzi Çakmak (SGH) Metro Hattı"),
    ("rayli-sistemler-kaynarca-tuzla-metro-hatti-bilgileri__3", None, "Kaynarca-Tuzla Metro Hattı"),
]

# Curated mapping from the free-text "Diğer Hatlarla Entegrasyon Durumu" entries to
# line entities: (regex on the integration text) -> (hat_kodu, hat_adı).  The code is
# taken from the text prefix where the source gives one; Marmaray and HIZRAY have none.
INTEGRATION_MAP = [
    (r"^F1 Kabataş-Taksim", ("F1", "Kabataş-Taksim Füniküler Hattı")),
    (r"^T1 Kabataş", ("T1", "Kabataş-Bağcılar Tramvay Hattı")),
    (r"^M2 Yenikapı-Hacıosman", ("M2", "Yenikapı-Hacıosman Metro Hattı")),
    (r"^M11 Gayrettepe", ("M11", "Gayrettepe-İstanbul Havalimanı Metro Hattı")),
    (r"^T5 Eminönü-Alibeyköy", ("T5", "Eminönü-Alibeyköy Tramvay Hattı")),
    (r"^T4 Topkapı", ("T4", "Topkapı-Mescid-i Selam Tramvay Hattı")),
    (r"^M3 Kirazlı", ("M3", "Kirazlı-Olimpiyat-Başakşehir Metro Hattı")),
    (r"^Gebze-Halkalı Banliyö Hattı \(Marmaray\)$", (None, "Gebze-Halkalı Banliyö Hattı (Marmaray)")),
    (r"^M4 Kadıköy", ("M4", "Kadıköy-Sabiha Gökçen Havalimanı Metro Hattı")),
    (r"^HIZRAY$", (None, "HIZRAY")),
    (r"^M5 Üsküdar", ("M5", "Üsküdar-Ümraniye-Çekmeköy-Sultanbeyli Metro Hattı")),
    (r"^M13 Yenidoğan", ("M13", "Yenidoğan-Söğütlüçeşme Metro Hattı")),
    (r"^M10 Pendik", ("M10", "Pendik-Sabiha Gökçen Havalimanı Metro Hattı")),
    (r"^Pendik Merkez-Kaynarca Merkez-Fevzi Çakmak \(SGH\) Metro Hattı$", (None, "Pendik Merkez-Kaynarca Merkez-Fevzi Çakmak (SGH) Metro Hattı")),
]


def build_istanbul_rayli(src: Path, out: Path, log: dict):
    con = new_db(out, RAYLI_DDL)
    # districts: the 39 names of the population file, codepoint order -> 1..39
    hdr, pop = xlsx_rows(find(src, "nufus-bilgileri__0"))
    year = 2024
    pop24 = [r for r in pop if r[0] == year]
    names = sorted({r[1] for r in pop24})
    if len(names) != 39:
        raise RuntimeError(f"expected 39 districts in {year}, got {len(names)}")
    ilce = {n: i + 1 for i, n in enumerate(names)}
    up2name = {tr_upper(n): n for n in names}
    con.executemany("INSERT INTO ilçe VALUES (?,?)", [(i, n) for n, i in ilce.items()])

    # station lines
    hats, hat_rows = {}, []
    for _, code, name in STATION_LINES:
        hats[name] = len(hats) + 1
        hat_rows.append((hats[name], code, name, 1))
    # integration targets (only lines actually referenced), sorted by name
    stations, raw_integrations = [], []
    for prefix, code, name in STATION_LINES:
        h, rows = xlsx_rows(find(src, prefix))
        col = {re.sub(r"\s*\(.*?\)\s*$", "", (c or "")).strip(): i for i, c in enumerate(h)}
        for r in rows:
            sname = (r[col["İstasyon Adı"]] or "").strip()
            code_cell = r[col["İstasyon Kodu"]] if "İstasyon Kodu" in col else None
            if code_cell and str(code_cell).startswith("D"):
                continue  # depot / administrative building, not a station
            integ = r[col["Diğer Hatlarla Entegrasyon Durumu"]]
            uz_key = next(k for k in col if k.startswith("İlçedeki Uzunluğu"))
            asn_key = next(k for k in col if k.startswith("Asansör"))
            ym_key = next(k for k in col if k.startswith("Yürüyen"))
            stations.append({
                "line": name, "ad": sname, "ilce": r[col["İstasyon İlçesi"]].strip(),
                "tip": r[col["İstasyon Tipi"]] if "İstasyon Tipi" in col else None,
                "asansör": r[col[asn_key]], "ym": r[col[ym_key]],
                "derinlik": r[col["İstasyon Derinliği"]] if "İstasyon Derinliği" in col else None,
                "uzunluk": r[col[uz_key]], "metre": "km" not in h[col[uz_key]] and code == "M7",
                "integ": [x.strip() for x in str(integ).split("\n") if x.strip()] if integ else [],
            })
    targets = {}
    unmapped = []
    for s in stations:
        for t in s["integ"]:
            m = next((v for pat, v in INTEGRATION_MAP if re.search(pat, t)), None)
            if m is None:
                unmapped.append(t)
                continue
            s.setdefault("targets", []).append(m)
            if m[1] not in hats:
                targets[m[1]] = m[0]
    if unmapped:
        raise RuntimeError(f"unmapped integration texts: {unmapped}")
    for name in sorted(targets):
        hats[name] = len(hats) + 1
        hat_rows.append((hats[name], targets[name], name, 0))
    con.executemany("INSERT INTO hat VALUES (?,?,?,?)", hat_rows)

    ak, uz = set(), defaultdict(set)
    for i, s in enumerate(stations, start=1):
        dep = s["derinlik"]
        con.execute("INSERT INTO istasyon VALUES (?,?,?,?,?,?,?,?)", (
            i, s["ad"], hats[s["line"]], ilce[s["ilce"]], s["tip"], s["asansör"], s["ym"], dep))
        for _, tname in s.get("targets", []):
            if hats[tname] != hats[s["line"]]:  # an integration with the station's own line is not a transfer
                ak.add((i, hats[tname]))
        if s["uzunluk"] is not None:
            uz[(hats[s["line"]], ilce[s["ilce"]])].add((float(s["uzunluk"]), s["metre"]))
    con.executemany("INSERT INTO aktarma VALUES (?,?)", sorted(ak))
    # length in district: per-district values repeat on every station row; M7 gives
    # per-station metres, so distinct values are summed and converted to km.
    uz_rows = []
    for (h, i), vals in sorted(uz.items()):
        metres = any(m for _, m in vals)
        tot = sum(v for v, _ in vals) / (1000.0 if metres else 1.0)
        if not metres and len(vals) > 1:
            raise RuntimeError(f"conflicting km lengths for line {h} district {i}: {vals}")
        uz_rows.append((h, i, round(tot, 6)))
    con.executemany("INSERT INTO hat_ilçe_uzunluk VALUES (?,?,?)", uz_rows)

    # natural-gas subscribers (İGDAŞ): files for 2023 (cumulative 1990-2023), 2024, 2025
    gas = 0
    for idx, yr in ((0, 2023), (1, 2024), (2, 2025)):
        _, rows = xlsx_rows(find(src, f"ilcelere-gore-abone-sayilari__{idx}"))
        for r in rows:
            if r[0] and isinstance(r[1], (int, float)) and str(r[0]).strip() in up2name:
                con.execute("INSERT INTO doğalgaz_abone VALUES (?,?,?)", (ilce[up2name[str(r[0]).strip()]], yr, int(r[1])))
                gas += 1
    # literacy, population 15+ (TÜİK 2024 via İBB)
    _, lit = xlsx_rows(find(src, "ilce-bazli-okuma-yazma-bilen-bilmeyen-kisi-sayisi__1"))
    lit_rows = [(ilce[r[0].strip()], int(r[2]), int(r[3]), int(r[1])) for r in lit if r[0] and r[0].strip() in ilce]
    con.executemany("INSERT INTO okuryazarlık VALUES (?,?,?,?)", lit_rows)
    # population 65+ by sex, 2024
    idx65 = [i for i, c in enumerate(hdr) if c and re.search(r"ve (65-69|70-74|75-79|80-84|85-89|90\+)$", c)]
    y_rows = []
    for r in pop24:
        e = sum(r[i] or 0 for i in idx65 if hdr[i].startswith("Erkek"))
        k = sum(r[i] or 0 for i in idx65 if hdr[i].startswith("Kadın"))
        y_rows.append((ilce[r[1]], e, k))
    con.executemany("INSERT INTO yaşlı_nüfus VALUES (?,?,?)", y_rows)
    con.commit()
    log["istanbul_rayli"] = {
        "ilçe": len(ilce), "hat": len(hat_rows), "istasyon": len(stations), "aktarma": len(ak),
        "hat_ilçe_uzunluk": len(uz_rows), "doğalgaz_abone": gas, "okuryazarlık": len(lit_rows), "yaşlı_nüfus": len(y_rows),
    }
    con.close()


# ----------------------------------------------------------------------------- main
def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default="2026-12-15")
    ap.add_argument("--out", default=str(ROOT / "databases" / "native_build"))
    ap.add_argument("--src", default=None, help="folder holding izmir/ and istanbul/ (e.g. an extracted "
                    "archive/native_snapshot_<date>/sources); default data/raw/native_sources/<snapshot>")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    base = Path(a.src) if a.src else ROOT / "data" / "raw" / "native_sources" / a.snapshot
    out = Path(a.out)
    log = {"snapshot": a.snapshot}
    build_izmir_ulasim(base / "izmir", out / "izmir_ulasim" / "izmir_ulasim.sqlite", log)
    build_izmir_ilce(base / "izmir", out / "izmir_ilce" / "izmir_ilce.sqlite", log)
    build_istanbul_rayli(base / "istanbul", out / "istanbul_rayli" / "istanbul_rayli.sqlite", log)
    log["source_sha256"] = {str(p.relative_to(base)).replace(os.sep, "/"): sha256(p)
                            for p in sorted(base.rglob("*")) if p.is_file() and not p.name.startswith("_")}
    log["db_sha256"] = {p.parent.name: sha256(p) for p in sorted(out.rglob("*.sqlite"))}
    with open(out / "build_manifest.json", "w", encoding="utf-8") as f:
        json.dump(log, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in log.items() if k not in ("source_sha256",)}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
