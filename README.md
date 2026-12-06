# Product Reconciler

A local command-line tool that compares farmer product extracts with a catalogue,
routes uncertain candidates to review, updates only approved `price`,
`mrp_price`, and `stock` cells, and writes an audit report.

## Run

Use Python 3.11 or newer. From this directory:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python main.py
```

The default inputs are under `data/input/`; results go to `output/`. Use
`--catalogue`, `--farmer`, `--config`, and `--output` to select other paths.
`--override-import` explicitly allows rerunning an input pair already recorded
as completed. Place the supplied input workbooks under `data/input/`; input
workbooks and generated outputs are kept out of version control.

Semantic matching uses `sentence-transformers/all-MiniLM-L6-v2` from a local
directory. Put it at `data/models/all-MiniLM-L6-v2`, set
`PRODUCT_RECONCILER_MODEL_PATH`, or let the tool discover an existing local
Hugging Face cache. The tool does not download a model or call a paid AI API.

## Architectural decisions

- Keep the app as a local CLI; it needs no web service, remote database, or
  distributed worker system for this assignment.
- Preserve source workbooks and write a separate catalogue copy. Only approved
  `price`, `mrp_price`, and `stock` cells may change.
- Treat taxonomy and stock units as explicit compatibility rules. Unverified
  categories, incompatible units, and ambiguous candidates go to review or
  unmatched output instead of being guessed.
- Run deterministic checks first; use local, cached embeddings only when the
  matching strategy calls for semantic evidence. Similarity is not a calibrated
  probability and cannot override validation gates.
- Validate reports and catalogue outputs before marking an import complete;
  keep import hashes in SQLite to prevent accidental duplicate stock increments.

See [the architecture decision record](docs/ARCHITECTURE_DECISIONS.md) for the
reasoning and trade-offs.

## Safety behavior

- Original input workbooks are read-only. The catalogue output is a separate
  `.xlsx` file.
- A match is updated only when the configured confidence, evidence coverage,
  candidate margin, attributes, prices, and pack arithmetic pass their gates.
- Unmatched and uncertain supplier records are reported. They are never inserted
  into the catalogue.
- `Count of Pack` must agree with `Delivered Qnty / Pack Size`, and the farmer
  pack must fit the catalogue's stock unit.
- Unusually large catalogue stock values require review.
- SQLite records completed import hashes to prevent accidental double stock
  increments.
- Every run validates that all farmer rows are represented exactly once in the
  decision report, all catalogue rows are accounted for, approved cell changes
  tally with the match report, and both source sheets remain unchanged.

See [DATA_INSPECTION.md](DATA_INSPECTION.md), [ARCHITECTURE.md](ARCHITECTURE.md),
[MATCHING_STRATEGY.md](MATCHING_STRATEGY.md), and [TESTING.md](TESTING.md) for
the inspected data, implementation details, scoring rules, and checks.

For the file-by-file inventory and end-to-end explanation, see
[the codebase file guide](docs/CODEBASE_FILE_GUIDE.md) and
[the system walkthrough](docs/SYSTEM_WALKTHROUGH.md). The interactive,
source-backed diagrams are indexed in [docs/architecture](docs/architecture/README.md).

## Assignment handoff

For submission, attach `output/Matching_Report.xlsx` and
`output/Updated_Product_Catalogue.xlsx` as result files. They are small
standalone workbooks and are intentionally excluded from Git. Use the project
repository link for source and documentation:
<https://github.com/Raphel6969/sudh_desi_assignment>.

Do not upload the entire working folder: virtual environments, local model
weights, caches, and installed tooling are unnecessary. If the submission form
requires a source archive, make a clean archive without those generated files.
See [submission notes](docs/SUBMISSION_NOTES.md) for a ready-to-paste note and
the file checklist.
