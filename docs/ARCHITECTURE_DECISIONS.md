# Architecture Decisions

This record explains the main implementation choices in the current local
Product Reconciler. It documents the code as it exists; it is not a redesign.

## ADR 001 — Keep reconciliation local and command-line driven

**Decision:** Run one import from `main.py` in one local Python process. Use
`asyncio` worker wrappers and a concurrency semaphore for matching tasks. Do
not introduce an API server, remote database, queue, or deployment service.

**Reason:** The assignment is a file-in/file-out reconciliation job. A local CLI
keeps deployment and data handling simple while still allowing independent
matching strategies to run concurrently.

**Trade-off:** Runs are started on the machine that owns the workbooks and local
model. There is no multi-user interface or remote scheduling layer.

## ADR 002 — Preserve inputs; write an approved-only catalogue copy

**Decision:** Read the source workbooks without modifying them. Copy the
catalogue package and allow updates only to `price`, `mrp_price`, and `stock`
for auto-approved records.

**Reason:** This creates a reversible result, limits the write surface, and
makes an original-versus-updated comparison possible.

**Trade-off:** The output workbook is a separate artifact that must be included
in a submission when results are requested; it is not stored in Git.

## ADR 003 — Require explicit compatibility evidence

**Decision:** Category aliases may verify a mapped category, but a shared parent
does not establish a populated subcategory. Unit conversion is allowed within a
known physical dimension; size similarity alone does not equate kilograms with
catalogue pieces. Unverified or incompatible attributes lead to review or an
unmatched reason.

**Reason:** Product names and pack-size similarity are insufficient evidence
that two catalogue records share the same taxonomy or stock unit.

**Trade-off:** Conservative rules create more review rows and may defer a valid
business mapping until an explicit alias or conversion rule is supplied.

## ADR 004 — Use semantic matching as conditional local evidence

**Decision:** Run exact matching first, fuzzy and attribute work next, and
semantic matching only when the orchestrator’s trigger conditions require it.
Store embeddings in a local SQLite cache keyed by content and model version.

**Reason:** Most records can be decided without model inference. Conditional
local embeddings reduce repeated work while avoiding an external API dependency.

**Trade-off:** Semantic results depend on the configured model being available
locally. A similarity score ranks candidates; it is not a calibrated probability
and cannot bypass evidence, taxonomy, price, quantity, or stock gates.

## ADR 005 — Validate outputs before completing an import

**Decision:** Reconcile report counts, workbook rows, approved cell changes,
untouched catalogue values, worker metrics, stock findings, and source hashes
before marking the import complete. Store completed import IDs in SQLite.

**Reason:** The final workbook and report need to agree, and repeating the same
import must not apply a stock increment twice by accident.

**Trade-off:** A failed output check prevents completion and requires the
underlying discrepancy to be resolved before a normal rerun; `--override-import`
is an explicit operator choice.

## Known limits

- This is a local batch CLI, not an online catalogue service.
- Semantic matching requires a locally available model and may be skipped when
  fuzzy evidence is already clear.
- Supplier taxonomy and stock-unit relationships must be explicitly represented;
  the code does not infer business conversions from names or similar sizes.
- Supplied files with `.xls` names are OOXML workbooks in this assignment; true
  legacy BIFF `.xls` files use an optional `xlrd` reader.
- Generated workbooks, logs, SQLite files, and local model weights are runtime
  artifacts and are excluded from Git.
