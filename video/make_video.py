"""練習記録 (data.json) から TikTok 用の縦型動画 (1080x1920, 30fps) を作る。

使い方:
    python3 make_video.py [data.json] [out/rowing.mp4]

必要なもの: Python 3, Pillow, ffmpeg
"""
import json
import math
import os
import subprocess
import sys

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
FONT_PATH = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"

BG_TOP = (8, 20, 40)
BG_BOTTOM = (14, 44, 78)
WATER = (40, 110, 170)
ACCENT = (255, 196, 0)
WHITE = (245, 248, 252)
MUTED = (150, 175, 205)
GOOD = (80, 220, 150)
BAD = (255, 110, 90)

# TikTok の右側ボタン・下部キャプションにかからない範囲
SAFE_R = W - 170

# 場面の区切り (秒)
SCENES = [
    ("hook", 0.0, 3.5),
    ("splits", 3.5, 10.0),
    ("history", 10.0, 16.0),
    ("outro", 16.0, 21.0),
]
DURATION = SCENES[-1][2]

_font_cache = {}


def font(size):
    if size not in _font_cache:
        _font_cache[size] = ImageFont.truetype(FONT_PATH, size)
    return _font_cache[size]


def parse_time(s):
    m, sec = s.split(":")
    return int(m) * 60 + float(sec)


def fmt_time(t):
    m = int(t // 60)
    return f"{m}:{t - m * 60:04.1f}"


def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def ease_out(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    x = clamp(x)
    return 3 * x * x - 2 * x * x * x


def text(d, xy, s, size, fill=WHITE, anchor="la", stroke=2, alpha=1.0):
    if alpha <= 0:
        return
    col = tuple(int(c * alpha + b * (1 - alpha)) for c, b in zip(fill, BG_BOTTOM))
    d.text(xy, s, font=font(size), fill=col, anchor=anchor,
           stroke_width=stroke, stroke_fill=col)


def make_background():
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(BG_TOP, BG_BOTTOM)))
    return bg


def draw_water(d, t, y0):
    """流れる水面のライン。"""
    for i in range(6):
        y = y0 + i * 38
        off = (t * (120 + i * 30)) % 160
        for x in range(-160, W + 160, 160):
            x1 = x - off
            d.line([(x1, y), (x1 + 70 + i * 6, y)], fill=WATER, width=4)


def draw_boat(d, t, cx, cy, scale=1.0):
    """シングルスカルを横から見た簡単な絵。オールが漕ぐ動きをする。"""
    stroke_rate = 32 / 60  # 32 回/分
    phase = (t * stroke_rate) % 1.0
    # ドライブ (0-0.4) は速く、リカバリー (0.4-1) はゆっくり
    if phase < 0.4:
        a = -0.6 + 1.2 * ease_in_out(phase / 0.4)
    else:
        a = 0.6 - 1.2 * ease_in_out((phase - 0.4) / 0.6)
    bob = math.sin(t * 2 * math.pi * stroke_rate) * 4 * scale
    cy = cy + bob
    L = 330 * scale
    hull = [(cx - L, cy), (cx + L, cy - 6 * scale), (cx + L * 0.8, cy + 16 * scale), (cx - L * 0.85, cy + 14 * scale)]
    d.polygon(hull, fill=WHITE)
    # 漕ぎ手 (シートが前後に動く)
    seat = cx - a * 40 * scale
    d.ellipse([seat - 18 * scale, cy - 105 * scale, seat + 18 * scale, cy - 69 * scale], fill=ACCENT)
    d.line([(seat, cy - 70 * scale), (seat - 10 * scale - a * 25 * scale, cy - 10 * scale)], fill=ACCENT, width=int(14 * scale))
    # オール
    pivot = (cx + 10 * scale, cy - 30 * scale)
    blade = (pivot[0] + math.sin(a) * 260 * scale, pivot[1] + 120 * scale)
    d.line([pivot, blade], fill=MUTED, width=int(8 * scale))
    d.ellipse([blade[0] - 22 * scale, blade[1] - 10 * scale, blade[0] + 22 * scale, blade[1] + 10 * scale], fill=ACCENT)
    d.line([pivot, (seat + 20 * scale, cy - 60 * scale)], fill=MUTED, width=int(6 * scale))


def scene_hook(d, t, lt, data):
    text(d, (W // 2, 330), data["date"], 64, MUTED, "mm", 1, ease_out(lt / 0.4))
    a = ease_out((lt - 0.2) / 0.5)
    text(d, (W // 2, 520 - 40 * (1 - a)), f"朝 {data['start_time']}", 150, ACCENT, "mm", 3, a)
    b = ease_out((lt - 0.7) / 0.5)
    text(d, (W // 2, 720 - 40 * (1 - b)), data["menu"], 110, WHITE, "mm", 3, b)
    c = ease_out((lt - 1.4) / 0.6)
    text(d, (W // 2, 880), "今日の結果は ↓", 64, MUTED, "mm", 1, c)
    draw_water(d, t, 1380)
    draw_boat(d, t, W // 2, 1340, 1.0)


def scene_splits(d, t, lt, data):
    splits = [parse_time(s) for s in data["splits"]]
    text(d, (80, 220), "500mごとのタイム", 76, WHITE, "la", 2, ease_out(lt / 0.4))
    best, worst = min(splits), max(splits)
    lo, hi = best - 4, worst + 1
    top, gap = 400, 205
    for i, s in enumerate(splits):
        p = ease_out((lt - 0.4 - i * 0.6) / 0.8)
        if p <= 0:
            continue
        y = top + i * gap
        text(d, (80, y + 10), f"{(i + 1) * 500}m", 48, MUTED, "lm", 1, p)
        shown = lo + (s - lo) * p
        text(d, (SAFE_R, y + 10), fmt_time(shown), 76, WHITE, "rm", 3, p)
        bw = (SAFE_R - 80) * (s - lo) / (hi - lo) * p
        col = GOOD if s == best else BAD if s == worst else WATER
        d.rounded_rectangle([80, y + 60, 80 + max(bw, 20), y + 130], 18, fill=col)
    total = sum(splits)
    tp = ease_out((lt - 3.2) / 0.8)
    text(d, (80, 1270), "合計", 56, MUTED, "lm", 1, tp)
    text(d, (80, 1390), fmt_time(total * tp), 170, ACCENT, "lm", 4, tp)


def scene_history(d, t, lt, data):
    hist = data["history"]
    vals = [parse_time(h["time"]) for h in hist]
    text(d, (80, 220), "2000mの記録の推移", 76, WHITE, "la", 2, ease_out(lt / 0.4))
    x0, x1, y0, y1 = 150, SAFE_R - 60, 450, 1000
    vmin, vmax = min(vals) - 3, max(vals) + 3
    pts = []
    for i, v in enumerate(vals):
        x = x0 + (x1 - x0) * i / max(len(vals) - 1, 1)
        y = y0 + (y1 - y0) * (vmax - v) / (vmax - vmin)  # 速いほど上
        pts.append((x, y))
    d.line([(x0 - 40, y1 + 60), (x1 + 40, y1 + 60)], fill=MUTED, width=2)
    prog = clamp((lt - 0.5) / 2.5) * (len(pts) - 1)
    for i in range(len(pts) - 1):
        seg = clamp(prog - i)
        if seg <= 0:
            break
        a, b = pts[i], pts[i + 1]
        d.line([a, (a[0] + (b[0] - a[0]) * seg, a[1] + (b[1] - a[1]) * seg)], fill=ACCENT, width=10)
    for i, (x, y) in enumerate(pts):
        p = ease_out((prog - i + 0.3) / 0.4) if i else ease_out((lt - 0.3) / 0.3)
        if p <= 0:
            continue
        r = 22 if i == len(pts) - 1 else 14
        d.ellipse([x - r, y - r, x + r, y + r], fill=ACCENT if i == len(pts) - 1 else WHITE)
        text(d, (x, y - 60), hist[i]["time"], 46, WHITE, "mm", 2, p)
        text(d, (x, y1 + 110), hist[i]["label"], 40, MUTED, "mm", 1, p)
    diff = vals[0] - vals[-1]
    dp = ease_out((lt - 3.4) / 0.7)
    text(d, (80, 1270), f"{hist[0]['label']}から", 56, MUTED, "lm", 1, dp)
    text(d, (80, 1390), f"−{diff * dp:.1f}秒", 150, GOOD, "lm", 4, dp)


def wrap(s, size, maxw):
    lines, cur = [], ""
    for ch in s:
        if font(size).getlength(cur + ch) > maxw:
            lines.append(cur)
            cur = ch
        else:
            cur += ch
    if cur:
        lines.append(cur)
    return lines


def scene_outro(d, t, lt, data):
    a = ease_out(lt / 0.5)
    text(d, (80, 300), "今日の反省", 64, MUTED, "la", 1, a)
    lines = [l for para in data["comment"].split("\n") for l in wrap(para, 68, SAFE_R - 80)]
    for i, line in enumerate(lines):
        p = ease_out((lt - 0.3 - i * 0.25) / 0.5)
        text(d, (80, 420 + i * 100), line, 68, WHITE, "la", 2, p)
    b = ease_out((lt - 1.8) / 0.6)
    pad = 40
    box_y = 420 + len(lines) * 100 + 120
    if b > 0:
        d.rounded_rectangle([80, box_y, SAFE_R, box_y + 220], 30, outline=ACCENT, width=6)
        text(d, ((80 + SAFE_R) // 2, box_y + 110), data["next"], 84, ACCENT, "mm", 3, b)
    draw_water(d, t, 1600)
    draw_boat(d, t, W // 2, 1560, 0.75)


RENDER = {"hook": scene_hook, "splits": scene_splits, "history": scene_history, "outro": scene_outro}


def render_frame(bg, t, data):
    img = bg.copy()
    d = ImageDraw.Draw(img)
    for name, s, e in SCENES:
        if s <= t < e or (name == SCENES[-1][0] and t >= s):
            RENDER[name](d, t, t - s, data)
            # 場面の終わりに暗転してつなぐ
            fade = clamp((t - (e - 0.25)) / 0.25) if name != SCENES[-1][0] else clamp((t - (e - 0.5)) / 0.5)
            fade_in = 1 - clamp((t - s) / 0.2) if s > 0 else 0
            k = max(fade, fade_in)
            if k > 0:
                img = Image.blend(img, bg, k)
            break
    # 進捗バー
    d = ImageDraw.Draw(img)
    d.rectangle([0, H - 12, int(W * t / DURATION), H], fill=ACCENT)
    return img


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    data_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "data.json")
    out_path = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "out", "rowing.mp4")
    with open(data_path, encoding="utf-8") as f:
        data = json.load(f)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)

    bg = make_background()
    n = int(DURATION * FPS)
    ff = subprocess.Popen([
        "ffmpeg", "-y", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
        "-shortest", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", out_path,
    ], stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(render_frame(bg, i / FPS, data).tobytes())
    ff.stdin.close()
    if ff.wait() != 0:
        sys.exit("ffmpeg が失敗しました")
    print(out_path)


if __name__ == "__main__":
    main()
