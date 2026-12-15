"""Build a single holdout and reusable, training-relative CV indices."""

from dataclasses import dataclass
from math import ceil, floor

import numpy as np
from sklearn.model_selection import (
    GroupShuffleSplit,
    StratifiedGroupKFold,
    StratifiedKFold,
    train_test_split,
)


@dataclass
class Split:
    train: np.ndarray
    test: np.ndarray
    folds: list[tuple[np.ndarray, np.ndarray]]


def _stratified_folds(y, groups, k, seed):
    if len(set(groups)) == len(y):
        return StratifiedKFold(k, shuffle=True, random_state=seed).split(groups, y)
    # Permute whole group identifiers so that equal-size groups can break ties
    # differently on retry, without separating a group from its class counts.
    unique, inverse = np.unique(groups, return_inverse=True)
    shuffled = np.random.default_rng(seed).permutation(len(unique))[inverse]
    return StratifiedGroupKFold(k).split(groups, y, shuffled)


def _holdouts(y, groups, fraction, attempts, seed):
    if len(set(groups)) == len(y):
        # Rounding up can remove the last independent sample needed for CV.
        target = len(y) * fraction
        for size in sorted({floor(target), ceil(target)}):
            if 2 <= size <= len(y) - 2:
                yield train_test_split(
                    np.arange(len(y)), test_size=size, stratify=y, random_state=seed
                )
        return
    k = max(2, round(1 / fraction))
    if k <= min(len(set(groups)), min(np.unique(y, return_counts=True)[1])):
        for attempt in range(attempts):
            yield from _stratified_folds(y, groups, k, seed + attempt)
    # For arbitrary ratios or uneven groups, also rank intact group draws by
    # deviation from each class's target test fraction.
    draws = GroupShuffleSplit(n_splits=attempts, test_size=fraction, random_state=seed)
    yield from draws.split(groups, y, groups)


def _with_cv(y, groups, train, test, k, seed, attempts) -> Split | None:
    train_y, train_groups = y[train], groups[train]
    for attempt in range(attempts):
        folds = list(_stratified_folds(train_y, train_groups, k, seed + attempt))
        if all(len(set(train_y[a])) == len(set(train_y[b])) == 2 for a, b in folds):
            return Split(train, test, folds)
    return None


def make_split(y: np.ndarray, groups: np.ndarray, params: dict) -> Split:
    opts = params["split"]
    k, fraction = opts["folds"], opts["test_size"]
    attempts, seed = opts["group_attempts"], params["seed"]
    labels, totals = np.unique(y, return_counts=True)
    if len(labels) != 2 or any(len(set(groups[y == c])) < k + 1 for c in labels):
        raise ValueError(
            f"Insufficient samples: need at least {k + 1} independent groups per class."
        )

    candidates = []
    for train, test in _holdouts(y, groups, fraction, attempts, seed):
        test_counts = np.array([np.sum(y[test] == c) for c in labels])
        error = np.abs(test_counts / totals - fraction)
        if not test_counts.all() or error.max() > opts["max_class_fraction_error"] + 1e-12:
            continue
        if any(len(set(groups[train][y[train] == c])) < k for c in labels):
            continue
        if error.max() == 0:
            exact = _with_cv(y, groups, train, test, k, seed, attempts)
            if exact is not None:
                return exact
        else:
            candidates.append((error.sum(), train, test))

    for _, train, test in sorted(candidates, key=lambda item: item[0]):
        split = _with_cv(y, groups, train, test, k, seed, attempts)
        if split is not None:
            return split
    raise ValueError(
        f"No valid group-disjoint stratified holdout ({fraction:g}) and {k} training folds "
        "with both classes. Check group sizes, class counts and split settings."
    )
