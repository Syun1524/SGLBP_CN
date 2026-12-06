"""MPK archive reader/writer (CriWare-derived layout used by MAGES engine)."""
import os
import struct

ALIGN = 0x800
TOC_ENTRY = 0x100


class Entry:
    __slots__ = ("id", "offset", "csize", "usize", "name")

    def __init__(self, id_, offset, csize, usize, name):
        self.id = id_
        self.offset = offset
        self.csize = csize
        self.usize = usize
        self.name = name

    def __repr__(self):
        return "Entry(%d,%s,%d/%d)" % (self.id, self.name, self.csize, self.usize)


def read_index(path):
    with open(path, "rb") as f:
        head = f.read(0x40)
        if head[:4] != b"MPK\0":
            raise ValueError("%s: not an MPK (magic %r)" % (path, head[:4]))
        count = struct.unpack_from("<Q", head, 0x08)[0]
        f.seek(0x40)
        toc = f.read(TOC_ENTRY * count)
    entries = []
    for i in range(count):
        base = i * TOC_ENTRY
        _flags = struct.unpack_from("<I", toc, base)[0]
        id_ = struct.unpack_from("<I", toc, base + 4)[0]
        off, csize, usize = struct.unpack_from("<QQQ", toc, base + 8)
        raw = toc[base + 0x20:base + 0xE0].split(b"\0")[0]
        name = raw.decode("ascii", "replace")
        entries.append(Entry(id_, off, csize, usize, name))
    return entries


def extract(path, outdir, only=None):
    entries = read_index(path)
    os.makedirs(outdir, exist_ok=True)
    written = []
    with open(path, "rb") as f:
        for e in entries:
            if only is not None and e.name not in only and e.id not in only:
                continue
            f.seek(e.offset)
            data = f.read(e.csize)
            if e.csize != e.usize:
                raise ValueError("%s: compressed entry %s" % (path, e.name))
            dst = os.path.join(outdir, e.name)
            with open(dst, "wb") as o:
                o.write(data)
            written.append(dst)
    return entries


def pack(toc, outpath):
    """toc: list of (id, src_path, name_in_archive)."""
    items = list(toc)
    count = len(items)
    header = bytearray(0x40)
    header[0:4] = b"MPK\0"
    header[4:8] = b"\x00\x00\x02\x00"
    struct.pack_into("<Q", header, 8, count)

    toc_bytes = bytearray(TOC_ENTRY * count)
    blobs = []
    pos = 0x40 + TOC_ENTRY * count
    pos = (pos + ALIGN - 1) // ALIGN * ALIGN
    for i, (id_, src, name) in enumerate(items):
        with open(src, "rb") as f:
            data = f.read()
        base = i * TOC_ENTRY
        struct.pack_into("<I", toc_bytes, base, 0)
        struct.pack_into("<I", toc_bytes, base + 4, id_)
        struct.pack_into("<QQQ", toc_bytes, base + 8, pos, len(data), len(data))
        nb = name.encode("ascii")[:0xBF]
        toc_bytes[base + 0x20:base + 0x20 + len(nb)] = nb
        blobs.append((pos, data))
        pos += len(data)
        pos = (pos + ALIGN - 1) // ALIGN * ALIGN

    with open(outpath, "wb") as f:
        f.write(header)
        f.write(toc_bytes)
        for off, data in blobs:
            f.seek(off)
            f.write(data)
    return outpath


def toc_from_dir(dirpath, ids=None):
    """Build a toc list sorted by entry id, using ids[name] mapping if given."""
    names = sorted(n for n in os.listdir(dirpath) if os.path.isfile(os.path.join(dirpath, n)))
    out = []
    for n in names:
        id_ = ids[n] if ids else int(n[:4])
        out.append((id_, os.path.join(dirpath, n), n))
    out.sort(key=lambda t: t[0])
    return out
