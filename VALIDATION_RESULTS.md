# Supplied workbook run

The CLI was rerun against the supplied workbooks in `data/input/`. The input
files were not modified.

| Input workbook | SHA-256 | Records |
| --- | --- | ---: |
| `Product Details XL.xls` | `d64c1f3e4852119968ab7f14498a76d355ac279852916fce42055469f24a9880` | 814 |
| `Farmer Extract XL.xls` | `00a7616fd30db8c7240fb41aa20d990511949f6ce1730878cb5e53ae349e1b87` | 9 |

## Reconciliation tally

| Outcome | Farmer rows |
| --- | ---: |
| Automatically updated | 4 |
| Manual review | 0 |
| Unmatched | 5 |
| **Total** | **9** |

The 5 unmatched rows remained unmodified because their best candidate scores
were below the configured review threshold or failed other confidence gates.
The empty `Ambiguous_Matches` sheet is intentional: this run had no rows in the
manual-review band. The report includes 810 catalogue rows under
`Catalogue_Not_Updated`, 11 non-error validation warnings, and 26 execution
summary metrics. The separate updated catalogue retains all 814 source product
records and applies the 4 approved updates only.

## Checks

- All 35 tests passed.
- `main.py --help` displayed the supported CLI options.
- `main.py --override-import` completed and wrote both output workbooks.
- A second default run exited cleanly with the duplicate-import explanation.
- The post-run audit confirmed complete farmer-row coverage, catalogue-row
  coverage, approved-value parity, and unchanged input hashes.

Generated workbooks are available locally at `output/Matching_Report.xlsx` and
`output/Updated_Product_Catalogue.xlsx`; generated data files are excluded from
version control.
