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

from q2gen import ROOT, hash01, nearest_anorm, pickup_md2

OUT_DIR = ROOT / "baseq2" / "models" / "weapons" / "v_dumbdumb"
PICS_DIR = ROOT / "baseq2" / "pics"
PICKUP_DIR = ROOT / "baseq2" / "models" / "weapons" / "g_dumbdumb"

SKIN_NAME = b"models/weapons/v_dumbdumb/skin.tga"
SKIN_W, SKIN_H = 64, 64
MAX_SKINNAME = 64
RING_N = 10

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
body = add_loft([xring( 2.0, GUN_Y, GUN_Z, 1.2, tilt=-0.8),
                 xring( 3.2, GUN_Y, GUN_Z, 2.6, tilt=-0.45),
                 xring( 6.0, GUN_Y, GUN_Z, 3.2, tilt=-0.05),
                 xring( 9.0, GUN_Y, GUN_Z, 2.9, tilt=0.2),
                 xring(11.2, GUN_Y, GUN_Z, 1.6, tilt=0.7)], R_BODY)
add_cap(body[0], (-1, 0, 0), R_BODY)

# two brass bands hugging the body
for bx, br in ((4.4, 3.05), (8.6, 3.05)):
    add_loft([xring(bx - 0.4, GUN_Y, GUN_Z, br - 0.25, tilt=-0.6),
              xring(bx - 0.15, GUN_Y, GUN_Z, br),
              xring(bx + 0.15, GUN_Y, GUN_Z, br),
              xring(bx + 0.4, GUN_Y, GUN_Z, br - 0.25, tilt=0.6)], R_BRASS)

# stubby neck into a wide brass dish with a green emitter face
add_loft([xring(10.8, GUN_Y, GUN_Z, 1.1),
          xring(12.6, GUN_Y, GUN_Z, 1.0)], R_METAL)
dish = add_loft([xring(12.4, GUN_Y, GUN_Z, 1.0, tilt=0.3),
                 xring(13.6, GUN_Y, GUN_Z, 1.4, tilt=0.5),
                 xring(14.4, GUN_Y, GUN_Z, 1.7, tilt=0.6)], R_BRASS)
add_cap(dish[-1], (1, 0, 0), R_BULB)

# green knob in the middle of the dish (throbs per frame)
BULB_C = (16.2, GUN_Y, GUN_Z)
bulb = add_loft(sphere_x(*BULB_C, 2.1, 6), R_BULB, group="bulb")
add_cap(bulb[0], (-1, 0, 0), R_BULB)
add_cap(bulb[-1], (1, 0, 0), R_BULB)

# glass goo dome on top of the body (pulses with the knob)
DOME_C = (6.6, GUN_Y, GUN_Z + 2.7)
dome = add_loft(sphere_z(*DOME_C, 1.5, 5), R_BULB, group="dome")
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
        d = 0.88 + 0.2 * hash01(x, y, 11)
        if hash01(x // 3, y // 3, 12) < 0.05:
            d *= 1.45                                # glossy toy-paint flecks
        stripe = 1.25 if abs(v - 0.5) < 0.06 else 1.0   # cream racing stripe
        if stripe > 1.0:
            return (int(118 * d), int(104 * d), int(78 * d))
        return (int(116 * d), int(22 * d), int(24 * d))

    def brass(x, y, u, v):
        d = 0.8 + 0.3 * hash01(x, y, 13)
        return (int(108 * d), int(82 * d), int(34 * d))

    def bulb(x, y, u, v):
        # bright toxic green, hot spot near the centre of the strip
        hot = max(0.0, 1.0 - abs(v - 0.5) * 2.2)
        d = 0.9 + 0.15 * hash01(x, y, 14)
        return (int((20 + 60 * hot) * d), int((110 + 30 * hot) * d),
                int((24 + 40 * hot) * d))

    def metal(x, y, u, v):
        d = 0.85 + 0.3 * hash01(x, y, 15)
        band = 0.85 if (y % 6) == 2 else 1.0
        g = int(44 * d * band)
        return (g, g, g + 4)

    fill(R_BODY, body)
    fill(R_BRASS, brass)
    fill(R_BULB, bulb)
    fill(R_METAL, metal)

    data = header
    for y in range(SKIN_H - 1, -1, -1):              # bottom-up
        for x in range(SKIN_W):
            r, g, b = img[y][x]
            data += bytes((b, g, r))
    return data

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
    g = pickup_md2(verts, faces, SKIN_NAME, SKIN_W, SKIN_H)
    (PICKUP_DIR / "tris.md2").write_bytes(g)
    print(f"wrote {PICKUP_DIR / 'tris.md2'} ({len(g)} bytes, pickup)")
