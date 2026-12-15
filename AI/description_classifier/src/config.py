"""Configuration, project paths and report writers shared by the CLIs."""

import argparse
import csv
import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Config:
    root: Path
    params: dict

    @property
    def dataset(self) -> Path:
        return self.root / self.params["dataset"]["path"]

    @property
    def reports(self) -> Path:
        return self.root / self.params["output"]["reports"]

    @property
    def model(self) -> Path:
        return self.root / self.params["output"]["model"]

    @property
    def labels(self) -> list[str]:
        return [self.params["classes"][key] for key in ("agency", "private")]


def load_config(path: Path) -> Config:
    p = yaml.safe_load(path.read_text(encoding="utf-8"))
    cfg = Config(path.resolve().parent.parent, p)
    if p["features"]["char"]["lowercase"] or p["features"]["word"]["token_pattern"] is not None:
        raise ValueError("Character case must be preserved and Hazm requires token_pattern: null.")
    if (
        set(p["classes"]) != {"agency", "private", "unknown"}
        or any(not isinstance(s, str) or not s.strip() for s in p["classes"].values())
        or len(set(p["classes"].values())) != 3
    ):
        raise ValueError("Class names must be distinct.")
    if len({p["dataset"][k] for k in ("id", "text", "label", "group")}) != 4:
        raise ValueError("Dataset column names must be distinct.")
    split = p["split"]
    if not 0 <= split["max_class_fraction_error"] < 1:
        raise ValueError("Invalid split.max_class_fraction_error.")
    if not 0 < split["test_size"] < 1 or split["folds"] < 2 or split["group_attempts"] < 1:
        raise ValueError("Invalid split settings.")
    if not 0 < p["review"]["fraction"] < 1:
        raise ValueError("review.fraction must lie between 0 and 1.")
    dup = p["duplicates"]
    if not 0 < dup["near_threshold"] <= 1 or min(dup["shingle_size"], dup["max_pairs"]) < 1:
        raise ValueError("Invalid duplicate detection settings.")
    if p["normalization"]["min_digits"] < 1:
        raise ValueError("min_digits must be positive.")
    return cfg


def write_json(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8"
    )


def write_csv(path: Path, fields: list[str], rows: Iterable[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run_cli(action: Callable, description: str) -> None:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--config", type=Path, required=True)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = parser.parse_args()
    try:
        action(load_config(args.config))
    except (OSError, ValueError, KeyError, csv.Error, yaml.YAMLError) as exc:
        parser.error(str(exc))
