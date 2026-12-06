"""Dump every string of work/cnscript/*.SCX into work/cn_text.tsv.

Columns: file <TAB> index <TAB> text

  index = string index inside the SCX string table (never shifts)
  text  = the whole string in bracket notation, e.g.
          [name]红莉栖[line]「不好了（ヤバイ）……[%p]

Tags are the ones CommitteeOfZero/sc3tools writes, so [ruby-base],
[ruby-center-per-char], [color index="8000"] and friends can be typed straight
into the table. A literal [ or ] is written \\[ and \\]; a literal backslash is
\\\\; a tab is \\t. Linebreaks inside a string become [linebreak].

Edit the text column in any editor, then run import_text.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scx  # noqa: E402
import textlib  # noqa: E402


def main():
    charset = textlib.load_charset()
    names = textlib.scx_names()
    if not names:
        raise SystemExit("no *.SCX in %s" % textlib.CNSCRIPT_DIR)

    rows = []
    used = set()
    for name in names:
        s = textlib.load_scx(name, charset)
        for idx, toks in enumerate(s.strings):
            rows.append((name, idx, scx.render_tokens(toks)))
            for t in toks:
                if isinstance(t, scx.TextToken):
                    used.update(t.text)
    used.discard("\n")

    with open(textlib.TSV_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(textlib.HEADER + "\n")
        for name, idx, text in rows:
            f.write("%s\t%d\t%s\n" % (name, idx, text))

    present = set(charset)
    missing = sorted(used - present)
    print("files: %d" % len(names))
    print("rows: %d" % len(rows))
    print("tsv: %s (%d bytes)" % (textlib.TSV_PATH, os.path.getsize(textlib.TSV_PATH)))
    print("chars used: %d, charset: %d" % (len(used), len(present)))
    if missing:
        print("NOT IN CHARSET (%d): %s"
              % (len(missing), "".join(missing[:60])))
    else:
        print("all used chars present in charset")


if __name__ == "__main__":
    main()
