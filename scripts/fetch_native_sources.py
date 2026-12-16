"""Download the open-data files used to rebuild the native Turkish databases.

    python scripts/fetch_native_sources.py [--snapshot YYYY-MM-DD]

Writes data/raw/native_sources/<snapshot>/{izmir,istanbul}/ and a _download_log.txt.
NOTE: several İzmir files (ESHOT announcements, stops, connected-line working hours,
pharmacy list) are republished daily, so a fresh download will differ from the
2026-12-15 snapshot whose SHA-256 hashes are recorded in
databases/native/build_manifest.json.  Use the archived snapshot for exact rebuilds.
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IZ = "https://acikveri.bizizmir.com/dataset"
IBB = "https://data.ibb.gov.tr/dataset"

IZMIR = {
    # izmir_ulasim (ESHOT, İzmir Büyükşehir Belediyesi)
    "eshot-otobus-hatlari.csv": "https://openfiles.izmir.bel.tr/211488/docs/eshot-otobus-hatlari.csv",
    "eshot-otobus-duraklari.csv": "https://openfiles.izmir.bel.tr/211488/docs/eshot-otobus-duraklari.csv",
    "eshot-otobus-baglantili-hatlar.csv": "https://openfiles.izmir.bel.tr/211488/docs/eshot-otobus-baglantili-hatlar.csv",
    "eshot-otobus-hat-duyurulari.csv": "https://openfiles.izmir.bel.tr/211488/docs/eshot-otobus-hat-duyurulari.csv",
    "eshot_baglanti_tipleri.json": "https://acikveriwapi.izmir.bel.tr/AcikVeriEshot/Hatlar/BaglantiTipleriniGetir",
    # izmir_ilce
    "eczane-listesi.csv": "https://openfiles.izmir.bel.tr/111324/docs/eczane-listesi.csv",
    "izbb-muhtarliklar.csv": f"{IZ}/e1616f3c-51c0-4176-ba40-d5d8647c094e/resource/7d0b7f55-9ec2-4e35-91f8-0fd0aceefa18/download/izbb-muhtarliklar.csv",
    "yillik-ilce-abone-sayilari.xlsx": f"{IZ}/ad72206b-dfac-4d91-a106-429a862f2ba1/resource/62f4cf31-9ca8-4713-9967-6f1d719e22ad/download/yillik-ilce-abone-sayilari.xlsx",
    "izsu-askidafatura-yapilan-basvurular.csv": "https://openfiles.izmir.bel.tr/309436/docs/izsu-askidafatura-yapilan-basvurular.csv",
    "ilcelerin-cinsiyet-dagilimi.csv": f"{IZ}/3496ba77-614c-4688-b2f9-b0cbfe0e2801/resource/262b8404-3401-4fbb-8438-4a6323976aa7/download/ilcelerin-cinsiyet-dagilimi.csv",
    "ilcelere-gore-nufus-artis-hizlari-1.xlsx": f"{IZ}/036f4103-cb8e-4ca5-9879-dc2545156ce6/resource/994ef35f-d59d-422a-a943-876d2e04836b/download/ilcelere-gore-nufus-artis-hizlari-1.xlsx",
}

# İBB package -> list of (resource index used by the builder, url)
ISTANBUL = {
    "rayli-sistemler-kabatas-mecidiykoy-mahmutbey-metro-hatti-bilgileri__0": f"{IBB}/1f606582-34cb-46e8-b6a8-04da8b30af58/resource/8ed31dca-21a2-4972-bd0e-4591cb771168/download/rayl-sistemler-kabata-mecidiyekoy-mahmutbey-metro-hatt-bilgileri.xlsx",
    "rayli-sistemler-dudullu-bostanci-metro-hatti-bilgileri__5": f"{IBB}/694d4928-82d7-4cbc-b0f8-717ac4713df7/resource/5e7608cd-5c2f-4d1a-95ac-e593773ff90f/download/2025-yl-rayl-sistemler-dudullu-bostanc-metro-hatt-bilgileri.xlsx",
    "rayli-sistemler-umraniye-atasehir-goztepe-metro-hatti-bilgileri__2": f"{IBB}/48152e0b-89c0-4547-bf21-653ee99ef8e2/resource/f9d2c10e-d55b-46f1-84a5-a95878cdad80/download/2025-yl-umraniye-atasehir-goztepe-metro-hatt-bilgileri.xlsx",
    "rayli-sistemler-cekmekoy-sultanbeyli-metro-hatti-bilgileri__3": f"{IBB}/e8016fd6-d159-4456-8ca0-9c3a67dc29e1/resource/2ed68c66-252b-4a6b-a67c-5e71659049fd/download/2025-yl-rayl-sistemler-cekmekoy-sultanbeyli-metro-hatt-bilgileri.xlsx",
    "rayli-sistemler-pendik-kaynarca-hastane-metro-hatti-bilgileri__4": f"{IBB}/3365c61a-a1a3-47e2-b0b2-281ea9ff2e7d/resource/971a7542-ddf4-4c4a-913b-ebc7b351e5d8/download/2025-yl-rayl-sistemler-pendik-kaynarca-hastane-metro-hatt-bilgileri.xlsx",
    "rayli-sistemler-kaynarca-tuzla-metro-hatti-bilgileri__3": f"{IBB}/fde48260-b86e-4834-99c9-8d516eb3970c/resource/69c176a2-3f96-4cbb-afe6-e4f3aabe6107/download/2023-yl-rayl-sistemler-kaynarca-icmeler-metro-hatt-bilgileri.xlsx",
    "ilcelere-gore-abone-sayilari__0": f"{IBB}/5114dd66-e529-4587-afe8-e1461b75238a/resource/b6a8daa2-074d-4536-ae68-a6fe15b965c9/download/ilcelere-gore-abone-sayilari-1990-2023.xlsx",
    "ilcelere-gore-abone-sayilari__1": f"{IBB}/5114dd66-e529-4587-afe8-e1461b75238a/resource/dcd3139a-b481-480f-b619-fac280599ed2/download/ilcelere-gore-abone-sayilari-2024.xlsx",
    "ilcelere-gore-abone-sayilari__2": f"{IBB}/5114dd66-e529-4587-afe8-e1461b75238a/resource/e7179779-a16c-4c26-89c5-dce6e30e8082/download/ilcelere-gore-abone-sayilari-2025.xlsx",
    "ilce-bazli-okuma-yazma-bilen-bilmeyen-kisi-sayisi__1": f"{IBB}/95f255be-d891-4f9e-8874-ac0453f87cb6/resource/7f986a21-af37-4986-977f-658e27292dae/download/ilce-baznda-okuma-yazma-bilen-bilmeyen.xlsx",
    "nufus-bilgileri__0": f"{IBB}/6646992d-e1cf-4d5b-bb79-3f92dcc3fc38/resource/da5a16eb-50a2-4264-88d1-92e4a859a8f7/download/nufus-bilgileri.xlsx",
}


def fetch(url: str, dest: Path, log):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (research dataset fetch)"})
    data = urllib.request.urlopen(req, timeout=300).read()
    dest.write_bytes(data)
    log.write(f"{dest.name}\t200\t{len(data)}\t{url}\n")
    print(f"ok  {dest.name} ({len(data)} bytes)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", default=dt.date.today().isoformat())
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    base = ROOT / "data" / "raw" / "native_sources" / a.snapshot
    for sub, files in (("izmir", {k: v for k, v in IZMIR.items()}), ("istanbul", {f"{k}__{v.rsplit('/', 1)[-1]}": v for k, v in ISTANBUL.items()})):
        d = base / sub
        d.mkdir(parents=True, exist_ok=True)
        with open(d / "_download_log.txt", "a", encoding="utf-8") as log:
            for name, url in files.items():
                fetch(url, d / name, log)


if __name__ == "__main__":
    main()
