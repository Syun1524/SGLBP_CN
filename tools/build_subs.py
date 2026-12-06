"""Stage the FMV subtitles, their fonts and the FMV audio tracks, and register
them with the patch.

Movies are not routed through the script pipeline: LanguageBarrier hooks
`BinkOpen` and asks `base.fmv` for a matching subtitle file, while the fonts it
renders with are registered privately (`AddFontResourceExA`, `FR_PRIVATE`) from
`base.fmv.fonts` before the first movie opens.  Both lists therefore have to
mention a file or it is silently ignored.

    work/subs/*.ass       -> work/subs_out/subs/*.ass
    work/subs/fonts/*     -> work/subs_out/subs/fonts/*
    base.fmv.subs / base.fmv.fonts in patchdef.json

`base.fmv.audioRedirection` is the third thing `BinkOpenHook` looks at: it maps
a movie to a standalone OggVorbis file whose samples replace the low-bitrate
track baked into the `.bk2`.  The `.ogg` files are copied verbatim from the
official CoZ release, which is where they came from in the first place.  Note
the substitution only fixes the sound; the video frames still come from the
original `.bk2`.

    work/subs/audio/*.ogg -> work/audio_out/audio/*.ogg
    base.fmv.audioRedirection in patchdef.json

`subs` and `audioRedirection` are keyed by the *lowercase* bk2 basename,
because the hook lowercases the name it was handed before the lookup.  A `subs`
key is just `foo.bk2` for `foo.ass`, so that list is derived from the directory
rather than hand-written; `audioRedirection` cannot be, since the mapping is a
judgement call and is transcribed from the official patch instead.

Three things about the art are worth knowing:

* The translation styles were authored against `思源黑体`, the Chinese alias of
  Noto Sans CJK SC.  libass matches the literal family name, and the name table
  of `NotoSansCJKsc-Regular.otf` only carries `Noto Sans CJK SC`, so the styles
  resolved to whatever `思源黑体` the *player* had installed (if any).  The
  staged copies spell the real family name instead; see FONT_ALIASES.
* `東風ゴシック` is the *Japanese-locale* name of `kochi-gothic-subst.ttf`
  (name record 1, lang 0x0411).  GDI only consults that record when the user
  locale is Japanese, so on every other locale the Kanji styles fell back to
  SimSun.  The same font also carries `Kochi Gothic`, which resolves
  everywhere, so the staged copies ask for that; see FONT_ALIASES.
* The staged .ass files are byte copies apart from that substitution, so the
  UTF-8 BOM and CRLF endings the authoring tool wrote survive untouched.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import glyphlib  # noqa: E402
import textlib  # noqa: E402

SRC_DIR = os.path.join(textlib.ROOT, "work", "subs")
SRC_FONTS = os.path.join(SRC_DIR, "fonts")
STAGE = os.path.join(textlib.ROOT, "work", "subs_out")

SUBS_REL = "subs"
FONTS_REL = os.path.join("subs", "fonts")

# The FMV audio tracks shipped by the official patch. They are copied verbatim.
# The checked-in copies under work/subs/audio keep the repository self-contained;
# the official release is only consulted when that directory is empty, so a
# working tree that still has the download lying around keeps building.
AUDIO_SRC = os.path.join(SRC_DIR, "audio")
AUDIO_SRC_FALLBACK = os.path.join(textlib.ROOT, "SGLBPPatch-v1.0.0-Setup",
                                  "DIST", "languagebarrier", "audio")
AUDIO_STAGE = os.path.join(textlib.ROOT, "work", "audio_out")
AUDIO_REL = "audio"

# bk2 basename -> ogg file, transcribed from the official patchdef's
# settings.hqFmvAudio.setter (which installs it once hqFmvAudio is enabled).
# We install it unconditionally instead of shipping a settings block: the
# patched tracks are strictly better than the ones baked into the .bk2.
# Keys must be lowercase -- BinkOpenHook lowercases the basename before the
# lookup, same as it does for fmv.subs.
AUDIO_REDIRECTION = {
    "op.bk2": "SONG01.OGG",
    "fd2_end.bk2": "SONG02.OGG",
    "fd2_gend.bk2": "SONG03.OGG",
    "imv03.bk2": "divergence.ogg",
    "wdimv_01a.bk2": "divergence.ogg",
    "wdimv_02a.bk2": "divergence.ogg",
    "wdimv_03a.bk2": "divergence.ogg",
    "wdimv_04a.bk2": "divergence.ogg",
    "wdimv_05a.bk2": "divergence.ogg",
    "wdimv_06a.bk2": "divergence.ogg",
}

# Style font name as authored -> the family name the shipped font really carries.
# Keys are compared case-insensitively, because the matcher libass ends up using
# may or may not fold case and the authoring tool was inconsistent about it.
FONT_ALIASES = {
    "\u601d\u6e90\u9ed1\u4f53": "Noto Sans CJK SC",  # shipped OTF has no Chinese alias
    # SourceHanSerifCN-Regular.otf ships a zh-CN family record too, which GDI
    # exposes as "思源宋体 CN"; only the en-US one is kept so this resolves.
    "\u601d\u6e90\u5b8b\u4f53": "Source Han Serif CN",
    # kochi-gothic-subst.ttf also carries "Kochi Gothic"; the Japanese-only name
    # is invisible to GDI unless the user locale is Japanese.
    "\u6771\u98a8\u30b4\u30b7\u30c3\u30af": "Kochi Gothic",
    "nixie one": "Nixie One",
    "indira k": "Indira K",
}


def source_files():
    """(ass names, font names, audio names), each in stable order."""
    subs, fonts, audio = [], [], []
    if os.path.isdir(SRC_DIR):
        subs = sorted(n for n in os.listdir(SRC_DIR)
                      if n.lower().endswith(".ass")
                      and os.path.isfile(os.path.join(SRC_DIR, n)))
    if os.path.isdir(SRC_FONTS):
        fonts = sorted((n for n in os.listdir(SRC_FONTS)
                        if not n.startswith(".")
                        and os.path.isfile(os.path.join(SRC_FONTS, n))),
                       key=str.lower)
    src = audio_dir()
    if src:
        audio = sorted(n for n in os.listdir(src)
                       if n.lower().endswith(".ogg")
                       and os.path.isfile(os.path.join(src, n)))
    return subs, fonts, audio


def audio_dir():
    """The directory the FMV tracks are read from, or None when there is none."""
    for d in (AUDIO_SRC, AUDIO_SRC_FALLBACK):
        if os.path.isdir(d) and any(n.lower().endswith(".ogg")
                                    for n in os.listdir(d)):
            return d
    return None


def rewrite_styles(raw):
    """Point the [V4+ Styles] font column at names the shipped font really has.

    Only the font field of a style line is touched: an inline `\\fn` override
    would need the same treatment to be correct, and rewriting whole lines blind
    could hit dialogue text.
    """
    lookup = {k.lower(): v for k, v in FONT_ALIASES.items()}
    lines = []
    for line in raw.split(b"\n"):
        stripped = line.lstrip()
        if stripped.startswith(b"Style:"):
            head, sep, tail = line.partition(b",")
            fontname, sep2, rest = tail.partition(b",")
            if sep2:
                name = fontname.decode("utf-8", "surrogateescape").strip()
                replacement = lookup.get(name.lower())
                if replacement is not None:
                    fontname = replacement.encode("utf-8")
                    line = head + sep + fontname + sep2 + rest
        lines.append(line)
    return b"\n".join(lines)


def write_staged(dst, data):
    """Write `data` to `dst` unless it is already there.  True when it changed."""
    parent = os.path.dirname(dst)
    if parent and not os.path.isdir(parent):
        os.makedirs(parent)
    if os.path.isfile(dst) and os.path.getsize(dst) == len(data):
        with open(dst, "rb") as f:
            if f.read() == data:
                return False
    with open(dst, "wb") as f:
        f.write(data)
    return True


def stage(subs, fonts, audio):
    """Refresh work/subs_out from work/subs.  Returns (written, staged pairs).

    A pair is (absolute path in STAGE, path relative to languagebarrier\\), so
    the deploy step can splat it straight at both deploy roots.
    """
    written, pairs = [], []
    for name in subs:
        src = os.path.join(SRC_DIR, name)
        with open(src, "rb") as f:
            data = rewrite_styles(f.read())
        dst = os.path.join(STAGE, SUBS_REL, name)
        if write_staged(dst, data):
            written.append(dst)
        pairs.append((dst, os.path.join(SUBS_REL, name)))
    for name in fonts:
        src = os.path.join(SRC_FONTS, name)
        with open(src, "rb") as f:
            data = f.read()
        dst = os.path.join(STAGE, FONTS_REL, name)
        if write_staged(dst, data):
            written.append(dst)
        pairs.append((dst, os.path.join(FONTS_REL, name)))
    for name in audio:
        src = os.path.join(audio_dir(), name)
        with open(src, "rb") as f:
            data = f.read()
        dst = os.path.join(AUDIO_STAGE, AUDIO_REL, name)
        if write_staged(dst, data):
            written.append(dst)
        pairs.append((dst, os.path.join(AUDIO_REL, name)))
    return written, pairs


def register(subs, fonts, audio, dry_run=False):
    """Make base.fmv list exactly these files.  Other fmv keys are preserved."""
    with open(glyphlib.PATCHDEF, encoding="utf-8") as f:
        config = json.load(f)
    fmv = config["base"].setdefault("fmv", {})
    wanted = {
        "fonts": fonts,
        # The hook lowercases the bk2 basename before the lookup.
        "subs": {n[:-4].lower() + ".bk2": n for n in subs},
    }
    # Only claim movies whose track we actually staged; an empty map would be a
    # no-op anyway, and dropping the key keeps a stale map from pointing at a
    # file that no longer exists.
    want_audio = {k: v for k, v in AUDIO_REDIRECTION.items() if v in audio}
    if want_audio:
        wanted["audioRedirection"] = want_audio
    if all(fmv.get(k) == v for k, v in wanted.items()) \
            and (want_audio or "audioRedirection" not in fmv):
        return False
    fmv.update(wanted)
    if not want_audio:
        fmv.pop("audioRedirection", None)
    if dry_run:
        return True
    with open(glyphlib.PATCHDEF, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(config, indent=4, ensure_ascii=False) + "\n")
    return True


def build(dry_run=False):
    """Returns candidates in update_all's `(src, relname, fresh)` convention."""
    subs, fonts, audio = source_files()
    if not subs and not audio:
        print("no subtitles or audio under %s, leaving base.fmv alone" % SRC_DIR)
        return []
    if dry_run:
        print("subtitles: %s" % ", ".join(subs))
        print("fonts:     %s" % ", ".join(fonts))
        print("audio:     %s" % ", ".join(audio))
        print("dry run, nothing written")
        return []
    written, pairs = stage(subs, fonts, audio)
    print("staged %d subtitle(s), %d font(s), %d audio track(s) (%d changed)"
          % (len(subs), len(fonts), len(audio), len(written)))
    fresh = set(written)
    candidates = [(src, rel, src in fresh) for src, rel in pairs]
    # patchdef.json is deployed like any other asset. It is offered on every run
    # rather than only when base.fmv changed, so a game directory restored from
    # a backup (or a config left stale by --no-deploy) still gets refreshed.
    candidates.append((glyphlib.PATCHDEF, "patchdef.json",
                       register(subs, fonts, audio)))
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
    args = ap.parse_args()

    candidates = build(dry_run=args.dry_run)
    if args.dry_run:
        return
    deploy = [(src, name) for src, name, fresh in candidates
              if fresh or out_of_sync(src, name)]
    if not deploy:
        print("subtitles are up to date, nothing to deploy")
        return
    if args.no_deploy:
        print("skipped deploy")
        return
    for dst in textlib.deploy(deploy):
        print("deployed %s" % dst)


if __name__ == "__main__":
    main()
