#!/bin/bash
# ═══════════════════════════════════════════════════════════
# download_audio.sh — Retry audio download for existing NLM notebook
# ═══════════════════════════════════════════════════════════
# Usage:
#   bash pipeline/download_audio.sh NOTEBOOK_ID YYYY-MM-DD
#
# Example (today's run that timed out):
#   bash pipeline/download_audio.sh 2f870828-02e9-433c-b000-035293fd044f 2026-02-27
#
# What it does:
#   1. Sets the active notebook context to the given ID
#   2. Retries download every 60s up to 20 attempts
#   3. Saves to daily/DATE/audio.mp3
# ═══════════════════════════════════════════════════════════

NB_ID="${1:?Usage: bash pipeline/download_audio.sh NOTEBOOK_ID YYYY-MM-DD}"
DATE="${2:?Usage: bash pipeline/download_audio.sh NOTEBOOK_ID YYYY-MM-DD}"

NLM=$(which notebooklm 2>/dev/null || echo "/opt/homebrew/bin/notebooklm")

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
BASE_DIR="$(dirname "$SCRIPT_DIR")"
OUTPUT="$BASE_DIR/daily/$DATE/audio.mp3"

echo ""
echo "╔══════════════════════════════════════════════════════╗"
echo "║   your-name.AI — Audio Download Retry                  ║"
echo "╚══════════════════════════════════════════════════════╝"
echo ""
echo "📓 Notebook: $NB_ID"
echo "📅 Date:     $DATE"
echo "💾 Output:   $OUTPUT"
echo ""

# Set notebook context
echo "🔗 Setting notebook context..."
$NLM use "$NB_ID"

# Retry loop
MAX_ATTEMPTS=20
ATTEMPT=0
DOWNLOAD_OK=0

while [ $ATTEMPT -lt $MAX_ATTEMPTS ]; do
  ATTEMPT=$((ATTEMPT + 1))
  ELAPSED_MIN=$(( (ATTEMPT - 1) * 60 / 60 ))

  echo "⏳ [Attempt $ATTEMPT/$MAX_ATTEMPTS — ~${ELAPSED_MIN}min elapsed] Trying download..."

  if $NLM download audio "$OUTPUT" --force > /dev/null 2>&1; then
    if [ -f "$OUTPUT" ] && [ -s "$OUTPUT" ]; then
      DOWNLOAD_OK=1
      break
    fi
  fi

  if [ $ATTEMPT -lt $MAX_ATTEMPTS ]; then
    echo "   Not ready yet — waiting 60s..."
    sleep 60
  fi
done

if [ "$DOWNLOAD_OK" -eq 1 ]; then
  SIZE=$(du -sh "$OUTPUT" | cut -f1)
  echo ""
  echo "╔══════════════════════════════════════════════════════╗"
  echo "║  ✅  AUDIO DOWNLOADED                               ║"
  echo "╚══════════════════════════════════════════════════════╝"
  echo ""
  echo "   File: $OUTPUT"
  echo "   Size: $SIZE"
  echo ""
  echo "   Next step: say 'STITCH NOW $DATE' to Claude"
  echo ""
else
  echo ""
  echo "❌ Still not available after $MAX_ATTEMPTS attempts."
  echo "   Check NotebookLM in your browser — it may need more time."
  echo "   Then run this script again."
fi
