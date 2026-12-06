# Interactive Architecture Diagrams

These standalone Archify diagrams are grounded in source references at repository revision `6b9acaa88c340de8be21f48f3a0f232c7860dd28`.

| Diagram | What it covers | Automated status |
|---|---|---|
| [System architecture](product-reconciler-overview.html) | CLI, reconciliation modules, local model/cache, workbooks, and audit boundary. | Validation, delivery, and strict artifact check passed. Browser-check did not complete because Windows denied cleanup of Archify's temporary browser profile; see [receipt](product-reconciler-overview.finalize-summary.json). |
| [Matching workflow](matching-pipeline.html) | Per-record strategy order, conditional semantic work, score gates, outcomes, and metrics. | Validation, delivery, strict artifact check, and browser-check passed. |
| [Excel dataflow](excel-dataflow.html) | Workbook read/validation, candidate decision, approved-only update, reporting, and final validation. | Validation, delivery, strict artifact check, and browser-check passed. Archify advised visual route inspection; no manual visual review is claimed. |

The adjacent `.architecture.json`, `.workflow.json`, and `.dataflow.json` files are editable diagram specifications. The matching `.finalize.json`, `.finalize-summary.json`, `.delivery.json`, and `.browser-check.json` files are generated verification receipts. No diagram has been manually visually reviewed.

The Palak-specific sequence candidate was not delivered: the sequence renderer continued to reject its canvas constraints after targeted layout repairs. Its candidate and receipts are retained for troubleshooting, and no sequence HTML is published.
