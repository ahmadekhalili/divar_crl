"""Duplicate grouping is independent of the predictive feature vocabulary."""

from collections import Counter, defaultdict
from collections.abc import Iterator


def connected_groups(keys: list[str], sources: list[str]) -> list[int]:
    """Take the transitive closure of duplicate text and nonempty source groups."""
    parent = list(range(len(keys)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for values in (keys, sources):
        first = {}
        for i, value in enumerate(values):
            if value:
                parent[find(i)] = find(first.setdefault(value, i))
    return [find(i) for i in range(len(keys))]


def near_pairs(examples: dict[str, str], size: int, threshold: float) -> Iterator[dict]:
    """Jaccard similarity over distinct character shingles, one ID per exact group."""
    index = defaultdict(list)
    lengths = {}
    for text, ad_id in examples.items():
        shingles = {text[i : i + size] for i in range(len(text) - size + 1)}
        common = Counter()
        for token in sorted(shingles):
            common.update(index[token])
            index[token].append(ad_id)
        lengths[ad_id] = len(shingles)
        for previous, overlap in common.items():
            score = overlap / (lengths[previous] + len(shingles) - overlap)
            if score >= threshold:
                yield {"id_a": previous, "id_b": ad_id, "jaccard": score}
