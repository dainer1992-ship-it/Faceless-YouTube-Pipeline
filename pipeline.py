#!/usr/bin/env python3
"""
your-project-name — Faceless YouTube Channel Daily Content Pipeline
CEO-grade automation: research → analysis → visuals → stitch → upload
Usage:
  python pipeline.py              # Run full daily pipeline
  python pipeline.py --stitch     # Stitch video after dropping audio.mp3
  python pipeline.py --upload     # Upload final_video.mp4 to YouTube
  python pipeline.py --batch 3    # Generate 3 days of content at once
"""

import os, json, sys, re, time, html, logging, datetime, argparse, subprocess
import urllib.request, urllib.parse
from pathlib import Path

# ── DEPENDENCY CHECK ─────────────────────────────────────────────────────────
def require(module, package=None):
    try:
        return __import__(module)
    except ImportError:
        print(f"❌ Missing package: {package or module}. Run ./setup.sh first.")
        sys.exit(1)

feedparser     = require("feedparser")
anthropic_mod  = require("anthropic")
PIL_Image      = require("PIL", "Pillow")
from PIL import Image, ImageDraw, ImageFont

# ── PATHS ────────────────────────────────────────────────────────────────────
SCRIPT_DIR  = Path(__file__).parent
CONFIG_FILE = SCRIPT_DIR / "config.json"
DAILY_BASE  = SCRIPT_DIR.parent / "daily"
FONTS_DIR   = SCRIPT_DIR / "fonts"
PERF_FILE   = SCRIPT_DIR / "performance.json"

# ── BRAND PALETTE (overridden by config) ─────────────────────────────────────
BG       = (13,  27,  42)
ACCENT   = (0,   212, 170)
GOLD     = (255, 200,  0)
WHITE    = (255, 255, 255)
MUTED    = (100, 130, 160)
DARK_BAR = (10,  20,  35)

# ── CONFIG ───────────────────────────────────────────────────────────────────
def load_config():
    if not CONFIG_FILE.exists():
        print(f"❌ config.json not found at {CONFIG_FILE}")
        sys.exit(1)
    with open(CONFIG_FILE) as f:
        cfg = json.load(f)
    if cfg.get("anthropic_api_key", "").startswith("YOUR_"):
        print("❌ Add your Anthropic API key to config.json first.")
        sys.exit(1)
    return cfg

def setup_logging(daily_dir: Path):
    log_file = daily_dir / "pipeline.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
        handlers=[logging.FileHandler(log_file), logging.StreamHandler(sys.stdout)]
    )
    return logging.getLogger("pipeline")

def already_ran_today(daily_dir: Path) -> bool:
    """Prevent double-run on repeated logins."""
    return (daily_dir / "metadata.json").exists()

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 1 — RSS RESEARCH
# ═══════════════════════════════════════════════════════════════════════════════
def fetch_rss_topics(config, log):
    feeds  = config.get("rss_feeds", [])
    topics = []
    log.info("📡 Fetching RSS feeds...")
    for url in feeds:
        try:
            parsed = feedparser.parse(url)
            for entry in parsed.entries[:3]:
                topics.append({
                    "title":     entry.get("title", ""),
                    "summary":   entry.get("summary", entry.get("description", ""))[:400],
                    "link":      entry.get("link", ""),
                    "published": entry.get("published", ""),
                    "source":    parsed.feed.get("title", url),
                })
            log.info(f"  ✓ {parsed.feed.get('title', url)} — {len(parsed.entries[:3])} items")
        except Exception as e:
            log.warning(f"  ⚠ Feed failed ({url}): {e}")

    if not topics:
        log.warning("⚠ All RSS feeds failed → using DuckDuckGo fallback")
        topics = _ddg_fallback(config, log)

    log.info(f"  Total topics: {len(topics)}")
    return topics

def _ddg_fallback(config, log):
    topics = []
    for kw in config.get("fallback_keywords", ["AI news today"])[:3]:
        try:
            q   = urllib.parse.quote(kw)
            req = urllib.request.Request(
                f"https://html.duckduckgo.com/html/?q={q}",
                headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=10) as r:
                raw     = r.read().decode("utf-8", errors="ignore")
                titles  = re.findall(r'class="result__a"[^>]*>([^<]+)<', raw)[:2]
                snips   = re.findall(r'class="result__snippet"[^>]*>([^<]+)<', raw)[:2]
                for t, s in zip(titles, snips):
                    topics.append({"title": html.unescape(t), "summary": html.unescape(s),
                                   "link": "", "source": f"DDG:{kw}"})
        except Exception as e:
            log.warning(f"  ⚠ DDG fallback failed '{kw}': {e}")
    return topics

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2 — CLAUDE TOPIC ANALYSIS + METADATA
# ═══════════════════════════════════════════════════════════════════════════════
def analyze_topics(topics, config, log):
    client  = anthropic_mod.Anthropic(api_key=config["anthropic_api_key"])
    channel = config.get("channel_name", "your-project-name")
    niche   = config.get("channel_niche", "AI, Finance, and Business")

    listing = "\n".join(
        f"{i+1}. [{t['source']}] {t['title']}\n   {t['summary'][:200]}"
        for i, t in enumerate(topics[:12])
    )

    prompt = f"""You are the head YouTube strategist for {channel}, a faceless channel about {niche}.

TRENDING TOPICS TODAY:
{listing}

Pick the BEST single topic for a 12-15 min faceless podcast/explainer YouTube video.
Criteria: high virality, broad appeal, clear narrative, works as audio+slides.

Return ONLY valid JSON — no markdown, no extra text:
{{
  "selected_topic": "Clear topic title (5-8 words)",
  "hook": "Provocative opening sentence that makes viewers NEED to watch (20 words max)",
  "why_viral": "Why this topic will get clicks (15 words)",
  "key_points": [
    "Fact/stat 1 with a number",
    "Fact/stat 2 with a number",
    "Fact/stat 3 with a number",
    "Fact/stat 4 with a number",
    "Fact/stat 5 with a number"
  ],
  "slides": [
    {{"title": "WHAT JUST HAPPENED?", "points": ["brief fact 1", "brief fact 2", "brief fact 3"]}},
    {{"title": "WHY THIS MATTERS", "points": ["impact 1", "impact 2", "impact 3"]}},
    {{"title": "THE DATA SHOWS", "points": ["stat 1", "stat 2", "stat 3"]}},
    {{"title": "WHO IS AFFECTED", "points": ["group 1", "group 2", "group 3"]}},
    {{"title": "THE HIDDEN ANGLE", "points": ["insight 1", "insight 2", "insight 3"]}},
    {{"title": "EXPERT VIEWS", "points": ["perspective 1", "perspective 2", "perspective 3"]}},
    {{"title": "WHAT HAPPENS NEXT", "points": ["prediction 1", "prediction 2", "prediction 3"]}},
    {{"title": "WHAT YOU SHOULD DO", "points": ["action 1", "action 2", "action 3"]}},
    {{"title": "THE BIG TAKEAWAY", "points": ["core message", "remember this"]}}
  ],
  "youtube_titles": [
    "Curiosity-gap title (50-60 chars)",
    "How/Why-angle title (50-60 chars)",
    "Number/List-angle title (50-60 chars)"
  ],
  "youtube_description": "SEO-rich 200-word description. First line = hook. Include 3 chapter timestamp placeholders. End with subscribe CTA. Mention {channel}.",
  "youtube_tags": ["tag1","tag2","tag3","tag4","tag5","tag6","tag7","tag8","tag9","tag10","tag11","tag12","tag13","tag14","tag15"],
  "youtube_chapters": [
    "00:00 Introduction",
    "01:00 What Just Happened",
    "03:00 Why It Matters",
    "05:30 The Data",
    "07:30 Expert Views",
    "09:30 What You Should Do",
    "12:00 Final Takeaway"
  ],
  "thumbnail_text": "3-5 WORD BOLD HEADLINE",
  "infographic_title": "Shareable infographic headline",
  "notebooklm_sources": ["url1 from topics list if available", "url2 if available", "url3 if available"]
}}"""

    log.info("🤖 Claude analyzing topics + generating metadata...")
    try:
        resp    = client.messages.create(
            model=config.get("claude_model", "claude-opus-4-5-20251101"),
            max_tokens=4000,
            messages=[{"role": "user", "content": prompt}]
        )
        raw     = resp.content[0].text
        match   = re.search(r'\{.*\}', raw, re.DOTALL)
        if not match:
            raise ValueError("No JSON in Claude response")
        data = json.loads(match.group())
        log.info(f"  ✓ Topic: {data['selected_topic']}")
        return data
    except Exception as e:
        log.error(f"❌ Claude analysis failed: {e}")
        raise

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 3 — DEEP RESEARCH
# ═══════════════════════════════════════════════════════════════════════════════
def deep_research(analysis, topics, config, log):
    client  = anthropic_mod.Anthropic(api_key=config["anthropic_api_key"])
    topic   = analysis.get("selected_topic", "")

    # Fetch article content from top source URLs
    source_text = ""
    urls = [t["link"] for t in topics if t.get("link")][:3]
    for url in urls:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=8) as r:
                raw   = r.read().decode("utf-8", errors="ignore")[:4000]
                clean = re.sub(r'<[^>]+>', ' ', raw)
                clean = re.sub(r'\s+', ' ', clean).strip()[:800]
                source_text += f"\nSOURCE: {url}\n{clean}\n"
        except:
            pass

    prompt = f"""You are a research analyst. Topic: "{topic}"

SOURCE MATERIAL:
{source_text if source_text else "Use your trained knowledge for this topic."}

SLIDE FRAMEWORK:
{json.dumps([s.get('title') for s in analysis.get('slides', [])], indent=2)}

Write a concise research brief in Markdown with these exact sections:
## Executive Summary
(3 punchy sentences)

## Key Stats & Numbers
(6-8 bullet points — every point must include a specific number, percentage, or date)

## Background Context
(2 paragraphs — why this topic exists, what led to it)

## Multiple Perspectives
(4 brief viewpoints: optimist / skeptic / expert / average person)

## Short-Term vs Long-Term Implications
(2 short paragraphs)

## Quotable Data Points
(5 standalone facts that sound impressive when spoken aloud)

## 5 Questions This Raises
(numbered list — these become the backbone of the podcast conversation)

## NotebookLM Episode Brief
(A 3-paragraph briefing for the podcast hosts — conversational, not academic)"""

    log.info("🔬 Running deep research...")
    try:
        resp = client.messages.create(
            model=config.get("claude_model", "claude-opus-4-5-20251101"),
            max_tokens=3000,
            messages=[{"role": "user", "content": prompt}]
        )
        notes = resp.content[0].text
        log.info("  ✓ Research complete")
        return notes
    except Exception as e:
        log.error(f"❌ Deep research failed: {e}")
        return f"# Research: {topic}\n\nFailed to generate: {e}"

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4A — FONT HELPER
# ═══════════════════════════════════════════════════════════════════════════════
def get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    name  = "Inter-Bold.ttf" if bold else "Inter-Regular.ttf"
    paths = [
        FONTS_DIR / name,
        Path("/System/Library/Fonts/Helvetica.ttc"),
        Path("/Library/Fonts/Arial Bold.ttf") if bold else Path("/Library/Fonts/Arial.ttf"),
        Path("/System/Library/Fonts/SFNSText.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for p in paths:
        try:
            return ImageFont.truetype(str(p), size)
        except (IOError, OSError, AttributeError):
            continue
    return ImageFont.load_default()

def wrap_text(text: str, font, max_w: int, draw: ImageDraw.Draw) -> list:
    words, lines, cur = text.split(), [], []
    for w in words:
        test = " ".join(cur + [w])
        bb   = draw.textbbox((0, 0), test, font=font)
        if bb[2] - bb[0] <= max_w:
            cur.append(w)
        else:
            if cur:
                lines.append(" ".join(cur))
            cur = [w]
    if cur:
        lines.append(" ".join(cur))
    return lines

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4B — SLIDE GENERATOR  (1920×1080)
# ═══════════════════════════════════════════════════════════════════════════════
def _draw_slide(data: dict, num: int, total: int, channel: str) -> Image.Image:
    W, H = 1920, 1080
    img  = Image.new("RGB", (W, H), BG)
    d    = ImageDraw.Draw(img)

    # Subtle gradient
    for y in range(H):
        shade = int(y / H * 18)
        d.line([(0, y), (W, y)], fill=(BG[0]+shade//3, BG[1]+shade//4, BG[2]+shade//2))

    # Left accent bar
    d.rectangle([0, 0, 7, H], fill=ACCENT)

    # Top header bar
    d.rectangle([0, 0, W, 72], fill=DARK_BAR)

    f_sm  = get_font(24, bold=True)
    f_tag = get_font(20)
    d.text((28, 22), channel.upper(), fill=ACCENT,  font=f_sm)
    d.text((W - 110, 22), f"{num:02d}/{total:02d}", fill=MUTED, font=f_sm)

    tag = (data.get("tag", "TODAY'S ANALYSIS"))[:35].upper()
    bb  = d.textbbox((0, 0), tag, font=f_tag)
    d.text(((W - bb[2]) // 2, 24), tag, fill=MUTED, font=f_tag)

    # Title
    f_title = get_font(74, bold=True)
    title   = data.get("title", "").upper()
    t_lines = wrap_text(title, f_title, W - 220, d)
    y = 140
    for line in t_lines[:2]:
        d.text((80, y), line, fill=WHITE, font=f_title)
        y += 92

    # Accent underline
    d.rectangle([80, y + 8, 320, y + 13], fill=ACCENT)
    y += 48

    # Body bullets
    f_body = get_font(40)
    for i, pt in enumerate(data.get("points", [])[:4]):
        if y > H - 110:
            break
        d.ellipse([80, y + 10, 102, y + 32], fill=ACCENT)
        pt_lines = wrap_text(pt, f_body, W - 190, d)
        for j, pl in enumerate(pt_lines[:2]):
            color = GOLD if i == 0 else WHITE
            d.text((115, y), pl, fill=color, font=f_body)
            y += 50
        y += 14

    # Bottom progress bar
    d.rectangle([0, H - 8, W, H], fill=(20, 35, 55))
    d.rectangle([0, H - 8, int(W * num / total), H], fill=ACCENT)

    return img

def generate_slides(analysis: dict, config: dict, daily_dir: Path, log) -> Path:
    slides_dir = daily_dir / "slides"
    slides_dir.mkdir(exist_ok=True)
    channel    = config.get("channel_name", "your-project-name")
    topic_tag  = analysis.get("selected_topic", "")[:32].upper()
    slides_data = analysis.get("slides", [])
    total       = len(slides_data) + 2   # title + outro

    # Slide 0 — Title
    _draw_slide({
        "title":  analysis.get("selected_topic", "Today's Deep Dive"),
        "points": [analysis.get("why_viral", ""), datetime.date.today().strftime("%B %d, %Y")],
        "tag":    "EPISODE START"
    }, 1, total, channel).save(str(slides_dir / "slide_00_title.png"))

    # Content slides
    for i, s in enumerate(slides_data):
        s["tag"] = topic_tag
        _draw_slide(s, i + 2, total, channel).save(str(slides_dir / f"slide_{i+1:02d}.png"))

    # Outro
    _draw_slide({
        "title":  "SUBSCRIBE FOR DAILY INSIGHTS",
        "points": [
            "Like + Subscribe if this added value",
            f"New episode every day · {config.get('post_time','9 AM')}",
            "Comment: What should we cover next?",
            config.get("channel_handle", "@your-project-nameAI")
        ],
        "tag": "SUBSCRIBE"
    }, total, total, channel).save(str(slides_dir / f"slide_{len(slides_data)+1:02d}_outro.png"))

    log.info(f"  ✓ {total} slides → {slides_dir}")
    return slides_dir

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4C — THUMBNAIL  (1280×720, CTR-optimised)
# ═══════════════════════════════════════════════════════════════════════════════
def generate_thumbnail(analysis: dict, config: dict, daily_dir: Path, log) -> Path:
    W, H = 1280, 720
    img  = Image.new("RGB", (W, H), BG)
    d    = ImageDraw.Draw(img)

    for y in range(H):
        r = BG[0] + int(y / H * 22)
        g = BG[1] + int(y / H * 12)
        b = BG[2] + int(y / H * 32)
        d.line([(0, y), (W, y)], fill=(r, g, b))

    # Diagonal colour splash
    d.polygon([(0, H), (380, 0), (0, 0)], fill=(0, 160, 130))

    # Channel badge
    f_badge = get_font(28, bold=True)
    badge   = config.get("channel_name", "your-project-name").upper()
    d.rectangle([38, 28, 42 + len(badge) * 19, 66], fill=ACCENT)
    d.text((48, 31), badge, fill=BG, font=f_badge)

    # Main bold text
    text   = analysis.get("thumbnail_text", analysis.get("selected_topic", "TODAY'S TOP STORY")).upper()
    words  = text.split()
    if   len(words) <= 3: lines = [text]
    elif len(words) <= 5: mid = len(words)//2; lines = [" ".join(words[:mid+1]), " ".join(words[mid+1:])]
    else:                 lines = [" ".join(words[:2]), " ".join(words[2:4]), " ".join(words[4:])]

    f_huge  = get_font(108, bold=True)
    f_large = get_font(78,  bold=True)
    y_pos   = H // 2 - (len(lines) * 118) // 2
    for i, line in enumerate(lines[:3]):
        f  = f_huge if i == 0 else f_large
        d.text((44, y_pos + 4), line, fill=(0, 0, 0), font=f)   # shadow
        d.text((40, y_pos),     line, fill=GOLD if i == 0 else WHITE, font=f)
        y_pos += 118

    # Bottom sub-banner
    d.rectangle([0, H - 75, W, H], fill=(0, 0, 0))
    f_sub = get_font(30)
    sub   = analysis.get("why_viral", "What they're NOT telling you...")[:58]
    d.text((40, H - 58), sub, fill=ACCENT, font=f_sub)

    out = daily_dir / "thumbnail.png"
    img.save(str(out))
    log.info(f"  ✓ Thumbnail → {out.name}")
    return out

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4D — INFOGRAPHIC  (1080×1080, shareable)
# ═══════════════════════════════════════════════════════════════════════════════
def generate_infographic(analysis: dict, config: dict, daily_dir: Path, log) -> Path:
    W, H = 1080, 1080
    img  = Image.new("RGB", (W, H), BG)
    d    = ImageDraw.Draw(img)

    for y in range(H):
        shade = int(y / H * 16)
        d.line([(0, y), (W, y)], fill=(BG[0]+shade, BG[1]+shade//2, BG[2]+shade))

    d.rectangle([0, 0, W, 10], fill=ACCENT)   # top stripe

    f_date = get_font(24)
    f_title = get_font(54, bold=True)
    f_body  = get_font(32)
    f_cta   = get_font(27)
    f_num   = get_font(22, bold=True)

    today   = datetime.date.today().strftime("%B %d, %Y").upper()
    channel = config.get("channel_name", "your-project-name").upper()
    d.text((50, 30), today,   fill=ACCENT, font=f_date)
    bb = d.textbbox((0, 0), channel, font=get_font(27, bold=True))
    d.text((W - bb[2] - 50, 28), channel, fill=MUTED, font=get_font(27, bold=True))

    title  = analysis.get("infographic_title", analysis.get("selected_topic", "")).upper()
    t_lines = wrap_text(title, f_title, W - 100, d)
    y = 78
    for line in t_lines[:2]:
        d.text((50, y), line, fill=WHITE, font=f_title)
        y += 66
    d.rectangle([50, y + 12, W - 50, y + 15], fill=ACCENT)
    y += 46

    for i, pt in enumerate(analysis.get("key_points", [])[:5]):
        if y > H - 160:
            break
        d.ellipse([50, y, 92, y + 42], fill=ACCENT)
        d.text((64, y + 8), str(i + 1), fill=BG, font=f_num)
        pt_lines = wrap_text(pt, f_body, W - 155, d)
        for j, pl in enumerate(pt_lines[:2]):
            d.text((105, y + j * 38), pl, fill=WHITE if j == 0 else MUTED, font=f_body)
        y += max(62, len(pt_lines[:2]) * 38 + 22)

    d.rectangle([0, H - 85, W, H], fill=DARK_BAR)
    handle = config.get("channel_handle", "@your-project-nameAI")
    d.text((50, H - 63), f"🎙 Full episode on YouTube  ·  {handle}", fill=ACCENT, font=f_cta)

    out = daily_dir / "infographic.png"
    img.save(str(out))
    log.info(f"  ✓ Infographic → {out.name}")
    return out

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 5 — NOTEBOOKLM PODCAST PROMPT
# ═══════════════════════════════════════════════════════════════════════════════
def generate_notebooklm_prompt(analysis: dict, research: str, config: dict,
                                daily_dir: Path, log) -> Path:
    channel   = config.get("channel_name", "your-project-name")
    topic     = analysis.get("selected_topic", "Today's Topic")
    hook      = analysis.get("hook", "")
    flow      = " → ".join(s.get("title", "") for s in analysis.get("slides", [])[:6])
    key_pts   = "\n".join(f"• {p}" for p in analysis.get("key_points", []))

    # Derive expert name/title from analysis if available, fallback to generic
    expert_title = analysis.get("expert_title", "AI & Finance Expert")

    prompt = f"""You are creating a podcast episode for the {channel} YouTube channel.

EPISODE TOPIC: {topic}
EPISODE HOOK: {hook}
NARRATIVE FLOW: {flow}

KEY FACTS TO WEAVE IN:
{key_pts}

RESEARCH CONTEXT:
{research[:1800]}

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
PODCAST FORMAT — your-name × EXPERT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Two voices:
• your-name — male host, everyday perspective, asks the questions a smart normie would ask.
  Curious, direct, occasionally surprised. Bridges the gap between the audience and the expert.
  Uses phrases like "wait, so what does that actually mean for regular people?",
  "okay break that down for me", "so the takeaway is basically...?"
• EXPERT ({expert_title}) — deep domain authority. Explains mechanisms, second-order effects,
  and what most people are missing. Data-driven but never dry. Uses analogies when helpful.
  Uses phrases like "here's what the data actually shows...", "the part nobody's talking about is...",
  "if you zoom out, the pattern becomes clear..."

Target spoken length: 12-15 minutes (~1,800-2,200 words total)
Tone: A curious host interviewing a brilliant friend who happens to be an expert. Engaging, not academic.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
EPISODE STRUCTURE
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. HOOK OPEN (30 sec)
   your-name teases the deep insight coming at the end:
   "Stay till the end — [Expert] is going to share one insight that will completely change
   how you think about {topic}. You'll want to hear this."
   Expert confirms with a single intriguing line. Do NOT reveal the insight yet.

2. DAILY NEWS BRIEF (2–3 min)
   your-name reads out what happened today / this week on {topic}. Specific dates, numbers, names.
   Expert reacts — validates, corrects, or adds context. Keep it tight and factual.

3. NORMIE QUESTIONS (4–5 min)
   your-name asks 2–3 genuine beginner questions — things the audience is afraid to ask.
   Expert gives deep, clear answers. At least 2 data points. Pull the idea apart.
   your-name reflects back with "so basically what you're saying is..." summaries.

4. THE OTHER ANGLE (2–3 min)
   Expert presents the counterintuitive view, second-order effect, or contrarian take.
   your-name pushes back or asks "but what about...?" to surface real tension.
   This is where complexity lives — don't flatten it.

5. DEEP INSIGHT + FUTURE PREP (2–3 min)
   Expert delivers the promised deep insight — what to watch, what to learn, how to prepare.
   your-name reacts genuinely: "okay that actually changes how I'm thinking about this."
   Close with one concrete action the listener can take THIS WEEK.

6. CTA CLOSE (30 sec)
   your-name: Subscribe to your-project-name for daily breakdowns like this.
   Drop a link in the description for more. See you tomorrow.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
STYLE RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
✓ Sentences under 20 words — punchy, varied rhythm
✓ your-name interrupts naturally — "wait, hold on—", "actually that reminds me—"
✓ Expert uses data conversationally: "almost a third", "more than doubled overnight"
✓ No jargon without immediate plain-English follow-up
✓ Each exchange builds on the last — no dead ends, no orphaned facts
✓ The deep insight in Segment 5 MUST feel earned — not thrown in at the end

OUTPUT FORMAT:
Write the full script with speaker labels on every line:
your-name: [line]
EXPERT: [line]"""

    out = daily_dir / "notebooklm_prompt.txt"
    out.write_text(prompt)

    # Also save source URLs for the notebook
    sources = [u for u in analysis.get("notebooklm_sources", []) if u and u.startswith("http")]
    if sources:
        src_out = daily_dir / "notebooklm_sources.txt"
        src_out.write_text("ADD THESE SOURCES TO YOUR NOTEBOOKLM NOTEBOOK:\n\n" +
                           "\n".join(f"{i+1}. {u}" for i, u in enumerate(sources)))

    log.info(f"  ✓ NotebookLM prompt → {out.name}")
    return out

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 6 — VIDEO STITCH  (FFmpeg)
# ═══════════════════════════════════════════════════════════════════════════════
def stitch_video(daily_dir: Path, log) -> Path:
    audio_file  = daily_dir / "audio.mp3"
    slides_dir  = daily_dir / "slides"
    output_file = daily_dir / "final_video.mp4"
    concat_file = daily_dir / "_concat.txt"

    if not audio_file.exists():
        raise FileNotFoundError(f"audio.mp3 not found in {daily_dir}")
    if not slides_dir.exists():
        raise FileNotFoundError(f"slides/ folder not found in {daily_dir}")

    # Get audio duration via ffprobe
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(audio_file)],
        capture_output=True, text=True, check=True
    )
    audio_dur = float(probe.stdout.strip())
    log.info(f"  Audio: {audio_dur:.1f}s  ({audio_dur/60:.1f} min)")

    slides = sorted(slides_dir.glob("slide_*.png"))
    if not slides:
        raise FileNotFoundError("No slide PNGs found")

    intro_dur   = 8.0     # title slide
    outro_dur   = 12.0    # CTA slide
    content_dur = max(10.0, audio_dur - intro_dur - outro_dur)
    mid_slides  = slides[1:-1]
    per_slide   = content_dur / max(len(mid_slides), 1)
    log.info(f"  Slides: {len(slides)} total | {per_slide:.1f}s each (content)")

    # Write concat manifest
    with open(concat_file, "w") as f:
        f.write(f"file '{slides[0]}'\nduration {intro_dur:.2f}\n")
        for s in mid_slides:
            f.write(f"file '{s}'\nduration {per_slide:.2f}\n")
        f.write(f"file '{slides[-1]}'\nduration {outro_dur:.2f}\n")
        f.write(f"file '{slides[-1]}'\n")    # FFmpeg needs last frame repeated

    cmd = [
        "ffmpeg", "-y", "-loglevel", "warning",
        "-f", "concat", "-safe", "0", "-i", str(concat_file),
        "-i", str(audio_file),
        "-vf", ("scale=1920:1080:force_original_aspect_ratio=decrease,"
                "pad=1920:1080:(ow-iw)/2:(oh-ih)/2:color=#0D1B2A,"
                "format=yuv420p"),
        "-c:v", "libx264", "-preset", "fast", "-crf", "22",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-shortest",
        str(output_file)
    ]

    log.info("🎬 FFmpeg stitching...")
    subprocess.run(cmd, check=True)
    concat_file.unlink(missing_ok=True)

    size_mb = output_file.stat().st_size / (1024 * 1024)
    log.info(f"  ✓ Video ready: {output_file.name}  ({size_mb:.1f} MB)")
    return output_file

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 7 — YOUTUBE UPLOAD
# ═══════════════════════════════════════════════════════════════════════════════
def upload_to_youtube(video_path: Path, metadata_path: Path, config: dict, log) -> str:
    try:
        from googleapiclient.discovery import build
        from googleapiclient.http import MediaFileUpload
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
    except ImportError:
        log.warning("⚠ YouTube upload skipped — run: pip install google-api-python-client google-auth-oauthlib")
        return None

    meta        = json.loads(metadata_path.read_text())
    creds_file  = SCRIPT_DIR / "youtube_client_secrets.json"
    token_file  = SCRIPT_DIR / "youtube_token.json"
    SCOPES      = ["https://www.googleapis.com/auth/youtube.upload"]

    creds = None
    if token_file.exists():
        creds = Credentials.from_authorized_user_file(str(token_file), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not creds_file.exists():
                log.error("❌ youtube_client_secrets.json not found — see setup guide in pipeline/")
                return None
            flow  = InstalledAppFlow.from_client_secrets_file(str(creds_file), SCOPES)
            creds = flow.run_local_server(port=0)
        token_file.write_text(creds.to_json())

    yt      = build("youtube", "v3", credentials=creds)
    title   = meta.get("youtube_titles", [""])[0] or meta.get("selected_topic", "Daily Deep Dive")
    desc    = meta.get("youtube_description", "")
    chapters = meta.get("youtube_chapters", [])
    if chapters:
        desc += "\n\n⏱ CHAPTERS:\n" + "\n".join(chapters)

    body = {
        "snippet": {
            "title":           title[:100],
            "description":     desc[:5000],
            "tags":            meta.get("youtube_tags", [])[:30],
            "categoryId":      "25",
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus":          config.get("upload_privacy", "private"),
            "selfDeclaredMadeForKids": False,
        }
    }

    log.info(f"📺 Uploading: \"{title}\"")
    media    = MediaFileUpload(str(video_path), mimetype="video/mp4", resumable=True)
    request  = yt.videos().insert(part=",".join(body.keys()), body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            log.info(f"  Upload: {int(status.progress() * 100)}%")

    vid_id  = response["id"]
    vid_url = f"https://youtube.com/watch?v={vid_id}"
    log.info(f"  ✓ Live: {vid_url}")

    # Upload thumbnail
    thumb = video_path.parent / "thumbnail.png"
    if thumb.exists():
        try:
            yt.thumbnails().set(
                videoId=vid_id,
                media_body=MediaFileUpload(str(thumb), mimetype="image/png")
            ).execute()
            log.info("  ✓ Thumbnail set")
        except Exception as e:
            log.warning(f"  ⚠ Thumbnail upload failed: {e}")

    return vid_url

# ═══════════════════════════════════════════════════════════════════════════════
# STEP 8 — HTML STATUS DASHBOARD
# ═══════════════════════════════════════════════════════════════════════════════
def generate_dashboard(daily_dir: Path, analysis: dict, status: dict, config: dict) -> Path:
    topic     = analysis.get("selected_topic", "Today's Topic")
    titles    = analysis.get("youtube_titles", ["—", "—", "—"])
    date_str  = daily_dir.name
    channel   = config.get("channel_name", "your-project-name")

    fs = {k: (daily_dir / k).exists() for k in
          ["research.md", "thumbnail.png", "infographic.png",
           "notebooklm_prompt.txt", "audio.mp3", "final_video.mp4"]}
    slides_ok = (daily_dir / "slides").exists()

    def row(label, ok, link_name=None):
        icon  = "✅" if ok else "⏳"
        color = "#00D4AA" if ok else "#888"
        href  = (f'<a href="file://{daily_dir / (link_name or label)}" '
                 f'style="color:#00D4AA">{label}</a>') if ok and link_name else label
        return f'<tr><td style="padding:6px 8px;font-size:15px">{icon}</td>' \
               f'<td style="color:{color};padding:6px 8px">{href}</td></tr>'

    prompt_raw = ""
    pt = daily_dir / "notebooklm_prompt.txt"
    if pt.exists():
        prompt_raw = pt.read_text()[:1200].replace("`", "'").replace("\\", "/")

    title_rows = "".join(f'<p style="padding:5px 0;color:#eee">▶ {t}</p>' for t in titles)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="refresh" content="30">
<title>{channel} Pipeline — {date_str}</title>
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#0D1B2A;color:#fff;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;padding:28px;max-width:1200px;margin:0 auto}}
h1{{color:#00D4AA;font-size:26px;margin-bottom:4px}}
.sub{{color:#64829F;font-size:14px;margin-bottom:28px}}
.card{{background:#162535;border-radius:12px;padding:22px;margin-bottom:18px;border-left:4px solid #00D4AA}}
.card h3{{color:#00D4AA;font-size:12px;text-transform:uppercase;letter-spacing:1px;margin-bottom:14px}}
.topic{{font-size:22px;font-weight:700;margin-bottom:6px}}
.hook{{color:#FFC800;font-style:italic;font-size:14px;line-height:1.5}}
.grid{{display:grid;grid-template-columns:1fr 1fr;gap:18px}}
@media(max-width:860px){{.grid{{grid-template-columns:1fr}}}}
.step{{background:#1e3448;border-radius:8px;padding:14px;margin-bottom:10px}}
.step-title{{font-weight:700;margin-bottom:6px;font-size:15px}}
.step-desc{{color:#aaa;font-size:13px;line-height:1.55}}
.btn{{display:inline-block;background:#00D4AA;color:#0D1B2A;padding:8px 18px;border-radius:7px;
      text-decoration:none;font-weight:700;margin-top:8px;font-size:13px;cursor:pointer;border:none}}
pre{{background:#0a1520;padding:14px;border-radius:8px;font-size:12px;
     overflow:auto;color:#ccc;white-space:pre-wrap;max-height:220px}}
table{{width:100%;border-collapse:collapse}}
</style>
</head>
<body>
<h1>⚡ {channel} Daily Pipeline</h1>
<div class="sub">{date_str} · Auto-refreshes every 30s</div>

<div class="card">
  <h3>Today's Topic</h3>
  <div class="topic">{topic}</div>
  <div class="hook">"{analysis.get('hook','')}"</div>
</div>

<div class="grid">
  <div class="card">
    <h3>📁 File Status</h3>
    <table>
      {row("research.md",            fs["research.md"],           "research.md")}
      {row("slides/ folder",         slides_ok)}
      {row("thumbnail.png",          fs["thumbnail.png"],         "thumbnail.png")}
      {row("infographic.png",        fs["infographic.png"],       "infographic.png")}
      {row("notebooklm_prompt.txt",  fs["notebooklm_prompt.txt"])}
      {row("audio.mp3 ← drop here", fs["audio.mp3"])}
      {row("final_video.mp4 ✨",     fs["final_video.mp4"],       "final_video.mp4")}
    </table>
  </div>

  <div class="card">
    <h3>📋 Your 4-Step Checklist</h3>
    <div class="step">
      <div class="step-title">✅ Step 1 — Pipeline ran</div>
      <div class="step-desc">Research, slides, thumbnail, infographic auto-generated.</div>
    </div>
    <div class="step">
      <div class="step-title">{"✅" if fs["audio.mp3"] else "👉"} Step 2 — Generate Podcast Audio</div>
      <div class="step-desc">Open NotebookLM → paste prompt below → Generate Audio → download MP3</div>
      <a href="https://notebooklm.google.com" target="_blank" class="btn">Open NotebookLM →</a>
    </div>
    <div class="step">
      <div class="step-title">{"✅" if fs["final_video.mp4"] else "🔄"} Step 3 — Auto-Stitch</div>
      <div class="step-desc">
        {"🎉 Video is ready!" if fs["final_video.mp4"]
         else "Drop audio.mp3 into today's folder → watchdog auto-stitches within 60s"}
      </div>
    </div>
    <div class="step">
      <div class="step-title">{"✅" if status.get("uploaded") else "📺"} Step 4 — Upload</div>
      <div class="step-desc">
        {"Uploaded!" if status.get("uploaded")
         else "python pipeline.py --upload   (or set auto_upload: true in config)"}
      </div>
    </div>
  </div>
</div>

<div class="card">
  <h3>🎬 YouTube Title Options (pick one)</h3>
  {title_rows}
</div>

<div class="card">
  <h3>🎙 NotebookLM Prompt — Copy &amp; Paste</h3>
  <pre id="prompt">{prompt_raw}</pre>
  <button class="btn" onclick="navigator.clipboard.writeText(document.getElementById('prompt').innerText)">
    📋 Copy Prompt
  </button>
</div>

<div class="card">
  <h3>📂 Today's Folder</h3>
  <p style="color:#64829F;font-size:13px;margin-bottom:10px">{daily_dir}</p>
  <a href="file://{daily_dir}" class="btn">Open Folder →</a>
</div>
</body></html>"""

    out = daily_dir / "dashboard.html"
    out.write_text(html)
    return out

# ═══════════════════════════════════════════════════════════════════════════════
# PERFORMANCE LOGGER
# ═══════════════════════════════════════════════════════════════════════════════
def log_performance(date_str: str, analysis: dict):
    data = json.loads(PERF_FILE.read_text()) if PERF_FILE.exists() else {}
    data[date_str] = {
        "topic":      analysis.get("selected_topic"),
        "title_used": analysis.get("youtube_titles", [""])[0],
        "tags":       analysis.get("youtube_tags", [])[:5],
        "views_7d":   None,    # fill in weekly for feedback loop
        "views_30d":  None,
        "ctr":        None,
        "notes":      ""
    }
    PERF_FILE.write_text(json.dumps(data, indent=2))

# ═══════════════════════════════════════════════════════════════════════════════
# MAIN PIPELINE
# ═══════════════════════════════════════════════════════════════════════════════
def run_pipeline(config: dict, date_str: str):
    daily_dir = DAILY_BASE / date_str
    daily_dir.mkdir(parents=True, exist_ok=True)
    (daily_dir / "slides").mkdir(exist_ok=True)

    if already_ran_today(daily_dir):
        print(f"ℹ️  Pipeline already ran for {date_str}. Delete {daily_dir}/metadata.json to re-run.")
        subprocess.Popen(["open", str(daily_dir / "dashboard.html")])
        return

    log = setup_logging(daily_dir)
    log.info(f"\n{'='*52}\n🚀 your-project-name Pipeline — {date_str}\n{'='*52}")
    status = {}

    try:
        log.info("\n── STEP 1  RSS RESEARCH ─────────────────────")
        topics = fetch_rss_topics(config, log)

        log.info("\n── STEP 2  TOPIC ANALYSIS ───────────────────")
        analysis = analyze_topics(topics, config, log)
        (daily_dir / "metadata.json").write_text(json.dumps(analysis, indent=2))

        log.info("\n── STEP 3  DEEP RESEARCH ────────────────────")
        research = deep_research(analysis, topics, config, log)
        (daily_dir / "research.md").write_text(
            f"# {analysis['selected_topic']}\n*{date_str}*\n\n{research}"
        )

        log.info("\n── STEP 4  GENERATING VISUALS ───────────────")
        generate_slides(analysis, config, daily_dir, log)
        generate_thumbnail(analysis, config, daily_dir, log)
        generate_infographic(analysis, config, daily_dir, log)

        log.info("\n── STEP 5  NOTEBOOKLM PROMPT ────────────────")
        generate_notebooklm_prompt(analysis, research, config, daily_dir, log)

        log.info("\n── STEP 6  DASHBOARD ────────────────────────")
        dash = generate_dashboard(daily_dir, analysis, status, config)
        log_performance(date_str, analysis)

        log.info(f"\n{'='*52}")
        log.info("✅ Pipeline complete!")
        log.info(f"📂 {daily_dir}")
        log.info("🎙 Next: Open NotebookLM → paste prompt → download audio.mp3")
        log.info("🔄 Drop audio.mp3 in folder → watchdog auto-stitches")
        log.info(f"{'='*52}\n")

        subprocess.Popen(["open", str(dash)])

    except Exception as e:
        log.error(f"\n❌ Pipeline failed: {e}", exc_info=True)
        raise

# ═══════════════════════════════════════════════════════════════════════════════
# ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════════
def main():
    parser = argparse.ArgumentParser(description="your-project-name YouTube Pipeline")
    parser.add_argument("--stitch", action="store_true", help="FFmpeg stitch video")
    parser.add_argument("--upload", action="store_true", help="Upload to YouTube")
    parser.add_argument("--date",   default=None,        help="YYYY-MM-DD (default: today)")
    parser.add_argument("--batch",  type=int, default=1, help="Generate N days of content")
    args   = parser.parse_args()
    config = load_config()
    date_str = args.date or datetime.date.today().isoformat()

    if args.stitch or args.upload:
        daily_dir = DAILY_BASE / date_str
        if not daily_dir.exists():
            print(f"❌ No folder for {date_str}")
            sys.exit(1)
        log = setup_logging(daily_dir)
        if args.stitch:
            out = stitch_video(daily_dir, log)
            subprocess.Popen(["open", str(daily_dir)])
        if args.upload:
            meta = daily_dir / "metadata.json"
            vid  = daily_dir / "final_video.mp4"
            if not vid.exists():
                print("❌ final_video.mp4 not found. Run --stitch first.")
                sys.exit(1)
            url = upload_to_youtube(vid, meta, config, log)
            if url:
                print(f"✅ Uploaded: {url}")
        return

    base = datetime.date.fromisoformat(date_str)
    for i in range(args.batch):
        d = (base + datetime.timedelta(days=i)).isoformat()
        if args.batch > 1:
            print(f"\n{'='*52}\nBatch {i+1}/{args.batch} — {d}\n{'='*52}")
        run_pipeline(config, d)
        if i < args.batch - 1:
            time.sleep(3)

if __name__ == "__main__":
    main()
