"""Temporary synthetic fixtures exercise code paths only, never benchmark quality."""

import csv
from pathlib import Path

import pytest

from src.config import Config, load_config


@pytest.fixture
def cfg(tmp_path):
    baseline = Path(__file__).resolve().parents[1] / "configs" / "baseline.yaml"
    params = load_config(baseline).params
    params["split"]["group_attempts"] = 4
    return Config(tmp_path, params)


@pytest.fixture
def rows():
    rows = []
    for label, style in (
        ("agency", "🔹 مشاور املاک بازدید با هماهنگی"),
        ("private", "من مالک هستم واسطه تماس نگیرد"),
    ):
        for i in range(10):
            for j in range(2):
                group = f"metadata{label}{i}"
                text = f"{style}\n\nآپارتمان نشان{label}{chr(97 + i)} طبقه {j} 🔑"
                rows.append([f"secret{group}{j}", text, label, group])
    rows.extend([[f"u{i}", f"فقطناشناخته مطلب مبهم {i}", "unknown", ""] for i in range(3)])
    return rows


@pytest.fixture
def write_data(cfg):
    def write(rows, headers=("id", "text", "label", "group_id")):
        cfg.dataset.parent.mkdir(parents=True, exist_ok=True)
        with cfg.dataset.open("w", encoding="utf-8-sig", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(headers)
            writer.writerows(rows)

    return write
