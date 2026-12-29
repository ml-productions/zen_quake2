# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/cw/mlprod
# Source: https://github.com/ml-productions/zen_quake2

# gen_drone_model.py -- generate the sentry drone monster (monster_drone)
# as a Quake 2 MD2 plus its skin: models/monsters/drone/{tris.md2,skin.tga}.
#
# A floating Strogg drone built on a human skull: a gunmetal dome with a
# red stripe replaces the cranium, and below it hangs the bottom of the
# skull in bone -- cheekbones, a dark nasal cavity, upper teeth and a
# slightly open jaw with the gun barrel clamped between the teeth. Two red
# cyber-eyes sit in the sockets, thruster pods with blue exhaust ride either
# side of the dome, and a stubby antenna sticks out of the top. The whole
# body is rigid, so
# every animation is a per-frame transform (bob, tilt, roll, spin) of one
# mesh; normals are rotated with it so the lighting follows.
#
# Frames (must match m_drone.c):
#   0-9   stand   hover bob
#   10-17 run     nose down, faster bob
#   18-25 attack  recoil kicks on 20/22/24 (the three shots of a burst)
#   26-29 pain    jolt
#   30-39 death   rolls over and noses down as it falls
#
# Same glcmd-fan MD2 writer as the weapon generators.
#
# Author: Len Mudgett

import math
import struct

from q2gen import ROOT, hash01, nearest_anorm

OUT_DIR = ROOT / "baseq2" / "models" / "monsters" / "drone"
SKIN_NAME = b"models/monsters/drone/skin.tga"
SKIN_W, SKIN_H = 128, 64
RING_N = 12

# skin regions (s0, t0, s1, t1): 4 columns x 2 rows on a 128x64 skin
R_HULL  = (0.01, 0.02, 0.24, 0.48)
R_EYE   = (0.26, 0.02, 0.49, 0.48)
R_METAL = (0.51, 0.02, 0.74, 0.48)
R_GLOW  = (0.76, 0.02, 0.99, 0.48)
R_BONE  = (0.01, 0.52, 0.24, 0.98)
R_TEETH = (0.26, 0.52, 0.49, 0.98)
R_DARK  = (0.51, 0.52, 0.74, 0.98)

# ---------------------------------------------------------------- helpers

def vdot(a, b): return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]
def vadd(a, b): return (a[0]+b[0], a[1]+b[1], a[2]+b[2])
def vnorm(a):
    l = math.sqrt(vdot(a, a)) or 1.0
    return (a[0]/l, a[1]/l, a[2]/l)

verts = []      # (pos, normal)
faces = []      # ([idx fan, CW from outside], [uv])

def ring_x(x, cy, cz, ry, rz, tilt=0.0):
    """Ring in the Y/Z plane at station x; tilt leans normals along X."""
    pts, dirs = [], []
    c = math.sqrt(max(0.0, 1.0 - tilt * tilt))
    for k in range(RING_N):
        a = 2.0 * math.pi * k / RING_N
        d = (math.cos(a), math.sin(a))
        pts.append((x, cy + ry * d[0], cz + rz * d[1]))
        dirs.append(vnorm((tilt, c * d[0] / ry, c * d[1] / rz)))
    return pts, dirs

def ring_z(z, cx, cy, r, tilt=0.0, ry=None):
    """Ring in the X/Y plane at height z; ry makes it an ellipse."""
    rx, ry = r, (r if ry is None else ry)
    pts, dirs = [], []
    c = math.sqrt(max(0.0, 1.0 - tilt * tilt))
    for k in range(RING_N):
        a = 2.0 * math.pi * k / RING_N
        d = (math.cos(a), math.sin(a))
        pts.append((cx + rx * d[0], cy + ry * d[1], z))
        dirs.append(vnorm((c * d[0] / rx, c * d[1] / ry, tilt)))
    return pts, dirs

def add_box(c, ax, ay, az, hx, hy, hz, region):
    """Oriented box: centre c, unit axes ax/ay/az, half sizes hx/hy/hz.
    Each face gets its own verts so the edges shade hard."""
    s0, t0, s1, t1 = region
    uv = [(s0, t0), (s1, t0), (s1, t1), (s0, t1)]
    def corner(i, j, k):
        return tuple(c[n] + i * hx * ax[n] + j * hy * ay[n] + k * hz * az[n]
                     for n in range(3))
    for axis, (u, v) in ((ax, (ay, az)), (ay, (az, ax)), (az, (ax, ay))):
        for sgn in (1, -1):
            n = tuple(sgn * axis[m] for m in range(3))
            if axis is ax:
                pts = [corner(sgn, j, k) for j, k in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            elif axis is ay:
                pts = [corner(i, sgn, k) for k, i in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            else:
                pts = [corner(i, j, sgn) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            base = add_verts(pts, [n] * 4)
            faces.append(wind_cw([base, base + 1, base + 2, base + 3], uv, n))

def sweep(path, rw, rh, region, ref=(0.0, 0.0, 1.0)):
    """Tube along a path; cross-section rw wide, rh tall (ref = 'up')."""
    rings = []
    for i, p in enumerate(path):
        a = path[max(0, i - 1)]
        b = path[min(len(path) - 1, i + 1)]
        t = vnorm(tuple(b[n] - a[n] for n in range(3)))
        side = vnorm((t[1] * ref[2] - t[2] * ref[1], t[2] * ref[0] - t[0] * ref[2],
                      t[0] * ref[1] - t[1] * ref[0]))
        up = (side[1] * t[2] - side[2] * t[1], side[2] * t[0] - side[0] * t[2],
              side[0] * t[1] - side[1] * t[0])
        pts, dirs = [], []
        for k in range(RING_N):
            ang = 2.0 * math.pi * k / RING_N
            cs, sn = math.cos(ang), math.sin(ang)
            pts.append(tuple(p[n] + rw * cs * side[n] + rh * sn * up[n] for n in range(3)))
            dirs.append(vnorm(tuple(cs * side[n] / rw + sn * up[n] / rh for n in range(3))))
        rings.append((pts, dirs))
    bases = add_loft(rings, region)
    t0 = vnorm(tuple(path[0][n] - path[1][n] for n in range(3)))
    t1 = vnorm(tuple(path[-1][n] - path[-2][n] for n in range(3)))
    add_cap(bases[0], t0, region)
    add_cap(bases[-1], t1, region)

def add_verts(pts, dirs):
    base = len(verts)
    for p, d in zip(pts, dirs):
        verts.append((p, d))
    return base

def wind_cw(idx, uv, n):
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
            uv = [(s0 + (s1-s0) * k / RING_N,       t0 + (t1-t0) * tt[i]),
                  (s0 + (s1-s0) * (k+1) / RING_N,   t0 + (t1-t0) * tt[i]),
                  (s0 + (s1-s0) * (k+1) / RING_N,   t0 + (t1-t0) * tt[i+1]),
                  (s0 + (s1-s0) * k / RING_N,       t0 + (t1-t0) * tt[i+1])]
            faces.append(wind_cw(idx, uv, vnorm(mid)))
    return bases

def add_cap(base, outward, region):
    s0, t0, s1, t1 = region
    idx, uv = [], []
    for k in range(RING_N):
        a = 2.0 * math.pi * k / RING_N
        idx.append(base + k)
        uv.append(((s0+s1)/2 + (s1-s0)*0.45*math.cos(a),
                   (t0+t1)/2 + (t1-t0)*0.45*math.sin(a)))
    faces.append(wind_cw(idx, uv, outward))

def sphere_x(cx, cy, cz, r, steps, zs=1.0):
    rings = []
    for i in range(steps + 1):
        phi = -math.pi / 2 + math.pi * (0.06 + 0.88 * i / steps)
        rr = r * math.cos(phi)
        rings.append(ring_x(cx + r * math.sin(phi), cy, cz, rr, rr * zs,
                            tilt=math.sin(phi)))
    return rings

def sphere_z(cx, cy, cz, r, steps):
    rings = []
    for i in range(steps + 1):
        phi = -math.pi / 2 + math.pi * (0.08 + 0.84 * i / steps)
        rings.append(ring_z(cz + r * math.sin(phi), cx, cy, r * math.cos(phi),
                            tilt=math.sin(phi)))
    return rings

# ---------------------------------------------------------------- geometry
#
# Drone space: +X forward, +Y left, +Z up, origin at the centre of mass.

def sphere_z_cut(cx, cy, cz, r, steps, zs, z_from):
    """Upper part of a (z-squashed) sphere from height z_from to the top."""
    phi0 = math.asin(max(-1.0, min(1.0, (z_from - cz) / (r * zs))))
    rings = []
    for i in range(steps + 1):
        phi = phi0 + (math.pi / 2 * 0.94 - phi0) * i / steps
        rings.append(ring_z(cz + r * zs * math.sin(phi), cx, cy, r * math.cos(phi),
                            tilt=math.sin(phi)))
    return rings

# machine cranium: gunmetal dome, flat underside where the skull hangs
dome = add_loft(sphere_z_cut(0.0, 0.0, -0.5, 11.0, 7, 0.85, -0.5), R_HULL)
add_cap(dome[0], (0, 0, -1), R_METAL)
add_cap(dome[-1], (0, 0, 1), R_HULL)

# bottom of the skull: cheek/upper-jaw block narrowing down to the teeth
face = add_loft([ring_z(-0.4, 1.5, 0.0, 9.0, ry=9.6),
                 ring_z(-3.5, 1.8, 0.0, 8.7, ry=9.2, tilt=-0.15),
                 ring_z(-5.6, 2.4, 0.0, 7.7, ry=7.4, tilt=-0.45),
                 ring_z(-6.6, 2.8, 0.0, 6.9, ry=6.4, tilt=-0.8)], R_BONE)
add_cap(face[-1], (0, 0, -1), R_DARK)            # roof of the mouth

# cheekbones flaring out under the eyes
for side in (1.0, -1.0):
    sweep([(1.0, 8.7 * side, -2.2), (5.0, 9.4 * side, -2.4), (8.5, 7.6 * side, -2.8)],
          1.0, 0.75, R_BONE)

# red cyber-eyes in the sockets
for side in (1.0, -1.0):
    eye = add_loft(sphere_x(8.9, 3.5 * side, -0.4, 2.3, 6), R_EYE)
    add_cap(eye[0], (-1, 0, 0), R_EYE)
    add_cap(eye[-1], (1, 0, 0), R_EYE)

# nasal cavity: dark inverted triangle on the front of the face
nb = add_verts([(10.55, 0.0, -1.7), (10.45, 1.25, -4.4), (10.45, -1.25, -4.4)],
               [(1.0, 0.0, 0.0)] * 3)
faces.append(wind_cw([nb, nb + 1, nb + 2],
                     [(R_DARK[0], R_DARK[1]), (R_DARK[2], R_DARK[1]), (R_DARK[2], R_DARK[3])],
                     (1.0, 0.0, 0.0)))

def teeth_row(cx, z, radius, h, n, spread):
    for i in range(n):
        ang = math.radians(-spread + 2.0 * spread * i / (n - 1))
        rad = (math.cos(ang), math.sin(ang), 0.0)
        tan = (-math.sin(ang), math.cos(ang), 0.0)
        c = (cx + radius * rad[0], radius * rad[1], z)
        add_box(c, rad, tan, (0.0, 0.0, 1.0), 0.6, 0.62, h, R_TEETH)

teeth_row(2.8, -7.25, 6.9, 0.7, 9, 52.0)          # upper teeth

# lower jaw, hanging slightly open: U-shaped body plus the rami climbing
# back up to the cheekbones, with its own row of teeth
jaw = []
for i in range(13):
    ang = math.radians(-100.0 + 200.0 * i / 12)
    jaw.append((2.4 + 6.7 * math.cos(ang), 6.7 * math.sin(ang), -9.9))
sweep(jaw, 0.85, 1.25, R_BONE)
for side in (1.0, -1.0):
    end = jaw[0] if side < 0 else jaw[-1]
    sweep([(end[0], end[1], end[2] + 0.6), (end[0] - 0.4, end[1] + 0.5 * side, -6.0),
           (end[0] - 0.8, end[1] + 0.9 * side, -2.6)],
          0.7, 1.0, R_BONE, ref=(1.0, 0.0, 0.0))
teeth_row(2.4, -8.65, 6.5, 0.55, 9, 50.0)         # lower teeth

# gun barrel clamped between the teeth, muzzle out in front of the mouth
gun = add_loft([ring_x(3.0, 0.0, -8.0, 0.8, 0.8),
                ring_x(13.8, 0.0, -8.0, 0.8, 0.8),
                ring_x(15.0, 0.0, -8.0, 1.15, 1.15)], R_METAL)
add_cap(gun[-1], (1, 0, 0), R_GLOW)

# thruster pods either side of the dome, exhaust glowing at the back
for side in (1.0, -1.0):
    pod = add_loft([ring_x(-8.0, 12.5 * side, 2.5, 2.6, 2.6, tilt=-0.5),
                    ring_x(-6.5, 12.5 * side, 2.5, 3.3, 3.3),
                    ring_x(4.0, 12.5 * side, 2.5, 3.3, 3.3),
                    ring_x(6.0, 12.5 * side, 2.5, 2.2, 2.2, tilt=0.6)], R_METAL)
    add_cap(pod[0], (-1, 0, 0), R_GLOW)
    add_cap(pod[-1], (1, 0, 0), R_METAL)

# antenna with a red tip
add_loft([ring_z(7.5, -3.0, 0.0, 0.9),
          ring_z(13.0, -3.0, 0.0, 0.35)], R_METAL)
tip = add_loft(sphere_z(-3.0, 0.0, 13.6, 0.9, 4), R_EYE)
add_cap(tip[0], (0, 0, -1), R_EYE)
add_cap(tip[-1], (0, 0, 1), R_EYE)

NUM_XYZ = len(verts)

# ---------------------------------------------------------------- frames
#
# per frame: (dz, pitch, roll, yaw) in units/degrees; pitch > 0 = nose down

def frame_params():
    fr = []
    for i in range(10):                                   # 0-9 stand
        a = 2.0 * math.pi * i / 10.0
        fr.append((1.2 * math.sin(a), 0.0, 3.0 * math.sin(a + 1.0), 0.0))
    for i in range(8):                                    # 10-17 run
        a = 2.0 * math.pi * i / 8.0
        fr.append((0.8 * math.sin(a), 14.0, 4.0 * math.sin(a), 0.0))
    kicks = {2: 1.0, 4: 1.0, 6: 1.0}                      # 18-25 attack
    k = 0.0
    for i in range(8):
        k = kicks.get(i, k * 0.45)
        fr.append((0.3 * k, -9.0 * k, 2.0 * math.sin(i * 2.1), 0.0))
    for dz, rl in ((1.5, 18.0), (0.8, -12.0), (0.3, 6.0), (0.0, 0.0)):
        fr.append((dz, -6.0, rl, 0.0))                    # 26-29 pain
    for i in range(10):                                   # 30-39 death
        t = (i + 1) / 10.0
        fr.append((0.0, 40.0 * t, 70.0 * t, 36.0 * i))
    assert len(fr) == 40
    return fr

def rot(p, pitch, roll, yaw):
    """Pitch about Y (nose down for +), roll about X, yaw about Z."""
    x, y, z = p
    a = math.radians(roll)
    y, z = y * math.cos(a) - z * math.sin(a), y * math.sin(a) + z * math.cos(a)
    a = math.radians(pitch)
    x, z = x * math.cos(a) + z * math.sin(a), -x * math.sin(a) + z * math.cos(a)
    a = math.radians(yaw)
    x, y = x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)
    return (x, y, z)

# ---------------------------------------------------------------- md2 write

def build_md2():
    params = frame_params()
    framesize = 40 + 4 * NUM_XYZ

    glcmds, st, tris = b"", b"", b""
    num_glcmds = sbase = num_tris = 0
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

    frames = b""
    for f, (dz, pitch, roll, yaw) in enumerate(params):
        pos = [vadd(rot(p, pitch, roll, yaw), (0.0, 0.0, dz)) for p, _n in verts]
        nrm = [nearest_anorm(rot(n, pitch, roll, yaw)) for _p, n in verts]
        mins = [min(p[i] for p in pos) for i in range(3)]
        maxs = [max(p[i] for p in pos) for i in range(3)]
        scale = [max(maxs[i]-mins[i], 1e-5) / 255.0 for i in range(3)]
        frames += struct.pack("<3f3f16s", *scale, *mins, f"drone{f}".encode())
        for p, n in zip(pos, nrm):
            v = [min(255, max(0, round((p[i]-mins[i]) / scale[i]))) for i in range(3)]
            frames += struct.pack("<4B", v[0], v[1], v[2], n)

    skins = SKIN_NAME.ljust(64, b"\0")
    ofs_skins = 68
    ofs_st = ofs_skins + len(skins)
    ofs_tris = ofs_st + len(st)
    ofs_frames = ofs_tris + len(tris)
    ofs_glcmds = ofs_frames + len(frames)
    ofs_end = ofs_glcmds + len(glcmds)
    header = struct.pack("<17i",
        0x32504449, 8, SKIN_W, SKIN_H, framesize,
        1, NUM_XYZ, sbase, num_tris, num_glcmds, len(params),
        ofs_skins, ofs_st, ofs_tris, ofs_frames, ofs_glcmds, ofs_end)
    return header + skins + st + tris + frames + glcmds

# ---------------------------------------------------------------- skin

def build_skin_tga():
    header = struct.pack("<BBB5B4H2B", 0, 0, 2, 0,0,0,0,0, 0, 0, SKIN_W, SKIN_H, 24, 0)
    img = [[(40, 40, 42)] * SKIN_W for _ in range(SKIN_H)]
    # (128x64: regions are laid out by fraction, so fill() is unchanged)

    def fill(region, fn):
        x0 = int(region[0]*SKIN_W); y0 = int(region[1]*SKIN_H)
        x1 = int(region[2]*SKIN_W); y1 = int(region[3]*SKIN_H)
        for y in range(y0, y1):
            for x in range(x0, x1):
                u = (x - x0) / max(1, x1 - x0 - 1)
                v = (y - y0) / max(1, y1 - y0 - 1)
                img[y][x] = fn(x, y, u, v)

    # the alias pipeline runs intensity x2 + overbright: paint dark
    def hull(x, y, u, v):
        d = 0.85 + 0.25 * hash01(x, y, 31)
        if (x % 8) == 0 or (y % 9) == 4:
            d *= 0.7                                   # armour panel seams
        if hash01(x // 2, y // 2, 32) < 0.04:
            d *= 0.6                                   # scorches
        if abs(v - 0.5) < 0.06:                        # Strogg red equator stripe
            return (int(96 * d), int(18 * d), int(14 * d))
        return (int(46 * d), int(48 * d), int(52 * d))

    def eye(x, y, u, v):
        hot = max(0.0, 1.0 - abs(v - 0.55) * 2.4)
        d = 0.9 + 0.15 * hash01(x, y, 33)
        return (int((110 + 30 * hot) * d), int((14 + 50 * hot) * d),
                int((10 + 20 * hot) * d))

    def metal(x, y, u, v):
        d = 0.8 + 0.3 * hash01(x, y, 34)
        band = 0.75 if (y % 5) == 2 else 1.0
        g = int(34 * d * band)
        return (g, g, g + 3)

    def glow(x, y, u, v):
        r = math.hypot(u - 0.5, v - 0.5) * 2.0
        hot = max(0.0, 1.0 - r)
        return (int(30 + 60 * hot), int(60 + 70 * hot), int(110 + 30 * hot))

    def bone(x, y, u, v):
        d = 0.85 + 0.2 * hash01(x, y, 35)
        stain = 0.8 if hash01(x // 3, y // 3, 36) < 0.18 else 1.0   # grime
        crack = 0.55 if hash01(x, y // 4, 37) < 0.025 else 1.0       # hairline cracks
        d *= stain * crack
        return (int(98 * d), int(90 * d), int(70 * d))

    def teeth(x, y, u, v):
        d = 0.9 + 0.15 * hash01(x, y, 38)
        if u < 0.08 or u > 0.92:
            d *= 0.45                                  # dark gaps between teeth
        return (int(104 * d), int(96 * d), int(68 * d))

    def dark(x, y, u, v):
        d = 0.8 + 0.4 * hash01(x, y, 39)
        return (int(14 * d), int(10 * d), int(10 * d))

    fill(R_HULL, hull)
    fill(R_EYE, eye)
    fill(R_METAL, metal)
    fill(R_GLOW, glow)
    fill(R_BONE, bone)
    fill(R_TEETH, teeth)
    fill(R_DARK, dark)

    data = header
    for y in range(SKIN_H - 1, -1, -1):                # bottom-up
        for x in range(SKIN_W):
            r, g, b = img[y][x]
            data += bytes((b, g, r))
    return data

if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    md2 = build_md2()
    (OUT_DIR / "tris.md2").write_bytes(md2)
    print(f"wrote {OUT_DIR / 'tris.md2'} ({len(md2)} bytes, {NUM_XYZ} verts, "
          f"{len(faces)} faces, 40 frames)")
    skin = build_skin_tga()
    (OUT_DIR / "skin.tga").write_bytes(skin)
    print(f"wrote {OUT_DIR / 'skin.tga'} ({len(skin)} bytes)")
