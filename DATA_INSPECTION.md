# Phase 0: Data inspection

Inspection date: 5 December 2026  
Inputs: `data/input/Product Details XL.xls` and `data/input/Farmer Extract XL.xls`

This phase is read-only. The input workbooks were not changed, and no product
matches or catalogue updates were made.

## Container and reading method

Both files have an `.xls` filename extension, but their first bytes are
`50 4B 03 04` and both contain `xl/workbook.xml` inside a ZIP archive. They are
Excel Open XML workbooks with a legacy-looking extension, not legacy BIFF `.xls`
files. `openpyxl` rejects these paths when opened by filename, so the Phase 0
reader identifies the container and opens the bytes stream instead. It reads
formula cached values by default and can read formula expressions when requested.

The read-only inspection produced an `openpyxl` warning about an unsupported
workbook extension. No workbook was saved during inspection. The updater now
changes only approved OOXML cell values at the package level, preserving all
other package parts. A read-only `xlrd` path is available for genuine BIFF `.xls`
inputs, though no genuine BIFF file was supplied for validation.

## Catalogue: Product Details XL.xls

- Sheet: `Products`
- 814 populated product records; 14 columns
- Product types: 791 `child_product` and 23 `simple_product`
- All 814 records have status `Enabled`
- Missing values: 84 `child_product_name` values and one `Brand`; all other
  inspected columns are populated
- Identifier checks: 10 distinct `product_id` values occur twice; one
  `item_code` occurs twice. These fields cannot be assumed unique.
- Repeated parent names and child variant labels are common and are consistent
  with the parent/child catalogue layout; they are not unique product keys.
- Stock ranges from 0 to 9,999,996. There are 41 zero-stock rows, 38 rows above
  10,000, and 24 rows above 9,990,000. These unusually high values need domain
  interpretation and must not be treated as unlimited stock without evidence.
- `Category` includes `Veggies & Fruits` (25 rows), as well as a large
  `Not Used` group (374 rows); the data also contains separate categories such
  as `Mangoes` and `Tvarit (त्वरित)-Express 44 Mins Delivery`.
- Catalogue units include `gm`, `kg`, `ml`, `ltr`, `Piece`, `Bundle`,
  `Punnet`, and `250gm`; normalization must account for more than mass units.
- No formulas were found.

## Farmer extract: Farmer Extract XL.xls

- Sheet: `Product Orders`
- 9 populated records; 10 columns, matching the specification
- No missing values were found in the 9 records
- `Count of Pack` contains formulas in all 9 data rows (`=Drow/Grow`). Cached
  numeric values are present in the saved file, from 2 to 45.
- For all 9 rows, the cached count equals `Delivered Qnty / Pack Size` exactly.
  This supports the stated pack-count relationship for this sample; product
  units still need compatibility checks before any stock update.
- The extract contains `Piece`, `Bundle`, and `kg` units. Pack sizes range from
  0.25 to 1. Delivered quantities range from 1.5 to 45.
- `Ordered Quantity` differs from `Delivered Qnty` for Palak (50 vs 45) and
  Raw Banana (5 vs 4). The business rule specifies delivered quantity as the
  basis for stock, subject to pack/unit validation.
- Farmer product names are unique within these 9 rows. Sale Price and MRP are
  populated numeric values in all rows.

## Structural observations and open checks

The catalogue contains 814 product variants and the farmer extract contains 9
incoming rows. Parent and child product names, category, subcategory, quantity,
and unit must be considered together when generating candidates. The catalogue
also contains duplicate identifiers, missing child names, and very large stock
values, all of which require explicit handling in later phases.

The count-of-pack formulas are internally consistent in this extract, including
mass examples such as 2 kg delivered at a 0.25 kg pack size yielding 8 packs.
That arithmetic does not by itself prove that the catalogue stock unit for a
candidate is compatible. No automatic matching or updating was performed in
Phase 0.

## Phase 0 implementation and validation

`core/ingestion.py` provides container detection and read-only table ingestion
for OOXML workbooks regardless of the filename suffix, plus a read-only BIFF
reader. Tests assert the sheet names, exact column headers, and populated row
counts for both supplied files. Later phases add normalization, matching,
reporting, and safe output generation.
