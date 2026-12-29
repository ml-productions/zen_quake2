# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/cw/mlprod
# Source: https://github.com/ml-productions/zen_quake2

# gen_dumbdumb_model.py -- generate the Dumb Dumb Gun view model
# (v_dumbdumb) as a Quake 2 MD2, plus its skin and HUD icon.
#
# A short, chunky toy raygun at the lower right of the view: a fat
# candy-red body with two brass bands, a stubby neck into a wide brass dish
# with a green emitter face and knob, and a green goo dome on top. No long
# barrel, so it doesn't read as the flamethrower. 54 frames, matching
# Weapon_Converter's Weapon_Generic numbers (hyperblaster timing): raise
# (0-5), fire (6-20: kick, then the gun jiggles, the knob throbs and the dome wobbles), idle
# (21-49: bob and a slow pulse), lower (50-53).
#
# Same MD2 writer as gen_flamer_model.py: the renderer draws from glcmds, so
# every quad/cap is a triangle fan with inline UVs; st/tris are written for
# validity. Icon: baseq2/pics/w_dumbdumb.png (the retexture override path
# loads loose .png for a missing .pcx).
#
# Author: Len Mudgett

import math
import struct

from q2gen import (ROOT, hash01, nearest_anorm, pickup_md2, smooth_rings,
                   fbm, vnoise, hash_np, region_uv, tga24)

OUT_DIR = ROOT / "baseq2" / "models" / "weapons" / "v_dumbdumb"
PICS_DIR = ROOT / "baseq2" / "pics"
PICKUP_DIR = ROOT / "baseq2" / "models" / "weapons" / "g_dumbdumb"

SKIN_NAME = b"models/weapons/v_dumbdumb/skin.tga"
SKIN_W, SKIN_H = 1024, 1024
# size written in the md2 header and st table: the engine refuses skins
# taller than 480 there, but draws with float UVs and takes the real size
# from the image, so the big skin still loads at full resolution
MD2_SKIN_W, MD2_SKIN_H = 256, 256
MAX_SKINNAME = 64
RING_N = 24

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

GUN_Y, GUN_Z = -7.0, -6.5

# skin regions (s0, t0, s1, t1)
R_BODY  = (0.02, 0.02, 0.48, 0.48)
R_BRASS = (0.52, 0.02, 0.98, 0.48)
R_BULB  = (0.02, 0.52, 0.48, 0.98)
R_METAL = (0.52, 0.52, 0.98, 0.98)

verts = []      # (pos, outward-normal)
faces = []      # ([idx fan CW-outside], [uv])
groups = {}     # name -> list of vert indices (animated parts)

def xring(x, cy, cz, r, e=1.0, tilt=0.0):
    """Ring in the Y/Z plane at station x. tilt leans the normals along X
    (sin of the surface angle) so rounded ends shade as rounded."""
    pts, dirs = [], []
    c = math.sqrt(max(0.0, 1.0 - tilt * tilt))
    for k in range(RING_N):
        a = -math.pi + 2.0 * math.pi * k / RING_N
        d = (0.0, sepow(math.cos(a), e), sepow(math.sin(a), e))
        pts.append((x, cy + r * d[1], cz + r * d[2]))
        dirs.append(vnorm((tilt, c * d[1], c * d[2])))
    return pts, dirs

def zring(z, cx, cy, r, tilt=0.0):
    """Ring in the X/Y plane at height z (dome, grip)."""
    pts, dirs = [], []
    c = math.sqrt(max(0.0, 1.0 - tilt * tilt))
    for k in range(RING_N):
        a = -math.pi + 2.0 * math.pi * k / RING_N
        d = (math.cos(a), math.sin(a), 0.0)
        pts.append((cx + r * d[0], cy + r * d[1], z))
        dirs.append(vnorm((c * d[0], c * d[1], tilt)))
    return pts, dirs

def add_verts(pts, dirs, group=None):
    base = len(verts)
    for p, d in zip(pts, dirs):
        verts.append((p, d))
    if group:
        groups.setdefault(group, []).extend(range(base, base + len(pts)))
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

def add_loft(rings, region, group=None):
    bases = [add_verts(p, d, group) for p, d in rings]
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
        a = -math.pi + 2.0 * math.pi * k / RING_N
        idx.append(base + k)
        uv.append(((s0+s1)/2 + (s1-s0)*0.45*math.cos(a),
                   (t0+t1)/2 + (t1-t0)*0.45*math.sin(a)))
    faces.append(wind_cw(idx, uv, outward))

def sphere_x(cx, cy, cz, r, steps):
    """Rings for a sphere along X, ends pulled in to small caps."""
    rings = []
    for i in range(steps + 1):
        phi = -math.pi / 2 + math.pi * (0.08 + 0.84 * i / steps)
        rings.append(xring(cx + r * math.sin(phi), cy, cz, r * math.cos(phi),
                           tilt=math.sin(phi)))
    return rings

def sphere_z(cx, cy, cz, r, steps):
    rings = []
    for i in range(steps + 1):
        phi = -math.pi / 2 + math.pi * (0.08 + 0.84 * i / steps)
        rings.append(zring(cz + r * math.sin(phi), cx, cy, r * math.cos(phi),
                           tilt=math.sin(phi)))
    return rings

# body: a fat egg, fullest just behind the middle -- short and chunky, no
# barrel, so it reads nothing like the flamethrower's long tube
body = add_loft(smooth_rings([xring( 2.0, GUN_Y, GUN_Z, 1.2, tilt=-0.8),
                 xring( 3.2, GUN_Y, GUN_Z, 2.6, tilt=-0.45),
                 xring( 6.0, GUN_Y, GUN_Z, 3.2, tilt=-0.05),
                 xring( 9.0, GUN_Y, GUN_Z, 2.9, tilt=0.2),
                 xring(11.2, GUN_Y, GUN_Z, 1.6, tilt=0.7)], 3), R_BODY)
add_cap(body[0], (-1, 0, 0), R_BODY)

# two brass bands hugging the body
for bx, br in ((4.4, 3.05), (8.6, 3.05)):
    add_loft(smooth_rings([xring(bx - 0.4, GUN_Y, GUN_Z, br - 0.25, tilt=-0.6),
              xring(bx - 0.15, GUN_Y, GUN_Z, br),
              xring(bx + 0.15, GUN_Y, GUN_Z, br),
              xring(bx + 0.4, GUN_Y, GUN_Z, br - 0.25, tilt=0.6)], 2), R_BRASS)

# stubby neck into a wide brass dish with a green emitter face
add_loft([xring(10.8, GUN_Y, GUN_Z, 1.1),
          xring(12.6, GUN_Y, GUN_Z, 1.0)], R_METAL)
dish = add_loft(smooth_rings([xring(12.4, GUN_Y, GUN_Z, 1.0, tilt=0.3),
                 xring(13.6, GUN_Y, GUN_Z, 1.4, tilt=0.5),
                 xring(14.4, GUN_Y, GUN_Z, 1.7, tilt=0.6)], 3), R_BRASS)
add_cap(dish[-1], (1, 0, 0), R_BULB)

# green knob in the middle of the dish (throbs per frame)
BULB_C = (16.2, GUN_Y, GUN_Z)
bulb = add_loft(sphere_x(*BULB_C, 2.1, 12), R_BULB, group="bulb")
add_cap(bulb[0], (-1, 0, 0), R_BULB)
add_cap(bulb[-1], (1, 0, 0), R_BULB)

# glass goo dome on top of the body (pulses with the knob)
DOME_C = (6.6, GUN_Y, GUN_Z + 2.7)
dome = add_loft(sphere_z(*DOME_C, 1.5, 10), R_BULB, group="dome")
add_cap(dome[0], (0, 0, -1), R_BULB)
add_cap(dome[-1], (0, 0, 1), R_BULB)

# grip under the body
grip = add_loft([zring(GUN_Z - 2.0, 5.0, GUN_Y, 1.1),
                 zring(GUN_Z - 6.5, 4.1, GUN_Y, 1.0)], R_METAL)
add_cap(grip[-1], (0, 0, -1), R_METAL)

NUM_XYZ = len(verts)

# ---------------------------------------------------------------- frames
#
# per frame: (dx, dz, knob scale, dome scale)

def frame_params():
    fr = []
    for z in (-13.0, -9.5, -6.5, -4.0, -1.8, 0.0):           # 0-5 raise
        fr.append((0.0, z, 1.0, 1.0))
    for i in range(15):                                       # 6-20 fire
        t = i / 14.0
        kick = -1.4 * math.exp(-5.0 * t)
        jiggle = 0.35 * math.exp(-3.0 * t) * math.sin(i * 1.9)
        throb = 1.0 + 0.3 * math.exp(-4.0 * t)
        dome = 1.0 + 0.12 * math.exp(-3.0 * t) * math.cos(i * 1.6)
        fr.append((kick, jiggle, throb, dome))
    for i in range(29):                                       # 21-49 idle
        a = 2.0 * math.pi * i / 29.0
        fr.append((0.0, 0.25 * math.sin(a), 1.0 + 0.06 * math.sin(2 * a),
                   1.0 + 0.04 * math.sin(2 * a + 1.5)))
    for z in (-3.0, -6.5, -10.0, -14.0):                      # 50-53 lower
        fr.append((0.0, z, 1.0, 1.0))
    assert len(fr) == 54
    return fr

def frame_positions(dx, dz, bscale, dscale):
    bulb_set = set(groups["bulb"])
    dome_set = set(groups["dome"])
    out = []
    for i, (p, _d) in enumerate(verts):
        x, y, z = p
        for members, c, s in ((bulb_set, BULB_C, bscale),
                              (dome_set, DOME_C, dscale)):
            if i in members:
                x = c[0] + (x - c[0]) * s
                y = c[1] + (y - c[1]) * s
                z = c[2] + (z - c[2]) * s
        out.append((x + dx, y, z + dz))
    return out


# ---------------------------------------------------------------- md2 write

def build_md2():
    params = frame_params()
    num_frames = len(params)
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
            st += struct.pack("<hh", int(uv[k][0]*MD2_SKIN_W), int(uv[k][1]*MD2_SKIN_H))
        for k in range(1, len(idx) - 1):
            tris += struct.pack("<3h3h", idx[0], idx[k], idx[k+1],
                                sbase, sbase+k, sbase+k+1)
            num_tris += 1
        sbase += len(idx)
    glcmds += struct.pack("<i", 0)
    num_glcmds += 1

    nrm = [nearest_anorm(d) for _p, d in verts]
    frames = b""
    for f, prm in enumerate(params):
        pos = frame_positions(*prm)
        mins = [min(p[i] for p in pos) for i in range(3)]
        maxs = [max(p[i] for p in pos) for i in range(3)]
        scale = [max(maxs[i]-mins[i], 1e-5) / 255.0 for i in range(3)]
        frames += struct.pack("<3f3f16s", *scale, *mins, f"dumb{f}".encode())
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
        0x32504449, 8, MD2_SKIN_W, MD2_SKIN_H, framesize,
        1, NUM_XYZ, sbase, num_tris, num_glcmds, num_frames,
        ofs_skins, ofs_st, ofs_tris, ofs_frames, ofs_glcmds, ofs_end)
    return header + skins + st + tris + frames + glcmds

# ---------------------------------------------------------------- skin

def build_skin_tga():
    import numpy as np
    # painted at 2x and averaged down, so hard-edged shapes come out smooth
    img = np.zeros((SKIN_H * 2, SKIN_W * 2, 3))
    img[:] = (40, 40, 42)

    # the alias pipeline runs intensity x2 + overbright: paint dark.
    # u runs round each ring starting at the right side (0.25 bottom,
    # 0.5 left, 0.75 top); v runs back to front.

    # body: glossy candy-red toy paint, cream racing stripe along the top,
    # a screwed seam down the left flank and a star decal
    px, u, v = region_uv(img, R_BODY)
    mott = fbm(u, v, 8, 4, 4, salt=11)
    col = np.empty(u.shape + (3,))
    col[:] = (118, 20, 22)
    col *= (0.78 + 0.34 * mott)[..., None]
    # paint chipped at the ends and along the seam, primer grey underneath
    seam_u = 0.40
    du = np.abs(u - seam_u)
    chip_n = fbm(u, v, 32, 16, 3, salt=12)
    wear = np.maximum(np.maximum(0.10 - v, v - 0.90) / 0.10, 0) * 0.6
    wear = wear + np.maximum(0.03 - du, 0) / 0.03 * 0.45
    chipped = chip_n < wear * 0.9
    col[chipped] = np.array((58, 54, 52)) * (0.8 + 0.4 * chip_n[chipped, None])
    # lengthwise stripe on top with dark pinstripes either side
    ds = np.abs(u - 0.75)
    stripe = ds < 0.055
    col[stripe] = np.array((122, 106, 76)) * (0.85 + 0.25 * mott[stripe, None])
    pin = (ds >= 0.055) & (ds < 0.068)
    col[pin] *= 0.35
    # seam: dark groove with a lit lip, screw heads every so often
    groove = du < 0.006
    col[groove] *= 0.3
    lip = (u > seam_u + 0.006) & (u < seam_u + 0.012)
    col[lip] *= 1.35
    for sv in (0.18, 0.42, 0.66, 0.86):
        # pixels are ~2x denser along v than round the ring: squash v
        r = np.hypot((u - seam_u) * 1.0, (v - sv) * 0.5)
        head = r < 0.018
        shade = 1.25 - 18.0 * (u - seam_u) - 9.0 * (v - sv)
        col[head] = np.array((70, 66, 62))[None] * shade[head, None]
        slot = head & (np.abs(u - seam_u) < 0.003)
        col[slot] = (18, 16, 16)
    # cream star on the left flank
    # about 20 units round the body per u and 12 along it per v near here
    sx, sy = (u - 0.56) / 0.045, (v - 0.55) / 0.075
    ang = np.arctan2(sy, sx)
    rad = np.hypot(sx, sy)
    # five points: radius follows a triangle wave round the circle, 1 at a tip
    tip = np.abs(((5 * (ang - np.pi / 2) / (2 * np.pi)) % 1) - 0.5) * 2
    reach = 0.42 + 0.58 * tip ** 1.6
    star = rad < reach
    col[star] = np.array((126, 112, 80)) * (0.9 + 0.2 * mott[star, None])
    edge = (~star) & (rad < reach + 0.12)
    col[edge] *= 0.4
    # tiny gloss flecks in the paint
    fleck = hash_np(np.floor(u * 900).astype(np.int64), np.floor(v * 900).astype(np.int64), 13) < 0.012
    col[fleck & ~chipped] *= 1.4
    px[:] = col

    # brass: brushed round the ring, engraved lines, tarnish in patches
    px, u, v = region_uv(img, R_BRASS)
    brush = vnoise(u, v, 2, 300, salt=21) * 0.5 + hash_np(
        np.zeros(u.shape, np.int64), np.floor(v * 512).astype(np.int64), 22) * 0.5
    tarn = fbm(u, v, 8, 4, 4, salt=23)
    col = np.empty(u.shape + (3,))
    col[:] = (128, 98, 38)
    col *= (0.88 + 0.18 * brush)[..., None]
    dark = np.clip((tarn - 0.62) * 3.0, 0, 1)[..., None]
    col = col * (1 - 0.3 * dark) + np.array((52, 50, 30)) * 0.3 * dark
    for gv in (0.33, 0.66):
        g = np.abs(v - gv) < 0.012
        col[g] *= 0.45
        col[(v - gv > 0.012) & (v - gv < 0.024)] *= 1.25
    px[:] = col

    # goo: toxic green, glowing core, darker swirls and bright veins
    px, u, v = region_uv(img, R_BULB)
    swirl = fbm(u + 0.15 * vnoise(u, v, 4, 4, salt=31), v, 6, 6, 4, salt=32)
    vein = np.clip(1.0 - np.abs(swirl - 0.5) * 18.0, 0, 1)
    hot = np.clip(1.0 - np.abs(v - 0.5) * 2.2, 0, 1)
    col = np.empty(u.shape + (3,))
    col[..., 0] = 16 + 50 * hot
    col[..., 1] = 96 + 40 * hot
    col[..., 2] = 20 + 34 * hot
    col *= (0.75 + 0.4 * swirl)[..., None]
    col += vein[..., None] * np.array((50, 70, 40))
    bub = (hash_np(np.floor(u * 40).astype(np.int64), np.floor(v * 40).astype(np.int64), 33) < 0.06) & \
        (np.hypot(u * 40 % 1 - 0.5, v * 40 % 1 - 0.5) < 0.28)
    col[bub] += (30, 50, 30)
    px[:] = col

    # gunmetal: neck and grip; diamond knurl, wear on the high spots
    px, u, v = region_uv(img, R_METAL)
    n = fbm(u, v, 8, 8, 3, salt=41)
    k1 = np.abs(((u * 48 + v * 48) % 1) - 0.5)
    k2 = np.abs(((u * 48 - v * 48) % 1) - 0.5)
    knurl = np.minimum(k1, k2)
    col = np.empty(u.shape + (3,))
    g = 40 * (0.8 + 0.4 * n) * (0.65 + 0.7 * np.clip(knurl * 4, 0, 1))
    col[..., 0] = g
    col[..., 1] = g
    col[..., 2] = g + 5
    px[:] = col

    return tga24(img.reshape(SKIN_H, 2, SKIN_W, 2, 3).mean(axis=(1, 3)))

# ---------------------------------------------------------------- icon

def build_icon():
    """w_dumbdumb: the raygun side-on, dome on top, green dish at the front."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (24, 24), (28, 28, 30, 255))
    dr = ImageDraw.Draw(im)
    dr.rectangle([0, 0, 23, 23], outline=(70, 70, 74, 255))
    dr.rectangle([6, 14, 9, 21], fill=(70, 70, 76, 255))           # grip
    dr.ellipse([6, 3, 12, 9], fill=(80, 230, 90, 255),             # goo dome
               outline=(30, 120, 40, 255))
    dr.point([8, 5], fill=(210, 255, 210, 255))
    dr.ellipse([2, 7, 16, 17], fill=(200, 40, 44, 255),            # body
               outline=(110, 18, 22, 255))
    dr.line([6, 8, 6, 16], fill=(206, 160, 66, 255))               # bands
    dr.line([12, 8, 12, 16], fill=(206, 160, 66, 255))
    dr.polygon([(16, 11), (20, 6), (21, 6), (21, 18), (20, 18),    # dish
                (16, 13)], fill=(206, 160, 66, 255))
    dr.rectangle([21, 7, 22, 17], fill=(70, 220, 80, 255))         # emitter
    return im

if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    PICS_DIR.mkdir(parents=True, exist_ok=True)
    md2 = build_md2()
    (OUT_DIR / "tris.md2").write_bytes(md2)
    print(f"wrote {OUT_DIR / 'tris.md2'} ({len(md2)} bytes, {NUM_XYZ} verts, "
          f"{len(faces)} faces, 54 frames)")
    skin = build_skin_tga()
    (OUT_DIR / "skin.tga").write_bytes(skin)
    print(f"wrote {OUT_DIR / 'skin.tga'} ({len(skin)} bytes)")
    build_icon().save(PICS_DIR / "w_dumbdumb.png")
    print(f"wrote {PICS_DIR / 'w_dumbdumb.png'}")
    PICKUP_DIR.mkdir(parents=True, exist_ok=True)
    g = pickup_md2(verts, faces, SKIN_NAME, MD2_SKIN_W, MD2_SKIN_H)
    (PICKUP_DIR / "tris.md2").write_bytes(g)
    print(f"wrote {PICKUP_DIR / 'tris.md2'} ({len(g)} bytes, pickup)")
