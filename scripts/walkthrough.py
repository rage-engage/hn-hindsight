"""Site walkthrough video: each tab of site/, captured full-page by headless Chrome, scrolled top to bottom.

    uv run python scripts/walkthrough.py        # -> videos/site_walkthrough.mp4 (1920x1080, ~80 s)

Serves site/ on a local port, screenshots every tab at 1280 px wide (scale 1.5), then pans down each capture with a
caption bar. Output goes to videos/ (git-ignored).
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 8766
W, H, FPS = 1920, 1080, 30
CAP_H = 76
TABS = [  # (hash, caption, max screens to scroll)
    ("predictions", "Did HN call it? 991 predictions, each judged against what HN said later", 3.2),
    ("never-fixed", "Never fixed: problems HN kept raising, and whether they went away", 2.6),
    ("changed-its-mind", "Changed its mind: when HN's view of a subject flipped, and whether it lasted", 2.2),
    ("ai-pulse", "AI Pulse: which AI tools commenters say they use, and who actually leaves", 4.0),
    ("new-to-the-model", "New to the model: 10 AI launches Savant didn't know, worked out from HN alone", 4.0),
    ("how-it-works", "How it works: long context vs chunking vs retrieval, measured", 3.0),
]
BG, INK, MUTED = (14, 15, 19), (236, 238, 242), (160, 166, 180)


def capture(tmp: Path) -> list[Path]:
    srv = subprocess.Popen(["python3", "-m", "http.server", str(PORT)], cwd=ROOT / "site",
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(1.0)
    out = []
    try:
        for tab, _, _ in TABS:
            p = tmp / f"{tab}.png"
            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=1.5",
                            "--window-size=1280,5200", "--virtual-time-budget=8000", f"--screenshot={p}",
                            f"http://localhost:{PORT}/index.html#{tab}"], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            out.append(p)
    finally:
        srv.terminate()
    return out


def trim(img: Image.Image) -> Image.Image:
    """Cut the empty page background below the content."""
    px = img.convert("RGB")
    bg = px.getpixel((5, px.height - 5))
    y = px.height - 1
    step = 8
    while y > H:
        row = px.crop((0, y - step, px.width, y)).getcolors(4096)
        if row and not (len(row) == 1 and row[0][1] == bg):
            break
        y -= step
    return px.crop((0, 0, px.width, min(px.height, y + 60)))


def main() -> None:
    tmp = ROOT / "videos" / "walkthrough_frames"
    tmp.mkdir(parents=True, exist_ok=True)
    shots = capture(tmp)
    font = ImageFont.truetype("/System/Library/Fonts/Avenir Next.ttc", 34, index=5)
    small = ImageFont.truetype("/System/Library/Fonts/Avenir Next.ttc", 24, index=7)
    out = ROOT / "videos" / "site_walkthrough.mp4"
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-preset", "medium",
                           "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    view_h = H - CAP_H
    n = 0
    prev_last = None
    for k, ((tab, cap, screens), shot) in enumerate(zip(TABS, shots)):
        page = trim(Image.open(shot))
        page = page.resize((W, int(page.height * W / page.width)), Image.LANCZOS)
        max_y = max(0, min(page.height - view_h, int(view_h * (screens - 1))))
        hold0, hold1, speed = int(1.6 * FPS), int(1.0 * FPS), 520 / FPS       # px per frame
        ys = [0] * hold0 + [min(max_y, int(i * speed)) for i in range(int(max_y / speed) + 1)] + [max_y] * hold1
        for j, y in enumerate(ys):
            frame = Image.new("RGB", (W, H), BG)
            frame.paste(page.crop((0, y, W, y + view_h)), (0, CAP_H))
            d = ImageDraw.Draw(frame)
            d.rectangle([0, 0, W, CAP_H], fill=BG)
            d.text((40, CAP_H // 2), cap, font=font, fill=INK, anchor="lm")
            d.text((W - 40, CAP_H // 2), f"{k + 1}/{len(TABS)} · HN Hindsight · #BuiltWithSavant", font=small, fill=MUTED, anchor="rm")
            if prev_last is not None and j < 12:      # short cross-fade from the previous tab
                frame = Image.blend(prev_last, frame, (j + 1) / 12)
            ff.stdin.write(frame.tobytes())
            n += 1
        prev_last = frame
    ff.stdin.close()
    ff.wait()
    print(f"{out.relative_to(ROOT)} · {n} frames · {n / FPS:.1f} s")


if __name__ == "__main__":
    main()
