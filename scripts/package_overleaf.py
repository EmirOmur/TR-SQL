"""Package the progress report as an Overleaf-ready ZIP: report/progress_report_overleaf.zip

Contents (flat project root, as Overleaf expects):
  main.tex                    (= report/progress_report.tex; Overleaf compiles main.tex by default)
  results_macros.tex          numbers, generated from saved results by scripts/make_report_macros.py
  *_table.tex                 tables generated from saved results (hardness, native, failures, native DBs)
  references.bib
  figures/en_tr_gap.pdf       figure(s) referenced by the report
  progress_report.pdf         locally compiled reference PDF (tectonic)
  README_OVERLEAF.txt
acmart.cls and ACM-Reference-Format.bst are provided by Overleaf's TeX Live; no other packages are needed.
Compiler: XeLaTeX (the reference PDF is built with tectonic, a XeTeX engine). Checks that every \\input / \\includegraphics / \\bibliography target is in the ZIP.
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REP = ROOT / "report"
OUT = REP / "progress_report_overleaf.zip"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    tex = (REP / "progress_report.tex").read_text(encoding="utf-8")
    files = {"main.tex": tex.encode("utf-8")}
    inputs = sorted(set(re.findall(r"\\input\{([^}]+)\}", tex)))
    for name in [f"{i}.tex" if not i.endswith(".tex") else i for i in inputs] + ["references.bib", "progress_report.pdf"]:
        p = REP / name
        if not p.exists():
            raise SystemExit(f"missing {p}; run make_report_macros.py and compile first")
        files[name] = p.read_bytes()
    for g in re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", tex):
        src = ROOT / "figures" / g
        if not src.exists():
            raise SystemExit(f"figure {g} not found in figures/")
        files[f"figures/{g}"] = src.read_bytes()
    for inc in re.findall(r"\\input\{([^}]+)\}", tex):
        if f"{inc}.tex" not in files and inc not in files:
            raise SystemExit(f"\\input{{{inc}}} target missing")
    for b in re.findall(r"\\bibliography\{([^}]+)\}", tex):
        assert f"{b}.bib" in files, b
    files["README_OVERLEAF.txt"] = (
        "TR-SQL Month-1 progress report (CMP461, P7)\n\n"
        "1. Overleaf > New Project > Upload Project > select this ZIP.\n"
        "2. Menu > Settings: Compiler = XeLaTeX (same engine as the reference build, tectonic/XeTeX;\n"
        "   handles the Turkish characters natively), main document = main.tex.\n"
        "3. acmart and ACM-Reference-Format are part of Overleaf's TeX Live.\n\n"
        "All numbers come from results_macros.tex, which is generated from saved experiment results\n"
        "(scripts/make_report_macros.py in the repository); do not edit numbers by hand.\n"
        "progress_report.pdf is the reference build (tectonic, 2026-12-16).\n").encode("utf-8")
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in sorted(files.items()):
            z.writestr(name, data)
    print(OUT, sorted(files))


if __name__ == "__main__":
    main()
