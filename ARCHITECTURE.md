# Architecture

The application is a local modular monolith. It reads Excel data, validates and
normalizes product attributes, generates a bounded candidate set, runs exact,
fuzzy, attribute, and optional semantic evidence, applies a centralized
confidence decision, then writes approved values and reports.

## Modules

- `core/ingestion.py` identifies the actual workbook container and reads rows
  without changing source files. OOXML workbooks are read from their byte
  streams even when their extension says `.xls`; genuine BIFF files use `xlrd`.
- `core/reconcile.py` uses Pandas for tabular validation and duplicate-identifier
  checks before it builds canonical records for matching.
- `core/normalization.py`, `core/attributes.py`, `core/taxonomy.py`, and
  `core/validation.py` normalize names and units, extract sizes, represent
  categories, and report invalid data.
- `core/candidate_generation.py` ranks a bounded list by category, tokens, and
  size without dropping unknown attributes as if they matched.
- `matching/` contains independent exact, fuzzy, attribute, and semantic
  strategies. Fuzzy scoring uses RapidFuzz when installed; a labeled standard
  library fallback can order review candidates, but is marked unavailable and
  excluded from confidence scoring.
- `core/confidence.py` centralizes thresholds, evidence coverage, ambiguity
  margin, and update eligibility.
- `core/orchestrator.py` runs exact first, fuzzy and attributes concurrently,
  and semantic matching when fuzzy evidence remains uncertain. It retries a
  failed worker once and reports unavailable workers explicitly.
- `infrastructure/` contains the local model loader, a versioned SQLite
  embedding cache, and the SQLite import ledger.
- `core/updater.py` edits only numeric OOXML cell values in a temporary package,
  validates the result, then publishes a separate output workbook. This keeps
  unsupported workbook XML parts from being rewritten by a general workbook
  serializer.
- `reporting/excel_reports.py` generates the six-sheet audit report.

## Runtime flow

`main.py` loads `config.yaml`, hashes both inputs, checks the import ledger,
reads the two expected sheets, validates rows, and processes each farmer row.
Approved changes are written to `output/Updated_Product_Catalogue.xlsx`;
decisions, candidates, validation findings, and execution metrics are written to
`output/Matching_Report.xlsx` and `output/logs/`.

Before an import is committed in the ledger, the generated workbooks are checked
against the source: every farmer row must occur once across matched, review, and
unmatched tabs; every catalogue row must be either updated or listed as not
updated; approved values must agree with the match report; and source hashes must
remain unchanged. A failed check prevents the import from being marked complete.

The embedding cache key includes both normalized source text content and model
version. Import IDs combine the catalogue and farmer file hashes. A duplicate
completed import is rejected unless `--override-import` is passed.

## Data-driven taxonomy choice

The sample has a broad supplier category `Vegetables`, while a Yellow Capsicum
catalogue row is filed under `Veggies & Fruits / Salads`. Therefore the default
resolver maps broad supplier categories to the catalogue parent category and
leaves subcategory unconstrained when the supplier does not provide one. More
specific supplier categories map to explicit catalogue subcategories. Aliases
are configurable in `config.yaml`.

## Boundaries

There is no UI, service, or distributed infrastructure. The local model is not
copied into the repository; it must be present in the configured project
directory or a local Hugging Face cache. Similarity scores are ranking evidence,
not calibrated probabilities. The supplied data is too small to calibrate
statistical match probabilities or benchmark large-catalogue performance.
