import asyncio
import html
import json
import os
import edge_tts
import requests
from dotenv import load_dotenv
from brain import generate_daily_edition

load_dotenv()

VOICE = "en-IN-NeerjaNeural"  # Natural Indian English neural voice (or "en-US-AvaNeural")


async def synthesize_mp3(text: str, output_path: str, retries: int = 3) -> None:
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    last_err = None

    for attempt in range(1, retries + 1):
        try:
            communicate = edge_tts.Communicate(text, VOICE, rate="+4%")
            await communicate.save(output_path)
            return
        except Exception as exc:
            last_err = exc
            await asyncio.sleep(1.5 * attempt)

    # Free fallback using gTTS if edge-tts repeatedly drops connections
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

    await synthesize_mp3(edition["master_briefing_script"], master_path)

    for story in edition["stories"]:
        story_path = f"{audio_dir}/story_{story['id']}.mp3"
        await synthesize_mp3(story["deep_dive_audio_script"], story_path)

    return master_path


def render_newsletter_html(edition: dict, archive_dates: list) -> str:
    date_iso = edition["date_iso"]
    archive_options = "\n".join(
        f'<option value="{d}.html" {"selected" if d == date_iso else ""}>{d}</option>'
        for d in sorted(archive_dates, reverse=True)
    )

    cards_html = []
    for s in edition["stories"]:
        badge_class = "hot" if s["category"] == "Hot Topic" else "beat"
        cards_html.append(f"""
        <article class="card" id="story-{s['id']}">
          <div class="meta">
            <span class="badge {badge_class}">#{s['id']} · {html.escape(s['category'])}</span>
            <span class="source">{html.escape(s['source_name'])}</span>
          </div>
          <h2>{html.escape(s['headline'])}</h2>
          <p class="summary">{html.escape(s['newsletter_summary'])}</p>
          <div class="actions">
            <button class="play-btn" onclick="playStory('audio/{date_iso}/story_{s['id']}.mp3', 'Story #{s['id']}: {html.escape(s['headline'], quote=True)}')">
              ▶ Listen to Full Story
            </button>
            <button class="script-btn" onclick="toggleScript('script-{s['id']}')">Read Script</button>
            <a class="src-link" href="{html.escape(s['source_url'])}" target="_blank" rel="noopener">Source ↗</a>
          </div>
          <div class="deep-script" id="script-{s['id']}" hidden>
            <strong>Spoken Deep-Dive Script:</strong>
            <p>{html.escape(s['deep_dive_audio_script'])}</p>
          </div>
        </article>
        """)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Daily Briefing · {html.escape(edition['date_label'])}</title>
  <style>
    :root {{ --bg: #0f172a; --card: #1e293b; --text: #f1f5f9; --muted: #94a3b8; --accent: #38bdf8; --hot: #f43f5e; }}
    * {{ box-sizing: border-box; }}
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); margin: 0; padding: 16px; line-height: 1.6; }}
    .container {{ max-width: 760px; margin: 0 auto 90px; }}
    header {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; border-bottom: 1px solid #334155; padding-bottom: 16px; margin-bottom: 20px; }}
    h1 {{ margin: 0; font-size: 1.5rem; }}
    .tagline {{ color: var(--muted); margin: 4px 0 0; font-size: 0.95rem; }}
    select {{ background: var(--card); color: var(--text); border: 1px solid #475569; padding: 8px 12px; border-radius: 8px; }}
    .master-box {{ background: linear-gradient(135deg, #1e293b, #0f2942); border: 1px solid #38bdf844; border-radius: 14px; padding: 18px; margin-bottom: 24px; }}
    .master-box h3 {{ margin: 0 0 8px; color: var(--accent); }}
    audio {{ width: 100%; margin-top: 8px; }}
    .card {{ background: var(--card); border-radius: 12px; padding: 18px; margin-bottom: 16px; border: 1px solid #334155; }}
    .meta {{ display: flex; justify-content: space-between; font-size: 0.8rem; margin-bottom: 8px; }}
    .badge {{ padding: 3px 9px; border-radius: 999px; font-weight: 600; }}
    .badge.hot {{ background: #f43f5e22; color: #fda4af; }}
    .badge.beat {{ background: #38bdf822; color: #7dd3fc; }}
    .source {{ color: var(--muted); }}
    h2 {{ font-size: 1.12rem; margin: 0 0 8px; }}
    .summary {{ color: #cbd5e1; margin: 0 0 14px; font-size: 0.95rem; }}
    .actions {{ display: flex; gap: 10px; flex-wrap: wrap; align-items: center; }}
    button, .src-link {{ font-size: 0.85rem; padding: 7px 13px; border-radius: 8px; border: none; cursor: pointer; text-decoration: none; font-weight: 600; }}
    .play-btn {{ background: var(--accent); color: #0f172a; }}
    .script-btn {{ background: #334155; color: var(--text); }}
    .src-link {{ background: transparent; border: 1px solid #475569; color: var(--accent); }}
    .deep-script {{ margin-top: 12px; padding: 12px; background: #0f172a; border-radius: 8px; font-size: 0.9rem; color: #cbd5e1; }}
    .sticky-player {{ position: fixed; bottom: 0; left: 0; right: 0; background: #020617; border-top: 1px solid #334155; padding: 10px 16px; display: none; }}
    .sticky-inner {{ max-width: 760px; margin: 0 auto; }}
    #now-playing {{ font-size: 0.82rem; color: var(--accent); margin-bottom: 4px; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>Daily Current Affairs & Briefing</h1>
        <p class="tagline">{html.escape(edition['date_label'])} · {html.escape(edition['edition_tagline'])}</p>
      </div>
      <div>
        <label for="archive-select" style="font-size:0.8rem;color:#94a3b8;">Archive: </label>
        <select id="archive-select" onchange="if(this.value) window.location.href=this.value">
          {archive_options}
        </select>
      </div>
    </header>

    <section class="master-box">
      <h3>🎧 Master Morning Briefing (Full Summary)</h3>
      <audio controls preload="none" src="audio/{date_iso}/master.mp3"></audio>
      <div style="margin-top:10px;">
        <button class="script-btn" onclick="toggleScript('master-script')">Read Full Master Script</button>
      </div>
      <div class="deep-script" id="master-script" hidden>
        <p>{html.escape(edition['master_briefing_script'])}</p>
      </div>
    </section>

    {"".join(cards_html)}
  </div>

  <div class="sticky-player" id="sticky-player">
    <div class="sticky-inner">
      <div id="now-playing">Playing...</div>
      <audio id="story-audio" controls></audio>
    </div>
  </div>

  <script>
    function playStory(src, title) {{
      const bar = document.getElementById('sticky-player');
      const player = document.getElementById('story-audio');
      document.getElementById('now-playing').textContent = title;
      bar.style.display = 'block';
      player.src = src;
      player.play();
    }}
    function toggleScript(id) {{
      const el = document.getElementById(id);
      el.hidden = !el.hidden;
    }}
  </script>
</body>
</html>"""


def publish_web_app(edition: dict) -> None:
    os.makedirs("docs", exist_ok=True)
    date_iso = edition["date_iso"]

    # Track all archived dates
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

    header = (
        f"☀️ **Daily Briefing — {edition['date_label']}**\n"
        f"*{edition['edition_tagline']}*\n\n"
        f"🎧 **Full Newsletter & Story Audio:** <{base_url}>\n\n"
    )

    lines = []
    for s in edition["stories"]:
        line = f"**{s['id']}.** [{s['category']}] {s['headline']} — <{s['source_url']}>"
        if len(header) + len("\n".join(lines)) + len(line) + 35 > 1950:
            lines.append(f"*...more stories inside the full newsletter ({base_url})*")
            break
        lines.append(line)

    content = header + "\n".join(lines)

    with open(master_mp3_path, "rb") as audio_file:
        resp = requests.post(
            webhook_url,
            data={"payload_json": json.dumps({"content": content})},
            files={"file": (f"briefing-{edition['date_iso']}.mp3", audio_file, "audio/mpeg")},
            timeout=30,
        )
    resp.raise_for_status()
    print("Sent master audio & digest to Discord successfully.")

def main():
    edition = generate_daily_edition()
    master_mp3 = asyncio.run(generate_all_audio(edition))
    publish_web_app(edition)
    send_discord_notification(edition, master_mp3)


if __name__ == "__main__":
    main()