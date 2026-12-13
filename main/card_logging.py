"""Keep the historical cards.log format; retries belong in web.log."""


def card_result_line(uid, url, errors, warnings, failed=False):
    symbol = "❌" if failed or errors else ("✅⚠️" if warnings else "✅")
    uid = str(uid or "").replace("\r", "\\r").replace("\n", "\\n")
    url = str(url or "").replace("\r", "\\r").replace("\n", "\\n")
    return f"{symbol} - (uid={uid}, url={url})  errors: {errors}  warns: {warnings}"
