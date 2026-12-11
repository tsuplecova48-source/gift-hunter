import html
import re

ROW = re.compile(
    r"<tr[^>]*>\s*<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>\s*</tr>",
    re.S | re.I,
)
TAG = re.compile(r"<[^>]+>")
MARK = re.compile(r"<mark[^>]*>.*?</mark>", re.S | re.I)
HREF = re.compile(r'href="https?://t\.me/([A-Za-z0-9_]{4,32})"', re.I)


def clean(s: str) -> str:
    return html.unescape(TAG.sub("", MARK.sub("", s))).strip()


def parse_gift_page(page: str):
    """Разбирает страницу t.me/nft/Имя-N. None, если подарка нет."""
    rows = {clean(th).lower(): td for th, td in ROW.findall(page)}
    if "model" not in rows:
        return None

    owner_username = None
    owner_name = None
    if "owner" in rows:
        m = HREF.search(rows["owner"])
        owner_username = m.group(1).lower() if m else None
        owner_name = clean(rows["owner"]) or None

    return {
        "model": clean(rows["model"]) or None,
        "backdrop": clean(rows.get("backdrop", "")) or None,
        "symbol": clean(rows.get("symbol", "")) or None,
        "owner_username": owner_username,
        "owner_name": owner_name,
    }
