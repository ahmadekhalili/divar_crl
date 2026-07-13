import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent))  # Add parent directory to Python path to import central_logging
# now you should import packages from django root dir as source
from central_logging import init_central_logging, get_logger
init_central_logging()

from fastapi import FastAPI, HTTPException
from typing import List, Dict, Optional
from bson import ObjectId
from pathlib import Path
import environ
import asyncio
import os

from fastapi_app.methods import upload_and_get_image_paths, listen_redis, read_from_mongo, serialize_mongo_value  # you can use .methods to refeere fastapi_App.methods, because current dir appended to sys in first (hight priority)
from fastapi_app.mongo_client import db, client
from main.models import GeneralModel

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()
env.read_env(os.path.join(BASE_DIR, '.env'))
app = FastAPI()

logger = get_logger('fastapi')


@app.on_event("startup")
async def start_consumer():
    logger.info("fastapi started and listening to redis")
    """This runs ONCE when the application starts (always listening to redis)"""
    try:
        await GeneralModel.index_creation(db)
    except Exception as e:  # refresh indexes
        await GeneralModel.index_deletaion(db)
        try:
            await GeneralModel.index_creation(db)
        except Exception as e:
            logger.error(f"error in index creation: {e}")
            #raise
    asyncio.create_task(listen_redis())


# ─── serve file creation endpoint ──────────────────────────────────────────────────────
@app.post("/files_create")
async def write_to_mongo(items: list):
    logger.info("post request sent successfully to fastapi: create_files")
    try:        # check mongo connection first
        await db.client.server_info()
    except Exception as e:
        logger.error(f"Could not connect to MongoDB. error: {e}")
        raise

    try:         # upload file images eficiently (asynchron)
        docs = []
        for item in items:
            dic_value = item.dict()
            if dic_value.get("image_srcs"):
                dic_value["image_paths"] = await upload_and_get_image_paths(dic_value["image_srcs"], dic_value["uid"])
            docs.append(dic_value)
    except Exception as e:
        logger.error(f"Could not upload file images: {e}")

    try:  # write to mongo
        # insert many
        result = await db.file.insert_many(docs)
        logger.info(f"successfully was written files to mongo")
        # attach each new ObjectId
        for doc, oid in zip(docs, result.inserted_ids):
            doc["_id"] = str(oid)

        return docs
    except Exception as e:
        logger.error(f"Could not insert files in mongo db. error: {e}")


@app.get("/read_mongo")
async def read_mongo():  # get properties collections from mongo and return them as list of dicts
    try:
        results = await read_from_mongo({}, 10, False)
        results_serialized = [serialize_mongo_value(result) for result in results]
        return results_serialized
    except Exception as e:
        logger.error(f"Could not read mongo collections: {e}")
        raise {"status":"failed", "code": 500, "detail": "Could not read mongo collections"}


@app.get("/test", tags=["health"])
async def health_check():
    print("test fastapi function called")
    logger.info("test fastapi function called, logger")
    return {"status": "up", "version": app.version}
