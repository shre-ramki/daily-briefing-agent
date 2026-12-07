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
from fetcher import fetch_candidates, extract_article_snippet, load_seen_urls, save_seen_urls

load_dotenv()


class StoryItem(BaseModel):
    id: int = Field(description="Sequential story number starting at 1")
    category: str = Field(
        description="One of: Hot Topic, Tech & AI, Finance & Markets, Business & Trends, Chennai & Bengaluru, Fitness & Health, Corporate Style, Books & Music"
    )
    headline: str = Field(description="Clear, factual headline")
    newsletter_summary: str = Field(
        description="4-5 detailed, factual sentences for the written newsletter. Go beyond headline restatement: include specific facts, figures, key entities, background context, and stated next steps or outcomes from the source. Objective current-affairs tone."
    )
    deep_dive_audio_script: str = Field(
        description="170-220 word spoken-word script written like a sharp, warm Indian news podcaster talking to a listener over morning coffee. Explain the concrete details, numbers, and context clearly rather than just repeating the headline. Use natural spoken rhythm, commas for breaths, and everyday Indian-English phrasing without sounding cheesy or scripted. Spell out acronyms and numbers cleanly (e.g. 'rupees', 'percent', 'crore', 'lakh'). No URLs, no markdown, no personal 'why it matters to you' framing."
    )
    source_name: str = Field(description="Publisher or outlet name")
    source_url: str = Field(description="Exact URL from the provided candidate list")
    image_url: Optional[str] = Field(
        default=None,
        description="Direct headline image URL if available from the source or image lookup, otherwise omit",
    )


class DailyEdition(BaseModel):
    date_label: str = Field(description="Formatted date like December 8, 2026")
    edition_tagline: str = Field(description="One-line factual overview of today's top developments")
    master_briefing_script: str = Field(
        description="Complete spoken morning audio briefing covering EVERY SINGLE item in `stories` in sequence—never skip stories or focus only on Hot Topic items. Scale length to roughly 75-95 words per story plus a short opening and closing so each story gets substantive details, key figures, and context, not just a headline mention. Write in a natural, conversational Indian-English cadence with smooth transitions, clean pronunciation of Indian names, cities, and terms, zero URLs or markdown symbols, and objective reporting without 'why it matters to you' filler."
    )
    stories: List[StoryItem]

def generate_daily_edition() -> dict:
    candidates = fetch_candidates()
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    today_str = datetime.now().strftime("%Y-%m-%d")
    pretty_date = datetime.now().strftime("%B %d, %Y")

    prompt = f"""
You are an objective, sharp current-affairs news editor preparing the morning briefing for {pretty_date}.

CRITICAL COVERAGE RULE FOR `master_briefing_script`:
- You MUST include every single story present in `stories`—do not omit any story or spend the briefing only on Hot Topic items.
- Walk through all categories evenly and in sequence so every story gets a clear, concise spoken segment (around 60-75 words per story).
- Keep the tone conversational Indian-English, with no URLs or markdown symbols.

RULES:
1. Select 11 to 13 total stories from the candidate pools below:
   - 3 to 4 MUST be from `hot_topics_pool` (the biggest breaking/trending India & World news right now, especially stories appearing across multiple sources).
   - 2 from Tech & AI.
   - 2 from Finance, Markets & Investing (include market movements + personal finance/investing insights).
   - 2 from Business, Jobs & Customer Trends.
   - 1 to 2 from Chennai & Bengaluru.
   - 1 to 2 high-signal picks across Fitness & Health, Corporate Workwear & Style, and Books & Music.
2. NEVER invent URLs, facts, or numbers. Copy `source_url` verbatim from the candidate item.
3. Tone: Direct, factual, crisp current-affairs reporting. Do NOT include "why this matters to you" filler.
4. master_briefing_script and deep_dive_audio_script will be read aloud by en-IN-NeerjaNeural: write in a warm, natural conversational cadence with commas for pauses, spell out symbols/acronyms/currency cleanly (rupees, crore, lakh, percent), and never use bullet points, asterisks, or URLs.

CANDIDATE POOL:
{json.dumps(candidates, ensure_ascii=False)}
"""

    models_to_try = [
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
    ]

    response = None
    last_error = None

    for model_name in models_to_try:
        for attempt in range(1, 5):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=DailyEdition,
                        temperature=0.2,
                    ),
                )
                break
            except ServerError as exc:
                last_error = exc
                if exc.code == 503 and attempt < 4:
                    wait_seconds = 5 * attempt
                    print(f"{model_name} returned 503; retrying in {wait_seconds}s...")
                    time.sleep(wait_seconds)
                else:
                    print(f"{model_name} unavailable ({exc.code}); trying next model...")
                    break
            except APIError as exc:
                last_error = exc
                if exc.code == 429 and attempt < 4:
                    wait_seconds = 8 * attempt
                    print(f"{model_name} rate-limited (429); sleeping {wait_seconds}s...")
                    time.sleep(wait_seconds)
                elif exc.code in (400, 404):
                    print(f"{model_name} not available ({exc.code}); trying next model...")
                    break
                else:
                    raise
        if response is not None:
            break

    if response is None:
        raise last_error or RuntimeError("All Gemini models failed to respond.")

    edition = json.loads(response.text)
    edition["date_iso"] = today_str

    # Enrich deep-dive scripts by pulling full article context if available
    seen = load_seen_urls()
    for story in edition["stories"]:
        seen.add(story["source_url"])
        full_text = extract_article_snippet(story["source_url"], story["newsletter_summary"])
        if len(full_text) > 300:
            story["article_excerpt"] = full_text[:700] + "..."
        else:
            story["article_excerpt"] = story["newsletter_summary"]

    save_seen_urls(seen)

    os.makedirs("data/editions", exist_ok=True)
    with open(f"data/editions/{today_str}.json", "w", encoding="utf-8") as f:
        json.dump(edition, f, indent=2, ensure_ascii=False)

    return edition


if __name__ == "__main__":
    ed = generate_daily_edition()
    print(f"Generated edition with {len(ed['stories'])} stories.")