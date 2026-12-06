"""Rebuild every generated asset from work/cn_text.tsv in one step.

Edit the TSV, run this, play.  It walks the whole chain:

    cn_text.tsv -> work/cnscript/*.SCX -> work/cnscript.mpk
                -> charset (grown if the new text needs glyphs)
                -> FONT_A.png + widths.bin -> work/c0data_cn.mpk
                -> patchdef.json base.charset
                -> system screens -> DDS -> work/c0data_cn.mpk (appended)
                -> manual help pages -> work/manual_cn.mpk
                -> work/subs_out -> languagebarrier/subs
                -> work/DIST_CN and the game directory

Steps with nothing to do are skipped: editing a line to use only characters
that already exist rewrites the script and nothing else, because regenerating
the texture and repacking the 130 MB c0data.mpk is the slow part.

  --tsv PATH    read a different TSV (default work/cn_text.tsv)
  --no-deploy   build into work/ but leave DIST_CN and the game untouched
  --no-font     regenerate the script but never touch the charset or texture
  --force-font  redraw the texture even if the charset did not change
  --dry-run     report the plan without writing anything

Glyphs are only ever appended to the charset, because a glyph id *is* its
index into charset and into the texture, so removing one would shift every
later character.  Dropping unused glyphs therefore only happens by hand, and
it needs two passes: first delete the characters from the text and run this
(which rewrites the SCX files while the charset is still wide), then shrink
work/charset_cn.json and run it again to rebuild the texture.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import build_guide  # noqa: E402
import build_manual  # noqa: E402
import build_subs  # noqa: E402
import glyphlib  # noqa: E402
import scx  # noqa: E402
import textlib  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tsv", default=textlib.TSV_PATH)
    ap.add_argument("--no-deploy", action="store_true")
    ap.add_argument("--no-font", action="store_true")
    ap.add_argument("--force-font", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(args.tsv):
        raise SystemExit("missing %s (run export_text.py first)" % args.tsv)

    charset = textlib.load_charset()
    table = textlib.read_tsv(args.tsv)
    loaded, changed, problems = textlib.apply_edits(charset, table)
    if problems:
        print("--- cannot import ---")
        for p in problems:
            print(p)
        raise SystemExit(1)

    # The DDS screens must be in work/c0data_cn before the repack below, since
    # glyphlib decides what the archive carries by looking at that directory.
    build_guide.build(dry_run=args.dry_run)

    # Text first: the charset is derived from what the scripts will contain.
    try:
        font = glyphlib.sync(charset, textlib.required_chars(loaded),
                             force=args.force_font, dry_run=args.dry_run)
    except glyphlib.GlyphError as e:
        raise SystemExit("glyph pipeline: %s" % e)
    charmap = scx.build_charmap(font["charset"])

    print("charset %d glyphs%s, texture %dx%d"
          % (len(font["charset"]), " (+%d new)" % len(font["added"])
             if font["added"] else "", font["size"][0], font["size"][1]))
    if font["added"]:
        print("  new: %s" % font["added"])
    if font["reasons"]:
        print("  texture: %s" % "; ".join(font["reasons"]))

    # Now the characters are known to be encodable.
    rewritten = []
    for name, count in changed:
        s = loaded[name]
        try:
            blob = s.rebuild(charmap)
        except ValueError as e:
            raise SystemExit("%s: %s" % (name, e))
        rewritten.append((name, count))
        if not args.dry_run:
            textlib.write_scx(name, blob)

    if rewritten:
        print("changed %d run(s) in %d file(s)"
              % (sum(c for _, c in rewritten), len(rewritten)))
        for name, count in rewritten:
            print("  %s  %d" % (name, count))
    else:
        print("script text unchanged")
    if args.dry_run:
        print("dry run, nothing written")
        return

    # Every artifact we know how to produce, with whether this run rebuilt it.
    candidates = []
    if rewritten or not os.path.isfile(textlib.OUT_MPK):
        # The SCX files on disk no longer match the packed archive (or there
        # is none yet), so the mpk has to be rebuilt from scratch.
        out = textlib.pack_mpk()
        print("packed %s (%d bytes)" % (out, os.path.getsize(out)))
        candidates.append((out, "cnscript.mpk", True))
    else:
        candidates.append((textlib.OUT_MPK, "cnscript.mpk", False))

    if font["widths"] and os.path.getsize(font["widths"]) != len(font["charset"]):
        # One byte per glyph: the engine reads charset-length bytes.
        raise SystemExit("widths.bin is %d bytes but the charset has %d glyphs"
                         % (os.path.getsize(font["widths"]), len(font["charset"])))
    candidates.append((font["c0data"], "c0data.mpk", bool(font["c0data"])))
    candidates.append((font["widths"], "widths.bin", bool(font["widths"])))
    candidates.append((glyphlib.PATCHDEF, "patchdef.json", bool(font["patchdef"])))

    # The HELP pages are independent of the script. Their renderer caches each
    # page against its source art, so this only costs a repack on most runs.
    candidates.extend(build_manual.build())

    # FMV subtitles: the movies are hooked by the DLL rather than the script, so
    # they cannot hitch a ride on cnscript.mpk. Copying the tree is cheap.
    candidates.extend(build_subs.build())

    # A previous run may have died between building and copying, or the game
    # directory may have been restored from a backup, so pick up anything
    # whose deployed copy is missing or stale. Several steps offer patchdef.json
    # (it carries charset, physicalFileRedirection and fmv), so it is deduped or
    # it would be copied once per producer.
    deploy, seen = [], set()
    for src, name, fresh in candidates:
        if not src or not os.path.isfile(src) or name in seen:
            continue
        if fresh or out_of_sync(src, name):
            seen.add(name)
            deploy.append((src, name))

    if not deploy:
        print("everything up to date, nothing to deploy")
        return
    if args.no_deploy:
        print("skipped deploy")
        return
    for dst in textlib.deploy(deploy):
        print("deployed %s" % dst)


def out_of_sync(src, name):
    """True when a deployed copy is missing or differs from the built file."""
    for d in textlib.DEPLOY_DIRS:
        dst = os.path.join(d, name)
        if not os.path.isfile(dst):
            return True
        with open(dst, "rb") as a, open(src, "rb") as b:
            if a.read() != b.read():
                return True
    return False


if __name__ == "__main__":
    main()
