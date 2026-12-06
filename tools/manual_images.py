"""Localize the in-game HELP pages (manual.mpk) into Simplified Chinese.

The two pages are plain 1920x1080 RGBA bitmaps: PAGE1 = keyboard & mouse,
PAGE2 = controller legend.  Every label is erased in place and redrawn in
Chinese at the same ink box, so the leader lines and panels stay untouched.
"""
import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(ROOT, "待汉化系统图片", "manual.mpk")
OUT_DIR = os.path.join(ROOT, "work", "manual")

SOURCES = {1: "PAGE1.PNG", 2: "PAGE2.PNG"}
NAMES = {1: "PAGE1.PNG", 2: "PAGE2.PNG"}

FONT_DIRS = (
    "C:/Windows/Fonts",
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
)
FONT_CANDIDATES = ("msyhbd.ttc", "msyh.ttc", "msjhbd.ttc", "simhei.ttf")

# Both pages use near-white ink, and the green glow that surrounds every label
# leaves the min channel low, so the ink colour needs no per-box guesswork.
PAGE_INK = {1: (224.0, 238.0, 228.0), 2: (255.0, 255.0, 255.0)}
PAGE_INK_HEIGHT = {1: 22, 2: 22}
# The intrinsic glow reaches ~20px out, so the rebuild has to be that wide.
ERASE_PAD = 22
GLOW_RADIUS = 26
GLOW_TINT = (80.0, 200.0, 92.0)  # BGR
GLOW_STRENGTH = 0.80
# Channel deviation from the rebuilt panel that counts as remaining ink; the
# panel's own stripes stay well under 6 while a kana rim is far above it.
RIM_DELTA = 6.0
# How far outside the ink the dark antialiased rim can reach.  The glow is
# already covered by colour, so the deviation search only needs a few pixels --
# and widening it starts eating the glyphs of neighbouring rows.
RIM_REACH = 8
BG_SIGMA = 6.0
NOISE_SIGMA = (3.0, 4.5, 2.0)  # BGR std of the panel grain

# (page, x0, y0, x1, y1, chinese) — boxes are the measured ink boxes of the
# Japanese originals; Chinese is left aligned and vertically centred in them.
# PAGE2 is a table whose second column is empty in every data row, so the panel
# behind a label can simply be copied sideways from the same rows.  Both spans
# are whole multiples of the panel's six pixel dither period and sit a multiple
# of six apart, so the copy lands in phase and leaves no seam -- which no
# reconstructed background ever managed.  (y0, y1, target x0, x1, donor x0, x1)
PAGE2_TILES = [
    # header row: 項目選択 (col 1) and 方向ボタン／レバー (col 2); col 3 is blank
    (292, 334, 176, 762, 992, 1220),
    (292, 334, 776, 986, 992, 1220),
    # data rows, column 1 only; the TIPS row at 711-752 is left in Japanese
    (345, 386, 176, 762, 776, 974),
    (397, 438, 176, 762, 776, 974),
    (449, 491, 176, 762, 776, 974),
    (502, 543, 176, 762, 776, 974),
    (554, 595, 176, 762, 776, 974),
    (606, 648, 176, 762, 776, 974),
    (658, 700, 176, 762, 776, 974),
    (763, 805, 176, 762, 776, 974),
    (815, 857, 176, 762, 776, 974),
    (867, 909, 176, 762, 776, 974),
]

LABELS = [
    (1, 167, 336, 281, 357, "结束游戏"),
    (1, 273, 291, 340, 311, "帮助"),
    (1, 303, 245, 418, 265, "历史对话"),
    (1, 388, 291, 524, 312, "自动模式"),
    (1, 525, 252, 685, 273, "快速载入"),
    (1, 511, 321, 575, 342, "载入"),
    (1, 586, 212, 750, 234, "快速保存"),
    (1, 555, 288, 625, 309, "保存"),
    (1, 876, 214, 977, 235, "设置"),
    (1, 936, 245, 1096, 266, "回到标题画面"),
    (1, 1005, 275, 1213, 296, "全屏切换"),
    (1, 1073, 306, 1279, 327, "截图"),
    (1, 1132, 336, 1247, 356, "历史对话"),
    (1, 1247, 367, 1383, 388, "自动模式"),
    (1, 1272, 556, 1336, 577, "确定"),
    (1, 1522, 365, 1565, 385, "确定"),
    (1, 1524, 419, 1811, 440, "列表与说明的滚动"),
    (1, 1518, 443, 1612, 465, "历史对话"),
    (1, 1301, 438, 1343, 458, "返回"),
    (1, 1299, 468, 1439, 489, "隐藏文本"),
    (1, 125, 569, 290, 588, "系统菜单"),
    (1, 1512, 672, 1555, 692, "返回"),
    (1, 1514, 700, 1806, 722, "系统菜单（仅游戏中）"),
    (1, 397, 854, 572, 875, "手机触发器"),
    (1, 805, 853, 1029, 875, "TIPS正文滚动"),
    (1, 236, 899, 370, 921, "强行快进"),
    (1, 556, 900, 712, 921, "快进模式"),
    (1, 1131, 888, 1221, 910, "项目选择"),
    (2, 186, 303, 276, 324, "项目选择"),
    (2, 778, 302, 983, 326, "方向键／摇杆"),
    (2, 186, 353, 458, 376, "快进／翻页（右）"),
    (2, 186, 407, 321, 428, "自动模式"),
    (2, 185, 459, 412, 481, "确定／推进对话"),
    (2, 186, 511, 508, 533, "取消／隐藏窗口"),
    (2, 187, 565, 368, 584, "系统菜单"),
    (2, 187, 615, 683, 637, "手机触发器／放大（仅图鉴）"),
    (2, 187, 668, 706, 690, "手机触发器／缩小（仅图鉴）"),
    (2, 185, 771, 504, 794, "强行快进／翻页（左）"),
    (2, 185, 827, 298, 847, "历史对话"),
    (2, 187, 876, 348, 899, "快速保存"),
]


def find_font(names=FONT_CANDIDATES, dirs=FONT_DIRS):
    for directory in dirs:
        for name in names:
            path = os.path.join(directory, name)
            if os.path.isfile(path):
                return path
    raise FileNotFoundError("no CJK font found in %s" % (dirs,))


FONT_PATH = find_font()


def load_rgb(path):
    return np.array(Image.open(path).convert("RGB"))[:, :, ::-1].copy()


def render_mask(text, target_height):
    """Render `text` and return (mask, ink_box) with ink height ~ target_height."""
    probe = ImageFont.truetype(FONT_PATH, 100)
    box = probe.getbbox(text)
    scale = target_height / float(box[3] - box[1])
    size = max(6, int(round(100 * scale)))
    font = ImageFont.truetype(FONT_PATH, size)
    box = font.getbbox(text)
    canvas = Image.new("L", (box[2] + 8, box[3] + 8), 0)
    ImageDraw.Draw(canvas).text((4, 4), text, font=font, fill=255)
    mask = np.array(canvas)
    ys, xs = np.nonzero(mask)
    ink = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1)
    return mask, ink


def _fill_from_mask(src, mask, sigma):
    """Estimate the panel colour behind `mask` from the pixels around it.

    A plain Gaussian blur would drag the masked pixels into the estimate, which
    is what produced the dark and bright bands when a label sat on the panel
    edge.  A normalised convolution drops the masked pixels instead, so the
    result only ever averages real panel pixels.
    """
    weight = 1.0 - mask
    num = cv2.GaussianBlur(src * weight[..., None], (0, 0), sigma)
    den = cv2.GaussianBlur(weight, (0, 0), sigma)
    return num / np.maximum(den, 1e-6)[..., None]


def _surface_fill(src, mask, block=32, smooth=1.5):
    """Rebuild the panel behind `mask` from the block medians around it.

    A normalised convolution cannot extrapolate further than its blur radius,
    and a row of kana is hundreds of pixels wide, so its kernel found no
    unmasked pixel at all in the middle -- that is what filled black.  Block
    medians are blind to the glow and to stray bright pixels, and solving the
    covered blocks from their neighbours spans any width.
    """
    h, w = mask.shape
    gx, gy = w // block + 1, h // block + 1
    vals = np.zeros((gy, gx, 3), np.float32)
    have = np.zeros((gy, gx), bool)
    for by in range(gy):
        ys, ye = by * block, min(h, (by + 1) * block)
        for bx in range(gx):
            xs, xe = bx * block, min(w, (bx + 1) * block)
            keep = mask[ys:ye, xs:xe] == 0
            # Too little left in this block for its median to mean anything.
            if keep.sum() < max(24, 0.12 * keep.size):
                continue
            vals[by, bx] = np.median(src[ys:ye, xs:xe][keep], axis=0)
            have[by, bx] = True
    if have.sum() < 4:
        return None

    for _ in range(4 * (gx + gy)):
        if have.all():
            break
        acc = np.zeros_like(vals)
        cnt = np.zeros(have.shape, np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                near = np.roll(np.roll(have, dy, 0), dx, 1)
                if dx > 0:
                    near[:, :dx] = False
                elif dx < 0:
                    near[:, dx:] = False
                if dy > 0:
                    near[:dy, :] = False
                elif dy < 0:
                    near[dy:, :] = False
                acc += np.roll(np.roll(vals, dy, 0), dx, 1) * near[..., None]
                cnt += near
        grow = cnt > 0
        vals[grow] = acc[grow] / cnt[grow][..., None]
        have |= grow
    if not have.all():
        return None

    surf = cv2.resize(vals, (w, h), interpolation=cv2.INTER_CUBIC)
    return cv2.GaussianBlur(surf, (0, 0), smooth) if smooth else surf


def _glyph_blobs(gray, ex0, ey0, box, limit=34, min_area=5):
    """Bright blobs that overlap the measured label box and look like kana."""
    x0, y0, x1, y1 = box
    rh, rw = gray.shape
    _, lab, stats, _ = cv2.connectedComponentsWithStats((gray > 120).astype(np.uint8), 8)
    glyphs = np.zeros((rh, rw), np.uint8)
    bb = [x0, y0, x1, y1]
    for i in range(1, len(stats)):
        lx, ly, lw, lh, area = stats[i]
        if area < min_area or lw > limit or lh > limit:
            continue
        if lw >= 24 and lh >= 24 and area < 0.28 * lw * lh:
            continue
        ax, ay = lx + ex0, ly + ey0
        if ax + lw <= x0 or ax >= x1 or ay + lh <= y0 or ay >= y1:
            continue
        glyphs[lab == i] = 255
        bb = [min(bb[0], ax), min(bb[1], ay), max(bb[2], ax + lw), max(bb[3], ay + lh)]
    return glyphs, bb


def erase_label(img, box, pad=ERASE_PAD, dither=None):
    """Erase the original glyphs, their halo and their dark antialiased rim.

    The glyphs and halo are found by colour, but the dark rim of each kana is
    not distinguishable from the panel by colour alone.  So the erase mask is
    widened to every pixel that deviates from the panel colour estimated from
    the pixels the colour mask left untouched, which covers the rim.  Those
    pixels are then replaced by the same estimate.
    """
    h, w = img.shape[:2]
    x0, y0, x1, y1 = box
    # Crop wider than the erase reach so the background can be sampled from
    # pixels the halo never touched; the mask decides what actually changes.
    out = pad + 24
    ex0, ey0 = max(0, x0 - out), max(0, y0 - out)
    ex1, ey1 = min(w, x1 + out), min(h, y1 + out)
    reg = np.ascontiguousarray(img[ey0:ey1, ex0:ex1])
    rh, rw = reg.shape[:2]
    src = reg.astype(np.float32)
    gray = cv2.cvtColor(reg, cv2.COLOR_BGR2GRAY).astype(np.float32)

    glyphs, ink = _glyph_blobs(gray, ex0, ey0, box)
    if not glyphs.any():
        return

    # The halo is everything greenish and slightly brighter than the panel that
    # sits within the reach of the glyphs (measured at up to ~22px).
    b, g, r = src[:, :, 0], src[:, :, 1], src[:, :, 2]
    local = cv2.medianBlur(gray.astype(np.uint8), 31).astype(np.float32)
    reach = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * pad + 1, 2 * pad + 1))
    halo = ((gray <= 150) & (gray > local + 4)
            & (g > r + 3) & (g > b + 3)
            & (cv2.dilate(glyphs, reach) > 0))
    coarse = cv2.dilate(glyphs, np.ones((3, 3), np.uint8))
    coarse[halo] = 255

    # Restrict the rim search to the ink, grown by the reach of a rim only.
    ax0, ay0 = max(0, ink[0] - RIM_REACH), max(0, ink[1] - RIM_REACH)
    ax1, ay1 = min(w, ink[2] + RIM_REACH), min(h, ink[3] + RIM_REACH)
    inner = np.zeros((rh, rw), bool)
    inner[max(0, ay0 - ey0):max(0, ay1 - ey0), max(0, ax0 - ex0):max(0, ax1 - ex0)] = True
    seed = cv2.dilate(coarse, np.ones((3, 3), np.uint8))
    model = _surface_fill(src, (seed > 0))
    if model is None:
        return
    mask = coarse.copy()
    mask[(np.abs(src - model).max(axis=2) > RIM_DELTA) & inner] = 255

    _, lab, stats, _ = cv2.connectedComponentsWithStats((mask > 0).astype(np.uint8), 8)
    keep = np.zeros((rh, rw), np.uint8)
    for i in range(1, len(stats)):
        if stats[i][4] >= 8:
            keep[lab == i] = 255
    mask = keep

    # Re-estimate the panel with the final mask: the first pass still leaked a
    # little of the rim into the estimate.
    model = _surface_fill(src, mask > 0)
    if model is None:
        return
    # A little grain matched to the untouched panel keeps the patch from
    # reading as a flat smear.
    model = model + np.random.default_rng(1234).normal(0.0, 1.0, (rh, rw, 1)) * NOISE_SIGMA
    alpha = cv2.GaussianBlur(mask.astype(np.float32) / 255.0, (0, 0), 1.2)[..., None]
    img[ey0:ey1, ex0:ex1] = np.clip(src * (1.0 - alpha) + model * alpha,
                                    0, 255).astype(np.uint8)


def flatten_cells(img):
    """Clear PAGE2's Japanese labels by copying blank panel sideways.

    Rebuilding the panel from its surroundings never worked: the glow bled into
    every estimate.  The table already contains untouched panel in the same
    rows, so the repair is a plain horizontal copy from there.
    """
    for y0, y1, x0, x1, sx0, sx1 in PAGE2_TILES:
        width = sx1 - sx0
        cols = (np.arange(x0, x1) - sx0) % width + sx0
        img[y0:y1 + 1, x0:x1] = img[y0:y1 + 1, cols]


def _blend_patch(img, alpha, color, ox, oy, amount=1.0):
    """Blend a float alpha canvas whose top-left corner sits at image (ox, oy)."""
    h, w = img.shape[:2]
    ch, cw = alpha.shape
    sx0, sy0 = max(0, -ox), max(0, -oy)
    dx0, dy0 = max(0, ox), max(0, oy)
    sw, sh = min(cw - sx0, w - dx0), min(ch - sy0, h - dy0)
    if sw <= 0 or sh <= 0:
        return
    a = (alpha[sy0:sy0 + sh, sx0:sx0 + sw] * amount)[..., None]
    dst = img[dy0:dy0 + sh, dx0:dx0 + sw].astype(np.float32)
    dst = dst * (1.0 - a) + np.array(color, np.float32) * a
    img[dy0:dy0 + sh, dx0:dx0 + sw] = np.clip(dst, 0, 255).astype(np.uint8)


def composite(img, mask, ink, left, center_y, color, glow=True):
    """Draw one glyph mask, plus its halo, with the ink box at (left, center_y)."""
    pad = GLOW_RADIUS
    mx0, my0, mx1, my1 = ink
    ox = left - mx0 - pad
    oy = int(round(center_y - (my0 + my1) / 2.0)) - pad
    canvas = np.zeros((mask.shape[0] + 2 * pad, mask.shape[1] + 2 * pad), np.float32)
    canvas[pad:pad + mask.shape[0], pad:pad + mask.shape[1]] = mask.astype(np.float32) / 255.0

    if glow:
        halo = np.clip(cv2.GaussianBlur(canvas, (0, 0), 2.5) * 0.65
                       + cv2.GaussianBlur(canvas, (0, 0), 7.0) * 0.35, 0.0, 1.0)
        _blend_patch(img, halo, GLOW_TINT, ox, oy, GLOW_STRENGTH)

    _blend_patch(img, canvas, color, ox, oy)


def fit_height(text, box_w, want):
    """Largest ink height <= want whose rendered width still fits box_w."""
    height = want
    while height > 10:
        mask, ink = render_mask(text, height)
        if ink[2] - ink[0] <= box_w:
            return mask, ink
        height -= 1
    return render_mask(text, height)


def build_page(page, labels=None):
    src = os.path.join(SRC_DIR, SOURCES[page])
    img = load_rgb(src)
    rows = [r for r in LABELS if r[0] == page] if labels is None else labels
    # Erase every original label first: neighbouring boxes overlap once the
    # halo padding is applied, so drawing as we go would wipe fresh glyphs.
    if page == 2:
        # PAGE2's table already holds blank panel in the same rows, so copying
        # it sideways beats any reconstruction; erase_label stays unused there.
        flatten_cells(img)
    else:
        for _p, x0, y0, x1, y1, _text in rows:
            erase_label(img, (x0, y0, x1, y1))
    for _p, x0, y0, x1, y1, text in rows:
        want = min(y1 - y0 + 1, PAGE_INK_HEIGHT[page])
        mask, ink = fit_height(text, x1 - x0 + 6, want)
        composite(img, mask, ink, x0, (y0 + y1) / 2.0, PAGE_INK[page])
    return img


def stale(page, outdir=None):
    """True when a page has to be rendered instead of reused from `outdir`."""
    outdir = OUT_DIR if outdir is None else outdir
    out = os.path.join(outdir, NAMES[page])
    if not os.path.isfile(out):
        return True
    src = os.path.join(SRC_DIR, SOURCES[page])
    if not os.path.isfile(src):
        # The source art is not distributed with the repository, so a checkout
        # without it keeps the rendered page that is checked in.
        return False
    return max(os.path.getmtime(src), os.path.getmtime(__file__)) \
        > os.path.getmtime(out)


def build_all(outdir=OUT_DIR, force=False):
    """Render both pages, skipping any whose output is already current.

    The rendered pages are the source of truth for packing, so they must not be
    rebuilt blindly: a hand-tweaked page would silently revert.  A page is only
    redone when its own source art or this module is newer than the output.
    """
    os.makedirs(outdir, exist_ok=True)
    paths = {}
    for page in (1, 2):
        out = os.path.join(outdir, NAMES[page])
        if force or stale(page, outdir):
            img = build_page(page)
            Image.fromarray(img[:, :, ::-1]).save(out, "PNG")
        paths[page] = out
    return paths


if __name__ == "__main__":
    for page, path in sorted(build_all().items()):
        print("page %d -> %s" % (page, path))
