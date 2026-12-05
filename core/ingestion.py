"""Read-only OOXML workbook ingestion for the supplied input files.

The supplied workbooks contain OOXML data despite their ``.xls`` suffix.
Opening the bytes stream lets openpyxl identify the actual container instead
of rejecting the legacy-looking filename extension.
"""

from __future__ import annotations

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any
import zipfile

from openpyxl import load_workbook


OOXML_WORKBOOK_PART = "xl/workbook.xml"
OLE_COMPOUND_FILE_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")


@dataclass(frozen=True)
class WorkbookTable:
    """A worksheet's header row and non-empty records."""

    sheet_name: str
    columns: tuple[str, ...]
    records: tuple[dict[str, Any], ...]
    row_numbers: tuple[int, ...]


def detect_workbook_format(path: str | Path) -> str:
    """Identify the file container without trusting its filename extension.

    Returns ``ooxml`` for an Excel Open XML workbook and ``biff`` for the
    OLE compound-file container used by legacy Excel workbooks. This phase
    reads OOXML only; a true BIFF workbook receives a clear error from
    :func:`read_table` until legacy-reader support is added.
    """

    source = Path(path)
    if not source.is_file():
        raise FileNotFoundError(source)

    with source.open("rb") as stream:
        signature = stream.read(8)

    if signature == OLE_COMPOUND_FILE_SIGNATURE:
        return "biff"

    if zipfile.is_zipfile(source):
        with zipfile.ZipFile(source) as archive:
            if OOXML_WORKBOOK_PART in archive.namelist():
                return "ooxml"

    return "unknown"


def read_table(
    path: str | Path,
    sheet_name: str,
    *,
    data_only: bool = True,
) -> WorkbookTable:
    """Read a worksheet as dictionaries, excluding completely blank rows.

    Formula cells use their cached values by default. Pass ``data_only=False``
    when formulas themselves need to be inspected.
    """

    source = Path(path)
    workbook_format = detect_workbook_format(source)
    if workbook_format == "biff":
        return _read_biff_table(source, sheet_name)
    if workbook_format != "ooxml":
        raise ValueError(f"Unsupported Excel container for {source.name}.")

    workbook = load_workbook(BytesIO(source.read_bytes()), read_only=True, data_only=data_only)
    try:
        if sheet_name not in workbook.sheetnames:
            raise KeyError(f"Worksheet {sheet_name!r} not found in {source.name}.")

        worksheet = workbook[sheet_name]
        rows = worksheet.iter_rows(values_only=True)
        header_row = next(rows, None)
        if header_row is None:
            raise ValueError(f"Worksheet {sheet_name!r} in {source.name} is empty.")

        last_header_index = max(
            (index for index, value in enumerate(header_row) if value is not None),
            default=-1,
        )
        headers = tuple(str(value).strip() for value in header_row[: last_header_index + 1])
        if not headers or any(not header for header in headers):
            raise ValueError(f"Worksheet {sheet_name!r} has a blank column header.")
        if len(set(headers)) != len(headers):
            raise ValueError(f"Worksheet {sheet_name!r} has duplicate column headers.")

        records: list[dict[str, Any]] = []
        row_numbers: list[int] = []
        for row_number, row in enumerate(rows, start=2):
            values = tuple(row[: len(headers)])
            if not any(value is not None for value in values):
                continue
            padded_values = values + (None,) * (len(headers) - len(values))
            records.append(dict(zip(headers, padded_values)))
            row_numbers.append(row_number)

        return WorkbookTable(sheet_name, headers, tuple(records), tuple(row_numbers))
    finally:
        workbook.close()


def _read_biff_table(source: Path, sheet_name: str) -> WorkbookTable:
    """Read a genuine BIFF `.xls` file with xlrd, without modifying it."""

    try:
        import xlrd
    except ImportError as error:
        raise RuntimeError(
            "This is a legacy BIFF .xls workbook; install the pinned xlrd reader to open it."
        ) from error

    workbook = xlrd.open_workbook(str(source), on_demand=True)
    try:
        try:
            worksheet = workbook.sheet_by_name(sheet_name)
        except xlrd.biffh.XLRDError as error:
            raise KeyError(f"Worksheet {sheet_name!r} not found in {source.name}.") from error
        if worksheet.nrows == 0:
            raise ValueError(f"Worksheet {sheet_name!r} in {source.name} is empty.")

        header_row = worksheet.row_values(0)
        last_header_index = max(
            (index for index, value in enumerate(header_row) if value not in (None, "")),
            default=-1,
        )
        headers = tuple(str(value).strip() for value in header_row[: last_header_index + 1])
        if not headers or any(not header for header in headers):
            raise ValueError(f"Worksheet {sheet_name!r} has a blank column header.")
        if len(set(headers)) != len(headers):
            raise ValueError(f"Worksheet {sheet_name!r} has duplicate column headers.")

        records: list[dict[str, Any]] = []
        row_numbers: list[int] = []
        for row_index in range(1, worksheet.nrows):
            values: list[Any] = []
            for column_index in range(len(headers)):
                cell = worksheet.cell(row_index, column_index)
                value = cell.value
                if cell.ctype == xlrd.XL_CELL_EMPTY or cell.ctype == xlrd.XL_CELL_BLANK:
                    value = None
                elif cell.ctype == xlrd.XL_CELL_DATE:
                    value = xlrd.xldate.xldate_as_datetime(value, workbook.datemode)
                values.append(value)
            if not any(value is not None for value in values):
                continue
            records.append(dict(zip(headers, values)))
            row_numbers.append(row_index + 1)
        return WorkbookTable(sheet_name, headers, tuple(records), tuple(row_numbers))
    finally:
        workbook.release_resources()
