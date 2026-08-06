import os
import random
import subprocess
import threading
import time
import urllib.request
import re
from pathlib import Path
import gdown

# ── Config ────────────────────────────────────────────────────────────────────
TMP              = Path("/tmp/redsky")
LOVESONGS_FOLDER = "1Vc4pJiAz91jDgtQK3sBl8ZjEy7V5KtMo"
REDSKYIMG_FOLDER = "1wJZrjjx8z8f4dQOfUbhFPTfOJ9OwqQjl"
SUB_FOLDER       = "1mpk5rcZRtVcjrKwrsrSIyfu6TzDWZiTl"
DURATION         = random.randint(18000, 36000)

# Always produce a file between 1.0 GB and 1.99 GB
MIN_SIZE_BYTES    = 1_000_000_000
MAX_SIZE_BYTES    = int(1.99 * 1024 ** 3)
TARGET_SIZE_BYTES = random.randint(MIN_SIZE_BYTES, int(1.85 * 1024 ** 3))
VIDEO_KBPS        = int((TARGET_SIZE_BYTES * 8) / DURATION / 1000)
AUDIO_BITRATE_K   = 128

# SUB overlay: every 6–14 min, visible 3–4 seconds, random corner
SUB_INTERVAL = random.randint(360, 840)
SUB_DURATION = random.randint(3, 4)
SUB_POSITION = random.choice(["left", "right"])
SUB_X        = "30" if SUB_POSITION == "left" else "W-w-30"

TARGET_IMAGE_NAME = os.environ.get("TARGET_IMAGE_NAME")
if not TARGET_IMAGE_NAME:
    raise SystemExit("TARGET_IMAGE_NAME env var not set.")

# ── Setup dirs ────────────────────────────────────────────────────────────────
TMP.mkdir(exist_ok=True)
(TMP / "lovesongs").mkdir(exist_ok=True)
(TMP / "redskyimg").mkdir(exist_ok=True)
(TMP / "sub").mkdir(exist_ok=True)

# ── Download assets ───────────────────────────────────────────────────────────
print("Downloading lovesongs...")
gdown.download_folder(id=LOVESONGS_FOLDER, output=str(TMP / "lovesongs"), quiet=False)

print("Downloading redskyimg...")
gdown.download_folder(id=REDSKYIMG_FOLDER, output=str(TMP / "redskyimg"), quiet=False)

print("Downloading subscribe button...")
gdown.download_folder(id=SUB_FOLDER, output=str(TMP / "sub"), quiet=False)

# ── Find the target image ─────────────────────────────────────────────────────
matches = list((TMP / "redskyimg").rglob(TARGET_IMAGE_NAME))
if not matches:
    raise SystemExit(f"Target image {TARGET_IMAGE_NAME} not found after download.")

image_path = matches[0]
subs = (list((TMP / "sub").glob("*.mp4")) +
        list((TMP / "sub").glob("*.mov")) +
        list((TMP / "sub").glob("*.webm")))
if not subs:
    raise SystemExit("No subscribe button video found.")
sub_path    = subs[0]
output_path = TMP / f"OUT_{image_path.stem}.mp4"

print(f"\n>>> IMAGE        : {image_path.name}")
print(f">>> DURATION     : {DURATION}s ({DURATION//3600}h {(DURATION%3600)//60}m)")
print(f">>> TARGET SIZE  : {TARGET_SIZE_BYTES / 1e9:.2f} GB")
print(f">>> VIDEO BITRATE: {VIDEO_KBPS}k")
print(f">>> SUB INTERVAL : every {SUB_INTERVAL}s ({SUB_INTERVAL//60}m {SUB_INTERVAL%60}s), visible {SUB_DURATION}s")
print(f">>> SUB POSITION : bottom-{SUB_POSITION} (x={SUB_X})\n")

# ── Try to get Drive file ID for image preview ────────────────────────────────
try:
    req = urllib.request.Request(
        f"https://drive.google.com/drive/folders/{REDSKYIMG_FOLDER}",
        headers={"User-Agent": "Mozilla/5.0"}
    )
    html = urllib.request.urlopen(req).read().decode("utf-8")
    name_id_matches = re.findall(r'"(1[a-zA-Z0-9_-]{25,})"[^}]*?"([^"]+\.(?:jpg|jpeg|png))"', html, re.IGNORECASE)
    file_id = None
    for fid, fname in name_id_matches:
        if fname.lower() == image_path.name.lower():
            file_id = fid
            break
    if file_id:
        (TMP / f"image_id_{image_path.stem}.txt").write_text(file_id)
        print(f">>> Drive file ID: {file_id}")
    else:
        print(">>> Could not extract Drive file ID — summary will show filename only")
except Exception as e:
    print(f">>> Drive ID lookup failed: {e}")

# ── Shuffle songs + concat ────────────────────────────────────────────────────
songs = list((TMP / "lovesongs").glob("*.mp3"))
if not songs:
    raise SystemExit("No songs found!")
random.shuffle(songs)
print("Song order:")
for i, s in enumerate(songs):
    print(f"  {i+1}. {s.name}")

concat_path = TMP / f"concat_{image_path.stem}.txt"
estimated_song_len = 200
repeats_needed = max(1, (DURATION // (len(songs) * estimated_song_len)) + 2)
with open(concat_path, "w") as f:
    for _ in range(repeats_needed):
        for s in songs:
            f.write(f"file '{s}'\n")

# ── Filter graph ──────────────────────────────────────────────────────────────
filter_complex = (
    f"[1:v]scale=220:-1,"
    f"chromakey=0x00ff00:0.3:0.1[sub];"
    f"[0:v][sub]overlay={SUB_X}:H-h-30:enable='lt(mod(t,{SUB_INTERVAL}),{SUB_DURATION})',"
    f"format=yuv420p[outv]"
)

# ── FFmpeg command ────────────────────────────────────────────────────────────
cmd = [
    "ffmpeg", "-y",
    "-loop", "1", "-i", str(image_path),
    "-stream_loop", "-1", "-i", str(sub_path),
    "-f", "concat", "-safe", "0", "-i", str(concat_path),
    "-t", str(DURATION),
    "-filter_complex", filter_complex,
    "-map", "[outv]",
    "-map", "2:a",
    "-c:v", "libx264", "-preset", "ultrafast",
    "-b:v", f"{VIDEO_KBPS}k", "-maxrate", f"{VIDEO_KBPS}k", "-bufsize", f"{VIDEO_KBPS * 2}k",
    "-profile:v", "high", "-level", "4.1", "-r", "24", "-g", "48",
    "-c:a", "aac", "-b:a", f"{AUDIO_BITRATE_K}k", "-ar", "44100",
    "-movflags", "+faststart",
    "-shortest",
    str(output_path),
]

# ── Run FFmpeg with live size watcher ─────────────────────────────────────────
print("\nRunning FFmpeg...")
proc = subprocess.Popen(cmd)

stopped_by_watcher = False

def size_watcher():
    global stopped_by_watcher
    while proc.poll() is None:
        time.sleep(10)
        if output_path.exists():
            size = output_path.stat().st_size
            mb   = size / (1024 * 1024)
            gb   = size / (1024 * 1024 * 1024)
            print(f"[SIZE] {output_path.name} → {mb:.1f} MB ({gb:.3f} GB)", flush=True)
            if size >= MAX_SIZE_BYTES:
                print(f"[SIZE] ⚠️  Hit 1.99 GB cap — stopping FFmpeg cleanly.", flush=True)
                stopped_by_watcher = True
                proc.terminate()
                break

watcher = threading.Thread(target=size_watcher, daemon=True)
watcher.start()
proc.wait()
watcher.join()

if proc.returncode not in (0, -15):
    raise SystemExit("FFmpeg failed — check output above.")

final_size    = output_path.stat().st_size
final_size_mb = final_size / (1024 * 1024)
final_size_gb = final_size / (1024 * 1024 * 1024)
stop_reason   = "capped at 1.99 GB by size watcher" if stopped_by_watcher else "duration reached"

if final_size < MIN_SIZE_BYTES:
    print(f"[WARN] Output is only {final_size_gb:.3f} GB — below the 1 GB minimum target.")

print(f"\nDONE — {output_path}")
print(f"Stop reason  : {stop_reason}")
print(f"Bitrate used : {VIDEO_KBPS}k")
print(f"Sub interval : {SUB_INTERVAL}s, visible {SUB_DURATION}s, position: bottom-{SUB_POSITION}")
print(f"Size         : {final_size_mb:.1f} MB ({final_size_gb:.3f} GB)")
print(f"Image        : {image_path.name}")

# ── Expose values to workflow ─────────────────────────────────────────────────
github_output = os.environ.get("GITHUB_OUTPUT")
if github_output:
    with open(github_output, "a") as f:
        f.write(f"output_path={output_path}\n")
        f.write(f"image_name={image_path.name}\n")
        f.write(f"duration_seconds={DURATION}\n")
        f.write(f"final_size_mb={final_size_mb:.1f}\n")
        f.write(f"video_kbps={VIDEO_KBPS}\n")
        
