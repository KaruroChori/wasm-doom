#!/usr/bin/env python3
"""Round the remaining 90-degree corners of a Doom-format map WAD.

Usage: ZDBSP=/path/to/zdbsp python3 smooth-map.py INPUT.wad OUTPUT.wad
"""
import math, os, struct, subprocess, sys

def read_wad(path):
    d = open(path, 'rb').read()
    _, n, off = struct.unpack_from('<4sII', d, 0)
    lumps = []
    for i in range(n):
        pos, size, name = struct.unpack_from('<II8s', d, off + i * 16)
        lumps.append((name.rstrip(b'\0').decode('latin1'), d[pos:pos + size]))
    return lumps

def write_wad(path, lumps, magic=b'PWAD'):
    data = bytearray(); directory = []
    for name, payload in lumps:
        pos = 12 + len(data); data += payload
        directory.append((pos, len(payload), name.encode('latin1')[:8].ljust(8, b'\0')))
    off = 12 + len(data)
    open(path, 'wb').write(struct.pack('<4sII', magic, len(lumps), off) + data +
                           b''.join(struct.pack('<II8s', p, s, n) for p, s, n in directory))

if len(sys.argv) != 3:
    raise SystemExit(__doc__)
inp, out = sys.argv[1:]
lumps = read_wad(inp)
markers = [n for n, _ in lumps]
mapnames = ('THINGS','LINEDEFS','SIDEDEFS','VERTEXES','SEGS','SSECTORS','NODES','SECTORS','REJECT','BLOCKMAP')
start = next(i for i, (n, _) in enumerate(lumps) if n in ('E1M1','E1M2'))
M = {n: p for n, p in lumps[start:start + 11]}
marker = lumps[start][0]

things = M['THINGS']
V = [list(struct.unpack_from('<hh', M['VERTEXES'], i)) for i in range(0, len(M['VERTEXES']), 4)]
# linedef: [v1,v2,flags,special,tag,front_side,back_side]
L = []
for k in range(0, len(M['LINEDEFS']), 14):
    v1, v2, fl, sp, tag, s1, s2 = struct.unpack_from('<HHHHhhh', M['LINEDEFS'], k)
    L.append([v1, v2, fl, sp, tag, s1, s2])
# sidedef: [xoff,yoff,top,bottom,mid,sector]
S = []
for k in range(0, len(M['SIDEDEFS']), 30):
    xo, yo, t, b, m, sec = struct.unpack_from('<hh8s8s8sH', M['SIDEDEFS'], k)
    S.append([xo, yo, t, b, m, sec])
sectors = M['SECTORS']

inc = [[] for _ in V]
for li, line in enumerate(L):
    inc[line[0]].append(li); inc[line[1]].append(li)

vmap = {tuple(p): i for i, p in enumerate(V)}
def vid(x, y):
    key = (int(round(x)), int(round(y)))
    if key not in vmap:
        vmap[key] = len(V); V.append([key[0], key[1]])
    return vmap[key]

def sidedef_sector(s):
    return S[s][5] if s >= 0 else None

corrections = {}
new_lines = []
radius_cap = 52.0
smooth_count = 0

for p, ls in enumerate(inc):
    if len(ls) != 2:
        continue
    line1, line2 = L[ls[0]], L[ls[1]]
    o1 = line1[1] if line1[0] == p else line1[0]
    o2 = line2[1] if line2[0] == p else line2[0]
    P = V[p]; O1 = V[o1]; O2 = V[o2]
    d1 = (O1[0] - P[0], O1[1] - P[1]); d2 = (O2[0] - P[0], O2[1] - P[1])
    len1 = math.hypot(*d1); len2 = math.hypot(*d2)
    if len1 < 16 or len2 < 16:
        continue
    u1 = (d1[0] / len1, d1[1] / len1); u2 = (d2[0] / len2, d2[1] / len2)
    dot = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
    if abs(dot) > 0.28:  # only near right-angle corners; leave existing smooth curves alone
        continue
    # Which sector fills the wedge between the two edge rays?
    q = (u1[0] + u2[0], u1[1] + u2[1])
    if math.hypot(*q) < 0.2:
        continue
    def wedge_sector(line):
        a, b = line[0], line[1]
        dx = V[b][0] - V[a][0]; dy = V[b][1] - V[a][1]
        # Doom front side is the right side of v1 -> v2
        d = (dy) * q[0] + (-dx) * q[1]
        if d > 0 and line[5] >= 0: return sidedef_sector(line[5])
        if d < 0 and line[6] >= 0: return sidedef_sector(line[6])
        return None
    s1w = wedge_sector(line1); s2w = wedge_sector(line2)
    if s1w is None or s1w != s2w:
        continue  # concave corner or mixed sectors: leave it alone
    s_int = s1w
    two = (line1[5] >= 0 and line1[6] >= 0 and line2[5] >= 0 and line2[6] >= 0)
    s_other = None
    if two:
        def other_sector(line):
            fs, bs = sidedef_sector(line[5]), sidedef_sector(line[6])
            return fs if bs == s_int else bs
        o1s, o2s = other_sector(line1), other_sector(line2)
        if o1s is None or o2s is None or o1s != o2s:
            continue
        s_other = o1s
    elif line1[5] < 0 or line1[6] < 0 or line2[5] < 0 or line2[6] < 0:
        pass
    # radius limited by both edges so adjacent fillets cannot overlap
    r = min(radius_cap, 0.38 * min(len1, len2))
    if r < 10:
        continue
    t1 = (P[0] + u1[0] * r, P[1] + u1[1] * r)
    t2 = (P[0] + u2[0] * r, P[1] + u2[1] * r)
    # fillet center inside the convex wedge
    theta = math.acos(dot)
    center = (P[0] + (u1[0] + u2[0]) / max(1e-6, 2 * math.cos(theta / 2)) * (r / max(1e-6, math.sin(theta / 2))),
              P[1] + (u1[1] + u2[1]) / max(1e-6, 2 * math.cos(theta / 2)) * (r / max(1e-6, math.sin(theta / 2))))
    # simpler and exact for 90 degrees: center = P + u1*r + u2*r
    if abs(dot) < 0.08:
        center = (P[0] + (u1[0] + u2[0]) * r, P[1] + (u1[1] + u2[1]) * r)
    tv1 = vid(*t1); tv2 = vid(*t2)
    corrections[(ls[0], p)] = tv1
    corrections[(ls[1], p)] = tv2
    # sample the short arc near P
    a1 = math.atan2(t1[1] - center[1], t1[0] - center[0])
    a2 = math.atan2(t2[1] - center[1], t2[0] - center[0])
    da = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
    N = 4
    pts = []
    for k in range(N + 1):
        a = a1 + da * k / N
        x = center[0] + math.cos(a) * r
        y = center[1] + math.sin(a) * r
        pts.append(vid(x, y))
    # reference sidedefs for textures
    def ref_side(line, sec):
        fs = sidedef_sector(line[5]); bs = sidedef_sector(line[6])
        if fs == sec and line[5] >= 0: return S[line[5]]
        if bs == sec and line[6] >= 0: return S[line[6]]
        return None
    ref_front = ref_side(line1, s_int) or ref_side(line2, s_int)
    ref_back = ref_side(line1, s_other) if two and s_other is not None else None
    if ref_back is None and two and s_other is not None:
        ref_back = ref_side(line2, s_other)
    for k in range(N):
        a, b = pts[k], pts[k + 1]
        mid = ((V[a][0] + V[b][0]) / 2, (V[a][1] + V[b][1]) / 2)
        dx = V[b][0] - V[a][0]; dy = V[b][1] - V[a][1]
        # ensure S_int is the right (front) side of this arc segment
        if dy * (center[0] - mid[0]) - dx * (center[1] - mid[1]) < 0:
            a, b = b, a
        if ref_front is None:
            front_s = -1
        else:
            S.append([ref_front[0], ref_front[1], ref_front[2], ref_front[3], ref_front[4], s_int])
            front_s = len(S) - 1
            if two:
                if ref_back is None:
                    S.append([0, 0, b'-', b'-', b'-', s_other])
                else:
                    S.append([ref_back[0], ref_back[1], ref_back[2], ref_back[3], ref_back[4], s_other])
                back_s = len(S) - 1
            else:
                back_s = -1
        new_lines.append([a, b, 4 if two else 0, 0, 0, front_s, back_s])
    smooth_count += 1

# Eureka's curve-drawing left stray special 15 on the hand-smoothed edges
for line in L:
    if line[3] == 15:
        line[3] = 0

for li, line in enumerate(L):
    for side in (0, 1):
        key = (li, line[side])
        if key in corrections:
            line[side] = corrections[key]
L.extend(new_lines)
# prune unreferenced vertices
used = sorted({v for line in L for v in line[:2]})
remap = {old: new for new, old in enumerate(used)}
V = [V[i] for i in used]
for line in L:
    line[0] = remap[line[0]]; line[1] = remap[line[1]]

print('smoothed corners', smooth_count, 'new lines', len(new_lines), 'verts', len(V), 'lines', len(L), 'sides', len(S))

def pack_things():
    return things
def pack_lines():
    return b''.join(struct.pack('<HHHHhhh', *line) for line in L)
def pack_sides():
    return b''.join(struct.pack('<hh8s8s8sH', *sd) for sd in S)
def pack_verts():
    return b''.join(struct.pack('<hh', *v) for v in V)
raw_lumps = [
    (marker, b''), ('THINGS', things), ('LINEDEFS', pack_lines()),
    ('SIDEDEFS', pack_sides()), ('VERTEXES', pack_verts()),
    ('SEGS', b''), ('SSECTORS', b''), ('NODES', b''),
    ('SECTORS', sectors), ('REJECT', b''), ('BLOCKMAP', b''),
]
tmp = out + '.raw.wad'
write_wad(tmp, raw_lumps)
zdbsp = os.environ.get('ZDBSP', 'zdbsp')
subprocess.run([zdbsp, '-R', '-o', out, tmp], check=True)
os.remove(tmp)
print('wrote', out)
