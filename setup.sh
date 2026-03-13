#!/usr/bin/env bash
# ============================================================
#  your-project-name Faceless YouTube Pipeline — One-Time Setup
#  Run once:  bash setup.sh
# ============================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CHANNEL_DIR="$(dirname "$SCRIPT_DIR")"
DAILY_DIR="$CHANNEL_DIR/daily"
ARCHIVE_DIR="$CHANNEL_DIR/archive"
FONTS_DIR="$SCRIPT_DIR/fonts"
CONFIG_FILE="$SCRIPT_DIR/config.json"
PIPELINE_PY="$SCRIPT_DIR/pipeline.py"
WATCHDOG_PY="$SCRIPT_DIR/watchdog_stitch.py"
PLIST_NAME="com.your-project-name.youtube-pipeline"
PLIST_PATH="$HOME/Library/LaunchAgents/$PLIST_NAME.plist"
LOG_DIR="/tmp"

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

ok()   { echo -e "${GREEN}✅  $*${NC}"; }
warn() { echo -e "${YELLOW}⚠️   $*${NC}"; }
err()  { echo -e "${RED}❌  $*${NC}"; }
info() { echo -e "${CYAN}ℹ️   $*${NC}"; }
hdr()  { echo -e "\n${BOLD}═══ $* ═══${NC}"; }

# ── Banner ────────────────────────────────────────────────────────────────────
echo -e "${BOLD}${CYAN}"
cat << 'BANNER'
   _    _       _          ___                    _
  / \  | |_ __ | |__  __ _/ _ \ _   _  __ _ _ __ | |_
 / _ \ | | '_ \| '_ \/ _` | | | | | | |/ _` | '_ \| __|
/ ___ \| | |_) | | | | (_| | |_| | |_| | (_| | | | | |_
/_/   \_\_| .__/|_| |_\__,_|\__\_\\__,_|\__,_|_| |_|\__|
          |_|       YouTube Pipeline Setup
BANNER
echo -e "${NC}"
info "Setting up your-project-name Faceless YouTube Pipeline..."
echo ""

# ── 1. Create directory structure ─────────────────────────────────────────────
hdr "Step 1: Directory Structure"
mkdir -p "$DAILY_DIR" "$ARCHIVE_DIR" "$FONTS_DIR"
ok "Created: daily/, archive/, pipeline/fonts/"

# ── 2. Check Python 3 ─────────────────────────────────────────────────────────
hdr "Step 2: Python 3 Check"
if command -v python3 &>/dev/null; then
    PY_VER=$(python3 --version 2>&1)
    ok "Found: $PY_VER"
    PYTHON_CMD="python3"
else
    err "Python 3 not found. Install: brew install python3"
    exit 1
fi

# ── 3. Install Python packages ─────────────────────────────────────────────────
hdr "Step 3: Python Packages"
info "Installing required packages..."

pip_install() {
    local pkg="$1"
    $PYTHON_CMD -m pip install "$pkg" --break-system-packages -q 2>/dev/null || \
    $PYTHON_CMD -m pip install "$pkg" -q 2>/dev/null || \
    warn "  Could not auto-install $pkg — install manually if needed"
}

pip_install "feedparser"
pip_install "anthropic"
pip_install "Pillow"
pip_install "watchdog"
pip_install "google-api-python-client"
pip_install "google-auth-oauthlib"
pip_install "google-auth-httplib2"
pip_install "requests"

ok "Python packages installed"

# ── 4. Check / Install FFmpeg ─────────────────────────────────────────────────
hdr "Step 4: FFmpeg"
if command -v ffmpeg &>/dev/null; then
    FF_VER=$(ffmpeg -version 2>&1 | head -1)
    ok "Found: $FF_VER"
else
    warn "FFmpeg not found."
    if command -v brew &>/dev/null; then
        info "Installing FFmpeg via Homebrew (may take a few minutes)..."
        brew install ffmpeg
        ok "FFmpeg installed"
    else
        err "Homebrew not found. Install FFmpeg manually:"
        err "  /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
        err "  brew install ffmpeg"
        warn "Continuing — video stitching will fail until FFmpeg is installed."
    fi
fi

# ── 5. Download Fonts ─────────────────────────────────────────────────────────
hdr "Step 5: Fonts (NotoSans)"

download_font() {
    local NAME="$1"
    local URL="$2"
    local DEST="$FONTS_DIR/$NAME"
    if [ -f "$DEST" ]; then
        info "  Already exists: $NAME"
        return
    fi
    info "  Downloading: $NAME"
    if curl -fsSL --connect-timeout 10 "$URL" -o "$DEST" 2>/dev/null; then
        ok "  Downloaded: $NAME ($(du -h "$DEST" | cut -f1))"
    else
        warn "  Could not download $NAME — system font fallback will be used"
    fi
}

# Inter from Google Fonts (clean, modern, great for video slides)
download_font "Inter-Regular.ttf" \
    "https://github.com/rsms/inter/releases/download/v4.0/Inter-4.0.zip" 

# Fallback: NotoSans direct TTF
download_font "NotoSans-Regular.ttf" \
    "https://raw.githubusercontent.com/notofonts/latin-greek-cyrillic/main/fonts/NotoSans/unhinted/ttf/NotoSans-Regular.ttf"
download_font "NotoSans-Bold.ttf" \
    "https://raw.githubusercontent.com/notofonts/latin-greek-cyrillic/main/fonts/NotoSans/unhinted/ttf/NotoSans-Bold.ttf"

ok "Font downloads complete (pipeline has 6-level fallback chain)"

# ── 6. Validate config.json ───────────────────────────────────────────────────
hdr "Step 6: Config Validation"
if [ ! -f "$CONFIG_FILE" ]; then
    err "config.json not found at: $CONFIG_FILE"
    exit 1
fi

API_KEY=$($PYTHON_CMD -c "
import json
try:
    cfg = json.load(open('$CONFIG_FILE'))
    print(cfg.get('anthropic_api_key',''))
except: print('')
" 2>/dev/null || echo "")

if [[ "$API_KEY" == "YOUR_ANTHROPIC_API_KEY_HERE" || -z "$API_KEY" ]]; then
    warn "ANTHROPIC API KEY NOT SET"
    warn "Edit: $CONFIG_FILE"
    warn "Set:  \"anthropic_api_key\": \"sk-ant-...\""
else
    ok "Anthropic API key found (${API_KEY:0:12}...)"
fi

LAUNCH_HOUR=$($PYTHON_CMD -c "import json; cfg=json.load(open('$CONFIG_FILE')); print(cfg.get('launch_hour',7))" 2>/dev/null || echo "7")
LAUNCH_MIN=$($PYTHON_CMD  -c "import json; cfg=json.load(open('$CONFIG_FILE')); print(cfg.get('launch_minute',30))" 2>/dev/null || echo "30")

# ── 7. Install macOS LaunchAgent ──────────────────────────────────────────────
hdr "Step 7: macOS LaunchAgent"
mkdir -p "$HOME/Library/LaunchAgents"

cat > "$PLIST_PATH" << PLIST_EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>${PLIST_NAME}</string>

    <key>ProgramArguments</key>
    <array>
        <string>${PYTHON_CMD}</string>
        <string>${PIPELINE_PY}</string>
    </array>

    <key>WorkingDirectory</key>
    <string>${SCRIPT_DIR}</string>

    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>${LAUNCH_HOUR}</integer>
        <key>Minute</key>
        <integer>${LAUNCH_MIN}</integer>
    </dict>

    <key>RunAtLoad</key>
    <false/>

    <key>StandardOutPath</key>
    <string>${LOG_DIR}/your-project-name-pipeline.log</string>

    <key>StandardErrorPath</key>
    <string>${LOG_DIR}/your-project-name-pipeline-error.log</string>

    <key>EnvironmentVariables</key>
    <dict>
        <key>PATH</key>
        <string>/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin</string>
        <key>HOME</key>
        <string>${HOME}</string>
    </dict>
</dict>
</plist>
PLIST_EOF

# Load / reload LaunchAgent
launchctl unload "$PLIST_PATH" 2>/dev/null || true
if launchctl load "$PLIST_PATH" 2>/dev/null; then
    ok "LaunchAgent installed — pipeline runs daily at ${LAUNCH_HOUR}:$(printf '%02d' $LAUNCH_MIN)"
else
    warn "Could not load LaunchAgent. Run manually when ready:"
    warn "  launchctl load '$PLIST_PATH'"
fi

# ── 8. Start Watchdog (background) ───────────────────────────────────────────
hdr "Step 8: Watchdog Service"
pkill -f "watchdog_stitch.py" 2>/dev/null && info "Stopped existing watchdog" || true
sleep 1

nohup $PYTHON_CMD "$WATCHDOG_PY" > "$LOG_DIR/your-project-name-watchdog.log" 2>&1 &
WATCHDOG_PID=$!
sleep 2

if kill -0 "$WATCHDOG_PID" 2>/dev/null; then
    ok "Watchdog started (PID: $WATCHDOG_PID)"
    info "  Monitoring: $DAILY_DIR"
    info "  Log: tail -f $LOG_DIR/your-project-name-watchdog.log"
else
    warn "Watchdog may have failed — check: $LOG_DIR/your-project-name-watchdog.log"
fi

# ── 9. Import Verification ────────────────────────────────────────────────────
hdr "Step 9: Import Verification"
$PYTHON_CMD - << 'PYEOF'
import sys
checks = [
    ("feedparser",       "feedparser"),
    ("anthropic",        "anthropic"),
    ("PIL (Pillow)",     "PIL"),
    ("watchdog",         "watchdog"),
    ("google.oauth2",    "google.oauth2"),
    ("googleapiclient",  "googleapiclient"),
    ("requests",         "requests"),
]
all_ok = True
for label, mod in checks:
    try:
        __import__(mod)
        print(f"  \033[0;32m✅  {label}\033[0m")
    except ImportError:
        print(f"  \033[0;31m❌  {label}  ← pip install {mod.split('.')[0]} --break-system-packages\033[0m")
        all_ok = False
sys.exit(0 if all_ok else 1)
PYEOF
IMPORT_OK=$?
[ $IMPORT_OK -eq 0 ] && ok "All imports OK" || warn "Fix failing imports above, then re-run setup.sh"

# ── 10. YouTube OAuth Instructions ───────────────────────────────────────────
hdr "Step 10: YouTube OAuth (one-time)"
echo ""
echo "  To enable YouTube auto-upload:"
echo ""
echo "  1. https://console.cloud.google.com/  →  New Project"
echo "  2. APIs & Services  →  Enable  →  'YouTube Data API v3'"
echo "  3. Credentials  →  Create  →  OAuth 2.0  →  Desktop App"
echo "  4. Download JSON  →  rename to 'client_secrets.json'"
echo "  5. Move to: $SCRIPT_DIR/client_secrets.json"
echo ""
echo "  First --upload run opens browser for Google login."
echo "  Token saved to: $SCRIPT_DIR/youtube_token.json (~1 year validity)"
echo ""

if [ -f "$SCRIPT_DIR/client_secrets.json" ]; then
    ok "client_secrets.json found — YouTube upload is ready!"
else
    info "client_secrets.json not yet added — upload will be skipped until added."
fi

# ── Final Summary ─────────────────────────────────────────────────────────────
echo ""
echo -e "${BOLD}${GREEN}╔════════════════════════════════════════════╗"
echo -e "║   🚀  your-project-name Pipeline Ready!           ║"
echo -e "╚════════════════════════════════════════════╝${NC}"
echo ""
echo -e "${BOLD}Commands:${NC}"
echo "  Test full pipeline now:"
echo "    python3 $PIPELINE_PY"
echo ""
echo "  Stitch video only (after dropping audio.mp3):"
echo "    python3 $PIPELINE_PY --stitch --date \$(date +%Y-%m-%d)"
echo ""
echo "  Upload to YouTube (after stitch):"
echo "    python3 $PIPELINE_PY --upload --date \$(date +%Y-%m-%d)"
echo ""
echo "  Watch logs:"
echo "    tail -f /tmp/your-project-name-watchdog.log"
echo "    tail -f /tmp/your-project-name-pipeline.log"
echo ""
echo -e "${BOLD}Your daily 8-min workflow:${NC}"
echo "  7:30 AM  → Pipeline auto-runs (research + slides + NLM prompt)"
echo "  ~8:00 AM → Open NotebookLM → paste prompt → Generate Audio"
echo "  ~8:05 AM → Download MP3 → drop into daily/\$(date +%Y-%m-%d)/"
echo "  ~8:06 AM → Watchdog auto-stitches final_video.mp4 ✅"
echo "  ~8:10 AM → Upload to YouTube + paste pre-written metadata 🚀"
echo ""

if [[ "$API_KEY" == "YOUR_ANTHROPIC_API_KEY_HERE" || -z "$API_KEY" ]]; then
echo -e "  ${RED}${BOLD}⚠️  REMINDER: Add your Anthropic API key to config.json first!${NC}"
echo "     $CONFIG_FILE"
echo ""
fi
