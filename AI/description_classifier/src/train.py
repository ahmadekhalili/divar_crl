from importlib import import_module

from . import cli_package
from .config import run_cli

if __name__ == "__main__":
    train = import_module(".training.experiments", cli_package()).train
    run_cli(train, "Compare text baselines and save the combined model.")
