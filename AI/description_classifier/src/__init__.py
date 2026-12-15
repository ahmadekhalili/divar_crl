"""Text-only Persian advertisement classification."""

import sys
from pathlib import Path


def cli_package() -> str:
    """Keep joblib's import paths identical for local CLI and Django training."""
    if __name__ != "src":
        return __name__
    package = Path(__file__).resolve().parent
    root = package.parent
    while (root / "__init__.py").is_file():
        root = root.parent
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return ".".join(package.relative_to(root).parts)
