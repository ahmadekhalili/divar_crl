from central_logging import init_central_logging, get_logger
init_central_logging()

import time
import os
import environ
from pathlib import Path

logger = get_logger('web')
logger_file = get_logger('file')
BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()
env.read_env(os.path.join(BASE_DIR, '.env'))
