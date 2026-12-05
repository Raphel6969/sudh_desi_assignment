"""Atomic OOXML catalogue updates that leave the source package untouched."""

from __future__ import annotations

from dataclasses import dataclass
import math
import os
from pathlib import Path
import posixpath
import re
import tempfile
from typing import Any
import xml.etree.ElementTree as ElementTree
import zipfile

from core.ingestion import read_table
from openpyxl.utils import get_column_letter


WORKBOOK_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
EDITABLE_COLUMNS = {"price", "mrp_price", "stock"}


@dataclass(frozen=True)
class ApprovedUpdate:
    row_number: int
    values: dict[str, float | int | None]


def _worksheet_part(archive: zipfile.ZipFile, sheet_name: str) -> str:
    workbook_root = ElementTree.fromstring(archive.read("xl/workbook.xml"))
    rel_root = ElementTree.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    relationships = {
        item.attrib["Id"]: item.attrib["Target"]
        for item in rel_root.findall(f"{{{PKG_REL_NS}}}Relationship")
    }
    sheets = workbook_root.find(f"{{{WORKBOOK_NS}}}sheets")
    if sheets is None:
        raise ValueError("Workbook has no sheet list.")
    for sheet in sheets.findall(f"{{{WORKBOOK_NS}}}sheet"):
        if sheet.attrib.get("name") == sheet_name:
            relationship_id = sheet.attrib.get(f"{{{REL_NS}}}id")
            target = relationships.get(relationship_id or "")
            if target is None:
                break
            if target.startswith("/"):
                return posixpath.normpath(target.lstrip("/"))
            return posixpath.normpath(posixpath.join("xl", target))
    raise KeyError(f"Worksheet {sheet_name!r} not found in workbook package.")


def _number_text(value: float | int) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Excel update values must be numeric, found {value!r}.")
    if not math.isfinite(float(value)) or value < 0:
        raise ValueError(f"Excel update values must be finite and nonnegative, found {value!r}.")
    return str(value) if isinstance(value, int) else format(value, ".15g")


def _replace_cell_value(sheet_xml: bytes, cell_ref: str, numeric_text: str) -> bytes:
    cell_pattern = re.compile(
        rb"<c\b(?=[^>]*\br=[\"']" + re.escape(cell_ref.encode("ascii")) + rb"[\"'])[^>]*>.*?</c>",
        re.DOTALL,
    )
    matches = list(cell_pattern.finditer(sheet_xml))
    if len(matches) != 1:
        raise ValueError(f"Expected one cell {cell_ref}; found {len(matches)}.")
    match = matches[0]
    cell_xml = match.group(0)
    if re.search(rb"<f(?:\s|>)", cell_xml):
        raise ValueError(f"Refusing to replace formula cell {cell_ref}.")
    value_pattern = re.compile(rb"<v(?:\s[^>]*)?>.*?</v>", re.DOTALL)
    if len(list(value_pattern.finditer(cell_xml))) != 1:
        raise ValueError(f"Expected one numeric value node in cell {cell_ref}.")
    replacement = value_pattern.sub(b"<v>" + numeric_text.encode("ascii") + b"</v>", cell_xml, count=1)
    return sheet_xml[: match.start()] + replacement + sheet_xml[match.end() :]


def update_catalogue(
    source_path: str | Path,
    output_path: str | Path,
    updates: list[ApprovedUpdate],
    *,
    sheet_name: str = "Products",
) -> Path:
    """Write approved numeric changes to price, mrp_price, and stock only.

    The source is never opened for writing. The OOXML ZIP package and all
    workbook parts remain intact except for the requested numeric cell values.
    """

    source = Path(source_path)
    destination = Path(output_path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() == destination.resolve():
        raise ValueError("Output path must not overwrite the source workbook.")
    if len({update.row_number for update in updates}) != len(updates):
        raise ValueError("At most one approved update per catalogue row is allowed.")

    table = read_table(source, sheet_name, data_only=False)
    column_indices = {
        name: index + 1 for index, name in enumerate(table.columns) if name in EDITABLE_COLUMNS
    }
    missing = EDITABLE_COLUMNS - set(column_indices)
    if missing:
        raise ValueError(f"Catalogue is missing editable columns: {sorted(missing)}")
    valid_rows = set(table.row_numbers)
    for update in updates:
        if update.row_number not in valid_rows:
            raise ValueError(f"Catalogue row {update.row_number} does not contain a record.")
        unexpected = set(update.values) - EDITABLE_COLUMNS
        if unexpected:
            raise ValueError(f"Refusing updates to protected columns: {sorted(unexpected)}")

    with zipfile.ZipFile(source, "r") as source_archive:
        sheet_part = _worksheet_part(source_archive, sheet_name)
        sheet_xml = source_archive.read(sheet_part)
        for update in updates:
            for column, value in update.values.items():
                if value is None:
                    continue
                cell_ref = f"{get_column_letter(column_indices[column])}{update.row_number}"
                sheet_xml = _replace_cell_value(sheet_xml, cell_ref, _number_text(value))

        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix=destination.stem + ".",
                suffix=".tmp",
                dir=destination.parent,
                delete=False,
            ) as temporary:
                temporary_path = Path(temporary.name)
            with zipfile.ZipFile(temporary_path, "w") as output_archive:
                for item in source_archive.infolist():
                    payload = sheet_xml if item.filename == sheet_part else source_archive.read(item.filename)
                    output_archive.writestr(item, payload)

            with zipfile.ZipFile(temporary_path, "r") as validation_archive:
                corrupt_part = validation_archive.testzip()
                if corrupt_part:
                    raise ValueError(f"Output workbook contains a corrupt part: {corrupt_part}")
            check_table = read_table(temporary_path, sheet_name, data_only=True)
            if check_table.columns != table.columns or len(check_table.records) != len(table.records):
                raise ValueError("Output workbook structure did not validate against the source.")
            os.replace(temporary_path, destination)
            temporary_path = None
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    return destination
