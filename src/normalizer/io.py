"""Catalogue file loading and format validation."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import pandas as pd


class CatalogueImportError(ValueError):
    """Raised when an uploaded catalogue cannot be loaded safely."""


def _read_bytes(source: bytes | BinaryIO) -> bytes:
    if isinstance(source, bytes):
        return source
    if hasattr(source, "seek"):
        source.seek(0)
    return source.read()


def load_catalogue(source: bytes | BinaryIO, filename: str) -> pd.DataFrame:
    data = _read_bytes(source)
    if not data:
        raise CatalogueImportError("The uploaded file is empty.")

    extension = Path(filename).suffix.lower()
    try:
        if extension == ".csv":
            frame = None
            errors: list[Exception] = []
            for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
                try:
                    frame = pd.read_csv(
                        BytesIO(data), sep=None, engine="python", encoding=encoding,
                        dtype=object, keep_default_na=True,
                    )
                    break
                except UnicodeDecodeError as error:
                    errors.append(error)
            if frame is None:
                raise errors[-1]
        elif extension in {".xlsx", ".xls"}:
            frame = pd.read_excel(BytesIO(data), dtype=object)
        else:
            raise CatalogueImportError("Unsupported file type. Upload a CSV, XLSX, or XLS file.")
    except CatalogueImportError:
        raise
    except Exception as error:
        raise CatalogueImportError(f"The file could not be read: {error}") from error

    frame.columns = [str(column).strip() for column in frame.columns]
    frame = frame.dropna(how="all").reset_index(drop=True)
    if not len(frame.columns) or frame.empty:
        raise CatalogueImportError("The file does not contain any product rows.")
    if any(not column for column in frame.columns):
        raise CatalogueImportError("Every source column must have a header.")
    if len(set(frame.columns)) != len(frame.columns):
        raise CatalogueImportError("The file contains duplicate column headers.")
    return frame

