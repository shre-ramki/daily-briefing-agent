import asyncio
import html
import json
import os
import edge_tts
import requests
from dotenv import load_dotenv
from brain import generate_daily_edition

load_dotenv()

VOICE = "en-IN-NeerjaNeural"
MAX_STORY_AUDIO = int(os.environ.get("MAX_STORY_AUDIO", "200"))
TTS_ALL_STORIES = os.environ.get("TTS_ALL_STORIES", "false").lower() == "true"


async def synthesize_mp3(text: str, output_path: str, retries: int = 3) -> None:
    if not text.strip():
        return
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    last_err = None

    for attempt in range(1, retries + 1):
        try:
            communicate = edge_tts.Communicate(text, VOICE, rate="-4%", pitch="+0Hz")
            await communicate.save(output_path)
            return
        except Exception as exc:
            last_err = exc
            await asyncio.sleep(1.5 * attempt)

    try:
        from gtts import gTTS
        await asyncio.to_thread(lambda: gTTS(text=text, lang="en", tld="co.in").save(output_path))
        return
    except Exception:
        raise last_err


async def generate_all_audio(edition: dict) -> str:
    date_iso = edition["date_iso"]
    audio_dir = f"docs/audio/{date_iso}"
    master_path = f"{audio_dir}/master.mp3"

    if edition.get("master_briefing_script"):
        await synthesize_mp3(edition["master_briefing_script"], master_path)

    stories = edition.get("stories", [])
    stories_to_voice = stories if TTS_ALL_STORIES else stories[:MAX_STORY_AUDIO]

    for story in stories_to_voice:
        script = str(story.get("deep_dive_audio_script") or story.get("newsletter_summary") or "").strip()
        if not script:
            continue
        story_path = f"{audio_dir}/story_{story['id']}.mp3"
        if not os.path.exists(story_path):
            await synthesize_mp3(script, story_path)

    return master_path if os.path.exists(master_path) else ""


CATEGORY_FALLBACK_IMAGES = {
    "hot topic": "https://images.unsplash.com/photo-1504711434969-e33886168f5c?auto=format&fit=crop&w=900&q=70",
    "tech & ai": "https://images.unsplash.com/photo-1558494949-ef010cbdcc31?auto=format&fit=crop&w=900&q=70",
    "finance & markets": "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?auto=format&fit=crop&w=900&q=70",
    "business & trends": "https://images.unsplash.com/photo-1552664730-d307ca884978?auto=format&fit=crop&w=900&q=70",
    "chennai & bengaluru": "https://images.unsplash.com/photo-1474487548417-781cb71495f3?auto=format&fit=crop&w=900&q=70",
    "fitness & health": "https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=900&q=70",
    "corporate style": "https://images.unsplash.com/photo-1507679799987-c73779587ccf?auto=format&fit=crop&w=900&q=70",
    "books & music": "https://images.unsplash.com/photo-1507842217343-583bb7270b66?auto=format&fit=crop&w=900&q=70",
}
DEFAULT_NEWS_IMAGE = "https://images.unsplash.com/photo-1504711434969-e33886168f5c?auto=format&fit=crop&w=900&q=70"


def _resolve_story_image(story: dict) -> tuple[str, str]:
    category_key = str(story.get("category", "")).strip().lower()
    fallback = CATEGORY_FALLBACK_IMAGES.get(category_key, DEFAULT_NEWS_IMAGE)
    raw_img = str(story.get("image_url") or "").strip()
    primary = raw_img if raw_img.startswith(("https://", "http://")) else fallback
    return primary, fallback


def render_newsletter_html(edition: dict, archive_dates: list) -> str:
    date_iso = str(edition["date_iso"])
    date_label = html.escape(str(edition.get("date_label", date_iso)))
    edition_tagline = html.escape(str(edition.get("edition_tagline", "")))
    master_script = html.escape(str(edition.get("master_briefing_script", "")))
    stories = edition.get("stories", [])
    stories_json = json.dumps(stories, ensure_ascii=False)

    archive_options = "\n".join(
        f'<option value="{html.escape(str(d))}.html" {"selected" if str(d) == date_iso else ""}>{html.escape(str(d))}</option>'
        for d in sorted(archive_dates, reverse=True)
    )

    if stories:
        wire_items = [f"<span>{html.escape(str(s.get('headline', '')))}</span>" for s in stories[:30]]
        separator = "<span>•</span>"
        single_loop = f" {separator} ".join(wire_items)
        wire_html = f"{single_loop} {separator} {single_loop}"
    else:
        wire_html = f"<span>All-day news desk ready for {date_label}</span><span>•</span><span>All-day news desk ready for {date_label}</span>"

    cards_html = []
    for s in stories:
        category_raw = str(s.get("category", "General"))
        slot_raw = str(s.get("slot", "Morning"))
        is_hot = category_raw.strip().lower() == "hot topic"
        story_id = s["id"]
        headline_raw = str(s.get("headline", ""))
        summary_raw = str(s.get("newsletter_summary", ""))
        script_raw = str(s.get("deep_dive_audio_script", ""))
        source_name_raw = str(s.get("source_name", ""))
        source_url_raw = str(s.get("source_url", "#"))

        audio_file_path = f"docs/audio/{date_iso}/story_{story_id}.mp3"
        has_audio = os.path.exists(audio_file_path)
        audio_src = f"audio/{date_iso}/story_{story_id}.mp3"
        story_title = f"Story #{story_id}: {headline_raw}"
        img_src, img_fallback = _resolve_story_image(s)

        listen_btn_html = (
            f'<button type="button" class="btn-listen" data-audio-src="{html.escape(audio_src, quote=True)}" data-audio-title="{html.escape(story_title, quote=True)}" onclick="playStoryFromBtn(this)">▶ Listen</button>'
            if has_audio
            else ""
        )
        script_btn_html = (
            f'<button type="button" class="btn-script" onclick="toggleScript(\'script-{story_id}\')">Script</button>'
            if script_raw.strip()
            else ""
        )

        cards_html.append(f"""
        <article class="story-card" id="story-{story_id}" data-category="{html.escape(category_raw)}" data-slot="{html.escape(slot_raw)}" data-story-id="{story_id}">
          <div>
            <div class="thumb-wrap">
              <img src="{html.escape(img_src, quote=True)}" alt="{html.escape(headline_raw, quote=True)}" loading="lazy" onerror="this.onerror=null;this.src='{html.escape(img_fallback, quote=True)}';" />
              <span class="cat-badge {'hot' if is_hot else ''}">#{story_id} · {html.escape(category_raw)}</span>
              <span class="slot-badge">{html.escape(slot_raw)}</span>
            </div>
            <div class="card-body">
              <div class="source-line">{html.escape(source_name_raw)}</div>
              <h2>{html.escape(headline_raw)}</h2>
              <p>{html.escape(summary_raw)}</p>
            </div>
          </div>
          <div>
            <div class="card-footer">
              {listen_btn_html}
              {script_btn_html}
              <a class="btn-source" href="{html.escape(source_url_raw, quote=True)}" target="_blank" rel="noopener noreferrer">Source ↗</a>
            </div>
            <div class="script-box" id="script-{story_id}" hidden>{html.escape(script_raw)}</div>
          </div>
        </article>
        """)

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="newsroom">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>All-Day News Desk · {date_label}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Newsreader:ital,opsz,wght@0,6..72,600;0,6..72,800;1,6..72,500&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet">
  <style>
    :root, [data-theme="newsroom"] {{
      --bg-base: #090c14;
      --scrim: rgba(9, 12, 20, 0.85);
      --glow-1: rgba(239, 68, 68, 0.24);
      --glow-2: rgba(56, 189, 248, 0.22);
      --glow-3: rgba(245, 158, 11, 0.16);
      --surface: rgba(17, 23, 38, 0.84);
      --surface-strong: rgba(24, 32, 52, 0.95);
      --border: rgba(255, 255, 255, 0.14);
      --text: #f8fafc;
      --muted: #cbd5e1;
      --accent: #ef4444;
      --accent-2: #38bdf8;
      --gold: #f59e0b;
      --grid-line: rgba(255, 255, 255, 0.045);
    }}

    [data-theme="broadsheet"] {{
      --bg-base: #f4efe6;
      --scrim: rgba(244, 239, 230, 0.88);
      --glow-1: rgba(185, 28, 28, 0.12);
      --glow-2: rgba(3, 105, 161, 0.12);
      --glow-3: rgba(180, 83, 9, 0.12);
      --surface: rgba(255, 252, 247, 0.9);
      --surface-strong: #fffdf9;
      --border: rgba(28, 25, 23, 0.16);
      --text: #18181b;
      --muted: #52525b;
      --accent: #dc2626;
      --accent-2: #0284c7;
      --gold: #d97706;
      --grid-line: rgba(24, 24, 27, 0.06);
    }}

    * {{ box-sizing: border-box; margin: 0; padding: 0; }}

    body {{
      font-family: 'Plus Jakarta Sans', system-ui, sans-serif;
      background: var(--bg-base);
      color: var(--text);
      min-height: 100vh;
      overflow-x: hidden;
      padding: 20px 16px 135px;
      transition: background 0.35s ease, color 0.3s ease;
    }}

    .news-bg {{
      position: fixed;
      inset: 0;
      z-index: -3;
      background-image:
        linear-gradient(var(--scrim), var(--scrim)),
        repeating-linear-gradient(90deg, transparent 0, transparent 218px, var(--grid-line) 218px, var(--grid-line) 220px),
        repeating-linear-gradient(0deg, transparent 0, transparent 62px, var(--grid-line) 62px, var(--grid-line) 63px),
        url("{DEFAULT_NEWS_IMAGE}");
      background-size: cover, auto, auto, cover;
      background-position: center, top left, top left, center;
      background-attachment: fixed;
    }}

    .glow-layer {{
      position: fixed;
      inset: 0;
      z-index: -2;
      pointer-events: none;
      background:
        radial-gradient(650px at 15% 15%, var(--glow-1), transparent 55%),
        radial-gradient(750px at 85% 20%, var(--glow-2), transparent 55%),
        radial-gradient(700px at 50% 85%, var(--glow-3), transparent 60%);
      animation: pulseGlow 12s ease-in-out infinite alternate;
    }}

    @keyframes pulseGlow {{
      0% {{ transform: scale(1); opacity: 0.85; }}
      100% {{ transform: scale(1.06); opacity: 1; }}
    }}

    @keyframes cardRise {{
      from {{ opacity: 0; transform: translateY(18px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}

    .progress-bar {{
      position: fixed;
      top: 0; left: 0;
      height: 3px;
      width: 0%;
      background: linear-gradient(90deg, var(--accent), var(--gold), var(--accent-2));
      z-index: 100;
    }}

    .container {{
      max-width: 1060px;
      margin: 0 auto;
    }}

    .wire-bar {{
      display: flex;
      align-items: center;
      gap: 12px;
      background: var(--surface-strong);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 8px 14px;
      margin-bottom: 16px;
      font-size: 0.82rem;
    }}

    .wire-tag {{
      position: relative;
      z-index: 2;
      flex-shrink: 0;
      background: var(--accent);
      color: #fff;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      padding: 4px 10px;
      border-radius: 6px;
      white-space: nowrap;
      box-shadow: 4px 0 12px var(--surface-strong);
    }}

    .wire-track {{
      flex: 1;
      min-width: 0;
      overflow: hidden;
      mask-image: linear-gradient(90deg, transparent, #000 14px, #000 calc(100% - 18px), transparent);
      -webkit-mask-image: linear-gradient(90deg, transparent, #000 14px, #000 calc(100% - 18px), transparent);
    }}

    .wire-scroll {{
      display: inline-flex;
      align-items: center;
      gap: 24px;
      white-space: nowrap;
      width: max-content;
      animation: tickerMove 70s linear infinite;
      color: var(--muted);
      font-weight: 600;
    }}

    .wire-bar:hover .wire-scroll {{
      animation-play-state: paused;
    }}

    @keyframes tickerMove {{
      0% {{ transform: translateX(0); }}
      100% {{ transform: translateX(-50%); }}
    }}

    .masthead {{
      background: var(--surface);
      backdrop-filter: blur(18px);
      border: 1px solid var(--border);
      border-radius: 24px;
      padding: 24px;
      margin-bottom: 18px;
      animation: cardRise 0.5s ease both;
    }}

    .masthead-top {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 12px;
    }}

    .edition-kicker {{
      font-size: 0.78rem;
      font-weight: 800;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--accent-2);
    }}

    .masthead-right {{
      display: flex;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
    }}

    select {{
      background: var(--surface-strong);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 6px 11px;
      border-radius: 999px;
      font-family: inherit;
      font-size: 0.8rem;
      font-weight: 700;
      cursor: pointer;
    }}

    .theme-group {{
      display: flex;
      gap: 6px;
      background: rgba(128, 128, 128, 0.14);
      padding: 4px;
      border-radius: 999px;
    }}

    .theme-btn {{
      border: none;
      background: transparent;
      color: var(--muted);
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      cursor: pointer;
    }}

    .theme-btn.active {{
      background: var(--accent);
      color: #fff;
    }}

    h1 {{
      font-family: 'Newsreader', Georgia, serif;
      font-size: clamp(1.9rem, 4.5vw, 2.9rem);
      font-weight: 800;
      line-height: 1.06;
      letter-spacing: -0.02em;
      margin-bottom: 8px;
    }}

    .tagline {{
      color: var(--muted);
      font-size: 0.95rem;
      margin-bottom: 16px;
    }}

    .audio-strip {{
      background: var(--surface-strong);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 14px 16px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}

    .audio-strip-top {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }}

    audio {{
      width: 100%;
      border-radius: 10px;
    }}

    .btn-ghost {{
      background: transparent;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 7px 13px;
      font-size: 0.82rem;
      font-weight: 700;
      cursor: pointer;
      text-decoration: none;
    }}

    .nav-panel {{
      position: sticky;
      top: 10px;
      z-index: 50;
      background: var(--surface-strong);
      backdrop-filter: blur(18px);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 12px 14px;
      margin-bottom: 20px;
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}

    .controls-top {{
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
    }}

    .slot-tabs {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
    }}

    .slot-btn {{
      border: 1px solid var(--border);
      background: transparent;
      color: var(--muted);
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 0.78rem;
      font-weight: 700;
      cursor: pointer;
    }}

    .slot-btn.active {{
      background: var(--accent-2);
      color: #06101d;
      border-color: transparent;
    }}

    .chips {{
      display: flex;
      flex-wrap: wrap;
      gap: 7px;
    }}

    .chip {{
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--muted);
      padding: 6px 13px;
      border-radius: 999px;
      font-size: 0.8rem;
      font-weight: 700;
      cursor: pointer;
      transition: all 0.2s ease;
    }}

    .chip.active {{
      background: var(--accent);
      color: #fff;
      border-color: transparent;
    }}

    .search-row {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
    }}

    .search-input {{
      background: var(--surface);
      border: 1px solid var(--border);
      color: var(--text);
      border-radius: 12px;
      padding: 8px 14px;
      font-size: 0.88rem;
      min-width: 240px;
      flex: 1;
      outline: none;
    }}

    .count-badge {{
      font-size: 0.8rem;
      font-weight: 700;
      color: var(--muted);
    }}

    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
      gap: 18px;
    }}

    .story-card {{
      background: var(--surface);
      backdrop-filter: blur(16px);
      border: 1px solid var(--border);
      border-radius: 20px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      transition: transform 0.24s ease, border-color 0.24s ease, box-shadow 0.24s ease;
      animation: cardRise 0.45s ease both;
    }}

    .story-card:hover {{
      transform: translateY(-4px);
      border-color: var(--accent-2);
      box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
    }}

    .story-card.playing {{
      border-color: var(--gold);
      box-shadow: 0 0 0 2px var(--gold);
    }}

    .thumb-wrap {{
      position: relative;
      height: 152px;
      overflow: hidden;
      background: rgba(15, 23, 42, 0.6);
    }}

    .thumb-wrap img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      display: block;
      transition: transform 0.4s ease;
    }}

    .story-card:hover .thumb-wrap img {{
      transform: scale(1.04);
    }}

    .cat-badge {{
      position: absolute;
      top: 10px;
      left: 10px;
      background: rgba(9, 12, 20, 0.84);
      color: #fff;
      font-size: 0.7rem;
      font-weight: 800;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      padding: 4px 9px;
      border-radius: 999px;
      border: 1px solid rgba(255, 255, 255, 0.2);
    }}

    .cat-badge.hot {{
      background: rgba(220, 38, 38, 0.92);
      border-color: transparent;
    }}

    .slot-badge {{
      position: absolute;
      top: 10px;
      right: 10px;
      background: rgba(9, 12, 20, 0.78);
      color: var(--accent-2);
      font-size: 0.68rem;
      font-weight: 800;
      text-transform: uppercase;
      padding: 3px 8px;
      border-radius: 999px;
      border: 1px solid rgba(255, 255, 255, 0.16);
    }}

    .card-body {{
      padding: 16px;
      display: flex;
      flex-direction: column;
      gap: 7px;
    }}

    .source-line {{
      font-size: 0.76rem;
      font-weight: 700;
      color: var(--accent-2);
    }}

    .story-card h2 {{
      font-family: 'Newsreader', Georgia, serif;
      font-size: 1.18rem;
      line-height: 1.26;
    }}

    .story-card p {{
      font-size: 0.88rem;
      color: var(--muted);
      line-height: 1.5;
    }}

    .card-footer {{
      padding: 0 16px 16px;
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      align-items: center;
    }}

    .btn-listen {{
      flex: 1;
      background: var(--accent-2);
      color: #06101d;
      border: none;
      border-radius: 10px;
      padding: 8px 11px;
      font-size: 0.82rem;
      font-weight: 800;
      cursor: pointer;
    }}

    .btn-script {{
      background: rgba(128, 128, 128, 0.16);
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 8px 11px;
      font-size: 0.8rem;
      font-weight: 700;
      cursor: pointer;
    }}

    .btn-source {{
      background: transparent;
      color: var(--accent-2);
      border: 1px solid rgba(56, 189, 248, 0.4);
      border-radius: 10px;
      padding: 7px 11px;
      font-size: 0.8rem;
      font-weight: 700;
      text-decoration: none;
    }}

    .script-box {{
      margin: 0 16px 14px;
      padding: 11px;
      border-radius: 12px;
      background: rgba(0, 0, 0, 0.25);
      border-left: 3px solid var(--gold);
      font-size: 0.84rem;
      line-height: 1.5;
    }}

    .dock {{
      position: fixed;
      bottom: 14px;
      left: 50%;
      transform: translateX(-50%);
      width: min(94%, 840px);
      background: var(--surface-strong);
      backdrop-filter: blur(20px);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 12px 16px;
      display: none;
      flex-direction: column;
      gap: 8px;
      z-index: 90;
      box-shadow: 0 18px 45px rgba(0, 0, 0, 0.45);
    }}

    .dock-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
    }}

    .dock-label {{
      font-size: 0.86rem;
      font-weight: 700;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }}
  </style>
</head>
<body>
  <div class="progress-bar" id="progressBar"></div>
  <div class="news-bg"></div>
  <div class="glow-layer"></div>

  <div class="container">
    <div class="wire-bar" aria-label="Headlines wire">
      <span class="wire-tag">All-Day Wire</span>
      <div class="wire-track">
        <div class="wire-scroll">
          {wire_html}
        </div>
      </div>
    </div>

    <header class="masthead">
      <div class="masthead-top">
        <span class="edition-kicker">{date_label} · {html.escape(str(edition.get("current_slot", "All-Day")))} Desk · {len(stories)} Stories</span>
        <div class="masthead-right">
          <select id="archive-select" onchange="if(this.value) window.location.href=this.value" aria-label="Edition archive">
            {archive_options}
          </select>
          <div class="theme-group">
            <button type="button" class="theme-btn active" onclick="setTheme('newsroom', this)">Midnight Desk</button>
            <button type="button" class="theme-btn" onclick="setTheme('broadsheet', this)">Broadsheet</button>
          </div>
        </div>
      </div>
      <h1>All-Day News Desk</h1>
      <p class="tagline">{edition_tagline}</p>

      <div class="audio-strip">
        <div class="audio-strip-top">
          <div>
            <strong style="font-size:0.95rem;">🎧 Latest Slot Audio Digest · Neerja (en-IN)</strong>
            <div style="font-size:0.8rem; color:var(--muted);">Spoken summary of the latest update</div>
          </div>
          <button type="button" class="btn-ghost" onclick="toggleScript('master-script')">Read Digest Script</button>
        </div>
        <audio id="master-audio" controls preload="none" src="audio/{html.escape(date_iso, quote=True)}/master.mp3"></audio>
        <div class="script-box" id="master-script" style="margin:4px 0 0;" hidden>{master_script}</div>
      </div>
    </header>

    <section class="nav-panel" aria-label="Topic and time-slot navigation">
      <div class="controls-top">
        <div class="chips" id="chips"></div>
        <div class="slot-tabs" id="slotTabs"></div>
      </div>
      <div class="search-row">
        <input type="search" class="search-input" id="searchInput" placeholder="Filter across all headlines, topics, or summaries..." />
        <span class="count-badge" id="countBadge">Showing {len(stories)} of {len(stories)} stories</span>
      </div>
    </section>

    <main class="grid" id="grid">
      {"".join(cards_html)}
    </main>
  </div>

  <div class="dock" id="dock">
    <div class="dock-top">
      <div class="dock-label" id="dockLabel">Playing story...</div>
      <button type="button" class="btn-ghost" onclick="closeDock()">Close ✕</button>
    </div>
    <audio id="story-audio" controls></audio>
  </div>

  <script>
    const storiesData = {stories_json};
    let activeCat = "All";
    let activeSlot = "All";
    let query = "";

    function setTheme(theme, btn) {{
      document.documentElement.setAttribute("data-theme", theme);
      document.querySelectorAll(".theme-btn").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
    }}

    // Category filter chips with counts
    const catCounts = {{}};
    storiesData.forEach(s => {{
      const c = (s.category || "General").trim();
      catCounts[c] = (catCounts[c] || 0) + 1;
    }});
    const categories = ["All", ...Object.keys(catCounts)];
    const chipsWrap = document.getElementById("chips");
    categories.forEach(c => {{
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "chip" + (c === activeCat ? " active" : "");
      btn.dataset.cat = c;
      btn.textContent = c === "All" ? `All Topics (${{storiesData.length}})` : `${{c}} (${{catCounts[c]}})`;
      btn.addEventListener("click", () => {{
        activeCat = c;
        document.querySelectorAll(".chip").forEach(el => el.classList.toggle("active", el.dataset.cat === c));
        applyFilters();
      }});
      chipsWrap.appendChild(btn);
    }});

    // Slot filter tabs
    const slots = ["All", ...new Set(storiesData.map(s => (s.slot || "Morning").trim()))];
    const slotTabs = document.getElementById("slotTabs");
    slots.forEach(sl => {{
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "slot-btn" + (sl === activeSlot ? " active" : "");
      btn.dataset.slot = sl;
      btn.textContent = sl === "All" ? "All Day" : sl;
      btn.addEventListener("click", () => {{
        activeSlot = sl;
        document.querySelectorAll(".slot-btn").forEach(el => el.classList.toggle("active", el.dataset.slot === sl));
        applyFilters();
      }});
      slotTabs.appendChild(btn);
    }});

    document.getElementById("searchInput").addEventListener("input", (e) => {{
      query = e.target.value.trim().toLowerCase();
      applyFilters();
    }});

    function applyFilters() {{
      let visible = 0;
      const total = document.querySelectorAll("#grid .story-card").length;
      document.querySelectorAll("#grid .story-card").forEach(card => {{
        const cat = card.getAttribute("data-category") || "";
        const slot = card.getAttribute("data-slot") || "";
        const text = card.textContent.toLowerCase();
        const matchesCat = activeCat === "All" || cat === activeCat;
        const matchesSlot = activeSlot === "All" || slot === activeSlot;
        const matchesQuery = !query || text.includes(query);
        const show = matchesCat && matchesSlot && matchesQuery;
        card.style.display = show ? "" : "none";
        if (show) visible++;
      }});
      document.getElementById("countBadge").textContent = `Showing ${{visible}} of ${{total}} stories`;
    }}

    function clearPlaying() {{
      document.querySelectorAll("#grid .story-card").forEach(c => c.classList.remove("playing"));
    }}

    const storyAudioEl = document.getElementById("story-audio");
    const masterAudioEl = document.getElementById("master-audio");
    const dockEl = document.getElementById("dock");

    function playStoryFromBtn(btn) {{
      const src = btn.getAttribute("data-audio-src");
      const title = btn.getAttribute("data-audio-title");
      const card = btn.closest(".story-card");

      if (masterAudioEl && !masterAudioEl.paused) {{
        masterAudioEl.pause();
      }}

      clearPlaying();
      if (card) card.classList.add("playing");

      document.getElementById("dockLabel").textContent = "Now Playing · " + title;
      dockEl.style.display = "flex";
      storyAudioEl.src = src;
      storyAudioEl.play();
    }}

    function closeDock() {{
      storyAudioEl.pause();
      dockEl.style.display = "none";
      clearPlaying();
    }}

    storyAudioEl.addEventListener("ended", clearPlaying);
    masterAudioEl.addEventListener("play", () => {{
      if (!storyAudioEl.paused) storyAudioEl.pause();
      clearPlaying();
    }});

    function toggleScript(id) {{
      const el = document.getElementById(id);
      if (el) el.hidden = !el.hidden;
    }}

    window.addEventListener("scroll", () => {{
      const max = document.documentElement.scrollHeight - window.innerHeight;
      document.getElementById("progressBar").style.width = (max > 0 ? (window.scrollY / max) * 100 : 0) + "%";
    }}, {{ passive: true }});
  </script>
</body>
</html>"""


def publish_web_app(edition: dict) -> None:
    os.makedirs("docs", exist_ok=True)
    date_iso = edition["date_iso"]

    existing = [
        f.replace(".html", "")
        for f in os.listdir("docs")
        if f.endswith(".html") and f != "index.html"
    ]
    if date_iso not in existing:
        existing.append(date_iso)

    page_html = render_newsletter_html(edition, existing)

    with open("docs/index.html", "w", encoding="utf-8") as f:
        f.write(page_html)
    with open(f"docs/{date_iso}.html", "w", encoding="utf-8") as f:
        f.write(page_html)


def send_discord_notification(edition: dict, master_mp3_path: str) -> None:
    webhook_url = os.environ["DISCORD_WEBHOOK_URL"]
    base_url = os.environ.get("PAGES_BASE_URL", "").rstrip("/")
    newsletter_url = f"{base_url}/{edition['date_iso']}.html" if base_url else ""
    slot = edition.get("current_slot", "Update")
    new_count = edition.get("new_stories_count", len(edition.get("stories", [])))

    header_link = f"[Open All-Day News Page]({newsletter_url})" if newsletter_url else "Open your GitHub Pages news page"
    header = (
        f"📰 **All-Day News Desk ({slot}) — {edition['date_label']}** *({new_count} new stories)*\n"
        f"*{edition['edition_tagline']}*\n\n"
        f"🌐 **Full Page:** {header_link}\n\n"
    )

    lines = []
    # Filter to just the newly added stories from this run (or take the newest ones)
    new_count = edition.get("new_stories_count", 0)
    latest_stories = edition.get("stories", [])[-new_count:] if new_count > 0 else edition.get("stories", [])[-10:]

    for idx, s in enumerate(latest_stories, start=1):
        headline = str(s.get("headline", "")).replace("[", "\\[").replace("]", "\\]")
        source_name = str(s.get("source_name", "Source")).strip()
        source_url = str(s.get("source_url", "")).strip()

        if source_url.startswith(("https://", "http://")):
            link_part = f"[{headline}]({source_url}) *({source_name})*"
        else:
            link_part = f"**{headline}** *({source_name})*"

        line = f"**{idx}.** `[{s['category']}]` {link_part}"
        more_note = (
            f"\n*...more stories on the [full news page]({newsletter_url})*"
            if newsletter_url
            else "\n*...more stories on the full news page*"
        )
        if len(header) + len("\n".join(lines)) + len(line) + len(more_note) + 10 > 1950:
            lines.append(more_note)
            break
        lines.append(line)

    content = header + "\n".join(lines)

    payload = {"content": content, "flags": 4}
    if master_mp3_path and os.path.exists(master_mp3_path):
        with open(master_mp3_path, "rb") as audio_file:
            resp = requests.post(
                webhook_url,
                data={"payload_json": json.dumps(payload)},
                files={"file": (f"briefing-{edition['date_iso']}-{slot.lower()}.mp3", audio_file, "audio/mpeg")},
                timeout=30,
            )
    else:
        resp = requests.post(webhook_url, json=payload, timeout=30)

    resp.raise_for_status()
    print("Sent news update to Discord successfully.")


def main():
    edition = generate_daily_edition()
    master_mp3 = asyncio.run(generate_all_audio(edition))
    publish_web_app(edition)
    send_discord_notification(edition, master_mp3)


if __name__ == "__main__":
    main()