import json
import os
import time
from datetime import datetime
from typing import List, Optional
from dotenv import load_dotenv
from google import genai
from google.genai import types
from google.genai.errors import APIError, ServerError
from pydantic import BaseModel, Field
from fetcher import fetch_candidates, load_seen_urls, save_seen_urls

load_dotenv()


class StoryItem(BaseModel):
    id: int = Field(description="Sequential story number across the day starting at 1")
    slot: str = Field(default="Morning", description="Run slot such as Morning, Midday, or Evening")
    category: str = Field(
        description="Topic or beat name (e.g., Hot Topic, Tech & AI, Finance & Markets, Business & Trends, Chennai & Bengaluru, World, India, Sports, Fitness & Health, Corporate Style, Books & Music)"
    )
    headline: str = Field(description="Clear, factual headline")
    newsletter_summary: str = Field(
        description="Short 1-2 sentence factual summary (roughly 25-35 words). State the core development, key entities, and any key number or outcome concisely so readers can scan quickly."
    )
    deep_dive_audio_script: str = Field(
        default="",
        description="Short 60-90 word spoken summary in natural conversational Indian-English for audio playback. Spell out numbers/currency/percent cleanly; no URLs or markdown.",
    )
    source_name: str = Field(description="Publisher or outlet name")
    source_url: str = Field(description="Exact URL from the provided candidate list")
    image_url: Optional[str] = Field(
        default=None,
        description="Direct headline image URL if available from the source, otherwise omit",
    )


class DailyEditionBatch(BaseModel):
    date_label: str = Field(description="Formatted date like December 8, 2026")
    edition_tagline: str = Field(description="One-line factual overview of the latest stories")
    master_briefing_script: str = Field(
        description="Concise spoken audio digest covering the key new stories in this run in natural conversational Indian-English. No URLs or markdown symbols."
    )
    stories: List[StoryItem]


def _detect_slot() -> str:
    explicit = os.environ.get("EDITION_SLOT", "").strip()
    if explicit:
        return explicit.capitalize()
    hour = datetime.now().hour
    if hour < 12:
        return "Morning"
    if hour < 17:
        return "Midday"
    return "Evening"


def _normalize_url(url: str) -> str:
    return (url or "").strip().split("?")[0].rstrip("/").lower()


def _call_gemini_with_fallback(prompt: str, schema) -> DailyEditionBatch:
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    models_to_try = [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
    ]

    last_error = None
    for model_name in models_to_try:
        for attempt in range(1, 5):
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=schema,
                        temperature=0.3,
                    ),
                )
                if resp.text:
                    return schema.model_validate_json(resp.text)
            except (ServerError, APIError) as exc:
                last_error = exc
                if getattr(exc, "code", None) == 503 or "503" in str(exc):
                    time.sleep(5 * attempt)
                    continue
                break
            except Exception as exc:
                last_error = exc
                time.sleep(2 * attempt)

    raise last_error or RuntimeError("All Gemini models failed to respond.")


def _load_day_store(date_iso: str) -> dict:
    path = f"data/editions/{date_iso}.json"
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {
        "date_iso": date_iso,
        "date_label": datetime.now().strftime("%B %d, %Y"),
        "edition_tagline": "",
        "master_briefing_script": "",
        "stories": [],
    }


def _save_day_store(date_iso: str, data: dict) -> None:
    os.makedirs("data/editions", exist_ok=True)
    with open(f"data/editions/{date_iso}.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def generate_daily_edition() -> dict:
    today_str = datetime.now().strftime("%Y-%m-%d")
    pretty_date = datetime.now().strftime("%B %d, %Y")
    slot = _detect_slot()

    day_store = _load_day_store(today_str)
    existing_stories = day_store.get("stories", [])

    seen_urls = set()
    try:
        seen_urls.update(_normalize_url(u) for u in load_seen_urls() if u)
    except Exception:
        pass

    for s in existing_stories:
        norm = _normalize_url(s.get("source_url") or s.get("url") or s.get("link") or "")
        if norm:
            seen_urls.add(norm)

    seen_titles = {
        " ".join(str(s.get("headline") or s.get("title") or "").lower().split())
        for s in existing_stories
        if (s.get("headline") or s.get("title"))
    }

    candidates = fetch_candidates()
    fresh_candidates = []

    def _add_candidate(item: dict, pool_name: str) -> None:
        if not isinstance(item, dict):
            return
        raw_url = item.get("source_url") or item.get("url") or item.get("link") or ""
        raw_title = item.get("headline") or item.get("title") or ""
        norm_url = _normalize_url(raw_url)
        title_key = " ".join(str(raw_title).lower().split())

        if norm_url and norm_url in seen_urls:
            return
        if title_key and title_key in seen_titles:
            return

        enriched = dict(item)
        enriched.setdefault("_pool", pool_name)
        if raw_url and not enriched.get("source_url"):
            enriched["source_url"] = raw_url
        if raw_title and not enriched.get("headline"):
            enriched["headline"] = raw_title

        fresh_candidates.append(enriched)
        if norm_url:
            seen_urls.add(norm_url)
        if title_key:
            seen_titles.add(title_key)

    if isinstance(candidates, dict):
        for pool_name, items in candidates.items():
            if isinstance(items, list):
                for item in items:
                    _add_candidate(item, str(pool_name))
    elif isinstance(candidates, list):
        for item in candidates:
            pool_name = str(item.get("category") or item.get("topic") or "General") if isinstance(item, dict) else "General"
            _add_candidate(item, pool_name)

    print(
        f"[{today_str} | {slot}] Existing stories: {len(existing_stories)} | "
        f"New non-duplicate candidates: {len(fresh_candidates)}"
    )

    if not fresh_candidates:
        day_store["date_iso"] = today_str
        day_store["date_label"] = pretty_date
        day_store["current_slot"] = slot
        day_store["new_stories_count"] = 0
        if not day_store.get("edition_tagline"):
            day_store["edition_tagline"] = f"{slot} check complete — no new stories since the previous update."
        _save_day_store(today_str, day_store)
        return day_store

    batch_size = 35
    all_new_stories: List[StoryItem] = []
    first_tagline = ""
    first_master_script = ""

    for i in range(0, len(fresh_candidates), batch_size):
        chunk = fresh_candidates[i : i + batch_size]
        prompt = f"""
You are a sharp, objective current-affairs news editor building an all-day news page for {pretty_date} ({slot} edition).

RULES:
1. Include ALL valid candidate stories in this batch across ALL topics—do NOT restrict topics or drop stories arbitrarily.
2. Assign a clear `category` for each story (preserve beats/topics from the item or use clean topic labels like Hot Topic, Tech & AI, Finance & Markets, Business & Trends, Chennai & Bengaluru, India, World, Sports, Fitness & Health, Corporate Style, Books & Music).
3. Keep `newsletter_summary` SHORT: 1 to 2 factual sentences (around 25-35 words). No "why this matters to you" filler.
4. Copy `source_url` verbatim from the candidate item; never invent URLs, facts, or numbers.
5. Set `slot` to "{slot}".
6. For `master_briefing_script` and `deep_dive_audio_script`, write natural spoken Indian-English without URLs or markdown symbols, spelling out numbers/currency/percent cleanly.

CANDIDATE BATCH:
{json.dumps(chunk, ensure_ascii=False)}
"""
        parsed = _call_gemini_with_fallback(prompt, DailyEditionBatch)
        if not first_tagline and parsed.edition_tagline:
            first_tagline = parsed.edition_tagline
        if not first_master_script and parsed.master_briefing_script:
            first_master_script = parsed.master_briefing_script
        all_new_stories.extend(parsed.stories)

    next_id = max([int(s.get("id", 0)) for s in existing_stories], default=0) + 1
    new_story_dicts = []
    for item in all_new_stories:
        d = item.model_dump()
        d["id"] = next_id
        d["slot"] = slot
        next_id += 1
        new_story_dicts.append(d)

    merged_stories = existing_stories + new_story_dicts
    day_store["date_iso"] = today_str
    day_store["date_label"] = pretty_date
    day_store["current_slot"] = slot
    day_store["new_stories_count"] = len(new_story_dicts)
    day_store["edition_tagline"] = first_tagline or day_store.get(
        "edition_tagline", f"{pretty_date} All-Day News Desk"
    )
    if first_master_script:
        day_store["master_briefing_script"] = first_master_script
    day_store["stories"] = merged_stories

    _save_day_store(today_str, day_store)
    try:
        save_seen_urls(list(seen_urls))
    except Exception:
        pass

    return day_store