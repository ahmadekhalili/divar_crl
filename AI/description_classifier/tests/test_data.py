import csv
import json

import numpy as np
import pytest

from src.training.data import audit_data
from src.training.splits import make_split


@pytest.mark.parametrize(
    "row,problem",
    [
        (["x", "", "private"], "empty text"),
        (["x", " \n\t\u200cـ", "private"], "empty text"),
        (["x", "خانه", "owner"], "invalid label"),
        (["u0", "خانه", "agency"], "duplicate ID"),
        (["x", "خانه", ""], "invalid label"),
        (["x", "مَـالك  نيستم", "agency"], "Conflicting binary"),
    ],
)
def test_validation(cfg, rows, write_data, row, problem):
    write_data(rows + [["extra", "مالک نیستم", "private"], row])
    with pytest.raises(ValueError, match=problem):
        audit_data(cfg)


def test_missing_column(cfg, write_data):
    write_data([], ["id", "label"])
    with pytest.raises(ValueError, match="text"):
        audit_data(cfg)


def assert_disjoint(data, split):
    assert set(split.train).isdisjoint(split.test)
    assert sorted(np.concatenate([v for _, v in split.folds])) == list(range(len(split.train)))
    for train, valid in [(split.train, split.test)] + [
        (split.train[a], split.train[b]) for a, b in split.folds
    ]:
        assert set(data.groups[train]).isdisjoint(data.groups[valid])
        assert set(data.labels[train]) == set(data.labels[valid]) == {"agency", "private"}


def test_transitive_group_merging(cfg, rows, write_data):
    rows[2][1] = rows[0][1]
    rows[4][1] = rows[3][1].replace("ی", "ي")
    write_data(rows)
    data, split = audit_data(cfg)
    assert len(set(data.groups[:6])) == 1
    assert data.unknown_count == 3
    assert len(data.labels) == 40
    assert_disjoint(data, split)
    report = json.loads((cfg.reports / "audit.json").read_text(encoding="utf-8"))
    assert report["exact_duplicates"] == [[rows[0][0], rows[2][0]]]
    assert len(report["normalized_duplicates"]) == 2


def test_without_group_column(cfg, rows, write_data):
    rows[1][1] = rows[0][1].replace("ک", "ك").replace("\n\n", " ")
    rows[3][1] = rows[2][1] + "!"
    write_data([r[:3] for r in rows], ["id", "text", "label"])
    data, split = audit_data(cfg)
    assert data.groups[0] == data.groups[1]
    assert_disjoint(data, split)
    with (cfg.reports / "near_duplicates.csv").open(encoding="utf-8-sig") as file:
        pairs = list(csv.DictReader(file))
    assert any(p["id_a"] == rows[2][0] and p["id_b"] == rows[3][0] for p in pairs)


def test_stratified_singletons(cfg):
    labels = np.array(["private"] * 30 + ["agency"] * 10)
    split = make_split(labels, np.arange(40), cfg.params)
    assert len(split.test) == 8
    assert list(labels[split.test]).count("agency") == 2


def test_no_unsafe_fallback(cfg, rows, write_data):
    for row in rows:
        if row[2] == "agency":
            row[3] = "one-source"
    write_data(rows)
    with pytest.raises(ValueError, match="independent groups"):
        audit_data(cfg)


def test_empty_dataset(cfg, write_data):
    write_data([])
    with pytest.raises(ValueError, match="Insufficient"):
        audit_data(cfg)
    assert not cfg.model.exists()


def test_rounding_keeps_enough_samples_for_cv(cfg):
    labels = np.repeat(["private", "agency"], 6)
    split = make_split(labels, np.arange(12), cfg.params)
    assert len(split.train) == 10
    assert len(split.test) == 2


def test_unbalanced_group_sizes_are_reported(cfg):
    labels = np.repeat(["private", "agency"], 40)
    groups = np.array([0] * 35 + list(range(1, 6)) + [6] * 35 + list(range(7, 12)))
    with pytest.raises(ValueError, match="No valid group"):
        make_split(labels, groups, cfg.params)
