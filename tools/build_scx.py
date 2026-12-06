"""Build the Chinese enscript set.

Base: work/enscript/*.SCX (the CoZ English script, byte-identical to
enscript.mpk), parsed with the CoZ charset.

Translation: SteinsGate_LBP_CHS_v2.1_patch/berd/script.json -> "data", applied
with the exact semantics of MagesTools' SCX.ApplyPatch (MagesLib/Script/SCX.cs):

    i = 0
    for transform in data:
        s = strings[i]; i += 1
        while not s.has_text():        # pure control string -> skipped
            s = strings[i]; i += 1
        if transform is None:          # keep the original text
            continue
        j = 0
        for tok in s.tokens:
            if isinstance(tok, TextToken):
                if j == len(transform):
                    tok.text = ""      # translation has fewer runs than the original
                else:
                    tok.text = transform[j]; j += 1
        # surplus transform entries are ignored (logged)

Rebuild keeps the bytecode, the return-address blob between the return table
and the string data, and any unreferenced trailing string data, so untouched
files round-trip byte for byte.
"""
import glob
import json
import os
import struct
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import scx  # noqa: E402

ENSCRIPT_DIR = os.path.join(ROOT, "work", "enscript")
TRANSFORM_JSON = os.path.join(ROOT, "SteinsGate_LBP_CHS_v2.1_patch", "berd", "script.json")
CHARSET_JSON = os.path.join(ROOT, "work", "charset_cn.json")
OUT_DIR = os.path.join(ROOT, "work", "cnscript")
COZ_PATCHDEF = os.path.join(ROOT, "SGLBPPatch-v1.0.0-Setup", "DIST",
                           "languagebarrier", "patchdef.json")


def load_charset():
    if os.path.exists(CHARSET_JSON):
        with open(CHARSET_JSON, encoding="utf-8") as f:
            return json.load(f)
    with open(COZ_PATCHDEF, encoding="utf-8") as f:
        return json.load(f)["base"]["charset"]


def clean(value):
    """Strip artefacts left behind by the MagesTools text exporter."""
    return value.replace("\ufeff", "")


def apply_transforms(strings, rows, log):
    i = 0
    for n, transform in enumerate(rows):
        while i < len(strings) and not scx.has_text(strings[i]):
            i += 1
        if i >= len(strings):
            log.append("row %d: ran out of strings" % n)
            return
        toks = strings[i]
        i += 1
        if transform is None:
            continue
        j = 0
        for tok in toks:
            if not isinstance(tok, scx.TextToken):
                continue
            if j < len(transform):
                tok.text = clean(transform[j])
                j += 1
            else:
                tok.text = ""
        if j != len(transform):
            log.append("row %d: %d surplus translation runs" % (n, len(transform) - j))


def main():
    charset = load_charset()
    print("charset: %d chars (%d distinct)" % (len(charset), len(set(charset))))
    charmap = scx.build_charmap(charset)

    with open(TRANSFORM_JSON, encoding="utf-8") as f:
        data = json.load(f)["data"]

    os.makedirs(OUT_DIR, exist_ok=True)
    files = sorted(glob.glob(os.path.join(ENSCRIPT_DIR, "*.SCX")))
    changed = translated = 0
    problems = []

    for path in files:
        name = os.path.basename(path)
        with open(path, "rb") as f:
            buf = f.read()
        s = scx.Scx(buf, charset)
        rows = data.get(name)
        log = []
        if rows:
            apply_transforms(s.strings, rows, log)
            translated += 1
            if log:
                problems.append((name, log))
        out = s.rebuild(charmap)
        if out != buf:
            changed += 1
        with open(os.path.join(OUT_DIR, name), "wb") as f:
            f.write(out)

    print("files: %d, translated: %d, byte-changed: %d"
          % (len(files), translated, changed))
    if problems:
        print("--- adjustment log ---")
        for name, log in problems:
            for line in log:
                print("%s %s" % (name, line))


if __name__ == "__main__":
    main()
