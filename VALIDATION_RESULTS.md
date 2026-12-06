# Post-execution audit

Run: 6 December 2026, using the supplied workbook contents in `data/input/`.
Both inputs were read-only; their hashes match the pre-run values.

| Input workbook | SHA-256 | Records |
| --- | --- | ---: |
| `Product Details XL.xls` | `d64c1f3e4852119968ab7f14498a76d355ac279852916fce42055469f24a9880` | 814 |
| `Farmer Extract XL.xls` | `00a7616fd30db8c7240fb41aa20d990511949f6ce1730878cb5e53ae349e1b87` | 9 |

## Final decisions

| Farmer product | Decision | Audit reason |
| --- | --- | --- |
| Palak | Auto-approved | Explicit `Leafy Vegetables` mapping, matching `Bundle` stock unit and pack size |
| Yellow Capsicum | Manual review | `Vegetables` maps to the parent only; `Salads` subcategory is unverified |
| Raw Banana | Manual review | `Vegetables` does not verify the catalogue `Vegetables` subcategory |
| Papaya | Manual review | Farmer kg packs cannot be converted to catalogue stock tracked in `Piece` |
| Cauliflower, 1 pc | Unmatched | Best candidate similarity is below the review threshold |
| Lettuce Green | Unmatched | Best candidate similarity is below the review threshold |
| Mint Leaves | Unmatched | Best candidate similarity is below the review threshold and lacks a sufficient margin |
| Beetroot Ooty | Unmatched | Best candidate similarity is below threshold; the candidate also fails taxonomy/stock checks |
| Rose Apple | Unmatched | `VARIANT_NOT_FOUND`: no 250 g variant; same-name variants are 500 g and 1 kg |

Tally: **1 auto-approved + 3 manual-review + 5 unmatched = 9 farmer rows**.

## Metric definitions

- `approved_exact_matches`, `approved_fuzzy_matches`, and
  `approved_semantic_matches` count only rows in `Matched_Products`, grouped by
  their single `Final Matching Method`.
- `manual_review_exact_candidates`, `manual_review_fuzzy_candidates`, and
  `manual_review_semantic_candidates` count only `Ambiguous_Matches` rows by
  their single `Final Matching Method`. Attribute-only and unclassified buckets
  are reported separately so these totals still reconcile with the tabs.
- Worker success/no-match/unavailable/skipped counts describe terminal states,
  not final product matches. There were 36 scheduled tasks and 36 terminal
  outcomes: 24 success, 8 no-match, 0 unavailable, and 4 skipped.
- `worker_attempt_count` is actual invocations: 32. Skipped tasks have zero
  attempts. `worker_retry_count` is extra attempts after the first: 0. Thus
  attempts = tasks − skipped + retries = 36 − 4 + 0 = 32.
- Final method counts reconcile to the decision tabs: 1 approved fuzzy match;
  1 exact and 2 fuzzy manual-review candidates; no approved exact or semantic
  matches. Each product contributes at most one final method, even when more
  than one worker strategy supplied evidence.
- `stock_review_count` counts rows in `Stock_Conversion_Failures`, including
  manual-review and unmatched decisions. It is 3. Large existing catalogue
  stock requiring interpretation has a separate `large_catalogue_stock_review_count`.
- Embedding cache state is `warm`: 73 hits and 0 misses. The hit rate describes
  this cached run; it is not a cold-start measurement.
- Source-data validation errors: 0. Catalogue identifier warnings: 11.
  Candidate attribute incompatibilities: 205. Matching failures: 5.
- Weighted similarity is reported with evidence coverage and is not a
  calibrated probability.

## Catalogue diff

The original and updated catalogues both contain 814 product records. The only
data cell that changed is `G89` (`stock`): 990 became 1,035 for the approved
Palak update. Prices were equal to the source values, so those cells stayed
unchanged. All other catalogue fields and rows match the original. At the OOXML
package level, only `xl/worksheets/sheet1.xml` differs, and its only changed cell
is `G89`.

The ten report tabs contain 1 matched row, 3 review rows, 5 unmatched rows, 813
not-updated catalogue rows, 0 source errors, 11 identifier warnings, 205
candidate attribute findings, 3 stock conversion failures, 5 matching failures,
and the execution summary. Every farmer row appears exactly once in the decision
tabs.

## Tests and CLI

- `python -m pytest -q`: **55 passed**, with 6 `openpyxl` warnings about an
  unsupported workbook extension node in the supplied OOXML file named `.xls`.
- Supplier regression tests cover all four earlier auto-approved products and
  all five earlier unmatched products, including a full deterministic pipeline
  run. Additional tests cover Yellow Capsicum taxonomy, Papaya stock units,
  Rose Apple's missing variant, duplicate identifiers/imports, missing prices,
  and preservation of untouched catalogue cells.
- The latest local CLI rerun used `--override-import` (execution
  `77ecebef-61f3-4039-a5b0-0f347b1260d4`); its summary reconciles with all
  decision and finding tabs. A subsequent default CLI run rejected the
  completed import and left both output workbook hashes unchanged.

## Remaining limitations

No explicit subcategory mapping is supplied for broad `Vegetables`, and there
is no kg-to-`Piece` stock conversion rule. Those rows require human review. The
catalogue has no 250 g Rose Apple variant, so Rose Apple remains unmatched.
Other low-similarity products remain unmatched rather than being forced into a
catalogue row.

Generated workbooks are available locally at `output/Matching_Report.xlsx` and
`output/Updated_Product_Catalogue.xlsx`; generated workbooks and input sheets
remain outside version control.
