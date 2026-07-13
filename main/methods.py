from central_logging import init_central_logging, get_logger
init_central_logging()

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from rest_framework.response import Response

from pathlib import Path
from mapbox_vector_tile import decode
import numpy as np
import random
import time
import os
import re
from scipy.special import expit
import requests
import logging
import json
import functools
import threading
import environ


BASE_DIR = Path(__file__).resolve().parent.parent

logger = get_logger('web')
logger_separation = get_logger("web_separation")     # print on web.log but more cleaner  (without preficts)
logger_file = get_logger('file')
logger_card = get_logger('card')  # fastapi logger
driver_logger = logging.getLogger('driver')

env = environ.Env()
env.read_env(os.path.join(BASE_DIR, '.env'))


class HumanMouseMove:
    @staticmethod
    def generate_bezier_curve(start, control, end, num_points=40):
        """تولید مسیر منحنی Bézier برای حرکت طبیعی موس"""
        t_values = np.linspace(0, 1, num_points)
        curve = np.array([
            (1 - t) ** 2 * np.array(start) +
            2 * (1 - t) * t * np.array(control) +
            t ** 2 * np.array(end)
            for t in t_values
        ])
        return curve

    @staticmethod
    def sigmoid_speed_curve(num_points):
        """ایجاد لیستی از زمان‌بندی‌های حرکت بر اساس تابع سیگموئید"""
        x = np.linspace(-5, 5, num_points)
        y = expit(x)  # خروجی تابع سیگموئید
        return np.diff(y) * 2  # تبدیل به اختلاف زمانی برای حرکت نرم‌تر

    @staticmethod
    def add_random_noise(path, max_noise=2):
        """افزودن نویز تصادفی برای شبیه‌سازی لرزش‌های طبیعی دست انسان"""
        noise = np.random.randint(-max_noise, max_noise + 1, path.shape)
        return np.clip(path + noise, 0, None)  # جلوگیری از مقدار منفی

    @staticmethod
    def human_mouse_move(actions, start, end, duration=2, window_width=1920, window_height=1080):
        """Simulate human-like mouse movement while ensuring the mouse stays within bounds."""
        control = (
            (start[0] + end[0]) // 2 + random.randint(-100, 100),
            (start[1] + end[1]) // 2 + random.randint(-100, 100)
        )

        path = HumanMouseMove.generate_bezier_curve(start, control, end)
        path = HumanMouseMove.add_random_noise(path, max_noise=3)
        speed_curve = HumanMouseMove.sigmoid_speed_curve(len(path) + 1)
        actions.move_by_offset(0, 0)
        x,y = 0,0
        for i in range(1, len(path)):
            # Clamp the coordinates to ensure they stay within window bounds
            step1, step2 = path[i-1], path[i]
            step1_x, step1_y = min(max(0, int(step1[0])), window_width),  min(max(0, int(step1[1])), window_height)
            step2_x, step2_y = min(max(0, int(step2[0])), window_width), min(max(0, int(step2[1])), window_height)
            x += step2_x - step1_x
            y += step2_y - step1_y
            actions.move_by_offset(step2_x - step1_x, step2_y - step1_y)  # Move relative to start
            delay = (speed_curve[i] * duration / sum(speed_curve)) + random.uniform(0.001, 0.01)
            time.sleep(delay)

            if random.random() < 0.05:
                time.sleep(random.uniform(0.05, 0.2))
        return actions


def sync_upload_and_get_image_paths(urls, file_number):   # upload the image full url to example: /media/file_images/file 1
    folder = 'file_images'
    sub_folder = f"file {file_number}"
    paths = []
    for url in urls:
        response = requests.get(url)
        if response.status_code == 200:
            filename = os.path.basename(url.split('?')[0])  # حذف query params
            path = os.path.join(folder, sub_folder, filename)
            saved_path = default_storage.save(path, ContentFile(response.content))
            paths.append(path)
    return None


def retry_func(max_attempts=2, delay=20, fail_message_after_attempts='', loger=logger, retry_msg=''):
    """Retry decorator for acquiring Chrome driver in a thread-safe way."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(max_attempts):
                loger.info(f"try run {func.__name__}, attempt: {attempt+1}/{max_attempts}", extra={"thread_name": threading.current_thread().name})
                result = func(*args, **kwargs)
                if result:
                    return result
                if retry_msg:
                    loger.info(f"{retry_msg}. attempts: {attempt+1}/{max_attempts}")
                else:
                    loger.debug(f"retry again, result was: {result}")
                time.sleep(delay)
            if fail_message_after_attempts:
                loger.info(f"{fail_message_after_attempts} after {max_attempts} attempts.")
            return None
        return wrapper
    return decorator


def write_by_django(serializer, unique_files, errors):
    s = serializer(data=unique_files, many=True)
    if s.is_valid():
        logger.info(f"for is valid")
        files = s.save()
        return Response({'files_saved': len(files), 'files_failed': errors})
    else:
        logger.error(f"for is not valid, error: {s.errors}")
        return Response(s.errors)


def get_paths_from_template(full_path: str,
                        start_index: int = 1,
                        stop_index: int = 100):
    """
    full_path (template): e.g. /.../drivers/driver-1/chrome.exe
    Return a list of Paths like
    [/.../drivers/driver-2/chrome.exe, /.../drivers/driver-3/chrome.exe, ...]
    """
    full_path = Path(full_path).expanduser().resolve()

    filename         = full_path.name            # chrome.exe
    series_dir       = full_path.parent          # driver-1
    drivers_root_dir = series_dir.parent         # drivers

    # strip “-<digits>” at end of directory name
    series_stem = re.sub(r'-\d+\s*$', '', series_dir.name)  # -> 'driver'

    missing_in_a_row = False
    siblings = []

    for i in range(start_index, stop_index):
        candidate_dir = drivers_root_dir / f"{series_stem}-{i}"
        candidate_file = candidate_dir / filename

        if candidate_dir.is_dir():
            if missing_in_a_row:
                logger.error(f"*******driver {siblings[-1]} has not valid format. skip others")
            siblings.append(str(candidate_file))
        else:
            if missing_in_a_row:
                break  # two missing_in_a_row, means we reach end of drivers and there is not more
            missing_in_a_row = True

    if not siblings:
        logger.error("No sibling driver directories found for %s", full_path)

    return siblings


def close_playwright(playwright, browser, context, page):
    """Close all Playwright resources in reverse order of creation"""
    try:
        # ترتیب بستن مهمه: از داخلی‌ترین به خارجی‌ترین
        if page:
            page.close()
        if context:
            context.close()
        if browser:
            browser.close()
        if playwright:
            playwright.stop()  # توجه: stop نه close
            
        logger.debug(f"closed playwright successfully")
    except Exception as e:
        logger.debug(f"failed closing playwright. error: {e}")


def group_based_on_size(urls):
    """
    Group URLs based on size parameter in path
    Extracts numbers from pattern '/high/{number}/' and groups URLs by that number
    
    Args:
        urls: List of URLs to group
        
    Returns:
        Dictionary mapping size numbers to lists of URLs
        Example: {'14': [url1, url2], '15': [url3]}
    """
    pattern = r'/high/(\d+)/'
    urls_grouped = {}
        
    for url in urls:
        match = re.search(pattern, url)
        if match:
            num = re.search(pattern, url).group(1)  # number like: '14'
            if num in urls_grouped:
                urls_grouped[num].append(url)
            else:
                urls_grouped[num] = [url]
    
    return urls_grouped       # {'14': [ur1, ur2], ..}


def get_map_urls_in_size(urls, file, size=None):
    """
    Get map URLs grouped by size, or get URLs for a specific size
    
    Args:
        size: Optional size number (as string) to filter by
        
    Returns:
        If size is None: Dictionary of all grouped URLs
        If size is provided: List of URLs for that size, or None if size not found
    """
    logger_file.debug(f"network urls: {urls}")
    
    grouped = group_based_on_size(urls)  # {'14': [ur1, ur2], ..}
    
    if not size:
        return grouped
    
    if size not in grouped:
        logger_file.error(f"Size {size} is not exists in map urls. zizes list: {list(grouped.keys())}")
        file.file_warns.append(f"Size {size} is not exists in map urls.")
        return None
    else:
        return grouped[size]


class MapTileHandlerBalad:  # in crawl, its for divar canvas

    def vector_to_pixel(self, x, y, extend):  # i think every site totally has same extend, but send extend value in each network request
        px = x / extend * 256
        py = 256 - (y / extend * 256)
        return px, py

    def get_tile_cordinator(self, url):  # return 42134,25816 from url like: https://tiles.raah.ir/tiles/high/16/42134/25816.pbf?version=3
        pattern = r"/(\d+)/(\d+)\.pbf"
        match = re.search(pattern, url)
        if match:
            return match.groups()
        return None, None

    def generate_tile_key(self, url):      # key identifier for saves, query ... in db.  like: '42134_25816'
        tile_x_y = self.get_tile_cordinator(url)
        return f"{tile_x_y[0]}_{tile_x_y[1]}"

    def get_tile_location_and_buildings(self, pbf_url):
        buildings_info = []   # in fastapi model field, buildings_info is list
        pbf = requests.get(pbf_url, timeout=15).content
        tile_dict = decode(pbf)
        if not "Points_of_Interest" in tile_dict:
            logger_file.info(".pbf has not 'Points_of_Interest' layer.")
        else:
            buildings_data = tile_dict["Points_of_Interest"]
            buildings = buildings_data["features"]
            extent = buildings_data.get("extent", 4096)

            success, total = 0, len(buildings)
            for i, building in enumerate(buildings):
                px, py = None, None
                try:
                    vector_location = building['geometry'].get('coordinates')
                    # building not be out of tile
                    if vector_location and 0 <= vector_location[0] <= extent and 0 <= vector_location[1] <= extent:
                        px, py = self.vector_to_pixel(vector_location[0], vector_location[1], extent)

                        building_name = building["properties"].get("title_fa")
                        building_icon = building["properties"].get("icon")
                        buildings_info.append({'building_location': (px, py), 'building_name': building_name, 'building_icon': building_icon})
                    success += 1  # out of if scop

                except Exception as e:
                    logger_file.error(f"raise error getting buildings info, skip. error: {e}")
        logger_file.info(f"successfully extrac map buildings: {success}/{total}")
        return buildings_info

    def get_tiles_location_and_buildings(self, pbf_urls):
        tiles_info = {}
        for pbf_url in pbf_urls:
            tile_x_y = self.get_tile_cordinator(pbf_url)
            tiles_info[self.generate_tile_key(pbf_url)] = self.get_tile_location_and_buildings(pbf_url)
        return tiles_info

    def download_pbfs(self, start_x, start_y, end_x, end_y):
        pass


class MapTileHandlerDivar(MapTileHandlerBalad):  # url of pbfs is exact same
    pass

