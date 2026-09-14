import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent))  # Add parent directory to Python path to import central_logging
# now you should import packages from django root dir as source
from central_logging import init_central_logging, get_logger
init_central_logging()

from fastapi import FastAPI
app = FastAPI()

logger = get_logger('fastapi')


@app.get("/test", tags=["health"])
async def health_check():
    print("test fastapi function called")
    logger.info("test fastapi function called, logger")
    return {"status": "up", "version": app.version}
