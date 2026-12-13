"""Bar chart race: which AI providers HN commenters say they use, Nov 2022 -> Dec 2026.

Data: site/data/aipulse.json (monthly share of commenters tagged as current users; cells under 20 people are
already suppressed) and site/data/launches.json (Savant's launch markers). Frames are drawn with Pillow and piped
to ffmpeg. Output goes to videos/ (git-ignored).

    uv run python scripts/race_ai.py            # 1920x1080
    uv run python scripts/race_ai.py --square   # 1080x1080
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
SQUARE = "--square" in sys.argv
W, H = (1080, 1080) if SQUARE else (1920, 1080)
FPS = 30
PER_MONTH = 26          # frames per month (~0.87 s)
HOLD_START, HOLD_END = 45, 120

BG, INK, MUTED, FAINT, GRID = (17, 19, 24), (233, 235, 240), (162, 168, 182), (115, 122, 137), (38, 42, 51)
PROV = [("openai", "OpenAI", (51, 140, 237)), ("anthropic", "Anthropic", (231, 102, 36)), ("google", "Google", (0, 168, 136)),
        ("microsoft", "Microsoft", (210, 142, 5)), ("local", "Local models", (226, 77, 139)), ("deepseek", "DeepSeek", (10, 172, 35)),
        ("_other", "Everyone else", (110, 116, 130))]
F = "/System/Library/Fonts/Avenir Next.ttc"
MONO = "/System/Library/Fonts/SFNSMono.ttf"
font = lambda size, idx=0: ImageFont.truetype(F, size, index=idx)   # Avenir Next: 0 bold, 7 regular, 5 medium (by ttc order)
mono = lambda size: ImageFont.truetype(MONO, size)
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def load():
    ap = json.loads((ROOT / "site/data/aipulse.json").read_text())
    ev = json.loads((ROOT / "site/data/launches.json").read_text())
    first, last = ap["totals"]["first"], ap["totals"]["last"]
    months, (y, m) = [], map(int, first.split("-"))
    while f"{y}-{m:02d}" <= last:
        months.append(f"{y}-{m:02d}")
        m += 1
        if m > 12:
            y, m = y + 1, 1
    raw = {p: {} for p, _, _ in PROV}
    for r in ap["shares"]:
        raw[r["p"] if r["p"] in raw else "_other"][r["t"]] = raw[r["p"] if r["p"] in raw else "_other"].get(r["t"], 0) + r["share"]
    # 3-month trailing average, so month-to-month sampling noise doesn't make the bars jitter
    val = {}
    for p in raw:
        val[p] = []
        for i in range(len(months)):
            win = [raw[p].get(months[j], 0.0) for j in range(max(0, i - 2), i + 1)]
            val[p].append(sum(win) / len(win))
    keep = {p for p, _, _ in PROV}
    caps = {}
    for e in ev:
        if e["p"] in keep and e["kind"] in ("model", "pricing", "product"):
            caps.setdefault(e["date"][:7], e)      # first notable event of each month
    return months, val, caps


def wrap(d: ImageDraw.ImageDraw, text: str, fnt, maxw: int) -> list[str]:
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=fnt) <= maxw:
            cur = t
        else:
            out.append(cur)
            cur = w
    return out + ([cur] if cur else [])


def ease(x: float) -> float:
    return x * x * (3 - 2 * x)


def draw_frame(months, val, caps, pos: float) -> Image.Image:
    i = min(int(pos), len(months) - 1)
    f = ease(pos - i) if i < len(months) - 1 else 0.0
    j = min(i + 1, len(months) - 1)
    vals = {p: val[p][i] * (1 - f) + val[p][j] * f for p, _, _ in PROV}
    rank_i = {p: k for k, (p, _) in enumerate(sorted(((p, val[p][i]) for p, _, _ in PROV), key=lambda x: -x[1]))}
    rank_j = {p: k for k, (p, _) in enumerate(sorted(((p, val[p][j]) for p, _, _ in PROV), key=lambda x: -x[1]))}
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    pad = 70 if not SQUARE else 56
    tf, sf = font(54 if not SQUARE else 44, 0), font(28 if not SQUARE else 24, 7)
    yy = 52 if not SQUARE else 44
    for line in wrap(d, "Which AI do Hacker News commenters say they use?", tf, W - 2 * pad):
        d.text((pad, yy), line, font=tf, fill=INK)
        yy += 70 if not SQUARE else 56
    d.text((pad, yy), "Share of commenters who say they use each provider · 3-month average", font=sf, fill=MUTED)
    top, bottom = (230, H - 200) if not SQUARE else (yy + 110, H - 290)
    label_w = 300 if not SQUARE else 230
    x0, x1 = pad + label_w, W - pad - 130
    scale = 0.85
    for g in (0, 0.2, 0.4, 0.6, 0.8):
        gx = x0 + (x1 - x0) * g / scale
        d.line([(gx, top - 10), (gx, bottom)], fill=GRID, width=2)
        d.text((gx, top - 44), f"{int(g * 100)}%", font=mono(22), fill=FAINT, anchor="mm")
    n = len(PROV)
    slot = (bottom - top) / n
    bh = slot * 0.68
    for p, name, col in PROV:
        r = rank_i[p] * (1 - f) + rank_j[p] * f
        y = top + r * slot + (slot - bh) / 2
        w = max(3, (x1 - x0) * vals[p] / scale)
        d.rounded_rectangle([x0, y, x0 + w, y + bh], radius=8, fill=col)
        d.text((x0 - 20, y + bh / 2), name, font=font(34 if not SQUARE else 28, 5), fill=INK, anchor="rm")
        d.text((x0 + w + 14, y + bh / 2), f"{vals[p] * 100:.0f}%", font=mono(30 if not SQUARE else 26), fill=INK, anchor="lm")
    m = months[j] if f > 0.5 else months[i]
    d.text((W - pad, bottom + 70 if not SQUARE else bottom + 92), f"{MON[int(m[5:]) - 1]} {m[:4]}",
           font=font(96 if not SQUARE else 72, 0), fill=INK, anchor="rs")
    cap = caps.get(m)
    if cap:
        cf = font(30 if not SQUARE else 24, 5)
        for k, line in enumerate(wrap(d, f"{MON[int(cap['date'][5:7]) - 1]} {cap['date'][:4]} · {cap['what']}", cf, (W - 2 * pad) if not SQUARE else 520)):
            d.text((pad, (bottom + 52 if not SQUARE else bottom + 30) + k * 32), line, font=cf, fill=MUTED)
    foot = ("Self-reported by HN commenters, tagged by SubQ Savant; not market share. Months with fewer than 20 people for a provider are left out.",
            "Hand check: about 2 in 3 'current user' tags were right. Data and method: github.com/rage-engage/hn-hindsight · #BuiltWithSavant")
    ff_ = font(21 if not SQUARE else 18, 7)
    lines = [l for t in foot for l in wrap(d, t, ff_, W - 2 * pad)]
    for k, line in enumerate(lines):
        d.text((pad, H - 28 - (len(lines) - k) * (32 if not SQUARE else 27)), line, font=ff_, fill=FAINT)
    return img


def main() -> None:
    months, val, caps = load()
    out = ROOT / "videos" / ("ai_race_square.mp4" if SQUARE else "ai_race_1080p.mp4")
    out.parent.mkdir(exist_ok=True)
    frames = [0.0] * HOLD_START + [i + k / PER_MONTH for i in range(len(months) - 1) for k in range(PER_MONTH)] + [len(months) - 1.0] * HOLD_END
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "18", "-preset", "medium", "-movflags", "+faststart", str(out)],
                          stdin=subprocess.PIPE)
    for k, pos in enumerate(frames):
        ff.stdin.write(draw_frame(months, val, caps, pos).tobytes())
    ff.stdin.close()
    ff.wait()
    draw_frame(months, val, caps, len(months) - 1.0).save(out.with_suffix(".png"))
    print(f"{out} · {len(frames)} frames · {len(frames) / FPS:.1f} s")


if __name__ == "__main__":
    main()
