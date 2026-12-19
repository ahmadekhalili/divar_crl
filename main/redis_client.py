from central_logging import init_central_logging, get_logger
init_central_logging()

from django.conf import settings

from pathlib import Path
import os
import json
import logging
import environ
import redis
import time

env = environ.Env()
environ.Env.read_env(os.path.join(Path(__file__).resolve().parent.parent, '.env'))

logger_redis = logging.getLogger('redis')
logger = get_logger('web')
logger_file = get_logger('file')


pool = redis.ConnectionPool(
    decode_responses=True,  # This makes Redis return strings instead of bytes
    max_connections=settings.REDIS_MAX_CONNECTIONS,  # 💡‌ قانون سرانگشتی: تعداد اتصال‌های همزمان = تعداد تردها + 10٪ بافر
    host=settings.REDIS_HOST,
    port=settings.REDIS_PORT,
    db=settings.REDIS_DB,
    password=settings.REDIS_PASSWORD,
    socket_connect_timeout=5,
    # The crawler's BLPOP must be allowed to wait for its configured timeout.
    socket_timeout=max(10, settings.CARD_CRAWLER_PENDDINGS + 5),
    health_check_interval=30,
)

REDIS = redis.Redis(connection_pool=pool)


def save_result_key(message_id):
    return f"{settings.CRAWL_STREAM}:{settings.CRAWL_CONSUMER_GROUP}:result:{message_id}"


def wait_for_save_result(message_id):
    reply = REDIS.blpop(save_result_key(message_id), timeout=settings.CARD_CRAWLER_PENDDINGS)
    if reply is None:
        raise TimeoutError(f"No PostgreSQL worker response for message {message_id}")
    return reply[1]


def add_final_card_to_redis(data, file_crawl_extra):
    try:
        message_id = REDIS.xadd(settings.CRAWL_STREAM, {'data': json.dumps(data, ensure_ascii=False),
                                   'file_crawl_extra': json.dumps(file_crawl_extra, ensure_ascii=False)})
        logger.info("Queued crawl uid=%s stream=%s message_id=%s (awaiting PostgreSQL worker)",
                    data.get('uid'), settings.CRAWL_STREAM, message_id)
        return message_id
    except Exception as e:
        logger.error(f"raise error adding file record to the redis. error: {e}")
        raise   # reraise for upstream workflow


def set_uid_url_redis(cards):
    """
    cards: list of {'uid': uid, 'url': url, 'mahale': location_to_search}
    settings.CARDS_LIST: in db like. title_url_list: 1){'uid': 'Title 1', 'url': 'https://example.com/page1', 'mahale': 'janatabad'},
                                          2) ...
    settings.UNIQUE_UID: Redis set to track unique uids. is like: unique_uid: 1) "uid1" 2) "uid2"
    Important: unique_uid remains untouched, but uid_url_list popes by card crawler thread (after crawled)
    """
    added_count = 0
    duplicate_count = 0
    duplicate_uids = []

    for card in cards:
        if REDIS.sadd(settings.UNIQUE_UID, card['uid']):  # Returns 1 if added (unique), 0 if already exists
            REDIS.rpush(settings.CARDS_LIST, json.dumps({'uid': card['uid'], 'url': card['url'], 'mahale': card['mahale']}))  # or use json.dumps({...})    REDIS.rpush(settings.CARDS_LIST, f"{uid}|{url}")
            added_count += 1
        else:
            duplicate_count += 1
            duplicate_uids.append(card['uid'])

    logger_redis.info(f"duplicates (skiped): {duplicate_count}, duplicate uids: {duplicate_uids}")
    message = f'Added cards to redis: {added_count}, duplicates not added: {duplicate_count}'
    if duplicate_count:
        message = '️️⚠️ ' + message
    logger.info(message)
    return added_count


def get_uid_url_redis(mahale):  # return (None, None) in blank is required
    # if mahale False unlimite query applied. if mahale provided, query to get only those mahale records.
    # Blocks until an element is available
    # suppose 20 threads arrive here; Redis makes each thread block (sleep). They do not consume CPU
    try:
        logger_file.info("pending to get card from redis to start crawl...")

        if mahale:
            find_card_script = REDIS.register_script("""
                local items = redis.call('LRANGE', KEYS[1], 0, -1)

                for _, value in ipairs(items) do
                    local ok, card = pcall(cjson.decode, value)

                    if ok and type(card) == 'table' and card['mahale'] == ARGV[1] then
                        redis.call('LREM', KEYS[1], 1, value)
                        return value
                    end
                end

                return nil
            """)

            timeout = settings.CARD_CRAWLER_PENDDINGS
            deadline = time.monotonic() + timeout if timeout else None

            while True:
                value = find_card_script(keys=[settings.CARDS_LIST], args=[mahale])

                if value is not None:
                    break

                if deadline is not None and time.monotonic() >= deadline:
                    break

                time.sleep(0.1)

            if value is None:
                logger_file.info(f"there isn't any card in redis to get and crawl.")
                return None, None, ''

        else:
            # Blocks until an element is available
            item = REDIS.blpop(settings.CARDS_LIST, timeout=settings.CARD_CRAWLER_PENDDINGS)  # pops oldest item (left-most), brpop newest. returns None after 120

            if item:
                _, value = item
            else:
                logger_file.info(f"there isn't any card in redis to get and crawl.")
                return None, None, ''

        card = json.loads(value)

        if not isinstance(card, dict):
            raise ValueError("Input card must be an object")

        remaining = REDIS.llen(settings.CARDS_LIST)  # get remaining number of items
        logger_file.info(f"uid & url popped successfully from redis to start crawl. remains cards in db: {remaining}")
        return card.get('uid', ''), card.get('url', ''), card.get('mahale', '')

    except (ValueError, TypeError, KeyError):
        logger_file.exception("Malformed input card")
        return '', '', ''
    except Exception as e:
        logger_file.error(f"Error getting from redis record. error: {e}")
        raise


def get_files_for_update_redis():  # return (None, None) in blank is required
    # Blocks until an element is available
    # suppose 20 threads arrive here; Redis makes each thread block (sleep). They do not consume CPU
    key_name = "files_for_update"
    try:
        logger_file.info("pending to get file to update...")
        item = REDIS.blpop(key_name, timeout=settings.CARD_CRAWLER_PENDDINGS)  # pops oldest item (left-most), brpop newest. returns None after 120
        if item:
            value = json.loads(item[1])
            remaining = REDIS.llen(key_name)  # get remaining number of items
            logger_file.info(f"file uid {value['uid']} popped successfully from redis. remains cards in db: {remaining}")
            return value
        else:
            logger_file.info(f"there isn't any card in redis.")
    except Exception as e:
        logger_file.error(f"Error getting from redis record. error: {e}")
    return None
