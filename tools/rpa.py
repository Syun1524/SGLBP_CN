"""Ren'Py RPA-3.0 archive reader.

The mobile port shipped as image.rpa is the official Chinese localisation, so
its artwork carries the Chinese wording of every baked-in image caption.
Resolution is only 1024x576 / 960x540, i.e. a reference for the text, not a
drop-in replacement for the 1920x1080 Steam assets.
"""
import os
import pickle
import struct
import zlib


class Entry:
    __slots__ = ("name", "offset", "size", "prefix")

    def __init__(self, name, offset, size, prefix):
        self.name = name
        self.offset = offset
        self.size = size
        self.prefix = prefix

    def __repr__(self):
        return "Entry(%s,%d,%d)" % (self.name, self.offset, self.size)


def read_index(path):
    with open(path, "rb") as f:
        head = f.readline()
        if not head.startswith(b"RPA-3.0 "):
            raise ValueError("%s: not an RPA-3.0 archive (magic %r)"
                             % (path, head[:8]))
        parts = head.split()
        table_off = int(parts[1], 16)
        key = int(parts[2], 16)
        f.seek(table_off)
        raw = pickle.loads(zlib.decompress(f.read()))

    entries = []
    for name, val in raw.items():
        # Each value is a single-element list wrapping (offset, length, prefix):
        # {'bg/foo.jpg': [(off, len, '')], ...}
        if isinstance(val, (list, tuple)) and len(val) == 1:
            val = val[0]
        off, size = int(val[0]) ^ key, int(val[1]) ^ key
        prefix = val[2] if len(val) > 2 else ""
        entries.append(Entry(name, off, size, prefix))
    entries.sort(key=lambda e: e.name)
    return entries


def extract(path, outdir, names=None):
    """Extract the named entries (all of them when `names` is None)."""
    entries = read_index(path)
    if names is not None:
        wanted = set(names)
        entries = [e for e in entries if e.name in wanted]
        missing = wanted - {e.name for e in entries}
        if missing:
            raise KeyError("%s: no such entry %s"
                           % (path, ", ".join(sorted(missing)[:5])))
    os.makedirs(outdir, exist_ok=True)
    written = []
    with open(path, "rb") as f:
        for e in entries:
            f.seek(e.offset)
            data = f.read(e.size)
            if len(data) != e.size:
                raise ValueError("%s: short read for %s" % (path, e.name))
            dst = os.path.join(outdir, e.name.replace("/", "_"))
            with open(dst, "wb") as o:
                o.write(data)
            written.append(dst)
    return written


def search(entries, *needles):
    """Entries whose name contains any of `needles` (case-insensitive)."""
    lows = [n.lower() for n in needles]
    return [e for e in entries if any(n in e.name.lower() for n in lows)]
