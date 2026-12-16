# Report number audit

Every macro used in `report/progress_report.tex` recomputed from raw saved results (predictions, official evaluator logs, baseline logs, fidelity CSV), rounded once (half-up) from exact counts. Nothing re-run.

Checked: 73; mismatches: 0

| Value | Recomputed | In report | Status |
|---|---|---|---|
| `BlAbs` | 1.2 | 1.2 | OK |
| `BlN` | 1034 | 1034 | OK |
| `BlRel` | 1.6 | 1.6 | OK |
| `BlTS` | 72.2 | 72.2 | OK |
| `BlTSEasy` | 91.9 | 91.9 | OK |
| `BlTSExtra` | 39.8 | 39.8 | OK |
| `BlTSHard` | 62.1 | 62.1 | OK |
| `BlTSMedium` | 77.4 | 77.4 | OK |
| `ColPermEn` | 79.4 | 79.4 | OK |
| `ColPermTr` | 60.4 | 60.4 | OK |
| `EmEn` | 54.0 | 54.0 | OK |
| `EmTr` | 34.8 | 34.8 | OK |
| `EnEasy` | 88.7 | 88.7 | OK |
| `EnExtra` | 54.9 | 54.9 | OK |
| `EnHard` | 73.1 | 73.1 | OK |
| `EnMedium` | 80.9 | 80.9 | OK |
| `ExEn` | 77.2 | 77.2 | OK |
| `ExTr` | 59.8 | 59.8 | OK |
| `FlipExecOk` | 93 | 93 | OK |
| `FlipTotal` | 104 | 104 | OK |
| `GapAbs` | 17.4 | 17.4 | OK |
| `GapEasy` | 16.5 | 16.5 | OK |
| `GapExtra` | 22.0 | 22.0 | OK |
| `GapHard` | 12.8 | 12.8 | OK |
| `GapMedium` | 17.8 | 17.8 | OK |
| `GapRel` | 22.5 | 22.5 | OK |
| `LatMedEn` | 2.78 | 2.78 | OK |
| `LatMedTr` | 2.82 | 2.82 | OK |
| `McNemarP` | <10^{-4} | <10^{-4} | OK |
| `NEasy` | 115 | 115 | OK |
| `NExtra` | 82 | 82 | OK |
| `NHard` | 78 | 78 | OK |
| `NMedium` | 225 | 225 | OK |
| `NatEX` | 31.5 | 31.5 | OK |
| `NatEXCaseFold` | 13.8 | 13.8 | OK |
| `NatEXCatA` | 22.5 | 22.5 | OK |
| `NatEXCatB` | 42.5 | 42.5 | OK |
| `NatEXCatC` | 20.0 | 20.0 | OK |
| `NatEXCatD` | 42.5 | 42.5 | OK |
| `NatEXCatE` | 30.0 | 30.0 | OK |
| `NatEXCokZor` | 18.8 | 18.8 | OK |
| `NatEXIlce` | 21.4 | 21.4 | OK |
| `NatEXKolay` | 38.5 | 38.5 | OK |
| `NatEXOrta` | 32.6 | 32.6 | OK |
| `NatEXRayli` | 50.0 | 50.0 | OK |
| `NatEXUlasim` | 25.7 | 25.7 | OK |
| `NatEXVer` | 32.0 | 32.0 | OK |
| `NatEXZor` | 30.4 | 30.4 | OK |
| `NatEXvTen` | 32.0 | 32.0 | OK |
| `NatFid` | 181 | 181 | OK |
| `NatLatMed` | 3.38 | 3.38 | OK |
| `NatNCaseFold` | 29 | 29 | OK |
| `NatNVer` | 181 | 181 | OK |
| `NatSchema` | 8.5 | 8.5 | OK |
| `NatSyntax` | 0.0 | 0.0 | OK |
| `NatValid` | 90.5 | 90.5 | OK |
| `PairBoth` | 282 | 282 | OK |
| `PairEnOnly` | 104 | 104 | OK |
| `PairNeither` | 97 | 97 | OK |
| `PairTrOnly` | 17 | 17 | OK |
| `SchemaEn` | 2.8 | 2.8 | OK |
| `SchemaTr` | 4.4 | 4.4 | OK |
| `SyntaxEn` | 0.0 | 0.0 | OK |
| `SyntaxTr` | 0.0 | 0.0 | OK |
| `TSEn` | 74.0 | 74.0 | OK |
| `TSTr` | 52.4 | 52.4 | OK |
| `TrEasy` | 72.2 | 72.2 | OK |
| `TrExtra` | 32.9 | 32.9 | OK |
| `TrHard` | 60.3 | 60.3 | OK |
| `TrMedium` | 63.1 | 63.1 | OK |
| `ValidEn` | 97.2 | 97.2 | OK |
| `ValidTr` | 95.0 | 95.0 | OK |
| Table hardness, extra row (EN/TR/gap) | 54.9/32.9/22.0 | 54.9/32.9/22.0 | OK |

Not recomputed here (taken from their own sources and spot-checked): baseline EX/EM/latency figures (`results/baseline_reproduction/*_metrics.json`), dataset statistics (`results/dataset_validation.json`).
