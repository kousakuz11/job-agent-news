"""Fetch job-agency industry news from RSS feeds and write docs/news.json."""
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "news.json"
CONFIG = ROOT / "feeds.json"
JST = timezone(timedelta(hours=9))
KEEP_DAYS = 30
MAX_ITEMS = 500


def google_news_url(query: str) -> str:
    q = urllib.parse.quote(query)
    return f"https://news.google.com/rss/search?q={q}&hl=ja&gl=JP&ceid=JP:ja"


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (news-reader)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()


def parse_date(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        d = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d


def strip_tags(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def parse_feed(data: bytes, category: str, must: list[str] | None = None) -> list[dict]:
    root = ET.fromstring(data)
    items = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        # Google News titles end with " - Source"
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)]
        d = parse_date(it.findtext("pubDate"))
        if not title or not link or d is None:
            continue
        if must and not any(w in title for w in must):
            continue
        items.append({
            "title": title,
            "link": link,
            "source": source,
            "date": d.astimezone(JST).isoformat(),
            "category": category,
        })
    return items


def norm(title: str) -> str:
    return re.sub(r"[\s　「」『』【】()（）!！?？、。・:：\-–—|｜]", "", title).lower()


def main() -> int:
    cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
    exclude = cfg.get("exclude", [])
    old = []
    if OUT.exists():
        old = json.loads(OUT.read_text(encoding="utf-8")).get("items", [])

    new, errors = [], 0
    for feed in cfg["feeds"]:
        url = feed.get("url") or google_news_url(feed["query"])
        try:
            new += parse_feed(fetch(url), feed["category"], feed.get("must"))
        except Exception as e:  # keep going if one feed fails
            errors += 1
            print(f"WARN {feed.get('query') or url}: {e}", file=sys.stderr)

    cutoff = datetime.now(JST) - timedelta(days=KEEP_DAYS)
    seen, merged = set(), []
    for it in sorted(new + old, key=lambda x: x["date"], reverse=True):
        key = norm(it["title"])
        if key in seen or any(w in it["title"] for w in exclude):
            continue
        if datetime.fromisoformat(it["date"]) < cutoff:
            continue
        seen.add(key)
        merged.append(it)
    merged = merged[:MAX_ITEMS]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "updated": datetime.now(JST).isoformat(timespec="seconds"),
        "items": merged,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(merged)} items ({len(new)} fetched, {errors} feed errors)")
    return 1 if errors == len(cfg["feeds"]) else 0


if __name__ == "__main__":
    sys.exit(main())
