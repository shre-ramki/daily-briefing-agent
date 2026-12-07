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


async def synthesize_mp3(text: str, output_path: str, retries: int = 3) -> None:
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

    await synthesize_mp3(edition["master_briefing_script"], master_path)

    for story in edition["stories"]:
        story_path = f"{audio_dir}/story_{story['id']}.mp3"
        await synthesize_mp3(story["deep_dive_audio_script"], story_path)

    return master_path


def render_newsletter_html(edition: dict, archive_dates: list) -> str:
    date_iso = edition["date_iso"]
    stories = edition.get("stories", [])
    stories_json = json.dumps(stories, ensure_ascii=False)

    archive_options = "\n".join(
        f'<option value="{html.escape(str(d))}.html" {"selected" if d == date_iso else ""}>{html.escape(str(d))}</option>'
        for d in sorted(archive_dates, reverse=True)
    )

    cards_html = []
    for s in stories:
        is_hot = str(s.get("category", "")).lower() == "hot topic"
        badge_class = "hot" if is_hot else "beat"
        story_id = s["id"]
        audio_src = f"audio/{date_iso}/story_{story_id}.mp3"
        story_title = f"Story #{story_id}: {s['headline']}"

        cards_html.append(f"""
        <article class="card" id="story-{story_id}" data-category="{html.escape(str(s['category']))}" data-story-id="{story_id}">
          <div class="meta">
            <span class="badge {badge_class}">#{story_id} · {html.escape(str(s['category']))}</span>
            <span class="source">{html.escape(str(s['source_name']))}</span>
          </div>
          <h2>{html.escape(str(s['headline']))}</h2>
          <p class="summary">{html.escape(str(s['newsletter_summary']))}</p>
          <div class="actions">
            <button type="button" class="play-btn" data-audio-src="{html.escape(audio_src, quote=True)}" data-audio-title="{html.escape(story_title, quote=True)}" onclick="playStoryFromBtn(this)">
              ▶ Listen to Full Story
            </button>
            <button type="button" class="script-btn" onclick="toggleScript('script-{story_id}')">Read Script</button>
            <a class="src-link" href="{html.escape(str(s['source_url']), quote=True)}" target="_blank" rel="noopener noreferrer">Source ↗</a>
          </div>
          <div class="deep-script" id="script-{story_id}" hidden>
            <strong>Spoken Deep-Dive Script:</strong>
            <p>{html.escape(str(s['deep_dive_audio_script']))}</p>
          </div>
        </article>
        """)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Daily Briefing · {html.escape(str(edition['date_label']))}</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Plus+Jakarta+Sans:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root {{
      --bg: #070b14;
      --surface: rgba(19, 27, 46, 0.72);
      --surface-elevated: rgba(28, 39, 66, 0.88);
      --border: rgba(148, 163, 184, 0.16);
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-warm: #fb7185;
      --accent-mint: #34d399;
      --mx: 50%;
      --my: 18%;
    }}

    * {{ box-sizing: border-box; }}

    body {{
      font-family: 'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      margin: 0;
      padding: 20px 16px 115px;
      line-height: 1.62;
      min-height: 100vh;
      overflow-x: hidden;
    }}

    .bg-layer {{
      position: fixed;
      inset: 0;
      z-index: -2;
      pointer-events: none;
      background:
        radial-gradient(700px circle at var(--mx) var(--my), rgba(56, 189, 248, 0.16), transparent 55%),
        radial-gradient(850px at 12% 12%, rgba(251, 113, 133, 0.14), transparent 60%),
        radial-gradient(900px at 88% 72%, rgba(52, 211, 153, 0.12), transparent 60%),
        linear-gradient(165deg, #060911 0%, #0d1528 52%, #070b14 100%);
    }}

    .orb {{
      position: fixed;
      border-radius: 50%;
      filter: blur(85px);
      opacity: 0.32;
      z-index: -1;
      pointer-events: none;
      animation: drift 18s ease-in-out infinite alternate;
    }}
    .orb-a {{ width: 340px; height: 340px; background: #0284c7; top: -90px; left: -70px; }}
    .orb-b {{ width: 380px; height: 380px; background: #e11d48; bottom: -110px; right: -80px; animation-delay: -6s; }}
    .orb-c {{ width: 260px; height: 260px; background: #10b981; top: 42%; left: 68%; animation-delay: -11s; }}

    @keyframes drift {{
      0% {{ transform: translate(0, 0) scale(1); }}
      100% {{ transform: translate(32px, -28px) scale(1.1); }}
    }}

    @keyframes fadeSlideUp {{
      from {{ opacity: 0; transform: translateY(14px); }}
      to {{ opacity: 1; transform: translateY(0); }}
    }}

    #reading-progress {{
      position: fixed;
      top: 0;
      left: 0;
      height: 3px;
      width: 0%;
      background: linear-gradient(90deg, var(--accent), var(--accent-mint), var(--accent-warm));
      z-index: 60;
      transition: width 0.08s linear;
    }}

    .container {{
      max-width: 820px;
      margin: 0 auto;
    }}

    header.hero {{
      background: var(--surface);
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border: 1px solid var(--border);
      border-radius: 22px;
      padding: 22px 24px;
      margin-bottom: 20px;
      box-shadow: 0 24px 60px rgba(0, 0, 0, 0.4);
      animation: fadeSlideUp 0.55s ease both;
    }}

    .hero-top {{
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      flex-wrap: wrap;
      gap: 14px;
    }}

    .eyebrow {{
      display: inline-block;
      font-size: 0.75rem;
      font-weight: 700;
      letter-spacing: 0.08em;
      text-transform: uppercase;
      color: var(--accent-mint);
      background: rgba(52, 211, 153, 0.12);
      border: 1px solid rgba(52, 211, 153, 0.28);
      padding: 3px 10px;
      border-radius: 999px;
      margin-bottom: 8px;
    }}

    h1 {{
      font-family: 'Fraunces', Georgia, serif;
      margin: 0;
      font-size: clamp(1.55rem, 3.6vw, 2.25rem);
      line-height: 1.18;
      letter-spacing: -0.02em;
    }}

    .tagline {{
      color: var(--muted);
      margin: 8px 0 0;
      font-size: 0.96rem;
    }}

    .archive-wrap {{
      display: flex;
      align-items: center;
      gap: 8px;
    }}

    select {{
      background: rgba(9, 14, 26, 0.85);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 8px 12px;
      border-radius: 10px;
      font-family: inherit;
      font-size: 0.88rem;
      cursor: pointer;
    }}

    .master-box {{
      background: linear-gradient(135deg, rgba(15, 41, 66, 0.78), rgba(20, 29, 52, 0.82));
      backdrop-filter: blur(16px);
      border: 1px solid rgba(56, 189, 248, 0.32);
      border-radius: 18px;
      padding: 20px 22px;
      margin-bottom: 20px;
      box-shadow: 0 18px 45px rgba(2, 132, 199, 0.14);
      animation: fadeSlideUp 0.65s ease both;
    }}

    .master-box h3 {{
      margin: 0 0 8px;
      color: var(--accent);
      font-size: 1.05rem;
    }}

    audio {{
      width: 100%;
      margin-top: 8px;
      border-radius: 10px;
    }}

    .toolbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 18px;
      animation: fadeSlideUp 0.7s ease both;
    }}

    .filter-pills {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }}

    .filter-pill {{
      background: var(--surface);
      color: var(--muted);
      border: 1px solid var(--border);
      padding: 6px 13px;
      border-radius: 999px;
      font-size: 0.82rem;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s ease;
    }}

    .filter-pill:hover {{
      color: var(--text);
      border-color: rgba(248, 250, 252, 0.35);
      transform: translateY(-1px);
    }}

    .filter-pill.active {{
      background: linear-gradient(135deg, var(--accent), #60a5fa);
      color: #06101e;
      border-color: transparent;
    }}

    .search-box {{
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--border);
      padding: 7px 13px;
      border-radius: 10px;
      font-family: inherit;
      font-size: 0.88rem;
      min-width: 210px;
    }}

    .search-box:focus {{
      outline: none;
      border-color: var(--accent);
    }}

    .card {{
      background: var(--surface);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      border-radius: 16px;
      padding: 20px 22px;
      margin-bottom: 16px;
      border: 1px solid var(--border);
      transition: transform 0.24s ease, border-color 0.24s ease, background 0.24s ease, box-shadow 0.24s ease;
      animation: fadeSlideUp 0.55s ease both;
    }}

    .card:hover {{
      transform: translateY(-3px);
      background: var(--surface-elevated);
      border-color: rgba(148, 163, 184, 0.34);
      box-shadow: 0 18px 40px rgba(0, 0, 0, 0.35);
    }}

    .card.is-playing {{
      border-color: var(--accent-mint);
      box-shadow: 0 0 0 1px rgba(52, 211, 153, 0.35), 0 18px 42px rgba(16, 185, 129, 0.14);
    }}

    .meta {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 10px;
      font-size: 0.8rem;
      margin-bottom: 10px;
    }}

    .badge {{
      padding: 4px 10px;
      border-radius: 999px;
      font-weight: 700;
      letter-spacing: 0.02em;
    }}

    .badge.hot {{
      background: rgba(244, 63, 94, 0.18);
      color: #fda4af;
      border: 1px solid rgba(244, 63, 94, 0.35);
    }}

    .badge.beat {{
      background: rgba(56, 189, 248, 0.16);
      color: #7dd3fc;
      border: 1px solid rgba(56, 189, 248, 0.3);
    }}

    .source {{
      color: var(--muted);
      font-weight: 500;
    }}

    h2 {{
      font-size: 1.18rem;
      line-height: 1.38;
      margin: 0 0 9px;
    }}

    .summary {{
      color: #cbd5e1;
      margin: 0 0 16px;
      font-size: 0.96rem;
    }}

    .actions {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      align-items: center;
    }}

    button, .src-link {{
      font-family: inherit;
      font-size: 0.85rem;
      padding: 8px 14px;
      border-radius: 10px;
      border: none;
      cursor: pointer;
      text-decoration: none;
      font-weight: 600;
      transition: transform 0.16s ease, opacity 0.16s ease, background 0.2s ease;
    }}

    button:active, .src-link:active {{
      transform: scale(0.98);
    }}

    .play-btn {{
      background: linear-gradient(135deg, var(--accent), #60a5fa);
      color: #06101e;
    }}

    .play-btn:hover {{
      opacity: 0.94;
      transform: translateY(-1px);
    }}

    .script-btn {{
      background: rgba(51, 65, 85, 0.75);
      color: var(--text);
      border: 1px solid rgba(148, 163, 184, 0.2);
    }}

    .script-btn:hover {{
      background: rgba(71, 85, 105, 0.85);
    }}

    .src-link {{
      background: transparent;
      border: 1px solid rgba(56, 189, 248, 0.45);
      color: var(--accent);
    }}

    .src-link:hover {{
      background: rgba(56, 189, 248, 0.1);
    }}

    .deep-script {{
      margin-top: 14px;
      padding: 14px 16px;
      background: rgba(7, 11, 20, 0.72);
      border: 1px solid rgba(148, 163, 184, 0.14);
      border-left: 3px solid var(--accent-mint);
      border-radius: 10px;
      font-size: 0.92rem;
      color: #cbd5e1;
    }}

    .deep-script p {{
      margin: 6px 0 0;
    }}

    .sticky-player {{
      position: fixed;
      bottom: 0;
      left: 0;
      right: 0;
      background: rgba(4, 8, 18, 0.9);
      backdrop-filter: blur(18px);
      -webkit-backdrop-filter: blur(18px);
      border-top: 1px solid rgba(56, 189, 248, 0.28);
      padding: 11px 16px;
      display: none;
      z-index: 50;
      box-shadow: 0 -12px 35px rgba(0, 0, 0, 0.5);
    }}

    .sticky-inner {{
      max-width: 820px;
      margin: 0 auto;
    }}

    #now-playing {{
      font-size: 0.84rem;
      font-weight: 600;
      color: var(--accent-mint);
      margin-bottom: 4px;
    }}

    @media (prefers-reduced-motion: reduce) {{
      .orb, header.hero, .master-box, .toolbar, .card {{
        animation: none !important;
      }}
    }}
  </style>
</head>
<body>
  <div id="reading-progress"></div>
  <div class="bg-layer"></div>
  <div class="orb orb-a"></div>
  <div class="orb orb-b"></div>
  <div class="orb orb-c"></div>

  <div class="container">
    <header class="hero">
      <div class="hero-top">
        <div>
          <span class="eyebrow">Autonomous Morning Digest</span>
          <h1>Daily Current Affairs &amp; Briefing</h1>
          <p class="tagline">{html.escape(str(edition['date_label']))} · {html.escape(str(edition['edition_tagline']))}</p>
        </div>
        <div class="archive-wrap">
          <label for="archive-select" style="font-size:0.82rem;color:#94a3b8;">Archive:</label>
          <select id="archive-select" onchange="if(this.value) window.location.href=this.value">
            {archive_options}
          </select>
        </div>
      </div>
    </header>

    <section class="master-box">
      <h3>🎧 Master Morning Briefing (Full Summary)</h3>
      <audio id="master-audio" controls preload="none" src="audio/{html.escape(str(date_iso))}/master.mp3"></audio>
      <div style="margin-top:10px;">
        <button type="button" class="script-btn" onclick="toggleScript('master-script')">Read Full Master Script</button>
      </div>
      <div class="deep-script" id="master-script" hidden>
        <strong>Master Briefing Script:</strong>
        <p>{html.escape(str(edition['master_briefing_script']))}</p>
      </div>
    </section>

    <section class="toolbar" aria-label="Story filters">
      <div class="filter-pills" id="filter-pills"></div>
      <input type="search" id="story-search" class="search-box" placeholder="Search headlines or topics..." aria-label="Search stories" />
    </section>

    <main id="stories-list">
      {"".join(cards_html)}
    </main>
  </div>

  <div class="sticky-player" id="sticky-player">
    <div class="sticky-inner">
      <div id="now-playing">Playing...</div>
      <audio id="story-audio" controls></audio>
    </div>
  </div>

  <script>
    const storiesData = {stories_json};
    let selectedCategory = "All";
    let searchTerm = "";

    // Stagger entrance delays cleanly
    document.querySelectorAll("#stories-list .card").forEach((card, idx) => {{
      card.style.animationDelay = `${{Math.min(idx * 55, 420)}}ms`;
    }});

    // Pointer ambient spotlight
    window.addEventListener("pointermove", (e) => {{
      const x = ((e.clientX / window.innerWidth) * 100).toFixed(1) + "%";
      const y = ((e.clientY / window.innerHeight) * 100).toFixed(1) + "%";
      document.documentElement.style.setProperty("--mx", x);
      document.documentElement.style.setProperty("--my", y);
    }}, {{ passive: true }});

    // Top scroll progress bar
    window.addEventListener("scroll", () => {{
      const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
      const pct = maxScroll > 0 ? (window.scrollY / maxScroll) * 100 : 0;
      document.getElementById("reading-progress").style.width = pct + "%";
    }}, {{ passive: true }});

    // Build category filter buttons dynamically
    const categories = ["All", ...new Set(storiesData.map(s => s.category).filter(Boolean))];
    const pillsContainer = document.getElementById("filter-pills");
    categories.forEach(cat => {{
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "filter-pill" + (cat === selectedCategory ? " active" : "");
      btn.textContent = cat;
      btn.addEventListener("click", () => {{
        selectedCategory = cat;
        document.querySelectorAll(".filter-pill").forEach(p => p.classList.toggle("active", p.textContent === cat));
        applyFilters();
      }});
      pillsContainer.appendChild(btn);
    }});

    document.getElementById("story-search").addEventListener("input", (e) => {{
      searchTerm = e.target.value.trim().toLowerCase();
      applyFilters();
    }});

    function applyFilters() {{
      document.querySelectorAll("#stories-list .card").forEach(card => {{
        const cat = card.getAttribute("data-category") || "";
        const text = card.textContent.toLowerCase();
        const matchesCat = selectedCategory === "All" || cat === selectedCategory;
        const matchesQuery = !searchTerm || text.includes(searchTerm);
        card.style.display = (matchesCat && matchesQuery) ? "" : "none";
      }});
    }}

    function clearPlayingHighlights() {{
      document.querySelectorAll("#stories-list .card").forEach(c => c.classList.remove("is-playing"));
    }}

    function playStoryFromBtn(btn) {{
      const src = btn.getAttribute("data-audio-src");
      const title = btn.getAttribute("data-audio-title");
      const card = btn.closest(".card");
      const bar = document.getElementById("sticky-player");
      const player = document.getElementById("story-audio");
      const masterAudio = document.getElementById("master-audio");

      if (masterAudio && !masterAudio.paused) {{
        masterAudio.pause();
      }}

      clearPlayingHighlights();
      if (card) card.classList.add("is-playing");

      document.getElementById("now-playing").textContent = "Now Playing · " + title;
      bar.style.display = "block";
      player.src = src;
      player.play();
    }}

    const storyAudioEl = document.getElementById("story-audio");
    storyAudioEl.addEventListener("ended", clearPlayingHighlights);
    storyAudioEl.addEventListener("pause", () => {{
      if (storyAudioEl.ended) clearPlayingHighlights();
    }});

    const masterAudioEl = document.getElementById("master-audio");
    masterAudioEl.addEventListener("play", () => {{
      if (!storyAudioEl.paused) storyAudioEl.pause();
      clearPlayingHighlights();
    }});

    function toggleScript(id) {{
      const el = document.getElementById(id);
      if (el) el.hidden = !el.hidden;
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