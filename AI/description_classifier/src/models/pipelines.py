from sklearn.dummy import DummyClassifier
from sklearn.pipeline import Pipeline
from sklearn.svm import LinearSVC

from ..features.vectorizers import feature_union


def baselines(params: dict) -> dict[str, Pipeline]:
    models = {"dummy": Pipeline([("classifier", DummyClassifier(strategy="most_frequent"))])}
    for name, branches in (
        ("word", ("word",)),
        ("char", ("char",)),
        ("combined", ("word", "char")),
    ):
        models[name] = Pipeline(
            [
                ("features", feature_union(params, branches)),
                ("classifier", LinearSVC(**params["svm"])),
            ]
        )
    return models
