from django.conf import settings

from pathlib import Path
from playwright.sync_api import sync_playwright
from playwright.async_api import async_playwright
from fake_useragent import UserAgent
from contextlib import contextmanager, asynccontextmanager
import os
import random
import logging
import asyncio

ua = UserAgent()
logger = logging.getLogger('web')

WINDOWS_CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
MAC_CHROME     = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
LINUX_CHROME   = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"

DESKTOP_UAS = [
    WINDOWS_CHROME,
    MAC_CHROME,
    LINUX_CHROME,
]


def get_browser_simple():
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(headless=False)
    context_options = {'viewport': {'width': 1920, 'height': 1080},}
    context = browser.new_context(**context_options)
    page = context.new_page()
    return playwright, browser, context, page

async def aget_browser_simple():
    playwright = await async_playwright().start()
    browser = await playwright.chromium.launch(headless=False)
    #context = browser.new_context()
    context = await browser.new_context()
    page = await context.new_page()
    return playwright, browser, context, page


def get_browser():
    playwright = sync_playwright().start()
    
    # Playwright is stealthier by default - no need for automation detection bypasses
    browser = playwright.chromium.launch(
        headless=settings.HEADLESS,
        # Custom Chrome path (optional - Playwright downloads its own browsers)
        # executable_path=r"C:\chrome\chrome-win64\chrome.exe",
        args=[
            '--disable-blink-features=AutomationControlled',
            '--no-sandbox',
            '--disable-dev-shm-usage',
        ]
    )
    
    # Keep Chromium's native desktop user agent. A random mobile UA changes the results layout.
    proxy_server = os.environ.get("HTTP_PROXY", "")
    context_options = {
        'viewport': {'width': 1920, 'height': 1080},
         # Incognito is default behavior in Playwright contexts
    }
    if proxy_server:
        context_options['proxy'] = {"server": proxy_server}
    context = browser.new_context(**context_options)
    
    page = context.new_page()
    return playwright, browser, context, page


async def get_browser_async():
    playwright = await async_playwright().start()

    # Playwright is stealthier by default - no need for automation detection bypasses
    browser = await playwright.chromium.launch(
        headless=settings.HEADLESS,
        # Custom Chrome path (optional - Playwright downloads its own browsers)
        # executable_path=r"C:\chrome\chrome-win64\chrome.exe",
        args=[
            '--disable-blink-features=AutomationControlled',
            '--no-sandbox',
            '--disable-dev-shm-usage',
        ]
    )
    
    # Create context with proxy and user agent
    proxy_server = os.environ.get("HTTP_PROXY", "")
    context_options = {
        'user_agent': ua.chrome,
        'viewport': {'width': 1920, 'height': 1080},
         # Incognito is default behavior in Playwright contexts
    }
    if proxy_server:
        context_options['proxy'] = {"server": proxy_server}
    context = await browser.new_context(**context_options)
    
    page = await context.new_page()
    return playwright, browser, context, page


async def get_browser_async_stealth():
    playwright = await async_playwright().start()

    # Launch with extensive stealth arguments
    browser = await playwright.chromium.launch(
        headless=settings.HEADLESS,  # Headless mode is more detectable; you're already doing this right
        args=[
            # Core anti-detection flags
            '--disable-blink-features=AutomationControlled',
            '--disable-dev-shm-usage',
            '--no-sandbox',
            
            # Additional stealth flags that mask automation signals
            '--disable-web-security',  # Helps with some CORS-based detection
            '--disable-features=IsolateOrigins,site-per-process',
            '--disable-site-isolation-trials',
            
            # Make the browser look more like a real user session
            '--disable-features=ImprovedCookieControls,LazyFrameLoading,GlobalMediaControls,DestroyProfileOnBrowserClose,MediaRouter,AcceptCHFrame',
            '--disable-background-networking',
            '--disable-background-timer-throttling',
            '--disable-backgrounding-occluded-windows',
            '--disable-breakpad',
            '--disable-component-extensions-with-background-pages',
            '--disable-features=TranslateUI',
            '--disable-ipc-flooding-protection',
            '--disable-renderer-backgrounding',
            '--enable-features=NetworkService,NetworkServiceInProcess',
            '--force-color-profile=srgb',
            '--hide-scrollbars',
            '--metrics-recording-only',
            '--mute-audio',
            '--no-first-run',
            '--no-default-browser-check',
            '--disable-default-apps',
        ]
    )
    
    # Context creation with sophisticated fingerprint masking
    proxy_server = os.environ.get("HTTP_PROXY", "")
    
    context_options = {
        'user_agent': ua.chrome,  # Make sure this is a recent, common user agent
        'viewport': {'width': 1920, 'height': 1080},
        
        # Add realistic browser features that legitimate users have
        'locale': 'en-US',
        'timezone_id': 'America/New_York',  # Or match your actual location/proxy location
        
        # Permissions that normal browsers grant
        'permissions': ['geolocation', 'notifications'],
        
        # Color scheme preference (makes fingerprint more realistic)
        'color_scheme': 'light',
        
        # Add realistic device scale factor
        'device_scale_factor': 1,
        
        # Enable JavaScript (already default, but explicit is clear)
        'java_script_enabled': True,
    }
    
    if proxy_server:
        context_options['proxy'] = {"server": proxy_server}
    
    context = await browser.new_context(**context_options)
    
    # This is the critical stealth enhancement: inject scripts before page loads
    # These scripts mask automation signatures that JavaScript can detect
    await context.add_init_script("""
        // Override the navigator.webdriver property (backup to launch arg)
        Object.defineProperty(navigator, 'webdriver', {
            get: () => undefined
        });
        
        // Mock plugins to appear like a real browser
        Object.defineProperty(navigator, 'plugins', {
            get: () => [
                {
                    0: {type: "application/x-google-chrome-pdf", suffixes: "pdf", description: "Portable Document Format", enabledPlugin: Plugin},
                    description: "Portable Document Format",
                    filename: "internal-pdf-viewer",
                    length: 1,
                    name: "Chrome PDF Plugin"
                },
                {
                    0: {type: "application/pdf", suffixes: "pdf", description: "", enabledPlugin: Plugin},
                    description: "",
                    filename: "mhjfbmdgcfjbbpaeojofohoefgiehjai",
                    length: 1,
                    name: "Chrome PDF Viewer"
                }
            ]
        });
        
        // Mock languages to appear realistic
        Object.defineProperty(navigator, 'languages', {
            get: () => ['en-US', 'en']
        });
        
        // Chrome runtime object that appears in real Chrome
        window.chrome = {
            runtime: {}
        };
        
        // Permissions API that some sites check
        const originalQuery = window.navigator.permissions.query;
        window.navigator.permissions.query = (parameters) => (
            parameters.name === 'notifications' ?
                Promise.resolve({state: Notification.permission}) :
                originalQuery(parameters)
        );
        
        // Override automation-related properties
        Object.defineProperty(navigator, 'hardwareConcurrency', {
            get: () => 8  // Most modern computers have 8+ cores
        });
        
        Object.defineProperty(navigator, 'deviceMemory', {
            get: () => 8  // Realistic RAM amount in GB
        });
    """)
    
    page = await context.new_page()
    
    # Optional but helpful: set extra HTTP headers that real browsers send
    await page.set_extra_http_headers({
        'Accept-Language': 'en-US,en;q=0.9',
        'Accept-Encoding': 'gzip, deflate, br',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1',
    })
    
    return playwright, browser, context, page

class PkayWrightStealth:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None

        playwright = sync_playwright().start()

        # Launch with extensive stealth arguments
        browser = playwright.chromium.launch(
            headless=settings.HEADLESS,  # Headless mode is more detectable; you're already doing this right
            args=[
                # Core anti-detection flags
                '--disable-blink-features=AutomationControlled',
                '--disable-dev-shm-usage',
                '--no-sandbox',
                
                # Additional stealth flags that mask automation signals
                '--disable-web-security',  # Helps with some CORS-based detection
                '--disable-features=IsolateOrigins,site-per-process',
                '--disable-site-isolation-trials',
                
                # Make the browser look more like a real user session
                '--disable-features=ImprovedCookieControls,LazyFrameLoading,GlobalMediaControls,DestroyProfileOnBrowserClose,MediaRouter,AcceptCHFrame',
                '--disable-background-networking',
                '--disable-background-timer-throttling',
                '--disable-backgrounding-occluded-windows',
                '--disable-breakpad',
                '--disable-component-extensions-with-background-pages',
                '--disable-features=TranslateUI',
                '--disable-ipc-flooding-protection',
                '--disable-renderer-backgrounding',
                '--enable-features=NetworkService,NetworkServiceInProcess',
                '--force-color-profile=srgb',
                '--hide-scrollbars',
                '--metrics-recording-only',
                '--mute-audio',
                '--no-first-run',
                '--no-default-browser-check',
                '--disable-default-apps',
            ]
        )
        
        # Context creation with sophisticated fingerprint masking
        proxy_server = os.environ.get("HTTP_PROXY", "")
        
        context_options = {
            'user_agent': random.choice(DESKTOP_UAS),  # using "ua.chrome" converts browser page to tablet UI and not recomended for scrabing
            'viewport': {'width': 1920, 'height': 1080},
            
            # Add realistic browser features that legitimate users have
            'locale': 'en-US',
            'timezone_id': 'America/New_York',  # Or match your actual location/proxy location
            
            # Permissions that normal browsers grant
            'permissions': ['geolocation', 'notifications'],
            
            # Color scheme preference (makes fingerprint more realistic)
            'color_scheme': 'light',
            
            # Add realistic device scale factor
            'device_scale_factor': 1,
            
            # Enable JavaScript (already default, but explicit is clear)
            'java_script_enabled': True,
        }
        
        if proxy_server:
            context_options['proxy'] = {"server": proxy_server}
        
        context = browser.new_context(**context_options)
        
        # This is the critical stealth enhancement: inject scripts before page loads
        # These scripts mask automation signatures that JavaScript can detect
        context.add_init_script("""
            // Override the navigator.webdriver property (backup to launch arg)
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            });
            
            // Mock plugins to appear like a real browser
            Object.defineProperty(navigator, 'plugins', {
                get: () => [
                    {
                        0: {type: "application/x-google-chrome-pdf", suffixes: "pdf", description: "Portable Document Format", enabledPlugin: Plugin},
                        description: "Portable Document Format",
                        filename: "internal-pdf-viewer",
                        length: 1,
                        name: "Chrome PDF Plugin"
                    },
                    {
                        0: {type: "application/pdf", suffixes: "pdf", description: "", enabledPlugin: Plugin},
                        description: "",
                        filename: "mhjfbmdgcfjbbpaeojofohoefgiehjai",
                        length: 1,
                        name: "Chrome PDF Viewer"
                    }
                ]
            });
            
            // Mock languages to appear realistic
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en']
            });
            
            // Chrome runtime object that appears in real Chrome
            window.chrome = {
                runtime: {}
            };
            
            // Permissions API that some sites check
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                    Promise.resolve({state: Notification.permission}) :
                    originalQuery(parameters)
            );
            
            // Override automation-related properties
            Object.defineProperty(navigator, 'hardwareConcurrency', {
                get: () => 8  // Most modern computers have 8+ cores
            });
            
            Object.defineProperty(navigator, 'deviceMemory', {
                get: () => 8  // Realistic RAM amount in GB
            });
        """)
        
        page = context.new_page()  # recalls this gives you a fresh page object (like new tab), you're still logged into the same accounts and have the same cookies
        
        # Optional but helpful: set extra HTTP headers that real browsers send
        page.set_extra_http_headers({
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        })
        
        self.playwright = playwright
        self.browser = browser
        self.context = context
        self.page = page

    def get_new_page(self):      # close previouse and open new one, you're still logged into the same accounts and have the same cookies but fresh page object
        return self.context.new_page()

    def close(self):
        playwright, browser, context, page = getattr(self, 'playwright'), getattr(self, 'browser'), getattr(self, 'context'), getattr(self, 'page')
        # ترتیب بستن مهمه: از داخلی‌ترین به خارجی‌ترین
        logger.info(f"closing playwright")
        if page:
            page.close()
        if context:
            context.close()
        if browser:
            browser.close()
        if playwright:
            playwright.stop() 
        else:
            logger.error(f"playwright instance is None in its reference class: {self}. enable to close.")

@contextmanager
def managed_browser():
    """  
    استفاده:
        with managed_browser() as (playwright, browser, context, page):
            pass
        # browser به صورت خودکار بسته می‌شود
    """    
    logger.info("🚀 Starting browser...")
    playwright, browser, context, page = get_browser()
    
    try:
        yield playwright, browser, context, page
    finally:
        logger.info("🔒 Closing browser...")
        browser.close()
        playwright.stop()


@asynccontextmanager
async def managed_browser_async():
    """
    استفاده:
        async with managed_browser() as (playwright, browser, context, page):
            # اینجا page آماده استفاده است
            await page.goto("https://example.com")
        # بعد از بلاک همه‌چی خودکار بسته میشه
    """
    logger.info("🚀 Starting browser...")
    playwright, browser, context, page = await get_browser_async_stealth()

    try:
        yield playwright, browser, context, page
    except (asyncio.CancelledError, KeyboardInterrupt, SystemExit) as e:
        logger.warning(f"⚠️ Task cancelled or interrupted: {type(e).__name__}")
        raise
    finally:
        logger.info("🔒 Closing browser...")
        try:
            await browser.close()
            await playwright.stop()
            logger.info("✅ Browser closed successfully")
        except Exception as cleanup_error:
            logger.error(f"❌ Error during browser cleanup: {cleanup_error}")
