"""Keep the glyph pipeline in sync with the Chinese script.

A glyph id is just an index into the charset that patchdef.json hands to the
engine, and the font texture is drawn in that same order, so new characters may
only ever be appended at the end.  Everything here exists to make that append
automatic: grow the charset, redraw the texture, swap it into c0data.mpk and
rewrite patchdef.json.

The expensive steps (fontgen ~5 s, a 130 MB c0data repack) are skipped entirely
when the charset did not change, which is the common case when only existing
dialogue is reworded.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)

import mpk  # noqa: E402
import textlib  # noqa: E402

FONTGEN_DIR = os.path.join(ROOT, "work", "fontgen")
FONTGEN_EXE = os.path.join(ROOT, "coz-src", "mgsfontgen-dx2", "bin", "Release",
                           "net461", "mgsfontgen-dx.exe")
CHARSET_TXT = os.path.join(FONTGEN_DIR, "Charset.utf8")
COMPOUND_TBL = os.path.join(FONTGEN_DIR, "CompoundCharacters.tbl")
WIDTHS = os.path.join(FONTGEN_DIR, "widths.bin")
FONT_A = os.path.join(FONTGEN_DIR, "FONT_A.png")

C0DATA_SRC = os.path.join(ROOT, "SGLBPPatch-v1.0.0-Setup", "DIST",
                          "languagebarrier", "c0data.mpk")
C0DATA_DIR = os.path.join(ROOT, "work", "c0data_cn")
C0DATA_OUT = os.path.join(ROOT, "work", "c0data_cn.mpk")
FONT_ENTRY = "FONT.PNG"

# CoZ's c0data.mpk only ships the 82 assets the English patch retouched. Any
# extra file dropped into work/c0data_cn (see transfer_images.py) gets appended
# to the archive under a fresh id, and the registry below records which original
# archive slot it came from so patchdef.json's fileRedirection can point at it.
EXTRA_REGISTRY = os.path.join(ROOT, "work", "c0data_extra.json")
# Fingerprint of every file that went into the last repack, so that replacing
# one of CoZ's original assets in work/c0data_cn is detected as well.
C0DATA_MANIFEST = os.path.join(ROOT, "work", "c0data_manifest.json")
GAME_USRDIR = os.path.join(os.path.dirname(textlib.DEPLOY_DIRS[1]), "USRDIR")
# Archives whose fileIds can be redirected at c0data.mpk.
REDIRECT_ARCHIVES = ("bg", "system", "chara", "manual")

# Slot keys that must never appear in patchdef.json's fileRedirection: the
# eleven chapter title cards, bg.mpk 458-468. CoZ ships English-lettered copies
# of them and the phone release Chinese ones, but neither is wanted here - the
# game's own Japanese artwork stays. This is not a slot we claimed, so
# `owned_slots()` cannot release it and `write_patchdef()` clears it explicitly.
SKIP_REDIRECTS = {("bg", str(file_id)) for file_id in range(458, 469)}

PATCHDEF = os.path.join(ROOT, "work", "DIST_CN", "languagebarrier",
                        "patchdef.json")

# TOTAL_NUM_FONT_CELLS in LanguageBarrier/GameText.h: the engine drops every
# glyph id at or past it, so it is also the hard cap on charset length.
CHARSET_SIZE = 8000

# Fixed by the texture layout itself (mgsfontgen-dx2/src/TextRenderer.cs):
# 64 columns of 48 px cells, height rounded to a multiple of 4.
COLUMNS = 64
CELL = 48
# D3D9 refuses textures larger than this on any axis.
MAX_TEXTURE_EDGE = 8192

FONT_FAMILY = "Noto Sans CJK JP"


class GlyphError(Exception):
    pass


def texture_size(count):
    """The (width, height) fontgen draws for `count` glyphs."""
    rows = (count + COLUMNS - 1) // COLUMNS
    height = 4 * ((CELL * rows + 3) // 4)
    return CELL * COLUMNS, height


def is_private_use(ch):
    return 0xE000 <= ord(ch) <= 0xF8FF


def read_compound_table(path):
    """Code points covered by CompoundCharacters.tbl."""
    covered = set()
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if "=" not in line:
                continue
            key = line.split("=", 1)[0].strip()
            if not (key.startswith("[") and key.endswith("]")):
                continue
            key = key[1:-1]
            if "-" in key:
                lo, hi = key.split("-", 1)
                covered.update(range(int(lo, 16), int(hi, 16) + 1))
            else:
                covered.add(int(key, 16))
    return covered


def write_charset(charset):
    """Persist the charset as both the JSON copy and fontgen's input file."""
    with open(textlib.CHARSET_JSON, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(charset, ensure_ascii=False))
    # fontgen reads this with File.ReadAllText, which rejects a BOM.
    with open(CHARSET_TXT, "w", encoding="utf-8", newline="") as f:
        f.write(charset)


def extend(charset, required):
    """Append whichever of `required` is missing from `charset`.

    Order is preserved because glyph ids are indices, so appending is the only
    safe edit.  Returns (new_charset, added) where `added` is a string.
    """
    known = set(charset)
    added = "".join(sorted(ch for ch in required if ch not in known))
    if not added:
        return charset, ""

    total = len(charset) + len(added)
    if total > CHARSET_SIZE:
        raise GlyphError(
            "charset would reach %d glyphs, past the engine's %d limit; "
            "free some slots or raise TOTAL_NUM_FONT_CELLS"
            % (total, CHARSET_SIZE))

    covered = read_compound_table(COMPOUND_TBL)
    orphans = [ch for ch in added if is_private_use(ch) and ord(ch) not in covered]
    if orphans:
        raise GlyphError(
            "new private-use glyphs need a CompoundCharacters.tbl entry: "
            + " ".join("U+%04X" % ord(ch) for ch in orphans))

    width, height = texture_size(total)
    if height > MAX_TEXTURE_EDGE:
        raise GlyphError("%d glyphs need a %dx%d texture, past %d px"
                         % (total, width, height, MAX_TEXTURE_EDGE))

    return charset + added, added


def build_font():
    """Run fontgen for the current Charset.utf8; return (FONT_A, widths.bin)."""
    if not os.path.isfile(FONTGEN_EXE):
        raise GlyphError("missing font generator: %s" % FONTGEN_EXE)
    if not os.path.isfile(COMPOUND_TBL):
        raise GlyphError("missing %s" % COMPOUND_TBL)

    # A leftover batch from an earlier run would otherwise be mistaken for the
    # output of this one.
    for name in os.listdir(FONTGEN_DIR):
        if name.startswith("FONT_") or name.startswith("font-outline_"):
            os.remove(os.path.join(FONTGEN_DIR, name))

    cmd = [FONTGEN_EXE, "generate",
           "--charset", os.path.basename(CHARSET_TXT),
           "--compound-characters", os.path.basename(COMPOUND_TBL),
           "--font-family", FONT_FAMILY,
           "--image-format", "png",
           "--charset-size", str(CHARSET_SIZE)]
    proc = subprocess.run(cmd, cwd=FONTGEN_DIR, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    if proc.returncode != 0:
        raise GlyphError("fontgen failed (exit %d): %s"
                         % (proc.returncode,
                            proc.stdout.decode("utf-8", "replace").strip()))
    if os.path.exists(os.path.join(FONTGEN_DIR, "FONT_B.png")):
        raise GlyphError("fontgen split the texture but c0data only holds "
                         "FONT_A; raise --charset-size")
    for path in (FONT_A, WIDTHS):
        if not os.path.isfile(path):
            raise GlyphError("fontgen did not produce %s" % path)
    return FONT_A, WIDTHS


def ensure_extracted(entries):
    """Make work/c0data_cn a complete mirror of the original archive.

    Missing base entries are extracted one by one. The directory must never be
    wiped here: it also holds appended extras (`transfer_images.py` results) and
    the retouched base assets, neither of which exist in the pristine archive.
    """
    absent = [e.name for e in entries
              if not os.path.isfile(os.path.join(C0DATA_DIR, e.name))]
    if not absent:
        return
    mpk.extract(C0DATA_SRC, C0DATA_DIR, only=set(absent))
    missing = [e.name for e in entries
               if not os.path.isfile(os.path.join(C0DATA_DIR, e.name))]
    if missing:
        raise GlyphError("extraction incomplete: %s" % ", ".join(missing[:5]))


def c0data_origin():
    """Map an archive-side name to (archive, fileId) for redirectable slots.

    `fileRedirection` is keyed by the *original* archive's fileId, so a new
    c0data entry is only usable once we know which slot it is meant to replace.
    """
    origin = {}
    for archive in REDIRECT_ARCHIVES:
        path = os.path.join(GAME_USRDIR, archive + ".mpk")
        if not os.path.isfile(path):
            continue
        for e in mpk.read_index(path):
            origin.setdefault(e.name.upper(), (archive, e.id, e.name))
    return origin


def load_registry():
    """Read the persisted extra-asset registry (empty when absent)."""
    if not os.path.isfile(EXTRA_REGISTRY):
        return {}
    with open(EXTRA_REGISTRY, encoding="utf-8") as f:
        return json.load(f)


def file_fingerprint(path):
    """Cheap identity for an asset: size plus a whole-file hash.

    The files are 1-8 MB, so hashing all of them costs far less than the repack
    it may save, and size alone would miss a same-size retouch.
    """
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return [os.path.getsize(path), digest.hexdigest()]


def load_manifest():
    """Names and fingerprints of the files in the last repacked c0data.mpk."""
    if not os.path.isfile(C0DATA_MANIFEST):
        return {}
    with open(C0DATA_MANIFEST, encoding="utf-8") as f:
        return json.load(f)


def manifest_diff(toc):
    """Which TOC entries no longer match the directory / the last repack.

    `toc` is the (id, path, name) list that `repack_c0data` would pack.  An empty
    result means work/c0data_cn.mpk already holds exactly these files.
    """
    have = load_manifest()
    if not have:
        return ["work/c0data_manifest.json missing"]
    reasons = []
    for _id, path, name in toc:
        if not os.path.isfile(path):
            reasons.append("%s is missing from work/c0data_cn" % name)
        elif have.get(name.upper()) != file_fingerprint(path):
            reasons.append("%s changed since the last repack" % name)
    packed = {e.name.upper() for e in mpk.read_index(C0DATA_OUT)} \
        if os.path.isfile(C0DATA_OUT) else set()
    for name in sorted(set(have) - {t[2].upper() for t in toc}):
        if name in packed:
            reasons.append("%s was dropped from work/c0data_cn" % name)
    return reasons


def write_manifest(toc):
    """Persist the fingerprints `repack_c0data` just packed."""
    out = {name.upper(): file_fingerprint(path) for _id, path, name in toc}
    with open(C0DATA_MANIFEST, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(out, indent=4, sort_keys=True) + "\n")


def read_extras(entries):
    """Extra files in work/c0data_cn, each with the id it should get.

    Returns (extras, unsourced).  Each extra dict carries name/id/src plus the
    original archive slot it replaces.  Files with no matching archive slot are
    reported as unsourced: nothing could ever request them, so they are left out
    of the archive.

    Ids are assigned contiguously after CoZ's block, ordered by the archive slot
    they replace.  Every archive shipped in this game has id == index, so keeping
    that invariant means the entries resolve correctly whether the engine looks
    a file up by id or by TOC position.
    """
    registry = load_registry()
    origin = c0data_origin()
    base = {e.name.upper() for e in entries}

    picked = []
    unsourced = []
    for fn in sorted(os.listdir(C0DATA_DIR)):
        src = os.path.join(C0DATA_DIR, fn)
        if fn.upper() in base or not os.path.isfile(src):
            continue
        rec = dict(registry.get(fn.upper()) or {})
        if not rec.get("archive"):
            hit = origin.get(fn.upper())
            if hit is None:
                unsourced.append(fn)
                continue
            rec.update(archive=hit[0], fileId=hit[1], nameInArchive=hit[2])
        rec["name"] = fn
        rec["src"] = src
        picked.append(rec)

    picked.sort(key=lambda r: (REDIRECT_ARCHIVES.index(r["archive"]),
                               int(r["fileId"]), r["name"].upper()))
    next_id = max([e.id for e in entries] + [0]) + 1
    for rec in picked:
        rec["id"] = next_id
        next_id += 1
    return picked, unsourced


def write_extra_registry(extras):
    """Persist ids and origin slots so later runs reuse them verbatim.

    Entries are merged, never dropped: a file that is temporarily missing must
    keep its claim on an archive slot so the redirection it needs can still be
    recognised as ours and cleaned up.
    """
    out = load_registry()
    for r in extras:
        out[r["name"].upper()] = {"id": r["id"], "archive": r["archive"],
                                  "fileId": r["fileId"],
                                  "nameInArchive": r["nameInArchive"]}
    if os.path.isfile(EXTRA_REGISTRY):
        with open(EXTRA_REGISTRY, encoding="utf-8") as f:
            if json.load(f) == out:
                return False
    with open(EXTRA_REGISTRY, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(out, indent=4, sort_keys=True) + "\n")
    return True


def c0data_toc(entries, extras):
    """The (id, path, name) list `repack_c0data` packs, in archive order."""
    toc = sorted(((e.id, os.path.join(C0DATA_DIR, e.name), e.name)
                  for e in entries), key=lambda t: t[0])
    toc += [(r["id"], r["src"], r["name"]) for r in extras]
    return toc


def repack_c0data(font_png):
    """Rebuild c0data.mpk from work/c0data_cn, keeping CoZ's ids stable.

    CoZ's 82 entries keep their exact id and order so their fileRedirection
    stays valid; anything else in the directory is appended after them.
    """
    entries = mpk.read_index(C0DATA_SRC)
    targets = [e for e in entries if e.name.upper() == FONT_ENTRY]
    if len(targets) != 1:
        raise GlyphError("%s has %d %s entries, expected 1"
                         % (C0DATA_SRC, len(targets), FONT_ENTRY))
    ensure_extracted(entries)
    shutil.copyfile(font_png, os.path.join(C0DATA_DIR, targets[0].name))

    extras, unsourced = read_extras(entries)
    toc = c0data_toc(entries, extras)
    mpk.pack(toc, C0DATA_OUT)

    packed = mpk.read_index(C0DATA_OUT)
    if [e.id for e in packed] != [t[0] for t in toc]:
        raise GlyphError("%s: TOC ids changed during repack" % C0DATA_OUT)
    if [e.name for e in packed] != [t[2] for t in toc]:
        raise GlyphError("%s: TOC names changed during repack" % C0DATA_OUT)
    write_extra_registry(extras)
    write_manifest(toc)
    return C0DATA_OUT, extras, unsourced


def redirection_writes(extras, packed_ids):
    """(archive, fileId) -> c0data id pairs that patchdef.json must carry."""
    return {(r["archive"], str(r["fileId"])): r["id"]
            for r in extras
            if r["id"] in packed_ids}


def owned_slots():
    """Archive slots redirected at an appended (id >= first append) c0data id.

    Derived from patchdef.json itself rather than from the registry, so a slot
    stays recognisable as ours even after the picture behind it is deleted.
    """
    entries = mpk.read_index(C0DATA_SRC)
    first = max([e.id for e in entries] + [0]) + 1
    try:
        with open(PATCHDEF, encoding="utf-8") as f:
            redirect = json.load(f)["base"].get("fileRedirection", {})
    except (OSError, ValueError, KeyError):
        return set()
    return {(archive, file_id)
            for archive, slot in redirect.items()
            for file_id, new_id in slot.items()
            if isinstance(new_id, int) and new_id >= first}


def write_patchdef(charset, extras=None, packed_ids=None, owned=None):
    """Replace base.charset and point fileRedirection at the appended assets.

    Every key we do not own is left byte-identical; existing CoZ redirections
    are never touched unless a new entry claims the same archive slot.
    """
    with open(PATCHDEF, encoding="utf-8") as f:
        config = json.load(f)
    base = config["base"]
    changed = False

    if base.get("charset") != charset:
        base["charset"] = charset
        changed = True

    # CoZ redirects the chapter title cards to its own English-lettered copies.
    # Those are deliberately not wanted (see SKIP_REDIRECTS), so drop the keys
    # on every run - otherwise the very next sync would put them back.
    for archive, file_id in sorted(SKIP_REDIRECTS):
        slot = base.get("fileRedirection", {}).get(archive, {})
        if file_id in slot:
            del slot[file_id]
            changed = True

    if extras is not None:
        wanted = redirection_writes(extras, packed_ids or ())
        redirect = base.setdefault("fileRedirection", {})
        # Slots we claimed earlier but no longer fill must be released, or the
        # engine would look up an id that is gone from the repacked archive.
        for pair in sorted(owned or ()):
            if pair in wanted:
                continue
            slot = redirect.get(pair[0], {})
            if pair[1] in slot:
                del slot[pair[1]]
                changed = True
        for (archive, file_id), new_id in sorted(wanted.items()):
            slot = redirect.setdefault(archive, {})
            if slot.get(file_id) != new_id:
                slot[file_id] = new_id
                changed = True

    if not changed:
        return False
    with open(PATCHDEF, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(config, indent=4, ensure_ascii=False) + "\n")
    return True


def sync_physical(names, dry_run=False):
    """Point `physicalFileRedirection` at rebuilt archives.

    `names` maps an original archive basename to the file that replaces it,
    which the hook resolves relative to `languagebarrier\\`.  Keys we did not
    ask for are left byte-identical, so CoZ's own `script.mpk` entry survives.
    """
    with open(PATCHDEF, encoding="utf-8") as f:
        config = json.load(f)
    redirect = config["base"].setdefault("physicalFileRedirection", {})
    if all(redirect.get(k) == v for k, v in names.items()):
        return False
    redirect.update(names)
    if dry_run:
        return True
    with open(PATCHDEF, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(config, indent=4, ensure_ascii=False) + "\n")
    return True


def staleness(charset):
    """Why the font assets are out of date for `charset` (empty when fine).

    Checked independently of how the charset got here, so an interrupted run
    is repaired by simply running again.
    """
    reasons = []
    if not os.path.isfile(FONT_A):
        reasons.append("FONT_A.png missing")
    if not os.path.isfile(WIDTHS):
        reasons.append("widths.bin missing")
    elif os.path.getsize(WIDTHS) != len(charset):
        reasons.append("widths.bin is %d bytes for %d glyphs"
                       % (os.path.getsize(WIDTHS), len(charset)))
    if os.path.isfile(FONT_A):
        want = os.path.getsize(FONT_A)
        sizes = [e.usize for e in mpk.read_index(C0DATA_OUT)
                 if e.name.upper() == FONT_ENTRY] if os.path.isfile(C0DATA_OUT) else []
        if sizes != [want]:
            reasons.append("work/c0data_cn.mpk FONT.PNG is %s, not %d bytes"
                           % (sizes or "absent", want))
    try:
        with open(PATCHDEF, encoding="utf-8") as f:
            current = json.load(f)["base"]["charset"]
    except (OSError, ValueError, KeyError):
        current = None
    if current != charset:
        reasons.append("patchdef.json charset differs")
    return reasons


def image_staleness():
    """Why the appended image entries are out of date (empty when fine).

    Separate from `staleness` because adding a picture must repack c0data.mpk
    even when the charset is unchanged.
    """
    entries = mpk.read_index(C0DATA_SRC)
    ensure_extracted(entries)
    extras, _ = read_extras(entries)
    reasons = []

    want = {r["id"]: (r["name"], os.path.getsize(r["src"])) for r in extras}
    have = {}
    if os.path.isfile(C0DATA_OUT):
        base_ids = {e.id for e in entries}
        for e in mpk.read_index(C0DATA_OUT):
            if e.id not in base_ids:
                have[e.id] = (e.name, e.usize)
    if want != have:
        reasons.append("work/c0data_cn.mpk holds %d appended assets, want %d"
                       % (len(have), len(want)))
    # The extra-count check above cannot see a replaced copy of one of CoZ's own
    # assets, which is how every re-lettered screenshot arrives here.
    reasons += manifest_diff(c0data_toc(entries, extras))[:4]

    try:
        with open(PATCHDEF, encoding="utf-8") as f:
            redirect = json.load(f)["base"].get("fileRedirection", {})
    except (OSError, ValueError, KeyError):
        redirect = {}
    for rec in extras:
        slot = redirect.get(rec["archive"], {})
        if slot.get(str(rec["fileId"])) != rec["id"]:
            reasons.append("patchdef.json does not redirect %s/%s"
                           % (rec["archive"], rec["fileId"]))
            break
    live = {(r["archive"], str(r["fileId"])) for r in extras}
    for archive, file_id in sorted(owned_slots() - live):
        if file_id in redirect.get(archive, {}):
            reasons.append("patchdef.json still redirects %s/%s"
                           % (archive, file_id))
            break
    for archive, file_id in sorted(SKIP_REDIRECTS):
        if file_id in redirect.get(archive, {}):
            reasons.append("patchdef.json still redirects the title cards")
            break
    return reasons, extras


def sync(charset, required, force=False, dry_run=False):
    """Grow the charset and rebuild the font assets when needed.

    Returns a report dict describing what was (or, in a dry run, would be) done.
    """
    new_charset, added = extend(charset, required)
    size = texture_size(len(new_charset))
    font_reasons = ["forced"] if force else staleness(new_charset)
    image_reasons, extras = image_staleness()
    reasons = font_reasons + image_reasons
    report = {"charset": new_charset, "added": added, "size": size,
              "reasons": reasons, "font": None, "c0data": None,
              "widths": None, "patchdef": False, "extras": extras,
              "unsourced": [], "owned": owned_slots()}

    if not added and not reasons:
        return report
    if dry_run:
        report["font"] = FONT_A
        report["c0data"] = C0DATA_OUT
        report["widths"] = WIDTHS
        return report

    if added or font_reasons:
        write_charset(new_charset)
        report["font"], report["widths"] = build_font()
    else:
        report["font"], report["widths"] = FONT_A, WIDTHS
    report["c0data"], report["extras"], report["unsourced"] = \
        repack_c0data(report["font"])
    packed_ids = {e.id for e in mpk.read_index(C0DATA_OUT)}
    report["patchdef"] = write_patchdef(new_charset, report["extras"],
                                        packed_ids, report["owned"])
    return report
