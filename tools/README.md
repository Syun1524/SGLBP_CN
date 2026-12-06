# Text pipeline

Edit the translation, run one command:

```powershell
# work\cn_text.tsv  --  26,519 rows, one whole string per line
python tools\update_all.py
```

That walks the whole chain and deploys to `work\DIST_CN` and the game's
`languagebarrier` directory:

```
work\cn_text.tsv  ->  work\cnscript\*.SCX  ->  work\cnscript.mpk
                  ->  charset (grown when new characters appear)
                  ->  FONT_A.png + widths.bin  ->  work\c0data_cn.mpk
                  ->  patchdef.json base.charset + base.fileRedirection
```

Steps with nothing to do are skipped, so a plain text edit that stays inside
the existing charset only rebuilds `cnscript.mpk` and never redraws the
texture or repacks the 146 MB `c0data.mpk`.

## The TSV format

Three tab-separated columns: `file`, `index`, `text`. `index` is the string
index inside the SCX string table and must never be edited; `text` is the
**whole string** in the bracket notation CommitteeOfZero/sc3tools uses:

```
SGFD2_DAR03A.SCX	186	[name]红莉栖[line]「不好了（ヤバイ）……」[%p]
```

Because a whole string lives on one line, the structure between runs is
editable too — ruby, colour, margins — not just the characters:

```
[name]红莉栖[line]「……这样的[ruby-base][ruby-center-per-char]套路[ruby-text-start]••[ruby-text-end]吧」[%p]
```

Tags that appear in this game:

| tag | meaning |
| --- | --- |
| `[linebreak]` | newline inside the line |
| `[name]` | follows the speaker name |
| `[line]` | follows the speaker's line |
| `[%p]` | page break / wait for click |
| `[%e]` | end of string |
| `[color index="HEX"]` | colour, hex is the raw expr payload (e.g. `8000`, `280AA02D14`) |
| `[ruby-base] [ruby-text-start] [ruby-text-end]` | ruby annotation groups |
| `[ruby-center-per-char]` | centre one dot per base character — the `••` emphasis |
| `[font size="N"]` `[margin top="N"]` `[margin left="N"]` | layout |
| `[center] [parallel] [auto-forward]` | alignment and flow |
| `[evaluate expr="HEX"]` `[hardcoded-value index="N"]` | engine expressions |

Write `\[` `\]` `\\` `\t` for a literal bracket, backslash or tab. Attribute
values are **not** escape-processed, so a tag payload is never damaged by
editing the text around it. A malformed tag aborts `import_text.py` before
anything is written, and `export_text.py` → `import_text.py` round-trips every
one of the 26,519 strings byte-for-byte.

| flag | effect |
| --- | --- |
| `--tsv PATH` | read a different TSV |
| `--dry-run` | print the plan, write nothing |
| `--no-deploy` | build into `work\` only, leave DIST_CN and the game alone |
| `--no-font` | rewrite the script but never touch the charset or texture |
| `--force-font` | redraw the texture even when the charset did not change |

`python tools\export_text.py` regenerates the TSV from the SCX files (do it
after a fresh unpack of the Chinese patch), and `python tools\import_text.py`
is the text-only subset that refuses characters outside the charset.

## Original Japanese text

`work\orig_script\` holds the untouched Japanese `script.mpk`. It is decoded
with `work\charset_jp.json`, the stock SC3 glyph table
(`resources\sglbp\charset.utf8` from CommitteeOfZero/sc3tools, 2845 glyphs).
The CoZ `base.charset` must *not* be used here: it is a reordered table for the
English rewrite, so kana come out right but every kanji is shifted.

```
python tools\export_jp_text.py   ->  work\jp_text.tsv
```

Same three columns as the Chinese TSV (`file / index / text`), so the two can be
diffed side by side. 26539 rows across 125 files; `ANIME`, `MACROSYS`,
`MSTART`, `ZZ`, `ZZZ` and `_MAILLIST` carry no strings.

## Half-width letters and digits

The imported translation typesets latin as full-width `Ａ-Ｚ ａ-ｚ ０-９`, which
costs 27 px per glyph against 14-18 px for the ASCII forms. This rewrites the
whole table in place:

```powershell
python tools\normalize_text.py --dry-run   # report only
python tools\normalize_text.py             # rewrite work\cn_text.tsv
python tools\update_all.py                 # land it in the scripts
```

ASCII already sits at ids 32-126 in the charset, so this never grows the
charset or redraws the texture, and every converted line gets *shorter*.

| flag | effect |
| --- | --- |
| `--tsv PATH` | read a different TSV |
| `--dry-run` | report what would change, write nothing |
| `--space` | also narrow the U+3000 between two latin words (`ＬＡＢ　ＭＥＭ` → `LAB MEM`); a U+3000 used as CJK padding (`中　文`) is always kept |

Without `--space` only the letters and digits change, and a run like
`CG　LIBRARY` keeps its wide separator.

Only literal characters are converted: tag payloads (`[color index="8000"]`,
`[margin top="288"]`) and escape sequences (`\[`, `\]`, `\\`, `\t`) are copied
through untouched, so a hex attribute can never be full-width-ified.

## Glyph ids

A glyph id *is* the character's index in the charset and its cell in the
texture, so characters can only ever be **appended**. Adding `曌` prints
`new: 曌` and redraws the texture; the ceiling is 8,000 cells
(`TOTAL_NUM_FONT_CELLS`), ~3,450 of which are free.

Removing a glyph is therefore a manual two-pass operation, because the SCX
files on disk still reference the old ids until they are rewritten:

1. delete the characters from `work\cn_text.tsv`, run `update_all.py`
   (the charset is still wide, so the SCX files get rewritten cleanly);
2. shrink `work\charset_cn.json`, run `update_all.py` again to rebuild the
   texture, `widths.bin`, `c0data.mpk` and `patchdef.json`.

Shrinking first makes the scripts unparsable, and `update_all.py` says so
rather than corrupting them.

## Images

Drop a PNG or DDS into `work\c0data_cn\` and run `update_all.py`. Nothing else
is needed: the file is matched against the original archive index in
`USRDIR` by name, appended to `c0data.mpk` after CoZ's 82 entries, and wired
into `patchdef.json`'s `base.fileRedirection` under the archive slot it
replaces.

```
work\c0data_cn\IBG048B.png
  -> USRDIR\bg.mpk id 394        (slot lookup, by filename)
  -> c0data.mpk id 89            (appended after CoZ's block)
  -> patchdef.json base.fileRedirection.bg."394" = 89
```

Additions are keyed by name, so the id a picture receives depends only on the
set of pictures present: images are ordered by (archive, slot) and numbered
contiguously from 82. CoZ's own 82 entries keep their exact ids and order, so
their redirections stay valid.

`work\c0data_cn\` is the single source of truth for the archive and holds two
kinds of asset the pristine archive cannot supply: the appended extras, and the
base slots overwritten with Chinese art. Never delete the directory or bulk
re-extract it — that silently reverts every retouched base slot to CoZ's
English original while keeping the same filename and dimensions. When a base
entry really is missing, `glyphlib.ensure_extracted()` extracts just that entry
(`mpk.extract(..., only=...)`) and leaves everything else untouched.

The recoverable master copy of every retouched image is `work\img_cn\` (the
`transfer_images.py --apply` output, one PNG per stem). Copy a file back from
there — with the archive's original filename case — to undo an accidental
revert.

Deleting a PNG is symmetric — the entry disappears from the archive and its
`fileRedirection` key is released on the next run. A file with no matching
archive slot is reported as unsourced and skipped, since no game code could
ever ask for it. This only holds for pictures we appended ourselves: a file
that overwrote one of CoZ's own slots (see below) just reverts that slot to
CoZ's art, and a redirection CoZ wrote is *never* released this way — removing
one of those needs an explicit entry in `glyphlib.SKIP_REDIRECTS`.

Two different things can therefore happen to a picture, and which one applies is
decided purely by whether CoZ already ships an asset with that name:

* **New asset** (CoZ never touched it) — appended, gets a fresh id, and a new
  `fileRedirection` key is written for it. `GUIDE.DDS` is the example: id 90,
  `system."10"`.
* **CoZ base slot** (the name is already among CoZ's 82 entries) — the file is
  *not* treated as an extra and no id or redirection is invented. It simply
  overwrites that entry in place, reusing CoZ's id and the redirection CoZ
  already had. `OPTION.dds` (id 54, `system."16"`) and `DATA01.dds` (id 53,
  `system."5"`) are the examples; both were already wired up by CoZ, so
  `patchdef.json` is unchanged after replacing their art.

The filename case must match the archive exactly — `OPTION.dds` and
`DATA01.dds` are lowercase in CoZ's TOC while `GUIDE.DDS` is uppercase. On
Windows a wrong-case name still "exists" (`os.path.isfile` is
case-insensitive), so the mistake shows up as two files with the same name
instead of an error.

### Slots that are deliberately not redirected

CoZ redirects the eleven chapter title cards (`bg.mpk` 458-468) to its own
English-lettered copies at `c0data.mpk` 68-78. The Chinese release's versions of
those cards are worse still, so this patch shows neither: `glyphlib.SKIP_REDIRECTS`
lists those eleven keys, and `write_patchdef` deletes them from
`base.fileRedirection` on every run while `image_staleness` reports them if they
ever come back. The game therefore loads the original Japanese artwork straight
out of `bg.mpk`.

Because the keys are stripped by the tool, dropping `TIT001.png`-`TIT011.png`
into `work\c0data_cn\` would only overwrite CoZ's copies in place (they are
among CoZ's 82 entries) without ever being displayed — the slot is unreachable.
That is intentional; removing an entry from `SKIP_REDIRECTS` is what re-enables
the replacement.

`python tools\transfer_images.py` builds the pictures themselves (upscaling the
official phone release's art to 1920x1080); `--apply` also copies them into
`work\c0data_cn\`. Because `c0data.mpk` is repacked whenever `work\c0data_cn\`
no longer matches what was packed last (`work\c0data_manifest.json`), replacing
one of CoZ's own assets is picked up by `update_all.py` just like adding one.

### Choosing the Ren'Py variant

Each stem exists twice in the phone release, as `bg_<stem>~ipad.jpg`
(1024x576) and `bg_<stem>@2x~iphone.jpg` (960x540). Both are upscaled to the
same 1920x1080, so the choice matters only when the two differ in content. The
`~ipad` art is preferred, by the rank in `transfer_images.ref_index()`:
override, then `~ipad`, then anything else.

`VARIANT_OVERRIDE` forces the phone variant for the few stems where the iPad
art is still Japanese. `PBG10A` is the case: `~ipad` reads `受信メールＢＯＸ
1/1` while `@2x~iphone` has the translated `收信ＢＯＸ 1/1`.

```python
VARIANT_OVERRIDE = {"PBG10A": "@2x~iphone"}
```

Before adding an override, confirm the difference is really language and not
layout — a big pixel diff alone proves nothing. `PBG18A`, `PBG21B`, `IBG048A`,
`IBG016C`, `PBG19A` and `IBG048B` all differ by 20-40% because the two variants
wrap a line differently, yet both are already Chinese and need no override.

### Donor patches

Some frames are wrong in the phone art itself, and the fix is to copy the
correct region from a sibling screenshot of the same scene rather than to
repaint it. Those dependencies go in `image_edits.DONORS`:

```python
DONORS = {"PBG13A": ["PBG15C"], "PBG15B": ["PBG15C"], "PBG16A": ["PBG16B"]}
```

`transfer_images.render()` resolves them recursively (with cycle detection) and
passes the finished donor images to `apply_edits(stem, img, donors)`, so a donor
is itself fully retouched and is regenerated even when its stem sorts *after*
the dependent one — `PBG13A` needs `PBG15C`, which comes later in the walk.
Only donor stems are cached; caching all 78 frames would cost ~600 MB.

### Post-processing list

Edits that are not simple re-lettering, all in `tools\image_edits.py`:

| stem | problem | fix |
| --- | --- | --- |
| `PBG13A`, `PBG15B` | everything outside the bezel upscaled to plain white | copy the `x 0-441` and `x 1478-1919` full-height strips from `PBG15C`, which has the studio backdrop |
| `PBG16A` | `电话微波炉` To line sits 6 px right and 6 px low | copy the `y 166-240` full-width band from `PBG16B` |
| `PBG14A` | sender reads 琉华子, text says 琉华君 | erase `x 805-1000, y 180-246`, redraw at size 59 with 2 px tracking |
| `PBG17A/B/C` | sender reads 菲利斯, text says 小菲莉丝 | erase the From line, redraw at size 59 with 1.5 px tracking |

The two `copy_region` fixes are safe because the frames are pixel-aligned with
their donors: `PBG13A`/`PBG15B`/`PBG15C` match across the whole bezel transition
(x 438-1490 at every sampled row), and `PBG16A`/`PBG16B` share the divider rails
at y 163-167 and 308-311 and the To/Sub icons at x 580-609. Verify that before
extending either band, since a misaligned donor would shift the phone frame.

### Retouching the upscaled art

A few screenshots need their lettering changed, not just upscaled. Those edits
live in `tools\image_edits.py` as code, keyed by asset stem, because
`transfer_images.py` regenerates `work\img_cn\` from the archive and would
otherwise discard any hand-made retouch. `apply_edits()` runs as the last step
of the upscale, so a plain `transfer_images.py` run reproduces the finished
picture.

Adding an edit means writing a function that mutates a 1920x1080 RGB copy and
registering it in `EDITS`:

```python
def relabel_from_line(img, text):
    erase_band(img, FROM_LINE_BAND, row_colors(img, FROM_LINE_SAMPLE))
    draw_text(img, text, find_font(), 59, left=620, top=238, spacing=1.5)

EDITS = {"PBG17A": lambda im: relabel_from_line(im, "小菲莉丝"), ...}
```

Three helpers make this practical on the phone screenshots:

* `row_colors()` / `erase_band()` — the panels are horizontal stripe gradients
  whose colour is constant along x, so a band can be erased losslessly by
  copying each row's colour from a clean sample (`FROM_LINE_SAMPLE` sits to the
  right of the text, away from the icon's soft glow).
* `draw_text()` — renders the replacement with the closest installed font
  (`SweiB2SansCJKsc-Medium`, picked by mask IoU against the original glyphs)
  and positions it by its ink box, with `spacing` to match the original
  tracking.

The current edits are the mail sender on `PBG17A/B/C`, where the phone release
says 菲利斯 but the game text calls her 小菲莉丝.

### Full-screen DDS textures

A few system screens are not PNGs but large DXT5 textures inside
`USRDIR\system.mpk`. `transfer_images.py` cannot produce them — the phone
release has no counterpart — so they are authored by hand in
`待汉化系统图片\system.mpk\` and encoded by `tools\build_guide.py`, which
`update_all.py` runs before the repack:

| source | output | lands as |
| --- | --- | --- |
| `GUIDE.cn.png` 1560x900 | `GUIDE.DDS` 1,404,128 B | new asset, id 90, `system."10"` |
| `OPTION.cn.png` 2880x2048 | `OPTION.dds` 5,898,368 B | overwrites CoZ id 54, `system."16"` |
| `DATA01.cn.png` 3072x1632 | `DATA01.dds` 5,013,632 B | overwrites CoZ id 53, `system."5"` |

```
待汉化系统图片\system.mpk\GUIDE.cn.png    (authored RGBA)
待汉化系统图片\system.mpk\GUIDE.DDS       (pristine asset, header template)
                          -> work\c0data_cn\GUIDE.DDS
                          -> c0data.mpk id 90
                          -> patchdef.json base.fileRedirection.system."10" = 90
```

The first two need no `patchdef.json` change: they replace CoZ's own entries, so
the ids and redirections CoZ already wrote are reused (see
[Images](#images)). Only `GUIDE.DDS` is appended as a new asset.

Usage is the same shape as `build_manual.py`: a plain run encodes only what is
stale, `--force` re-encodes everything and `--dry-run` reports without writing.
Staleness is *not* decided by mtime alone. Any event that replaces a file in
`work\c0data_cn` restores CoZ's English art under the same name, the same
dimensions and a *newer* mtime — a pure timestamp check would call that fresh.
So the encoder records the sha256 of everything it wrote in
`work\dds_encoded.json` and treats a mismatch as stale regardless of timestamps.

The encoder is `tools\dds.py`, a pure-numpy BC1/BC3 codec, because nothing in
the environment can write DDS: Pillow has no DDS writer, and `texconv`,
`nvcompress`, `compressonatorcli`, `magick` and `ffmpeg` are all absent. It also
serves as the decoder used to check the result:

```
python tools\dds.py info     file.DDS
python tools\dds.py to-png   file.DDS  out.png
python tools\dds.py from-png src.png   out.DDS  template.DDS
```

`write_bc3()` copies the template's 128 byte header verbatim and replaces only
the block data, so dimensions, FourCC and mip count are guaranteed to match what
the engine expects — a hand-built header would silently break the screen. That
also means the output always has the template's exact byte size (1,404,128 for
`GUIDE.DDS`: 128 header + 390x225x16 block data).

BC3 is lossy but this is the format the file already ships in, so the shipped
art went through the same compression. Measured quality: re-encoding the
original `GUIDE.DDS` round-trips at 44.8 dB PSNR, and the three authored screens
encode at 45.9 dB (`DATA01`), 45.2 dB (`OPTION`) and 41.7 dB (`GUIDE`) — no
visible artefacts at 1x zoom. Encoding takes about 8 s for `GUIDE` and 13 s for
`OPTION`, which is why the output is cached rather than rebuilt every run.

## HELP pages

The in-game help screen is the only asset that is not an image dropped into
`work\c0data_cn\`. It lives in `USRDIR\manual.mpk` as two flat 1920x1080 PNGs
with no per-file redirection path, so it is replaced as a whole archive
instead — the same mechanism CoZ uses for `script.mpk`:

```
待汉化系统图片\manual.mpk\PAGE1.PNG  ->  work\manual\PAGE1.PNG
待汉化系统图片\manual.mpk\PAGE2.PNG  ->  work\manual\PAGE2.PNG
                                     ->  work\manual_cn.mpk  (id 0, id 1)
                                     ->  languagebarrier\manual_cn.mpk
```

`work\manual\PAGE1.png` and `PAGE2.PNG` are the hand-edited source of truth.
`tools\build_manual.py` only packs those existing files and deploys the archive;
`update_all.py` calls that pack step, never the renderer. Neither original-art
nor renderer timestamps can overwrite these pages. A missing page is an error,
not a request to generate a replacement. `--dry-run` checks the inputs and
reports the pack plan without writing; `--force` is no longer supported. The
experimental `manual_images.py` renderer is not part of normal builds and must
not be run against `work\manual`. Note
that `mpk` entries must carry the same names and ids as the original archive
(`PAGE1.PNG` = 0, `PAGE2.PNG` = 1) or the engine will not find its pages.

The redirect is registered in `patchdef.json`'s
`base.physicalFileRedirection`, which differs from `base.fileRedirection` in
two ways: it is keyed by archive *name* rather than by archive and slot, and
the hook resolves the replacement relative to `languagebarrier\`. Because
`glyphlib.write_patchdef` only maintains `charset` and `fileRedirection`, the
entry is maintained by `glyphlib.sync_physical()` instead, which leaves all
foreign keys untouched:

```json
"physicalFileRedirection": {
    "script.mpk": "cnscript.mpk",
    "manual.mpk": "manual_cn.mpk"
}
```

### Erasing the Japanese labels

PAGE1's labels sit on a dark uniform panel, so `erase_label()` can erase each
one by rebuilding the background under its ink mask. PAGE2's do not: the
labels are drawn on the table's own dithered dark surface, and every filled
panel in the image is narrower than a line of Japanese text, so no
neighbourhood-based fill can work — a normalised convolution with σ=6 has an
effective reach of about 18 px, and rebuilding a 500 px wide mask from it
leaves black holes with glowing green rims.

Instead `flatten_cells()` copies blank panel sideways. The table's rows are
periodic in x, so a repeating tile of a clean stretch of the *same row band*
matches the surrounding dithering exactly, seams included:

```python
PAGE2_TILES = [
    # header row: col 1 has its own label, col 2 has 方向ボタン／レバー
    (292, 334, 176, 762, 992, 1220),
    (292, 334, 776, 986, 992, 1220),
    # data rows: only column 1 needs clearing; its neighbour is blank
    (345, 386, 176, 762, 776, 974),
    ...
]
```

Every tuple is `y0, y1, x0, x1, sx0, sx1`: paste the tile `sx0-sx1` repeatedly
over `x0-x1` within rows `y0-y1`. Four constraints make this look seamless,
and breaking any of them shows immediately:

* the donor width must be a multiple of 6, and `(x0 - sx0)` must be too, or
  the dither pattern drifts and the boundary becomes a visible vertical line;
* only cell interiors may be overwritten — the table's vertical rules are at
  x 172/173, 763/764, 770/771 and 987/988, and clipping one destroys the grid;
* the decorative green bar at y 238-283 is unlabelled art and must be skipped;
* column 3 is a valid donor only for the header row, because every data row's
  column 3 is occupied by the controller line art, and column 2 is not a valid
  donor for the header row because of 方向ボタン／レバー.

`TIPS` is left in Latin letters, so the rows around it are simply not tiled.

### Typesetting

Both pages are rendered from the Japanese art at the same ink height, in the
same near-white colour, with the same green glow the original labels use, so
only the glyphs differ from the surrounding art. The vocabulary is fixed by the
existing game text — grep `work\cn_text.tsv` for the term — and the three
orange headings (`HELP`, `KEYBOARD & MOUSE`, `CONTROLLER`) stay in English
because they are part of the screen's graphic design, not of its copy.

## FMV subtitles

The three movies that carry a song — `OP.bk2`, `fd2_end.bk2`, `fd2_gend.bk2`
under `USRDIR\movie\1920x1080\` — are not script files, so no archive
redirection can reach them. LanguageBarrier renders their subtitles itself and
can swap their audio track (see [FMV audio](#fmv-audio)):
`BinkOpenHook` lowercases the basename of the movie it was asked for, looks it
up in `base.fmv.subs`, reads the `.ass` named there from `languagebarrier\subs\`
and hands it to `csri_open_mem` (libass via `VSFilter.dll`). The fonts it is
allowed to use come from `base.fmv.fonts`, each registered privately with
`AddFontResourceExA(..., FR_PRIVATE, ...)` before the first movie opens.
`base.fmv.audioRedirection` replaces the movie's sound (see
[FMV audio](#fmv-audio)).

Both lists are load-bearing, and a file present on disk but absent from its list
is silently ignored — no error, no log, just an unsubbed movie or a fallback
face. `tools\build_subs.py` derives them from the directory instead of keeping a
second copy by hand:

```
work\subs\*.ass    ->  work\subs_out\subs\*.ass
work\subs\fonts\*  ->  work\subs_out\subs\fonts\*
                   ->  languagebarrier\subs\...
                   ->  base.fmv.subs / base.fmv.fonts
```

```json
"fmv": {
    "fonts": ["Indira_K.ttf", "kochi-gothic-subst.ttf", "KozMinPr6N-Bold.otf",
              "msmincho.ttc", "NixieOne-Regular.ttf",
              "NotoSansCJKsc-Regular.otf", "SourceHanSerifCN-Regular.otf",
              "Syke-Regular.ttf"],
    "subs": {"fd2_end.bk2": "fd2_end.ass",
             "fd2_gend.bk2": "fd2_gend.ass",
             "op.bk2": "op.ass"}
}
```

`subs` keys must be lowercase. The hook calls `_strlwr` on the basename before
the lookup — the source carries a `// note: case sensitive` comment — so a key
written `OP.bk2` matches nothing even though the movie on disk is `OP.bk2`.
`build_subs.py` builds the map from the `.ass` filenames and lowercases them,
which makes the mistake impossible to reintroduce.

### Font family names

libass matches a style's `Fontname` against the family name in the font's `name`
table, and every mismatch is a silent fallback to some other face. Two of the
three subtitles were authored against `思源黑体`, the Chinese alias of Noto Sans
CJK SC, but the `NotoSansCJKsc-Regular.otf` we ship carries only
`Noto Sans CJK SC` — so on a machine without 思源黑体 the Chinese dialogue came
out in whatever the fallback picked, and on a machine with it the subtitles used
a font the patch does not control. Rewriting the style lines beats patching the
`name` table: the font stays byte-identical to the one CoZ ships, and there is
nothing to redo if it is replaced by a fresh copy.

The same applies to two lowercase spellings (`nixie one`, `indira k`). Current
GDI folds case in family lookup, but the shipped family is `Nixie One` /
`Indira K`, so `FONT_ALIASES` normalises those too rather than relying on the
matcher. Only the font column of a `Style:` line is rewritten — dialogue text is
never touched, and there are no inline `\fn` overrides to worry about (verified:
0 occurrences across all three files).

```python
FONT_ALIASES = {
    "思源黑体": "Noto Sans CJK SC",
    "思源宋体": "Source Han Serif CN",
    "東風ゴシック": "Kochi Gothic",
    "nixie one": "Nixie One",
    "indira k": "Indira K",
}
```

`東風ゴシック` is a different kind of mismatch: `kochi-gothic-subst.ttf` *does*
carry that name, but only in the Japanese-locale record (nameID 1, lang
`0x0411`), and GDI only consults localized records that match the user locale.
On a Chinese or English Windows the `Kanji` styles of `fd2_gend.ass` therefore
silently resolved to SimSun — and because upstream CoZ asks for the same name,
the English patch has the same defect. The font also carries `Kochi Gothic`,
which resolves on every locale, so the staged copies request that instead.

Localized names are worth checking whenever a style looks like Japanese text:
`GetTextFaceW` on a candidate family tells you which face really got picked, and
a name that comes back as `宋体` (SimSun) is a fallback.

The one case where the file *is* rewritten instead of the style is
`SourceHanSerifCN-Regular.otf`, described under
[Serif for the two Mincho subtitles](#serif-for-the-two-mincho-subtitles): there
the Chinese record is the *only* name GDI will answer to, so there is no English
spelling a style could ask for.

Two styles reference families that are not shipped at all — `Ahellya` in
`fd2_gend.ass` (`romaji-furigana`, `translation-furigana`) and `Times New Roman`
in `fd2_end.ass` (`romaji-furigana`). Neither is referenced by any event, so
neither can reach the screen; `Times New Roman` exists on every Windows install
anyway. The files are UTF-8 **with BOM** and use CRLF, so `build_subs.py`
rewrites individual lines byte-wise instead of re-encoding the whole file, and
both survive.

### Horizontal scale

`rewrite_styles()` only touches the `Fontname` column, so the other style
fields are still exactly what CoZ authored — and CoZ authored them for the
English fonts. `ScaleX` is the field that matters: `Nixie One`, `Syke` and
`Indira K` are wide display faces, so CoZ squeezed the `Translation` /
`translation` styles to `ScaleX=80` (`fd2_gend.ass` also `ScaleY=110`) to make
them fit the frame. Han glyphs are already square, so inheriting that setting
compressed the Chinese dialogue and made it look narrow — visibly so against
`fd2_end.ass`, which happened to be authored at `ScaleX=100`.

All three styles now read `ScaleX=100 ScaleY=100`. `fd2_gend.ass` could not
simply be un-squeezed horizontally: its longest line
(`被拜访过的未来 和预想不同的色彩 也可能改变了过去`, 24 em) is 2178 px at
90 pt and would overflow 1920, so the size dropped 90 → 72 (≈ the same
cap-height as 90 × 0.8) and the longest line is now 1746 px. `op.ass` peaks at
1228 px and `fd2_end.ass` at 1050 px. The `translation - Copy` style in
`fd2_gend.ass` carries two lines of its own and was changed in step with
`translation`, otherwise those two events would be the only narrow ones left.

Because these are numeric fields rather than names, the edit lives in the
sources (`work\subs\*.ass`) — `FONT_ALIASES` cannot express it.

### Serif for the two Mincho subtitles

The three songs do not share a script. `op.ass` sets its Japanese in
`ＭＳ 明朝` and its English in `Nixie One`; `fd2_end.ass` sets them in
`小塚明朝 Pr6N B` and `Indira K`. Both are Mincho — serif. `fd2_gend.ass` is
the odd one out: `東風ゴシック` is Kochi Gothic, a sans, and its romaji is
`Syke`, also sans.

So `思源黑体` (`Noto Sans CJK SC`) was the wrong shape for two of the three.
Chinese dialogue under a serif romanisation reads as the same voice; Chinese
dialogue in a gothic next to Mincho kana reads as a different font. `op.ass`
and `fd2_end.ass` now ask for `思源宋体`, aliased to `Source Han Serif CN`;
`fd2_gend.ass` keeps the gothic, which is what its Japanese already uses.

Two traps in that font:

- `SourceHanSerifCN-Regular.otf` carries a zh-CN `name` record as well
  (`思源宋体 CN`), and GDI exposes *that* one on a Chinese locale. A style
  written `Source Han Serif CN` then matches nothing and falls back to SimSun.
  The copy in `work\subs\fonts\` is the one at the repo root with every
  non-`en-US` `name` record dropped, so the English name resolves on every
  locale — same fix as `東風ゴシック` → `Kochi Gothic`, done to the file instead
  of to the style because the style has to keep a name that works for both of
  the languages the file is written in.
- It is a `CFF` OTF with `upem=1000` and no Bold face. `op.ass` has
  `Bold=-1` on `Translation` (its `Kanji` and `Romaji` styles are bold too),
  so there GDI synthesises the bold by smearing; `fd2_end.ass` is `Bold=0`
  throughout and takes the regular weight as-is. At 60 pt under `\blur3` the
  smeared stem is ~1 px and matches the bold Mincho beside it. Shipping a real
  Bold would add another 11.6 MB for one style in one song.

Han advances are 1000/1000 em in both fonts, so no line got wider: `op.ass`
still peaks at 1228 px and `fd2_end.ass` at 1035 px, against the 1819 px
budget. Verified with real `hmtx` advances rather than a per-character
estimate.

Source Han Serif is Adobe's, under the SIL Open Font License 1.1 — and so is
`NotoSansCJKsc-Regular.otf`, which we added earlier for the same reason. Both
are ours, not CoZ's, so a distribution owes their OFL notice alongside
`THIRDPARTY.LB.txt`; the other six faces came in with CoZ's release and are
covered by what it already ships.

One caveat for a public release: the font reserves the name `Source`, and the
copy we stage is a modified one (metadata only — no glyph was added or
removed). A strict reading of OFL §3 says a modified version must not carry the
reserved name, which a family called `Source Han Serif CN` does. Subsetting is
usually treated the same way despite being routinely done. Renaming the family
to something neutral would settle it, at the cost of a matching
`FONT_ALIASES` entry and a one-line style edit; nothing else depends on the
name.

### Verifying a change

`build_subs.py` is idempotent and safe to run alone:

```powershell
python tools\build_subs.py --dry-run    # list what would be staged
python tools\build_subs.py              # stage + deploy + update base.fmv
```

`update_all.py` calls the same `build()` and picks up changed files through the
usual `out_of_sync` byte comparison, so a normal run keeps the subtitles in sync
with no extra flag. The English `*_karaonly.ass` / `*_tlonly.ass` variants that
CoZ installs are left alone: `base.fmv.subs` does not mention them, and the
`karaokeSubs` setting that used to select them is not part of this
`patchdef.json` (it has no `settings` block at all).

## FMV audio

The `.bk2` files carry their own soundtrack, low-bitrate Vorbis muxed into the
Bink container. `BinkOpenHook` looks at one more list, `base.fmv.audioRedirection`
— same lowercase basename, same lookup as `subs` — and when it hits, reads the
`.ogg` named there from `languagebarrier\audio\`, decodes it with
`stb_vorbis`, resamples it to the track's rate and feeds it to
`decompAudioInner` in place of Bink's own audio. The video frames are untouched,
so the picture is still the original.

CoZ ships four OggVorbis files for this (≈11.5 MB total). They are copied
verbatim — no re-encoding — and the map is transcribed from the official
`settings.hqFmvAudio.setter`:

```
work\subs\audio\*.OGG
    ->  work\audio_out\audio\*.OGG
    ->  languagebarrier\audio\*.OGG
    ->  base.fmv.audioRedirection
```

The tracks live in the repository next to the `.ass` files. `AUDIO_SRC_FALLBACK`
still points at `SGLBPPatch-v1.0.0-Setup\DIST\languagebarrier\audio`, and
`audio_dir()` picks whichever directory actually holds `.ogg` files, so a
checkout that never had the tracks copied in keeps working off the CoZ bundle.

| movie | track |
| --- | --- |
| `op.bk2` | `SONG01.OGG` |
| `fd2_end.bk2` | `SONG02.OGG` |
| `fd2_gend.bk2` | `SONG03.OGG` |
| `imv03.bk2`, `wdimv_01a.bk2` … `wdimv_06a.bk2` | `divergence.ogg` |

`divergence.ogg` is the divergence-meter sting, shared by all seven movies that
play it.

Unlike upstream, this is unconditional: upstream puts the same map behind the
`hqFmvAudio` bool in a `settings` block, so the stock `defaultconfig.json`
(`hqFmvAudio: false`) leaves it off until the user flips it in the launcher.
That flag is about taste — whether you want the re-recorded track at all — and
our patch has no launcher to flip it in, so shipping the map in `base.fmv`
directly is the whole feature. Removing the `settings` block also keeps
`karaokeSubs` from clobbering `base.fmv.subs`: that setting's `choices` point at
the English `*_karaonly.ass` / `*_tlonly.ass` names, and `json_merge` lets a
later setter overwrite what `base.fmv` already said.

Two gotchas inherited from the hook:

- Only four files, one of which is shared, are needed; but a movie that opens
  while another redirection is still live is skipped with a log warning, because
  the decoder state (`pVorbis`, and the resampler ring buffer) is a singleton.
  `*_end.bk2` and `*_gend.bk2` never overlap, so this does not bite here.
- `enableBinkAudioOffset` would shift the audio by −0.433 × the Bink sample rate
  to compensate for Bink's overshoot. We do not set it, so the delay stays 0,
  which is what upstream ships too.
## Uninstalling

`work\DIST_CN\卸载补丁.bat` ships next to `dinput8.dll` in the game root. It
deletes, from the folder it lives in:

- `dinput8.dll`, `VSFilter.dll` — the LanguageBarrier loader and subtitle
  renderer.
- `log.txt` — written by LanguageBarrier at runtime.
- `languagebarrier\` — the whole data folder.
- `%LOCALAPPDATA%\sglbp-cn\` — the generated config, recreated on next launch.

Nothing else is touched. The patch never writes to `script.mpk` or `system.mpk`:
text, fonts, images and manual pages all live in `languagebarrier\`, and the
game reads them through `physicalFileRedirection` / `fileRedirection` in
`patchdef.json`. So uninstalling is a pure delete — there is no backup to
restore, and `USRDIR\` stays byte-identical to a vanilla install.

The script resolves its own folder with `%~dp0`, so it works wherever the user
put it, and it needs no elevation: Steam's library folders grant `Users`
full control. A `Program Files` install owned by an admin would need the user to
right-click and run it as administrator; the script does not try to elevate
itself.
