# System Walkthrough

Product Reconciler is a local Python command-line program. It reads a farmer order extract and a product catalogue, finds a plausible catalogue row for each farmer row, and updates a separate catalogue copy only when every approval gate passes. There is no web server, user interface, remote API, or distributed worker service.

## 1. Start the application

Run `python main.py` from the repository root. `main.py` parses the two input paths, config path, output directory, and optional `--override-import`, then calls `core.reconcile.reconcile()`. Defaults point to the two `.xls`-named files under `data/input/`, `config.yaml`, and `output/`.

The two inputs are hashed before processing. Their pair of hashes forms the import ID. The import ledger is checked before opening the workbooks: if that same ID has already completed, the run stops unless `--override-import` was explicitly passed.

## 2. Read and validate the Excel inputs

`core.ingestion.read_table()` checks the file container and reads the named worksheet. The supplied `.xls` files are actually OOXML ZIP workbooks; the reader opens them as bytes and uses `openpyxl`. A true legacy BIFF workbook uses the conditional `xlrd` branch. The reader returns column names, row dictionaries, and original worksheet row numbers without writing to either source.

The coordinator expects the catalogue sheet `Products` and farmer sheet `Product Orders`. Schema, required numeric values, and farmer pack arithmetic are checked before matching. Catalogue duplicate identifiers are recorded as warnings because a repeated code cannot safely establish a unique exact match. These source findings and identifier warnings go to separate report tabs.

## 3. Normalize records and generate candidates

`catalogue_product()` and `farmer_product()` turn each source dictionary into a `CanonicalProduct`. The original values stay attached, while names, categories, brands, product variants, item codes, and sizes are exposed in a consistent shape. Unicode name normalization preserves meaningful descriptors; unit normalization maps supported mass and volume measures to base units while keeping piece, bundle, and punnet dimensions distinct.

The catalogue is indexed by normalized category, subcategory, and name tokens. For each farmer row, `generate_candidates()` retrieves a shortlist and ranks it using token overlap, verified category compatibility, and size evidence. A known taxonomy conflict is removed; unknown taxonomy or size information remains visible for a later review decision. The configured cap is 50 candidates.

## 4. Run the match strategies progressively

The exact worker runs first. `match_exact()` supports a unique item-code lookup when its optional item-code argument is supplied, then checks normalized parent/variant identity. The current `reconcile()` caller does not pass an item code, so the normal import path uses normalized parent/variant identity. Duplicate identifiers and multiple matching variants are reported as collisions rather than silently choosing one.

When the exact result is not a definitive unique item-code match, fuzzy name and attribute tasks are scheduled together. Fuzzy matching uses RapidFuzz’s ratio and token-based scores, with a marked `difflib` fallback if RapidFuzz is unavailable. Attribute checking uses the explicit category alias mapping and checks category/subcategory, pack-size dimension and overlap, and brand. The current code computes the attribute results before scheduling the small worker wrapper that returns them.

Semantic matching is conditional. The orchestrator runs it when fuzzy work is unavailable, there are no scores, the top fuzzy score is below 95, or the gap between the top two scores is less than 8. Otherwise semantic work is marked skipped. Each actual strategy call runs through `asyncio.to_thread()` behind a semaphore. A worker gets the configured timeout and up to `retries + 1` attempts; repeated exceptions or timeouts become an `UNAVAILABLE` outcome. The run is a single process, not a pool of separate services.

## 5. Use the local embedding model and cache

For a semantic pass, `SemanticMatcher` looks up the query text and candidate descriptions in `data/cache/embeddings.sqlite`, keyed by text content hash and model version. Cache hits supply stored vectors. Cache misses call the local `sentence-transformers/all-MiniLM-L6-v2` model, then save vectors for later runs. `LocalModelManager` checks `PRODUCT_RECONCILER_MODEL_PATH`, the project model directory, and an existing Hugging Face cache; it does not download a model or call a paid API.

Cosine similarity is transformed into a 0–100 ranking signal. It is one similarity signal in a weighted score; it is not a probability and does not by itself approve a product.

## 6. Combine evidence and choose an outcome

For each candidate, the coordinator builds name, semantic, category, variant, and brand signals. Missing or skipped signals stay missing and do not count as successful evidence. `classify_match()` computes a weighted similarity score over the available signals and separately calculates evidence coverage. Candidates are ordered by score and blocking rank; the top candidate is evaluated with its margin over the second candidate.

The final decision also checks that critical attributes are verified, incoming price and quantity values are valid, and the stock increment can be converted. A high score that fails any of those gates cannot auto-update. The output keeps the weighted similarity score, evidence coverage, matching strategies, final method, and the separate worker outcomes so readers can see what supported the decision.

## 7. Validate stock and prices

`validate_pack_arithmetic()` verifies that delivered quantity equals pack size multiplied by pack count, after converting supported units within the same dimension. `validate_stock_increment()` then compares the farmer pack’s measurement dimension with the catalogue inventory unit and the catalogue variant size. Size similarity does not convert mass stock into pieces; no kg-to-piece rule exists.

Farmer sale price and MRP must be finite, numeric, and nonnegative. These values are required before approval. Invalid incoming data, incompatible taxonomy, incompatible stock unit, a missing catalogue variant, or an ambiguous score is reported with its own finding/reason.

## 8. Write only approved changes

Only records marked auto-approved become `ApprovedUpdate` instances. The updater copies the source OOXML package, replaces approved numeric cell values in `price`, `mrp_price`, and `stock`, validates the temporary ZIP and worksheet shape, then atomically installs `output/Updated_Product_Catalogue.xlsx`. Input files are never opened for writing. Unapproved products are not inserted into the catalogue.

## 9. Generate audit reports and validate outputs

`write_matching_report()` writes ten tabs to `output/Matching_Report.xlsx`: matched, manual review, unmatched, catalogue not updated, source validation errors, identifier warnings, candidate attribute incompatibilities, stock conversion failures, matching failures, and execution summary.

Before the run is recorded as complete, `validate_reconciliation_outputs()` checks the source hashes, catalogue structure, every updated value against its approved update, every untouched value against the original, and complete one-time coverage of farmer and catalogue rows. It also reconciles final method counts to matched/review tabs; worker tasks, terminal outcomes, attempts, retries, and skipped counts; finding counts; stock-review count; and embedding cache state. A validation failure prevents the import from reaching completed status.

The coordinator writes a per-run JSONL log in `output/logs/` with decisions, findings, execution summary, and exceptions. On success the ledger records the import as completed. On an exception inside the processing phase it records failure and logs the exception.

## 10. Example: Palak through the current run

In the supplied extract, farmer row 3 is Palak under `Leafy Vegetables`. The candidate engine returns the catalogue Palak/Spinach row. Exact identity does not produce a unique result; fuzzy name matching and attribute checking contribute evidence. The semantic worker is skipped because the fuzzy result is already sufficiently clear under the configured trigger. The category mapping and stock unit/pack checks pass, and the confidence, coverage, and candidate-margin gates allow approval.

The current validated run reports Palak as the only approved product. It adds 45 bundles to catalogue stock, changing row 89 from 990 to 1,035; price and MRP stay at their source values. The report records the fuzzy final method and the worker/evidence details. The other farmer rows remain in manual review or unmatched tabs and do not change catalogue cells.

## Deterministic and model-based behavior

File hashing, schema checks, Unicode normalization, candidate indexing, taxonomy aliases, unit arithmetic, exact identity, fuzzy scoring, confidence gates, stock updates, and report validation are rule-based. Semantic candidate ranking uses embeddings from the configured local model. It is conditional, cache-backed, and only one input to the final decision; a semantic similarity result cannot bypass the deterministic gates.

## Local state and exclusions

SQLite files under `data/cache/` hold embedding vectors and import status. Workbooks and JSONL logs are generated under `output/`. Local model files under `data/models/`, virtual environments, caches, and generated reports are excluded from source-controlled application code. See [CODEBASE_FILE_GUIDE.md](CODEBASE_FILE_GUIDE.md) for file-by-file responsibilities and [the architecture diagrams](architecture/README.md) for interactive source-backed views.
