import json
import os
import re
from datetime import datetime, timezone
import feedparser
import requests
import trafilatura

SEEN_FILE = "data/seen_urls.json"


def load_seen_urls() -> set:
    if not os.path.exists(SEEN_FILE):
        return set()
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except Exception:
        return set()


def save_seen_urls(seen: set) -> None:
    os.makedirs("data", exist_ok=True)
    # Keep the last 1,500 URLs so the file stays fast and compact
    trimmed = list(seen)[-1500:]
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(trimmed, f, indent=2)


def clean_html(raw: str) -> str:
    return re.sub(r"<[^>]+>", "", raw or "").strip()


def extract_article_snippet(url: str, fallback: str) -> str:
    try:
        resp = requests.get(url, timeout=8, headers={"User-Agent": "Mozilla/5.0"})
        if resp.ok:
            extracted = trafilatura.extract(resp.text, include_comments=False)
            if extracted and len(extracted) > 150:
                return extracted[:1800]
    except Exception:
        pass
    return fallback[:800]


def fetch_candidates() -> dict:
    with open("feeds.json", "r", encoding="utf-8") as f:
        config = json.load(f)

    seen = load_seen_urls()
    candidates = {"hot_topics_pool": [], "beats_pool": {}}

    # 1. Bucket B: Unfiltered India & World top stories
    for feed_url in config["bucket_b_unfiltered_hot_topics"]:
        parsed = feedparser.parse(feed_url)
        for entry in parsed.entries[:18]:
            link = entry.get("link", "")
            if not link or link in seen:
                continue
            title = clean_html(entry.get("title", ""))
            summary = clean_html(entry.get("summary", ""))
            candidates["hot_topics_pool"].append({
                "title": title,
                "url": link,
                "source": entry.get("source", {}).get("title", "News"),
                "summary": summary[:500]
            })

    # 2. Bucket A: Your 7 core & lifestyle beats
    for beat_name, urls in config["bucket_a_core_beats"].items():
        beat_items = []
        for feed_url in urls:
            parsed = feedparser.parse(feed_url)
            for entry in parsed.entries[:8]:
                link = entry.get("link", "")
                if not link or link in seen:
                    continue
                title = clean_html(entry.get("title", ""))
                summary = clean_html(entry.get("summary", ""))
                beat_items.append({
                    "title": title,
                    "url": link,
                    "source": entry.get("source", {}).get("title", beat_name),
                    "summary": summary[:500]
                })
        # Deduplicate within the beat by title prefix
        unique_beat = []
        seen_titles = set()
        for item in beat_items:
            key = item["title"][:45].lower()
            if key not in seen_titles:
                seen_titles.add(key)
                unique_beat.append(item)
        candidates["beats_pool"][beat_name] = unique_beat[:10]

    print(f"Fetched {len(candidates['hot_topics_pool'])} unfiltered hot-topic items "
          f"and {sum(len(v) for v in candidates['beats_pool'].values())} beat items.")
    return candidates


if __name__ == "__main__":
    data = fetch_candidates()
    os.makedirs("data", exist_ok=True)
    with open("data/latest_candidates.json", "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)