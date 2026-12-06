# Testing

Run the test suite from the project directory:

```powershell
python -m pytest -q
```

The tests cover supplied workbook sheet names, headers, and row counts; Unicode
name and unit normalization; size ranges; category compatibility; validation;
identifier collisions; candidate generation; fuzzy evidence; stock-pack
validation; confidence gates; worker retry/unavailability; embedding-cache
versioning and persistence; import duplicate protection; report columns; the
catalogue updater's protected-field/source preservation behavior; and strict
output coverage/tally validation, accepted/review method-count reconciliation,
worker task/attempt/retry arithmetic, embedding cache state, and stock-review
count reconciliation. Supplier regressions cover the four earlier
automatic matches, all five earlier unmatched products, unverified
subcategories, the Papaya `Piece`/kg mismatch, Rose Apple's missing 250 g
variant, missing prices, and duplicate identifiers.

The workbook tests emit one `openpyxl` warning for an unsupported workbook
extension in the farmer extract. Inspection showed an OOXML extension node;
inputs are only read, and the updater directly preserves the package XML while
editing approved cells. The local model was loaded from the existing Hugging
Face cache in offline mode and returned 384-dimensional embeddings.

The supplied `.xls` files are OOXML workbooks. `openpyxl` warns that an extension
node is unsupported when reading the farmer sheet; the source remains read-only,
and the updater preserves the workbook package while changing only approved
cells. Regression tests use a deterministic semantic encoder and do not require
downloading a model.

## Supplied-file run

The latest supplied-file run and catalogue diff are recorded in
`VALIDATION_RESULTS.md`.

No large-catalogue benchmark or probability calibration was performed. The
current sample is too small to support either claim.
