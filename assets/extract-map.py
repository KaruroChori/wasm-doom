#!/usr/bin/env python3
"""Extract one Doom map from a WAD into a standalone map WAD.

Usage: python3 extract-map.py INPUT.wad E1M1 OUTPUT.wad
"""
import struct, sys

def read_wad(path):
    data = open(path, 'rb').read()
    magic, n, off = struct.unpack_from('<4sII', data, 0)
    lumps = []
    for i in range(n):
        pos, size, name = struct.unpack_from('<II8s', data, off + i * 16)
        lumps.append((name.rstrip(b'\0').decode('latin1'), data[pos:pos + size]))
    return magic, lumps

def write_wad(path, lumps, magic=b'PWAD'):
    data = bytearray(); directory = []
    for name, payload in lumps:
        pos = 12 + len(data); data += payload
        directory.append((pos, len(payload), name.encode('latin1')[:8].ljust(8, b'\0')))
    off = 12 + len(data)
    header = struct.pack('<4sII', magic, len(lumps), off)
    dirdata = b''.join(struct.pack('<II8s', p, s, n) for p, s, n in directory)
    open(path, 'wb').write(header + data + dirdata)

if len(sys.argv) != 4:
    raise SystemExit(__doc__)
wad, mapname, out = sys.argv[1:]
magic, lumps = read_wad(wad)
names = [n for n, _ in lumps]
if mapname not in names:
    raise SystemExit(f'{mapname} not found in {wad}')
start = names.index(mapname)
mapnames = ('THINGS','LINEDEFS','SIDEDEFS','VERTEXES','SEGS','SSECTORS','NODES','SECTORS','REJECT','BLOCKMAP')
block = [lumps[start]]
for expected in mapnames:
    idx = start + 1 + len(block) - 1
    if idx >= len(lumps) or lumps[idx][0] != expected:
        raise SystemExit(f'{mapname}: expected {expected} at {idx}, got {lumps[idx][0] if idx < len(lumps) else "EOF"}')
    block.append(lumps[idx])
write_wad(out, block)
print(f'extracted {mapname} ({sum(len(p) for _, p in block)} bytes) -> {out}')
