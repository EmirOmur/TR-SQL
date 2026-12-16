# Related Work and Research Gap — TR-SQL (Month 1)

All 20 references below were checked against primary sources on 2026-12-15 (ACL Anthology, PVLDB,
AAAI OJS, NeurIPS, arXiv, IEEE Access PDF, official documentation). Bibliographic data is in
`report/references.bib`; a structured comparison is in `literature/paper_comparison.csv`.
Numbers quoted here are only those we read in the primary source; anything we could not read
verbatim is marked as such.

## 1. Cross-domain Text-to-SQL and its evaluation

**Spider** [yu2018spider] established the cross-domain setting: 10,181 questions and 5,693 SQL
queries over 200 databases, with train/dev/test split *by database*, so a parser must generalise to
unseen schemas. Spider introduced component-level exact-set match and execution metrics and a
four-level hardness scheme (easy/medium/hard/extra) that we reuse unchanged.
**Test-suite accuracy** [zhong2020testsuite] showed that executing on a single database yields
false positives (different SQL that happens to return the same rows) and that string-level match
yields false negatives; it distils a small suite of databases per schema and is the de-facto
standard for Spider-dev EX. **BIRD** [li2023bird] moved to large, dirty, value-rich databases
(12,751 pairs, 95 DBs, 33.4 GB) and showed that *database values* — not only the schema — are a
first-class difficulty (ChatGPT 40.08% EX vs. 92.96% human). Pourreza & Rafiei
[pourreza2023evaluating] re-examined Spider/BIRD by hand and found that a sizeable share of
"errors" stem from ambiguous questions or imperfect gold SQL, which is why our error analysis
must separate model errors from annotation artefacts.

*Synthesis.* Execution-based evaluation on a real DBMS is necessary but not sufficient; the value
layer (what is stored, how it is compared) is a separate source of failure that schema-centric
metrics hide. This is the layer at which Turkish case folding and collation act.

## 2. From specialised parsers to LLMs

Pre-LLM systems attacked the schema-linking problem architecturally: **RAT-SQL**
[wang2020ratsql] encodes question–schema relations with relation-aware self-attention;
**PICARD** [scholak2021picard] constrains decoding to syntactically/schema-valid SQL;
**RESDSQL** [li2023resdsql] decouples schema linking (a ranking step) from skeleton parsing.
All three treat schema linking — mapping words to tables/columns/values — as *the* core problem,
and all were developed and tuned on English.

With LLMs the problem moved into the prompt. Rajkumar et al. [rajkumar2022evaluating] showed that
Codex is a strong zero-shot baseline (best ≈67% EX, 56.5% test-suite on Spider dev).
Chang & Fosler-Lussier [chang2023prompt] showed that schema serialisation (CREATE TABLE, foreign
keys, sample rows) and prompt length materially change accuracy — so any cross-lingual comparison
must hold the schema representation fixed. **DIN-SQL** [pourreza2023dinsql] decomposes the task
(schema linking → classification → generation → self-correction); **DAIL-SQL** [gao2024dailsql]
systematically benchmarks question representation, example selection and organisation (86.6% EX
on the Spider leaderboard with GPT-4). Open-weight code models then closed much of the gap:
the **Qwen2.5-Coder** report [hui2024qwen25coder] evaluates Text-to-SQL with a unified prompt
following [chang2023prompt], and **OmniSQL** [li2025omnisql] fine-tunes Qwen2.5-Coder on 2.5M
synthetic pairs and publishes a full open evaluation pipeline. OmniSQL's Table 4 reports
Qwen2.5-Coder-7B-Instruct at **73.4** (Spider dev, greedy, test-suite accuracy) and **82.2**
(Spider test, greedy, EX); these are the published numbers we reproduce (Section "Baseline").

*Synthesis.* Prompting work demonstrates that small changes in how the question and schema are
presented move EX by several points. A language switch is exactly such a change, but none of
these papers measure it: they are English-only.

## 3. Multilingual Text-to-SQL

Translation-based benchmarks extend Spider: **CSpider** [min2019cspider] (Chinese questions,
English schema), Portuguese/Spanish/French variants with **mRAT-SQL+GAP** [jose2021mratsql]
(best Portuguese model ≈83% of the English baseline), and **MultiSpider** [dou2023multispider]
(seven languages; finds that language-specific properties make both lexical and structural
challenges harder). These works mostly study *trained parsers* and typologically different
languages, but not an agglutinative language with a non-ASCII casing system.

## 4. Turkish Text-to-SQL (prior work — our novelty is refined accordingly)

TR-SQL is **not** the first Turkish Text-to-SQL resource:

* **TUR2SQL** [kanburoglu2023tur2sql] — 10,809 Turkish NL/SQL pairs; SQLNet and ChatGPT baselines.
* **TURSpider** [kanburoglu2024turspider] — a human translation of Spider train+dev (1,034 dev
  rows) by three students with two cross-checking rounds. Crucially, it translates **database
  names, table names, column names, questions and SQL** (cell values remain the original English
  data). It reports dev EX of 55.99 (GPT-3.5 Turbo), 57.25 (GPT-4) and 58.22 (fine-tuned
  TurkcellSQL) and an error analysis attributing schema errors to Turkish-character substitutions
  (`öğrenci`→`ogrenci`), plural-suffix errors (`arabalar`→`araba`) and hallucinated identifiers.
* **BIRDTurk** [aktas2026birdturk] — Turkish adaptation of BIRD train+dev with schema-only
  localisation (identifiers translated, cell values untranslated); its abstract reports a
  consistent Turkish degradation attributed to linguistic divergence and pre-training
  under-representation. (Its per-setting EN/TR numbers were not read verbatim by us and are not
  quoted.)

Turkish morphology itself is well characterised: Oflazer's two-level description
[oflazer1994turkish] encodes Turkish phonology with 22 two-level rules and agglutinative
morphotactics as finite-state machines — the reason a single schema concept (`öğrenci`) surfaces
as many inflected forms (`öğrencilerin`, `öğrenciye`, …) that a schema linker must normalise.

## 5. Database-specific behaviour of Turkish text

Turkish has four distinct I-letters: `I/ı` (dotless) and `İ/i` (dotted). Unicode defines
language-sensitive case mappings for them only in `SpecialCasing.txt`
[unicode_specialcasing]; SQLite's built-in `lower()`, `upper()`, `LIKE` and `NOCASE` fold
ASCII letters only [sqlite_lower]. We measured this in our runtime
(`reports/turkish_sql_semantics.md`, SQLite 3.51.2): e.g. `lower('IĞDIR')` returns `iĞdir`,
`'İSTANBUL' = 'istanbul' COLLATE NOCASE` is false, and NFC/NFD variants of `Gölbaşı` compare
unequal under `=` and `LIKE`. A model that writes a perfectly reasonable value predicate
(`WHERE lower(il) = 'istanbul'`) can therefore be *linguistically* right and *database*-wrong.
No Text-to-SQL paper we found evaluates this layer.

## 6. Research gap

1. **No controlled measurement of the question-language effect.** TURSpider and BIRDTurk change
   the question *and* the schema identifiers simultaneously (and TURSpider's SQL), so the observed
   Turkish drop confounds question understanding with identifier linking. Our Spider-500 keeps the
   English schema, databases and gold SQL byte-identical and changes only the question language,
   giving a paired, within-question estimate of RQ1 for open-weight models that run on commodity
   hardware.
2. **No Turkish benchmark with Turkish cell values.** In TURSpider and BIRDTurk the data remain
   English, so Turkish case folding, collation and Unicode normalisation in *value matching* are
   never exercised. Our Native-200 set is written over Turkish open-data schemas whose identifiers
   *and* values are Turkish (e.g. `IZBAN` vs `İzban`, `TINAZTEPE`), and 29 questions are
   deliberately tagged `case_folding`, 4 `noktasız_i`, 7 `ascii_katlama`.
3. **No error taxonomy separating linguistic from DBMS-specific failures.** Prior Turkish error
   analyses stop at identifier errors. RQ2 separates (a) linguistic errors — schema linking under
   morphology, suffix stripping, lexical mismatch — from (b) database-specific errors — collation,
   case folding, encoding/normalisation — which call for different remedies (model/prompt vs.
   DBMS configuration such as ICU collations).

**Refined contribution.** A human-verified, *paired* EN/TR Spider subset plus a native Turkish
set with Turkish values, an open and reproducible evaluation harness, and a two-level
(linguistic vs. database-specific) error analysis of open LLMs. We do not claim to provide the
first Turkish Text-to-SQL dataset.
