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
