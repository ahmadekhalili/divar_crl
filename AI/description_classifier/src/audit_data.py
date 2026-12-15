from .config import run_cli
from .training.data import audit_data

if __name__ == "__main__":
    run_cli(audit_data, "Audit labels, duplicate groups and split feasibility.")
