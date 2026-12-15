"""One terminal Redis result per crawled card; optional failures preserve data."""

import logging
import json
from datetime import datetime, timezone
from pathlib import Path

from .listing_integrity import listing_identity, prepare_listing_page, required_listing_data


logger = logging.getLogger("web")


def crawl_and_publish(page, *, uid, url, mahale, category, is_ejare, factory,
                      publish, attempts=3, timeout_ms=10000, diagnostic_root=None,
                      request_save_result=False):
    data = {"uid": uid, "url": url, "mahale": mahale, "is_ejare": is_ejare,
            "created_at": datetime.now(timezone.utc).isoformat()}
    errors, warnings = [], []
    status = "complete"
    try:
        original_uid = uid
        uid, url = listing_identity(uid, url)
        if not original_uid:
            warnings.append("uid recovered from listing URL")
        data.update(uid=uid, url=url)
        title, readiness_warnings = prepare_listing_page(
            page, uid, url, attempts=attempts, timeout_ms=timeout_ms,
        )
        warnings.extend(readiness_warnings)
        data["title"] = title
        card = None
        try:
            card = factory(uid=uid, is_ejare=is_ejare)
            card.file.uid, card.file.url, card.file.title = uid, url, title
            card.file.mahale = mahale
            card.run(page)
        except Exception as error:
            logger.exception("Optional crawl extraction failed uid=%s", uid)
            errors.append(f"Extraction error: {type(error).__name__}: {error}")
        if card is not None:
            try:
                data.update(card.file.model_dump(mode="json"))
            except Exception as error:
                errors.append(f"Optional serialization error: {error}")
                try:
                    data.update(json.loads(json.dumps(vars(card.file), default=str)))
                except Exception:
                    logger.warning("Could not serialize optional listing fields uid=%s", uid, exc_info=True)
            for target, attribute in ((errors, "file_errors"), (warnings, "file_warns")):
                messages = getattr(card, attribute, []) or []
                target.extend(str(message) for message in (messages if isinstance(messages, list) else [messages]))
        # Validated identity/title are immutable during optional extraction.
        data.update(uid=uid, url=url, title=title)
        data = required_listing_data(data)
    except Exception as error:
        status = "failed"
        errors.append(f"{type(error).__name__}: {error}")
        logger.exception("Critical listing extraction failed uid=%s", uid)
        if diagnostic_root and uid:
            try:
                # Restrict diagnostic filenames even if the input token was bad.
                safe_uid = "".join(c for c in str(uid) if c.isascii() and (c.isalnum() or c in "_-"))[:64] or "unknown"
                target = Path(diagnostic_root) / f"file_{safe_uid}" / "crawl_failure"
                target.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(target / "page.png"), timeout=5000)
                (target / "page.html").write_text(page.content(), encoding="utf-8")
            except Exception:
                logger.warning("Could not capture failed listing diagnostics uid=%s", uid, exc_info=True)

    extra = {"category": category, "crawl_status": status,
             "file_errors": list(dict.fromkeys(errors)), "file_warns": list(dict.fromkeys(warnings))}
    # Redis failures propagate; a failed publication is never reported as saved.
    if request_save_result and status == "complete":
        extra["request_save_result"] = True
    message_id = publish(data, extra)
    return status == "complete", {**extra, "message_id": message_id}
