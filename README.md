# Faceless YouTube Automation Pipeline

A complete CEO-grade automation pipeline built by [Your Name]. This script acts as an entire media company in a box, designed for completely hands-off faceless YouTube channel management.

## What it does:
1. **Topic Research:** Pulls daily news from RSS feeds and uses Claude to analyze trends.
2. **Deep Content Generation:** Generates comprehensive scripts and notes.
3. **Audio Generation:** Preps a prompt for NotebookLM to turn the script into a dynamic AI podcast.
4. **Visual Automation:** Uses Pillow (Python) to auto-generate beautiful 1920x1080 slides and high-CTR thumbnails.
5. **Stitching:** Uses FFmpeg to combine the generated slides with your audio file into a sleek MP4.
6. **Auto Upload:** Automatically pushes the final video and thumbnail to YouTube via the Data API.

## Requirements
- `anthropic` (For Claude API)
- `feedparser`
- `Pillow`
- `ffmpeg` installed on your system
- Google API client for YouTube uploads

## Quick Start
1. Run `setup.sh` to install dependencies.
2. Ensure you have your Anthropic API Key and YouTube Client Secrets configured.
3. Run `python pipeline.py` to start the daily engine.
