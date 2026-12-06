"""Write work/cn_text.tsv back into work/cnscript/*.SCX, then repack and deploy.

Text only: characters outside the charset abort the run instead of being added.
Use update_all.py when the edit may introduce new characters, since it also
regrows the charset, redraws the texture and repacks c0data.mpk.

Only files whose rows actually changed are rewritten, so a full export/import
cycle leaves work/cnscript byte-identical. Rows are matched by (file, index);
changing the index column is rejected because it means lines were inserted or
deleted, which would silently shift the script.

The text column is a whole string in bracket notation, so [ruby-base],
[ruby-center-per-char] and friends can be added or moved. Tags are validated
before anything is written; a malformed one aborts the run.

  --no-deploy   only rebuild work/cnscript and work/cnscript.mpk
  --dry-run     report what would change without touching anything
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scx  # noqa: E402
import textlib  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tsv", default=textlib.TSV_PATH)
    ap.add_argument("--no-deploy", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not os.path.exists(args.tsv):
        raise SystemExit("missing %s (run export_text.py first)" % args.tsv)

    charset = textlib.load_charset()
    charmap = scx.build_charmap(charset)
    loaded, changed, problems = textlib.apply_edits(
        charset, textlib.read_tsv(args.tsv))

    rewritten = []
    for name, count in changed:
        try:
            blob = loaded[name].rebuild(charmap)
        except ValueError as e:
            problems.append("%s: %s (run update_all.py to add these glyphs)"
                            % (name, e))
            continue
        rewritten.append((name, count))
        if not args.dry_run:
            textlib.write_scx(name, blob)

    if problems:
        print("--- cannot import ---")
        for p in problems:
            print(p)
        raise SystemExit(1)

    if not rewritten:
        print("no changes in %s" % args.tsv)
        return

    print("changed %d run(s) in %d file(s)%s"
          % (sum(c for _, c in rewritten), len(rewritten),
             " (dry run)" if args.dry_run else ""))
    for name, count in rewritten:
        print("  %s  %d" % (name, count))
    if args.dry_run:
        return

    out_mpk = textlib.pack_mpk()
    print("packed %s (%d bytes)" % (out_mpk, os.path.getsize(out_mpk)))
    if args.no_deploy:
        print("skipped deploy")
        return
    for dst in textlib.deploy([(out_mpk, "cnscript.mpk")]):
        print("deployed %s" % dst)


if __name__ == "__main__":
    main()
