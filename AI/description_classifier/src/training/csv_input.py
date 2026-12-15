"""Share CSV parsing with the preview without importing any ML dependencies."""

import csv
import io

from ..config import Config


def csv_records(cfg: Config, raw: bytes) -> csv.DictReader:
    cols = cfg.params["dataset"]
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    headers = reader.fieldnames or []
    required = {cols[key] for key in ("id", "text", "label")}
    if not required.issubset(headers) or len(headers) != len(set(headers)):
        raise ValueError(f"CSV requires unique column names including {sorted(required)}.")
    return reader
