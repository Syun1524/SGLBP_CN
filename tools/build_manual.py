"""Render the localised HELP pages and pack them into manual_cn.mpk.

The two HELP screens live in USRDIR/manual.mpk, which LanguageBarrier can swap
whole through `physicalFileRedirection`, exactly like script.mpk.  So the only
artifact here is a rebuilt manual.mpk under a new name:

    PAGE1.PNG + PAGE2.PNG  ->  work/manual_cn.mpk

  --no-deploy  build into work/ but leave DIST_CN and the game untouched
  --dry-run    report which pages would be re-rendered, write nothing
  --force      re-render the pages even if the outputs look current

Pages are only re-rendered when a source image or manual_images.py is newer than
work/manual/PAGE<N>.PNG, so the packed archive normally reuses the existing art.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import glyphlib  # noqa: E402
import manual_images  # noqa: E402
import mpk  # noqa: E402
import textlib  # noqa: E402

OUT_MPK = os.path.join(textlib.ROOT, "work", "manual_cn.mpk")
# File ids in the original archive: PAGE1 is 0, PAGE2 is 1.
IDS = {1: 0, 2: 1}


def build(dry_run=False, force=False):
    """Pack whatever is in work/manual and register the redirect.

    Rendering only happens when a source page or the renderer itself is newer
    than the output, so hand-tweaked pages survive an `update_all.py` run.
    Returns candidates in update_all's `(src, basename, fresh)` convention.
    """
    if dry_run:
        for page in (1, 2):
            state = "render" if force or manual_images.stale(page) else "reuse"
            print("page %d: %s %s" % (
                page, state,
                os.path.join(manual_images.OUT_DIR, manual_images.NAMES[page])))
        print("dry run, nothing written")
        return []
    pages = manual_images.build_all(force=force)
    toc = [(IDS[page], pages[page], manual_images.NAMES[page])
           for page in sorted(pages)]
    mpk.pack(toc, OUT_MPK)
    print("packed %s (%d bytes)" % (OUT_MPK, os.path.getsize(OUT_MPK)))
    candidates = [(OUT_MPK, "manual_cn.mpk", False)]
    if glyphlib.sync_physical({"manual.mpk": "manual_cn.mpk"}):
        # patchdef.json is deployed like any other asset, so a new redirection
        # has to make the copy list or the game keeps loading the original.
        candidates.append((glyphlib.PATCHDEF, "patchdef.json", True))
    return candidates


def out_of_sync(src, name):
    for d in textlib.DEPLOY_DIRS:
        dst = os.path.join(d, name)
        if not os.path.isfile(dst):
            return True
        with open(dst, "rb") as a, open(src, "rb") as b:
            if a.read() != b.read():
                return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-deploy", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true",
                    help="re-render the pages even if the outputs look current")
    args = ap.parse_args()

    if args.dry_run:
        build(dry_run=True, force=args.force)
        return

    deploy = [(src, name) for src, name, _ in build(force=args.force)
              if out_of_sync(src, name)]
    if not deploy:
        print("manual_cn.mpk is up to date, nothing to deploy")
        return
    if args.no_deploy:
        print("skipped deploy")
        return
    for dst in textlib.deploy(deploy):
        print("deployed %s" % dst)


if __name__ == "__main__":
    main()
