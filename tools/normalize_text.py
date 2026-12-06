"""Rewrite the full-width letters and digits in work/cn_text.tsv as half-width.

The Chinese text inherited from fengberd/MagesTools was typeset with full-width
Ａ-Ｚ ａ-ｚ ０-９, which cost 27 px per glyph in the game's font against 14-18 px
for the ASCII forms. Converting them makes latin runs read as latin again and
shortens every affected line, so nothing can start overflowing.

The charset already holds ASCII at ids 1-127, so this needs no glyph work; run
update_all.py afterwards to rewrite the scripts and repack.

  --tsv      table to edit (default work/cn_text.tsv)
  --dry-run  report what would change without writing
  --space    also turn the U+3000 sitting between two latin words into a
             half-width space; U+3000 used as CJK padding is always kept

Only the text column is touched, and inside it only literal characters: tag
payloads ([color index="8000"] ...) and escape sequences (\\[ \\] \\\\ \\t) are
copied through untouched, because turning the A-F of a hex payload into
full-width would corrupt the tag.

Rows are edited in place, one line at a time, so the file keeps its exact
format (no BOM, LF endings, untouched rows byte-identical).
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import textlib  # noqa: E402

IDEO_SPACE = "\u3000"
HALFWIDTH = set("0123456789"
                "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
                "abcdefghijklmnopqrstuvwxyz")

TABLE = {}
for _i in range(10):
    TABLE[chr(0xFF10 + _i)] = chr(ord("0") + _i)
for _i in range(26):
    TABLE[chr(0xFF21 + _i)] = chr(ord("A") + _i)
    TABLE[chr(0xFF41 + _i)] = chr(ord("a") + _i)

_CONVERT = TABLE
_UNESCAPED = {"t": "\t", "n": "\n", "\\": "\\", "[": "[", "]": "]"}


def split_tagged(text):
    """Split tagged text into ('c', char) items and ('t', "[raw tag]") items.

    Escape sequences collapse to the character they stand for, so the conversion
    below sees real text characters only and can never touch a tag payload such
    as the hex in [color index="8000"].
    """
    items = []
    buf = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "\\" and i + 1 < n:
            e = text[i + 1]
            buf.append({"t": "\t", "n": "\n"}.get(e, e))
            i += 2
            continue
        if c == "[":
            close = text.find("]", i + 1)
            if close > 0:
                if buf:
                    items.extend(("c", ch) for ch in buf)
                    buf = []
                items.append(("t", text[i:close + 1]))
                i = close + 1
                continue
        buf.append(c)
        i += 1
    if buf:
        items.extend(("c", ch) for ch in buf)
    return items


def join_tagged(items):
    out = []
    for kind, value in items:
        if kind == "t":
            out.append(value)
        elif value in _ESCAPED:
            out.append("\\" + _ESCAPED[value])
        else:
            out.append(value)
    return "".join(out)


_ESCAPED = {c: e for e, c in _UNESCAPED.items()}


def convert(text, space=False):
    """Half-width every full-width alphanumeric in the text parts of `text`."""
    items = split_tagged(text)
    chars = []
    for kind, value in items:
        if kind == "c":
            chars.append(_CONVERT.get(value, value))
        else:
            chars.append((kind, value))
    if space:
        for i, item in enumerate(chars):
            if not isinstance(item, str):
                continue
            if item != IDEO_SPACE:
                continue
            prev = chars[i - 1] if i else ""
            nxt = chars[i + 1] if i + 1 < len(chars) else ""
            if isinstance(prev, str) and isinstance(nxt, str) \
                    and prev in HALFWIDTH and nxt in HALFWIDTH:
                chars[i] = " "
    out = []
    for item in chars:
        if isinstance(item, str):
            out.append(("c", item))
        else:
            out.append(item)
    return join_tagged(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tsv", default=textlib.TSV_PATH)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--space", action="store_true")
    args = ap.parse_args()

    with open(args.tsv, "rb") as f:
        raw = f.read()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise SystemExit("%s starts with a BOM; export_text.py never writes one"
                         % args.tsv)
    lines = raw.decode("utf-8").split("\n")

    rows = chars = 0
    narrow_space = 0
    pending_space = 0
    per_file = {}
    samples = []
    for i, line in enumerate(lines):
        if i == 0 and line == textlib.HEADER:
            continue
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            raise SystemExit("line %d: expected 3 columns, got %d"
                             % (i + 1, len(parts)))
        old = parts[2]
        new = convert(old, args.space)
        if convert(old, True) != new:
            pending_space += 1
        if new == old:
            continue
        rows += 1
        chars += sum(1 for a, b in zip(old, new) if a != b)
        narrow_space += sum(1 for a, b in zip(old, new)
                            if a == IDEO_SPACE and b == " ")
        per_file[parts[0]] = per_file.get(parts[0], 0) + 1
        if len(samples) < 5:
            samples.append((old, new))
        parts[2] = new
        lines[i] = "\t".join(parts)

    if not rows:
        print("no full-width letters or digits left in %s" % args.tsv)
        return

    print("%s %d run(s) in %d file(s), %d character(s)%s"
          % ("would change" if args.dry_run else "changed",
             rows, len(per_file), chars, " (dry run)" if args.dry_run else ""))
    if narrow_space:
        print("  of which %d are U+3000 narrowed to a half-width space"
              % narrow_space)
    for before, after in samples:
        print("  %s" % before)
        print("→ %s" % after)
    if pending_space:
        print("note: %d run(s) keep a U+3000 between two latin words; "
              "re-run with --space to narrow those too" % pending_space)

    if args.dry_run:
        print("dry run, nothing written")
        return
    with open(args.tsv, "wb") as f:
        f.write("\n".join(lines).encode("utf-8"))
    print("wrote %s (%d bytes)" % (args.tsv, os.path.getsize(args.tsv)))


if __name__ == "__main__":
    main()
