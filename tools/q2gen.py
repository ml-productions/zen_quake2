# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/cw/mlprod
# Source: https://github.com/ml-productions/zen_quake2

# q2gen.py -- shared helpers for the asset generators in this directory.
#
# One home for the pieces every tool was carrying its own copy of: the
# anorms table (MD2 vertex light normals), the deterministic pixel-noise
# hash, the PAK container format (reader AND writer, so the two can't
# drift), and the q2 skin PCX decoder.
#
# Author: Len Mudgett

import math
import re
import struct
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------- anorms

_ANORMS = None


def anorms():
    """id's 162 alias-model light normals, parsed from the pristine clone.
    Loaded lazily: tools that never touch MD2s don't need the file."""
    global _ANORMS
    if _ANORMS is None:
        norms = []
        text = (ROOT / "quake2" / "ref_gl" / "anorms.h").read_text()
        for m in re.finditer(
                r"\{\s*([-\d.]+)\s*,\s*([-\d.]+)\s*,\s*([-\d.]+)\s*\}", text):
            norms.append(tuple(float(g) for g in m.groups()))
        assert len(norms) == 162, f"expected 162 anorms, got {len(norms)}"
        _ANORMS = norms
    return _ANORMS


def nearest_anorm(n):
    table = anorms()
    return max(range(162),
               key=lambda i: sum(n[j] * table[i][j] for j in range(3)))

# ---------------------------------------------------------------- noise

def hash01(x, y, salt=0):
    """Deterministic per-pixel noise in [0,1) -- no RNG state to drift."""
    h = (x * 374761393 + y * 668265263 + salt * 2246822519) & 0xFFFFFFFF
    h = (h ^ (h >> 13)) * 1274126177 & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFF) / 65536.0

# ---------------------------------------------------------------- pak

PAK_MAX_NAME = 56		# name slot in a 64-byte directory entry


def read_pak(path):
    """PAK container -> {lowercased name: bytes}."""
    data = Path(path).read_bytes()
    ident, dirofs, dirlen = struct.unpack_from("<4sii", data, 0)
    assert ident == b"PACK", "not a pak file"
    entries = {}
    for off in range(dirofs, dirofs + dirlen, 64):
        name = data[off:off + PAK_MAX_NAME].split(b"\0")[0] \
            .decode("latin-1").lower()
        fpos, flen = struct.unpack_from("<ii", data, off + PAK_MAX_NAME)
        entries[name] = data[fpos:fpos + flen]
    return entries


def write_pak(path, files):
    """files = iterable of (name, bytes) -> PAK container on disk."""
    entries = []
    data = bytearray(12)            # header placeholder
    for name, raw in files:
        if len(name) >= PAK_MAX_NAME:
            raise ValueError(
                f"path too long for pak ({len(name)} >= {PAK_MAX_NAME}): {name}")
        entries.append((name, len(data), len(raw)))
        data += raw
    dirofs = len(data)
    for name, fpos, flen in entries:
        data += struct.pack("<56sii", name.encode("latin-1"), fpos, flen)
    struct.pack_into("<4sii", data, 0, b"PACK", dirofs, len(entries) * 64)
    Path(path).write_bytes(data)
    return entries

# ---------------------------------------------------------------- pcx

def decode_pcx(data):
    """8-bit single-plane RLE pcx (the q2 skin format) ->
    (width, height, index bytes, 768-byte palette)."""
    xmin, ymin, xmax, ymax = struct.unpack_from("<4H", data, 4)
    w, h = xmax - xmin + 1, ymax - ymin + 1
    pix = bytearray()
    p = 128
    end = len(data) - 769
    while len(pix) < w * h and p < end:
        b = data[p]; p += 1
        if (b & 0xC0) == 0xC0:
            pix += data[p:p + 1] * (b & 0x3F); p += 1
        else:
            pix.append(b)
    return w, h, pix, data[-768:]

# ---------------------------------------------------------------- pickup md2

def pickup_md2(verts, faces, skin_name, skin_w, skin_h, length=26.0):
    """One-frame world/pickup model (g_*) from a view model's rest pose.

    verts: [(pos, normal)], faces: [(idx fan, uv fan)] exactly as the
    view-model generators build them. The gun is centred on the origin
    (items float and spin round it) and scaled so it is `length` units
    long, about the size of id's g_ weapons. The skin is shared with the
    view model, so only geometry is written.
    """
    pts = [p for p, _n in verts]
    mins = [min(p[i] for p in pts) for i in range(3)]
    maxs = [max(p[i] for p in pts) for i in range(3)]
    centre = [(mins[i] + maxs[i]) / 2 for i in range(3)]
    k = length / max(maxs[0] - mins[0], 1e-5)
    pos = [tuple((p[i] - centre[i]) * k for i in range(3)) for p in pts]

    glcmds, st, tris = b"", b"", b""
    num_glcmds = sbase = num_tris = 0
    for idx, uv in faces:
        glcmds += struct.pack("<i", -len(idx))
        num_glcmds += 1
        for j in range(len(idx)):
            glcmds += struct.pack("<ffi", uv[j][0], uv[j][1], idx[j])
            num_glcmds += 3
        for j in range(len(idx)):
            st += struct.pack("<hh", int(uv[j][0] * skin_w), int(uv[j][1] * skin_h))
        for j in range(1, len(idx) - 1):
            tris += struct.pack("<3h3h", idx[0], idx[j], idx[j + 1],
                                sbase, sbase + j, sbase + j + 1)
            num_tris += 1
        sbase += len(idx)
    glcmds += struct.pack("<i", 0)
    num_glcmds += 1

    fmins = [min(p[i] for p in pos) for i in range(3)]
    fmaxs = [max(p[i] for p in pos) for i in range(3)]
    scale = [max(fmaxs[i] - fmins[i], 1e-5) / 255.0 for i in range(3)]
    frame = struct.pack("<3f3f16s", *scale, *fmins, b"pickup")
    for p, (_q, n) in zip(pos, verts):
        v = [min(255, max(0, round((p[i] - fmins[i]) / scale[i]))) for i in range(3)]
        frame += struct.pack("<4B", v[0], v[1], v[2], nearest_anorm(n))

    skins = skin_name.ljust(64, b"\0")
    ofs_skins = 68
    ofs_st = ofs_skins + len(skins)
    ofs_tris = ofs_st + len(st)
    ofs_frames = ofs_tris + len(tris)
    ofs_glcmds = ofs_frames + len(frame)
    ofs_end = ofs_glcmds + len(glcmds)
    header = struct.pack("<17i",
        0x32504449, 8, skin_w, skin_h, 40 + 4 * len(verts),
        1, len(verts), sbase, num_tris, num_glcmds, 1,
        ofs_skins, ofs_st, ofs_tris, ofs_frames, ofs_glcmds, ofs_end)
    return header + skins + st + tris + frame + glcmds


# ---------------------------------------------------------------- lofts

def smooth_rings(rings, sub):
    """Catmull-Rom extra rings between loft stations, so a 5-ring profile
    bends instead of kinking. rings: [(pts, dirs)], all the same size.
    The stations themselves are kept, ends are clamped."""
    n = len(rings)
    if sub <= 1 or n < 3:
        return rings

    def cr(a, b, c, d, t):
        return 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t * t
                      + (3 * b - a - 3 * c + d) * t * t * t)

    out = []
    for i in range(n - 1):
        r0, r1, r2, r3 = (rings[max(0, min(n - 1, j))] for j in (i - 1, i, i + 1, i + 2))
        out.append(r1)
        for s in range(1, sub):
            t = s / sub
            pts, dirs = [], []
            for k in range(len(r1[0])):
                pts.append(tuple(cr(r0[0][k][j], r1[0][k][j], r2[0][k][j],
                                    r3[0][k][j], t) for j in range(3)))
                d = [r1[1][k][j] * (1 - t) + r2[1][k][j] * t for j in range(3)]
                l = math.sqrt(sum(c * c for c in d)) or 1.0
                dirs.append(tuple(c / l for c in d))
            out.append((pts, dirs))
    out.append(rings[-1])
    return out


# ---------------------------------------------------------------- skins
#
# numpy painting for the 512px weapon skins. u runs round a loft ring, so
# noise tiles in u to hide the seam; v runs along the loft.

def _np():
    import numpy
    return numpy


def hash_np(ix, iy, salt=0):
    """hash01 over integer arrays."""
    np = _np()
    h = (ix.astype(np.uint64) * np.uint64(374761393)
         + iy.astype(np.uint64) * np.uint64(668265263)
         + np.uint64((salt * 2246822519) & 0xFFFFFFFF)) & np.uint64(0xFFFFFFFF)
    h = ((h ^ (h >> np.uint64(13))) * np.uint64(1274126177)) & np.uint64(0xFFFFFFFF)
    return ((h ^ (h >> np.uint64(16))) & np.uint64(0xFFFF)) / 65536.0


def vnoise(u, v, fu, fv, salt=0):
    """Smooth value noise, fu cells across u (tiles), fv cells along v."""
    np = _np()
    x, y = u * fu, v * fv
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    tx, ty = x - x0, y - y0
    tx, ty = tx * tx * (3 - 2 * tx), ty * ty * (3 - 2 * ty)

    def h(ix, iy):
        return hash_np(np.mod(ix, fu), np.mod(iy, 1 << 20), salt)

    a, b = h(x0, y0), h(x0 + 1, y0)
    c, d = h(x0, y0 + 1), h(x0 + 1, y0 + 1)
    return (a + (b - a) * tx) * (1 - ty) + (c + (d - c) * tx) * ty


def fbm(u, v, fu, fv, octaves=4, salt=0):
    """Summed octaves of vnoise, roughly 0..1."""
    total, amp, norm = 0.0, 1.0, 0.0
    for o in range(octaves):
        total = total + amp * vnoise(u, v, fu << o, fv << o, salt + 17 * o)
        norm += amp
        amp *= 0.5
    return total / norm


def region_uv(img, region):
    """(view into img, u, v) for a skin region (s0, t0, s1, t1)."""
    np = _np()
    h, w = img.shape[:2]
    x0, y0 = int(region[0] * w), int(region[1] * h)
    x1, y1 = int(region[2] * w), int(region[3] * h)
    v, u = np.mgrid[0:y1 - y0, 0:x1 - x0].astype(float)
    return img[y0:y1, x0:x1], u / (x1 - x0), v / (y1 - y0)


def tga24(img):
    """float RGB image (rows top-down, 0..255) -> uncompressed 24-bit TGA."""
    np = _np()
    h, w = img.shape[:2]
    header = struct.pack("<BBB5B4H2B", 0, 0, 2, 0, 0, 0, 0, 0, 0, 0, w, h, 24, 0)
    px = np.clip(img, 0, 255).astype(np.uint8)[::-1, :, ::-1]   # bottom-up BGR
    return header + np.ascontiguousarray(px).tobytes()
