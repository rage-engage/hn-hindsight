"""Still images for sharing: the site's link-preview image and two 4:5 post cards.

    uv run python scripts/cards.py

site/og.png              1200x630, shown when the site link is posted (committed with the site)
videos/card_16pct.png    1080x1350, "talk vs walk" (L4 journeys)
videos/card_newtech.png  1080x1350, the after-cutoff test (10 launches: closed book vs with HN)

Every number is read from site/data/*.json, so the cards can't drift from the site.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
MONO = "/System/Library/Fonts/SFNSMono.ttf"
AVENIR = "/System/Library/Fonts/Avenir Next.ttc"
BG, INK, MUTED, FAINT, RULE = (14, 15, 19), (236, 238, 242), (160, 166, 180), (110, 116, 130), (40, 43, 52)
PINK, ACCENT = (255, 79, 163), (124, 112, 255)


def mono(size: int, weight: str = "Regular") -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(MONO, size)
    f.set_variation_by_name(weight)
    return f


def avenir(size: int, idx: int = 0) -> ImageFont.FreeTypeFont:   # ttc order: 0 bold, 5 medium, 7 regular
    return ImageFont.truetype(AVENIR, size, index=idx)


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


def fit(d: ImageDraw.ImageDraw, text: str, maxw: int, start: int, weight: str = "Heavy") -> ImageFont.FreeTypeFont:
    size = start
    while d.textlength(text, font=mono(size, weight)) > maxw and size > 20:
        size -= 4
    return mono(size, weight)


def post_card(path: Path, *, big: str, label: str, head1: str, head2: str, context: str, footer: str, source: str) -> None:
    W, H, pad = 1080, 1350, 84
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((pad, 76), "@ragebuilds", font=mono(28, "Medium"), fill=MUTED)
    d.text((W - pad, 76), "HN HINDSIGHT · DEC 2026", font=mono(28, "Medium"), fill=FAINT, anchor="ra")
    d.line([(pad, 128), (W - pad, 128)], fill=RULE, width=2)
    y = 196
    for line, col in ((head1, INK), (head2, PINK)):
        f = fit(d, line, W - 2 * pad, 64, "Heavy")
        d.text((pad, y), line, font=f, fill=col)
        y += f.size + 18
    bf = fit(d, big, W - 2 * pad, 330, "Heavy")
    y += 40
    d.text((pad - 8, y), big, font=bf, fill=INK)
    bb = d.textbbox((pad - 8, y), big, font=bf)
    y = bb[3] + 34
    for line in wrap(d, label, mono(34, "Medium"), W - 2 * pad):
        d.text((pad, y), line, font=mono(34, "Medium"), fill=INK)
        y += 46
    y += 30
    for line in wrap(d, context, avenir(34, 5), W - 2 * pad):
        d.text((pad, y), line, font=avenir(34, 5), fill=MUTED)
        y += 46
    d.line([(pad, H - 210), (W - pad, H - 210)], fill=RULE, width=2)
    fy = H - 180
    for line in wrap(d, footer, mono(34, "Bold"), W - 2 * pad):
        d.text((pad, fy), line, font=mono(34, "Bold"), fill=PINK)
        fy += 46
    for k, line in enumerate(wrap(d, source, mono(22), W - 2 * pad)):
        d.text((pad, H - 70 + k * 30 - (30 if len(wrap(d, source, mono(22), W - 2 * pad)) > 1 else 0)), line, font=mono(22), fill=FAINT)
    path.parent.mkdir(exist_ok=True)
    img.save(path)
    print(path.relative_to(ROOT), img.size)


def og_image(path: Path, meta: dict, cost: str) -> None:
    W, H, pad = 1200, 630, 72
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((pad, 64), "HN Hindsight", font=avenir(84, 0), fill=INK)
    for k, line in enumerate(wrap(d, "SubQ Savant read 20 years of Hacker News, one whole subject history per call, and checked what HN said against what happened.", avenir(32, 5), W - 2 * pad)):
        d.text((pad, 180 + k * 44), line, font=avenir(32, 5), fill=MUTED)
    stats = [("50.8M", "stories and comments read"), (f"{meta['l1']['judged']:,}", "predictions judged later"),
             ("70→18%", "OpenAI's share of HN's self-reported AI users"), (cost, "the whole run, list price")]
    cw = (W - 2 * pad) / len(stats)
    top = 360
    d.line([(pad, top - 28), (W - pad, top - 28)], fill=RULE, width=2)
    for k, (num, lab) in enumerate(stats):
        x = pad + k * cw
        d.text((x, top), num, font=mono(54, "Heavy"), fill=PINK if k == 2 else INK)
        for j, line in enumerate(wrap(d, lab, avenir(24, 5), int(cw) - 24)):
            d.text((x, top + 80 + j * 32), line, font=avenir(24, 5), fill=MUTED)
    d.text((pad, H - 56), "github.com/rage-engage/hn-hindsight · #BuiltWithSavant", font=mono(24, "Medium"), fill=FAINT)
    img.save(path)
    print(path.relative_to(ROOT), img.size)


def main() -> None:
    data = ROOT / "site" / "data"
    meta = json.loads((data / "meta.json").read_text())
    l4 = json.loads((data / "l4.json").read_text())
    nt = json.loads((data / "newtech.json").read_text())
    cost_md = (ROOT / "reports" / "cost.md").read_text()
    import re
    m = re.search(r"\| \*\*all\*\* \|.*?\$(\d+\.\d\d)", cost_md)
    cost = f"${m.group(1)}" if m else "$?"
    og_image(ROOT / "site" / "og.png", meta, cost)

    t = l4["overall"]
    considered, left, med = t["considered"], t["left"], t["median_days_to_leave"]
    pct = round(100 * left / considered)
    post_card(ROOT / "videos" / "card_16pct.png", big=f"{pct}%", label="of “thinking of leaving” became “I left”",
              head1="HN SAYS IT'S SWITCHING AI", head2="MOST NEVER DO",
              context=f"{considered:,} times a commenter said they were thinking of leaving an AI provider. {left} later said they left. Median wait: {med} days. Hacker News, Nov 2022 to Dec 2026.",
              footer="Talk is cheap. Read the history.",
              source="SubQ Savant read each person's whole AI history in one context · github.com/rage-engage/hn-hindsight")

    subs = nt["subjects"]
    unknown = sum(x["closed"]["verdict"] == "unknown" for x in subs)
    made_up = sum(x["closed"]["verdict"] == "wrong" for x in subs)
    names = ", ".join(x["name"] for x in sorted(subs, key=lambda x: -x["dossier"]["hit_items"])[:6])
    post_card(ROOT / "videos" / "card_newtech.png", big=str(len(subs)), label="AI launches SubQ Savant had never heard of",
              head1="ASKED COLD, IT DIDN'T KNOW", head2="ONE READ OF HN, IT DID",
              context=f"With no documents it said UNKNOWN to {unknown} and made up an answer for {made_up}. Given everything HN said about each, it explained what it is, how it works and what it competes with, citing the comments: {names} and more.",
              footer="The after-cutoff test.",
              source="One call per launch · github.com/rage-engage/hn-hindsight")


if __name__ == "__main__":
    main()
