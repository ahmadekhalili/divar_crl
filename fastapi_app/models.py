from central_logging import init_central_logging, get_logger
init_central_logging()

logger = get_logger('fastapi')
logger.info("init_central_logging imported successfully")

from main.schemas import ApartmentItem, ZaminKolangyItem, VilaItem
logger.info("app.models imported successfully")

def get_file(category, data):
    if category == "apartment":
        return ApartmentItem(**data)
    elif category == "zamin_kolangy":
        return ZaminKolangyItem(**data)
    elif category == "vila":
        return VilaItem(**data)
