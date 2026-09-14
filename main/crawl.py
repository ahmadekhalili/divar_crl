from central_logging import init_central_logging, get_logger
init_central_logging()

from django.conf import settings

from .schemas import ApartmentItem, ZaminKolangyItem, VilaItem

import logging
import time
import math
import os
import re
import environ
from pathlib import Path

from .methods import close_playwright, get_map_urls_in_size, MapTileHandlerDivar
from .redis_client import set_uid_url_redis, get_uid_url_redis, add_final_card_to_redis
from .init import get_browser_simple, get_browser, PkayWrightStealth

logger = get_logger('web')
logger_separation = get_logger("web_separation")     # print on web.log but more cleaner  (without preficts)
logger_file = get_logger('file')
logger_card = get_logger('cards')  # fastapi logger
BASE_DIR = Path(__file__).resolve().parent.parent
env = environ.Env()
env.read_env(os.path.join(BASE_DIR, '.env'))


class NetworkCapture:
    """
    A complete network traffic capture system for Playwright.
    It automatically sets up event listeners when initialized and provides methods
    to query, filter, and clear captured responses.
    """
    
    def __init__(self, page):
        """
        Initialize network capture for a Playwright page.
        
        Args:
            page: Playwright Page object to monitor
        """
        self.page = page
        self._responses = []  # Private list to store captured responses
        self._setup_listeners()
    
    def _setup_listeners(self):
        """
        Set up Playwright event listeners to capture network traffic.
        
        This is the "native Playwright support" - we're using page.on() which is
        Playwright's built-in event system. Every time a network response occurs,
        our handler function is called automatically.
        """
        def response_handler(response):
            """
            Handler called for every network response.
            
            We capture the response object which contains:
            - URL
            - Status code
            - Headers
            - Body (can be retrieved if needed)
            """
            self._responses.append({
                'url': response.url,
                'status': response.status,
                'headers': response.headers,
                'response_object': response  # Keep reference to full response if needed
            })
        
        # Register the handler with Playwright's event system
        # This is the native Playwright API for network monitoring
        self.page.on("response", response_handler)
    
    def get_all_urls(self):
        """
        Get list of all captured URLs.
        
        Returns:
            List of URL strings from all captured responses
        """
        return [r['url'] for r in self._responses]
    
    def get_filtered_urls(self, filter_pattern):
        """
        Get URLs that match a specific pattern (finds keywords anywhere in the URL)
        
        filter_pattern: String to search for in URLs
        Returns: List of unique URLs containing the filter pattern
        example: match 'hight' in url: /high/12312/dsadqw/ or match 'hello' in the url /high/sir_hello_world/12312/dsadqw/
        """
        return list({r['url'] for r in self._responses if filter_pattern in r['url']})
    
    def clear(self):
        """
        Clear all captured network responses.
        
        This is useful when you want to monitor only new requests after a certain action.
        For example, clear before clicking a button, then see what requests it triggers.
        
        Returns:
            Number of responses that were cleared
        """
        count = len(self._responses)
        self._responses.clear()
        return count
    
    def get_count(self):
        """Get total number of captured responses."""
        return len(self._responses)


class RunModules:        # run a task (for example close map, go next image, ...) and dont important returning specefic elment value (like phone ,...)
    def __init__(self, page, file=None, retry=2):
        self.page = page
        self.retry = retry

    def close_map(self, retries=1):
        """
        کلیک روی دکمه 'بستن نقشه' که در لیست کارت‌ها نمایش داده می‌شود
        (متفاوت از نقشه موقعیت هر فایل در صفحه جزئیات فایل)
        """

        logger.info(f"going to close map")
        xpath = (
            "//div[@role='button']"
            "[.//div[contains(@class,'kt-fab-button--raised') "
            "and normalize-space(text())='بستن نقشه']]"
        )
        
        for attempt in range(1, retries + 1):
            try:
                # Playwright به صورت خودکار منتظر می‌ماند تا المان قابل کلیک شود
                # و به صورت اتوماتیک scroll می‌کند و مشکلات overlay را هندل می‌کند
                self.page.locator(xpath).click(timeout=10000)
                logger.info(f"map closed successfully")
                return  # موفقیت‌آمیز بود
                
            except Exception as e:
                # اگر کلیک معمولی کار نکرد، از force click استفاده می‌کنیم
                # (معادل JS click در Selenium)
                if attempt < retries:
                    logger.warning(f"Attempt {attempt} failed: {str(e)}. Retrying...")
                    time.sleep(1)
                else:
                    try:
                        logger.error(f"Normal click failed after {retries} attempts. Trying force click (JS fallback)")
                        # force=True معادل کلیک JavaScript در Selenium است
                        self.page.locator(xpath).click(force=True, timeout=5000)
                        logger.info(f"map closed by force click (JS fallback)")
                        return
                    except Exception as final_error:
                        logger.error(f"Could not click the button even with force click: {str(final_error)}")
                        raise

    def next_image(self):
        """
        کلیک روی دکمه '<' برای نمایش تصویر بعدی
        برمی‌گرداند: (bool, str) - (موفقیت، پیام)
        """
        try:
            # Playwright به صورت خودکار منتظر می‌ماند تا دکمه قابل کلیک شود
            # و خودش مشکلات stale element و click interception را مدیریت می‌کند
            self.page.locator("button[aria-label='تصویر بعدی']").click(timeout=10000)
            
            message = "Successfully clicked the 'تصویر بعدی' button."
            logger_file.info(message)
            return True, message
            
        except Exception as e:
            # در Playwright، اگر المان پیدا نشود یا کلیک نشود،
            # یک TimeoutError رخ می‌دهد
            error_message = str(e)
            
            # تشخیص نوع خطا بر اساس پیام
            if "Timeout" in error_message:
                message = "Timeout: The 'تصویر بعدی' button was not clickable within 10 seconds."
                logger_file.error(message)
                return False, message
            else:
                message = f"An unexpected error occurred hitting next image button: {error_message}"
                logger_file.error(message)
                return False, message

    def check_is_video(self):
        """
        بررسی می‌کند که آیا در گالری یک ویدیو وجود دارد یا خیر
        با timeout کوتاه ۵ ثانیه‌ای منتظر دکمه پخش ویدیو می‌ماند
        """
        video_selector = "//button[span[text()='play-f']]"
        try:
            # در Playwright، is_visible با timeout مشخص منتظر می‌ماند
            # اگر المان در زمان مشخص شده پیدا نشد، exception پرتاب می‌کند
            video_button = self.page.locator(video_selector)
            is_visible = video_button.is_visible(timeout=5000)  # 5 seconds
            
            if is_visible:
                return True, f"video is founded in gallery. video_button boolean: {bool(video_button)}"
            else:
                return False, ''
        except:  # element not found
            return False, ''


    def check_end_of_gallery(self):
        """
        بررسی می‌کند که آیا به انتهای گالری رسیده‌ایم یا خیر
        با چک کردن وجود دکمه "تصویر بعدی"
        """
        try:
            # بررسی می‌کنیم که آیا دکمه next وجود دارد و قابل کلیک است
            next_button = self.page.locator("button[aria-label='تصویر بعدی']")
            is_visible = next_button.is_visible(timeout=10000)  # 10 seconds
            
            if is_visible:
                logger_file.info(f"next_button found")
                return False, ''
            else:
                logger_file.info(f"next_button not found")
                return True, ''
        except:
            logger_file.info(f"next_button not found")
            return True, ''


    def zoom_canvas(self, canvas, steps: int = 8, delta: int = -300):
        """
        zoom روی canvas با استفاده از mouse wheel
        
        Args:
            canvas: المان canvas که می‌خواهیم روی آن zoom کنیم
            steps: number of wheel scrolls
            delta: pixes to scroll. positive → scroll down, negative → scroll up
        """
        try:
            # در Playwright، برای wheel scroll از mouse.wheel استفاده می‌کنیم
            # ابتدا باید مختصات مرکز canvas را پیدا کنیم
            box = canvas.bounding_box()
            
            if box:
                # محاسبه مرکز المان
                center_x = box['x'] + box['width'] / 2
                center_y = box['y'] + box['height'] / 2
                
                # حرکت موس به مرکز canvas
                self.page.mouse.move(center_x, center_y)
                
                # انجام wheel scroll به تعداد steps مشخص شده
                for _ in range(steps):
                    # wheel scroll: delta_y مثبت = scroll down, منفی = scroll up
                    self.page.mouse.wheel(0, delta)
            else:
                raise Exception("Could not get bounding box of canvas element")

        except Exception as e:
            self.file.file_errors.append(f"failed zoming canvas of the file. error: {e}")
            logger_file.error(f"failed zoming canvas of the file. error: {e}")


    def open_map(self):  # here should stop further crawling of map if fails (return False)
        """
        باز کردن نقشه با کلیک روی تصویر کوچک نقشه
        """
        self.available_map_element = False
        
        for i in range(self.retry):
            logger_file.info(f"try open map. retry: {i+1}/{self.retry}")
            try:
                # 1) تعریف selector - در Playwright ترجیحاً از CSS selector استفاده می‌کنیم
                locator = "picture.kt-image-block--radius-sm img[alt='موقعیت مکانی']"
                
                # 2) Wait up to 10s for the element to be present in the DOM
                # در Playwright، locator خودش منتظر می‌ماند تا المان در DOM باشد
                elem = self.page.locator(locator)
                
                # بررسی می‌کنیم که المان واقعاً در صفحه وجود دارد
                is_visible = elem.is_visible(timeout=10000)
                
                if is_visible:
                    self.available_map_element = True
                    
                    # 3) Scroll it into view (smoothly, centered)
                    # در Playwright، scroll_into_view_if_needed به صورت خودکار این کار را انجام می‌دهد
                    elem.scroll_into_view_if_needed()
                    
                    # 4) (Optional) give the scroll a moment to settle
                    # کمی صبر می‌کنیم تا scroll کامل شود و المان به طور کامل نمایش داده شود
                    self.page.wait_for_timeout(2000)  # 2 seconds
                    
                    # 5) Now wait until it's clickable
                    # Playwright به طور خودکار منتظر می‌ماند تا المان قابل کلیک شود
                    elem.click(timeout=10000)  # Click to open the map canvas
                    
                    logger_file.info(f"clicked on map successfully.")
                    return True, ''
                else:
                    raise Exception("map button element is not visible")
                    
            except Exception as e:
                if self.available_map_element:
                    logger_file.error(f"failed opening the map of the file. error: {e}")

                if i+1 == self.retry:
                    if self.available_map_element:
                        self.file.file_errors.append(f"failed opening the map of the file.")  # dont write several times
                    raise      # reraise for upstream (should stop map crawling)


    def upload_map_image(self, canvas, path, image_name):
        """
        گرفتن screenshot از canvas و ذخیره کردن آن
        
        Args:
            canvas: المان canvas که می‌خواهیم از آن screenshot بگیریم
            path: مسیر پوشه برای ذخیره تصویر - مثلاً 'media/file_wZzD48fy/file_mapes'
            image_name: نام فایل تصویر - مثلاً 'normal_view.png'
        """
        try:
            os.makedirs(path, exist_ok=True)  # ensure directory exists, no os.path.join here!
            
            # 3. take screenshot and save to image_path
            # در Playwright، screenshot یک buffer برمی‌گرداند که باید آن را ذخیره کنیم
            full_path = os.path.join(path, image_name)
            canvas.screenshot(path=full_path)
            
            # بررسی می‌کنیم که فایل واقعاً ایجاد شده است
            if os.path.exists(full_path):
                logger_file.info(f"screenshot {image_name} of map canvas has uploaded successfully to: {path}")
                return True, ''
            else:
                logger_file.error(f"Screenshot file was not created at {full_path}")
                return False, 'raise error in taking map screenshots'
                
        except Exception as e:
            message = f"failed take screenshot for: {image_name}. path: {path}. full error: {e}"
            logger_file.info(f"failed take screenshot for: {image_name}. path: {path}. full error: {e}")
            self.file.file_errors.append(f"failed take screenshot in path: {path}/{image_name}")
            return False, 'raise error in taking map screenshots'


    def close_canvas(self, timeout=10, retries=3):
        """
        Close the "موقعیت مکانی" modal by its close-button.

        Args:
            timeout: seconds to wait on each attempt
            retries: number of retry attempts

        Raises:
            TimeoutException if the button never becomes clickable.
        """
        # Unique XPath: find the div whose <p> text is exactly "موقعیت مکانی"
        close_xpath = (
            "//div[contains(@class,'kt-new-modal__title-box') "
            "and .//p[text()='موقعیت مکانی']]"
            "//button[contains(@class,'kt-new-modal__close-button')]"
        )

        for attempt in range(1, retries + 1):
            try:
                # wait for it to be clickable
                # در Playwright به صورت خودکار منتظر می‌ماند تا دکمه قابل کلیک شود
                btn = self.page.locator(close_xpath)
                
                # ensure it's in view
                btn.scroll_into_view_if_needed()
                
                # try JS click first (force=True در Playwright معادل JS click است)
                btn.click(force=True, timeout=timeout*1000)  # تبدیل به میلی‌ثانیه
                
                logger_file.info(f"successfully clicked on close map by js")
                return  # success

            except Exception as e:
                # fallback to ActionChains click
                # در Playwright، می‌توانیم بدون force کلیک کنیم (کلیک معمولی)
                try:
                    btn = self.page.locator(close_xpath)
                    
                    # hover روی المان (معادل move_to_element)
                    btn.hover()
                    
                    # کمی صبر می‌کنیم (معادل pause)
                    self.page.wait_for_timeout(200)  # 0.2 seconds
                    
                    # کلیک معمولی
                    btn.click()
                    
                    logger_file.info(f"successfully clicked on close map by ActionChains click")
                    return  # success
                except Exception:
                    # wait and retry
                    time.sleep(1)

        # if we get here, nothing worked
        raise TimeoutException(
            f"Could not locate/click the close button after {retries} attempts ({timeout}s each)."
        )


    def click_show_all_details(self, timeout=15, y_offset=-100):
        """
        click for the "نمایش همهٔ جزئیات" button.
        """
        locator = (
            "//p[normalize-space(.)='سایر ویژگی‌ها و امکانات']"
            "/ancestor::div[contains(@class,'kt-base-row__start')]"
        )

        try:
            # 1) Wait until visible
            # در Playwright، wait_for با state='visible' منتظر می‌ماند تا المان visible شود
            btn = self.page.locator(locator)
            btn.wait_for(state='visible', timeout=timeout*1000)  # تبدیل به میلی‌ثانیه

            # 2) Scroll into center, then nudge up by y_offset px
            # در Playwright، ابتدا المان را به مرکز صفحه می‌آوریم
            btn.scroll_into_view_if_needed()
            
            # سپس صفحه را به اندازه y_offset پیکسل جابجا می‌کنیم
            self.page.evaluate(f"window.scrollBy(0, {y_offset})")

            # tiny pause to let layout settle
            # کمی صبر می‌کنیم تا layout ثابت شود و المان قابل کلیک شود
            self.page.wait_for_timeout(100)  # pause کوتاه

            # 3) Move focus there (sometimes helps)
            # در Playwright، hover معادل move_to_element است
            btn.hover()

            # 4a) Try normal click
            try:
                btn.click()
                return
            except Exception:
                # 4b) Fallback: JS click
                # اگر کلیک معمولی کار نکرد، از force click استفاده می‌کنیم
                btn.click(force=True)
                return

        except Exception as e:
            raise RuntimeError(
                f"Could not find or click 'نمایش همهٔ جزئیات' within {timeout}s"
            )


class GetElement:    # get specific element and return its value
    def __init__(self, page, file=None, retry=2):
        # for distinguish is element available or unable to find we use: has_parent_element = True
        # در Playwright، driver در واقع یک page object است
        self.page = page
        self.retry = retry
        self.file = file

    def get_title_from_cardbox(self, card):  # get title from card box (not inside file page)
        # Try multiple selectors for title
        title_selectors = [
            "h2.kt-post-card__title",           # Current selector based on HTML
            "h2.unsafe-kt-post-card__title",    # Previous selector (fallback)
            ".kt-new-post-card__title",         # Alternative selector
            "h2[class*='title']",               # Any h2 with title in class
            "h2"                                # Ultimate fallback
        ]
        
        # در Playwright، ما روی selector ها حلقه می‌زنیم و سعی می‌کنیم هر کدام را امتحان کنیم
        for i, selector in enumerate(title_selectors):
            try:
                # ساخت یک locator تو در تو: ابتدا card را داریم، سپس داخل آن جستجو می‌کنیم
                title_element = card.locator(selector)
                
                # بررسی می‌کنیم که آیا المان واقعاً وجود دارد و visible است
                # با timeout کوتاه چون می‌خواهیم سریع به selector بعدی برویم
                if title_element.is_visible(timeout=2000):  # 2 seconds
                    title_text = title_element.text_content().strip()
                    
                    # بررسی می‌کنیم که متن خالی نباشد
                    if title_text:
                        logger.info(f"Found title with selector {i+1}: {selector}")
                        return True, title_text
            except Exception:
                # اگر این selector کار نکرد، به selector بعدی می‌رویم
                continue
        
        logger.error("Could not find title with any selector")
        return False, "Could not find title element"

    def get_url_from_cardbox(self, card):
        """
        استخراج URL از یک کارت
        در دیوار، لینک‌ها معمولاً شامل '/v/' هستند
        """
        # Try multiple selectors for URL
        url_selectors = [
            "a.kt-post-card__action",           # Current selector based on HTML
            "a.unsafe-kt-post-card__action",    # Previous selector (fallback)
            "a[href*='/v/']",                   # Any link containing '/v/' (divar post pattern)
            "a[class*='action']",               # Any link with action in class
            "a"                                 # Ultimate fallback
        ]
        
        for i, selector in enumerate(url_selectors):
            try:
                # ساخت locator داخل card
                link_element = card.locator(selector)
                
                # بررسی visibility با timeout کوتاه
                if link_element.is_visible(timeout=2000):
                    # دریافت attribute مربوط به href
                    href = link_element.get_attribute('href')
                    
                    # Validate it's a proper divar post URL
                    if href and '/v/' in href:
                        logger.info(f"Found URL with selector {i+1}: {selector}")
                        return True, href
            except Exception:
                continue
        
        logger.error("Could not find URL with any selector")
        return False, "Could not find URL element"

    def get_uid(self, url):
        """
        استخراج UID از URL
        این متد نیازی به تغییر ندارد چون با DOM کاری ندارد
        """
        try:
            uid = url.rstrip("/").split("/")[-1]
            logger.debug(f"successfully obtained uid: {uid}")
            return True, uid
        except Exception as e:
            return False, f"couldn't get uid from card's url. url: {e}"


    def get_phone(self):
        """
        استخراج شماره تلفن با کلیک روی دکمه نمایش شماره
        """
        phone_number = [False, '']
        
        try:
            # پیدا کردن و کلیک روی دکمه نمایش شماره
            # در Playwright، click به صورت خودکار منتظر می‌ماند تا دکمه clickable شود
            phone_button = self.page.locator(
                "button.kt-button.kt-button--primary.post-actions__get-contact"
            )
            phone_button.click(timeout=10000)  # 10 seconds
            
            # منتظر می‌مانیم تا المان شماره تلفن ظاهر شود
            phone_element = self.page.locator(
                "a.kt-unexpandable-row__action.kt-text-truncate"
            )
            
            # بررسی می‌کنیم که المان visible شده است
            phone_element.wait_for(state='visible', timeout=10000)
            
            # دریافت href و پاک کردن 'tel:' از ابتدای آن
            href = phone_element.get_attribute('href')
            phone_number = href.replace('tel:', '')
            
            # if no phone provided by client, phone_number is some characters not number
            return True, int(phone_number)
        except:  # if it's not prodided phone number, set None
            phone_number = None
        
        return phone_number

    def get_image(self, element=None):
        """
        پیدا کردن المان تصویر
        اگر element داده شود، داخل آن المان جستجو می‌کند
        وگرنه در کل صفحه جستجو می‌کند
        """
        image_element = [False, '']
        
        for i in range(self.retry):
            logger_file.info(f"retry {i+1} for get image element:")
            selector = 'img.kt-image-block__image'  # The CSS selector for the image
            page = self.page

            try:
                mini_message = " from sub element." if element else ""
                logger_file.debug(f"Attempting to find the image element{mini_message}.")
                
                if element:
                    # اگر element داده شده، داخل آن جستجو می‌کنیم
                    # element یک Locator است در Playwright
                    image_element = element.locator('img.kt-image-block__image')
                else:
                    # در کل صفحه جستجو می‌کنیم
                    image_element = page.locator(selector)
                
                # بررسی می‌کنیم که المان در DOM وجود دارد
                # در Playwright، count() به ما می‌گوید چند المان match شده است
                if image_element.count() > 0:
                    logger_file.debug(f"Successfully get PRESENT of the image. in retry {i+1}/{self.retry}")
                    return True, image_element
                else:
                    raise Exception("Image element not found")

            except Exception as e:
                logger_file.warning(f"failed getting image element. wait and retry again {i+1}/{self.retry}. Error: {e}")
                time.sleep(1)
        
        return image_element

    def get_image_src(self, image_element):
        """
        دریافت src از المان تصویر
        در Playwright، دیگر نگران StaleElementReferenceException نیستیم
        چون locator ها هر بار المان را تازه پیدا می‌کنند
        """
        for i in range(self.retry):
            try:
                # دریافت attribute مربوط به src
                # اگر image_element یک Locator باشد، مستقیماً get_attribute را صدا می‌زنیم
                image_url = image_element.get_attribute('src')
                
                if image_url:
                    logger_file.info(f"successfully get image src. in retry {i+1}/{self.retry}")
                    return True, image_url
                else:
                    raise Exception("src attribute is empty")
                    
            except Exception as e:
                logger_file.error(f"error getting image's src. retry. error: {e}. retry {i+1}/{self.retry}")
                time.sleep(1)
                
                # در Playwright، نیازی به پیدا کردن دوباره المان نیست
                # چون locator خودش این کار را انجام می‌دهد
                # اما اگر بخواهیم مثل کد قبلی عمل کنیم، می‌توانیم دوباره get_image را صدا بزنیم
                if i < self.retry - 1:  # فقط اگر هنوز تلاش باقی مانده است
                    is_image = GetElement(self.page, file=None, retry=1).get_image()
                    if is_image[0]:
                        image_element = is_image[1]
        
        return False, None

    def get_tags(self):
        """
        استخراج تگ‌های مربوط به آگهی
        """
        try:
            # پیدا کردن همه المان‌های span که داخل تگ‌ها هستند
            spans_locator = self.page.locator("div.kt-wrapper-row button.kt-chip span")
            
            # منتظر می‌مانیم تا حداقل یک span ظاهر شود
            # در Playwright، می‌توانیم با wait_for منتظر بمانیم
            spans_locator.first.wait_for(state='attached', timeout=10000)
            
            # حالا همه span ها را می‌گیریم
            all_spans = spans_locator.all()
            
            # استخراج متن از هر span و فیلتر کردن موارد خالی
            tags = []
            for span in all_spans:
                text = span.text_content().strip()
                if text:
                    tags.append(text)
            
            return True, tags
            
        except Exception as e:
            logger_file.error(f"Failed to get tags: {e}")
            return False, []

    #@Retry.run_retry
    def get_agency_info(self):
        """
        دریافت اطلاعات آژانس املاک
        """
        try:
            # Wait for the full agency card to appear
            # پیدا کردن container اصلی کارت آژانس
            container = self.page.locator(
                "label.kt-event-card.kt-event-card--has-action"
            )
            
            # منتظر می‌مانیم تا container در DOM باشد
            container.wait_for(state='attached', timeout=10000)

            # Now wait and fetch title
            # پیدا کردن عنوان داخل container
            title_elem = container.locator("p.kt-event-card__title")
            title_elem.wait_for(state='attached', timeout=5000)
            
            # پیدا کردن زیرعنوان
            subtitle_elem = container.locator("p.kt-event-card__subtitle")

            # استخراج متن از هر دو المان
            title_text = title_elem.text_content().strip()
            subtitle_text = subtitle_elem.text_content().strip()
            
            return True, {"title": title_text, "subtitle": subtitle_text}

        except Exception as e:
            logger.error(f"Error getting agency info: {e}")
            return False, ''

    def clean_rough_time(self, poblished_time):
        pre_time = poblished_time.replace("انتشار آگهی: ", "")
        logger.info(f"pre_time: {pre_time}")
        return pre_time

    def clean_rough_address(self, address):
        # Extract parts using regex and returns clear address text or datetime object
        address_match = re.search(r"در\s+(.*)$", address)  # take text after در like: تهران هروی
        address_text = address_match.group(1).strip() if address_match else ""
        
        if address_text:
            return address_text
        else:
            return ''

    def get_time_and_address(self):
        """
        استخراج زمان تقریبی و آدرس از صفحه آگهی
        """
        # for example: time: انتشار آگهی: ۱۶ بهمن ۱۴۰۴، ۱۱:۴۵
        # address: تهران هروی
        poblished_time, address = "", ""
        try:
            # click on toolbox to open up time information to retrive
            logger.info(f"started crawl time&address")
            button_toolbox = self.page.locator("div.kt-toolbox-header button.kt-toolbox-header__title-group")
            button_toolbox.click(timeout=10000)

            span_toolbox = button_toolbox.locator("span.kt-toolbox-header__title.title-wP3315")  
            address_text = span_toolbox.text_content().strip()      # it is like: "۴ هفته پیش در تهران، کیانشهر، خ صالحی"
            if address_text:
                address = self.clean_rough_address(address_text)
            else:
                logger.error(f"get rough address element but blank value. {address_text}")
                self.file.file_errors.append("get rough address element but blank value")
                
            # it open as toolbox after click on button_toolbox
            times_el = self.page.locator("p.kt-description-row__text.kt-description-row__text--primary.kt-description-row__text--small")
            
            times_text = times_el.text_content().strip()
            if times_text:
                times = times_text.split("\n")  # times is like: ["آخرین نردبان: ۱۶ بهمن ۱۴۰۴، ۱۱:۴۵", "انتشار آگهی: ۶ اسفند ۱۴۰۴، ۱۲:۳۷"]
                poblished_time = self.clean_rough_time(times[0])
            else:
                logger.error(f"get rough times element but blank value. {times_text}")
                self.file.file_errors.append("get rough time element but blank value")
            
            if poblished_time and address:
                return True, (poblished_time, address)
            else:
                return False, ''  # maybe both or one of them is blank
            
        except Exception as e:
            logger.error(f"error getting rough time & address. error: {e}")
            return False, ''

class GetValue:       # get final values ready to add in file fields
    def __init__(self, page, file_crawl=None, retry=2):
        # for distinguish is element available or unable to find we use: has_parent_element = True
        self.page = page
        self.file_crawl = file_crawl
        self.retry = retry

    def get_image_srcs(self):
        run_tasks = RunModules(self.page, self)
        get_element = GetElement(self.page, file=None, retry=2)
        image_srcs = set()
        image_success, image_counts = 0, 0  # -1 because always one time finding of next image ('<') fails after reaching galary's end
        parent_image_element = None
        for i in range(settings.MAX_IMAGE_CRAWL):  # crawl maximum MAX_IMAGE_CRAWL images. 1 and sec of image secs for video type. others assume is image. (video checks take at leats 10 sec)
            is_image = [False]  # if a file has not image, dont raise confuse error (reference before assignment below)

            # show current image processing
            logger_file.info(f"---image {i + 1}, processing...")   # putting here make so easy debugging (shown real iamge processing, not next image)
            time.sleep(1)
            # without this, always we have some extra counted images (get_image reference to previouse images because they are sill in doom with same attrs (only transform changes))
            parent_image_element = self.get_active_slide()
            if parent_image_element:
                image_counts += 1        # if the file has not image at all why we print:"crawled images: 0/1"? it should be "crawled images: 0/0"
            if i == 0 or i == 1:  # check_is_video add 10 sec delay timeout, so dont run in every loop
                is_video = run_tasks.check_is_video()
                if is_video[0]:  # skip if was video (go next image)
                    logger_file.info(f"is_video: {is_video}")
                    image_counts -= 1  # dont count videos
                else:  # its image, get image
                    is_image = get_element.get_image(element=parent_image_element)
            else:
                is_image = get_element.get_image(element=parent_image_element)
            # Get the src attribute
            if is_image[0]:
                image_url = get_element.get_image_src(is_image[1])
                if image_url[0]:
                    image_success += 1
                    image_srcs.add(image_url[1])
                else:
                    logger_file.info(f"image src failed getting")

            logger_file.debug(f"image_element boolean: {is_image[0]}")
            # try next images even not found image in current loop (dont lose others)
            next_image = run_tasks.next_image()
            #end_of_gallery = run_tasks.check_end_of_gallery()  # check via end_of_gallery may is safe and reasonable

            if not next_image[0]:
                logger_file.info(f"next_image icon not found, reached end of images")
                break

        # in mismatch maybe duplicates or fails
        message = f"crawled images: {image_success}/{image_counts}. duplicates: {image_success-len(list(image_srcs))}"
        logger_file.info(f"--{message}")
        if image_success != image_counts:
            self.file_crawl.file_errors.append(message)

        return list(image_srcs)

    def get_title_of_file(self):
        """
        Get the title of the file/listing page
        Retries multiple times with page refresh if needed
        """
        for i in range(settings.RETRY):
            try:
                # Wait for title element to be visible and get its text
                title_locator = self.page.locator("h1[class*='page-title__title']")
                title_locator.wait_for(state='visible', timeout=10000)
                title = title_locator.text_content().strip()
                logger.info(f"title crawld (retry {i+1}/{settings.RETRY}): {title}")
                return title
                
            except Exception as e:
                try:  # retry
                    message = f"couldn't get title of the card. refresh page. "
                    logger_file.error(f"couldn't get title of the card. refresh page. retry {i+1}/{settings.RETRY}. error: {e}")
                    self.screenshot_in_title_sec(self.file_crawl.file.uid, file_name=f"screenshot_in_title_error_retry{i + 1}")
                    self.file_crawl.file_warns.append(f'title retry, saved: screenshot_in_title_error_retry{i + 1}')
                    time.sleep(1)
                    # Refresh the page in Playwright
                    self.page.goto(self.file_crawl.file.url)
                    if i+1 == settings.RETRY:
                        return self.file_crawl.file.title   # return default (dynamic programming)
                except Exception as e:  # exit
                    logger_file.error(f"raise error in title section. unable to retry. exit. error: {e}")
                    return self.file_crawl.file.title
            finally:
                if i+1 == settings.RETRY:
                    self.file_crawl.file_errors.append(message)  # we dont want flaged the card as 'failure' if successfuly grabed after retry some retry


    def screenshot_in_title_sec(self, uid, file_name):
        """
        Take a screenshot and save it to the specified path
        Used for debugging when title extraction fails
        """
        relative_path = os.path.join(f'file_{uid}', 'file_images')
        full_path = os.path.join(settings.MEDIA_ROOT, relative_path)
        os.makedirs(full_path, exist_ok=True)

        filename = f'{file_name}.png'
        full_filepath = os.path.join(full_path, filename)
        
        # Take screenshot in Playwright
        self.page.screenshot(path=full_filepath)


    def get_metraj_age_oragh(self):
        """
        Extract table values for: metraj (area), age (construction year), otagh (rooms)
        These are typically in a table row with class 'kt-group-row__data-row'
        """
        try:
            file = self.file_crawl.file
            # Extract the table values (مترج، ساخت، اتاق)
            # Find all td elements in the data row
            td_elements = self.page.locator("//tr[@class='kt-group-row__data-row']//td").all()
            
            # Get text content from each td element
            file.metraj = td_elements[0].text_content().strip()
            file.age = td_elements[1].text_content().strip()
            file.otagh = td_elements[2].text_content().strip()
            
            return file.metraj, file.age, file.otagh
        except Exception as e:
            logger_file.error(f"couldn't get 'metraj', 'sakht', 'oraq' specs of the card. error: {e}")
            self.file_crawl.file_errors.append(f"couldn't get 'metraj', 'sakht', 'oraq' specs of the card.")
            return file.metraj, file.age, file.otagh


    def get_tprice_pprice_floor(self, verbose1, verbose2, verbose3):  # this class used in several classes. this section in each file has different name. for example in apartmant has totalprice, price_per_meter, floor_number. but in vilaii is is: metraj_zamin, total_price, price_per_meter and ..
        """
        Extract pricing information like: (total_price, price_per_meter, floor_number)
        The actual meaning of these fields varies by property type
        """
        try:
            file = self.file_crawl.file
            texts = []
            
            # Find all base row divs
            base_divs = self.page.locator(".kt-base-row.kt-base-row--large.kt-unexpandable-row").all()
            
            for div in base_divs:
                # Find value box inside each div
                value_box = div.locator(".kt-base-row__end.kt-unexpandable-row__value-box")
                
                # required to use try statement (some value_boxes are not real and have not p tag inside themselves)
                try:
                    # Check if p element exists inside value_box
                    p_element = value_box.locator("p")
                    if p_element.count() > 0:
                        texts.append(p_element.text_content())
                except:
                    pass
            
            if len(texts) == 4:  # texts[0] == 'bale' | 'kheir' some properties have it.
                total_price, price_per_meter, floor_number = texts[1], texts[2], texts[3]
            else:
                total_price, price_per_meter, floor_number = texts[0], texts[1], texts[2]
            
            return total_price, price_per_meter, floor_number
        except Exception as e:
            logger_file.error(f"couldn't get {verbose1}, {verbose2}, {verbose3} the card. error: {e}")
            self.file_crawl.file_errors.append(f"couldn't get {verbose1}, {verbose2}, {verbose3} the card.")
            return self.file_crawl.file.total_price, file.price_per_meter, file.floor_number  # return default values


    def get_vadie_ejare_andsoon(self):  # get vadie, ejare, vadie_exchange, floor_number
        """
        Extract 4 rental information fields: (ودیعه, اجارهٔ ماهانه, ودیعه و اجاره, طبقه)
        (deposit, monthly rent, deposit exchange option, floor number)
        Has two different extraction methods as fallback
        """
        try:
            file = self.file_crawl.file
            texts = []
            
            # Find all base row divs
            base_divs = self.page.locator(".kt-base-row.kt-base-row--large.kt-unexpandable-row").all()
            
            for div in base_divs:
                # Find value box inside each div
                value_box = div.locator(".kt-base-row__end.kt-unexpandable-row__value-box")
                
                # required to use try statement (some value_boxes are not real and have not p tag inside themselves)
                try:
                    p_element = value_box.locator("p")
                    if p_element.count() > 0:
                        texts.append(p_element.text_content())
                except:
                    pass
            
            logger.info(f"method1 vadie ejare, ..: {texts}")
            
            if len(texts) == 5:  # texts[0] == 'bale' | 'kheir' some properties have it.
                vadie, ejare, vadie_exchange, floor_number = texts[1], texts[2], texts[3], texts[4]
            else:
                vadie, ejare, vadie_exchange, floor_number = texts[0], texts[1], texts[2], texts[3]
            
            return vadie, ejare, vadie_exchange, floor_number

        except Exception as e:
            logger_file.error(f"method 1 get vadie, ejare, .. floor_number failed. try another way. error: {e}")
            try:
                vadie_exchange_text, vadie, ejare = '', None, None
                
                try:
                    # Wait for and get the exchange text element
                    elem = self.page.locator("p.kt-feature-row__title")
                    elem.wait_for(state='visible', timeout=10000)
                    vadie_exchange_text = elem.text_content().strip()  # in exchange mode must be: "ودیعه و اجارهٔ این ملک قابل تبدیل است."
                    logger.info(f"vadie_exchange_text value: {vadie_exchange_text}")
                except Exception as e:
                    logger_file.error(f"failed getting vadie_exchange_text. {e}")
                    raise

                try:
                    # Wait for convert slider section to appear
                    convert = self.page.locator(".convert-slider")
                    convert.wait_for(state='visible', timeout=10000)
                    
                    # now find only the cells in that section's kt-group-row
                    cells = convert.locator(
                        "table.kt-group-row tbody tr.kt-group-row__data-row td.kt-group-row-item__value"
                    ).all()
                    
                    vadie = cells[0].text_content().strip()
                    ejare = cells[1].text_content().strip()
                except Exception as e:
                    logger_file.error(f"failed vadie ejare values. {e}")
                    raise

                logger_file.info(f"texts: {texts}, {texts[0]}")
                # texts[0] could be 'bale' | 'kheir'
                floor_number = texts[1] if len(texts) == 2 else texts[0]
                logger_file.info(f"get values of ejare, vadie, vadie_exchange, floor_number  in method2. {vadie, ejare, vadie_exchange_text, floor_number}")
                
                return vadie, ejare, vadie_exchange_text, floor_number
                
            except Exception as e:
                logger_file.error(f"Failed getting ejera, vadie, vadie_exchange_text, floor_number values in method 2. failed totally. error: {e}")
                self.file_crawl.file_errors.append(f"Failed getting ejera, vadie, vadie_exchange, floor_number values in method 1 & 2.")
            
            return self.file_crawl.file.vadie, self.file_crawl.file.ejare, self.file_crawl.file.vadie_exchange, self.file_crawl.file.floor_number  # return default values


    def get_description(self):
        """
        Extract and clean the description text
        Removes special characters while keeping basic punctuation
        """
        try:
            # Extract and clean description
            description_element = self.page.locator("div.post-page__section--padded div.kt-base-row.kt-base-row--large div.kt-base-row__start p.kt-description-row__text.kt-description-row__text--primary")
            
            # Check if element exists
            if description_element.count() > 0:
                description = description_element.first.text_content().strip()
            else:
                description = False
            
            if description:
                # remove all symbols, only text + new lines + required signs
                description_clean = re.sub(r'[^\w\s!@#$%^&*()\-_=+;:\'"~,،؛{}\]\[]', '', description)
                return description_clean
            else:
                return self.file_crawl.file.description
                
        except Exception as e:
            logger_file.error(f"couldn't get 'description' the card. error: {e}")
            self.file_crawl.file_errors.append(f"couldn't get 'description' the card.")
            return self.file_crawl.file.description

    def get_active_slide(self):
        """
        Returns the slide element that is currently change (via 'next_button' pressing).
        each slider has a matrix like: (1, 0, 0, x, y). x changes if press to 'next_button'.
        for example slider1 (1, 0, 0, 0, y) --next--> (1, 0, 0, -480, y)
                    slider2 (1, 0, 0, -480, y) -next->(1, 0, 0, 0, y)
        with this we can identify image went on next with hight accurate.
        """
        # 1. Find all slides and the container
        # در Playwright، برای پیدا کردن همه المان‌ها از .all() استفاده می‌کنیم
        slides = self.page.locator(
            'div.keen-slider__slide.kt-base-carousel__slide'
        ).all()
        
        logger_file.debug(f"slides numbers founded: {len(slides)}")
        if not slides:
            #logger_file.warning("No slides found in slider.")
            return None
        
        # پیدا کردن container اصلی carousel
        container = self.page.locator('.keen-slider').first
        
        # دریافت bounding rectangle از container
        # در Playwright، می‌توانیم از bounding_box() استفاده کنیم یا با evaluate
        c_rect = container.evaluate(
            "element => element.getBoundingClientRect()"
        )
        
        # 2. Precompute slide width (assumed constant)
        # محاسبه عرض اسلاید (فرض می‌کنیم همه اسلایدها عرض یکسانی دارند)
        slide_width = slides[0].evaluate(
            "element => element.clientWidth"
        )
        
        #logger_file.info(f"Looking through {len(slides)} slides (width={slide_width}px)")
        
        # حلقه روی هر اسلاید برای پیدا کردن اسلاید فعال
        for idx, slide in enumerate(slides, start=1):
            # 3. Get the transform and extract tx
            # دریافت transform از computed style و استخراج مقدار translateX
            transform = slide.evaluate(
                "element => window.getComputedStyle(element).transform || 'none'"
            )
            
            #logger_file.debug(f"[slide {idx}] raw transform: {transform}")
            
            # default tx=0 for 'none'
            tx = 0.0
            if transform != 'none':
                # استخراج مقدار translateX از matrix با استفاده از regex
                m = re.match(r"matrix\([^,]+,[^,]+,[^,]+,[^,]+,([-\d.]+),", transform)
                if m:
                    tx = float(m.group(1))
                else:
                    pass
                    #logger_file.debug(f"[slide {idx}] couldn't parse tx from {transform}")
            
            #logger_file.debug(f"[slide {idx}] translateX = {tx}px")
            
            # 4. Check that tx is essentially a multiple of slide_width
            #    (i.e. it's one of the carousel's discrete positions)
            # بررسی می‌کنیم که آیا tx مضربی از slide_width است
            # (یعنی در یکی از موقعیت‌های مجزای carousel قرار دارد)
            if slide_width and abs(tx) % slide_width > 1e-3:
                #logger_file.debug(f"[slide {idx}] offset not aligned to slide width, skipping")
                continue
            
            # 5. Finally, verify the slide's bounding box sits inside the container
            # در نهایت، بررسی می‌کنیم که آیا bounding box اسلاید کاملاً داخل container است
            s_rect = slide.evaluate(
                "element => element.getBoundingClientRect()"
            )
            
            # چک می‌کنیم که آیا اسلاید کاملاً در محدوده دید قرار دارد
            # با یک مارجین خطای کوچک (±1 پیکسل)
            if (s_rect['left'] >= c_rect['left'] - 1 and
                    s_rect['right'] <= c_rect['right'] + 1):
                #logger_file.info(f"[slide {idx}] is fully in view — selecting as active")
                return slide
            else:
                pass
                #logger_file.debug(f"[slide {idx}] partially out of view, skipping")
        
        #logger_file.warning("No active slide found.")
        return None

    def fetch_urls_from_network(self):
        """
        Fetch all URLs from captured network responses.
        """
        return self.network_capture.get_all_urls()

    def fetch_urls_from_network_wire(self):
        """
        Fetch URLs that contain '?version=3' from captured network responses.
        """
        # Filter responses that have '?version=3' in their URL
        return self.network_capture.get_filtered_urls("?version=3")


class FileBase:
    def __init__(self, uid):
        self.uid = uid
        self.file = None
        self.file_errors = []
        self.screenshot_map_path = env('screenshot_map_path').format(uid=uid)

    def get_agency(self, get_element):  # agency element available in some files (only in "amlaki" files)
        try:
            agency = get_element.get_agency_info()
            if agency[0] and agency[1].get('title'):
                self.file.agency = agency[1].get('title')
                logger_file.info(f"agency_info: {agency[1].get('title')}")
        except Exception as e:
            logger_file.warning(f"this file has not agency info (may personal file). error: {e}")

    def run(self):  # start crawling (run sub methods)
        # its important to use try except here, to stop some further crawling at specific point (for example in crawl_map) but dont let whole programs runs flow stop at all. (get to except and prevent stop failing). so stopabale arcitecture without stop of flow is our purpose
        # its important to catch raise of downstream methods to stop in specific point
        try:
            pass
        except:
            pass


class Apartment(FileBase):
    def __init__(self, uid, is_ejare):
        self.uid = uid
        self.is_ejare = is_ejare
        self.file = ApartmentItem(uid=uid, is_ejare=is_ejare, url="")
        self.file_errors = []    # collect all errors while crawling inside it. logs as: "❌" for logs
        self.file_warns = []     # collect all warns while crawling inside it. logs as: "⚠️" for logs
        self.screenshot_map_path = env('screenshot_map_path').format(uid=uid)

    def __repr__(self):
        # Get the current module and class name dynamically
        current_module = self.__class__.__module__
        current_class = self.__class__.__name__
        title = getattr(self, 'title', None)   # if use class before crawling, raise error so here required
        return f"<{current_module}.{current_class}> {title}"  # is like: '<main.crawl.Apartment title...'

    def get(self, attr, default=None):  # add get support to use like: Apartment.get('title', None)
        return getattr(self, attr, default)

    def crawl_main_data(self, page):
        # Extract the title
        try:
            get_element = GetElement(page, file=self)
            get_value = GetValue(page, file_crawl=self)
            self.file.title = get_value.get_title_of_file()

            is_timeaddress = get_element.get_time_and_address()  # returns blank if not found
            if is_timeaddress[0]:
                rough_time, rough_address = is_timeaddress[1]
                self.file.rough_time = rough_time
                self.file.rough_address = rough_address

            self.file.metraj, self.file.age, self.file.otagh = get_value.get_metraj_age_oragh()

            # Extract ejare section
            if self.is_ejare:
                self.file.vadie, self.file.ejare, self.file.vadie_exchange, self.file.floor_number = get_value.get_vadie_ejare_andsoon()
            else:
                self.file.total_price, self.file.price_per_meter, self.file.floor_number = get_value.get_tprice_pprice_floor("total_price", "price_per_meter", "floor_number")

            try:
                # Extract پارکینگ، آسانسور، انباری، بالکن information
                general_features = [td.text_content().strip() for td in page.query_selector_all("xpath=//td[@class='kt-group-row-item kt-group-row-item__value kt-body kt-body--stable']")]
                self.file.general_features = general_features
            except Exception as e:
                logger_file.error(f"couldn't get 'general_features' the card. error: {e}")
                self.file_errors.append(f"couldn't get 'general_features' the card.")

            self.file.description = get_value.get_description()

            tags = get_element.get_tags()
            if tags[0]:
                self.file.tags = tags[1]
                logger_file.info(f"tags: {tags[1]}")

            # returns like:  {'title': 'مشاورین املاک پلاک', 'subtitle': 'همهٔ آگهی\u200cهای کسب\u200cو\u200cکار'}
            self.get_agency(get_element)

        except Exception as e:
            logger_file.error(f"raise error in crawl main data section. error: {e}")
            self.file_errors.append(f"raise error in crawl main data section.")

    def crawl_images(self, page):
        try:
            get_value = GetValue(page, self)
            self.file.image_srcs = get_value.get_image_srcs()        # 'set' is not json serializer
        except Exception as e:
            logger_file.error(f"error in image section. error: {e}")
            self.file_errors.append(f"error in image section.")

    def crawl_map(self, page):
        run_modules = RunModules(page, self)
        get_value = GetValue(page, self)
        map_paths = []
        map_opended = False
        run_modules.available_map_element = False  # can set True in open_map, False means there isnt any map for the file so dont add error of like: "unable to find map .." in self.file_errors
        try:
            map_opended = run_modules.open_map()[0]  # open map to take screenshot from canvas (map area)
            if not map_opended:
                return   # stop further crawling
            time.sleep(6)            # its required, canvas element cant be wait at all via selenium functions
            canvas = page.query_selector("canvas.mapboxgl-canvas")
            logger_file.info(f"bool map's canvas: {bool(canvas)}")

            is_uploaded = run_modules.upload_map_image(canvas, self.screenshot_map_path, "normal_view.png")
            if is_uploaded[0]:
                map_paths.append(os.path.join(self.screenshot_map_path, "normal_view.png"))
            elif run_modules.available_map_element:
                self.file_errors.append(is_uploaded[1])

            network_inspect = NetworkCapture(page)  # here must be before zooming, otherwise urls are blank!
            # 4. Zoom in default steps of zoom_canvas
            run_modules.zoom_canvas(canvas)
            time.sleep(1.2)
            urls = network_inspect.get_all_urls()  # before zoo urls is blank

            urls = get_map_urls_in_size(urls, self, size='16')  # 'self', not 'self.file' (self.file has not .file_warns)
            if urls:
                map_tile_handler = MapTileHandlerDivar()
                self.file.map_tiles_urls = urls
                self.file.map_tiles_buildings = map_tile_handler.get_tiles_location_and_buildings(urls)
                logger_file.info(f"successfully filled 'map_tiles_urls'. {urls}")
            else:
                logger_file.error(f"not found any urls in the network for map tiles.")
            time.sleep(5)
            is_uploaded2 = run_modules.upload_map_image(canvas, self.screenshot_map_path, "zoom_view.png")
            if is_uploaded2[0]:
                map_paths.append(os.path.join(self.screenshot_map_path, "zoom_view.png"))
            elif run_modules.available_map_element:
                self.file_errors.append(is_uploaded2[2])
        except TimeoutError:
            message = f"TimeoutException in map section."
            logger_file.error(message)
            if run_modules.available_map_element:
                self.file_errors.append(f"Exception in map section. element not found.")
        except Exception as e:
            message = f"Exception in map section. error: {e}"
            logger_file.error(message)
            if run_modules.available_map_element:
                self.file_errors.append(f"Some Fails in map section.")

        if map_opended:
            try:
                close_btn = run_modules.close_canvas(retries=3)
            except TimeoutError as e:
                message = f"map opended but cant close it. TimeoutException maybe close element not found, {e}"
                logger_file.error(message)
                self.file_errors.append("map opended but cant close it. TimeoutException maybe close element not found")
            except Exception as e:
                message = f"unexpected exception. map opended but cant close it. error in clicking close button: {e}"
                logger_file.error(message)
                self.file_errors.append("unexpected exception. map opended but cant close it.")
        self.file.map_paths = map_paths

    #@Retry.run_retry
    def crawl_extra_data(self, page):  # opens "نمایش همهٔ جزئیات" button and get: 'specs', 'features'
        # 'specs' for key:value information, and 'features' for single values (end of the subscreen)
        logger_file.info(f"starting crawl_extra_data nice")
        run_modules = RunModules(page, self)
        try:
            run_modules.click_show_all_details()
            logger_file.info(f"successfully clicked on 'نمایش همهٔ جزئیات' button")
        except Exception as e:
            logger_file.error(f"Failed clicking on 'نمایش همهٔ جزئیات'. error: {e}")
            self.file_errors.append(f"Failed to get extra data. cant click on 'نمایش همهٔ جزئیات'")
            return       # cant get other data too so return
        try:
            # Wait for the modal to be present
            modal_body = page.locator(".kt-modal__body")
            modal_body.wait_for(state='visible', timeout=10000)

            # Extract the titles and values for general specs
            specs = {}
            rows = modal_body.locator(".kt-unexpandable-row").all()
            for row in rows:
                title = row.locator(".kt-base-row__title").text_content()
                value = row.locator(".kt-unexpandable-row__value").text_content()
                specs[title] = value
            self.file.specs = specs
            logger_file.info(f"successfully filled 'specs'. specs number: {len(specs)}")

            # Extract full features under "امکانات"
            features = []
            feature_elements = modal_body.locator(".kt-feature-row").all()
            for el in feature_elements:
                feature = el.locator(".kt-feature-row__title").text_content()
                features.append(feature)
            self.file.features = features
            logger_file.info(f"successfully filled 'features'. features number: {len(features)}")
        except TimeoutError as e:
            logger.exception("Error extracting data in ('نمایش همهٔ جزئیات') section. error: Timed out waiting for visibility.")
        except Exception as e:
            message = f"Error extracting data in ('نمایش همهٔ جزئیات') section. error: {e}"
            logger_file.error(message)
            self.file_errors.append("Error extracting data in ('نمایش همهٔ جزئیات') section (after opening)")
            return {}, []

        # Close the modal by clicking the close button
        close_button = page.locator("xpath=//button[@class='kt-button kt-button--inlined kt-button--circular kt-modal__close-button']")
        close_button.click()

    def run(self, page):  # Crawl all the information and add to self.file
        # its important to use try except here, to stop some further crawling at specific point (for example in crawl_map) but dont let whole programs runs flow stop at all. (get to except and prevent stop failing). so stopabale arcitecture without stop of flow is our purpose
        logger.info(f"going to crawl_main_data")
        try:
            self.crawl_main_data(page)
        except Exception as e:
            logger.debug(f"error in run/crawl_main_data, just for debug {e}")

        try:
            self.crawl_images(page)
        except Exception as e:
            logger.debug(f"error in run/crawl_images, just for debug {e}")

        try:
            self.crawl_map(page)
        except Exception as e:
            logger.debug(f"error in run/crawl_map, just for debug {e}")

        try:
            self.crawl_extra_data(page)
        except Exception as e:
            logger.debug(f"error in run/crawl_extra_data, just for debug {e}")


class ZaminKolangy(Apartment):  # general_features, specs, features removed
    def __init__(self, uid, is_ejare):
        super().__init__(uid, is_ejare)
        self.file = ZaminKolangyItem(uid=uid, is_ejare=is_ejare, url="")

    def crawl_main_data(self, page):
        # Extract the title
        try:
            get_element = GetElement(page, self)
            get_value = GetValue(page, file_crawl=self)
            self.file.title = get_value.get_title_of_file()

            is_timeaddress = get_element.get_time_and_address()  # returns blank if not found
            if is_timeaddress[0]:
                rough_time, rough_address = is_timeaddress[1]
                self.file.rough_time = rough_time
                self.file.rough_address = rough_address

            # in ZaminKolagy files, we have not ejare part.
            self.file.metraj, self.file.total_price, self.file.price_per_meter = get_value.get_tprice_pprice_floor("metraj", "total_price", "price_per_meter")

            self.file.description = get_value.get_description()

            tags = get_element.get_tags()
            if tags[0]:
                self.file.tags = tags[1]
                logger_file.info(f"tags: {tags[1]}")

            # returns like:  {'title': 'مشاورین املاک پلاک', 'subtitle': 'همهٔ آگهی\u200cهای کسب\u200cو\u200cکار'}
            self.get_agency(get_element)
        except Exception as e:
            logger_file.error(f"raise error in crawl main data section. error: {e}")
            self.file_errors.append(f"raise error in crawl main data section.")

    def run(self, page):  # Crawl all the information and add to self.file
        # its important to use try except here, to stop some further crawling at specific point (for example in crawl_map) but dont let whole programs runs flow stop at all. (get to except and prevent stop failing). so stopabale arcitecture without stop of flow is our purpose
        logger.info(f"going to crawl_main_data")
        try:
            self.crawl_main_data(page)
        except Exception as e:
            logger.debug(f"error in .run crawl_main_data, just for debug {e}")

        try:
            self.crawl_images(page)
        except Exception as e:
            logger.debug(f"error in .run crawl_images, just for debug {e}")

        try:
            self.crawl_map(page)
        except Exception as e:
            logger.debug(f"error in .run crawl_map, just for debug {e}")


class Vila(Apartment):  # file data same with apartment
    def __init__(self, uid, is_ejare):
        super().__init__(uid, is_ejare)
        self.file.zamin_metraj = ''
        del self.file.floor_number

    def crawl_main_data(self, page):
        # Extract the title
        try:
            get_element = GetElement(page, self)
            get_value = GetValue(page, file_crawl=self)
            self.file.title = get_value.get_title_of_file()

            is_timeaddress = get_element.get_time_and_address()  # returns blank if not found
            if is_timeaddress[0]:
                rough_time, rough_address = is_timeaddress[1]
                self.file.rough_time = rough_time
                self.file.rough_address = rough_address

            self.file.metraj, self.file.age, self.file.otagh = get_value.get_metraj_age_oragh()

            # Extract ejare section
            if self.is_ejare:  # in is_ejare, Apartment and vila have a bit differrence keys
                self.file.zamin_metraj, self.file.vadie, self.file.ejare, self.file.vadie_exchange = get_value.get_vadie_ejare_andsoon()
            else:  # in sell, Apartment and vila have a bit differrence keys
                self.file.zamin_metraj, self.file.total_price, self.file.price_per_meter = get_value.get_tprice_pprice_floor("zamin_metraj", "total_price", "price_per_meter")

            try:
                # Extract پارکینگ، آسانسور، انباری، بالکن information
                general_features = [td.text_content().strip() for td in page.query_selector_all("xpath=//td[@class='kt-group-row-item kt-group-row-item__value kt-body kt-body--stable']")]
                self.file.general_features = general_features
            except Exception as e:
                logger_file.error(f"couldn't get 'general_features' the card. error: {e}")
                self.file_errors.append(f"couldn't get 'general_features' the card.")

            self.file.description = get_value.get_description()

            tags = get_element.get_tags()
            if tags[0]:
                self.file.tags = tags[1]
                logger_file.info(f"tags: {tags[1]}")

            # returns like:  {'title': 'مشاورین املاک پلاک', 'subtitle': 'همهٔ آگهی\u200cهای کسب\u200cو\u200cکار'}
            self.get_agency(get_element)
        except Exception as e:
            logger_file.error(f"raise error in crawl main data section. error: {e}")
            self.file_errors.append(f"raise error in crawl main data section.")

    def run(self, page):  # Crawl all the information and add to self.file
        # its important to use try except here, to stop some further crawling at specific point (for example in crawl_map) but dont let whole programs runs flow stop at all. (get to except and prevent stop failing). so stopabale arcitecture without stop of flow is our purpose
        logger.info(f"going to crawl_main_data")
        try:
            self.crawl_main_data(page)
        except Exception as e:
            pass

        try:
            self.crawl_images(page)
        except Exception as e:
            pass

        try:
            self.crawl_map(page)
        except Exception as e:
            pass

        try:
            self.crawl_extra_data(page)
        except Exception as e:
            pass


def get_cards_urluid(location_to_search=False, limited_max_files=False):
    # get cards {'uid': uid, 'url': url, 'mahale': location_to_search} and add them to redis (via set_uid_url_redis)
    # if limited_max_files True, grab cards apears in one screen (roughly 25 cards). limited_max_files False, scroll until reach end of page.
    # if location_to_search False, search for all properties
    unique_cards_counts = 0
    playwright, browser, context, page = get_browser()
    base_url = "https://divar.ir"
    url = settings.FILES_URL(settings.CATEGORY, settings.IS_EJARE)
    try:
        if not page:
            raise
        page.goto(url)  # Load the web page
        crawl_modules = RunModules(page)

        try:
            crawl_modules.close_map(retries=1)
            logger.info(f"map closed successfully")
        except Exception as e:
            logger.info(f"failed in map closing task. skipping.")

        if location_to_search:  # if not provided location_to_search, search for all properties
            try:
                search_input = page.locator('input.kt-nav-text-field__input')
                search_input.fill(location_to_search)
                search_input.press('Enter')
                # While Playwright has smart waiting, sometimes UI frameworks need a moment
                time.sleep(1)
            except Exception as e:
                logger.error(f"failed add to search. error: {e}")
        
        try:
            # Get the initial scroll height of the page
            last_height = page.evaluate("document.body.scrollHeight")

            cards = []  # using set() make unordered of cards
            scroll_count = 0

            while True:
                cards_on_screen = []

                # Try multiple selectors in case the website structure changes
                card_selectors = [
                    "article.kt-post-card",           # Current selector based on HTML
                    "article.unsafe-kt-post-card",    # Previous selector (fallback)
                    "article[class*='post-card']",    # Any article with post-card in class
                    ".kt-post-card",                  # Class-only selector
                    "article"                         # Ultimate fallback
                ]
                
                # Iterate through each selector until we find one that returns cards and break
                for i, card_selector in enumerate(card_selectors):
                    try:
                        logger.info(f"Trying card selector {i+1}/{len(card_selectors)}: {card_selector}")
                        
                        # In Playwright, we create a locator for the cards
                        # This doesn't immediately search the DOM - it's a "recipe" for finding elements
                        cards_locator = page.locator(card_selector)
                        
                        # Wait for at least one card to appear in the DOM
                        try:
                            cards_locator.first.wait_for(state='attached', timeout=10000)
                        except:
                            # If timeout occurs, this selector didn't work, try the next one
                            raise Exception(f"No elements found for selector: {card_selector}")
                        
                        # Now get all matching cards as a list
                        # The all() method returns a list of Locator objects, one for each matching element
                        cards_on_screen = cards_locator.all()
                        
                        # Verify we actually got cards
                        # In Playwright, all() returns an empty list if nothing matches
                        if cards_on_screen:
                            logger.info(f"Found {len(cards_on_screen)} cards with selector: {card_selector}")
                            # Success! We found cards with this selector, so stop trying other selectors
                            break
                        else:
                            # This shouldn't happen if wait_for succeeded, but adding for safety
                            raise Exception(f"Selector matched but returned no cards: {card_selector}")
                            
                    except Exception as e:
                        logger.warning(f"Selector {card_selector} failed: {e}")
                        # Continue to the next selector in our fallback list
                        continue

                if not cards_on_screen:
                    logger.error("Could not find any cards with any selector")
                    break
                get_element = GetElement(page)
                cached_urls_of_cards = [card['uid'] for card in cards]
                failes = []
                for card in cards_on_screen:
                    sucs_title = get_element.get_title_from_cardbox(card)
                    sucs_url = get_element.get_url_from_cardbox(card)  # return like: True, url
                    sucs_uid = get_element.get_uid(sucs_url[1])
                    # some carts are blank or duplicate crawling. required to be checked here
                    if sucs_title[0] and sucs_url[0]:
                        # we dont want uid prints to mutch in our .log, to find faster specific file and debug it
                        failes.append(True)
                        #logger.info(f"succesfully obtained url and title of the card: {bool(sucs_url[1])}, {bool(sucs_title[1])}")
                    else:
                        failes.append(False)
                        if sucs_url[0] and not sucs_title[0]:
                            logger.error(f"Could not retrieve title for the card. url of card: {sucs_url[1]}, full error message: {sucs_title[1]}")
                        elif not sucs_url[0] and sucs_title[0]:
                            logger.error(f"Could not retrieve url for the card. title of card: {sucs_title[1]}, full error message: {sucs_url[1]}")
                        else:
                            logger.error(f"Could not retrieve title and url of the card. title error: {sucs_title}, url error: {sucs_url}")

                    if sucs_url[0] and sucs_title[0] and sucs_url[1] not in cached_urls_of_cards:
                        # absolute_url = urljoin(base_url, sucs_url[1])
                        cards.append({'uid': sucs_uid[1], 'url': sucs_url[1], 'mahale': location_to_search})  # sucs_url[1] is full url
                    else:  # some carts are blank, required to skip them
                        pass
                if all(failes):  # if successfully obtained all url and title of the screen (here is for lower logs prints!)
                    logger.info("✅ successfully obtained all url and title of the screen")
                else:
                    number_of_failes = len([b for b in failes if not b])
                    logger.error(f"❌ Could not retrieve title and url of the screen. failes: {number_of_failes * 100 / len(failes)}")
                
                try:
                    unique_cards_counts += set_uid_url_redis(cards)
                except Exception as e:
                    logger.error(f"❌ failed add to redis. error: {e}")

                if not limited_max_files:
                    # Scroll down to the bottom of the page
                    page.evaluate("window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' })")  # more natural behavior: .mouse.wheel(0, 10000)
                    scroll_count += 1
                    logger.debug("scroll number {scroll_count}th done")
                    time.sleep(1)  # Wait for the page to load new cards
                    # Get the new scroll height and compare with the last scroll height
                    new_height = page.evaluate("document.body.scrollHeight")
                    # If the scroll height hasn't changed, we've reached end of scroll
                    if new_height == last_height:
                        break
                    last_height = new_height
                else:
                    break  # skip scroll and exit while loop

            logger.info(f"🏠 founded cards: {unique_cards_counts}")
        except Exception as e:
            logger.error(f"failed totally getting cards url&uid. error: {e}")

    except Exception as e:
        logger.error(f"failed running playwright. error: {e}")

    finally:
        close_playwright(playwright, browser, context, page)
        logger.info(f"---card finder quited clean.")

    return unique_cards_counts


def is_page_expired(page, url):
    text_cases = ["این صفحه حذف شده یا وجود ندارد", "این آگهی حذف شده یا وجود ندارد"]  # text_cases[0] when page in unvalide
    page.goto(url)
    page_source = page.content()
    return any(text in page_source for text in text_cases)


def crawl_file_batch(page, batch_size=50):
    category, is_ejare, is_saved_to_redis  = settings.CATEGORY, settings.IS_EJARE, False
    errors = []
    for i in range(batch_size):  # now each thread can crawl more cards. after ending previouse crawl, return and take from redis and crawl
        uid, url, mahale = get_uid_url_redis()  # wait until 120 sec to arrive new records
        is_saved_to_redis = False
        if url and uid:
            url = "https://divar.ir" + url  # url is like: /v/فروش-آپارتمان-تکواحدی-کیانشهر-ب
            max_retry = 2
            try:  # "retry for re crawl the file. attempts: {i + 1}/{max_retry}" f"max retry. going to refetch from redis."
                if category == 'apartment':
                    file_instance = Apartment
                elif category == 'zamin_kolangy':
                    file_instance = ZaminKolangy
                elif category == 'vila':
                    file_instance = Vila
                logger_separation.info("----------")
                logger_file.info(f"--going to card {uid}. card url: {url}")
                page.goto(url, timeout=60000)  # 60 second timeout, required or shown blank chrome without crawling
                time.sleep(2)
                file_crawl = file_instance(uid=uid, is_ejare=is_ejare)
                logger_file.info(f"selected file_crawl category {category}: {file_crawl}")
                try:
                    file_crawl.file.url = url  # save url before crawl others
                    file_crawl.file.uid = uid
                    file_crawl.file.mahale = mahale
                    file_crawl.run(page)  # fills .file

                    if settings.WRITE_REDIS_POSTGRES:
                        add_final_card_to_redis({**file_crawl.file.model_dump(), "is_ejare": is_ejare},
                                                { "category": category, "file_errors": file_crawl.file_errors, 'file_warns': file_crawl.file_warns}  # keys should be same with file_crawl attrs
                                            )
                        is_saved_to_redis = True

                except Exception as e:
                    logger_file.error(f"failed cart to crawl. error: {e}")
                    errors.append(f"failed cart to crawl. error: {e}")
                    raise

                finally:
                    symbol = "✅" if not file_crawl.file_errors else "❌"
                    if symbol == "✅" and file_crawl.file_warns:
                        symbol = "✅⚠️"
                    message_to_write = f"{symbol} - (uid={uid}, url={url})  errors: {file_crawl.file_errors}  warns: {file_crawl.file_warns}"
                    logger_card.info(message_to_write)

            except Exception as e:
                errors.append(f"Failed totally. error: {e}")
                return False, errors

        else:
            message = "exit crawling. there isn't any uid url in db."
            errors.append(message)
            logger.info(message)
            return False, errors  # exit from two scops

        if i+1 == batch_size:  # now we can crawl if batch_size is 1
            logger.info('batch crawl endup refresh page for next batch')
            break      # exit

    return True, errors

def crawl_files():  # handles batching and iterates through crawl_file_batch
    batch_size = 50
    max_files = remaining_files = settings.MAX_FILE_CRAWL
    max_files_iter = math.ceil(max_files / batch_size) if max_files else 0  #.ceil round to upper integer, for example: 150/50=3, 151/50=4
    errors, page = [], None
    
    while max_files is None or max_files_iter:    # keep crawling until there isnt any record in redis to craw (get_uid_url_redis is None)
        current_batch_size = min(batch_size, remaining_files) if remaining_files else batch_size
        
        try:
            
            if not page:  # in first loop, we need to initialize
                ob_driver = PkayWrightStealth()    # if put inside while opens new page in every loop.
                page = ob_driver.page
            else:     # in next loops, we should refresh page for clear footprints 
                page = ob_driver.get_new_page()
                logger.info(f"page refreshed for next batch.")
                
            if page:
                logger.info(f"page loaded. ready to crawl {current_batch_size} files in this batch.")
                status, errors_batch = crawl_file_batch(page=page, batch_size=current_batch_size)
                errors.extend(errors_batch)     # errors is list of strings (not list of lists)
                
                if status:     # only update counters if crawling was successful
                    remaining_files -= current_batch_size
                    max_files_iter -= 1
                else:
                    logger.error(f"stop further batch crawling, current batch errors: {errors_batch}")
                    break
            else:
                logger.error(f"page not loaded. exit")
                return False, errors

        except Exception as e:
            logger.error(f"unexpected error: {e}")
            break

        finally:
            close_playwright(ob_driver.playwright, ob_driver.browser, ob_driver.context, ob_driver.page)
            logger.info(f"card crawler quited clean.")
    
    return True, errors
