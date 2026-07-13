from central_logging import init_central_logging, get_logger
init_central_logging()

from django.shortcuts import render
from django.http import HttpResponse
from django.conf import settings
from django.core.cache import cache
from django.urls import reverse
from rest_framework.response import Response
from rest_framework.views import APIView

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, ElementClickInterceptedException
from asgiref.sync import async_to_sync
import time
import logging
from pathlib import Path
from urllib.parse import quote_plus
import pymongo
import os
import environ
import threading
import requests
import redis
from pymongo import MongoClient

#from .crawl import get_files, test_crawl, provide_update_file

from .serializers import FileMongoSerializer
from .mongo_client import get_mongo_db, ConnectionFailure
from .methods import write_by_django
from .redis_client import REDIS as r, add_final_card_to_redis, set_uid_url_redis, get_files_for_update_redis
from .init import get_browser_simple, aget_browser_simple, get_browser, PkayWrightStealth
from .crawl import get_cards_urluid, crawl_files, crawl_file_batch, RunModules, GetValue
from .models import ApartmentItem

logger = get_logger('web')
logger_separation = get_logger("web_separation")     # print on web.log but more cleaner  (without preficts)
logger_file = get_logger('file')
logger_card = get_logger('card')  # fastapi logger
driver_logger = logging.getLogger('driver')
logger_redis = logging.getLogger('redis')

env = environ.Env()
environ.Env.read_env(os.path.join(Path(__file__).resolve().parent.parent, '.env'))  # point to django root dir


class Test(APIView):
    """Simple fallback approach for closing the map button"""
    def get(self, request):
        title, ob_driver = None, None
        #rn = crawl_file_batch(page, 1)
        #title = json.loads('{\"mahale\": \"\\u06a9\\u06cc\\u0627\\u0646\\u0634\\u0647\\u0631\"}')
        #rn = get_cards_urluid("کیانشهر", limited_max_files=True)
        #title = MongoClient("mongodb://mongo:27017").server_info()

        crawl_files()

        #obj = ApartmentItem(uid="asd", is_ejare=True, url="")
        #title = obj.model_dump()  # this is datetime object
    
        #ob_driver = PkayWrightStealth()
        try:
            url = "https://divar.ir/v/%D9%81%D8%B1%D9%88%D8%B4-%D9%88%DB%8C%DA%98%D9%87-%D8%AF%D9%88-%DA%A9%D9%84%D9%87-%D9%85%D8%AD%D8%AF%D9%88%D8%AF%D9%87-%D8%A8%D9%84%D9%88%D8%A7%D8%B1-%D8%A7%D9%85%D8%A7%D9%85-%D8%B1%D8%B6%D8%A7/QaEGFijk"
            #ob_driver.page.goto(url, timeout=20000)
            #title = get_time_and_address_method(ob_driver.page)
        except Exception as e:
            logger.error(f"test view failed running: {e}")
        finally:
            if ob_driver:
                ob_driver.close()

        return Response({'success': f'Simple test completed, title: {title}'})

'''
class CrawlView(APIView):
    def get(self, request):
        logger.info(f"logger working")
        location_to_search = 'کیانشهر'  # request.data['location_to_search']  # like 'کیانشهر'
        get_files(location_to_search=location_to_search, max_files=settings.MAX_FILE_CRAWL)
        return Response({"status:": "program returned"})
'''


from fastapi_app.methods import read_from_mongo
from fastapi_app.mongo_client import client
import httpx
def admin_properties_list(request):
    # {"title": ..., "uid": ..., "image_thumbnail": img_src, "url": property_url}
    fastapi_url = f"{settings.FASTAPI_BASE_URL}/read_mongo"
    response = httpx.get(fastapi_url, timeout=10.0)
    response.raise_for_status()

    properties: list = response.json()

    logger.debug(f"number of properties: {len(properties)}")
    logger.debug(f"properties type: {type(properties)}")
    properties_card = []

    for prop in properties:
        image_srcs = prop.get("image_srcs") or []

        image_thumbnail = image_srcs[0] if image_srcs else ""
        uid = prop.get("uid", "")
        title = prop.get("title", "بدون عنوان")

        url = reverse("main:admin_card_detail", kwargs={"uid": uid})

        properties_card.append({
            "uid": uid,
            "title": title,
            "image_thumbnail": image_thumbnail,
            "url": url,
        })

    return render(request, "main/list.html", {"properties": properties_card})
    

    return HttpResponse(f"result: {data}")

def admin_card_detail(request):
    return render(request, "main/index.html", {})
