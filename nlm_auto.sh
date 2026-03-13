#!/bin/bash
# =============================================================================
# nlm_auto.sh — Fully Automated NotebookLM Audio Pipeline
# your-project-nameAI — Faceless YouTube Channel
# =============================================================================
# Usage:
#   ./pipeline/nlm_auto.sh YYYY-MM-DD
#   ./pipeline/nlm_auto.sh YYYY-MM-DD "Custom Video Title"
#   ./pipeline/nlm_auto.sh YYYY-MM-DD "" debate   # force debate format
#
# What it does:
#   1. Reads sources from daily/DATE/notebooklm_sources.txt
#   2. Extracts audio prompt from daily/DATE/PROMPTS.md (Section 1)
#   3. Auto-detects format: debate (2+ featured_persons) or deep-dive
#   4. Creates NLM notebook → adds all sources → generates audio
#   5. Waits automatically (--wait flag, no polling loop)
#   6. Downloads audio.mp3 to daily/DATE/audio.mp3
#
# Requirements:
#   - notebooklm-py installed: /opt/homebrew/bin/notebooklm
#   - Auth stored at: ~/.notebooklm/storage_state.json
#   - If auth expired, run: notebooklm login
# =============================================================================

set -e

# ── Config ──────────────────────────────────────────────────────────────────
NLM=$(which notebooklm 2>/dev/null || ls /opt/homebrew/bin/notebooklm 2>/dev/null | head -1 || echo "notebooklm")
DATE="${1:-$(date +%Y-%m-%d)}"
FORCE_TITLE="${2:-}"
FORCE_FORMAT="${3:-}"

# Script location → derive base dir (Faceless YouTube Channel/)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BASE_DIR="$(dirname "$SCRIPT_DIR")"

DAILY_DIR="$BASE_DIR/daily/$DATE"
SOURCES_FILE="$DAILY_DIR/notebooklm_sources.txt"
PROMPTS_FILE="$DAILY_DIR/PROMPTS.md"
METADATA_FILE="$DAILY_DIR/metadata.json"
OUTPUT="$DAILY_DIR/audio.mp3"

# ── Preflight checks ─────────────────────────────────────────────────────────
echo ""
echo "╔═══════════════════════════════════════════════════╗"
echo "║     your-project-nameAI — NotebookLM Auto Pipeline       ║"
echo "╚═══════════════════════════════════════════════════╝"
echo ""

if [ ! -f "$NLM" ]; then
  echo "❌ notebooklm CLI not found at $NLM"
  echo "   Run: /opt/homebrew/bin/python3.11 -m pip install 'notebooklm-py[browser]'"
  exit 1
fi

if [ ! -f "$HOME/.notebooklm/storage_state.json" ]; then
  echo "❌ Not authenticated — run: notebooklm login"
  exit 1
fi

if [ ! -d "$DAILY_DIR" ]; then
  echo "❌ Daily folder not found: $DAILY_DIR"
  echo "   Run pipeline.py first to generate metadata"
  exit 1
fi

if [ ! -f "$SOURCES_FILE" ]; then
  echo "❌ Missing sources file: $SOURCES_FILE"
  echo "   Run generate_visuals.py first to create notebooklm_sources.txt"
  exit 1
fi

# ── Read video title from metadata.json ──────────────────────────────────────
if [ -n "$FORCE_TITLE" ]; then
  TITLE="$FORCE_TITLE"
elif [ -f "$METADATA_FILE" ]; then
  TITLE=$(python3 -c "
import json, sys
try:
    d = json.load(open('$METADATA_FILE'))
    print(d.get('topic', 'your-project-nameAI — $DATE'))
except:
    print('your-project-nameAI — $DATE')
" 2>/dev/null)
else
  TITLE="your-project-nameAI — $DATE"
fi

# ── Auto-detect format: debate for VS-style (2+ featured_persons) ────────────
if [ -n "$FORCE_FORMAT" ]; then
  FORMAT="$FORCE_FORMAT"
elif [ -f "$METADATA_FILE" ]; then
  PERSONS_COUNT=$(python3 -c "
import json, sys
try:
    d = json.load(open('$METADATA_FILE'))
    print(len(d.get('featured_persons', [])))
except:
    print(1)
" 2>/dev/null)
  if [ "${PERSONS_COUNT:-1}" -ge 2 ]; then
    FORMAT="debate"
    echo "🔥 VS-style topic detected ($PERSONS_COUNT featured persons) → using 'debate' format"
  else
    FORMAT="deep-dive"
  fi
else
  FORMAT="deep-dive"
fi

# ── Extract audio prompt from PROMPTS.md Section 1 ───────────────────────────
AUDIO_PROMPT=""
if [ -f "$PROMPTS_FILE" ]; then
  # Extract content under Section 1 (stops at Section 2 or next ##)
  AUDIO_PROMPT=$(awk '
    /^#+ *(SECTION 1|Section 1|🎙|AUDIO OVERVIEW|Audio Overview|AUDIO PROMPT)/ { found=1; next }
    found && /^#+ *(SECTION [2-9]|Section [2-9]|##)/ { exit }
    found && /^---/ { exit }
    found && NF { print }
  ' "$PROMPTS_FILE" | grep -v "^\`\`\`" | tr '\n' ' ' | sed 's/  */ /g' | xargs 2>/dev/null || echo "")

  if [ -n "$AUDIO_PROMPT" ]; then
    echo "📋 Audio prompt loaded from PROMPTS.md (${#AUDIO_PROMPT} chars)"
  else
    echo "⚠️  No Section 1 prompt found in PROMPTS.md — NLM will use default"
  fi
fi

# ── Print summary ─────────────────────────────────────────────────────────────
SOURCE_COUNT=$(grep -c "^https\?://" "$SOURCES_FILE" 2>/dev/null || echo "?")
echo ""
echo "📅 Date:    $DATE"
echo "📝 Title:   $TITLE"
echo "🎙️  Format:  $FORMAT  |  Length: long"
echo "🔗 Sources: $SOURCE_COUNT URLs"
echo "📁 Output:  $OUTPUT"
echo ""

# ── Step 1: Create notebook ───────────────────────────────────────────────────
echo "━━━ Step 1: Create Notebook ━━━"
NB_FULL_TITLE="your-project-nameAI — $DATE — $TITLE"
NB_OUTPUT=$($NLM create "$NB_FULL_TITLE" 2>&1)
NB_ID=$(echo "$NB_OUTPUT" | grep -oE '[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}' | head -1)

if [ -z "$NB_ID" ]; then
  echo "❌ Failed to create notebook"
  echo "   Output was: $NB_OUTPUT"
  exit 1
fi
echo "✅ Notebook created: $NB_ID"

# ── Step 2: Set active notebook context ──────────────────────────────────────
$NLM use "$NB_ID"

# ── Step 3: Add all sources ───────────────────────────────────────────────────
echo ""
echo "━━━ Step 2: Add Sources ━━━"
ADDED=0
FAILED=0

while IFS= read -r url; do
  # Skip blank lines and comment lines
  [[ -z "$url" || "$url" == \#* ]] && continue

  if $NLM source add "$url" > /dev/null 2>&1; then
    echo "  ✓ $url"
    ((ADDED++)) || true
  else
    echo "  ✗ SKIP (failed): $url"
    ((FAILED++)) || true
  fi
done < "$SOURCES_FILE"

echo "   Added: $ADDED | Skipped: $FAILED"

if [ "$ADDED" -eq 0 ]; then
  echo "❌ No sources added successfully — aborting"
  exit 1
fi

# ── Step 4: Generate audio (no-wait — avoids 300s timeout) ───────────────────
echo ""
echo "━━━ Step 3: Generate Audio ━━━"
echo "⏳ Submitting generation request to NotebookLM..."
echo ""

if [ -n "$AUDIO_PROMPT" ]; then
  $NLM generate audio "$AUDIO_PROMPT" --format "$FORMAT" --length long --no-wait
else
  $NLM generate audio --format "$FORMAT" --length long --no-wait
fi

echo ""
echo "✅ Generation job submitted. NotebookLM is now processing..."
echo "   Long-form audio takes 8–15 minutes. Polling every 90s (max 20 min)."
echo ""

# ── Step 5: Poll + download (retry up to 15× every 90s = 22.5 min max) ───────
echo "━━━ Step 4: Wait & Download ━━━"
MAX_ATTEMPTS=15
ATTEMPT=0
DOWNLOAD_OK=0

while [ $ATTEMPT -lt $MAX_ATTEMPTS ]; do
  ATTEMPT=$((ATTEMPT + 1))
  ELAPSED_MIN=$(( (ATTEMPT - 1) * 90 / 60 ))

  echo "⏳ [Attempt $ATTEMPT/$MAX_ATTEMPTS — ~${ELAPSED_MIN}min elapsed] Trying download..."

  if $NLM download audio "$OUTPUT" --force > /dev/null 2>&1; then
    if [ -f "$OUTPUT" ] && [ -s "$OUTPUT" ]; then
      DOWNLOAD_OK=1
      break
    fi
  fi

  if [ $ATTEMPT -lt $MAX_ATTEMPTS ]; then
    echo "   Not ready yet — waiting 90s..."
    sleep 90
  fi
done

if [ "$DOWNLOAD_OK" -ne 1 ]; then
  echo ""
  echo "⚠️  Audio not downloaded after ${MAX_ATTEMPTS} attempts (~22 min)."
  echo "   NLM may still be processing, or the session expired."
  echo ""
  echo "   ➜  Manual retry:"
  echo "      notebooklm use $NB_ID"
  echo "      notebooklm download audio "$OUTPUT" --force"
  echo ""
  echo "   Or: bash pipeline/download_audio.sh $NB_ID $DATE"
  exit 1
fi

# ── Done ──────────────────────────────────────────────────────────────────────
if [ -f "$OUTPUT" ]; then
  SIZE=$(du -sh "$OUTPUT" | cut -f1)
  DURATION=$(python3 -c "
import os
# rough estimate: MP3 ~128kbps → 1MB ≈ 1 min
size_mb = os.path.getsize('$OUTPUT') / 1024 / 1024
print(f'~{size_mb:.0f} min (est.)')
" 2>/dev/null || echo "")

  echo ""
  echo "╔═══════════════════════════════════════════════════╗"
  echo "║  ✅  AUDIO READY                                   ║"
  echo "╚═══════════════════════════════════════════════════╝"
  echo ""
  echo "   File:     $OUTPUT"
  echo "   Size:     $SIZE  $DURATION"
  echo "   Format:   $FORMAT"
  echo ""
  echo "   Next step: say 'STITCH NOW $DATE' to Claude"
  echo ""
else
  echo ""
  echo "❌ Download failed — file not at expected path: $OUTPUT"
  echo "   Try manually: notebooklm download audio $OUTPUT --force"
  exit 1
fi
