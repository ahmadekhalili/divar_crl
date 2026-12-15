"""Audit raw CSV records before exposing binary, text-only samples."""

import hashlib
import logging
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

import numpy as np

from ..config import Config, write_csv, write_json
from ..preprocessing.normalize import has_content, normalize_word
from .csv_input import csv_records
from .duplicates import connected_groups, near_pairs
from .splits import Split, make_split

logger = logging.getLogger(__name__)


@dataclass
class Dataset:
    texts: np.ndarray
    labels: np.ndarray
    groups: np.ndarray
    sha256: str
    unknown_count: int


def upload_path(cfg: Config, digest: str) -> Path:
    return cfg.dataset.parent / "uploads" / f"{digest}.csv"


def _read(
    cfg: Config, raw: bytes, expected_hash: str | None = None
) -> tuple[Dataset, dict, dict[str, str]]:
    p = cfg.params
    cols = p["dataset"]
    digest = hashlib.sha256(raw).hexdigest()
    if expected_hash is not None and digest != expected_hash:
        raise ValueError("Dataset hash differs from training. Restore the original CSV.")
    reader = csv_records(cfg, raw)
    headers = reader.fieldnames or []

    counts, ids = Counter(), set()
    errors, unknown, rows = [], [], []
    by_key, by_text = defaultdict(list), defaultdict(list)
    for index, row in enumerate(reader, 1):
        ad_id = (row[cols["id"]] or "").strip()
        label = (row[cols["label"]] or "").strip()
        text = row[cols["text"]]
        group = (row.get(cols["group"]) or "").strip()
        counts[label] += 1
        if None in row:
            errors.append(f"Record {index}: unexpected extra fields")
        if not ad_id or ad_id in ids:
            errors.append(f"Record {index}: missing or duplicate ID")
        ids.add(ad_id)
        if label not in p["classes"].values():
            errors.append(f"Record {index}: invalid label")
        if label == p["classes"]["unknown"]:
            unknown.append(ad_id)
        if not text or not has_content(text):
            errors.append(f"Record {index}: missing or empty text")
            continue
        key = normalize_word(text, p["normalization"], p["features"]["word"]["lowercase"])
        by_text[text].append(ad_id)
        by_key[key].append((ad_id, label))
        rows.append((text, label, key, group))

    duplicates, conflicts = [], []
    for matches in by_key.values():
        if len(matches) > 1:
            duplicates.append(matches)
            if len({label for _, label in matches}) > 1:
                conflicts.append(matches)
                if set(cfg.labels).issubset({label for _, label in matches}):
                    errors.append("Conflicting binary labels for identical normalized text")

    binary = [r for r in rows if r[1] in cfg.labels]
    groups = connected_groups([r[2] for r in binary], [r[3] for r in binary])
    data = Dataset(
        np.array([r[0] for r in binary], dtype=object),
        np.array([r[1] for r in binary], dtype=object),
        np.array(groups),
        digest,
        len(unknown),
    )
    audit = {
        "dataset_sha256": data.sha256,
        "records": sum(counts.values()),
        "class_distribution": {name: counts[name] for name in p["classes"].values()},
        "unknown_count": len(unknown),
        "unknown_ids": unknown,
        "has_group_column": cols["group"] in headers,
        "independent_groups": {c: len(set(data.groups[data.labels == c])) for c in cfg.labels},
        "exact_duplicates": [v for v in by_text.values() if len(v) > 1],
        "normalized_duplicates": duplicates,
        "label_conflicts": conflicts,
        "errors": errors,
    }
    examples = {key: matches[0][0] for key, matches in by_key.items()}
    return data, audit, examples


def load_holdout(cfg: Config, metadata: dict) -> tuple[np.ndarray, np.ndarray]:
    """Replay the original partition without generating a new split or writing reports."""
    digest = metadata["dataset_sha256"]
    source = upload_path(cfg, digest) if metadata.get("uploaded") else cfg.dataset
    data, audit, _ = _read(cfg, source.read_bytes(), digest)
    train, test = metadata["train_indices"], metadata["test_indices"]
    if audit["errors"] or sorted(train + test) != list(range(len(data.labels))):
        raise ValueError("Saved partition is inconsistent with the dataset.")
    if set(data.groups[train]).intersection(data.groups[test]):
        raise ValueError("Saved partition has overlapping groups.")
    return data.texts[test], data.labels[test]


def audit_data(cfg: Config, uploaded: bytes | None = None) -> tuple[Dataset, Split]:
    data, audit, examples = _read(cfg, cfg.dataset.read_bytes() if uploaded is None else uploaded)
    opts = cfg.params["duplicates"]
    # Review only. No corpus-fitted vectorizer or model is used here.
    pairs = near_pairs(examples, opts["shingle_size"], opts["near_threshold"])
    limit = opts["max_pairs"]
    review = list(islice(pairs, limit + 1))
    audit["near_pairs_truncated"] = len(review) > limit
    audit["near_pairs_reported"] = min(limit, len(review))
    write_csv(cfg.reports / "near_duplicates.csv", ["id_a", "id_b", "jaccard"], review[:limit])

    try:
        split = make_split(data.labels, data.groups, cfg.params)
        audit["split"] = {
            name: dict(Counter(data.labels[idx]))
            for name, idx in (("train", split.train), ("test", split.test))
        }
        audit["test_fraction"] = len(split.test) / len(data.labels)
    except ValueError as exc:
        audit["errors"].append(str(exc))
    write_json(cfg.reports / "audit.json", audit)
    logger.info(
        "Class counts %s. Excluded %d unknown.", audit["class_distribution"], data.unknown_count
    )
    if audit["errors"]:
        raise ValueError(f"{audit['errors'][0]} See {cfg.reports / 'audit.json'}")
    logger.info("Train/test counts %s. Review %d near pairs.", audit["split"], len(review[:limit]))
    return data, split
