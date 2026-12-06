"""Shared helpers for the Chinese script text export/import round trip.

Ground truth is work/cnscript/*.SCX (the shipped Chinese script). The TSV is a
flat, index-keyed view of every string in those files, so editing it can never
shift a line the way script.json can.

Each row holds a whole string rather than one text run, written in the bracket
notation that CommitteeOfZero/sc3tools uses: plain text plus tags such as
[ruby-base] or [color index="8000"]. That is what lets an edit change the tag
structure of a line (insert ruby emphasis, recolor half a sentence), which the
older run-per-row layout could not express.
"""
import glob
import json
import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import mpk  # noqa: E402
import scx  # noqa: E402

CNSCRIPT_DIR = os.path.join(ROOT, "work", "cnscript")
CHARSET_JSON = os.path.join(ROOT, "work", "charset_cn.json")
TSV_PATH = os.path.join(ROOT, "work", "cn_text.tsv")
ENSCRIPT_MPK = os.path.join(ROOT, "SGLBPPatch-v1.0.0-Setup", "DIST",
                           "languagebarrier", "enscript.mpk")
OUT_MPK = os.path.join(ROOT, "work", "cnscript.mpk")
DEPLOY_DIRS = [
    os.path.join(ROOT, "work", "DIST_CN", "languagebarrier"),
    r"D:\Program Files (x86)\Steam\steamapps\common\SG_Phenogram\languagebarrier",
]

HEADER = "\t".join(["file", "index", "text"])


def load_charset():
    with open(CHARSET_JSON, encoding="utf-8") as f:
        return json.load(f)


def scx_names():
    return sorted(os.path.basename(p) for p in
                  glob.glob(os.path.join(CNSCRIPT_DIR, "*.SCX")))


def load_scx(name, charset):
    with open(os.path.join(CNSCRIPT_DIR, name), "rb") as f:
        data = f.read()
    try:
        return scx.Scx(data, charset)
    except ValueError as e:
        raise SystemExit(
            "%s cannot be parsed with the current charset (%d glyphs): %s\n"
            "The charset is probably smaller than the one these scripts were "
            "written with. Restore work/charset_cn.json, or re-run "
            "export_text.py after the charset matches."
            % (name, len(charset), e))


def read_tsv(path):
    """Return {name: {index: tagged_text}}."""
    with open(path, encoding="utf-8", newline="") as f:
        lines = f.read().split("\n")
    if lines and lines[0] == HEADER:
        lines = lines[1:]
    table = {}
    for lineno, line in enumerate(lines, 1):
        if not line:
            continue
        parts = line.split("\t")
        if len(parts) != 3:
            raise SystemExit(
                "line %d: expected 3 columns (file, index, text), got %d\n"
                "If this is the old 4-column table, it is superseded: each row "
                "now holds the whole string with its tags, e.g.\n"
                "  SGFD2_DAR03A.SCX\t186\t[name]红莉栖[line]「……[%p]"
                % (lineno, len(parts)))
        name, idx, text = parts
        if not idx.isdigit():
            raise SystemExit("line %d: index must be an integer" % lineno)
        per_file = table.setdefault(name, {})
        idx = int(idx)
        if idx in per_file:
            raise SystemExit("line %d: %s index %d listed twice"
                             % (lineno, name, idx))
        per_file[idx] = text
    return table


def apply_edits(charset, table):
    """Load every SCX and overlay the tsv rows onto it.

    Returns (loaded, changed, problems): `loaded` maps file name to a parsed
    Scx object, `changed` lists (name, string_count) for files that really
    differ. Rows are matched by string index, and only the indices present in
    the table are touched, so untouched strings keep their exact byte layout.
    """
    loaded = {}
    changed = []
    problems = []
    names = scx_names()

    unknown = sorted(set(table) - set(names))
    if unknown:
        raise SystemExit("tsv references unknown files: %s" % ", ".join(unknown))

    for name in names:
        s = load_scx(name, charset)
        loaded[name] = s
        edits = table.get(name)
        if not edits:
            continue

        out_of_range = sorted(i for i in edits if i >= len(s.strings))
        for idx in out_of_range:
            problems.append("%s: index %d out of range (max %d)"
                            % (name, idx, len(s.strings) - 1))
        if out_of_range:
            continue

        count = 0
        for idx in sorted(edits):
            try:
                tokens = scx.parse_tagged(edits[idx], lineno=None)
            except ValueError as e:
                problems.append("%s %d: %s" % (name, idx, e))
                continue
            if scx.same_tokens(tokens, s.strings[idx]):
                continue
            s.strings[idx] = tokens
            count += 1
        if count:
            changed.append((name, count))
    return loaded, changed, problems


def required_chars(loaded):
    """Every character the scripts will need rendered."""
    chars = set()
    for s in loaded.values():
        for toks in s.strings:
            for t in toks:
                if isinstance(t, scx.TextToken):
                    chars.update(t.text)
    chars.discard("\n")
    return chars


def write_scx(name, blob):
    with open(os.path.join(CNSCRIPT_DIR, name), "wb") as f:
        f.write(blob)


def pack_mpk():
    """Pack work/cnscript into work/cnscript.mpk using the enscript.mpk TOC."""
    entries = mpk.read_index(ENSCRIPT_MPK)
    toc = []
    for e in entries:
        path = os.path.join(CNSCRIPT_DIR, e.name)
        if not os.path.exists(path):
            raise SystemExit("missing script: %s" % e.name)
        toc.append((e.id, path, e.name))
    mpk.pack(toc, OUT_MPK)
    packed = mpk.read_index(OUT_MPK)
    if [e.name for e in packed] != [e.name for e in entries]:
        raise SystemExit("packed TOC names do not match enscript.mpk")
    if [e.id for e in packed] != [e.id for e in entries]:
        raise SystemExit("packed TOC ids do not match enscript.mpk")
    return OUT_MPK


def deploy(pairs):
    """Copy [(src, name)] next to the patch config and into the game.

    `name` may carry subdirectories (`subs/fonts/x.otf`); they are created as
    needed, which is how the subtitle tree gets installed.
    """
    done = []
    for d in DEPLOY_DIRS:
        if not os.path.isdir(d):
            print("skip (missing): %s" % d)
            continue
        for src, name in pairs:
            dst = os.path.join(d, name)
            parent = os.path.dirname(dst)
            if parent and not os.path.isdir(parent):
                os.makedirs(parent)
            with open(src, "rb") as f:
                data = f.read()
            with open(dst, "wb") as out:
                out.write(data)
            done.append(dst)
    return done
