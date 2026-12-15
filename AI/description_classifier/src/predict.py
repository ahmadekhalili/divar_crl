"""Predict the likely writing style of a single raw advertisement."""

import argparse
import json
from pathlib import Path

from . import cli_package
from .models.artifacts import load_model
from .prediction.inference import predict


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--text", required=True)
    args = parser.parse_args()
    try:
        result = predict(load_model(args.model), args.text)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    cli_package()
    main()
