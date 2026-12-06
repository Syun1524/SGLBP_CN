"""Minimal DDS codec for BC1 (DXT1) and BC3 (DXT5) textures.

Only what this patch needs: decode an existing DDS to check it, and encode
RGBA pixels back into a DDS that reuses a template's header byte-for-byte, so
dimensions, mip count and flags always match what the game shipped.
"""

import struct
import sys

import numpy as np

MAGIC = b"DDS "


# ------------------------------------------------------------------ reading


def read_image(path):
    """Decode a BC1/BC3 DDS, returning (header, fourcc, width, height, rgba)."""
    with open(path, "rb") as f:
        blob = f.read()
    if len(blob) < 128 or blob[:4] != MAGIC:
        raise ValueError("%s is not a DDS file" % path)
    header = blob[:128]
    fourcc = header[84:88].decode("ascii", "replace")
    height, width = struct.unpack("<II", header[12:20])
    body = blob[128:]
    if fourcc == "DXT5":
        rgba = decode_bc3(body, width, height)
    elif fourcc == "DXT1":
        rgba = decode_bc1(body, width, height)
    else:
        raise ValueError("unsupported fourcc %r in %s" % (fourcc, path))
    return header, fourcc, width, height, rgba


def read_rgba(path):
    return read_image(path)[4]


def _unpack565(packed):
    """565 bit patterns -> float RGB, expanding each channel to full range."""
    r = ((packed >> 11) & 0x1F).astype(np.uint32)
    g = ((packed >> 5) & 0x3F).astype(np.uint32)
    b = (packed & 0x1F).astype(np.uint32)
    r = (r << 3) | (r >> 2)
    g = (g << 2) | (g >> 4)
    b = (b << 3) | (b >> 2)
    return np.stack([r, g, b], axis=-1).astype(np.float32)


def _index_bits(raw, start, count, bit_width):
    """Unpack `count` little-endian bit fields of `bit_width` bits.

    raw is (n, 16) uint8 of 16 block bytes; the fields start at byte `start`
    and run for count * bit_width / 8 bytes.
    """
    nbytes = (count * bit_width) // 8
    value = np.zeros(raw.shape[0], dtype=np.uint64)
    for i in range(nbytes):
        value |= raw[:, start + i].astype(np.uint64) << np.uint64(8 * i)
    fields = np.empty((raw.shape[0], count), dtype=np.uint8)
    for p in range(count):
        fields[:, p] = ((value >> np.uint64(bit_width * p)) & np.uint64((1 << bit_width) - 1)).astype(np.uint8)
    return fields


def _to_blocks(rgba):
    """(h, w, 4) -> ((n, 16, 4) blocks, block rows, block cols)."""
    h, w = rgba.shape[:2]
    pad_h, pad_w = (-h) % 4, (-w) % 4
    if pad_h or pad_w:
        rgba = np.pad(rgba, ((0, pad_h), (0, pad_w), (0, 0)), mode="edge")
    bh, bw = rgba.shape[0] // 4, rgba.shape[1] // 4
    blocks = rgba.reshape(bh, 4, bw, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * bw, 16, 4)
    return np.ascontiguousarray(blocks), bh, bw


def _from_blocks(blocks, height, width, bh, bw):
    out = blocks.reshape(bh, bw, 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(bh * 4, bw * 4, 4)
    return np.ascontiguousarray(out[:height, :width])


def _nearest(colors, palette):
    """Index of the closest palette entry for every block pixel.

    colors is (n, p, c), palette is (n, k, c) -> indices (n, p) and the total
    squared error per block (n,).  Expanding the squared distance keeps this to
    one (n, p, k) array instead of a (n, p, k, c) difference.
    """
    cn = (colors * colors).sum(-1)
    pn = (palette * palette).sum(-1)
    dot = np.einsum("npc,nkc->npk", colors, palette)
    dist = cn[:, :, None] - 2.0 * dot + pn[:, None, :]
    idx = dist.argmin(axis=2)
    err = np.take_along_axis(dist, idx[:, :, None], axis=2)[:, :, 0].sum(axis=1)
    return idx.astype(np.uint8), err


def _alpha_palette(a0, a1):
    """(n, 8) palette for the a0 > a1 eight-value alpha mode."""
    k = np.arange(1, 7, dtype=np.float32)
    interp = ((7.0 - k) * a0[:, None] + (k - 1.0) * a1[:, None]) / 7.0
    return np.concatenate([a0[:, None], a1[:, None], interp], axis=1)


def _nearest_scalar(values, palette):
    """Closest palette entry for every pixel; values (n, p), palette (n, k)."""
    dist = (values[:, :, None] - palette[:, None, :]) ** 2
    idx = dist.argmin(axis=2)
    err = np.take_along_axis(dist, idx[:, :, None], axis=2)[:, :, 0].sum(axis=1)
    return idx.astype(np.uint8), err


def decode_bc3(data, width, height):
    n = ((width + 3) // 4) * ((height + 3) // 4)
    raw = np.frombuffer(data, dtype=np.uint8)[: n * 16].reshape(n, 16)

    a0 = raw[:, 0].astype(np.float32)
    a1 = raw[:, 1].astype(np.float32)
    wide = (raw[:, 0] > raw[:, 1])[:, None]
    k6 = np.arange(1, 7, dtype=np.float32)
    interp8 = ((7.0 - k6) * a0[:, None] + (k6 - 1.0) * a1[:, None]) / 7.0
    k4 = np.arange(1, 5, dtype=np.float32)
    interp6 = ((5.0 - k4) * a0[:, None] + (k4 - 1.0) * a1[:, None]) / 5.0
    interp6 = np.concatenate([interp6, np.zeros((n, 1), np.float32), np.full((n, 1), 255.0, np.float32)], axis=1)
    alpha_pal = np.concatenate([a0[:, None], a1[:, None], np.where(wide, interp8, interp6)], axis=1)
    alpha_idx = _index_bits(raw, 2, 16, 3)
    alpha = np.take_along_axis(alpha_pal, alpha_idx, axis=1)

    c0 = raw[:, 8].astype(np.uint32) | (raw[:, 9].astype(np.uint32) << 8)
    c1 = raw[:, 10].astype(np.uint32) | (raw[:, 11].astype(np.uint32) << 8)
    p0 = _unpack565(c0)
    p1 = _unpack565(c1)
    color_pal = np.stack([p0, p1, (2.0 * p0 + p1) / 3.0, (p0 + 2.0 * p1) / 3.0], axis=1)
    color_idx = _index_bits(raw, 12, 16, 2)
    rgb = np.take_along_axis(color_pal, color_idx[:, :, None].repeat(3, axis=2), axis=1)

    rgba = np.concatenate([np.rint(rgb), np.rint(alpha)[:, :, None]], axis=-1)
    rgba = np.clip(rgba, 0, 255).astype(np.uint8)
    return _from_blocks(rgba, height, width, (height + 3) // 4, (width + 3) // 4)


def decode_bc1(data, width, height):
    n = ((width + 3) // 4) * ((height + 3) // 4)
    raw = np.frombuffer(data, dtype=np.uint8)[: n * 8].reshape(n, 8)
    c0 = raw[:, 0].astype(np.uint32) | (raw[:, 1].astype(np.uint32) << 8)
    c1 = raw[:, 2].astype(np.uint32) | (raw[:, 3].astype(np.uint32) << 8)
    p0 = _unpack565(c0)
    p1 = _unpack565(c1)
    four = (c0 > c1)[:, None, None]
    mid = np.where(four, (2.0 * p0 + p1) / 3.0, (p0 + p1) / 2.0)
    last = np.where(four, (p0 + 2.0 * p1) / 3.0, np.zeros_like(p0))
    color_pal = np.stack([p0, p1, mid, last], axis=1)
    color_idx = _index_bits(raw, 4, 16, 2)
    rgb = np.take_along_axis(color_pal, color_idx[:, :, None].repeat(3, axis=2), axis=1)
    alpha = np.where((~four[:, 0, 0])[:, None] & (color_idx == 3), 0.0, 255.0)
    rgba = np.concatenate([np.rint(rgb), alpha[:, :, None]], axis=-1)
    rgba = np.clip(rgba, 0, 255).astype(np.uint8)
    return _from_blocks(rgba, height, width, (height + 3) // 4, (width + 3) // 4)


# ----------------------------------------------------------------- encoding


def _pack565(rgb):
    r = np.clip(rgb[..., 0], 0, 255).astype(np.uint32) >> 3
    g = np.clip(rgb[..., 1], 0, 255).astype(np.uint32) >> 2
    b = np.clip(rgb[..., 2], 0, 255).astype(np.uint32) >> 3
    return (r << 11) | (g << 5) | b


def _color_palette(c0, c1):
    p0 = _unpack565(c0)
    p1 = _unpack565(c1)
    return np.stack([p0, p1, (2.0 * p0 + p1) / 3.0, (p0 + 2.0 * p1) / 3.0], axis=1)


def _pack_indices(idx, bit_width):
    value = np.zeros(idx.shape[0], dtype=np.uint64)
    for p in range(idx.shape[1]):
        value |= idx[:, p].astype(np.uint64) << np.uint64(bit_width * p)
    nbytes = (idx.shape[1] * bit_width) // 8
    return np.stack(
        [((value >> np.uint64(8 * i)) & np.uint64(0xFF)).astype(np.uint8) for i in range(nbytes)],
        axis=1,
    )


def _endpoints(colors):
    """Initial 565 endpoint pair per block from the colour bounding box."""
    lo = colors.min(axis=1)
    hi = colors.max(axis=1)
    inset = (hi - lo) / 16.0
    c0 = _pack565(hi - inset)
    c1 = _pack565(lo + inset)
    swap = c0[:, None] <= c1[:, None]
    hi_pack = _pack565(hi)
    lo_pack = _pack565(lo)
    c0 = np.where(swap[:, 0], lo_pack, c0)
    c1 = np.where(swap[:, 0], hi_pack, c1)
    # A BC3 block always decodes in 4 colour mode, so c0 must strictly exceed
    # c1 or the encoder and decoder would disagree about the palette.
    c1 = np.where(c0 <= c1, np.maximum(c0.astype(np.int64) - 1, 0).astype(np.uint32), c1)
    c0 = np.where(c0 <= c1, np.minimum(c1.astype(np.uint32) + 1, 0xFFFF), c0)
    return c0.astype(np.uint32), c1.astype(np.uint32)


def _encode_color_blocks(colors, rounds=2, batch=8192):
    """Compress (n, 16, 3) float blocks into (n, 8) uint8 BC3 colour halves."""
    n = colors.shape[0]
    c0 = np.empty(n, dtype=np.uint32)
    c1 = np.empty(n, dtype=np.uint32)
    idx = np.empty((n, 16), dtype=np.uint8)

    for start in range(0, n, batch):
        chunk = colors[start:start + batch]
        b0, b1 = _endpoints(chunk)
        best_idx, best_err = _nearest(chunk, _color_palette(b0, b1))
        # Greedy endpoint search: nudge one 565 channel at a time and keep any
        # change that lowers the block error.
        for _ in range(rounds):
            improved = False
            for which in (0, 1):
                for shift in (0, 5, 11):
                    for delta in (-1, 1):
                        if which == 0:
                            t0 = ((b0.astype(np.int64) + (delta << shift)) & 0xFFFF).astype(np.uint32)
                            t1 = b1
                        else:
                            t0 = b0
                            t1 = ((b1.astype(np.int64) + (delta << shift)) & 0xFFFF).astype(np.uint32)
                        ok = t0 > t1
                        if not ok.any():
                            continue
                        u0 = np.where(ok, t0, b0)
                        u1 = np.where(ok, t1, b1)
                        t_idx, t_err = _nearest(chunk, _color_palette(u0, u1))
                        better = ok & (t_err < best_err - 1e-4)
                        if better.any():
                            improved = True
                            best_err = np.where(better, t_err, best_err)
                            best_idx = np.where(better[:, None], t_idx, best_idx)
                            b0 = np.where(better, u0, b0)
                            b1 = np.where(better, u1, b1)
            if not improved:
                break
        c0[start:start + batch] = b0
        c1[start:start + batch] = b1
        idx[start:start + batch] = best_idx

    out = np.empty((n, 8), dtype=np.uint8)
    out[:, 0] = (c0 & 0xFF).astype(np.uint8)
    out[:, 1] = (c0 >> 8).astype(np.uint8)
    out[:, 2] = (c1 & 0xFF).astype(np.uint8)
    out[:, 3] = (c1 >> 8).astype(np.uint8)
    out[:, 4:8] = _pack_indices(idx, 2)
    return out


def _encode_alpha_blocks(alpha, rounds=2, batch=8192):
    """Compress (n, 16) float alpha into (n, 8) uint8 BC3 alpha halves."""
    n = alpha.shape[0]
    a0 = np.empty(n, dtype=np.float32)
    a1 = np.empty(n, dtype=np.float32)
    idx = np.empty((n, 16), dtype=np.uint8)

    for start in range(0, n, batch):
        chunk = alpha[start:start + batch]
        hi = chunk.max(axis=1)
        lo = chunk.min(axis=1)
        inset = (hi - lo) / 16.0
        hi = hi - inset
        lo = lo + inset
        # 8 value mode needs a0 > a1; clamp into range and force that order.
        hi = np.clip(np.rint(hi), 1, 255)
        lo = np.clip(np.rint(lo), 0, 254)
        a0c = np.where(hi > lo, hi, np.minimum(hi, 254) + 1)
        a1c = np.where(hi > lo, lo, a0c - 1)
        best_idx, best_err = _nearest_scalar(chunk, _alpha_palette(a0c, a1c))
        for _ in range(rounds):
            improved = False
            for which in (0, 1):
                for delta in (-2.0, 2.0):
                    a = a0c if which == 0 else a1c
                    trial = np.clip(a + delta, 0, 255)
                    t0 = trial if which == 0 else a0c
                    t1 = trial if which == 1 else a1c
                    ok = t0 > t1
                    if not ok.any():
                        continue
                    u0 = np.where(ok, t0, a0c)
                    u1 = np.where(ok, t1, a1c)
                    t_idx, t_err = _nearest_scalar(chunk, _alpha_palette(u0, u1))
                    better = ok & (t_err < best_err - 1e-4)
                    if better.any():
                        improved = True
                        best_err = np.where(better, t_err, best_err)
                        best_idx = np.where(better[:, None], t_idx, best_idx)
                        a0c = np.where(better, u0, a0c)
                        a1c = np.where(better, u1, a1c)
            if not improved:
                break
        a0[start:start + batch] = a0c
        a1[start:start + batch] = a1c
        idx[start:start + batch] = best_idx

    out = np.empty((n, 8), dtype=np.uint8)
    out[:, 0] = a0.astype(np.uint8)
    out[:, 1] = a1.astype(np.uint8)
    out[:, 2:8] = _pack_indices(idx, 3)
    return out


def encode_bc3(rgba, rounds=2):
    """Compress (h, w, 4) uint8 RGBA into a BC3 block stream."""
    blocks, _, _ = _to_blocks(rgba)
    alpha = _encode_alpha_blocks(blocks[..., 3].astype(np.float32), rounds)
    color = _encode_color_blocks(blocks[..., :3].astype(np.float32), rounds)
    out = np.empty((blocks.shape[0], 16), dtype=np.uint8)
    out[:, 0:8] = alpha
    out[:, 8:16] = color
    return out.tobytes()


def write_bc3(path, rgba, template_path):
    """Write `rgba` as a BC3 DDS carrying `template_path`'s header verbatim."""
    header, fourcc, width, height, _ = read_image(template_path)
    if fourcc != "DXT5":
        raise ValueError("template must be DXT5, got %s" % fourcc)
    if rgba.shape[:2] != (height, width):
        raise ValueError(
            "size mismatch: image is %dx%d, template is %dx%d"
            % (rgba.shape[1], rgba.shape[0], width, height)
        )
    body = encode_bc3(rgba)
    with open(path, "wb") as f:
        f.write(header)
        f.write(body)
    return len(header) + len(body)


def main(argv):
    if len(argv) < 2:
        print("usage: dds.py info <file.dds>")
        print("       dds.py to-png <in.dds> <out.png>")
        print("       dds.py from-png <in.png> <out.dds> <template.dds>")
        return 2
    cmd = argv[1]
    if cmd == "info":
        header, fourcc, width, height, rgba = read_image(argv[2])
        mips = struct.unpack("<I", header[28:32])[0]
        print("%s: %dx%d %s mips=%d" % (argv[2], width, height, fourcc, mips))
        return 0
    if cmd == "to-png":
        from PIL import Image

        _, _, _, _, rgba = read_image(argv[2])
        Image.fromarray(rgba, "RGBA").save(argv[3])
        print("wrote %s" % argv[3])
        return 0
    if cmd == "from-png":
        from PIL import Image

        rgba = np.array(Image.open(argv[2]).convert("RGBA"))
        size = write_bc3(argv[3], rgba, argv[4])
        print("wrote %s (%d bytes)" % (argv[3], size))
        return 0
    print("unknown command %r" % cmd)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
