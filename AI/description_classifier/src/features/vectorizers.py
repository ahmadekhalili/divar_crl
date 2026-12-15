"""TF-IDF branches with distinct preprocessing and whitespace semantics."""

from functools import partial

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion

from ..preprocessing.normalize import normalize_char, normalize_word, tokenize_word


class LayoutTfidfVectorizer(TfidfVectorizer):
    """Emit contiguous character n-grams without sklearn's whitespace collapse."""

    def build_analyzer(self):
        preprocess = self.build_preprocessor()
        lo, hi = self.ngram_range

        def analyze(document):
            text = preprocess(self.decode(document))
            for n in range(lo, hi + 1):
                for i in range(len(text) - n + 1):
                    yield text[i : i + n]

        return analyze


def feature_union(params: dict, branches: tuple[str, ...]) -> FeatureUnion:
    features = params["features"]
    transformers = []
    for name in branches:
        opts = features[name].copy()
        if opts["analyzer"] != name:
            raise ValueError(f"Expected analyzer={name} for the {name} branch.")
        opts["ngram_range"] = tuple(opts["ngram_range"])
        settings = params["normalization"]
        if name == "word":
            prepare = partial(normalize_word, settings=settings, lowercase=opts["lowercase"])
            tokenize = partial(tokenize_word, **settings["tokenizer"])
            branch = TfidfVectorizer(preprocessor=prepare, tokenizer=tokenize, **opts)
        else:
            branch = LayoutTfidfVectorizer(
                preprocessor=partial(normalize_char, settings=settings), **opts
            )
        transformers.append((name, branch))
    weights = {name: features["weights"][name] for name in branches}
    return FeatureUnion(transformers, transformer_weights=weights)
