"""Turn the Chinese images from the Ren'Py (mobile) release into 1920x1080
replacements for the Steam build's `c0data.mpk`.

The Ren'Py release is the official phone port of this very game, so its art
carries the official simplified-Chinese strings. Its native size is 1024x576,
exactly 1/1.875 of the Steam canvas and laid out pixel-identically, so a
LANCZOS upscale plus an unsharp pass gives a usable 1920x1080 asset.

The driver is `待汉化图片/`: every numbered asset there (`PBG09A.png`,
`IBG047A.1.PNG`, ...) is looked up in the Ren'Py archive as
`bg_<NAME>~ipad.jpg` / `system_<NAME>~ipad.png` (see `tools/rpa.py` for
extracting image.rpa into `work/rpa_ios`).

Results land in `work/img_cn/` with half-size previews in
`work/img_cn/preview/`. Nothing touches `work/c0data_cn/` until `--apply`;
afterwards run `python tools/update_all.py` to repack and deploy.

Usage:
    python tools/transfer_images.py            # generate + previews
    python tools/transfer_images.py --apply    # also install into c0data_cn
"""
import argparse
import os
import re
import sys

from PIL import Image, ImageFilter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import image_edits

Image.MAX_IMAGE_PIXELS = None

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = os.path.join(ROOT, "work")
RPA_IOS = os.path.join(WORK, "rpa_ios")
REF_DIR = os.path.join(ROOT, "待汉化图片")
C0DATA_DIR = os.path.join(WORK, "c0data_cn")
OUT_DIR = os.path.join(WORK, "img_cn")

TARGET = (1920, 1080)
REF_SIZE = (1024, 576)

# The `~ipad` art is normally the better source (1024x576, lossless upscale),
# but a few assets were shipped with the wrong language or an older revision on
# that variant. `PBG10A` is the known case: `~ipad` still has the Japanese
# strings (`受信メールＢＯＸ`) while `@2x~iphone` carries the Chinese ones.
VARIANT_OVERRIDE = {
    "PBG10A": "@2x~iphone",
}


def target_stems():
    """Asset stems listed in 待汉化图片 (tags like `.1` / `.en` stripped)."""
    seen = []
    for fn in sorted(os.listdir(REF_DIR)):
        st = os.path.splitext(fn)[0].split(".")[0]
        if st not in seen:
            seen.append(st)
    return seen


def ref_index():
    """Map a bare asset stem -> the Chinese reference file we extracted."""
    best = {}
    for fn in sorted(os.listdir(RPA_IOS)):
        part = fn.split("_", 1)[1] if "_" in fn else fn
        part = part.split("~")[0].split("@")[0]
        want = VARIANT_OVERRIDE.get(part)
        if want:
            rank = 0 if want in fn else 3
        else:
            # ~ipad (1024x576) beats @2x~iphone (960x540) beats ~iphone
            rank = 0 if "~ipad" in fn else (1 if "@2x" in fn else 2)
        cur = best.get(part)
        if cur is None or rank < cur[0]:
            best[part] = (rank, os.path.join(RPA_IOS, fn))
    return {k: v[1] for k, v in best.items()}


def upscale(path):
    im = Image.open(path)
    if im.mode not in ("RGBA", "LA"):
        im = im.convert("RGBA" if "A" in im.mode else "RGB")
    if im.size != REF_SIZE:
        im = im.resize(REF_SIZE, Image.LANCZOS)
    big = im.resize(TARGET, Image.LANCZOS)
    if big.mode != "RGBA":
        return big.filter(
            ImageFilter.UnsharpMask(radius=2.0, percent=120, threshold=3))
    # UnsharpMask would mangle the alpha channel, so sharpen only the colours
    rgb = big.convert("RGB").filter(
        ImageFilter.UnsharpMask(radius=2.0, percent=120, threshold=3))
    rgb = rgb.convert("RGBA")
    rgb.putalpha(big.split()[3])
    return rgb


# Only the stems another edit copies from are kept around; retaining every
# 1920x1080 RGBA frame would cost ~500 MB.
_DONOR_STEMS = {d for ds in image_edits.DONORS.values() for d in ds}
_donor_cache = {}


def render(st, refs, stack=()):
    """Upscale + retouch `st`, resolving any donor screenshots it needs."""
    cached = _donor_cache.get(st)
    if cached is not None:
        return cached
    src = refs.get(st)
    if src is None:
        return None
    donors = []
    for dep in image_edits.DONORS.get(st, ()):
        if dep in stack:
            raise SystemExit("donor cycle: %s" % " -> ".join(stack + (st, dep)))
        dep_img = render(dep, refs, stack + (st,))
        if dep_img is None:
            raise SystemExit("%s needs donor %s, which has no Ren'Py source"
                             % (st, dep))
        donors.append(dep_img)
    img = image_edits.apply_edits(st, upscale(src), donors)
    if st in _DONOR_STEMS:
        _donor_cache[st] = img
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="copy results into work/c0data_cn/ for repacking")
    ap.add_argument("--only", default=None,
                    help="only process entries whose name matches this regex")
    ap.add_argument("--skip", default=None,
                    help="skip entries whose name matches this regex")
    args = ap.parse_args()
    only = re.compile(args.only, re.I) if args.only else None
    skip = re.compile(args.skip, re.I) if args.skip else None

    if not os.path.isdir(RPA_IOS):
        raise SystemExit("work\\rpa_ios missing - extract image.rpa first "
                         "(python tools\\rpa.py)")
    refs = ref_index()

    os.makedirs(OUT_DIR, exist_ok=True)
    prev_dir = os.path.join(OUT_DIR, "preview")
    os.makedirs(prev_dir, exist_ok=True)

    done = 0
    missing = []
    for st in target_stems():
        if only and not only.search(st):
            continue
        if skip and skip.search(st):
            continue
        src = refs.get(st)
        if src is None:
            missing.append(st)
            continue
        img = render(st, refs)
        img.save(os.path.join(OUT_DIR, st + ".png"), "PNG", optimize=True)
        img.convert("RGB").resize((960, 540), Image.LANCZOS).save(
            os.path.join(prev_dir, st + ".jpg"), quality=90)
        used = os.path.basename(src)
        if st in VARIANT_OVERRIDE:
            print("ok     %-12s <- %s (override)" % (st, used))
        else:
            print("ok     %-12s <- %s" % (st, used))
        done += 1

    print("\n%d images -> %s" % (done, OUT_DIR))
    if missing:
        print("no Ren'Py source: %s" % ", ".join(sorted(missing)))
    if not args.apply:
        print("review work\\img_cn\\preview\\, then re-run with --apply")
        return

    for fn in os.listdir(OUT_DIR):
        src = os.path.join(OUT_DIR, fn)
        if os.path.isfile(src):
            with open(src, "rb") as fh:
                data = fh.read()
            with open(os.path.join(C0DATA_DIR, fn), "wb") as fh:
                fh.write(data)
    print("installed into %s\nnow run: python tools\\update_all.py" % C0DATA_DIR)


if __name__ == "__main__":
    main()
