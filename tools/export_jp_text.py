"""Dump every string of work/orig_script/*.SCX into work/jp_text.tsv.

The original Japanese script uses the stock SC3 glyph table, which is the
`resources/sglbp/charset.utf8` table shipped by CommitteeOfZero/sc3tools. It is
cached as work/charset_jp.json (a JSON string, 2845 glyphs) because the CoZ
patch charset in patchdef.json is a reordered table that decodes kana fine but
scrambles kanji.

Columns match export_text.py: file <TAB> index <TAB> text, with the whole string
written in sc3tools bracket notation.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scx  # noqa: E402
import textlib  # noqa: E402

ROOT = textlib.ROOT
ORIG_DIR = os.path.join(ROOT, "work", "orig_script")
CHARSET_JSON = os.path.join(ROOT, "work", "charset_jp.json")
TSV_PATH = os.path.join(ROOT, "work", "jp_text.tsv")


def load_charset():
    with open(CHARSET_JSON, encoding="utf-8") as f:
        return json.load(f)


def scx_names():
    return sorted(n for n in os.listdir(ORIG_DIR) if n.upper().endswith(".SCX"))


def main():
    charset = load_charset()
    names = scx_names()
    if not names:
        raise SystemExit("no *.SCX in %s" % ORIG_DIR)

    rows = []
    used = set()
    for name in names:
        with open(os.path.join(ORIG_DIR, name), "rb") as f:
            data = f.read()
        try:
            s = scx.Scx(data, charset)
        except ValueError as e:
            raise SystemExit("%s cannot be parsed: %s" % (name, e))
        for idx, toks in enumerate(s.strings):
            rows.append((name, idx, scx.render_tokens(toks)))
            for t in toks:
                if isinstance(t, scx.TextToken):
                    used.update(t.text)
    used.discard("\n")

    with open(TSV_PATH, "w", encoding="utf-8", newline="\n") as f:
        f.write(textlib.HEADER + "\n")
        for name, idx, text in rows:
            f.write("%s\t%d\t%s\n" % (name, idx, text))

    present = set(charset)
    missing = sorted(used - present)
    print("files: %d" % len(names))
    print("rows: %d" % len(rows))
    print("tsv: %s (%d bytes)" % (TSV_PATH, os.path.getsize(TSV_PATH)))
    print("chars used: %d, charset: %d" % (len(used), len(present)))
    if missing:
        print("NOT IN CHARSET (%d): %s"
              % (len(missing), "".join(missing[:60])))
    else:
        print("all used chars present in charset")


if __name__ == "__main__":
    main()
