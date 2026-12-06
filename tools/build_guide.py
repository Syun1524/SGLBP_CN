"""Encode the Chinese system screens into the DDS assets c0data.mpk carries.

`system.mpk` holds a handful of full-screen DDS textures (the in-game guide
sheet, the config screens, the data menu).  LanguageBarrier cannot swap those
files directly - only whole archives move through `physicalFileRedirection` -
so each one is instead re-encoded as a DDS and carried inside c0data.mpk.

Two things can happen to the encoded file, depending on whether CoZ already
ships a replacement for that slot:

* `GUIDE.DDS` - CoZ left the Japanese sheet alone, so the file lands in
  `work/c0data_cn/` as an *extra* and `glyphlib` appends it with a fresh id and
  writes the `fileRedirection` entry that points at it.
* `OPTION.dds` / `DATA01.dds` - CoZ already redirects these slots to its own
  English art at c0data ids 53/54.  Our file simply overwrites those base
  entries in place, so no new id or redirection is needed and CoZ's
  `fileRedirection` keeps working untouched.

Every source PNG is authored at the exact size and layout of the shipped DDS,
so the original file doubles as the header template: the encoded output copies
its 128 byte header verbatim and only replaces the block data.  Dimensions,
FourCC and mip count therefore cannot drift from what the engine expects.

Usage:
    python tools/build_guide.py            # rebuild stale targets
    python tools/build_guide.py --force    # rebuild everything
    python tools/build_guide.py --dry-run  # report only, write nothing
"""
import argparse
import hashlib
import json
import os
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import dds  # noqa: E402
import glyphlib  # noqa: E402
import textlib  # noqa: E402

SRC_DIR = os.path.join(textlib.ROOT, "待汉化系统图片", "system.mpk")
ENCODED_STATE = os.path.join(textlib.ROOT, "work", "dds_encoded.json")

# Output name in work/c0data_cn -> (localised PNG, shipped DDS used as template).
# The output name must match the archive entry it replaces *exactly*, because
# `glyphlib.read_extras` compares against the base TOC case-insensitively but
# `c0data_toc` packs the name as-is: GUIDE is appended (any spelling), while
# OPTION/DATA01 have to hit CoZ's existing base slots, which are lowercase.
SCREENS = {
    "GUIDE.DDS": ("GUIDE.cn.png", "GUIDE.DDS"),
    "OPTION.dds": ("OPTION.cn.png", "OPTION.DDS"),
    "DATA01.dds": ("DATA01.cn.png", "DATA01.DDS"),
}


def out_path(name):
    return os.path.join(glyphlib.C0DATA_DIR, name)


def missing_sources(name):
    """The localised PNG and the DDS used as a header template, if absent.

    Neither is distributed with the repository, so an encoder step can only run
    where the source art has been restored.  Callers use this to leave the
    already-built output alone instead of failing on a missing file.
    """
    png, template = SCREENS[name]
    return [os.path.join(SRC_DIR, p) for p in (png, template)
            if not os.path.isfile(os.path.join(SRC_DIR, p))]


def load_encoded():
    """Hashes of the files this script last wrote, keyed by output name."""
    if not os.path.isfile(ENCODED_STATE):
        return {}
    try:
        with open(ENCODED_STATE, encoding="utf-8") as f:
            return json.load(f)
    except ValueError:
        return {}


def write_encoded(state):
    with open(ENCODED_STATE, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(state, indent=4, sort_keys=True) + "\n")


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def stale(name, force=False):
    """True when `name` has to be encoded instead of reused.

    The recorded hash matters for the base-slot targets: `glyphlib` re-extracts
    work/c0data_cn from CoZ's archive whenever an entry goes missing, which puts
    CoZ's English art back under the same name and the same size.  Comparing
    mtimes alone would then keep that art and ship English to a Chinese screen.
    """
    out = out_path(name)
    if force or not os.path.isfile(out):
        return True
    if load_encoded().get(name.upper()) != digest(out):
        return True
    png, template = SCREENS[name]
    if missing_sources(name):
        # The source art is not distributed with the repository, so a checkout
        # without it keeps the encoded screen it already has.
        return False
    newest = max(os.path.getmtime(os.path.join(SRC_DIR, png)),
                 os.path.getmtime(os.path.join(SRC_DIR, template)),
                 os.path.getmtime(__file__),
                 os.path.getmtime(dds.__file__))
    return newest > os.path.getmtime(out)


def build(force=False, dry_run=False):
    """Encode every stale screen.  Returns the names that were (re)written."""
    written = []
    state = load_encoded()
    for name in sorted(SCREENS):
        png, template = SCREENS[name]
        missing = missing_sources(name)
        if missing and (force or not os.path.isfile(out_path(name))):
            print("dds    %-12s skip, no source art (%s)"
                  % (name, os.path.relpath(missing[0], textlib.ROOT)))
            continue
        if not stale(name, force):
            print("dds    %-12s reuse" % name)
            continue
        if dry_run:
            print("dds    %-12s encode %s" % (name, os.path.join(SRC_DIR, png)))
            continue
        rgba = np.array(Image.open(os.path.join(SRC_DIR, png)).convert("RGBA"))
        out = out_path(name)
        size = dds.write_bc3(out, rgba, os.path.join(SRC_DIR, template))
        state[name.upper()] = digest(out)
        print("dds    %-12s %d bytes -> %s"
              % (name, size, os.path.relpath(out, textlib.ROOT)))
        written.append(name)
    if written and not dry_run:
        write_encoded(state)
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true",
                    help="re-encode even when the output looks current")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    written = build(force=args.force, dry_run=args.dry_run)
    if args.dry_run:
        print("dry run, nothing written")
    elif written:
        print("\nnow run: python tools\\update_all.py")
    else:
        print("all screens up to date")


if __name__ == "__main__":
    main()
