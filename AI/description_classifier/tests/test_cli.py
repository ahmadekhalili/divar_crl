"""Verify the documented module entry points in separate Python processes."""

import json
import subprocess
import sys
from pathlib import Path

import yaml

from src import cli_package
from src.models.artifacts import load_model


def test_cli_round_trip(cfg, rows, write_data):
    write_data(rows)
    config_path = cfg.root / "configs" / "baseline.yaml"
    config_path.parent.mkdir()
    config_path.write_text(yaml.safe_dump(cfg.params), encoding="utf-8")

    def cli(module, *args):
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-m", f"src.{module}", *args],
            cwd=Path(__file__).resolve().parents[1],
            check=True,
            capture_output=True,
            encoding="utf-8",
        ).stdout

    for command in ("audit_data", "train", "evaluate"):
        cli(command, "--config", config_path)
    output = cli("predict", "--model", cfg.model, "--text", "آپارتمان برای فروش")
    assert json.loads(output)["predicted_class"] in cfg.labels
    expected_module = f"{cli_package()}.features.vectorizers"
    model = load_model(cfg.model)
    assert type(model["features"].named_transformers["char"]).__module__ == expected_module
