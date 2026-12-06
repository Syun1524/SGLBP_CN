"""Retouches applied on top of the upscaled phone assets.

`transfer_images.py` rebuilds `work/img_cn/` from the Ren'Py archive, so any
hand-made retouch would be lost on the next run. The edits therefore live here
as code and are applied as the last step of that pipeline (`apply_edits`).

Two kinds of fix:

* re-lettering - `PBG17A/B/C` credit the mail to "菲利斯" while the game text
  says "小菲莉丝", and `PBG14A` credits it to "琉华子" while the game says
  "琉华君";
* donor patches - where the phone release's own art is wrong (`PBG16A` draws
  the To line 6 px low/right, `PBG13A`/`PBG15B` lost the studio backdrop) the
  matching region is copied from a sibling screenshot that is correct.

How the mail panel is rebuilt
-----------------------------
The panel background is a purely horizontal stripe gradient: inside the panel a
single row has one constant colour from x=810 all the way to x=1345, and the
stripe only varies with y (period ~6 px). That makes a lossless erase trivial -
copy the row's colour from a clean sample far to the right of the text.

The replacement glyphs use `SweiB2SansCJKsc-Medium` at the size of the original
lettering (59 px, plus 1.5 px tracking), matched against 538 installed fonts by
mask IoU against the original three glyphs (0.81 vs 0.79 runner-up).
"""
import os

from PIL import Image, ImageDraw, ImageFont

# (left, top, right, bottom) of PBG17A/B/C's From line, generous enough to
# swallow the old ink (x 620-798, y 236-300) plus its antialiasing.
FROM_LINE_BAND = (616, 232, 910, 304)
# Clean background sample: no ink, no panel edge shadow.
FROM_LINE_SAMPLE = (1100, 1330)

# PBG14A's first (highlighted) mail row; the sender name sits at x 812-989.
MAIL_ROW_BAND = (805, 180, 1000, 246)
MAIL_ROW_SAMPLE = (1000, 1340)

# Everything outside the phone's bezel in PBG13A/PBG15B came out plain white;
# in PBG15C - same set, same camera - it holds the studio backdrop.
BEZEL_STRIP_LEFT = (0, 0, 442, 1080)
BEZEL_STRIP_RIGHT = (1478, 0, 1920, 1080)

# PBG16A's "电话微波炉" To line is drawn 6 px right and 6 px below where
# PBG16B/C/D/E/F put it. The two screenshots share the frame exactly (divider
# rails at y 163-167 / 308-311, To/Sub icons at x 580-609), so the whole band
# can simply be lifted across.
TO_LINE_BAND = (0, 166, 1920, 241)

TEXT_COLOR = (6, 6, 6)

FONT_CANDIDATES = [
    "SweiB2SansCJKsc-Medium.ttf",
    "方正兰亭准黑_GBK.ttf",
    "SourceHanSansSC-Regular.otf",
    "msyh.ttc",
]

_FONT_DIRS = [
    os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"),
    os.path.join(os.environ.get("LOCALAPPDATA", ""),
                 "Microsoft", "Windows", "Fonts"),
]


def find_font(names=FONT_CANDIDATES):
    """First installed font from `names`, searching the user font dir first."""
    for name in names:
        for folder in _FONT_DIRS:
            if not folder:
                continue
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                return path
    raise RuntimeError("none of the fonts %s is installed" % ", ".join(names))


def row_colors(img, sample):
    """Per-row background colour taken from the median of a clean sample."""
    x0, x1 = sample
    px = img.load()
    out = []
    for y in range(img.height):
        chan = [[], [], []]
        for x in range(x0, x1, 4):
            p = px[x, y]
            chan[0].append(p[0])
            chan[1].append(p[1])
            chan[2].append(p[2])
        out.append(tuple(sorted(c)[len(c) // 2] for c in chan))
    return out


def erase_band(img, band, colors):
    """Repaint `band` with the horizontal stripes it intersects."""
    x0, y0, x1, y1 = band
    px = img.load()
    for y in range(y0, min(y1, img.height)):
        c = colors[y]
        for x in range(x0, min(x1, img.width)):
            px[x, y] = c


def draw_text(img, text, font_path, size, left, top, spacing=0.0,
              color=TEXT_COLOR):
    """Draw `text` with its ink box starting at (left, top).

    `spacing` widens the tracking; the source art is looser than the font's
    natural advance, so the glyphs have to be nudged apart to sit in the
    original slots.
    """
    font = ImageFont.truetype(font_path, size)
    pad = size
    width = int(sum(font.getlength(c) for c in text) + spacing * len(text)
                + 2 * pad)
    canvas = Image.new("L", (width, size * 3), 0)
    draw = ImageDraw.Draw(canvas)
    pen = pad
    for ch in text:
        draw.text((pen, size), ch, font=font, fill=255)
        pen += font.getlength(ch) + spacing

    ink = canvas.getbbox()
    mask = Image.new("L", img.size, 0)
    mask.paste(canvas.crop(ink), (left, top))
    img.paste(Image.new("RGB", img.size, color), (0, 0), mask)


def relabel_from_line(img, text):
    """Replace the mail panel's sender name on a 1920x1080 phone screenshot."""
    erase_band(img, FROM_LINE_BAND, row_colors(img, FROM_LINE_SAMPLE))
    draw_text(img, text, find_font(), 59, left=620, top=238, spacing=1.5)
    return img


def relabel_mail_row(img, text, band, sample, left, top, size=59, spacing=2.0):
    """Replace a sender name in a mail list row (PBG14A)."""
    erase_band(img, band, row_colors(img, sample))
    draw_text(img, text, find_font(), size, left=left, top=top, spacing=spacing)
    return img


def copy_region(img, donor, box):
    """Paste `donor`'s `box` onto `img` at the same coordinates."""
    img.paste(donor.convert("RGB").crop(box), box[:2])
    return img


# Stems whose edit needs a sibling screenshot; `transfer_images.py` resolves
# these donors and passes them in the listed order.
DONORS = {
    "PBG13A": ["PBG15C"],
    "PBG15B": ["PBG15C"],
    "PBG16A": ["PBG16B"],
}


def _fix_bezel(img, donor):
    copy_region(img, donor, BEZEL_STRIP_LEFT)
    copy_region(img, donor, BEZEL_STRIP_RIGHT)
    return img


def _fix_to_line(img, donor):
    copy_region(img, donor, TO_LINE_BAND)
    return img


# stem -> callable(image[, *donors]) -> image
EDITS = {
    "PBG17A": lambda im: relabel_from_line(im, "小菲莉丝"),
    "PBG17B": lambda im: relabel_from_line(im, "小菲莉丝"),
    "PBG17C": lambda im: relabel_from_line(im, "小菲莉丝"),
    "PBG14A": lambda im: relabel_mail_row(
        im, "琉华君", MAIL_ROW_BAND, MAIL_ROW_SAMPLE, left=812, top=186),
    "PBG13A": _fix_bezel,
    "PBG15B": _fix_bezel,
    "PBG16A": _fix_to_line,
}


def apply_edits(stem, img, donors=None):
    """Run every registered retouch for `stem`; unknown stems pass through.

    `donors` holds the already-processed sibling images named by
    `DONORS[stem]`, in that order.
    """
    fn = EDITS.get(stem)
    if fn is None:
        return img
    extra = tuple(donors or ())
    if img.mode == "RGBA":
        alpha = img.getchannel("A")
        out = fn(img.convert("RGB"), *extra).convert("RGBA")
        out.putalpha(alpha)
        return out
    return fn(img.convert("RGB"), *extra)
