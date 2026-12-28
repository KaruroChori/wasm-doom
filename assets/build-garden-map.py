#!/usr/bin/env python3
"""Build the original Requiem Garden E1M1 map, then run ZDBSP for nodes/blockmap.

Usage: ZDBSP=/path/to/zdbsp python3 build-garden-map.py [out.wad]
"""
import os, struct, subprocess, sys

OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), 'garden-map.wad')
CELL = 64
W, H = 36, 44
OX, OY = 18, 14

def world(gx, gy):
    return int(round((gx - OX) * CELL)), int(round((gy - OY) * CELL))

SECTORS = {
    1:  (0, 256, 'GRASS1', 'F_SKY1', 184, 'BROWN96'),    # hub lawn
    2:  (0, 256, 'FLAT4', 'F_SKY1', 204, 'BROWN96'),     # hub mosaic plaza
    3:  (0, 256, 'FLAT1', 'F_SKY1', 196, 'BROWN96'),     # hub paths
    4:  (-12, 256, 'FWATER1', 'F_SKY1', 176, 'AQTILE01'), # hub pool
    5:  (0, 256, 'FLAT1', 'F_SKY1', 188, 'BROWN1'),      # north corridor
    6:  (8, 256, 'FLAT4', 'F_SKY1', 168, 'BROWN1'),      # shrine
    7:  (16, 256, 'FLAT4', 'F_SKY1', 184, 'BROWN1'),     # dais
    8:  (0, 256, 'FLAT1', 'F_SKY1', 188, 'AQCONC11'),    # west corridor
    9:  (0, 144, 'FLAT1', 'CEIL5_1', 204, 'AQTILE01'),   # greenhouse
    10: (0, 256, 'FLAT1', 'F_SKY1', 176, 'CEILVINE'),    # east corridor
    11: (0, 256, 'GRASS1', 'F_SKY1', 162, 'CEILVINE'),   # training grove
    12: (0, 256, 'GRASS1', 'F_SKY1', 192, 'CEILVINE'),   # south garden
    13: (-12, 256, 'FWATER1', 'F_SKY1', 180, 'AQTILE01'), # south pond
    14: (16, 96, 'FLAT4', 'CEIL5_1', 150, 'AQTILE01'),   # vaulted passage
    15: (16, 256, 'FLAT1', 'F_SKY1', 200, 'CEILVINE'),   # grand entry
    16: (24, 256, 'FLAT4', 'F_SKY1', 204, 'CEILVINE'),   # lower stair
    17: (32, 256, 'FLAT4', 'F_SKY1', 208, 'CEILVINE'),   # upper stair
    18: (32, 256, 'GRASS1', 'F_SKY1', 184, 'CEILVINE'),  # high court lawn
    19: (32, 256, 'FLAT4', 'F_SKY1', 198, 'CEILVINE'),   # high court plaza
    20: (24, 256, 'FWATER1', 'F_SKY1', 184, 'AQTILE01'), # grand pool
    21: (40, 256, 'FLAT4', 'F_SKY1', 194, 'BROWN1'),     # high sanctuary
    22: (40, 104, 'FLAT4', 'CEIL5_1', 160, 'AQTILE01'),  # exit apse
    23: (24, 256, 'GRASS1', 'F_SKY1', 182, 'CEILVINE'),  # west sunken garden
    24: (16, 256, 'FWATER1', 'F_SKY1', 178, 'AQTILE01'), # west pond
    25: (40, 256, 'FLAT1', 'F_SKY1', 200, 'CEILVINE'),   # east upper terrace
}

SID_INDEX = {sid: i for i, sid in enumerate(sorted(SECTORS))}

grid = [[0] * W for _ in range(H)]
def fill(x0, x1, y0, y1, sid):
    for y in range(y0, y1):
        for x in range(x0, x1):
            grid[y][x] = sid

# existing garden hub and wings
fill(10, 26, 8, 20, 1)
fill(14, 22, 3, 8, 12)
fill(16, 20, 4, 6, 13)
fill(17, 19, 6, 8, 3)
fill(14, 22, 10, 18, 2)
fill(17, 19, 8, 12, 3)
fill(17, 19, 16, 20, 3)
fill(10, 16, 13, 15, 3)
fill(20, 26, 13, 15, 3)
fill(16, 20, 12, 16, 4)
fill(7, 10, 13, 16, 8)
fill(1, 7, 10, 19, 9)
fill(26, 29, 13, 16, 10)
fill(29, 35, 9, 20, 11)
fill(15, 21, 20, 22, 5)
fill(10, 26, 22, 28, 6)
fill(14, 22, 25, 28, 7)

# north passage from shrine to grand garden
fill(16, 20, 26, 30, 14)
# chamfered grand entry and broad stair
fill(14, 22, 30, 33, 15)
for cx, cy in ((14, 30), (21, 30), (14, 32), (21, 32)):
    grid[cy][cx] = 0
fill(14, 22, 33, 34, 16)
fill(14, 22, 34, 35, 17)
# high court, chamfered outer corners
fill(8, 28, 35, 43, 18)
for cx, cy in ((8, 35), (27, 35), (8, 42), (27, 42)):
    grid[cy][cx] = 0
fill(14, 22, 35, 43, 19)
fill(16, 20, 37, 41, 20)
fill(14, 22, 41, 43, 21)
fill(16, 20, 42, 43, 22)
# stepped lower west garden + pond
fill(3, 8, 36, 40, 23)
fill(4, 8, 35, 36, 23)
fill(4, 8, 40, 41, 23)
fill(5, 7, 37, 39, 24)
# stepped upper east terrace
fill(28, 33, 36, 40, 25)
fill(29, 33, 35, 36, 25)
fill(29, 33, 40, 41, 25)

verts = []
vmap = {}
def vid(x, y):
    key = (int(x), int(y))
    if key not in vmap:
        vmap[key] = len(verts); verts.append(key)
    return vmap[key]

sidedefs = []
def addsidedef(xoff, yoff, top, bottom, mid, sec):
    sidedefs.append((xoff, yoff, top, bottom, mid, SID_INDEX[sec])); return len(sidedefs) - 1

linedefs = []
def addline(v1, v2, front_sec, back_sec, special=0, mid_override=None):
    if front_sec == 0 and back_sec == 0: return
    if front_sec == back_sec: return
    if front_sec == 0:
        front_sec, back_sec = back_sec, 0
        v1, v2 = v2, v1
    f = SECTORS[front_sec]; b = SECTORS[back_sec] if back_sec else None
    if back_sec:
        top = 'AQTILE01' if f[1] != b[1] else '-'
        bot = 'AQTILE01' if f[0] != b[0] else '-'
        fs = addsidedef(0, 0, top, bot, '-', front_sec)
        bs = addsidedef(0, 0, top, bot, '-', back_sec)
        linedefs.append((vid(*v1), vid(*v2), 4, special, 0, fs, bs))
    else:
        mid = mid_override or f[5]
        fs = addsidedef(0, 0, '-', '-', mid, front_sec)
        linedefs.append((vid(*v1), vid(*v2), 0, special, 0, fs, -1))

def sector_at(cx, cy):
    if 0 <= cx < W and 0 <= cy < H: return grid[cy][cx]
    return 0

for cy in range(H):
    for cx in range(W + 1):
        wsec = sector_at(cx - 1, cy); esec = sector_at(cx, cy)
        if wsec == esec or (wsec == 0 and esec == 0): continue
        x = (cx - OX) * CELL; y0 = (cy - OY) * CELL; y1 = (cy + 1 - OY) * CELL
        addline((x, y0), (x, y1), esec, wsec)
for cy in range(H + 1):
    for cx in range(W):
        ssec = sector_at(cx, cy - 1); nsec = sector_at(cx, cy)
        if ssec == nsec or (ssec == 0 and nsec == 0): continue
        x0 = (cx - OX) * CELL; x1 = (cx + 1 - OX) * CELL; y = (cy - OY) * CELL
        special = 0; mid = None
        if ssec == 22 and nsec == 0 and cx in (17, 18):
            special = 11; mid = 'SW1GRAY'
        addline((x0, y), (x1, y), ssec, nsec, special, mid)

# --- Things ---------------------------------------------------------------
things = []
def thing(gx, gy, angle, typ, flags=7):
    x, y = world(gx, gy)
    things.append((x, y, int(angle) % 360, typ, flags))

# player start
thing(float(os.environ.get('START_GX', '18.0')), float(os.environ.get('START_GY', '9.5')), float(os.environ.get('START_ANGLE', '90')), 1, 7)

# hub trees, columns, blossoms
for gx, gy in ((11.5,9.5),(24.5,9.5),(11.5,18.5),(24.5,18.5)):
    thing(gx, gy, 0, 54)
for gx, gy in ((12.5,12.5),(23.5,12.5),(12.5,15.5),(23.5,15.5),(15.5,8.5),(20.5,8.5),(15.5,19.5),(20.5,19.5)):
    thing(gx, gy, 0, 43)
for gx, gy in ((14.5,10.5),(21.5,10.5),(14.5,17.5),(21.5,17.5)):
    thing(gx, gy, 0, 2028)
for i,(gx,gy) in enumerate(((15.5,11.5),(15.5,16.5),(20.5,11.5),(20.5,16.5),
                            (15.5,13.5),(15.5,14.5),(20.5,13.5),(20.5,14.5),
                            (17.5,11.5),(18.5,11.5),(17.5,16.5),(18.5,16.5),
                            (16.5,8.5),(19.5,8.5),(16.5,11.5),(19.5,11.5),
                            (11.5,12.5),(11.5,15.5),(24.5,12.5),(24.5,15.5))):
    thing(gx, gy, 0, (34,35,44,45,46)[i%5])
# ambient machines living in the hub
thing(12.5, 10.5, 180, 15001)
thing(23.5, 17.5, 180, 15002)

# south garden
for gx, gy in ((14.5,3.5),(21.5,3.5),(14.5,7.5),(21.5,7.5)):
    thing(gx, gy, 0, 43)
for gx, gy in ((16.5,4.5),(17.5,5.5),(18.5,4.5),(19.5,5.5)):
    thing(gx, gy, 0, (34,35,44,45)[int(gx+gy)%4])
for gx, gy in ((15.5,5.5),(20.5,5.5),(16.5,3.5),(19.5,3.5),(16.5,6.5),(19.5,6.5),(15.5,7.5),(20.5,7.5)):
    thing(gx, gy, 0, (34,35,44,45,46)[int(gx*3+gy)%5])
thing(21.5, 4.5, 0, 2004)
thing(15.5, 6.5, 0, 2012)
thing(16.5, 3.5, 0, 2014); thing(19.5, 3.5, 0, 2015)
thing(20.5, 7.5, 90, 15003)

# north corridor, shrine and dais
for gx, gy in ((15.5,20.5),(20.5,20.5),(15.5,21.5),(20.5,21.5),(11.5,23.5),(24.5,23.5),(11.5,26.5),(24.5,26.5)):
    thing(gx, gy, 0, 2028)
for gx, gy in ((16.5,20.5),(19.5,20.5),(16.5,21.5),(19.5,21.5)):
    thing(gx, gy, 0, (35,44,45,46)[int(gx+gy)%4])
for gx, gy in ((12.5,24.5),(23.5,24.5),(12.5,22.5),(23.5,22.5),(12.5,27.5),(23.5,27.5)):
    thing(gx, gy, 0, 43)
for gx, gy in ((13.5,22.5),(22.5,22.5),(14.5,25.5),(21.5,25.5),(15.5,27.5),(20.5,27.5),
               (13.5,24.0),(22.5,24.0),(17.5,24.5),(18.5,24.5),(17.5,25.5),(18.5,25.5)):
    thing(gx, gy, 0, (34,35,44,45,46)[int(gx*3+gy)%5])
thing(17.8, 24.5, 0, 2018)

# west corridor and greenhouse
for gx, gy in ((8.5,13.5),(8.5,15.5),(9.5,13.5),(9.5,15.5)):
    thing(gx, gy, 0, (34,35,44,45)[int(gx+gy)%4])
for gx, gy in ((2.5,11.5),(5.5,11.5),(2.5,17.5),(5.5,17.5),(1.5,14.5),(6.5,14.5)):
    thing(gx, gy, 0, 2028)
for gx, gy in ((2.5,12.5),(5.5,12.5),(2.5,16.5),(5.5,16.5),(3.5,13.5),(4.5,13.5),(3.5,15.5),(4.5,15.5),
               (1.5,11.5),(6.5,11.5),(1.5,17.5),(6.5,17.5)):
    thing(gx, gy, 0, (34,35,44,45,46)[int(gx*5+gy)%5])
for gx, gy in ((1.5,10.5),(6.5,10.5),(1.5,18.5),(6.5,18.5)):
    thing(gx, gy, 0, 43)
thing(4.5, 14.5, 0, 43)
thing(3.5, 16.5, 0, 2001)
thing(5.5, 12.5, 0, 2012)
thing(2.5, 14.5, 0, 2008); thing(6.5, 15.5, 0, 2007)
thing(5.5, 15.5, 0, 15002)

# east corridor + training grove with passive test dummies
for gx, gy in ((27.5,13.5),(27.5,15.5),(28.5,13.5),(28.5,15.5)):
    thing(gx, gy, 0, (34,35,44,45)[int(gx+gy)%4])
for gx, gy in ((30.5,19.5),(34.5,9.5)):
    thing(gx, gy, 0, 43)
for gx, gy in ((30.5,12.5),(34.5,12.5),(30.5,15.5),(32.5,14.5)):
    thing(gx, gy, 0, (34,35,44,45,46)[int(gx*3+gy*2)%5])
for gx, gy, typ in ((33.5,10.5,15010),(33.5,12.5,15011),(33.5,14.5,15012),(33.5,16.5,15013),(32.5,18.5,15014)):
    thing(gx, gy, 180, typ, 7)
thing(34.5, 19.5, 0, 2002)
thing(30.5, 18.5, 0, 2018)
thing(34.5, 11.5, 0, 2047); thing(30.5, 9.5, 0, 2007); thing(31.5, 19.5, 0, 2012)

# grand entry, stairs, high court, pool and sanctuary
for gx, gy in ((15.5,30.5),(20.5,30.5),(15.5,32.5),(20.5,32.5)):
    thing(gx, gy, 0, 2028)
for gx, gy in ((16.5,30.5),(19.5,30.5),(16.5,32.5),(19.5,32.5),(14.5,33.5),(21.5,33.5)):
    thing(gx, gy, 0, (34,35,44,45,46)[int(gx+gy)%5])
for gx, gy in ((10.5,36.5),(25.5,36.5),(10.5,41.5),(25.5,41.5)):
    thing(gx, gy, 0, 54)
for gx, gy in ((12.5,38.5),(23.5,38.5),(12.5,42.5),(25.5,42.5),(10.5,39.5),(25.5,39.5)):
    thing(gx, gy, 0, 43)
for gx, gy in ((15.5,36.5),(20.5,36.5),(15.5,41.5),(20.5,41.5)):
    thing(gx, gy, 0, 2028)
for i,(gx,gy) in enumerate(((15.5,37.5),(15.5,39.5),(20.5,37.5),(20.5,39.5),
                            (16.5,36.5),(18.5,36.5),(17.5,41.5),(18.5,41.5),
                            (14.5,35.5),(21.5,35.5),(14.5,40.5),(21.5,40.5))):
    thing(gx, gy, 0, (34,35,44,45,46)[i%5])
for gx, gy in ((16.5,37.5),(17.5,39.5),(18.5,37.5),(19.5,39.5),(17.5,38.5),(18.5,40.0)):
    thing(gx, gy, 0, (34,35,44,45)[int(gx+gy)%4])
thing(15.5, 42.5, 0, 2006)
thing(20.5, 42.5, 0, 2013)
thing(14.5, 42.5, 0, 2019)
thing(21.5, 42.5, 0, 2012)
thing(18.0, 41.5, 0, 2047); thing(16.5, 41.5, 0, 2008)
# ambient machines in and around the grand garden
thing(12.5, 36.5, 0, 15004)
thing(24.5, 36.5, 90, 15005)
thing(12.5, 40.5, 180, 15001)
thing(24.5, 40.5, 180, 15002)

# stepped west sunken garden + pond
for gx, gy in ((4.5,36.5),(6.5,39.5),(3.5,38.5)):
    thing(gx, gy, 0, 43)
for gx, gy in ((5.5,37.5),(6.5,38.5)):
    thing(gx, gy, 0, (34,35)[int(gx+gy)%2])
for gx, gy in ((4.5,38.5),(4.5,39.5),(6.5,36.5),(5.5,40.5),(7.5,37.5)):
    thing(gx, gy, 0, (44,45,46,34,35)[int(gx*3+gy)%5])
thing(5.5, 38.5, 0, 15003)
thing(4.5, 36.5, 0, 2011); thing(6.5, 40.5, 0, 2008)

# stepped upper east terrace
for gx, gy in ((30.5,36.5),(31.5,39.5),(29.5,39.5)):
    thing(gx, gy, 0, 43)
for gx, gy in ((30.5,37.5),(31.5,36.5),(30.5,39.5),(29.5,37.5),(31.5,40.5)):
    thing(gx, gy, 0, (34,35,44,45,46)[int(gx*5+gy)%5])
for gx, gy in ((29.5,36.5),(31.5,38.5)):
    thing(gx, gy, 0, 2028)
thing(30.5, 38.5, 0, 15005)
thing(29.5, 40.5, 0, 2008); thing(31.5, 37.5, 0, 2047); thing(30.5, 35.5, 0, 2014)

# --- WAD writing ----------------------------------------------------------
def pack_things():
    return b''.join(struct.pack('<hhHHH', x, y, ang, typ, fl) for x,y,ang,typ,fl in things)
def pack_linedefs():
    return b''.join(struct.pack('<HHHHhhh', v1, v2, flags, special, tag, fs, bs) for v1,v2,flags,special,tag,fs,bs in linedefs)
def pack_sidedefs():
    return b''.join(struct.pack('<hh8s8s8sH', xo, yo, t.encode()[:8].ljust(8,b'\0'), b.encode()[:8].ljust(8,b'\0'), m.encode()[:8].ljust(8,b'\0'), s) for xo,yo,t,b,m,s in sidedefs)
def pack_vertexes():
    return b''.join(struct.pack('<hh', x, y) for x,y in verts)
def pack_sectors():
    out=bytearray()
    for sid in sorted(SECTORS):
        fl,ce,fp,cp,li,w = SECTORS[sid]
        out += struct.pack('<hh8s8shhh', fl, ce, fp.encode()[:8].ljust(8,b'\0'), cp.encode()[:8].ljust(8,b'\0'), li, 0, 0)
    return bytes(out)

def write_wad(path, lumps, magic=b'PWAD'):
    data=bytearray(); directory=[]
    for name,payload in lumps:
        pos=12+len(data); data+=payload
        directory.append((pos,len(payload),name.encode('latin1')[:8].ljust(8,b'\0')))
    off=12+len(data)
    header=struct.pack('<4sII',magic,len(lumps),off)
    dirdata=b''.join(struct.pack('<II8s',p,s,n) for p,s,n in directory)
    open(path,'wb').write(header+data+dirdata)

raw_lumps = [
    ('E1M1', b''), ('THINGS', pack_things()), ('LINEDEFS', pack_linedefs()),
    ('SIDEDEFS', pack_sidedefs()), ('VERTEXES', pack_vertexes()),
    ('SEGS', b''), ('SSECTORS', b''), ('NODES', b''),
    ('SECTORS', pack_sectors()), ('REJECT', b''), ('BLOCKMAP', b''),
]
tmp = OUT + '.raw.wad'
write_wad(tmp, raw_lumps)
zdbsp = os.environ.get('ZDBSP', 'zdbsp')
subprocess.run([zdbsp, '-R', '-o', OUT, tmp], check=True)
os.remove(tmp)
print('built', OUT, 'verts', len(verts), 'lines', len(linedefs), 'sides', len(sidedefs), 'things', len(things))
