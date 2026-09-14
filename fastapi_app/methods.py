import os
import urllib.parse
from pathlib import Path
from typing import List

import aiofiles
import environ
from fastapi import HTTPException
from httpx import AsyncClient, HTTPError, Limits
from pymongo import ReturnDocument

from central_logging import get_logger, init_central_logging
from fastapi_app.mongo_client import db


init_central_logging()

BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()
env.read_env(os.path.join(BASE_DIR, ".env"))
logger = get_logger("fastapi")


async def upload(client: AsyncClient, url: str, uid: str) -> str:
    destination = BASE_DIR / Path(env("SCREENSHOT_IMAGE_PATH").format(uid=uid))
    parsed = urllib.parse.urlparse(url)
    filename = (Path(parsed.path).name or "unnamed").replace("..", "_")
    destination.mkdir(parents=True, exist_ok=True)
    file_path = destination / filename

    async with client.stream("GET", url, timeout=10.0) as response:
        response.raise_for_status()
        async with aiofiles.open(file_path, "wb") as image:
            async for chunk in response.aiter_bytes():
                await image.write(chunk)

    return str(file_path)


async def upload_and_get_image_paths(urls: List[str], uid: str):
    limits = Limits(max_connections=10, max_keepalive_connections=5)
    async with AsyncClient(limits=limits) as client:
        paths = []
        for url in urls:
            try:
                paths.append(await upload(client, url, uid))
            except HTTPError:
                continue

    if not paths:
        raise HTTPException(status_code=400, detail="No images could be downloaded.")

    return paths


async def get_file_number(name: str) -> int:
    document = await db.counters.find_one_and_update(
        {"_id": name},
        {"$inc": {"seq": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return document["seq"]
