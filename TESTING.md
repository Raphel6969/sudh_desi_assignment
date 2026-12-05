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
output coverage/tally validation.

The workbook tests emit one `openpyxl` warning for an unsupported workbook
extension in the farmer extract. Inspection showed an OOXML extension node;
inputs are only read, and the updater directly preserves the package XML while
editing approved cells. The local model was loaded from the existing Hugging
Face cache in offline mode and returned 384-dimensional embeddings.

The current development environment does not have RapidFuzz installed, so the
fuzzy worker was marked unavailable and its fallback scores were excluded from
confidence. The pinned project requirements install RapidFuzz for normal use.
The Papaya update relies on an exact normalized identity plus compatible
category and size evidence; the other uncertain records stayed in review or
unmatched while semantic matching ran.

## Supplied-file run

The supplied 814-row catalogue and 9-row farmer extract were processed locally.
The final run produced one automatic match, seven manual-review records, and one
unmatched record. The automatic match was Papaya: the farmer's 1 kg pack fits
the catalogue's 950–1,050 gm product unit, and the validated stock increment is
5. Yellow Capsicum remains in review because its candidate margin is below 8.

No large-catalogue benchmark or probability calibration was performed. The
current sample is too small to support either claim.
