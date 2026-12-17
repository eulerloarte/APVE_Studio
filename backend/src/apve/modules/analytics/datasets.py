import csv
import hashlib
import io
import json
import math
import re
import unicodedata
from collections.abc import Iterable, Iterator
from datetime import date, datetime
from pathlib import PurePath
from typing import cast
from zipfile import BadZipFile, ZipFile

from defusedxml.common import DefusedXmlException
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pydantic import ValidationError

from apve.shared_kernel.contracts import Dataset, validate_contract

MAX_UPLOAD = 4 * 1024 * 1024
_MAX_COLUMNS = 32
_MAX_ROWS = 5_000
_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[Ee][+-]?\d+)?\Z")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}(?:T.*)?\Z")
_HEADER = re.compile(r"(.+?)(?:\s*\[([^\[\]]{1,30})\])?\Z")


class DatasetError(ValueError):
    """The uploaded file cannot be converted to a bounded dataset."""


def _csv(raw: bytes) -> Iterator[tuple[object, ...]]:
    text = raw.decode("utf-8-sig")
    if "\x00" in text:
        raise DatasetError("El archivo CSV contiene bytes no textuales.")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    for row in csv.reader(io.StringIO(text, newline=""), dialect=dialect, strict=True):
        yield tuple(row)


def _xlsx(raw: bytes) -> Iterator[tuple[object, ...]]:
    with ZipFile(io.BytesIO(raw)) as container:
        entries = container.infolist()
        names = {item.filename for item in entries}
        if (
            len(entries) > 1024
            or len(names) != len(entries)
            or sum(item.file_size for item in entries) > 24 * 1024 * 1024
            or any(
                item.flag_bits & 1
                or "vbaproject" in item.filename.lower()
                or "externallinks/" in item.filename.lower()
                for item in entries
            )
        ):
            raise DatasetError("El libro contiene elementos externos o excede los límites admitidos.")
    book = load_workbook(io.BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        if not book.worksheets:
            raise DatasetError("El libro no tiene hojas.")
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        for row in sheet.iter_rows():
            values: list[object] = []
            for cell in row:
                if cell.data_type in {"f", "e"}:
                    raise DatasetError("El libro debe contener valores sin fórmulas ni errores de celda.")
                values.append(cast(object, cell.value))
            yield tuple(values)
    finally:
        book.close()


def _label(value: str, index: int) -> str:
    ascii_name = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    cleaned = re.sub("[^A-Za-z0-9]+", "-", ascii_name).strip("-").lower()[:60]
    return cleaned or f"columna-{index + 1}"


def _number(value: object) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if abs(value) <= 1e12 else None
    if isinstance(value, float):
        return value if math.isfinite(value) and abs(value) <= 1e12 else None
    if isinstance(value, str) and _NUMBER.fullmatch(value):
        parsed = float(value)
        if math.isfinite(parsed) and abs(parsed) <= 1e12:
            return int(parsed) if parsed.is_integer() else parsed
    return None


def _is_date(value: object) -> bool:
    if isinstance(value, date):
        return True
    if not isinstance(value, str) or not _DATE.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _text(value: object) -> str:
    return value.isoformat() if isinstance(value, date) else str(value).strip()


def _build(
    rows: Iterable[tuple[object, ...]], raw: bytes, title: str, source: str
) -> Dataset:
    reader = iter(rows)
    header = next(reader, ())
    if not 1 <= len(header) <= _MAX_COLUMNS or any(
        not isinstance(item, str) or not item.strip() for item in header
    ):
        raise DatasetError("La primera fila requiere encabezados de columna.")
    labels: list[tuple[str, str, str | None]] = []
    for index, item in enumerate(header):
        match = _HEADER.fullmatch(str(item).strip())
        if not match:
            raise DatasetError("Los encabezados no son válidos.")
        label, unit = match.groups()
        labels.append((_label(label, index), label.strip()[:100], unit))
    if len({item[0] for item in labels}) != len(labels):
        raise DatasetError("Los encabezados producen identificadores duplicados.")
    table: list[list[object | None]] = []
    for row in reader:
        values: list[object | None] = [
            item.strip() or None if isinstance(item, str) else item for item in row
        ]
        while values and values[-1] is None:
            values.pop()
        if not values:
            continue
        if len(table) >= _MAX_ROWS or len(values) > len(labels):
            raise DatasetError("La tabla tiene más filas o columnas de las admitidas.")
        table.append(values + [None] * (len(labels) - len(values)))
    if not table:
        raise DatasetError("La tabla no contiene datos.")

    columns: list[dict[str, str]] = []
    objects: list[dict[str, object]] = [{} for _ in table]
    for index, (key, label, unit) in enumerate(labels):
        present = [row[index] for row in table if row[index] is not None]
        kind = (
            "number" if present and all(_number(value) is not None for value in present)
            else "date" if present and all(_is_date(value) for value in present) else "category"
        )
        if unit and kind != "number":
            raise DatasetError(f"La columna «{label}» declara una unidad y contiene texto no numérico.")
        columns.append({"key": key, "label": label, "kind": kind} | ({"unit": unit} if unit else {}))
        for record, row in zip(objects, table, strict=True):
            if (value := row[index]) is not None:
                record[key] = _number(value) if kind == "number" else _text(value)
    identifier = hashlib.sha256(raw + b"\x00" + title.encode() + b"\x00" + source.encode()).hexdigest()
    return Dataset.model_validate({
        "schemaVersion": "1.0.0", "id": f"dataset-{identifier}", "title": title,
        "source": {"name": source}, "columns": columns, "rows": objects,
    })


def import_dataset(raw: bytes, filename: str, title: str, source: str) -> Dataset:
    if not raw or len(raw) > MAX_UPLOAD:
        raise DatasetError("El archivo debe medir entre 1 byte y 4 MiB.")
    suffix = PurePath(filename).suffix.lower()
    try:
        if suffix == ".json":
            dataset: object = json.loads(raw)
            validate_contract("dataset", dataset)
            return Dataset.model_validate(dataset)
        if suffix in {".csv", ".xlsx"}:
            return _build(_xlsx(raw) if suffix == ".xlsx" else _csv(raw), raw, title, source)
    except DatasetError:
        raise
    except (csv.Error, ValueError, KeyError, BadZipFile, InvalidFileException, DefusedXmlException, ValidationError) as error:
        raise DatasetError("No se pudo obtener una tabla válida del archivo.") from error
    raise DatasetError("Los formatos admitidos son JSON, CSV y XLSX.")
