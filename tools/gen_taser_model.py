# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/cw/mlprod
# Source: https://github.com/ml-productions/zen_quake2

# gen_taser_model.py -- generate the taser view model (v_taser) as a
# Quake 2 MD2, plus its skin and HUD icon.
#
# A boxy safety-yellow stun gun at the lower right of the view: a black dart
# cartridge on the nose with two copper dart tubes, a blue charge strip down
# the side and a black grip. 56 frames, matching Weapon_Taser's
# Weapon_Generic numbers (blaster timing): raise (0-4), fire (5-8: kick on
# 5, then 6/7 are the two frames Weapon_Taser_Fire flips between while the
# current flows, so they buzz apart a little), idle (9-52: slow bob), lower
# (53-55).
#
# Same MD2 writer as gen_flamer_model.py: the renderer draws from glcmds, so
# every quad/cap is a triangle fan with inline UVs; st/tris are written for
# validity. Icon: baseq2/pics/w_taser.png (the retexture override path loads
# loose .png for a missing .pcx).
#
# Author: Len Mudgett

import math
import struct

from q2gen import ROOT, hash01, nearest_anorm, pickup_md2

OUT_DIR = ROOT / "baseq2" / "models" / "weapons" / "v_taser"
PICS_DIR = ROOT / "baseq2" / "pics"
PICKUP_DIR = ROOT / "baseq2" / "models" / "weapons" / "g_taser"

SKIN_NAME = b"models/weapons/v_taser/skin.tga"
SKIN_W, SKIN_H = 64, 64
MAX_SKINNAME = 64
RING_N = 8

# ---------------------------------------------------------------- helpers

def vdot(a, b): return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]
def vadd(a, b): return (a[0]+b[0], a[1]+b[1], a[2]+b[2])
def vnorm(a):
    l = math.sqrt(vdot(a, a)) or 1.0
    return (a[0]/l, a[1]/l, a[2]/l)
def sepow(u, e): return math.copysign(abs(u) ** e, u)

# ---------------------------------------------------------------- geometry
#
# View-model space: +X forward, +Y left, +Z up, origin at the eye.

GUN_Y, GUN_Z = -7.0, -7.0

# skin regions (s0, t0, s1, t1)
R_BODY   = (0.02, 0.02, 0.48, 0.48)
R_CART   = (0.52, 0.02, 0.98, 0.48)
R_COPPER = (0.02, 0.52, 0.48, 0.98)
R_GRIP   = (0.52, 0.52, 0.98, 0.98)

verts = []      # (pos, outward-normal)
faces = []      # ([idx fan CW-outside], [uv])

def xring(x, cy, cz, ry, rz=None, e=1.0):
    """Ring in the Y/Z plane at station x; e < 1 squares it off."""
    rz = ry if rz is None else rz
    pts, dirs = [], []
    for k in range(RING_N):
        a = -math.pi + 2.0 * math.pi * k / RING_N + math.pi / RING_N
        d = (0.0, sepow(math.cos(a), e), sepow(math.sin(a), e))
        pts.append((x, cy + ry * d[1], cz + rz * d[2]))
        dirs.append(vnorm((0.0, d[1] / ry, d[2] / rz)))
    return pts, dirs

def zring(z, cx, cy, rx, ry, e=1.0):
    """Ring in the X/Y plane at height z (for the grip)."""
    pts, dirs = [], []
    for k in range(RING_N):
        a = -math.pi + 2.0 * math.pi * k / RING_N + math.pi / RING_N
        d = (sepow(math.cos(a), e), sepow(math.sin(a), e), 0.0)
        pts.append((cx + rx * d[0], cy + ry * d[1], z))
        dirs.append(vnorm((d[0] / rx, d[1] / ry, 0.0)))
    return pts, dirs

def add_verts(pts, dirs):
    base = len(verts)
    for p, d in zip(pts, dirs):
        verts.append((p, d))
    return base

def wind_cw(idx, uv, n):
    """Order a fan CW seen from outside, by the Newell polygon normal."""
    nx = ny = nz = 0.0
    for i in range(len(idx)):
        a = verts[idx[i]][0]
        b = verts[idx[(i + 1) % len(idx)]][0]
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    if vdot((nx, ny, nz), n) > 0:
        return idx[::-1], uv[::-1]
    return idx, uv

def add_loft(rings, region):
    bases = [add_verts(p, d) for p, d in rings]
    tt = [i / (len(rings) - 1.0) for i in range(len(rings))]
    s0, t0, s1, t1 = region
    for i in range(len(rings) - 1):
        for k in range(RING_N):
            k2 = (k + 1) % RING_N
            idx = [bases[i]+k, bases[i]+k2, bases[i+1]+k2, bases[i+1]+k]
            mid = (0.0, 0.0, 0.0)
            for j in idx:
                mid = vadd(mid, verts[j][1])
            sk  = s0 + (s1 - s0) * (k / RING_N)
            sk2 = s0 + (s1 - s0) * ((k + 1) / RING_N)
            ta  = t0 + (t1 - t0) * tt[i]
            tb  = t0 + (t1 - t0) * tt[i+1]
            uv = [(sk, ta), (sk2, ta), (sk2, tb), (sk, tb)]
            faces.append(wind_cw(idx, uv, vnorm(mid)))
    return bases

def add_cap(base, outward, region):
    s0, t0, s1, t1 = region
    idx, uv = [], []
    for k in range(RING_N):
        a = -math.pi + 2.0 * math.pi * k / RING_N + math.pi / RING_N
        idx.append(base + k)
        uv.append(((s0+s1)/2 + (s1-s0)*0.45*math.cos(a),
                   (t0+t1)/2 + (t1-t0)*0.45*math.sin(a)))
    faces.append(wind_cw(idx, uv, outward))

# body: a tall, squared-off yellow housing, tapering slightly at the nose
body = add_loft([xring( 5.0, GUN_Y, GUN_Z, 1.3, 1.8, e=0.35),
                 xring( 9.5, GUN_Y, GUN_Z, 1.4, 1.9, e=0.35),
                 xring(14.0, GUN_Y, GUN_Z + 0.2, 1.25, 1.7, e=0.4)], R_BODY)
add_cap(body[0], (-1, 0, 0), R_BODY)

# black dart cartridge clipped on the nose
cart = add_loft([xring(14.0, GUN_Y, GUN_Z + 0.2, 1.4, 1.85, e=0.35),
                 xring(16.8, GUN_Y, GUN_Z + 0.2, 1.4, 1.85, e=0.35)], R_CART)
add_cap(cart[-1], (1, 0, 0), R_CART)

# two copper dart tubes poking out of the cartridge face
for dz in (0.8, -0.6):
    tube = add_loft([xring(16.6, GUN_Y, GUN_Z + 0.2 + dz, 0.34),
                     xring(17.8, GUN_Y, GUN_Z + 0.2 + dz, 0.34)], R_COPPER)
    add_cap(tube[-1], (1, 0, 0), R_CART)            # dark bore

# grip, raked back
grip = add_loft([zring(GUN_Z - 1.4, 7.6, GUN_Y, 1.0, 0.85, e=0.5),
                 zring(GUN_Z - 5.5, 6.4, GUN_Y, 0.95, 0.8, e=0.5)], R_GRIP)
add_cap(grip[-1], (0, 0, -1), R_GRIP)

NUM_XYZ = len(verts)

# ---------------------------------------------------------------- frames

def frame_offsets():
    """(dx, dy, dz) per frame."""
    offs = []
    for z in (-12.0, -8.0, -4.5, -1.8, 0.0):              # 0-4 raise
        offs.append((0.0, 0.0, z))
    offs.append((-1.0, 0.0, 0.2))                          # 5 darts fly
    offs.append((-0.45, 0.12, 0.08))                       # 6 \ buzz pair
    offs.append((-0.55, -0.12, -0.04))                     # 7 /
    offs.append((-0.15, 0.0, 0.0))                         # 8 settle
    for i in range(44):                                    # 9-52 idle bob
        offs.append((0.0, 0.0, 0.22 * math.sin(2.0 * math.pi * i / 44.0)))
    for z in (-4.0, -8.5, -13.0):                          # 53-55 lower
        offs.append((0.0, 0.0, z))
    assert len(offs) == 56
    return offs

# ---------------------------------------------------------------- md2 write

def build_md2():
    offsets = frame_offsets()
    num_frames = len(offsets)
    framesize = 40 + 4 * NUM_XYZ

    glcmds = b""
    num_glcmds = 0
    st = b""
    tris = b""
    sbase = 0
    num_tris = 0
    for idx, uv in faces:
        glcmds += struct.pack("<i", -len(idx))
        num_glcmds += 1
        for k in range(len(idx)):
            glcmds += struct.pack("<ffi", uv[k][0], uv[k][1], idx[k])
            num_glcmds += 3
        for k in range(len(idx)):
            st += struct.pack("<hh", int(uv[k][0]*SKIN_W), int(uv[k][1]*SKIN_H))
        for k in range(1, len(idx) - 1):
            tris += struct.pack("<3h3h", idx[0], idx[k], idx[k+1],
                                sbase, sbase+k, sbase+k+1)
            num_tris += 1
        sbase += len(idx)
    glcmds += struct.pack("<i", 0)
    num_glcmds += 1

    nrm = [nearest_anorm(d) for _p, d in verts]
    frames = b""
    for f, (dx, dy, dz) in enumerate(offsets):
        pos = [(p[0]+dx, p[1]+dy, p[2]+dz) for p, _d in verts]
        mins = [min(p[i] for p in pos) for i in range(3)]
        maxs = [max(p[i] for p in pos) for i in range(3)]
        scale = [max(maxs[i]-mins[i], 1e-5) / 255.0 for i in range(3)]
        frames += struct.pack("<3f3f16s", *scale, *mins, f"tase{f}".encode())
        for p, n in zip(pos, nrm):
            v = [min(255, max(0, round((p[i]-mins[i]) / scale[i]))) for i in range(3)]
            frames += struct.pack("<4B", v[0], v[1], v[2], n)

    skins = SKIN_NAME.ljust(MAX_SKINNAME, b"\0")
    ofs_skins = 68
    ofs_st = ofs_skins + len(skins)
    ofs_tris = ofs_st + len(st)
    ofs_frames = ofs_tris + len(tris)
    ofs_glcmds = ofs_frames + len(frames)
    ofs_end = ofs_glcmds + len(glcmds)

    header = struct.pack("<17i",
        0x32504449, 8, SKIN_W, SKIN_H, framesize,
        1, NUM_XYZ, sbase, num_tris, num_glcmds, num_frames,
        ofs_skins, ofs_st, ofs_tris, ofs_frames, ofs_glcmds, ofs_end)
    return header + skins + st + tris + frames + glcmds

# ---------------------------------------------------------------- skin

def build_skin_tga():
    header = struct.pack("<BBB5B4H2B", 0, 0, 2, 0,0,0,0,0, 0, 0, SKIN_W, SKIN_H, 24, 0)
    img = [[(60, 60, 62)] * SKIN_W for _ in range(SKIN_H)]

    def fill(region, fn):
        x0 = int(region[0]*SKIN_W); y0 = int(region[1]*SKIN_H)
        x1 = int(region[2]*SKIN_W); y1 = int(region[3]*SKIN_H)
        for y in range(y0, y1):
            for x in range(x0, x1):
                u = (x - x0) / max(1, x1 - x0 - 1)
                v = (y - y0) / max(1, y1 - y0 - 1)
                img[y][x] = fn(x, y, u, v)

    # the alias pipeline runs intensity x2 + overbright: paint dark
    def body(x, y, u, v):
        d = 0.85 + 0.25 * hash01(x, y, 21)
        if hash01(x // 2, y // 2, 22) < 0.05:
            d *= 0.6                                 # scuffs
        # blue charge strip on the side faces (u wraps round the ring)
        if abs(v - 0.55) < 0.07 and (0.1 < u < 0.4 or 0.6 < u < 0.9):
            return (int(20 * d), int(60 * d), int(130 * d))
        return (int(124 * d), int(100 * d), int(14 * d))

    def cart(x, y, u, v):
        d = 0.8 + 0.4 * hash01(x, y, 23)
        g = int(22 * d)
        return (g, g, g + 2)

    def copper(x, y, u, v):
        d = 0.8 + 0.3 * hash01(x, y, 24)
        return (int(110 * d), int(56 * d), int(30 * d))

    def grip(x, y, u, v):
        d = 0.85 + 0.3 * hash01(x, y, 25)
        ridge = 0.7 if (y % 4) == 1 else 1.0         # rubber grip ridges
        g = int(30 * d * ridge)
        return (g, g, g)

    fill(R_BODY, body)
    fill(R_CART, cart)
    fill(R_COPPER, copper)
    fill(R_GRIP, grip)

    data = header
    for y in range(SKIN_H - 1, -1, -1):              # bottom-up
        for x in range(SKIN_W):
            r, g, b = img[y][x]
            data += bytes((b, g, r))
    return data

# ---------------------------------------------------------------- icon

def build_icon():
    """w_taser: yellow stun gun side-on with a blue bolt off the darts."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (24, 24), (28, 28, 30, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, 23, 23], outline=(70, 70, 74, 255))
    dr.polygon([(4, 14), (8, 14), (7, 21), (3, 21)], fill=(46, 46, 50, 255))
    dr.rectangle([2, 8, 11, 14], fill=(232, 190, 30, 255),
                 outline=(120, 94, 10, 255))
    dr.line([3, 12, 10, 12], fill=(60, 130, 255, 255))      # charge strip
    dr.rectangle([12, 8, 14, 14], fill=(36, 36, 40, 255))   # cartridge
    dr.rectangle([15, 9, 16, 9], fill=(200, 110, 60, 255))  # dart tubes
    dr.rectangle([15, 13, 16, 13], fill=(200, 110, 60, 255))
    bolt = [(17, 4), (21, 4), (19, 9), (22, 9), (17, 19), (18, 12), (16, 12)]
    dr.polygon(bolt, fill=(120, 190, 255, 255), outline=(40, 90, 220, 255))
    return im

if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PICS_DIR.mkdir(parents=True, exist_ok=True)
    md2 = build_md2()
    (OUT_DIR / "tris.md2").write_bytes(md2)
    print(f"wrote {OUT_DIR / 'tris.md2'} ({len(md2)} bytes, {NUM_XYZ} verts, "
          f"{len(faces)} faces, 56 frames)")
    skin = build_skin_tga()
    (OUT_DIR / "skin.tga").write_bytes(skin)
    print(f"wrote {OUT_DIR / 'skin.tga'} ({len(skin)} bytes)")
    build_icon().save(PICS_DIR / "w_taser.png")
    print(f"wrote {PICS_DIR / 'w_taser.png'}")
    PICKUP_DIR.mkdir(parents=True, exist_ok=True)
    g = pickup_md2(verts, faces, SKIN_NAME, SKIN_W, SKIN_H)
    (PICKUP_DIR / "tris.md2").write_bytes(g)
    print(f"wrote {PICKUP_DIR / 'tris.md2'} ({len(g)} bytes, pickup)")
