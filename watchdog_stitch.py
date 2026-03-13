#!/usr/bin/env python3
"""
your-project-name Watchdog — monitors daily/ for audio.mp3 drops.
The moment audio.mp3 lands in a dated folder, this:
  1. Waits for the file to finish copying (checks size stability)
  2. Calls pipeline.py --stitch  → produces final_video.mp4
  3. Optionally calls pipeline.py --upload (if auto_upload: true in config)
  4. Refreshes the dashboard

Run once in the background (setup.sh handles this automatically):
  nohup python3 watchdog_stitch.py > /tmp/your-project-name-watchdog.log 2>&1 &
"""

import sys, time, subprocess, logging, json
from pathlib import Path

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler
except ImportError:
    print("❌ watchdog not installed. Run: pip install watchdog --break-system-packages")
    sys.exit(1)

SCRIPT_DIR = Path(__file__).parent
DAILY_BASE = SCRIPT_DIR.parent / "daily"
CONFIG_FILE = SCRIPT_DIR / "config.json"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [WATCHDOG] %(message)s",
    datefmt="%H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("/tmp/your-project-name-watchdog.log"),
    ]
)
log = logging.getLogger("watchdog")


def wait_for_stable(path: Path, stable_seconds: int = 4, timeout: int = 120) -> bool:
    """Wait until file size stops changing (file fully copied)."""
    start   = time.time()
    prev_sz = -1
    stable  = 0
    while time.time() - start < timeout:
        try:
            sz = path.stat().st_size
        except FileNotFoundError:
            time.sleep(1)
            continue
        if sz == prev_sz and sz > 50_000:   # > 50 KB = valid audio file
            stable += 1
            if stable >= stable_seconds:
                return True
        else:
            stable = 0
        prev_sz = sz
        time.sleep(1)
    return False


class AudioDropHandler(FileSystemEventHandler):
    def __init__(self):
        self._processing = set()   # de-duplicate events

    def on_created(self, event):
        self._handle(event.src_path)

    def on_moved(self, event):
        self._handle(event.dest_path)   # also catches "move into folder"

    def _handle(self, path_str: str):
        if not path_str.endswith("audio.mp3"):
            return
        if path_str in self._processing:
            return
        self._processing.add(path_str)

        audio_path = Path(path_str)
        date_str   = audio_path.parent.name

        # Validate it's inside a YYYY-MM-DD folder
        try:
            import datetime
            datetime.date.fromisoformat(date_str)
        except ValueError:
            log.warning(f"Ignoring audio.mp3 outside a dated folder: {path_str}")
            self._processing.discard(path_str)
            return

        log.info(f"🎵 audio.mp3 detected for {date_str}! Waiting for file to stabilise...")

        if not wait_for_stable(audio_path):
            log.error(f"❌ File did not stabilise within 2 min: {audio_path}")
            self._processing.discard(path_str)
            return

        log.info(f"  File ready ({audio_path.stat().st_size // 1024} KB). Stitching video...")

        # ── Stitch ────────────────────────────────────────────────────────────
        result = subprocess.run(
            [sys.executable, str(SCRIPT_DIR / "pipeline.py"),
             "--stitch", "--date", date_str],
            capture_output=True, text=True
        )
        if result.returncode != 0:
            log.error(f"❌ Stitch failed:\n{result.stderr[-800:]}")
            self._processing.discard(path_str)
            return

        log.info(f"✅ Video stitched: {date_str}/final_video.mp4")

        # ── Optional auto-upload ──────────────────────────────────────────────
        try:
            cfg = json.loads(CONFIG_FILE.read_text())
            if cfg.get("auto_upload", False):
                log.info("📺 auto_upload enabled — uploading to YouTube...")
                up = subprocess.run(
                    [sys.executable, str(SCRIPT_DIR / "pipeline.py"),
                     "--upload", "--date", date_str],
                    capture_output=True, text=True
                )
                if up.returncode == 0:
                    log.info("✅ Uploaded to YouTube!")
                else:
                    log.warning(f"⚠ Upload failed:\n{up.stderr[-400:]}")
        except Exception as e:
            log.warning(f"⚠ Could not check auto_upload config: {e}")

        # ── Open Finder to today's folder ────────────────────────────────────
        subprocess.Popen(["open", str(audio_path.parent)])

        self._processing.discard(path_str)


def main():
    DAILY_BASE.mkdir(parents=True, exist_ok=True)
    log.info(f"👀 Watchdog started — monitoring: {DAILY_BASE}")
    log.info("📂 Drop audio.mp3 into any daily/YYYY-MM-DD/ folder to auto-stitch")
    log.info("Press Ctrl+C to stop\n")

    handler  = AudioDropHandler()
    observer = Observer()
    observer.schedule(handler, str(DAILY_BASE), recursive=True)
    observer.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        observer.stop()
        log.info("Watchdog stopped.")
    observer.join()


if __name__ == "__main__":
    main()
