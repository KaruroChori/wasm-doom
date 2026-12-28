import struct, math, colorsys, sys, os, random
from collections import Counter

SRC = sys.argv[1] if len(sys.argv) > 1 else os.environ.get('FREEDOOM_WAD', '')
OUT = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), '..', 'build', 'lzcc_doom.wad')
if not SRC or not os.path.exists(SRC):
    raise SystemExit('usage: build-wad.py <freedoom1.wad> [out.wad]\n(or set FREEDOOM_WAD)')

def read_wad(path):
    data=open(path,'rb').read()
    magic,n,off=struct.unpack_from('<4sII',data,0)
    lumps=[]
    for i in range(n):
        pos,size,name=struct.unpack_from('<II8s',data,off+i*16)
        lumps.append([name.rstrip(b'\0').decode('latin1'), data[pos:pos+size]])
    return lumps

def write_wad(lumps, path, magic=b'IWAD'):
    data=bytearray(); directory=[]
    for name,payload in lumps:
        pos=12+len(data)
        data += payload
        directory.append((pos,len(payload),name.encode('latin1')[:8].ljust(8,b'\0')))
    off=12+len(data)
    header=struct.pack('<4sII',magic,len(lumps),off)
    dirdata=b''.join(struct.pack('<II8s',p,s,n) for p,s,n in directory)
    open(path,'wb').write(header+data+dirdata)

# ---------- palette ----------
stops = {
    'neutral': [(0.0,(8,8,9)),(0.22,(26,25,23)),(0.45,(58,54,48)),(0.68,(105,99,88)),(0.86,(162,155,138)),(1.0,(235,229,214))],
    'crimson': [(0.0,(18,7,8)),(0.25,(55,15,17)),(0.5,(100,29,30)),(0.72,(150,52,46)),(0.9,(196,84,66)),(1.0,(235,145,118))],
    'amber':   [(0.0,(20,13,8)),(0.25,(58,38,17)),(0.5,(108,73,29)),(0.72,(164,116,40)),(0.9,(214,168,80)),(1.0,(242,216,150))],
    'olive':   [(0.0,(12,14,12)),(0.25,(32,38,28)),(0.5,(62,70,50)),(0.72,(99,108,80)),(0.9,(146,156,122)),(1.0,(204,210,180))],
    'steel':   [(0.0,(10,13,17)),(0.25,(29,38,48)),(0.5,(56,72,88)),(0.72,(89,111,131)),(0.9,(132,155,174)),(1.0,(198,213,222))],
    'moss':    [(0.0,(10,14,10)),(0.25,(29,40,25)),(0.5,(57,78,45)),(0.72,(92,118,68)),(0.9,(136,162,100)),(1.0,(200,216,168))],
}
def eval_ramp(name, t):
    t=max(0.0,min(1.0,t))
    arr=stops[name]
    if t<=arr[0][0]: return arr[0][1]
    for (t0,c0),(t1,c1) in zip(arr,arr[1:]):
        if t<=t1:
            f=(t-t0)/(t1-t0) if t1>t0 else 0
            return tuple(int(round(c0[i]+(c1[i]-c0[i])*f)) for i in range(3))
    return arr[-1][1]

def style_color(r,g,b):
    h,s,v=colorsys.rgb_to_hsv(r/255.0,g/255.0,b/255.0)
    lum=(0.299*r+0.587*g+0.114*b)/255.0
    hue=h*360.0
    if s < 0.12 or (lum > 0.68 and s < 0.5):
        ramp='neutral'
    elif hue < 24 or hue >= 332:
        ramp='crimson'
    elif hue < 65:
        ramp='amber'
    elif hue < 150:
        ramp='olive' if (g>=b) else 'moss'
    elif hue < 200:
        ramp='olive'
    elif hue < 270:
        ramp='steel'
    elif hue < 315:
        ramp='crimson'
    else:
        ramp='amber'
    # keep some colorful accents noticeable but restrained
    t = lum * (0.95 + 0.15*min(1.0,s*1.7))
    return eval_ramp(ramp, t)

# ---------- patch encode/decode ----------
def patch_dims(data):
    if len(data)<8: return (0,0,0,0)
    w,h,l,t=struct.unpack_from('<HHhh',data,0)
    return w,h,l,t

def encode_patch(pix,w,h,left=0,top=0):
    # pix list of len w*h, values 0..255 or -1 transparent
    cols=[]; offsets=[]
    hdr_len=8+4*w
    cur=hdr_len
    for x in range(w):
        col=bytearray()
        ys=[pix[y*w+x] for y in range(h)]
        y=0
        while y<h:
            if ys[y] < 0:
                y+=1; continue
            start=y; run=[]
            while y<h and ys[y]>=0:
                run.append(ys[y]); y+=1
            # split max 254 (topdelta limited to <254 and length <=254)
            pos=0
            while pos < len(run):
                chunk=run[pos:pos+250]
                # keep topdelta <= 250
                if start+pos > 250:
                    # emit as separate post with topdelta 251? not ideal; fallback limit; heights small
                    pass
                col += bytes((start+pos, len(chunk), 0))
                col += bytes(chunk)
                col += b'\x00'
                pos += len(chunk)
        col += b'\xff'
        offsets.append(cur)
        cols.append(bytes(col))
        cur += len(col)
    out=bytearray(struct.pack('<HHhh',w,h,left,top))
    for o in offsets: out += struct.pack('<I',o)
    for c in cols: out += c
    return bytes(out)

def decode_patch(data):
    w,h,l,t=patch_dims(data)
    if w==0 or h==0: return w,h,l,t,[-1]*(w*h)
    offs=struct.unpack_from('<%dI'%w,data,8)
    pix=[-1]*(w*h)
    for x,off in enumerate(offs):
        i=off
        while i < len(data):
            td=data[i]; i+=1
            if td==0xff: break
            if i+1>=len(data): break
            ln=data[i]; i+=2
            for k in range(ln):
                y=td+k
                if 0<=y<h and i+k < len(data) and x < w:
                    pix[y*w+x]=data[i+k]
            i+=ln+1
    return w,h,l,t,pix

# ---------- palette ----------
orig_lumps=read_wad(SRC)
by_name={}
for name,payload in orig_lumps:
    if name not in by_name: by_name[name]=payload
orig_pal_raw=by_name['PLAYPAL']
orig_pal0=orig_pal_raw[:768]
new_pal0=bytearray()
for i in range(256):
    r,g,b=orig_pal0[i*3:i*3+3]
    nr,ng,nb=style_color(r,g,b)
    new_pal0 += bytes((nr,ng,nb))
new_playpal=bytearray()
for pi in range(14):
    pal=orig_pal_raw[pi*768:(pi+1)*768]
    if pi==0:
        new_playpal += new_pal0
    else:
        out=bytearray()
        for i in range(256):
            r,g,b=pal[i*3:i*3+3]
            nr,ng,nb=style_color(r,g,b)
            out += bytes((nr,ng,nb))
        new_playpal += out
pal0=[tuple(new_pal0[i*3:i*3+3]) for i in range(256)]
_pal_cache={}
def P(rgb):
    if isinstance(rgb,int): return rgb
    if rgb in _pal_cache: return _pal_cache[rgb]
    r,g,b=rgb
    best=0; bd=1<<30
    for i,(pr,pg,pb) in enumerate(pal0):
        d=(pr-r)**2+(pg-g)**2+(pb-b)**2
        if d<bd: bd=d; best=i
        if d==0: break
    _pal_cache[rgb]=best
    return best

# style colors
INK=(18,17,16); CHAR=(34,32,29); DARK=(58,54,47); DEEP=(78,74,64)
OLIVE=(92,96,74); MOSS=(98,112,75); STONE=(128,122,105); LIGHTSTONE=(168,160,141)
CREAM=(214,206,184); LIGHT=(236,230,215); WHITE=(246,242,230)
RED=(138,47,47); BRIGHTRED=(190,72,58); AMBER=(176,122,31); GOLD=(214,168,80)
STEEL=(84,101,114); BLUE=(107,138,160); PALE=(188,201,208)

def pix(x,y,w,h,c): return P(c)
# Generate a matching COLORMAP for the recoloured palette
def build_colormap():
    out=bytearray()
    for lvl in range(34):
        if lvl==0 or lvl>=32:
            out += bytes(range(256))
            continue
        t=(lvl-1)/30.0
        f=max(0.10,1.0-0.88*(t**1.15))
        for i in range(256):
            r,g,b=new_pal0[i*3:i*3+3]
            sr=int(round(r*f)); sg=int(round(g*f)); sb=int(round(b*f))
            best=0; bd=1<<30
            for j,(pr,pg,pb) in enumerate(pal0):
                d=(pr-sr)**2+(pg-sg)**2+(pb-sb)**2
                if d<bd: bd=d; best=j
                if d==0: break
            out.append(best)
    return bytes(out)
NEW_COLORMAP=build_colormap()


# ---------- texture names etc ----------
def parse_pnames(data):
    n=struct.unpack_from('<I',data,0)[0]
    return [data[4+i*8:4+i*8+8].rstrip(b'\0').decode('latin1') for i in range(n)]

def parse_textures(data, pnames):
    if not data: return []
    n=struct.unpack_from('<I',data,0)[0]
    offs=struct.unpack_from('<%dI'%n,data,4)
    out=[]
    for o in offs:
        name=data[o:o+8].rstrip(b'\0').decode('latin1')
        masked,width,height,coldir,pc=struct.unpack_from('<ihhih',data,o+8)
        patches=[]
        for j in range(pc):
            po=o+22+j*10
            ox,oy,pi,step,cm=struct.unpack_from('<hhHHH',data,po)
            patches.append((ox,oy,pnames[pi] if pi < len(pnames) else '?'))
        out.append((name,width,height,patches))
    return out

pnames0=parse_pnames(by_name['PNAMES'])
tex1=parse_textures(by_name['TEXTURE1'],pnames0)
tex2=parse_textures(by_name.get('TEXTURE2',b''),pnames0)
all_tex=tex1+tex2
tex_dims={t[0]:(t[1],t[2]) for t in all_tex}
print('textures',len(all_tex), 'tex1',len(tex1))

# E1M1 map lump slice; preserve the original Freedoom E1M1 to adapt as E1M2
e1=next(i for i,(n,p) in enumerate(orig_lumps) if n=='E1M1')
freedoom_map_lumps=[[n,p] for n,p in orig_lumps[e1:e1+11]]
GARDEN_MAP=os.path.join(os.path.dirname(__file__),'garden-map.wad')
USE_GARDEN_MAP=os.path.exists(GARDEN_MAP)
if USE_GARDEN_MAP:
    g_lumps=read_wad(GARDEN_MAP)
    g_start=next(i for i,(n,p) in enumerate(g_lumps) if n=='E1M1')
    g_map=[]
    for j in range(g_start,min(len(g_lumps),g_start+11)):
        g_map.append([g_lumps[j][0],g_lumps[j][1]])
    orig_lumps[e1:e1+11]=g_map
map_lumps=orig_lumps[e1:e1+11]
def raw(name):
    for n,p in map_lumps:
        if n==name: return p
    raise KeyError(name)
sd=raw('SIDEDEFS'); map_tex=set()
for k in range(0,len(sd),30):
    xo,yo,t,b,m,sec=struct.unpack_from('<hh8s8s8sH',sd,k)
    for s in (t,b,m):
        nm=s.rstrip(b'\0').decode('latin1')
        if nm and nm!='-': map_tex.add(nm)
secs=raw('SECTORS'); map_flats=set()
for k in range(0,len(secs),26):
    floor,ceil=struct.unpack_from('<8s8s',secs,k+4)
    for s in (floor,ceil):
        nm=s.rstrip(b'\0').decode('latin1'); map_flats.add(nm)
def collect_map_textures(lumps):
    for nm,pl in lumps:
        if nm=='SIDEDEFS':
            out=set()
            for k in range(0,len(pl),30):
                xo,yo,t,b,m,sec=struct.unpack_from('<hh8s8s8sH',pl,k)
                for tx in (t,b,m):
                    txn=tx.rstrip(b'\0').decode('latin1')
                    if txn and txn!='-': out.add(txn)
            return out
    return set()
# E1M2: optional depot-map.wad override, otherwise adapt Freedoom's E1M1 as E1M2
DEPOT_MAP=os.path.join(os.path.dirname(__file__),'depot-map.wad')
DEPOT_CUSTOM=os.path.exists(DEPOT_MAP)
if DEPOT_CUSTOM:
    d_lumps=read_wad(DEPOT_MAP)
    d_start=next((i for i,(n,p) in enumerate(d_lumps) if n in ('E1M2','E1M1')),None)
    if d_start is None: raise SystemExit('depot-map.wad: no E1M2 or E1M1 marker')
    depot_lumps=[[d_lumps[j][0],d_lumps[j][1]] for j in range(d_start,min(len(d_lumps),d_start+11))]
    depot_lumps[0][0]='E1M2'
else:
    depot_lumps=[[n,p] for n,p in freedoom_map_lumps]
    depot_lumps[0][0]='E1M2'

map_tex |= collect_map_textures(freedoom_map_lumps) | collect_map_textures(depot_lumps)
print('map textures',len(map_tex),'flats',len(map_flats))

anim_prefixes=('BLODGR','SLADRIP','BLODRIP','FIRE','GSTFONT','ROCKRED','BFALL','SFALL','WFALL','DBRAIN')
anim_names=set()
for t in all_tex:
    if t[0].startswith(anim_prefixes): anim_names.add(t[0])
switch_names=set(t[0] for t in all_tex if t[0].startswith('SW1') or t[0].startswith('SW2'))
custom_tex=set(map_tex) | switch_names | anim_names | {t[0] for t in all_tex if t[0].startswith('SKY')}

def draw_line(img,w,h,x0,y0,x1,y1,c,thick=1):
    thick=max(1,int(thick)); ci=P(c); x0=int(x0); y0=int(y0); x1=int(x1); y1=int(y1)
    dx=abs(x1-x0); dy=abs(y1-y0); sx=1 if x0<x1 else -1; sy=1 if y0<y1 else -1; err=dx-dy
    while True:
        for oy in range(-((thick-1)//2),thick//2+1):
            for ox in range(-((thick-1)//2),thick//2+1):
                xx=x0+ox; yy=y0+oy
                if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=ci
        if x0==x1 and y0==y1: break
        e2=2*err
        if e2>-dy: err-=dy; x0+=sx
        if e2<dx: err+=dx; y0+=sy

# ---------- wall pattern ----------
def hash_name(name):
    h=2166136261
    for ch in name.encode('latin1'):
        h=((h^ch)*16777619) & 0xffffffff
    return h

def nrand(name,x,y,seed=0):
    h=(hash_name(name) ^ ((x*374761393 + y*668265263 + seed*1442695041) & 0xffffffff)) & 0xffffffff
    h=((h ^ (h>>13))*1274126177) & 0xffffffff
    h=(h ^ (h>>16)) & 0xffffffff
    return h / 4294967295.0

def make_wall(name,w,h):
    n=name.upper(); rnd=random.Random(hash_name(name))
    img=[0]*(w*h)
    def put(x,y,c):
        if 0<=x<w and 0<=y<h: img[y*w+x]=P(c)
    def rect(x0,y0,x1,y1,c):
        for yy in range(max(0,y0),min(h-1,y1)+1):
            for xx in range(max(0,x0),min(w-1,x1)+1): put(xx,yy,c)
    def line(x0,y0,x1,y1,c,thick=1):
        draw_line(img,w,h,x0,y0,x1,y1,c,thick)

    if n.startswith('SKY'):
        # 1024-wide panorama: 360 degrees map to one texture width, so only one moon exists.
        for y in range(h):
            t=y/max(1,h-1)
            c=eval_ramp('steel',0.06+0.36*t)
            if t>0.58:
                k=(t-0.58)/0.42
                c=tuple(int(c[i]+((176,122,31)[i]-c[i])*k*0.42) for i in range(3))
            for x in range(w): put(x,y,c)
        for i in range(max(10,w*h//360)):
            x=rnd.randrange(w); y=rnd.randrange(max(1,h*3//5))
            put(x,y,CREAM if rnd.random()<.6 else PALE)
        # distant skyline, kept periodic across the panorama wrap
        for x in range(w):
            sx=min(x%64,64-(x%64))
            bh=(int(nrand(n,sx,0,7)*3)+1)*max(1,h//20)
            for y in range(h-bh,h):
                put(x,y,INK if ((x//6)%2==0) else CHAR)
                if (x%5==0) and ((y+x)%7==0) and y>h-bh+2: put(x,y,AMBER)
        # one fractured moon, as if shattered by massive explosions
        cx=int(w*0.30); cy=int(h*0.30); r=max(12,int(min(w,h)*0.19))
        for y in range(max(0,cy-r-24),min(h,cy+r+25)):
            for x in range(max(0,cx-r-24),min(w,cx+r+25)):
                dx=x-cx; dy=y-cy; d=(dx*dx+dy*dy)**0.5
                if r*1.15<d<r*1.46 and ((x*3+y*5)%9==0): put(x,y,AMBER if (x+y)%2 else DARK)
                elif r*1.5<d<r*1.64 and ((x*7+y*3)%17==0): put(x,y,CHAR)
        gaps=((math.radians(24),), (math.radians(112),), (math.radians(203),), (math.radians(292),))
        bites=((math.radians(40),math.radians(84),0.58),(math.radians(148),math.radians(178),0.72),(math.radians(247),math.radians(272),0.62))
        for y in range(max(0,cy-r),min(h,cy+r+1)):
            for x in range(max(0,cx-r),min(w,cx+r+1)):
                dx=x-cx; dy=y-cy; rho=(dx*dx+dy*dy)**0.5
                if rho>r: continue
                ang=math.atan2(dy,dx)
                gap=False
                for gi,(base,) in enumerate(gaps):
                    jag=math.radians(5.0+7.5*(rho/r))*math.sin(rho*0.42+gi*1.9)
                    diff=abs((ang-base-jag+math.pi)%(2*math.pi)-math.pi)
                    if rho>r*0.10 and diff < math.radians(2.4+4.2*(rho/r)):
                        gap=True; break
                if not gap:
                    for a0,a1,inner in bites:
                        if inner*r<rho<=r and ((ang-a0)%(2*math.pi))<=(a1-a0):
                            gap=True; break
                if gap: continue
                shade=dx*0.5-dy*0.65
                if shade < -r*0.25: c=LIGHT
                elif shade > r*0.35: c=STONE
                else: c=CREAM
                if (dx+int(r*0.25))**2+(dy+int(r*0.20))**2 < (r*0.24)**2: c=STONE
                elif (dx-int(r*0.32))**2+(dy-int(r*0.15))**2 < (r*0.17)**2: c=LIGHTSTONE
                if ((x*13+y*7)%97)<3: c=eval_ramp('neutral',0.86)
                put(x,y,c)
        # ember glow on the fracture rims
        for i in range(64):
            ang=rnd.random()*math.tau; rad=r*(0.15+0.85*rnd.random())
            put(int(round(cx+math.cos(ang)*rad)),int(round(cy+math.sin(ang)*rad)),BRIGHTRED if i%3==0 else (AMBER if i%3==1 else GOLD))
        # ejected moon shards and burning debris
        for i in range(20):
            ang=rnd.random()*math.tau; rad=r*(1.12+0.55*rnd.random())
            sx=int(round(cx+math.cos(ang)*rad)); sy=int(round(cy+math.sin(ang)*rad))
            sz=max(1,int(r*(0.06+0.11*rnd.random())))
            for yy in range(sy-sz,sy+sz+1):
                for xx in range(sx-sz,sx+sz+1):
                    if abs(xx-sx)+abs(yy-sy)<=sz:
                        put(xx,yy,CREAM if (xx+yy)%3 else STONE)
            put(sx+sz+1,sy,INK)
        for i in range(30):
            ang=rnd.random()*math.tau; rad=r*(1.0+0.95*rnd.random())
            put(int(round(cx+math.cos(ang)*rad)),int(round(cy+math.sin(ang)*rad)),GOLD if i%2 else AMBER)
        return img

    if n.startswith('SW1') or n.startswith('SW2'):
        lit=n.startswith('SW2')
        rect(0,0,w-1,h-1,CHAR)
        for y in range(h):
            for x in range(w):
                edge=(x<2 or x>=w-2 or y<2 or y>=h-2)
                if edge: put(x,y,LIGHTSTONE if (x+y)%3 else STONE)
        rect(5,5,w-6,h-6,DARK if not lit else AMBER)
        rect(8,8,w-9,h-9,INK if not lit else DARK)
        cx=w//2; cy=h//2; r=max(5,min(w,h)//4)
        for y in range(h):
            for x in range(w):
                d=((x-cx)**2+(y-cy)**2)**0.5
                if abs(d-r)<1.4: put(x,y,RED if not lit else GOLD)
                elif d<r*0.42: put(x,y,CREAM if lit else STONE)
                elif d<r*0.70 and abs(d-r*0.70)<1.3: put(x,y,AMBER if lit else CHAR)
        for x in range(4,w-4):
            put(x,4,CREAM if lit else LIGHTSTONE)
            put(x,h-5,INK)
        for k in range(4):
            put(5+k,5+k,RED if not lit else GOLD)
            put(w-6-k,5+k,RED if not lit else GOLD)
        return img

    if ('DOOR' in n or n.startswith('EXIT') or n.startswith('BIGDOOR')):
        keycol=BLUE if 'BLU' in n else (GOLD if 'YEL' in n else (RED if 'RED' in n or n.startswith('EXIT') else AMBER))
        if 'TRAK' in n:
            for y in range(h):
                for x in range(w):
                    c=DARK if (x//6)%2 else CHAR
                    put(x,y,c)
                put(2,y,STEEL); put(3,y,LIGHTSTONE if y%8<4 else DARK); put(w-3,y,INK); put(w-4,y,DARK)
            return img
        for y in range(h):
            for x in range(w):
                edge=(x<3 or x>=w-3 or y<3 or y>=h-3)
                c = LIGHTSTONE if edge and (x<3 or y<3) else (INK if edge else (DARK if (x//8+y//16)%2 else CHAR))
                put(x,y,c)
        for y in range(h):
            put(w//2-2,y,LIGHTSTONE); put(w//2-1,y,INK); put(w//2,y,DARK); put(w//2+1,y,INK)
        for y in range(8,h-8):
            if y%16<3:
                for x in range(8,w//2-6):
                    if ((x+y)//4)%2==0: put(x,y,keycol); put(x,y+1,DARK)
                for x in range(w//2+6,w-8):
                    if ((x+y)//4)%2==0: put(x,y,DARK); put(x,y+1,keycol)
        cx=w//2; cy=h//2
        rect(cx-6,cy-7,cx+6,cy+7,INK)
        rect(cx-4,cy-5,cx+4,cy+5,keycol)
        rect(cx-1,cy-3,cx+1,cy+3,CREAM)
        if n.startswith('EXIT'):
            for k in range(10):
                put(cx-7+k,cy-12+k,AMBER); put(cx+7-k,cy-12+k,AMBER)
        return img

    if any(k in n for k in ('LITE','COMP','TERM','SPAN','WERF','VENT')):
        rect(0,0,w-1,h-1,CHAR)
        if any(k in n for k in ('VENT','SPAN','WERF')):
            for y in range(h):
                for x in range(w):
                    c=DARK if (y%8<5) else INK
                    if x<3 or x>=w-3 or y<3 or y>=h-3: c=STEEL if y<3 else DARK
                    put(x,y,c)
            for x in range(6,w-6,12):
                rect(x,2,x+1,h-3,STONE)
            return img
        for y in range(4,h-4):
            for x in range(4,w-4): put(x,y,INK if (x+y)%2 else CHAR)
        lit = 'LITE' in n or 'LIT' in n
        step=max(8,w//4)
        for gi,gx in enumerate(range(step//2,w-2,step)):
            col=(CREAM if lit else AMBER) if gi%2==0 else (PALE if lit else GOLD)
            rect(gx,5,gx+1,h-8,col)
            rect(gx+2,6,gx+2,h-9,STEEL)
        for i in range(max(5,w//12)):
            x=6+(i*7)%max(1,w-12); y=6+(i*5)%max(1,h-12)
            put(x,y,BRIGHTRED if i%3==0 else (GOLD if i%3==1 else PALE))
        return img

    if any(k in n for k in ('GRASS','MOSS','VINE','LEAF','IVY','FOREST')):
        base=eval_ramp('neutral',0.38)
        for y in range(h):
            v=y/max(1,h-1)
            c=eval_ramp('olive',0.28+0.15*v)
            for x in range(w): put(x,y,c)
        for i in range(max(6,w//4)):
            x0=(i*17+3)%w
            for y in range(h):
                xx=int(x0+3*math.sin(y*0.19+i*1.7))
                if y%3:
                    put(xx,y,MOSS if (y//8+i)%2 else eval_ramp('moss',0.55))
                    if y%7==0: put((xx+1)%w,y,eval_ramp('moss',0.8))
        for i in range(max(8,w//3)):
            x=rnd.randrange(w); y=rnd.randrange(h)
            col=CREAM if rnd.random()<.7 else (RED if rnd.random()<.7 else GOLD)
            put(x,y,col); put((x+1)%w,y,col)
            if i%3==0: put(x,(y+1)%h,col)
        for x in range(w):
            if (x//8)%3==0: put(x,h-1,INK)
        return img

    if any(k in n for k in ('BRICK','BROWN','SHAWN','ZIMMER')):
        base=OLIVE if 'OLIVE' in n else (STONE if 'BROWN' in n or 'ZIMMER' in n else DEEP)
        mortar=eval_ramp('neutral',0.25)
        for y in range(h):
            row=y//12; off=(row%2)*16
            for x in range(w):
                bx=(x+off)//32; by=y%12; lx=(x+off)%32
                seam = by==0 or lx==0 or (by==11 and lx<31)
                if seam: c=mortar
                else:
                    t=nrand(n,bx,row,1)
                    c=base if t<.62 else (LIGHTSTONE if t<.8 else DARK)
                    if by==1 or lx==1: c=eval_ramp('neutral',0.55)
                    if by>=10: c=DARK
                put(x,y,c)
        for i in range(max(4,w//8)):
            x=rnd.randrange(w); y=rnd.randrange(h)
            put(x,y,INK); put((x+1)%w,y,DARK)
        return img

    if 'WOOD' in n:
        for y in range(h):
            for x in range(w):
                g=(nrand(n,x//2,y,2)-.5)*0.12
                t=0.44+g
                if y%10==0: c=INK
                else: c=eval_ramp('amber',max(0.15,min(0.72,t)))
                put(x,y,c)
        for x in range(8,w,20):
            for y in range(h): put(x,y,DARK); put(x+1,y,eval_ramp('amber',0.62))
        return img

    if any(k in n for k in ('PIPE','SUPP','STEP','PLAT','TRIM','SECT')):
        steel=any(k in n for k in ('PIPE','SUPP'))
        if steel:
            for y in range(h):
                for x in range(w):
                    c=STEEL if (x//16)%2==0 else DARK
                    if x%16==0: c=LIGHTSTONE
                    elif x%16==1: c=PALE
                    elif x%16==15: c=INK
                    put(x,y,c)
            for y in range(0,h,max(12,h//3)):
                rect(0,y,w-1,y+1,INK); rect(2,y+2,w-3,y+2,STEEL)
                for x in range(4,w,16):
                    rect(x,y-2,x+1,y+3,LIGHTSTONE); put(x,y-2,RED if 'PIPE' in n else GOLD)
            return img
        for y in range(h):
            for x in range(w):
                band=(y//8)%2
                c=CHAR if band else DARK
                if y%8==0: c=STONE
                elif y%8==1: c=LIGHTSTONE
                put(x,y,c)
            if y in (5,h-5):
                for x in range(w): img[y*w+x]=P(INK)
        for x in (6,w-7):
            for y in range(4,h-4,8): put(x,y,AMBER if y%16<8 else BRIGHTRED)
        return img

    if any(k in n for k in ('METAL','MECH','TEK','RUST','PLAT','CRAT')):
        base=STEEL if 'METAL' in n else (DEEP if 'RUST' in n else CHAR)
        for y in range(h):
            for x in range(w):
                edge=(x%32<2 or y%32<2)
                c=INK if edge else base
                if x%32==2: c=LIGHTSTONE
                if y%32==2: c=STONE
                if not edge and (x%32==16 or y%32==16): c=DARK
                put(x,y,c)
        for gy in range(8,h,32):
            for gx in range(8,w,32):
                put(gx,gy,CREAM); put(gx+1,gy,STONE); put(gx,gy+1,STONE)
        if 'RUST' in n:
            for i in range(max(4,w//5)):
                x0=rnd.randrange(w); y0=rnd.randrange(8,h-8)
                for yy in range(y0,min(h,y0+rnd.randrange(10,34))):
                    if yy%2==0: put(x0,yy,AMBER if (yy//3)%2 else eval_ramp('amber',0.42))
                    if i%2==0: put((x0+1)%w,yy,DARK)
        else:
            if hash_name(name)%3==0:
                rect(4,4,w-5,4,CREAM); rect(4,h-5,w-5,h-5,INK)
            if hash_name(name)%4==0:
                y=h-10
                for x in range(4,w-4):
                    if ((x+y)//5)%2==0: put(x,y,AMBER); put(x,y+1,INK)
            for i in range(6):
                x=rnd.randrange(6,w-6); y=rnd.randrange(6,h-6)
                put(x,y,RED if i%2==0 else GOLD)
        if 'CRAT' in n:
            for y in range(h):
                for x in range(w):
                    if x<4 or x>=w-4 or y<4 or y>=h-4: put(x,y,(DEEP if (x+y)%2 else CHAR))
                    elif x%16==0 or y%16==0: put(x,y,INK)
            for y in range(4,h-4):
                put(4,y,LIGHTSTONE); put(w-5,y,INK)
            return img
        return img

    # concrete, panels, tiles and default architectural walls
    if 'TILE' in n:
        tw=max(16,w//4); th=max(16,h//4)
        for y in range(h):
            for x in range(w):
                lx=x%tw; ly=y%th
                if lx==0 or ly==0: c=eval_ramp('neutral',0.33)
                elif lx==1 or ly==1: c=eval_ramp('neutral',0.75)
                else:
                    t=0.58+0.10*((x//tw+y//th)%2)+ (nrand(n,x//2,y//2,3)-.5)*0.04
                    c=eval_ramp('neutral',t)
                put(x,y,c)
        for x in range(4,w-4):
            if x%24<16: put(x,3,RED)
            else: put(x,3,AMBER)
        return img

    if any(k in n for k in ('PANL','PANEL','CONC','CEMENT','BASE','A-CONCTE','CONCTE','AQSECT')):
        base_t=0.55 if 'CONC' in n or 'CONCTE' in n else 0.62
        for y in range(h):
            for x in range(w):
                edge=(x<3 or x>=w-3 or y<3 or y>=h-3)
                inner=(x%32==0 or y%32==0)
                if edge: c=eval_ramp('neutral',0.30)
                elif inner: c=eval_ramp('neutral',0.42)
                else:
                    g=(nrand(n,x//3,y//3,4)-.5)*0.05
                    c=eval_ramp('neutral',base_t+g)
                    if x%32==1 or y%32==1: c=eval_ramp('neutral',0.78)
                put(x,y,c)
        for gy in range(16,h,32):
            for gx in range(16,w,32):
                put(gx,gy,INK); put(gx+1,gy,STONE)
        if 'PANL' in n or 'PANEL' in n or 'SECT' in n:
            rect(5,5,w-6,5,CREAM if 'CONC' not in n else STONE)
            rect(5,h-6,w-6,h-6,INK)
            for x in range(8,w-8):
                if (x//5)%2==0: put(x,h-9,RED if hash_name(name)%2 else AMBER)
        else:
            for i in range(max(5,w//4)):
                x=rnd.randrange(4,w-4); y=rnd.randrange(4,h-4)
                put(x,y,STONE); put((x+1)%w,y+1,DARK)
        return img

    # default stone / ash / rock
    for y in range(h):
        for x in range(w):
            bx=x//32; by=y//24; lx=x%32; ly=y%24
            if lx==0 or ly==0: c=INK if (bx+by)%2 else DARK
            elif lx==1 or ly==1: c=STONE
            else:
                t=0.46+(nrand(n,bx,by,5)-.5)*0.16 + (nrand(n,x//2,y//2,6)-.5)*0.05
                c=eval_ramp('neutral',max(0.20,min(0.78,t)))
            put(x,y,c)
    for i in range(max(3,w//8)):
        x=rnd.randrange(w); y=rnd.randrange(h)
        line(x,y,min(w-1,x+8),min(h-1,y+5),INK)
    return img

# generic patch
gen_patch=make_wall('LZGEN',64,64)
gen_patch_bytes=encode_patch(gen_patch,64,64)
custom_patch_names={}
custom_patch_dims={}
custom_patch_sets={}
new_patches=[]
for idx,t in enumerate(all_tex):
    name,w,h,_=t
    if name in custom_tex:
        pw,ph=max(8,w),max(8,h)
        if name.startswith('SKY'):
            pw=1024
            img=make_wall(name,pw,ph)
            pane_w=256
            pane_list=[]
            for pi_idx,px in enumerate(range(0,pw,pane_w)):
                pname=f'LS{idx:04d}{pi_idx}'
                sub=[img[y*pw+x] for y in range(ph) for x in range(px,px+pane_w)]
                new_patches.append((pname, encode_patch(sub,pane_w,ph)))
                pane_list.append((pname,px))
            custom_patch_sets[name]=pane_list
            custom_patch_dims[name]=(pw,ph)
        else:
            pname=f'LZ{idx:05d}'
            custom_patch_names[name]=pname
            img=make_wall(name,pw,ph)
            new_patches.append((pname, encode_patch(img,pw,ph)))
            custom_patch_dims[name]=(pw,ph)

# rewrite PNAMES/TEXTURE1
pnames_new=['LZGEN']+[p for p,_ in new_patches]
pnames_blob=struct.pack('<I',len(pnames_new))+b''.join(n.encode('latin1')[:8].ljust(8,b'\0') for n in pnames_new)
pindex={n:i for i,n in enumerate(pnames_new)}
tex_defs=bytearray(); tex_offsets=[]
tex_base=4+4*len(all_tex)
for t in all_tex:
    name,w,h,_=t
    tex_offsets.append(tex_base+len(tex_defs))
    if name in custom_patch_sets:
        tw,th=custom_patch_dims[name]; patches=custom_patch_sets[name]
    elif name in custom_patch_names:
        pn=custom_patch_names[name]; pi=pindex[pn]; tw,th=custom_patch_dims[name]; patches=[(pn,0)]
    else:
        pi=0; tw,th=64,64; patches=[('LZGEN',0)]
    # maptexture: name8, masked i32, width i16, height i16, coldir i32, patchcount i16, patches(10 each)
    entry=bytearray(name.encode('latin1')[:8].ljust(8,b'\0'))
    entry += struct.pack('<ihhih',0,tw,th,0,len(patches))
    for pn,ox in patches:
        entry += struct.pack('<hhHHH',ox,0,pindex[pn],0,0)
    tex_defs += entry
tex_blob=struct.pack('<I',len(all_tex))+b''.join(struct.pack('<I',o) for o in tex_offsets)+bytes(tex_defs)

# ---------- flats ----------
def make_flat(name):
    w=h=64; img=[0]*(w*h); n=name.upper(); rnd=random.Random(hash_name(name))
    def put(x,y,c):
        if 0<=x<w and 0<=y<h: img[(y%h)*w+(x%w)]=P(c)
    if n.startswith('F_SKY') or n.startswith('SKY'):
        for y in range(h):
            c=eval_ramp('steel',0.12+0.26*(y/(h-1)))
            for x in range(w): img[y*w+x]=P(c)
        return img
    if any(k in n for k in ('WATER','NUKAGE','SLIME','LAVA','BLOOD')):
        for y in range(h):
            for x in range(w):
                wave=math.sin(x*0.25+y*0.11)*0.15+math.sin(x*0.08-y*0.31)*0.15
                t=0.5+0.5*math.sin(x*0.32+y*0.21+wave*3.0)
                if 'BLOOD' in n: c=RED if t>.57 else eval_ramp('crimson',0.25+0.3*t)
                elif 'NUKAGE' in n or 'SLIME' in n: c=MOSS if t>.58 else eval_ramp('olive',0.34+0.34*t)
                elif 'LAVA' in n: c=GOLD if t>.62 else eval_ramp('amber',0.35+0.28*t)
                else:
                    ripple=0.04*math.sin(x*0.55-y*0.35+wave*2.0)
                    c=eval_ramp('steel',max(0.16,min(0.82,0.30+0.34*t+ripple)))
                    if t>0.91: c=eval_ramp('steel',0.78)
                put(x,y,c)
        for _ in range(16):
            x=rnd.randrange(w); y=rnd.randrange(h)
            col=eval_ramp('steel',0.85) if 'NUKAGE' not in n else MOSS
            put(x,y,col)
        return img
    if any(k in n for k in ('GRASS','MOSS','DIRT')):
        for y in range(h):
            for x in range(w):
                t=0.46+(nrand(n,x//2,y//2,11)-.5)*0.18
                put(x,y,eval_ramp('moss' if 'GRASS' in n else 'olive',t))
        for _ in range(90):
            x=rnd.randrange(w); y=rnd.randrange(h)
            hgt=rnd.randint(2,5)
            for k in range(hgt): put(x,(y+k)%h,eval_ramp('moss',0.65))
        if 'GRASS' in n:
            for _ in range(26):
                x=rnd.randrange(w); y=rnd.randrange(h)
                c=CREAM if rnd.random()<.68 else (RED if rnd.random()<.7 else GOLD)
                put(x,y,c); put((x+1)%w,y,c); put(x,(y+1)%h,c)
            for _ in range(5):
                cx0=rnd.randrange(w); cy0=rnd.randrange(h)
                for k in range(3):
                    put((cx0+k)%w,(cy0+k//2)%h,eval_ramp('moss',0.78))
                    put((cx0+k)%w,(cy0-k//2)%h,eval_ramp('moss',0.58))
        return img
    if any(k in n for k in ('ROCK','RROCK','GRAVEL','MUD','ASH')):
        for y in range(h):
            for x in range(w):
                t=0.38+(nrand(n,x//3,y//3,12)-.5)*0.22
                put(x,y,eval_ramp('neutral',t))
        for _ in range(7):
            cx=rnd.randrange(w); cy=rnd.randrange(h); rx=rnd.randint(4,9); ry=rnd.randint(3,7)
            for y in range(cy-ry,cy+ry+1):
                for x in range(cx-rx,cx+rx+1):
                    dx=(x-cx)/rx; dy=(y-cy)/ry
                    if dx*dx+dy*dy<=1:
                        col=eval_ramp('neutral',0.62 if dy<-.15 and dx<.2 else 0.38)
                        put(x,y,col)
            for x in range(cx-rx,cx+rx):
                if ((x+x)//2)%3==0: put(x,cy+ry,DARK)
        return img
    if 'CRAT' in n:
        for y in range(h):
            for x in range(w):
                if x<3 or x>=w-3 or y<3 or y>=h-3: put(x,y,(DEEP if (x+y)%2 else CHAR))
                elif x%16==0 or y%16==0: put(x,y,INK)
                else: put(x,y,eval_ramp('amber',0.30+0.08*((x//16+y//16)%2)))
        for x in range(6,w-6,8): put(x,6,CREAM); put(x,h-7,AMBER)
        return img
    if any(k in n for k in ('LITE','TLITE','CEIL')):
        for y in range(h):
            for x in range(w):
                edge=(x%32<2 or y%32<2)
                c=INK if edge else (DARK if (x//8+y//8)%2 else CHAR)
                if abs(x-32)<8 and abs(y-32)<8: c=CREAM if abs(x-32)<3 and abs(y-32)<3 else (AMBER if 'TLITE' in n else STEEL)
                put(x,y,c)
        return img
    if any(k in n for k in ('METAL','MFLR','PLAT','STEP','FLOOR')):
        for y in range(h):
            for x in range(w):
                edge=(x%16==0 or y%16==0)
                c=INK if edge else (STEEL if (x//16+y//16)%2==0 else DARK)
                if not edge and (x%16==1 or y%16==1): c=LIGHTSTONE
                if not edge and (x%16==15 or y%16==15): c=INK
                put(x,y,c)
        for gy in range(4,h,16):
            for gx in range(4,w,16): put(gx,gy,CREAM); put(gx+1,gy,STONE)
        return img
    if n in ('FLAT1','FLAT5_4'):
        for y in range(h):
            for x in range(w):
                lx=x%16; ly=y%16
                if lx==0 or ly==0: c=eval_ramp('neutral',0.34)
                elif lx==1 or ly==1: c=eval_ramp('neutral',0.82)
                else:
                    c=eval_ramp('neutral',0.74+(0.055 if ((x//16+y//16)%2) else 0)+(nrand(n,x//2,y//2,21)-.5)*0.035)
                    if (lx==7 and ly in (7,8)) or (ly==7 and lx==8): c=eval_ramp('moss',0.55)
                put(x,y,c)
        for _ in range(2):
            x=rnd.randrange(w); y=rnd.randrange(h)
            put(x,y,CREAM if rnd.random()<.5 else GOLD)
        return img
    if n in ('FLAT4','FLAT20'):
        for y in range(h):
            for x in range(w):
                bx=x%32; by=y%32
                if bx<2 or by<2 or bx>=30 or by>=30: c=eval_ramp('neutral',0.52)
                else:
                    c=eval_ramp('neutral',0.78+(0.06 if ((x//32+y//32)%2) else 0)+(nrand(n,x//3,y//3,22)-.5)*0.03)
                    if abs(bx-16)+abs(by-16)<=1: c=GOLD
                    elif abs(bx-16)+abs(by-16)==2: c=BRIGHTRED
                    elif abs(bx-16)<=1 and by>4 and by<28: c=eval_ramp('neutral',0.84)
                    elif abs(by-16)<=1 and bx>4 and bx<28: c=eval_ramp('neutral',0.84)
                if bx in (0,31) and by in (0,31): c=eval_ramp('moss',0.62)
                put(x,y,c)
        for _ in range(8):
            x=rnd.randrange(w); y=rnd.randrange(h)
            if (x%32 in (0,1,30,31)) or (y%32 in (0,1,30,31)): put(x,y,eval_ramp('moss',0.66))
        return img
    # concrete / ceramic / AQ floor palette
    style=hash_name(name)%4
    if style==0:
        for y in range(h):
            for x in range(w):
                lx=x%16; ly=y%16
                if lx==0 or ly==0: c=eval_ramp('neutral',0.34)
                elif lx==1 or ly==1: c=eval_ramp('neutral',0.78)
                else: c=eval_ramp('neutral',0.58+0.06*((x//16+y//16)%2)+(nrand(n,x//2,y//2,13)-.5)*0.04)
                put(x,y,c)
        for x in range(4,w-4,8): put(x,3,AMBER if (x//8)%2 else RED)
    elif style==1:
        for y in range(h):
            for x in range(w):
                t=0.48+(nrand(n,x//3,y//3,14)-.5)*0.10
                c=eval_ramp('neutral',t+0.08)
                if (x-y)%32==0 or (x+y)%32==0: c=eval_ramp('neutral',0.42)
                put(x,y,c)
        put(32,32,STEEL); put(31,32,STEEL); put(33,32,STEEL); put(32,31,STEEL); put(32,33,STEEL)
    elif style==2:
        for y in range(h):
            for x in range(w):
                edge=(x%32 in (0,31) or y%32 in (0,31))
                c=INK if edge else (DARK if (x//8+y//8)%2 else DEEP)
                if x%32==1 or y%32==1: c=LIGHTSTONE
                put(x,y,c)
        for gy in range(8,h,32):
            for gx in range(8,w,32): put(gx,gy,LIGHTSTONE); put(gx+1,gy,STONE)
    else:
        for y in range(h):
            for x in range(w):
                edge=(x%32==0 or y%32==0)
                if edge: c=eval_ramp('neutral',0.34)
                else:
                    t=0.52+(nrand(n,x//3,y//3,15)-.5)*0.12
                    c=eval_ramp('moss' if (x//32+y//32)%2 else 'olive',t)
                put(x,y,c)
        for _ in range(18):
            x=rnd.randrange(w); y=rnd.randrange(h)
            put(x,y,(112,136,88)); put((x+1)%w,y,(92,112,74))
        for _ in range(9):
            x=rnd.randrange(w); y=rnd.randrange(h)
            col=CREAM if rnd.random()<.7 else RED
            put(x,y,col); put((x+1)%w,y,col)
    return img

# ---------- HUD ----------
# simple 5x7 pixel font for labels
FONT={
'A':['01110','10001','10001','11111','10001','10001','10001'],
'B':['11110','10001','10001','11110','10001','10001','11110'],
'C':['01111','10000','10000','10000','10000','10000','01111'],
'D':['11110','10001','10001','10001','10001','10001','11110'],
'E':['11111','10000','10000','11110','10000','10000','11111'],
'F':['11111','10000','10000','11110','10000','10000','10000'],
'G':['01111','10000','10000','10011','10001','10001','01111'],
'H':['10001','10001','10001','11111','10001','10001','10001'],
'I':['11111','00100','00100','00100','00100','00100','11111'],
'J':['00111','00010','00010','00010','00010','10010','01100'],
'K':['10001','10010','10100','11000','10100','10010','10001'],
'L':['10000','10000','10000','10000','10000','10000','11111'],
'M':['10001','11011','10101','10101','10001','10001','10001'],
'N':['10001','11001','10101','10011','10001','10001','10001'],
'O':['01110','10001','10001','10001','10001','10001','01110'],
'P':['11110','10001','10001','11110','10000','10000','10000'],
'Q':['01110','10001','10001','10001','10101','10010','01101'],
'R':['11110','10001','10001','11110','10100','10010','10001'],
'S':['01111','10000','10000','01110','00001','00001','11110'],
'T':['11111','00100','00100','00100','00100','00100','00100'],
'U':['10001','10001','10001','10001','10001','10001','01110'],
'V':['10001','10001','10001','10001','10001','01010','00100'],
'W':['10001','10001','10001','10101','10101','10101','01010'],
'X':['10001','10001','01010','00100','01010','10001','10001'],
'Y':['10001','10001','01010','00100','00100','00100','00100'],
'Z':['11111','00001','00010','00100','01000','10000','11111'],
'0':['01110','10001','10011','10101','11001','10001','01110'],
'1':['00100','01100','00100','00100','00100','00100','01110'],
'2':['01110','10001','00001','00010','00100','01000','11111'],
'3':['11110','00001','00001','01110','00001','00001','11110'],
'4':['00010','00110','01010','10010','11111','00010','00010'],
'5':['11111','10000','11110','00001','00001','10001','01110'],
'6':['01110','10000','10000','11110','10001','10001','01110'],
'7':['11111','00001','00010','00100','01000','01000','01000'],
'8':['01110','10001','10001','01110','10001','10001','01110'],
'9':['01110','10001','10001','01111','00001','00001','01110'],
'%':['11001','11010','00010','00100','01000','01011','10011'],
'/':['00001','00010','00010','00100','01000','01000','10000'],
'-':['00000','00000','00000','11111','00000','00000','00000'],
'.':['00000','00000','00000','00000','00000','00000','00100'],
':':['00000','00100','00100','00000','00100','00100','00000'],
'!':['00100','00100','00100','00100','00100','00000','00100'],
' ':['00000']*7,
}
FONT.update({
'?':['01110','10001','00001','00010','00100','00000','00100'],
'(':['00010','00100','01000','01000','01000','00100','00010'],
')':['01000','00100','00010','00010','00010','00100','01000'],
'[':['01110','01000','01000','01000','01000','01000','01110'],
']':['01110','00010','00010','00010','00010','00010','01110'],
'_':['00000','00000','00000','00000','00000','00000','11111'],
'+':['00000','00100','00100','11111','00100','00100','00000'],
'=':['00000','00000','11111','00000','11111','00000','00000'],
"'":['00100','00100','00000','00000','00000','00000','00000'],
',':['00000','00000','00000','00000','00100','00100','01000'],
'*':['00000','10101','01110','11111','01110','10101','00000'],
'<':['00010','00100','01000','10000','01000','00100','00010'],
'>':['01000','00100','00010','00001','00010','00100','01000'],
'#':['01010','01010','11111','01010','11111','01010','01010'],
})

FONT3={
'A':['010','101','111','101','101'],'B':['110','101','110','101','110'],'C':['011','100','100','100','011'],
'D':['110','101','101','101','110'],'E':['111','100','110','100','111'],'F':['111','100','110','100','100'],
'G':['011','100','101','101','011'],'H':['101','101','111','101','101'],'I':['111','010','010','010','111'],
'J':['001','001','001','101','010'],'K':['101','101','110','101','101'],'L':['100','100','100','100','111'],
'M':['101','111','111','101','101'],'N':['101','111','111','101','101'],'O':['010','101','101','101','010'],
'P':['110','101','110','100','100'],'Q':['010','101','101','111','011'],'R':['110','101','110','101','101'],
'S':['011','100','010','001','110'],'T':['111','010','010','010','010'],'U':['101','101','101','101','111'],
'V':['101','101','101','101','010'],'W':['101','101','111','111','101'],'X':['101','101','010','101','101'],
'Y':['101','101','010','010','010'],'Z':['111','001','010','100','111'],
'0':['111','101','101','101','111'],'1':['010','110','010','010','111'],'2':['111','001','111','100','111'],
'3':['111','001','111','001','111'],'4':['101','101','111','001','001'],'5':['111','100','111','001','111'],
'6':['111','100','111','101','111'],'7':['111','001','010','010','010'],'8':['111','101','111','101','111'],
'9':['111','101','111','001','111'],
'?':['110','001','010','000','010'],'!':['010','010','010','000','010'],',':['000','000','000','010','100'],
'.':['000','000','000','000','010'],'/':['001','001','010','100','100'],'-':['000','000','111','000','000'],
':':['000','010','000','000','010'],"'":['010','010','000','000','000'],'(':['001','010','010','010','001'],
')':['100','010','010','010','100'],'[':['011','010','010','010','011'],']':['110','010','010','010','110'],
'_':['000','000','000','000','111'],'%':['101','001','010','100','101'],'+':['000','010','111','010','000'],
'=':['000','111','000','111','000'],'<':['001','010','100','010','001'],'>':['100','010','001','010','100'],
'#':['101','111','101','111','101'],'*':['000','101','010','101','000'],' ':['000']*5,
'"':['101','101','000','000','000'],'$':['010','111','110','111','010'],'&':['010','101','010','101','011'],';':['000','010','000','010','100'],'@':['010','101','111','100','011'],'\\':['100','100','010','001','001'],'^':['010','101','000','000','000'],'`':['100','010','000','000','000'],'|':['010','010','010','010','010'],'~':['000','101','111','010','000'],
}

def draw_text_f(img,w,h,x0,y0,text,color,font=None,scale=1,spacing=1):
    if font is None: font=FONT3
    x=x0
    for ch in text.upper():
        g=font.get(ch,font.get(' ',['000']*5))
        for ry,row in enumerate(g):
            for rx,bit in enumerate(row):
                if bit=='1':
                    for sy in range(scale):
                        for sx in range(scale):
                            xx=x+rx*scale+sx; yy=y0+ry*scale+sy
                            if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=P(color)
        x += (len(g[0])+spacing)*scale
    return x

def text_f_width(text,scale=1,spacing=1,font=None):
    if font is None: font=FONT3
    return max(0,sum(len(font.get(ch,font.get(' ',['000']*5))[0])+spacing for ch in text.upper())*scale-scale)

def draw_outlined_text(img,w,h,x0,y0,text,color,font=None,scale=1,thick=1,shadow=INK):
    if font is None: font=FONT3
    for dy in range(-thick,thick+1):
        for dx in range(-thick,thick+1):
            if dx==0 and dy==0: continue
            draw_text_f(img,w,h,x0+dx,y0+dy,text,shadow,font,scale)
    return draw_text_f(img,w,h,x0,y0,text,color,font,scale)

def draw_text(img,w,h,x0,y0,text,color,scale=1):
    x=x0
    for ch in text.upper():
        g=FONT.get(ch,FONT[' '])
        for ry,row in enumerate(g):
            for rx,bit in enumerate(row):
                if bit=='1':
                    for sy in range(scale):
                        for sx in range(scale):
                            xx=x+rx*scale+sx; yy=y0+ry*scale+sy
                            if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=P(color)
        x += (5 if ch==' ' else 6)*scale
    return img

def fill_rect(img,w,h,x0,y0,x1,y1,c):
    ci=P(c)
    x0=max(0,int(x0)); y0=max(0,int(y0)); x1=min(w-1,int(x1)); y1=min(h-1,int(y1))
    for y in range(y0,y1+1):
        base=y*w
        for x in range(x0,x1+1): img[base+x]=ci

def fill_ellipse(img,w,h,cx,cy,rx,ry,c):
    ci=P(c)
    if rx<=0 or ry<=0: return
    for y in range(max(0,int(cy-ry)),min(h-1,int(cy+ry))+1):
        dy=(y-cy)/ry
        for x in range(max(0,int(cx-rx)),min(w-1,int(cx+rx))+1):
            dx=(x-cx)/rx
            if dx*dx+dy*dy<=1.0: img[y*w+x]=ci

def draw_line(img,w,h,x0,y0,x1,y1,c,thick=1):
    thick=max(1,int(thick)); ci=P(c); x0=int(x0); y0=int(y0); x1=int(x1); y1=int(y1)
    dx=abs(x1-x0); dy=abs(y1-y0); sx=1 if x0<x1 else -1; sy=1 if y0<y1 else -1; err=dx-dy
    while True:
        for oy in range(-((thick-1)//2),thick//2+1):
            for ox in range(-((thick-1)//2),thick//2+1):
                xx=x0+ox; yy=y0+oy
                if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=ci
        if x0==x1 and y0==y1: break
        e2=2*err
        if e2>-dy: err-=dy; x0+=sx
        if e2<dx: err+=dx; y0+=sy

def draw_lzcc_logo(img,w,h,x0,y0,size,outline=True):
    if size<8: return
    x0=int(x0); y0=int(y0); s=int(size)
    def put(x,y,c):
        if 0<=x<w and 0<=y<h: img[y*w+x]=P(c)
    def inside_round(px,py,inset=0.0,rad=12.0):
        ax=3.0+inset; bx=61.0-inset; ay=3.0+inset; by=61.0-inset
        if px<ax or px>bx or py<ay or py>by: return False
        r=max(1.0,rad-inset)
        cx=min(max(px,ax+r),bx-r); cy=min(max(py,ay+r),by-r)
        return (px-cx)**2+(py-cy)**2 <= r*r
    red_pts=[(39,21),(48,21),(25,39),(48,39),(48,46),(16,46),(16,39)]
    def in_poly(px,py,pts):
        inside=False; j=len(pts)-1
        for i in range(len(pts)):
            xi,yi=pts[i]; xj,yj=pts[j]
            if ((yi>py)!=(yj>py)) and (px < (xj-xi)*(py-yi)/(yj-yi+1e-9)+xi):
                inside=not inside
            j=i
        return inside
    for sy in range(s):
        for sx in range(s):
            px=(sx+0.5)*64.0/s; py=(sy+0.5)*64.0/s
            if not inside_round(px,py,0.0,13.0): continue
            if not inside_round(px,py,2.2,11.5):
                c=CHAR if outline else CREAM
            else:
                c=CREAM
                if sx<s*0.22 or sy<s*0.18: c=LIGHT
                if px>52 or py>54: c=STONE
                if 16<=px<=48 and 14<=py<=21: c=INK if py<17 else CHAR
                if in_poly(px,py,red_pts):
                    c=RED
                    if (px>40 and py<30) or (py>42 and px<26): c=BRIGHTRED
            put(x0+sx,y0+sy,c)

def draw_android_head(img,w,h,x0,y0,bw,bh,hurt=False):
    if bw<8 or bh<8: return
    for y in range(bh):
        v=y/(bh-1)
        for x in range(bw):
            u=x/(bw-1)
            c=None
            # silver-white bob silhouette framing the head
            hair_outer=((u-0.5)/0.46)**2+((v-0.40)/0.44)**2<=1.0
            hair_bob=((u-0.5)/0.44)**2+((v-0.54)/0.38)**2<=1.0
            if (hair_outer or hair_bob) and v<0.88:
                c=LIGHT if (x//2+y//3)%4 else WHITE
                if u>0.82 or v<0.18: c=STONE if (x+y)%3 else LIGHT
            # side locks
            if .30<=v<=.86 and (abs(u-0.12)<.055 or abs(u-0.88)<.055):
                c=LIGHT if y%4 else WHITE
            # neck and high collar
            if v>=.78:
                if abs(u-0.5)<0.15:
                    c=CHAR if v<.92 else INK
                    if v>=.92 and abs(u-0.5)<.05: c=BRIGHTRED if not hurt else RED
                elif abs(u-0.5)>=0.15 and abs(u-0.5)<0.30 and v>=.86:
                    c=INK
            # face
            fd=((u-0.5)/0.31)**2+((v-0.54)/0.34)**2
            if fd<=1.0:
                c=CREAM
                if u>0.60: c=LIGHTSTONE
                if u<0.38: c=LIGHT
                if hurt: c=BRIGHTRED if u<0.52 else RED
                if .688<=v<=.715 and .435<=u<=.565: c=DARK
                if v>.78: c=DARK if not hurt else RED
            # fringe / bangs
            if .20<=v<=.39 and abs(u-0.5)<0.39:
                edge=(abs(u-0.5)>0.25) or (v<0.30) or ((int(u*18)+int(v*24))%7<2)
                if edge: c=LIGHT if (x//2+y)%4 else WHITE
            if .22<=v<=.50 and (abs(u-0.18)<.06 or abs(u-0.82)<.06):
                c=LIGHT if y%3 else WHITE
            # black blindfold / visor band
            if .445<=v<=.555 and .19<=u<=.81:
                c=INK if (y%6) else CHAR
                if hurt: c=RED if (y%5) else DARK
                elif .485<=v<=.505 and .28<=u<=.72 and (x+y)%7==0: c=PALE
                if abs(u-0.5)<.03 and v<.50: c=CHAR
            # hair highlights
            if .14<=v<=.22 and .28<=u<=.62 and (x+y)%5==0: c=WHITE
            if c is not None:
                xx=x0+x; yy=y0+y
                if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=P(c)

def draw_android_bust(img,w,h,x0,y0,bw,bh,hurt=False):
    if bw<8 or bh<8: return
    for y in range(bh):
        v=y/(bh-1)
        for x in range(bw):
            u=x/(bw-1)
            c=None
            # dark high-collar coat / shoulders
            if v>=0.60:
                half=0.16+0.55*((v-0.60)/0.40)
                if abs(u-0.5)<=half:
                    c=CHAR if abs(u-0.5)<half-0.07 else INK
                    if .70<=v<=.92 and abs(u-0.5)<.035: c=RED if hurt else BRIGHTRED
                    if .76<=v<=.80 and .14<=abs(u-0.5)<=.24: c=CREAM
                    if v>=0.94 and abs(u-0.5)>half-0.1: c=STONE
            # neck
            if .54<=v<.64 and abs(u-0.5)<.085: c=DARK
            # silver/white bob silhouette
            hair=((u-0.5)/0.33)**2+((v-0.36)/0.29)**2<=1.0
            if hair and (v<0.42 or abs(u-0.5)>0.24): c=(LIGHT if (x+y)%5 else WHITE)
            # pale face
            fd=((u-0.5)/0.22)**2+((v-0.48)/0.25)**2
            if fd<=1.0:
                c=CREAM
                if u>0.57: c=LIGHTSTONE
                if hurt: c=BRIGHTRED if u<0.55 else RED
                # mouth and chin shadow
                if .615<=v<=.63 and .45<=u<=.55: c=DARK
                if v>.69: c=DARK
            # hair fringe / side locks
            if hair and v<.40 and abs(u-0.5)>.16: c=LIGHT if (x//2+y)%4 else WHITE
            if .32<=v<=.63 and (abs(u-0.22)<.025 or abs(u-0.78)<.025): c=LIGHT if y%3 else STONE
            # black blindfold across eyes
            if .445<=v<=.535 and .24<=u<=.76:
                c=INK if (y%5) else CHAR
                if not hurt and .47<=v<=.49 and .30<=u<=.70 and (x+y)%6==0: c=PALE
            # small hair shine
            if .25<=v<=.31 and .38<=u<=.60 and (x+y)%7==0: c=WHITE
            if c is not None:
                xx=x0+x; yy=y0+y
                if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=P(c)

def make_stbar(w=320,h=32):
    PAPER=(216,209,189); PAPER2=(203,196,176); PAPER3=(231,224,204)
    img=[P(PAPER)]*(w*h)
    for y in range(h):
        for x in range(w):
            if y==5 or y==h-3: img[y*w+x]=P(PAPER2)
            elif y==4: img[y*w+x]=P(PAPER3)
            elif (x%32==0) and 6<=y<h-4: img[y*w+x]=P(PAPER2)
    for x in range(w):
        img[x]=P(INK); img[(h-1)*w+x]=P(INK); img[(h-2)*w+x]=P(DARK)
    for y in range(h):
        img[y*w]=P(INK); img[y*w+w-1]=P(INK)
    for k in range(2):
        for d in range(k+1):
            for x in range(0,3-k):
                img[d*w+x]=P(INK); img[(h-1-d)*w+x]=P(INK)
                img[d*w+w-1-x]=P(INK); img[(h-1-d)*w+w-1-x]=P(INK)
    for x in range(6,w-6):
        if x%48<30: img[3*w+x]=P(RED)
        elif x%48<38: img[3*w+x]=P(AMBER)
    for x in (47,103,142,178,236,249,295):
        for y in range(5,h-3):
            img[y*w+x]=P(INK)
            if x+1<w: img[y*w+x+1]=P(PAPER3)
    for x in range(143,178):
        img[5*w+x]=P(CREAM); img[(h-5)*w+x]=P(DARK)
        for y in range(6,h-5):
            img[y*w+143]=P(DARK); img[y*w+177]=P(DARK)
    for y0 in (2,12,22):
        for y in range(y0,y0+6):
            for x in range(238,248):
                img[y*w+x]=P(CHAR if (x+y)%2 else INK)
        img[y0*w+238]=P(PAPER3); img[(y0+5)*w+238]=P(PAPER3)
    draw_text(img,w,h,13,23,'AMMO',INK)
    draw_text(img,w,h,57,23,'HEALTH',INK)
    draw_text(img,w,h,194,23,'ARMOR',INK)
    for row,(c1,c2) in enumerate(((AMBER,GOLD),(RED,BRIGHTRED),(STEEL,PALE),(BLUE,PALE))):
        y=5+row*6
        for k in range(3):
            x=252+k*4
            fill_rect(img,w,h,x,y,x+1,y+3,c1)
            img[y*w+x]=P(c2)
            if row==3: fill_rect(img,w,h,x,y,x+1,y+3,BLUE); img[y*w+x]=P(PALE)
        if row==1:
            fill_rect(img,w,h,252,y,263,y+1,RED)
        elif row==2:
            fill_rect(img,w,h,254,y,255,y+3,STEEL)
            fill_rect(img,w,h,258,y,259,y+3,STEEL)
            fill_rect(img,w,h,262,y,263,y+3,STEEL)
        else:
            fill_rect(img,w,h,252,y,263,y,AMBER if row==0 else BLUE)
    return img

def make_arms_bg(w=38,h=32):
    img=[P(INK)]*(w*h)
    for y in range(h):
        for x in range(w):
            if x in (0,w-1) or y in (0,h-1): img[y*w+x]=P(DARK)
            elif (x+y)%3==0: img[y*w+x]=P(CHAR)
            else: img[y*w+x]=P(INK)
    for y in range(1,h-1):
        img[y*w+1]=P(STONE); img[y*w+w-2]=P(INK)
    for row in range(2):
        for col in range(3):
            x0=4+col*12; y0=2+row*10
            for y in range(y0,y0+8):
                for x in range(x0,x0+10):
                    edge=(x==x0 or x==x0+9 or y==y0 or y==y0+7)
                    img[y*w+x]=P(STONE if edge else DARK)
            img[(y0+1)*w+x0+1]=P(STEEL)
    draw_text_f(img,w,h,7,24,'BLADES',CREAM,scale=1)
    return img

def make_key_patch(olddata, idx):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    img=[-1]*(w*h)
    cols=[BLUE,GOLD,RED,BLUE,GOLD,RED]
    c1=cols[idx%6]; c2=WHITE if idx<3 else PALE
    for y in range(h):
        for x in range(w):
            if x==0 or y==0 or x==w-1 or y==h-1:
                img[y*w+x]=P(INK)
            else:
                img[y*w+x]=P(c1 if (x+y)%3 else c2)
    if idx<3:
        for x in range(w//2-1,w//2+1):
            img[(h//2)*w+x]=P(INK)
    else:
        for y in range(1,h-1):
            for x in range(1,w-1):
                if abs(x-w//2)+abs(y-h//2)<=min(w,h)//2:
                    img[y*w+x]=P(c1 if (x+y)%2 else c2)
    return encode_patch(img,w,h,left,top)

def make_minus_patch(olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    img=[-1]*(w*h)
    fill_rect(img,w,h,2,h//2-1,w-2,h//2+1,INK)
    fill_rect(img,w,h,2,h//2-2,w-2,h//2-2,CREAM)
    return encode_patch(img,w,h,left,top)

def draw_face_state(img,w,h,x0,y0,bw,bh,state='normal',pain=0,frame=0):
    if bw<8 or bh<8: return
    def ellp(u,v,cu,cv,ru,rv):
        return ((u-cu)/ru)**2+((v-cv)/rv)**2 <= 1.0
    dx=0.0; dy=0.0
    if state=='turn_left': dx=-0.07
    elif state=='turn_right': dx=0.07
    elif state=='ouch': dy=-0.05
    elif state in ('kill','dead'): dy=0.05; dx=0.05
    elif state=='normal':
        if frame==1: dy=-0.012
        elif frame==2: dx=0.012
    if pain>=2 and state in ('normal','turn_left','turn_right'):
        dy += 0.008*(pain-1)
    cx=0.5+dx; cy=0.52+dy
    dark=state in ('kill','dead')
    hair_col=STONE if dark else (LIGHT if state!='god' else WHITE)
    hair_hi=STONE if dark else WHITE
    face_col=eval_ramp('neutral',0.62) if dark else (LIGHT if state=='god' else CREAM)
    face_shade=STONE if dark else (CREAM if state=='god' else LIGHTSTONE)
    band_col=DARK if dark else INK
    coat_col=INK if dark else CHAR
    accent=GOLD if state=='god' else (RED if dark else BRIGHTRED)
    for y in range(bh):
        v=y/(bh-1)
        for x in range(bw):
            u=x/(bw-1)
            c=None
            # halo for god mode
            if state=='god' and ellp(u,v,cx,cy-0.04,0.46,0.46) and not ellp(u,v,cx,cy-0.04,0.38,0.38):
                c=GOLD if (x+y)%3 else AMBER
            # outer hair silhouette with dark outline
            hair_out=ellp(u,v,cx,cy-0.10,0.46,0.43) or (ellp(u,v,cx,cy+0.08,0.44,0.34) and v<0.84)
            if hair_out:
                inner=ellp(u,v,cx,cy-0.10,0.41,0.38) or (ellp(u,v,cx,cy+0.08,0.39,0.30) and v<0.82)
                c=hair_col if inner else INK
                if inner and ((u>cx+0.24 and v<0.45) or v>0.60): c=STONE if not dark else DARK
                if inner and (y%7==0 and u<cx-0.1): c=hair_hi
            # side locks framing face
            if 0.28<=v<=0.86 and (abs(u-(cx-0.37))<0.07 or abs(u-(cx+0.37))<0.07):
                c=hair_col if ((x+y)%5) else hair_hi
                if abs(u-(cx+0.37))<0.025: c=STONE if not dark else DARK
            # neck and coat/collar
            if v>=0.72 and abs(u-cx)<0.16:
                c=coat_col if v<0.86 else INK
            if v>=0.80:
                half=0.24+0.35*((v-0.80)/0.20)
                if abs(u-cx)<=half:
                    c=coat_col
                    edge=abs(u-cx)>=half-0.055
                    if edge: c=INK
                    if .86<=v<=.94 and abs(u-cx)<0.045: c=accent
                    if .82<=v<=.86 and .12<=abs(u-cx)<=0.18: c=CREAM if not dark else STONE
            # face outline and fill
            if ellp(u,v,cx,cy+0.035,0.32,0.35):
                if not ellp(u,v,cx,cy+0.035,0.285,0.315): c=INK
                else:
                    c=face_col
                    if u>cx+0.10: c=face_shade
                    if u<cx-0.12: c=LIGHT if not dark else face_col
                    if pain>=3 and state in ('normal','turn_left','turn_right'):
                        if u>cx+0.08 and v>cy-0.10: c=RED if not dark else DARK
                    if state in ('ouch','kill','dead') and u>cx+0.06: c=RED if state=='ouch' else DARK
            # fringe
            if cy-0.35<=v<=cy-0.11 and abs(u-cx)<0.32:
                edge=(abs(u-cx)>0.20) or ((int((u-cx)*22)+int(v*31))%8<3)
                if edge: c=hair_col if (x//2+y)%3 else hair_hi
                if abs(u-cx)<0.045: c=hair_hi
            # visor / blindfold
            band_y=cy-0.045
            if abs(v-band_y)<=0.082 and abs(u-cx)<=0.31:
                c=band_col
                if (y%7)==0: c=DARK if not dark else CHAR
                if abs(u-cx)<0.025: c=INK
                if abs(v-(band_y+0.052))<0.011: c=CHAR if not dark else INK
                if abs(v-(band_y-0.052))<0.011: c=CHAR if not dark else INK
            # mouth / expression
            my=cy+0.17
            if state=='evil':
                if abs(v-(my+0.02))<0.026 and cx-0.12<u<cx+0.13:
                    c=INK
                    if cx+0.05<u<cx+0.14 and v<my+0.02: c=CREAM
            elif state=='ouch':
                if ellp(u,v,cx,my+0.01,0.075,0.065): c=INK if not ellp(u,v,cx,my+0.01,0.045,0.04) else RED
            elif state in ('kill','dead'):
                if abs(v-my)<0.025 and ellp(u,v,cx,my,0.10,0.055): c=INK
            elif state=='god':
                if abs(v-my)<0.022 and cx-0.10<u<cx+0.11 and (abs(u-cx)<0.02 or u>cx+0.06): c=INK
            elif pain>=3:
                if ellp(u,v,cx,my+0.01,0.065,0.045): c=INK if not ellp(u,v,cx,my+0.015,0.035,0.02) else RED
            else:
                if abs(v-my)<0.02 and cx-0.07<u<cx+0.07: c=DARK
            # pain / damage marks
            if pain>=2 and state in ('normal','turn_left','turn_right') and u>cx+0.21 and 0.30<v<0.47 and (x+y)%4==0:
                c=BRIGHTRED if pain>=3 else PALE
            if state=='kill' and (abs((u-cx)*0.7+(v-cy))<0.025 and 0.16<v<0.65): c=BRIGHTRED
            if c is not None:
                xx=x0+x; yy=y0+y
                if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=P(c)

def make_face_patch(olddata, variant, name=''):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0 or w>160 or h>160:
        return encode_patch([-1]*(max(1,w)*max(1,h)),max(1,w),max(1,h))
    img=[-1]*(w*h)
    if name.startswith('STFB'):
        for y in range(h):
            for x in range(w):
                edge=(x in (0,w-1) or y in (0,h-1))
                seam=(x==3 or x==w-4 or y==3 or y==h-4)
                c=INK if edge else (STONE if seam else (CHAR if (x//2+y//3)%5 else DARK))
                if not edge and x in (6, w-7) and 4<y<h-4 and y%5<3: c=AMBER if (x<w//2) else RED
                if not edge and y==h-6 and w//4<x<w*3//4 and x%6<3: c=STONE
                img[y*w+x]=P(c)
        return encode_patch(img,w,h,left,top)
    if name.startswith('STFDEAD'):
        img=[-1]*(w*h)
        def fill_poly(pts,c,ol=None):
            px=[(float(x),float(y)) for x,y in pts]
            for yy in range(max(0,int(min(p[1] for p in px))),min(h-1,int(max(p[1] for p in px))+1)):
                for xx in range(max(0,int(min(p[0] for p in px))),min(w-1,int(max(p[0] for p in px))+1)):
                    inside=False; j=len(px)-1; fx=xx+0.5; fy=yy+0.5
                    for i in range(len(px)):
                        xi,yi=px[i]; xj,yj=px[j]
                        if ((yi>fy)!=(yj>fy)) and (fx < (xj-xi)*(fy-yi)/(yj-yi+1e-9)+xi): inside=not inside
                        j=i
                    if inside: img[yy*w+xx]=P(c)
            if ol is not None:
                for i in range(len(px)):
                    x0,y0=px[i]; x1,y1=px[(i+1)%len(px)]
                    draw_line(img,w,h,x0,y0,x1,y1,ol,1)
        cx=w//2
        a=min(10,w//2-2)
        b=max(4,a//2)
        side_h=min(11,h-2*b-2)
        total=2*b+side_h
        top_y=(h-total)//2
        cy0=top_y+b
        pn=(cx,top_y); pe=(cx+a,cy0); ps=(cx,cy0+b); pw=(cx-a,cy0)
        pe2=(cx+a,cy0+side_h); ps2=(cx,cy0+b+side_h); pw2=(cx-a,cy0+side_h)
        fill_poly([pn,pe,ps,pw],(72,67,58))
        fill_poly([pw,ps,ps2,pw2],(35,33,30))
        fill_poly([ps,pe,pe2,ps2],(17,16,15))
        # crisp isometric edges
        for a0,a1 in ((pn,pe),(pe,pe2),(pe2,ps2),(ps2,pw2),(pw2,pw),(pw,pn),(pw,ps),(ps,pe),(ps,ps2)):
            draw_line(img,w,h,a0[0],a0[1],a1[0],a1[1],INK,1)
        # subtle top-left highlight
        draw_line(img,w,h,pw[0]+1,pw[1]-1,pn[0],pn[1]+1,STONE,1)
        draw_line(img,w,h,pn[0]+1,pn[1]+1,pe[0]-1,pe[1]-1,STONE,1)
        # clean red status LED on the dark face
        lx=cx+5; ly=cy0+b//2+side_h//2
        for dy in (0,1):
            for dx in (0,1):
                if 0<=lx+dx<w and 0<=ly+dy<h: img[(ly+dy)*w+lx+dx]=P(BRIGHTRED if dx==0 and dy==0 else RED)
        return encode_patch(img,w,h,left,top)
    state='normal'; pain=0; frame=0
    try:
        if name.startswith('STFST'):
            state='normal'; pain=int(name[5]); frame=int(name[6])
        elif name.startswith('STFTL'):
            state='turn_left'; pain=int(name[5]); frame=int(name[6])
        elif name.startswith('STFTR'):
            state='turn_right'; pain=int(name[5]); frame=int(name[6])
        elif name.startswith('STFOUCH'):
            state='ouch'; pain=int(name[7]); frame=int(name[8]) if len(name)>8 and name[8].isdigit() else 0
        elif name.startswith('STFEVL'):
            state='evil'; pain=int(name[6]); frame=int(name[7]) if len(name)>7 and name[7].isdigit() else 0
        elif name.startswith('STFKILL'):
            state='kill'; pain=int(name[7]); frame=int(name[8]) if len(name)>8 and name[8].isdigit() else 0
        elif name.startswith('STFGOD'):
            state='god'
        elif name.startswith('STFDEAD'):
            state='dead'
        else:
            state='normal'; frame=variant%3; pain=0
    except Exception:
        pass
    if pain<0: pain=0
    if pain>4: pain=4
    no_box=max(0,min(w,h)//14)
    draw_face_state(img,w,h,no_box,no_box,max(1,w-no_box*2),max(1,h-no_box*2),state,pain,frame)
    return encode_patch(img,w,h,left,top)

FONT_SMALL={
'0':['111','101','101','101','111'],'1':['010','110','010','010','111'],'2':['111','001','111','100','111'],
'3':['111','001','111','001','111'],'4':['101','101','111','001','001'],'5':['111','100','111','001','111'],
'6':['111','100','111','101','111'],'7':['111','001','010','010','010'],'8':['111','101','111','101','111'],
'9':['111','101','111','001','111'],
}

def make_digit_patch(olddata, ch, color=INK):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    img=[-1]*(w*h)
    small=(w<=7 or h<=8)
    if small:
        g=FONT_SMALL.get(ch,FONT_SMALL['0'] if ch.isdigit() else ['000']*5)
        gw=3; gh=5; x0=max(0,(w-gw)//2); y0=max(0,(h-gh)//2)
        for ry,row in enumerate(g):
            for rx,bit in enumerate(row):
                if bit=='1':
                    x=x0+rx; y=y0+ry
                    if 0<=x<w and 0<=y<h: img[y*w+x]=P(color)
        return encode_patch(img,w,h,left,top)
    scale=max(1,min((h-2)//7,(w-1)//5))
    gw=5*scale; gh=7*scale
    x0=max(0,(w-gw)//2); y0=max(0,(h-gh)//2)
    g=FONT.get(ch,FONT[' '])
    for ry,row in enumerate(g):
        for rx,bit in enumerate(row):
            if bit=='1':
                for sy in range(scale):
                    for sx in range(scale):
                        x=x0+rx*scale+sx; y=y0+ry*scale+sy
                        if 0<=x<w and 0<=y<h: img[y*w+x]=P(color)
    return encode_patch(img,w,h,left,top)

# ---------- weapon sprites ----------
weapon_prefixes=('PISG','PISF','SHTG','SHTF','SHT2','CHGG','CHGF','MISG','MISF','SAWG','PLSG','PLSF','BFGG','BFGF','PUNG')
def _mix_rgb(a,b,t):
    t=max(0.0,min(1.0,t))
    return tuple(int(round(a[i]+(b[i]-a[i])*t)) for i in range(3))

def _ramp(stops,t):
    t=max(0.0,min(1.0,t))
    if t<=stops[0][0]: return stops[0][1]
    for (t0,c0),(t1,c1) in zip(stops,stops[1:]):
        if t<=t1: return _mix_rgb(c0,c1,(t-t0)/(t1-t0) if t1>t0 else 0.0)
    return stops[-1][1]

_IVORY=[(0.0,(14,13,12)),(0.25,(52,48,42)),(0.5,(116,108,92)),(0.75,(186,177,156)),(0.9,(228,220,200)),(1.0,(246,240,226))]
_WEAPON_STEEL=[(0.0,(12,13,14)),(0.25,(38,39,40)),(0.5,(78,80,80)),(0.75,(134,136,132)),(0.9,(192,192,184)),(1.0,(236,234,224))]
_WEAPON_CRIM=[(0.0,(22,8,9)),(0.4,(88,26,27)),(0.7,(150,52,44)),(1.0,(225,142,112))]
_WEAPON_GOLD=[(0.0,(28,18,8)),(0.4,(120,84,28)),(0.7,(190,140,50)),(1.0,(246,220,150))]
_WEAPON_MOSS=[(0.0,(12,16,12)),(0.4,(48,66,42)),(0.7,(88,112,74)),(1.0,(170,190,150))]

def style_weapon_color(r,g,b,flash=False):
    h,s,v=colorsys.rgb_to_hsv(r/255.0,g/255.0,b/255.0)
    hue=h*360.0; lum=(0.299*r+0.587*g+0.114*b)/255.0
    if s<0.18:
        return _ramp(_WEAPON_STEEL,0.10+0.92*(lum**0.85))
    if hue<65 or hue>=338:
        if hue<18 or hue>=338:
            if flash and lum>0.34: return _ramp(_WEAPON_GOLD,min(1.0,0.35+0.75*lum))
            return _ramp(_WEAPON_CRIM,lum*1.08)
        if flash and lum>0.40 and v>0.55:
            return _ramp(_WEAPON_GOLD,min(1.0,0.32+0.78*lum))
        return _ramp(_IVORY,0.26+0.74*min(1.0,lum*1.35))
    if hue<95:
        if flash: return _ramp(_WEAPON_GOLD,min(1.0,0.3+0.8*lum))
        return _ramp(_IVORY,0.26+0.74*min(1.0,lum*1.35)) if lum<0.62 else _ramp(_WEAPON_GOLD,lum*0.95)
    if hue<170:
        return _ramp(_WEAPON_MOSS,max(0.1,lum*0.9))
    if hue<285:
        if lum>0.36:
            return _ramp(_WEAPON_GOLD,min(1.0,0.42+0.62*lum)) if flash else _ramp(_IVORY,min(1.0,0.55+0.45*lum))
        return _ramp(_WEAPON_STEEL,0.12+0.62*lum)
    return _ramp(_WEAPON_CRIM,lum)

def make_weapon_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0 or w>320 or h>240: return olddata
    img=[-1]*(w*h)
    def setp(x,y,c):
        if 0<=x<w and 0<=y<h: img[int(y)*w+int(x)]=P(c)
    def line(p0,p1,c,thick=1):
        draw_line(img,w,h,p0[0],p0[1],p1[0],p1[1],c,max(1,int(thick)))
    def ell(cx,cy,rx,ry,c):
        if rx<=0 or ry<=0: return
        for yy in range(int(cy-ry),int(cy+ry)+1):
            for xx in range(int(cx-rx),int(cx+rx)+1):
                if ((xx-cx)/rx)**2+((yy-cy)/ry)**2<=1.0: setp(xx,yy,c)
    def rect(x0,y0,x1,y1,c):
        for yy in range(int(min(y0,y1)),int(max(y0,y1))+1):
            for xx in range(int(min(x0,x1)),int(max(x0,x1))+1): setp(xx,yy,c)
    def poly(pts,c,outline=None,thick=None):
        if thick is None: thick=max(1,int(min(w,h)/55))
        pp=[(float(x),float(y)) for x,y in pts]
        xs=[p[0] for p in pp]; ys=[p[1] for p in pp]
        for yy in range(max(0,int(min(ys))),min(h-1,int(max(ys))+1)):
            for xx in range(max(0,int(min(xs))),min(w-1,int(max(xs))+1)):
                inside=False; j=len(pp)-1; px=xx+0.5; py=yy+0.5
                for i in range(len(pp)):
                    xi,yi=pp[i]; xj,yj=pp[j]
                    if ((yi>py)!=(yj>py)) and (px < (xj-xi)*(py-yi)/(yj-yi+1e-9)+xi): inside=not inside
                    j=i
                if inside: setp(xx,yy,c)
        if outline is not None:
            for i in range(len(pp)):
                line(pp[i],pp[(i+1)%len(pp)],outline,thick)
    def star(cx,cy,r,c):
        poly([(cx,cy-r),(cx+r*0.32,cy-r*0.32),(cx+r,cy),(cx+r*0.32,cy+r*0.32),(cx,cy+r),(cx-r*0.32,cy+r*0.32),(cx-r,cy),(cx-r*0.32,cy-r*0.32)],c,None)
    def arc_band(cx,cy,r,width,a0,a1,c,steps=20):
        outer=[]; inner=[]
        for k in range(steps):
            t=k/(steps-1); a=a0+(a1-a0)*t
            th=width*(math.sin(math.pi*t)**0.72)
            outer.append((cx+math.cos(a)*(r+th*0.5),cy+math.sin(a)*(r+th*0.5)))
            inner.append((cx+math.cos(a)*(r-th*0.5),cy+math.sin(a)*(r-th*0.5)))
        poly(outer+inner[::-1],c,None)
    def slash_arc(cx,cy,r,a0,a1,width,cols):
        arc_band(cx,cy,r,width,a0,a1,cols[0])
        if len(cols)>1: arc_band(cx,cy,r,width*0.60,a0+(a1-a0)*0.06,a1-(a1-a0)*0.06,cols[1])
        if len(cols)>2: arc_band(cx,cy,r,width*0.27,a0+(a1-a0)*0.14,a1-(a1-a0)*0.14,cols[2])

    kind=next((p for p in weapon_prefixes if name.startswith(p)), 'PISG')
    frame=name[4] if len(name)>4 else 'A'
    if kind=='SHT2': kind='SHTG'
    flash=kind.endswith('F')
    base_kind=kind
    if kind in ('PISF','SHTF','CHGF','MISF','PLSF','BFGF'): base_kind=kind[:3]+'G'
    styles={
        'PISG':dict(bd=STEEL,bm=LIGHTSTONE,bh=CREAM,bf=RED,be=BRIGHTRED,g=GOLD,ac=BRIGHTRED,sp=(GOLD,CREAM,WHITE),curve=.035),
        'PUNG':dict(bd=STEEL,bm=PALE,bh=WHITE,bf=RED,be=BRIGHTRED,g=GOLD,ac=BRIGHTRED,sp=(BRIGHTRED,GOLD,CREAM),curve=.03),
        'SHTG':dict(bd=STEEL,bm=LIGHTSTONE,bh=CREAM,bf=AMBER,be=GOLD,g=GOLD,ac=BRIGHTRED,sp=(GOLD,CREAM,WHITE),curve=.04),
        'CHGG':dict(bd=STEEL,bm=PALE,bh=WHITE,bf=BRIGHTRED,be=GOLD,g=GOLD,ac=BRIGHTRED,sp=(GOLD,CREAM,WHITE),curve=.02),
        'MISG':dict(bd=STEEL,bm=CREAM,bh=WHITE,bf=BRIGHTRED,be=GOLD,g=GOLD,ac=BRIGHTRED,sp=(BRIGHTRED,GOLD,CREAM),curve=.045),
        'PLSG':dict(bd=STEEL,bm=PALE,bh=WHITE,bf=GOLD,be=CREAM,g=GOLD,ac=AMBER,sp=(PALE,GOLD,WHITE),curve=.03),
        'BFGG':dict(bd=STEEL,bm=LIGHT,bh=WHITE,bf=BRIGHTRED,be=GOLD,g=GOLD,ac=BRIGHTRED,sp=(BRIGHTRED,GOLD,CREAM),curve=.06),
        'SAWG':dict(bd=STEEL,bm=PALE,bh=WHITE,bf=RED,be=BRIGHTRED,g=GOLD,ac=BRIGHTRED,sp=(BRIGHTRED,GOLD,CREAM),curve=.05),
    }
    st=styles.get(base_kind,styles['PISG'])

    def flash_slash():
        cols=st['sp']
        m=min(w,h)
        if w>h*1.6:
            slash_arc(w*0.55,h*0.52,m*0.52,-2.8,0.6,m*0.23,cols)
            slash_arc(w*0.50,h*0.55,m*0.40,-2.6,0.4,m*0.13,(cols[1],cols[2],WHITE))
        else:
            slash_arc(w*0.58,h*0.55,m*0.60,-2.5,0.45,m*0.20,cols)
            slash_arc(w*0.52,h*0.58,m*0.45,-2.4,0.25,m*0.12,(cols[1],cols[2],WHITE))
        for k in range(5):
            sx=(0.18+0.16*k+0.05*((ord(frame) if frame.isalpha() else 65)%3))*w
            sy=(0.24+0.14*((k*2)%3))*h
            star(sx,sy,max(2,m*0.035),cols[2] if k%2 else cols[0])

    if flash:
        if kind=='PISF' and w<40:
            flash_slash()
        else:
            flash_slash()
        return encode_patch(img,w,h,left,top)

    specs={
        'PISG':{'A':(.72,.66,.27,.06,None,1),'B':(.70,.63,.49,.01,'small',1),'C':(.78,.67,.10,.22,'big',1),'D':(.76,.72,.19,.44,'med',1),'E':(.72,.67,.43,.02,'small',1)},
        'PUNG':{'A':(.70,.66,.26,.12,None,1),'B':(.77,.60,.10,.26,'med',1),'C':(.80,.64,.12,.22,'big',1),'D':(.74,.64,.20,.34,'med',1)},
        'SHTG':{'A':(.74,.70,.28,.10,None,1),'B':(.78,.66,.11,.20,'big',1),'C':(.76,.64,.09,.28,'big',1),'D':(.74,.70,.17,.40,'med',1)},
        'CHGG':{'A':(.75,.70,.13,.22,'med',1),'B':(.73,.68,.25,.06,'med',1)},
        'MISG':{'A':(.75,.72,.27,.10,None,1),'B':(.77,.66,.09,.24,'big',1)},
        'PLSG':{'A':(.75,.70,.29,.08,None,1),'B':(.77,.66,.11,.24,'big',1)},
        'BFGG':{'A':(.75,.72,.27,.10,None,1),'B':(.74,.68,.31,.08,'small',1),'C':(.77,.66,.07,.24,'huge',1)},
        'SAWG':{'A':(.75,.68,.22,.16,'med',1),'B':(.73,.70,.29,.08,'big',1),'C':(.80,.82,.18,.14,None,1),'D':(.805,.825,.185,.145,None,1)},
    }
    spec=specs.get(base_kind,specs['PISG']).get(frame,specs.get(base_kind,specs['PISG'])['A'])
    hx_n,hy_n,tx_n,ty_n,trail,side=spec
    hx,hy,tx,ty=hx_n*w,hy_n*h,tx_n*w,ty_n*h
    dx=tx-hx; dy=ty-hy; L=max(1.0,math.hypot(dx,dy)); ux,uy=dx/L,dy/L; px,py=-uy,ux
    bw=max(5.0,min(w,h)*0.17)
    if base_kind=='BFGG': bw*=1.22
    elif base_kind in ('SAWG','CHGG'): bw*=0.86
    elif base_kind=='PLSG': bw*=0.92

    # trailing blade arc behind the swing
    if trail:
        span={'small':0.55,'med':0.95,'big':1.35,'huge':1.75}[trail]
        wid={'small':0.075,'med':0.11,'big':0.145,'huge':0.19}[trail]*min(w,h)
        a_tip=math.atan2(dy,dx)
        if side>=0:
            a0=a_tip-span*0.55; a1=a_tip+span*0.65
        else:
            a0=a_tip-span*0.65; a1=a_tip+span*0.55
        slash_arc(hx,hy,L*0.96,a0,a1,wid,st['sp'])
        for k in range(3):
            aa=a0+(a1-a0)*(0.25+0.25*k)
            star(hx+math.cos(aa)*L*1.02,hy+math.sin(aa)*L*1.02,max(2,min(w,h)*0.022),st['sp'][2])

    def pt(t,off):
        cv=st['curve']*math.sin(math.pi*t)*bw
        return (hx+ux*L*t+px*(off+cv),hy+uy*L*t+py*(off+cv))

    # blade outer / inner / highlight / fuller / edge
    ts=[0.0,0.16,0.42,0.70,0.90,1.0]; hs=[0.50,0.53,0.49,0.40,0.24,0.0]
    poly([pt(t,h*bw) for t,h in zip(ts,hs)]+[pt(t,-h*bw) for t,h in reversed(list(zip(ts,hs)))],st['bd'],INK,max(2,int(min(w,h)/55)))
    ts2=[0.03,0.18,0.44,0.70,0.87,0.95]; hs2=[0.34,0.37,0.35,0.28,0.16,0.02]
    poly([pt(t,h*bw) for t,h in zip(ts2,hs2)]+[pt(t,-h*bw) for t,h in reversed(list(zip(ts2,hs2)))],st['bm'],None)
    line(pt(0.08,0.20*bw),pt(0.48,0.17*bw),st['bh'],max(1,bw*0.18))
    line(pt(0.48,0.17*bw),pt(0.86,0.04*bw),st['bh'],max(1,bw*0.14))
    line(pt(0.05,0.0),pt(0.48,0.0),st['bf'],max(1,bw*0.14))
    line(pt(0.48,0.0),pt(0.80,0.0),st['bf'],max(1,bw*0.10))
    line(pt(0.04,-0.40*bw),pt(0.46,-0.38*bw),st['be'],max(1,bw*0.14))
    line(pt(0.46,-0.38*bw),pt(0.88,-0.14*bw),st['be'],max(1,bw*0.11))

    # grip and pommel behind the guard
    g0=(hx-ux*bw*1.15,hy-uy*bw*1.15); g1=(hx-ux*bw*3.15,hy-uy*bw*3.15)
    line(g0,g1,INK,max(3,int(bw*0.95)))
    line(g0,g1,DARK,max(2,int(bw*0.62)))
    for t in (0.25,0.5,0.75):
        gx=g0[0]+(g1[0]-g0[0])*t; gy=g0[1]+(g1[1]-g0[1])*t
        line((gx-px*bw*0.45,gy-py*bw*0.45),(gx+px*bw*0.45,gy+py*bw*0.45),AMBER if t!=0.5 else GOLD,max(1,int(bw*0.18)))
    ell(g1[0],g1[1],bw*0.54,bw*0.54,INK); ell(g1[0],g1[1],bw*0.34,bw*0.34,GOLD)

    # guard
    ga=(hx+px*bw*1.35,hy+py*bw*1.35); gb=(hx-px*bw*1.35,hy-py*bw*1.35)
    line(ga,gb,INK,max(3,int(bw*0.66)))
    line(ga,gb,st['g'],max(2,int(bw*0.44)))
    line((hx+px*bw*0.72-ux*bw*0.16,hy+py*bw*0.72-uy*bw*0.16),(hx+px*bw*1.18-ux*bw*0.16,hy+py*bw*1.18-uy*bw*0.16),CREAM,max(1,bw*0.16))
    ell(hx,hy,bw*0.48,bw*0.48,INK); ell(hx,hy,bw*0.28,bw*0.28,st['ac'])

    # armored forearm and hand
    hand=(hx-ux*bw*0.85,hy-uy*bw*0.85)
    if side>=0:
        base_a=(w*1.0,h*1.02); base_b=(w*0.50,h*1.02)
        wrist_a=(hand[0]+bw*1.25,hand[1]+bw*1.10); wrist_b=(hand[0]-bw*1.10,hand[1]+bw*1.35)
    else:
        base_a=(0,h*1.02); base_b=(w*0.50,h*1.02)
        wrist_a=(hand[0]-bw*1.25,hand[1]+bw*1.10); wrist_b=(hand[0]+bw*1.10,hand[1]+bw*1.35)
    arm=[base_a,base_b,wrist_b,wrist_a]
    poly(arm,CREAM,INK,max(2,int(min(w,h)/48)))
    cx=sum(p[0] for p in arm)/4; cy=sum(p[1] for p in arm)/4
    poly([(p[0]*0.86+cx*0.14,p[1]*0.86+cy*0.14) for p in arm],LIGHT,None)
    seam_a=(base_a[0]*0.55+wrist_a[0]*0.45,base_a[1]*0.55+wrist_a[1]*0.45)
    seam_b=(base_b[0]*0.55+wrist_b[0]*0.45,base_b[1]*0.55+wrist_b[1]*0.45)
    line(seam_a,seam_b,STONE,max(1,bw*0.16))
    cuff_a=(base_a[0]*0.28+wrist_a[0]*0.72,base_a[1]*0.28+wrist_a[1]*0.72)
    cuff_b=(base_b[0]*0.28+wrist_b[0]*0.72,base_b[1]*0.28+wrist_b[1]*0.72)
    line(cuff_a,cuff_b,DARK,max(3,int(bw*0.52)))
    line(cuff_a,cuff_b,st['ac'],max(1,int(bw*0.24)))
    for t in (0.35,0.65):
        rx=cuff_a[0]+(cuff_b[0]-cuff_a[0])*t; ry=cuff_a[1]+(cuff_b[1]-cuff_a[1])*t
        ell(rx,ry,max(1,bw*0.16),max(1,bw*0.16),GOLD)
    # hand + finger plates
    ell(hand[0],hand[1],bw*1.62,bw*1.30,INK)
    ell(hand[0],hand[1],bw*1.38,bw*1.08,DARK)
    for k in (-1,0,1):
        fx=hand[0]+px*bw*0.48*k+ux*bw*0.32; fy=hand[1]+py*bw*0.48*k+uy*bw*0.32
        ell(fx,fy,bw*0.40,bw*0.56,CREAM if k==0 else LIGHTSTONE)
        ell(fx+px*bw*0.05,fy+py*bw*0.05,bw*0.20,bw*0.26,LIGHT)
    ell(hand[0]-px*bw*0.42,hand[1]-py*bw*0.42,bw*0.62,bw*0.62,CREAM)
    ell(hand[0]-px*bw*0.42,hand[1]-py*bw*0.42,bw*0.34,bw*0.34,st['ac'])
    return encode_patch(img,w,h,left,top)

def make_stcfn_patch(olddata, code):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    img=[-1]*(w*h)
    ch=chr(code).upper()
    g=FONT3.get(ch,FONT3.get('#',FONT3[' ']))
    gw=3; gh=5
    x0=max(0,(w-gw)//2); y0=max(0,(h-gh)//2)
    if w>=5 and h>=7:
        for ry,row in enumerate(g):
            for rx,bit in enumerate(row):
                if bit=='1': fill_rect(img,w,h,x0+rx+1,y0+ry+1,x0+rx+1,y0+ry+1,INK)
    for ry,row in enumerate(g):
        for rx,bit in enumerate(row):
            if bit=='1': fill_rect(img,w,h,x0+rx,y0+ry,x0+rx,y0+ry,CREAM)
    return encode_patch(img,w,h,left,top)

# ---------- menu, screens and enemy sprites ----------
MENU_LABELS = {
    'M_DOOM':'DOOM', 'M_EPISOD':'EPISODE', 'M_RDTHIS':'READ THIS', 'M_OPTION':'OPTIONS',
    'M_QUITG':'QUIT GAME?', 'M_NGAME':'NEW GAME', 'M_ENDGAM':'END GAME', 'M_PAUSE':'PAUSED',
    'M_MESSG':'MESSAGES', 'M_MSGON':'ON', 'M_MSGOFF':'OFF', 'M_HURT':'REQUIEM',
    'M_JKILL':'DRONE', 'M_ROUGH':'PATROL', 'M_SKILL':'DIFFICULTY',
    'M_NEWG':'NEW GAME', 'M_ULTRA':'OVERCLOCK', 'M_NMARE':'TERMINAL', 'M_SVOL':'SOUND VOLUME',
    'M_OPTTTL':'OPTIONS', 'M_SAVEG':'SAVE GAME', 'M_LOADG':'LOAD GAME', 'M_DISP':'DISPLAY',
    'M_MSENS':'MOUSE SENSITIVITY', 'M_GDHIGH':'HIGH', 'M_GDLOW':'LOW', 'M_DETAIL':'GRAPHIC DETAIL',
    'M_DISOPT':'DISPLAY OPTIONS', 'M_SCRNSZ':'SCREEN SIZE', 'M_SGTTL':'GAME SETTINGS',
    'M_LGTTL':'LOAD GAME', 'M_SFXVOL':'SFX VOLUME', 'M_MUSVOL':'MUSIC VOLUME',
    'M_LSLEFT':'[', 'M_LSCNTR':'SLOT', 'M_LSRGHT':']', 'M_GENERL':'GENERAL', 'M_SETUP':'SETUP',
    'M_KEYBND':'KEY BINDINGS', 'M_WEAP':'WEAPONS', 'M_STAT':'STATUS', 'M_AUTO':'AUTOMAP',
    'M_ENEM':'ENEMIES', 'M_MESS':'MESSAGES', 'M_CHAT':'CHAT', 'M_HORSEN':'HORIZONTAL SENSITIVITY',
    'M_VERSEN':'VERTICAL SENSITIVITY', 'M_LOKSEN':'LOOK SENSITIVITY', 'M_ACCEL':'MOUSE ACCELERATION',
    'M_ABOUT':'ABOUT', 'M_CHATM':'CHAT MACROS', 'M_COMPAT':'COMPATIBILITY', 'M_DEMOS':'DEMOS',
    'M_DMFLAG':'DEATHMATCH', 'M_ETCOPT':'MISC OPTIONS', 'M_FEAT':'FEATURES', 'M_GSET':'GAME SETTINGS',
    'M_HUD':'HUD OPTIONS', 'M_JOYSET':'JOYSTICK', 'M_LDSV':'LOAD/SAVE', 'M_MENUS':'MENU',
    'M_MOUSE':'MOUSE', 'M_MULTI':'MULTIPLAYER', 'M_PLAYER':'PLAYER SETUP', 'M_SERIAL':'SERIAL',
    'M_SOUND':'SOUND', 'M_STATUS':'STATUS BAR', 'M_TCPIP':'TCP/IP', 'M_VIDEO':'VIDEO',
    'M_WAD':'WAD FILES', 'M_WADOPT':'WAD OPTIONS', 'M_CRISPY':'CRISPY DOOM',
    'M_EPI1':'KNEE-DEEP IN THE DEAD', 'M_EPI2':'THE SHORES OF HELL', 'M_EPI3':'INFERNO', 'M_EPI4':'THY FLESH CONSUMED',
}

LEVEL_NAMES=['REQUIEM GARDEN','REQUIEM DEPOT','TOXIN CHOIR','FOUNDRY PSALM','LAMENT NODE','ASH CANTICLE','CORE REQUIEM','WHITE ANOMALY','RELIQUARY']
MENU_HEADERS={'M_OPTTTL','M_SKILL','M_EPISOD','M_NEWG','M_DISOPT'}
MENU_LABELS = {
    'M_DOOM':'MACHINE REQUIEM', 'M_EPISOD':'MOVEMENTS', 'M_RDTHIS':'READ THIS', 'M_OPTION':'OPTIONS',
    'M_QUITG':'QUIT GAME?', 'M_NGAME':'NEW GAME', 'M_ENDGAM':'END GAME', 'M_PAUSE':'PAUSED',
    'M_MESSG':'MESSAGES', 'M_MSGON':'ON', 'M_MSGOFF':'OFF', 'M_HURT':'REQUIEM',
    'M_JKILL':'DRONE', 'M_ROUGH':'PATROL', 'M_SKILL':'DIFFICULTY',
    'M_NEWG':'NEW GAME', 'M_ULTRA':'OVERCLOCK', 'M_NMARE':'TERMINAL', 'M_SVOL':'SOUND VOLUME',
    'M_OPTTTL':'OPTIONS', 'M_SAVEG':'SAVE GAME', 'M_LOADG':'LOAD GAME', 'M_DISP':'DISPLAY',
    'M_MSENS':'MOUSE SENSITIVITY', 'M_GDHIGH':'HIGH', 'M_GDLOW':'LOW', 'M_DETAIL':'GRAPHIC DETAIL',
    'M_DISOPT':'DISPLAY OPTIONS', 'M_SCRNSZ':'SCREEN SIZE', 'M_SGTTL':'GAME SETTINGS',
    'M_LGTTL':'LOAD GAME', 'M_SFXVOL':'SFX VOLUME', 'M_MUSVOL':'MUSIC VOLUME',
    'M_LSLEFT':'[', 'M_LSCNTR':'SLOT', 'M_LSRGHT':']', 'M_GENERL':'GENERAL', 'M_SETUP':'SETUP',
    'M_KEYBND':'KEY BINDINGS', 'M_WEAP':'WEAPONS', 'M_STAT':'STATUS', 'M_AUTO':'AUTOMAP',
    'M_ENEM':'ENEMIES', 'M_MESS':'MESSAGES', 'M_CHAT':'CHAT', 'M_HORSEN':'HORIZONTAL SENSITIVITY',
    'M_VERSEN':'VERTICAL SENSITIVITY', 'M_LOKSEN':'LOOK SENSITIVITY', 'M_ACCEL':'MOUSE ACCELERATION',
    'M_ABOUT':'ABOUT', 'M_CHATM':'CHAT MACROS', 'M_COMPAT':'COMPATIBILITY', 'M_DEMOS':'DEMOS',
    'M_DMFLAG':'DEATHMATCH', 'M_ETCOPT':'MISC OPTIONS', 'M_FEAT':'FEATURES', 'M_GSET':'GAME SETTINGS',
    'M_HUD':'HUD OPTIONS', 'M_JOYSET':'JOYSTICK', 'M_LDSV':'LOAD/SAVE', 'M_MENUS':'MENU',
    'M_MOUSE':'MOUSE', 'M_MULTI':'MULTIPLAYER', 'M_PLAYER':'PLAYER SETUP', 'M_SERIAL':'SERIAL',
    'M_SOUND':'SOUND', 'M_STATUS':'STATUS BAR', 'M_TCPIP':'TCP/IP', 'M_VIDEO':'VIDEO',
    'M_WAD':'WAD FILES', 'M_WADOPT':'WAD OPTIONS', 'M_CRISPY':'CRISPY DOOM',
    'M_EPI1':'I // CANTICLE', 'M_EPI2':'II // LAMENT', 'M_EPI3':'III // FOUNDRY', 'M_EPI4':'IV // REQUIEM',
}

def make_wilv_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    try:
        ep=int(name[4]); mp=int(name[5])
    except Exception:
        ep=0; mp=0
    label=LEVEL_NAMES[mp%9] if ep in (0,1) else f'CANTICLE {ep}-{mp+1}'
    scale=2
    while scale>1 and text_f_width(label,scale)>max(4,w-4): scale-=1
    if scale==2 and h<12: scale=1
    tw=text_f_width(label,scale); th=5*scale
    img=[-1]*(w*h)
    x0=max(1,(w-tw)//2); y0=max(1,(h-th)//2)
    draw_outlined_text(img,w,h,x0,y0,label,CREAM,scale=scale,thick=1)
    return encode_patch(img,w,h,left,top)

def make_menu_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0 or w>320 or h>200: return olddata
    if name in ('M_THERMO','M_THERMR','M_THERMM','M_THERML'):
        img=[-1]*(w*h)
        for y in range(h):
            for x in range(w):
                if (name=='M_THERML' and x<w*0.45) or (name=='M_THERMR' and x>w*0.55):
                    img[y*w+x]=P(CREAM if (x+y)%3 else LIGHT)
                elif name in ('M_THERMM','M_THERMO') and abs(x-w/2)<=max(1,w//3):
                    img[y*w+x]=P(RED if y%4 else BRIGHTRED)
                elif abs(y-h/2)<=1 and name=='M_THERMO':
                    img[y*w+x]=P(INK)
        return encode_patch(img,w,h,left,top)
    if name in ('M_SKULL1','M_SKULL2'):
        img=[-1]*(w*h)
        cy=(h-1)/2.0
        for y in range(h):
            frac=1.0-abs(y-cy)/max(1.0,cy)
            maxw=int(w*0.62*max(0.0,frac))
            for x in range(max(0,w//4-maxw),min(w,w//4+maxw+1)):
                edge=(x==max(0,w//4-maxw) or y in (0,h-1))
                img[y*w+x]=P(BRIGHTRED if (name=='M_SKULL2' and edge) else (CREAM if not edge else INK))
        return encode_patch(img,w,h,left,top)
    if name in ('M_LSLEFT','M_LSCNTR','M_LSRGHT'):
        img=[-1]*(w*h)
        for y in range(h):
            for x in range(w):
                if y==0: c=CREAM
                elif y==1: c=LIGHT
                elif y==h-2: c=STONE
                elif y==h-1: c=DARK
                else: c=None
                if c is not None: img[y*w+x]=P(c)
        for y in range(2,h-2):
            if name=='M_LSLEFT':
                img[y*w+0]=P(LIGHT); img[y*w+1]=P(CREAM)
                if y>3 and y<h-4: img[y*w+2]=P(DARK)
            elif name=='M_LSRGHT':
                img[y*w+w-1]=P(STONE); img[y*w+w-2]=P(CREAM)
                if y>3 and y<h-4: img[y*w+w-3]=P(DARK)
        return encode_patch(img,w,h,left,top)
    if name in ('M_MSGON','M_MSGOFF','M_GDHIGH','M_GDLOW'):
        label=MENU_LABELS.get(name,'')
        img=[-1]*(w*h)
        col=CREAM if name in ('M_MSGON','M_GDHIGH') else (AMBER if name=='M_GDLOW' else PALE)
        scale=2 if (text_f_width(label,2)<=w-2 and h>=12) else 1
        tw=text_f_width(label,scale); th=5*scale
        x0=max(0,(w-tw)//2); y0=max(0,(h-th)//2)
        draw_outlined_text(img,w,h,x0,y0,label,col,scale=scale,thick=1)
        return encode_patch(img,w,h,left,top)
    if name=='M_DOOM':
        ow,oh=168,50
        img=[-1]*(ow*oh)
        draw_lzcc_logo(img,ow,oh,3,5,40)
        l1='MACHINE'; l2='REQUIEM'
        x=50; y1=1; y2=23
        draw_outlined_text(img,ow,oh,x,y1,l1,CREAM,scale=4,thick=2)
        draw_outlined_text(img,ow,oh,x,y2,l2,BRIGHTRED,scale=4,thick=2)
        for xx in range(x,ow-3):
            if xx%10<7: img[46*ow+xx]=P(CREAM)
            else: img[46*ow+xx]=P(AMBER)
        return encode_patch(img,ow,oh,0,0)
    label=MENU_LABELS.get(name, name[2:].replace('_',' ') if name.startswith('M_') else name)
    if not label or label=='-':
        return olddata
    if name in MENU_HEADERS:
        scale=3; tw=text_f_width(label,scale); th=5*scale
        ow=tw+4; oh=th+7
        img=[-1]*(ow*oh)
        draw_outlined_text(img,ow,oh,2,1,label,CREAM,scale=scale,thick=1)
        for x in range(2,ow-2):
            if x%10<7: img[(oh-3)*ow+x]=P(RED)
            else: img[(oh-3)*ow+x]=P(AMBER)
        return encode_patch(img,ow,oh,0,0)
    scale=2
    tw=text_f_width(label,scale); th=5*scale
    ow=tw+4; oh=th+3
    img=[-1]*(ow*oh)
    draw_outlined_text(img,ow,oh,2,1,label,CREAM,scale=scale,thick=1)
    return encode_patch(img,ow,oh,0,0)

def make_help_screen(name,w,h):
    img=[P(INK)]*(w*h)
    for y in range(h):
        for x in range(w):
            c=INK if ((x+y//2)//24)%3 else CHAR
            if x%32==0 or y%32==0: c=DARK if c!=INK else CHAR
            img[y*w+x]=P(c)
    for x in range(w):
        img[x]=P(INK); img[(h-1)*w+x]=P(INK)
        img[4*w+x]=P(RED) if x%9<6 else P(AMBER)
    for y in range(h):
        img[y*w]=P(INK); img[y*w+w-1]=P(INK)
    draw_lzcc_logo(img,w,h,14,12,30)
    draw_outlined_text(img,w,h,54,12,'FIELD MANUAL',CREAM,scale=3,thick=1)
    page='CONTROLS' if name=='HELP2' else 'REQUIEM PROTOCOL'
    draw_outlined_text(img,w,h,55,34,page,AMBER,scale=1,thick=1)
    if name=='HELP2':
        lines=[
            ('MOVE / TURN','W A S D OR ARROWS'),
            ('FIRE / SLICE','CTRL OR LEFT CLICK'),
            ('BLADES','1 DIRECT / 2 RANGED'),
            ('USE / OPEN','SPACE OR E'),
            ('RUN','SHIFT'),
            ('MENU','ESCAPE'),
            ('CONFIRM','ENTER'),
        ]
        y=52
        for head,desc in lines:
            draw_outlined_text(img,w,h,16,y,head,GOLD,scale=2,thick=1)
            draw_outlined_text(img,w,h,145,y,desc,CREAM,scale=2,thick=1)
            for x in range(16,w-16):
                if x%6<4: img[(y+12)*w+x]=P(DARK)
            y+=17
        draw_outlined_text(img,w,h,16,183,'PAGE 1 / 2  //  READ THIS',PALE,scale=1,thick=1)
    else:
        lines=[
            'THE DEPOT HAS GONE SILENT.',
            'CLEAR EACH SECTOR. FIND THE EXIT.',
            'KEYS OPEN SEALED DOORS.',
            'WATCH FOR HOSTILE ANDROIDS.',
            'GLOWING BLOOMS MARK SAFE GROUND.',
            '1: DIRECT BLADE. 2: RANGED BLADE.',
            'ENTER RETURNS. ESC CLOSES.',
        ]
        y=58
        for line in lines:
            draw_outlined_text(img,w,h,18,y,line,CREAM if y%2 else LIGHT,scale=2,thick=1)
            y+=18
        draw_outlined_text(img,w,h,18,184,'PAGE 2 / 2  //  MACHINE REQUIEM',PALE,scale=1,thick=1)
    return encode_patch(img,w,h,0,0)

def make_screen_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    if w>320 or h>200: return olddata
    if name in ('HELP1','HELP2'):
        return make_help_screen(name,w,h)
    img=[P(INK)]*(w*h)
    if name.startswith('WIMAP'):
        for y in range(h):
            for x in range(w):
                base=INK if ((x//2+y)//32)%2 else CHAR
                if x%32==0 or y%32==0: base=DARK
                if x in (0,w-1) or y in (0,h-1): base=INK
                img[y*w+x]=P(base)
        # low-contrast schematic sectors / route lines on the right
        for r in (18,34,50):
            cx=int(w*0.76); cy=int(h*0.52)
            for y in range(cy-r,cy+r+1):
                for x in range(cx-r,cx+r+1):
                    if 0<=x<w and 0<=y<h:
                        d=((x-cx)**2+(y-cy)**2)**0.5
                        if abs(d-r)<1.0: img[y*w+x]=P(STEEL if r!=34 else DARK)
        nodes=[(0.62,0.42),(0.76,0.34),(0.86,0.52),(0.72,0.68),(0.88,0.72)]
        for i in range(len(nodes)-1):
            x0=int(nodes[i][0]*w); y0=int(nodes[i][1]*h)
            x1=int(nodes[i+1][0]*w); y1=int(nodes[i+1][1]*h)
            draw_line(img,w,h,x0,y0,x1,y1,DARK if i%2 else STEEL,1)
        for i,(u,v) in enumerate(nodes):
            cx=int(u*w); cy=int(v*h); r=3
            for yy in range(cy-r,cy+r+1):
                for xx in range(cx-r,cx+r+1):
                    if 0<=xx<w and 0<=yy<h and (xx-cx)**2+(yy-cy)**2<=r*r: img[yy*w+xx]=P(GOLD if i==0 else (STEEL if i%2 else DARK))
            if i==0:
                for k in range(4):
                    if 0<=cx+k<w and 0<=cy< h: img[cy*w+cx+k]=P(BRIGHTRED)
        for x in range(8,w-8):
            if x%10<6: img[(h-3)*w+x]=P(RED) if x<w//2 else P(AMBER)
        draw_lzcc_logo(img,w,h,10,10,24)
        return encode_patch(img,w,h,0,0)
    for y in range(h):
        for x in range(w):
            base=INK if ((x*3+y*2)//48)%3 else CHAR
            if x<w*0.60 and y<h*0.82:
                base=eval_ramp('neutral',0.72+0.12*((x+y)/(w+h)))
            if x%32==0 or y%32==0: base=DARK if base!=INK else CHAR
            img[y*w+x]=P(base)
    for x in range(w):
        img[x]=P(INK); img[(h-1)*w+x]=P(INK)
        if x%9<6: img[4*w+x]=P(RED) if x<w*0.55 else P(AMBER)
    for y in range(h):
        img[y*w]=P(INK); img[y*w+w-1]=P(INK)
    draw_lzcc_logo(img,w,h,14,14,36)
    title={'TITLEPIC':'MACHINE','INTERPIC':'DEPLOYMENT','CREDIT':'CREDITS','ENDPIC':'REQUIEM','VICTORY2':'ASCENSION','PFUB1':'REQUIEM','PFUB2':'REQUIEM','BOSSBACK':'MACHINE'}.get(name,'MACHINE')
    scale=5
    while scale>1 and text_f_width(title,scale)>int(w*0.52)-20: scale-=1
    draw_outlined_text(img,w,h,16,int(h*0.28),title,CREAM,scale=scale,thick=2)
    bx=15; by=int(h*0.28)+5*scale+12
    for x in range(bx,min(w-16,bx+int(w*0.36))):
        if x%7<5: img[by*w+x]=P(RED)
    sub='MACHINE REQUIEM'
    sc=2
    while sc>1 and text_f_width(sub,sc)>int(w*0.52)-20: sc-=1
    draw_outlined_text(img,w,h,bx+1,by+12,sub,AMBER,scale=sc,thick=1)
    draw_outlined_text(img,w,h,bx+1,h-26,'LZCC // WASM32-WASI',PALE,scale=2 if w>=280 else 1,thick=1)
    draw_android_head(img,w,h,int(w*0.65),int(h*0.16),int(w*0.29),int(h*0.67),False)
    return encode_patch(img,w,h,0,0)

WI_LABELS={
    'WIOSTK':'KILLS','WIOSTI':'RELICS','WIOSTS':'SECRET','WISCRT2':'SECRETS',
    'WIF':'COMPLETE','WITIME':'TIME','WIPAR':'PAR','WISUCKS':'DEFEAT',
    'WIFRGS':'FRAGS','WIMSTT':'TOTAL','WIENTER':'ENTERING',
}
WI_TEXT_NAMES=set(WI_LABELS)|{'WIPCNT','WIMINUS','WICOLON','WIMSTAR','WIKILRS','WIVCTMS'}

def make_wi_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    img=[-1]*(w*h)
    if name.startswith('WINUM') and name[-1].isdigit():
        ch=name[-1]; sc=2
        tw=text_f_width(ch,sc); th=5*sc
        x0=max(0,(w-tw)//2); y0=max(0,(h-th)//2)
        draw_outlined_text(img,w,h,x0,y0,ch,CREAM,scale=sc,thick=1)
        return encode_patch(img,w,h,left,top)
    if name.startswith('WIBP') or (name.startswith('WIP') and len(name)<=4 and name[-1].isdigit()):
        idx=name[-1]; label='P'+idx
        col=STONE if name.startswith('WIBP') else BRIGHTRED
        sc=1 if w<14 else 2
        tw=text_f_width(label,sc); th=5*sc
        draw_outlined_text(img,w,h,max(0,(w-tw)//2),max(0,(h-th)//2),label,col,scale=sc,thick=1)
        return encode_patch(img,w,h,left,top)
    if name=='WIPCNT':
        sc=2; tw=text_f_width('%',sc); th=5*sc
        draw_outlined_text(img,w,h,max(0,(w-tw)//2),max(0,(h-th)//2),'%',GOLD,scale=sc,thick=1)
        return encode_patch(img,w,h,left,top)
    if name=='WIMINUS':
        for x in range(1,w-1):
            img[(h//2)*w+x]=P(CREAM); img[(h//2+1)*w+x]=P(GOLD)
        return encode_patch(img,w,h,left,top)
    if name=='WICOLON':
        for yy in (h//3,h*2//3):
            for dy in (-1,0,1):
                for dx in (-1,0,1):
                    if 0<=dx+w//2<w and 0<=yy+dy<h: img[(yy+dy)*w+w//2+dx]=P(CREAM)
        return encode_patch(img,w,h,left,top)
    if name=='WIMSTAR':
        cx=w//2; cy=h//2; r=min(w,h)//2
        for yy in range(h):
            for xx in range(w):
                dx=abs(xx-cx); dy=abs(yy-cy)
                if dx*2+dy<=r*2 and dy<r: img[yy*w+xx]=P(GOLD if dx+dy<r else CREAM)
        return encode_patch(img,w,h,left,top)
    if name=='WIKILRS':
        label='KILLERS'
        y=max(0,(h-len(label)*6)//2)
        for ch in label:
            draw_outlined_text(img,w,h,max(0,(w-3)//2),y,ch,CREAM,scale=1,thick=1)
            y+=6
        return encode_patch(img,w,h,left,top)
    if name=='WIVCTMS':
        label='VICTIMS'
        sc=1
        tw=text_f_width(label,sc); th=5*sc
        draw_outlined_text(img,w,h,max(0,(w-tw)//2),max(0,(h-th)//2),label,CREAM,scale=sc,thick=1)
        return encode_patch(img,w,h,left,top)
    label=WI_LABELS.get(name)
    if not label:
        return olddata
    sc=2
    while sc>1 and (text_f_width(label,sc)>w-2 or 5*sc>h-1): sc-=1
    tw=text_f_width(label,sc); th=5*sc
    col=GOLD if name in ('WIF','WIENTER') else CREAM
    draw_outlined_text(img,w,h,max(0,(w-tw)//2),max(0,(h-th)//2),label,col,scale=sc,thick=1)
    return encode_patch(img,w,h,left,top)

def make_menu_panel():
    w,h=320,168
    img=[P(INK)]*(w*h)
    for y in range(h):
        for x in range(w):
            if y<4:
                c=RED if x%11<7 else AMBER
            elif y>=h-4:
                c=INK if y>=h-2 else CHAR
            elif x<3 or x>=w-3:
                c=DARK if x in (0,w-1) else STONE
            else:
                base=CHAR if ((x//2+y)//36)%2 else INK
                if x%32==0 or y%32==0: base=DARK if base==INK else CHAR
                if (x+y)%23==0: base=(36,34,30)
                c=base
            img[y*w+x]=P(c)
    for x in range(4,w-4):
        img[5*w+x]=P(STONE)
        img[(h-6)*w+x]=P(STONE)
    for y in range(6,h-6):
        img[y*w+4]=P(DARK); img[y*w+w-5]=P(DARK)
    for x in range(w//2-28,w//2+28):
        if x%8<5: img[(h-2)*w+x]=P(RED)
    # subtle big compiler mark watermark on the right side
    draw_lzcc_logo(img,w,h,w-84,102,54)
    for y in range(102,156):
        for x in range(w-84,w-30):
            if img[y*w+x]!=P(INK) and img[y*w+x]!=P(CHAR):
                img[y*w+x]=P(DARK if ((x+y)%2) else CHAR)
    return img

enemy_prefixes=('POSS','SPOS','TROO','SARG','VILE','FATT','CPOS','HEAD','BOSS','BOS2','SKUL','SPID','BSPI','CYBR','PAIN','SSWV','KEEN','BBRN','BOSF','PLAY')

def make_enemy_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0 or w>320 or h>240: return olddata
    prefix=name[:4]
    frame=name[4] if len(name)>4 else 'A'
    rot=int(name[5]) if len(name)>5 and name[5].isdigit() else 1
    fi=ord(frame.upper())-65 if frame.isalpha() else 0
    if fi<0: fi=0
    phase=fi*0.82+rot*0.56
    img=[-1]*(w*h)
    def setp(x,y,c):
        if 0<=x<w and 0<=y<h: img[int(y)*w+int(x)]=P(c)
    def rect(x0,y0,x1,y1,c):
        for yy in range(int(min(y0,y1)),int(max(y0,y1))+1):
            for xx in range(int(min(x0,x1)),int(max(x0,x1))+1): setp(xx,yy,c)
    def ell(cx,cy,rx,ry,c):
        if rx<=0 or ry<=0: return
        for yy in range(int(cy-ry),int(cy+ry)+1):
            for xx in range(int(cx-rx),int(cx+rx)+1):
                if ((xx-cx)/rx)**2+((yy-cy)/ry)**2<=1.0: setp(xx,yy,c)
    def line(x0,y0,x1,y1,c,thick=1):
        draw_line(img,w,h,x0,y0,x1,y1,c,thick)
    def poly(pts,c,outline=INK,thick=2):
        pp=[(u*w,v*h) for u,v in pts]
        xs=[q[0] for q in pp]; ys=[q[1] for q in pp]
        for yy in range(max(0,int(min(ys))),min(h-1,int(max(ys))+1)):
            for xx in range(max(0,int(min(xs))),min(w-1,int(max(xs))+1)):
                inside=False; j=len(pp)-1; px=xx+0.5; py=yy+0.5
                for i in range(len(pp)):
                    xi,yi=pp[i]; xj,yj=pp[j]
                    if ((yi>py)!=(yj>py)) and (px < (xj-xi)*(py-yi)/(yj-yi+1e-9)+xi): inside=not inside
                    j=i
                if inside: setp(xx,yy,c)
        if outline is not None:
            for i in range(len(pp)):
                line(pp[i][0],pp[i][1],pp[(i+1)%len(pp)][0],pp[(i+1)%len(pp)][1],outline,thick)
    def shaded_ell(cx,cy,rx,ry,fill,shade=STONE,ol=INK):
        ell(cx,cy,rx+max(1,w*0.025),ry+max(1,h*0.015),ol)
        ell(cx,cy,rx,ry,fill)
        if rx>2:
            ell(cx-rx*0.25,cy-ry*0.28,rx*0.55,ry*0.45,LIGHT if fill==CREAM else shade)
            ell(cx+rx*0.35,cy+ry*0.25,rx*0.45,ry*0.50,shade)
    rnd=random.Random(hash_name(name))
    cx=w/2.0; bottom=h-1.0
    side=1 if rot in (1,2,8) else (-1 if rot in (4,5,6) else 0)
    back=(rot==5)

    if prefix=='PLAY': primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD
    elif prefix=='SPOS': primary=LIGHTSTONE; secondary=OLIVE; accent=GOLD; trim=BRIGHTRED
    elif prefix=='CPOS': primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD
    elif prefix=='TROO': primary=CREAM; secondary=CHAR; accent=GOLD; trim=BRIGHTRED
    elif prefix=='SARG': primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD
    elif prefix in ('SPID','BSPI'): primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD
    elif prefix in ('HEAD','SKUL'): primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD
    elif prefix in ('CYBR','BOSS','BOS2','BOSF','BBRN'): primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD
    elif prefix in ('FATT','MANF'): primary=LIGHTSTONE; secondary=CHAR; accent=GOLD; trim=BRIGHTRED
    elif prefix=='VILE': primary=CREAM; secondary=CHAR; accent=GOLD; trim=BRIGHTRED
    elif prefix=='PAIN': primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD
    else: primary=CREAM; secondary=CHAR; accent=BRIGHTRED; trim=GOLD

    fallen = fi>=7 and prefix not in ('SPID','BSPI','HEAD','SKUL','BOSF')
    if fallen:
        # collapsed android / mech wreckage
        ell(cx,bottom-h*0.14,w*0.34,h*0.14,INK)
        ell(cx-w*0.07,bottom-h*0.21,w*0.24,h*0.14,secondary)
        ell(cx-w*0.10,bottom-h*0.27,w*0.13,h*0.10,primary)
        line(cx+w*0.05,bottom-h*0.18,cx+w*0.30,bottom-h*0.06,STEEL,max(2,w*0.06))
        line(cx-w*0.18,bottom-h*0.09,cx-w*0.34,bottom-h*0.04,DARK,max(2,w*0.04))
        ell(cx-w*0.12,bottom-h*0.27,w*0.05,h*0.04,INK)
        rect(cx+w*0.10,bottom-h*0.12,cx+w*0.22,bottom-h*0.09,accent)
        for k in range(3):
            ell(cx-w*0.25+k*w*0.12,bottom-h*0.05,max(1,w*0.035),max(1,w*0.035),BRIGHTRED if k%2 else trim)
        return encode_patch(img,w,h,left,top)

    if prefix in ('HEAD','SKUL'):
        cy=h*0.46
        shaded_ell(cx,cy,w*0.28,h*0.30,primary,LIGHTSTONE)
        # side fins / sensors
        poly([(0.12,0.38),(0.28,0.30),(0.30,0.38),(0.15,0.47)],secondary,INK,2)
        poly([(0.88,0.38),(0.72,0.30),(0.70,0.38),(0.85,0.47)],secondary,INK,2)
        # faceplate and visor
        ell(cx,cy+h*0.02,w*0.20,h*0.22,LIGHT if prefix=='HEAD' else STONE)
        rect(cx-w*0.17,cy-h*0.04,cx+w*0.17,cy+h*0.05,INK)
        if not back:
            ell(cx-w*0.07,cy,w*0.04,h*0.035,accent)
            ell(cx+w*0.07,cy,w*0.04,h*0.035,BRIGHTRED)
            ell(cx+w*0.085,cy-h*0.005,w*0.014,h*0.014,CREAM)
        # jaw vents
        rect(cx-w*0.08,cy+h*0.12,cx+w*0.08,cy+h*0.15,INK)
        for k in range(3): rect(cx-w*0.06+k*w*0.05,cy+h*0.12,cx-w*0.04+k*w*0.05,cy+h*0.18,CREAM)
        # thruster flame below
        flame_h=h*0.18+abs(math.sin(phase))*h*0.05
        poly([(0.42,0.76),(0.58,0.76),(0.53,0.76+flame_h/h),(0.47,0.76+flame_h/h)],RED,outline=None)
        poly([(0.46,0.76),(0.54,0.76),(0.51,0.76+flame_h/h*0.65),(0.49,0.76+flame_h/h*0.65)],GOLD,outline=None)
        return encode_patch(img,w,h,left,top)

    if prefix in ('SPID','BSPI'):
        cy=h*0.45
        # legs radiating from body
        nlegs=6 if prefix=='BSPI' else 4
        for k in range(nlegs):
            sx=cx+w*((-0.32)+0.64*k/(nlegs-1))
            spread=(k/(nlegs-1)-0.5)*2
            swing=math.sin(phase+k*1.3)*w*0.05
            knee_x=sx+spread*w*0.20+swing; knee_y=h*0.72
            foot_x=sx+spread*w*0.34+swing*0.5; foot_y=bottom-h*0.02
            line(sx,cy+h*0.12*w/h,knee_x,knee_y,INK,max(2,w*0.05))
            line(knee_x,knee_y,foot_x,foot_y,secondary,max(2,w*0.045))
            ell(foot_x,foot_y,w*0.04,h*0.035,primary)
            ell(knee_x,knee_y,w*0.035,h*0.03,accent)
        shaded_ell(cx,cy,w*0.32,h*0.22,CREAM,LIGHTSTONE)
        poly([(0.32,0.36),(0.68,0.36),(0.74,0.52),(0.26,0.52)],CREAM,INK,2)
        ell(cx,cy-h*0.03,w*0.16,h*0.14,INK)
        if not back:
            ell(cx-w*0.06,cy-h*0.03,w*0.045,h*0.045,BRIGHTRED)
            ell(cx+w*0.06,cy-h*0.03,w*0.045,h*0.045,BRIGHTRED)
            ell(cx+w*0.075,cy-h*0.045,w*0.015,h*0.015,CREAM)
        rect(cx-w*0.05,cy+h*0.10,cx+w*0.05,cy+h*0.14,accent)
        return encode_patch(img,w,h,left,top)

    if prefix=='SARG':
        # hound / quadruped mech
        cy=bottom-h*0.40
        for k in range(4):
            sx=cx+w*((-0.24)+0.48*(k//1)*0.0)+w*((-0.22) if k<2 else 0.22 if k<4 else 0)
        legs=[(-0.22,-0.08),(-0.15,0.12),(0.17,0.10),(0.25,-0.06)]
        for k,(lx,ly) in enumerate(legs):
            swing=math.sin(phase+k*1.7)*w*0.065
            hx=cx+lx*w; hy=cy+h*0.10
            fx=hx+swing*0.5+(-w*0.05 if lx<0 else w*0.05); fy=bottom-h*0.02
            line(hx,hy,fx,fy,INK,max(2,w*0.065))
            line(hx,hy,fx,fy,secondary,max(1,w*0.04))
            ell(fx,fy,w*0.045,h*0.03,primary)
        shaded_ell(cx,cy,w*0.36,h*0.22,CREAM,LIGHTSTONE)
        poly([(0.23,0.42),(0.48,0.34),(0.53,0.52),(0.30,0.60)],primary,INK,2)
        # head and jaw
        poly([(0.55,0.36),(0.82,0.42),(0.86,0.54),(0.62,0.58)],CREAM,INK,2)
        poly([(0.62,0.54),(0.83,0.52),(0.78,0.63),(0.64,0.63)],INK,INK,1)
        for k in range(4):
            poly([(0.65+k*0.04,0.54),(0.67+k*0.04,0.47),(0.69+k*0.04,0.54)],CREAM,outline=None)
        if not back:
            rect(w*0.70,h*0.43,w*0.78,h*0.46,BRIGHTRED)
            ell(w*0.77,h*0.445,max(1,w*0.012),max(1,w*0.012),CREAM)
        # spine/tail antenna
        for k in range(4):
            poly([(0.34+k*0.07,0.35),(0.38+k*0.07,0.23),(0.43+k*0.07,0.34)],accent,INK,1)
        return encode_patch(img,w,h,left,top)

    if prefix in ('CYBR','BOSS','BOS2','BOSF','BBRN','FATT','MANF','PAIN','VILE'):
        # heavy / special chassis
        body_top=h*0.20 if prefix in ('CYBR','BOSS','BOS2','BOSF','BBRN') else h*0.25
        # legs
        leg_h=h*0.38
        for sgn in (-1,1):
            lx=cx+sgn*w*0.16; step=math.sin(phase+sgn)*w*0.04
            poly([(lx-w*0.11,h*0.64),(lx+w*0.11,h*0.64),(lx+w*0.09+step,bottom),(lx-w*0.10+step,bottom)],secondary,INK,2)
            rect(lx-w*0.08+step,bottom-h*0.10,lx+w*0.06+step,bottom-h*0.03,STEEL)
            rect(lx-w*0.05+step,bottom-h*0.08,lx+w*0.03+step,bottom-h*0.05,accent)
        # wide armoured torso
        poly([(0.18,body_top/h+0.10),(0.82,body_top/h+0.10),(0.90,0.56),(0.72,0.72),(0.28,0.72),(0.10,0.56)],primary,INK,3)
        poly([(0.28,body_top/h+0.16),(0.72,body_top/h+0.16),(0.78,0.52),(0.66,0.61),(0.34,0.61),(0.22,0.52)],LIGHTSTONE if primary==CREAM else STEEL,outline=None)
        # chest core
        shaded_ell(cx,h*0.48,w*0.15,h*0.11,INK)
        ell(cx,h*0.48,w*0.10,h*0.07,accent)
        ell(cx-w*0.02,h*0.46,w*0.045,h*0.035,trim)
        # shoulders
        for sgn in (-1,1):
            shaded_ell(cx+sgn*w*0.33,body_top/h*h+w*0.05,w*0.15,h*0.09,secondary,STEEL)
            rect(cx+sgn*w*0.33-w*0.05,body_top/h*h-w*0.01,cx+sgn*w*0.33+w*0.05,body_top/h*h+w*0.015,accent)
        # cannon arm
        poly([(0.74,0.38),(0.98,0.42),(0.98,0.55),(0.76,0.56)],CHAR,INK,2)
        rect(w*0.82,h*0.40,w*0.98,h*0.45,INK)
        if not back: rect(w*0.86,h*0.42,w*0.94,h*0.44,BRIGHTRED)
        # head
        hy=body_top+h*0.03
        if prefix in ('CYBR','BOSS','BOS2','BOSF','BBRN'):
            poly([(0.36,0.18),(0.64,0.18),(0.68,0.33),(0.32,0.33)],CREAM,INK,2)
            poly([(0.30,0.24),(0.14,0.10),(0.27,0.20),(0.36,0.22)],CREAM,INK,2)
            poly([(0.70,0.24),(0.86,0.10),(0.73,0.20),(0.64,0.22)],CREAM,INK,2)
            ell(cx,hy+h*0.02,w*0.15,h*0.11,INK)
            if not back:
                ell(cx-w*0.06,hy+h*0.02,w*0.045,h*0.04,BRIGHTRED)
                ell(cx+w*0.06,hy+h*0.02,w*0.045,h*0.04,BRIGHTRED)
                ell(cx+w*0.075,hy,w*0.015,h*0.015,CREAM)
            rect(cx-w*0.08,hy+h*0.11,cx+w*0.08,hy+h*0.14,INK)
        elif prefix=='VILE':
            shaded_ell(cx,h*0.18,w*0.13,h*0.10,CREAM,LIGHTSTONE)
            poly([(0.50,0.07),(0.44,0.15),(0.56,0.15)],GOLD,INK,1)
            rect(cx-w*0.08,h*0.17,cx+w*0.08,h*0.20,INK)
            ell(cx,h*0.185,w*0.03,h*0.02,BRIGHTRED)
            for k in (-1,1):
                line(cx+k*w*0.16,h*0.30,cx+k*w*0.42,h*0.62,CREAM,max(2,w*0.045))
                ell(cx+k*w*0.42,h*0.62,w*0.055,h*0.08,INK)
                ell(cx+k*w*0.42,h*0.62,w*0.03,h*0.04,BRIGHTRED)
        else:
            shaded_ell(cx,h*0.20,w*0.15,h*0.10,primary,LIGHTSTONE)
            rect(cx-w*0.11,h*0.19,cx+w*0.11,h*0.225,INK)
            if not back: ell(cx+w*0.06,h*0.205,w*0.04,h*0.025,accent)
        return encode_patch(img,w,h,left,top)

    # humanoid androids (POSS / SPOS / CPOS / TROO / PLAY / others)
    body_h=min(h*0.84,h-3); head_h=body_h*0.20; torso_h=body_h*0.34; leg_h=body_h*0.38
    body_top=bottom-body_h
    walk=math.sin(phase)*w*0.045
    hip_y=bottom-leg_h
    # legs with armored shin plates
    for sgn in (-1,1):
        lx=cx+sgn*w*0.095; step=walk*sgn
        line(lx,hip_y,lx+step,bottom-h*0.03,INK,max(2,w*0.14))
        line(lx,hip_y,lx+step,bottom-h*0.03,secondary,max(1,w*0.09))
        pa=lx+step*0.55
        rect(pa-w*0.045,hip_y+leg_h*0.35,pa+w*0.045,hip_y+leg_h*0.78,primary)
        rect(pa-w*0.04,bottom-h*0.10,pa+w*0.055,bottom-h*0.02,STEEL)
        rect(pa-w*0.04,bottom-h*0.10,pa+w*0.02,bottom-h*0.08,accent)
    # torso/chest armor with outline
    poly([(0.28,body_top/ h*0.0+0.0) if False else (0.25,0.32),(0.75,0.32),(0.72,0.58),(0.28,0.58)],secondary,INK,2)
    poly([(0.30,0.34),(0.70,0.34),(0.65,0.53),(0.35,0.53)],primary,INK,2)
    poly([(0.37,0.35),(0.63,0.35),(0.60,0.48),(0.40,0.48)],LIGHTSTONE if primary==CREAM else STEEL,outline=None)
    rect(w*0.47,h*0.37,w*0.53,h*0.51,INK)
    rect(w*0.485,h*0.39,w*0.515,h*0.49,accent)
    # belt / hip armor
    rect(w*0.29,h*0.55,w*0.71,h*0.60,INK)
    for k in range(4): rect(w*(0.34+k*0.085),h*0.56,w*(0.38+k*0.085),h*0.585,trim if k%2 else STEEL)
    # arms and weapons
    if prefix in ('SPOS','CPOS'):
        # shoulder pauldrons and big gun arm
        for sgn in (-1,1):
            shaded_ell(cx+sgn*w*0.27,body_top+head_h+torso_h*0.12,w*0.11,h*0.075,primary,STEEL)
        arm_y=body_top+head_h+torso_h*0.45
        if prefix=='CPOS':
            line(cx+w*0.06,arm_y,cx+w*0.30,arm_y+h*0.10,INK,max(2,w*0.14))
            line(cx+w*0.06,arm_y,cx+w*0.30,arm_y+h*0.10,STEEL,max(1,w*0.09))
            for k in range(3): rect(w*(0.28+k*0.035),arm_y+h*0.08,w*(0.31+k*0.035),arm_y+h*0.14,INK)
        else:
            line(cx+w*0.04,arm_y,cx+w*0.30,arm_y+h*0.06,INK,max(2,w*0.13))
            line(cx+w*0.04,arm_y,cx+w*0.30,arm_y+h*0.06,CHAR,max(1,w*0.08))
            poly([(0.66,0.42),(0.94,0.44),(0.96,0.50),(0.68,0.52)],CHAR,INK,2)
            rect(w*0.72,h*0.445,w*0.90,h*0.465,PALE)
            rect(w*0.64,h*0.48,w*0.72,h*0.54,DARK)
        ell((0.80 if prefix=='SPOS' else 0.90)*w,(0.44 if prefix=='SPOS' else 0.42)*h,w*0.05,h*0.035,accent)
    else:
        # TROO/basic claws or sidearm
        for sgn in (-1,1):
            sx=cx+sgn*w*0.26; sy=body_top+head_h+torso_h*0.18
            swing=math.sin(phase+sgn)*w*0.035
            ex=sx+sgn*w*0.08+swing; ey=hip_y-torso_h*0.14
            line(sx,sy,ex,ey,INK,max(2,w*0.12))
            line(sx,sy,ex,ey,primary if prefix=='PLAY' else CREAM,max(1,w*0.075))
            if prefix=='TROO':
                for k in (-1,0,1):
                    line(ex,ey,ex+k*w*0.04,ey+h*0.055,INK,max(1,w*0.035))
                    line(ex,ey,ex+k*w*0.04,ey+h*0.055,CREAM,1)
            else:
                ell(ex,ey,w*0.06,h*0.05,secondary)
                if prefix=='PLAY' and sgn>0:
                    line(ex,ey,ex-w*0.04,ey-h*0.10,CHAR,max(2,w*0.065))
                    line(ex,ey,ex-w*0.04,ey-h*0.10,DARK,max(1,w*0.04))
                elif sgn>0:
                    line(ex,ey,ex-w*0.02,ey-h*0.10,CHAR,max(2,w*0.065))
                    line(ex,ey,ex-w*0.02,ey-h*0.10,DARK,max(1,w*0.04))
    # head: smaller, cleaner, white bob + black blindfold
    hx=cx+(side*w*0.018 if side else math.sin(phase*0.5)*w*0.008)
    hy=body_top+head_h*0.43
    hrx=max(2,w*0.145); hry=max(2,head_h*0.40)
    shaded_ell(hx,hy,hrx*1.22,hry*1.26,primary if prefix not in ('TROO','SPOS') else primary,STEEL if prefix!='PLAY' else STONE)
    if prefix in ('POSS','SPOS','CPOS','PLAY'):
        shaded_ell(hx,hy,hrx*1.12,hry*1.18,LIGHT,WHITE)
        ell(hx+hx*0,hx*0+hy+hry*0.12,hrx,hry,CREAM)
        if prefix=='SPOS':
            poly([(0.34,0.18),(0.66,0.18),(0.72,0.30),(0.28,0.30)],primary,INK,2)
            ell(hx,hy-hry*0.52,hrx*0.85,hry*0.22,primary)
        if not back:
            rect(hx-hrx*0.92,hy-hry*0.14,hx+hrx*0.92,hy+hry*0.24,INK)
            ell(hx+hrx*0.35,hy+hry*0.03,max(1,w*0.025),max(1,w*0.022),accent)
            ell(hx+hrx*0.40,hy,max(1,w*0.010),max(1,w*0.010),CREAM)
            rect(hx-hrx*0.16,hy+hry*0.42,hx+hrx*0.16,hy+hry*0.52,DARK)
        # hair side locks
        ell(hx-hrx*1.05,hy+hry*0.05,hrx*0.27,hry*0.72,LIGHT)
        ell(hx+hrx*1.05,hy+hry*0.05,hrx*0.27,hry*0.72,LIGHT)
    else:
        # TROO stalker: dark angular helm with amber visor, antennae, face mask
        poly([(0.30,0.20),(0.70,0.20),(0.78,0.34),(0.62,0.44),(0.38,0.44),(0.22,0.34)],DARK,INK,2)
        poly([(0.30,0.20),(0.70,0.20),(0.64,0.28),(0.36,0.28)],CHAR,outline=None)
        if not back:
            rect(hx-hrx*0.82,hy-hry*0.12,hx+hrx*0.82,hy+hry*0.18,INK)
            ell(hx-hrx*0.35,hy+hry*0.02,max(1,w*0.03),max(1,w*0.025),accent)
            ell(hx+hrx*0.35,hy+hry*0.02,max(1,w*0.03),max(1,w*0.025),accent)
            ell(hx+hrx*0.40,hy,max(1,w*0.012),max(1,w*0.012),CREAM)
        # orange antenna crest
        for sgn in (-1,1):
            poly([(0.5+sgn*0.20,0.20),(0.5+sgn*0.30,0.06),(0.5+sgn*0.15,0.16)],GOLD,INK,1)
            ell((0.5+sgn*0.30)*w,0.06*h,max(1,w*0.035),max(1,w*0.035),BRIGHTRED)
        # jaw mask
        poly([(0.40,0.34),(0.60,0.34),(0.57,0.44),(0.43,0.44)],INK,INK,1)
        for k in range(3): rect(hx-hrx*0.22+k*hrx*0.20,hy+hry*0.28,hx-hrx*0.12+k*hrx*0.20,hy+hry*0.43,CREAM)
    return encode_patch(img,w,h,left,top)

# ---------- remaining sprites (items, decorations, FX) ----------
FX_PREFIXES={'PUFF','BLUD','IFOG','TFOG','PLSE','PLSS','BAL1','BAL2','BAL7','APLS','MISL','BFS1','BFE1','BFE2','BEXP','SHT?','FIR?'}
ITEM_KINDS={
    'AMMO':'ammo','CLIP':'ammo','SBOX':'ammo','SHEL':'shell','ROCK':'rocket','CELL':'cell','CELP':'cell','APBX':'ammo','BPAK':'backpack',
    'STIM':'medkit','MEDI':'medkit','ARM1':'armor','ARM2':'armor','SUIT':'suit','BON1':'bonus','BON2':'bonus','SOUL':'soul',
    'BKEY':'card','RKEY':'card','YKEY':'card','BSKU':'keymod','RSKU':'keymod','YSKU':'keymod',
    'PIST':'weapon','SHOT':'weapon','MGUN':'weapon','LAUN':'weapon','PLAS':'weapon','CSAW':'weapon','BFUG':'weapon',
    'BROK':'crate','PSTR':'crate','PMAP':'crate','PINS':'crate','PINV':'crate','PVIS':'crate','PLYC':'crate','FSKU':'crate',
}
TREE_PREFIXES={'TRE1','TRE2'}
COLUMN_PREFIXES={'COLU'}
GLOW_PREFIXES={'TBLU','TGRN','TRED','SMBT','SMGT','SMRT','POL1','POL2','POL3','POL4','POL5','POL6'}
POT_PREFIXES={'CAND','CBRA','FCAN'}
FLOWER_PREFIXES={'COL1','COL2','COL3','COL4','COL5','COL6'}

def make_misc_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0 or w>320 or h>240 or len(olddata) < 8:
        return olddata if olddata else encode_patch([-1],1,1)
    prefix=name[:4].upper()
    frame=name[4] if len(name)>4 else 'A'
    img=[-1]*(w*h)
    rnd=random.Random(hash_name(name))
    def setp(x,y,c):
        if 0<=x<w and 0<=y<h: img[int(y)*w+int(x)]=P(c)
    def rect(x0,y0,x1,y1,c):
        for yy in range(int(y0),int(y1)+1):
            for xx in range(int(x0),int(x1)+1): setp(xx,yy,c)
    def ell(cx,cy,rx,ry,c):
        if rx<=0 or ry<=0: return
        for yy in range(int(cy-ry),int(cy+ry)+1):
            for xx in range(int(cx-rx),int(cx+rx)+1):
                dx=(xx-cx)/rx; dy=(yy-cy)/ry
                if dx*dx+dy*dy<=1.0: setp(xx,yy,c)
    def line(x0,y0,x1,y1,c,thick=1):
        draw_line(img,w,h,x0,y0,x1,y1,c,thick)
    def petal_cluster(cx,cy,r,main,center):
        for k in range(5):
            a=k*math.tau/5.0
            ell(cx+math.cos(a)*r*0.55,cy+math.sin(a)*r*0.55,r*0.55,r*0.48,main)
        ell(cx,cy,r*0.36,r*0.36,center)

    if prefix in TREE_PREFIXES:
        big=(prefix=='TRE2')
        base_y=h-1
        trunk_cols=(INK,CHAR,DARK) if not big else (INK,CHAR,DARK)
        line(w*0.5,base_y,w*0.48,h*0.42,CHAR,max(2,w//14))
        line(w*0.49,base_y,w*0.48,h*0.42,STONE,max(1,w//24))
        for k,(bx,by) in enumerate(((0.30,0.52),(0.70,0.50),(0.42,0.36),(0.62,0.34))):
            line(w*0.49,h*0.48,bx*w,by*h,CHAR,max(1,w//22))
        canopy=[(0.28,0.34,0.23,0.18),(0.50,0.24,0.28,0.22),(0.72,0.33,0.23,0.18),(0.40,0.47,0.20,0.14),(0.62,0.45,0.21,0.15)]
        for cx,cy,rx,ry in canopy:
            ell(cx*w,cy*h,rx*w,ry*h,MOSS)
            ell(cx*w-w*0.02,cy*h-h*0.02,rx*w*0.82,ry*h*0.78,(132,148,104))
        blossom_main=CREAM if not big else PALE
        accent=RED if not big else BRIGHTRED
        for i in range(26 if not big else 40):
            bx=(0.16+0.68*rnd.random())*w
            by=(0.10+0.46*rnd.random())*h
            col=blossom_main if i%3 else LIGHT
            ell(bx,by,max(1,w*0.025),max(1,w*0.025),col)
            if i%5==0: setp(bx,by,accent)
        for k in range(4 if not big else 7):
            bx=(0.22+0.56*rnd.random())*w; by=(0.55+0.22*rnd.random())*h
            line(bx,by,bx-2,by+h*0.10,(86,112,76))
            ell(bx-2,by+h*0.10,max(1,w*0.022),max(1,w*0.022),accent if k%2 else GOLD)
        for k in range(5):
            fx=(0.23+0.54*rnd.random())*w
            line(fx,h*0.92,fx-1,h*0.81,MOSS,1)
            ell(fx-1,h*0.80,max(1,w*0.030),max(1,h*0.018),LIGHT if k%2 else accent)
        return encode_patch(img,w,h,left,top)

    if prefix in COLUMN_PREFIXES:
        cx=w//2; cw=max(3,int(w*0.46)); base_y=h-1
        rect(cx-cw//2,h*0.10,cx+cw//2,h*0.90,CREAM)
        rect(cx-cw//2,h*0.10,cx-cw//2+max(1,cw//4),h*0.90,LIGHTSTONE)
        rect(cx+cw//2-max(1,cw//4),h*0.10,cx+cw//2,h*0.90,STONE)
        rect(cx-cw//2-2,h*0.06,cx+cw//2+2,h*0.13,CREAM)
        rect(cx-cw//2-2,h*0.87,cx+cw//2+2,h*0.95,CREAM)
        for y in range(int(h*0.12),int(h*0.88)):
            x=int(cx + math.sin(y*0.18)*cw*0.55)
            setp(x,y,(84,112,74))
            if y%5==0: setp(x+1,y,(122,146,96))
            if y%11==0:
                col=CREAM if (y//11)%3 else (RED if (y//11)%2 else GOLD)
                ell(x-1 if (y//22)%2 else x+1,y,max(1,w*0.055),max(1,w*0.045),col)
        for y in range(int(h*0.80),h):
            for x in range(int(cx-cw//2),int(cx+cw//2)+1):
                if (x+y)%5==0: setp(x,y,(84,112,74))
        return encode_patch(img,w,h,left,top)

    if prefix in FLOWER_PREFIXES:
        vh=min(h,max(11,int(w*1.02))); base_y=h-1; vtop=base_y-vh+1; cx=w/2.0
        ell(cx,base_y-w*0.06,max(3,w*0.30),max(2,vh*0.18),(84,112,74))
        for k in range(3):
            sx=cx+(k-1)*w*0.22
            line(sx,base_y,sx+(k-1)*w*0.10,vtop+vh*0.34,(82,110,70),max(1,w//18))
            ell(sx+(k-1)*w*0.10,vtop+vh*0.30,max(1,w*0.08),max(1,vh*0.18),(102,128,82))
        for k in range(4):
            fx=cx+(k-1.5)*w*0.17
            fy=vtop+vh*(0.30 if k%2 else 0.20)
            petal_cluster(fx,fy,max(2,w*0.10),CREAM if k%2 else LIGHT,RED if k%3 else GOLD)
        return encode_patch(img,w,h,left,top)

    if prefix in GLOW_PREFIXES:
        phase=(ord(frame)-65) if frame.isalpha() else 0
        color={'TBLU':BLUE,'SMBT':BLUE,'TGRN':MOSS,'SMGT':MOSS,'TRED':BRIGHTRED,'SMRT':BRIGHTRED}.get(prefix,GOLD)
        if prefix.startswith('POL'): color=GOLD if prefix in ('POL1','POL2','POL3') else BRIGHTRED
        vh=min(h,max(11,int(w*1.15))); base_y=h-1; vtop=base_y-vh+1; cx=w/2.0
        ell(cx,base_y-max(1,vh*0.08),max(2,w*0.28),max(2,vh*0.14),(78,104,68))
        for side in (-1,1):
            line(cx,base_y,cx+side*w*0.24,base_y-vh*0.30,(88,114,74),max(1,w//20))
            ell(cx+side*w*0.25,base_y-vh*0.34,max(1,w*0.11),max(1,vh*0.13),(104,130,82))
        r=max(2,min(w*0.16,vh*0.22))
        cy=vtop+vh*0.42
        for k in range(5):
            a=k*math.tau/5+phase*0.45
            ell(cx+math.cos(a)*r*0.75,cy+math.sin(a)*r*0.65,max(1,r*0.55),max(1,r*0.5),color)
        ell(cx,cy,max(1,r*0.62),max(1,r*0.62),CREAM if prefix.startswith('POL') else LIGHT)
        ell(cx,cy,max(1,r*0.28),max(1,r*0.28),GOLD if color!=GOLD else CREAM)
        return encode_patch(img,w,h,left,top)

    if prefix in POT_PREFIXES:
        vh=min(h,max(10,int(w*1.15))); base_y=h-1; vtop=base_y-vh+1
        pot_w=max(5,int(w*0.58)); pot_h=max(3,int(vh*0.30)); px=w//2-pot_w//2; py=base_y-pot_h
        rect(px,py,px+pot_w,base_y,CHAR)
        rect(px+1,py+1,px+pot_w-1,base_y-1,DARK)
        rect(px,py,px+pot_w,py+1,STONE)
        if prefix=='FCAN':
            rect(px+1,py+1,px+pot_w-1,py+max(2,int(vh*0.16)),MOSS)
        stems=3 if prefix=='CBRA' else 1
        for k in range(stems):
            sx=w//2+(k-(stems-1)/2)*w*0.20
            top_y=vtop+vh*0.14+(abs(k-(stems-1)/2))*vh*0.08
            line(sx,py,sx,top_y,(80,110,68),max(1,w//18))
            ly=min(py-1,base_y-vh*0.34)
            line(sx,py,sx-w*0.12,ly,(98,124,78),max(1,w//22))
            ell(sx-w*0.13,ly-1,max(1,w*0.12),max(1,vh*0.12),(104,130,82))
            petal_cluster(sx,top_y,max(2,w*0.115),CREAM if (k%2==0) else LIGHT,RED if k%3 else GOLD)
        if prefix in ('CAND','FCAN'):
            petal_cluster(w*0.67,base_y-vh*0.30,max(2,w*0.09),CREAM,GOLD)
        return encode_patch(img,w,h,left,top)

    if prefix in ITEM_KINDS:
        kind=ITEM_KINDS[prefix]
        cx=w/2.0; by=h-1
        if kind=='ammo' or kind=='shell' or kind=='rocket' or kind=='cell' or kind=='backpack':
            cols={'ammo':(AMBER,GOLD,CREAM),'shell':(RED,BRIGHTRED,GOLD),'rocket':(OLIVE,MOSS,GOLD),'cell':(BLUE,PALE,WHITE),'backpack':(DARK,STONE,GOLD)}[kind]
            r=min(w,h)*0.28
            if kind=='backpack':
                bw=max(6,int(w*0.64)); bh=max(5,int(h*0.50)); x0=(w-bw)//2; y0=by-bh
                rect(x0,y0,x0+bw,by,DARK); rect(x0+1,y0+1,x0+bw-1,by-1,CHAR)
                rect(x0+bw*0.15,y0+bh*0.25,x0+bw*0.48,y0+bh*0.75,STONE)
                rect(x0+bw*0.52,y0+bh*0.25,x0+bw*0.85,y0+bh*0.75,STONE)
                rect(x0+bw*0.44,by-bh*0.45,x0+bw*0.56,by-h*0.12,BRIGHTRED)
            else:
                # glowing blade-shard crystals
                for k,(ox,oy,ah) in enumerate(((-0.55,0.10,0.78),(0.0,-0.10,1.05),(0.55,0.06,0.72))):
                    bx=cx+ox*r; tipy=by-r*ah; wbase=r*0.35
                    rect(bx-wbase,by-r*0.14,bx+wbase,by,INK)
                    ell(bx,by-r*0.08,wbase*1.25,max(2,r*0.18),DARK)
                    rect(bx-wbase*0.55,by-r*0.22,bx+wbase*0.55,by-r*0.08,STONE)
                    line(bx,by-r*0.10,bx,tipy,INK,max(2,wbase*1.4))
                    line(bx,by-r*0.12,bx,tipy,cols[0],max(1,wbase*1.0))
                    line(bx-wbase*0.25,by-r*0.20,bx-wbase*0.15,tipy+r*0.15,cols[2],max(1,wbase*0.45))
                    for j in range(3):
                        setp(bx,by-r*(0.35+j*0.16),cols[1] if j%2 else cols[2])
        elif kind=='medkit':
            bw=max(6,int(w*0.68)); bh=max(6,int(h*0.55)); x0=(w-bw)/2; y0=by-bh
            rect(x0,y0,x0+bw,by,CREAM); rect(x0+1,y0+1,x0+bw-1,by-1,LIGHT)
            rect(x0,by-1,x0+bw,by,DARK); rect(x0,bh*0.25,x0+bw,bh*0.34,RED)
            rect(cx-bw*0.08,y0+bh*0.2,cx+bw*0.08,by-bh*0.22,RED)
            rect(cx-bw*0.25,y0+bh*0.42,cx+bw*0.25,y0+bh*0.58,RED)
        elif kind=='armor' or kind=='suit':
            bw=min(w-2,max(6,int(w*0.68))); bh=min(h-2,max(6,int(h*0.72))); x0=(w-bw)/2; y0=by-bh
            if kind=='suit':
                ell(w/2,y0+bh*0.28,bw*0.30,bh*0.25,CREAM)
                ell(w/2,y0+bh*0.30,bw*0.20,bh*0.14,INK)
                rect(x0+bw*0.18,y0+bh*0.45,x0+bw*0.82,by,OLIVE)
                rect(x0+bw*0.26,y0+bh*0.5,x0+bw*0.38,by-2,CREAM)
                rect(x0+bw*0.62,y0+bh*0.5,x0+bw*0.74,by-2,CREAM)
                rect(w/2-1,y0+bh*0.52,w/2+1,by-2,AMBER)
            else:
                col=OLIVE if prefix=='ARM1' else STEEL
                rect(x0+bw*0.16,y0+bh*0.18,x0+bw*0.84,by,col)
                rect(x0+bw*0.30,y0+bh*0.08,x0+bw*0.70,y0+bh*0.30,col)
                rect(x0+bw*0.30,y0+bh*0.24,x0+bw*0.42,by-2,CREAM)
                rect(x0+bw*0.58,y0+bh*0.24,x0+bw*0.70,by-2,CREAM)
                rect(w/2-bw*0.04,y0+bh*0.34,w/2+bw*0.04,by-2,RED)
                rect(x0+bw*0.15,y0+bh*0.50,x0+bw*0.85,y0+bh*0.58,DARK)
        elif kind in ('bonus','soul'):
            r=min(w,h)*0.34 if kind=='bonus' else min(w,h)*0.42
            col=(PALE,CREAM,GOLD) if prefix!='BON2' else (BLUE,PALE,LIGHT)
            if prefix=='SOUL': col=(LIGHT,CREAM,BRIGHTRED)
            ell(cx,by-r*0.9,r,r,col[0])
            ell(cx,by-r*0.9,r*0.74,r*0.74,col[1])
            ell(cx,by-r*0.9,r*0.38,r*0.38,col[2])
            for k in range(6):
                a=k*math.tau/6
                setp(cx+math.cos(a)*r*0.92,by-r*0.9+math.sin(a)*r*0.92,CREAM)
        elif kind in ('card','keymod'):
            keyc={'BKEY':BLUE,'RKEY':BRIGHTRED,'YKEY':GOLD,'BSKU':BLUE,'RSKU':BRIGHTRED,'YSKU':GOLD}[prefix]
            if kind=='card':
                bw=max(6,int(w*0.72)); bh=max(5,int(h*0.55)); x0=(w-bw)/2; y0=by-bh
                rect(x0,y0,x0+bw,by,INK); rect(x0+1,y0+1,x0+bw-1,by-1,keyc)
                rect(x0+bw*0.15,y0+bh*0.25,x0+bw*0.55,y0+bh*0.42,CREAM)
                rect(x0+bw*0.15,y0+bh*0.55,x0+bw*0.42,y0+bh*0.66,INK)
            else:
                r=max(3,min(w,h)*0.32)
                ell(cx,by-r*1.15,r*0.78,r,keyc)
                ell(cx,by-r*1.25,r*0.62,r*0.68,LIGHT)
                rect(cx-r*0.45,by-r*1.25,cx+r*0.45,by-r*1.05,INK)
                setp(cx+r*0.18,by-r*1.08,keyc)
        else:  # sword pickup
            cols={'PIST':(STEEL,PALE,BRIGHTRED),'SHOT':(STEEL,CREAM,GOLD),'MGUN':(STEEL,PALE,BRIGHTRED),
                  'LAUN':(STEEL,CREAM,BRIGHTRED),'PLAS':(STEEL,PALE,GOLD),'CSAW':(STEEL,PALE,BRIGHTRED),
                  'BFUG':(STEEL,CREAM,BRIGHTRED)}.get(prefix,(STEEL,PALE,GOLD))
            blade,hi,accent=cols
            bw=min(w-2,max(8,int(w*0.82))); bh=min(h-2,max(7,int(h*0.82)))
            x0=(w-bw)/2; y0=by-bh
            cx0=x0+bw*0.25; cy0=by-bh*0.18
            tx=x0+bw*0.78; ty=y0+bh*0.10
            thick=max(3,int(min(w,h)*0.14))
            if prefix=='MGUN':
                line(x0+bw*0.18,by-bh*0.12,tx-bw*0.12,ty+bh*0.12,INK,thick+1)
                line(x0+bw*0.18,by-bh*0.12,tx-bw*0.12,ty+bh*0.12,blade,thick-1)
                line(x0+bw*0.24,by-bh*0.20,tx-bw*0.08,ty+bh*0.04,hi,1)
                line(x0+bw*0.10,by-bh*0.22,tx-bw*0.20,ty+bh*0.22,INK,thick+1)
                line(x0+bw*0.10,by-bh*0.22,tx-bw*0.20,ty+bh*0.22,blade,thick-1)
                line(x0+bw*0.16,by-bh*0.30,tx-bw*0.16,ty+bh*0.14,hi,1)
            elif prefix in ('SHOT','LAUN','BFUG'):
                wmul={'SHOT':1.35,'LAUN':1.2,'BFUG':1.65}[prefix]
                line(cx0,cy0,tx,ty,INK,thick*wmul+2)
                line(cx0,cy0,tx,ty,blade,thick*wmul)
                line(cx0-bw*0.03,cy0-bh*0.05,tx-bw*0.02,ty+bh*0.04,hi,max(1,thick*0.55))
                line(cx0+bw*0.02,cy0+bh*0.02,tx+bw*0.02,ty-bh*0.02,accent,max(1,thick*0.28))
            else:
                line(cx0,cy0,tx,ty,INK,thick+2)
                line(cx0,cy0,tx,ty,blade,thick)
                line(cx0-bw*0.02,cy0-bh*0.04,tx-bw*0.02,ty+bh*0.03,hi,max(1,thick*0.48))
                line(cx0+bw*0.02,cy0+bh*0.02,tx+bw*0.02,ty-bh*0.02,accent,max(1,thick*0.22))
            # hilt and guard near lower-left
            hx=x0+bw*0.20; hy=by-bh*0.12
            gx1=hx-bh*0.22; gy1=by-bh*0.02; gx2=hx+bh*0.20; gy2=by-bh*0.30
            line(gx1,gy1,gx2,gy2,INK,4); line(gx1,gy1,gx2,gy2,GOLD,2)
            line(hx,hy,hx-bw*0.14,hy-bh*0.12,INK,max(3,int(thick*0.8)))
            line(hx,hy,hx-bw*0.14,hy-bh*0.12,DARK,max(2,int(thick*0.5)))
            ell(hx-bw*0.14,hy-bh*0.12,max(2,thick*0.45),max(2,thick*0.45),GOLD)
            ell(hx,hy,max(1,thick*0.4),max(1,thick*0.4),accent)
        return encode_patch(img,w,h,left,top)

    if prefix=='BAR1':
        bw=min(w-2,max(8,int(w*0.68))); x0=(w-bw)//2; mid=x0+bw/2.0
        ell(mid,h*0.50,bw*0.52,h*0.50,DARK)
        rect(x0,h*0.18,x0+bw,h*0.88,CHAR)
        ell(mid,h*0.18,bw/2,h*0.12,LIGHTSTONE)
        ell(mid,h*0.18,bw/2*0.8,h*0.09,DARK)
        rect(x0,h*0.32,x0+bw,h*0.36,INK); rect(x0,h*0.68,x0+bw,h*0.72,INK)
        rect(x0+2,h*0.42,x0+bw-2,h*0.60,CREAM)
        ell(mid,h*0.51,bw*0.24,h*0.16,RED)
        ell(mid,h*0.51,bw*0.12,h*0.09,BRIGHTRED)
        for x in range(x0+2,x0+bw-1,4):
            if ((x-x0)//4)%2==0:
                setp(x,h*0.24,GOLD); setp(x+1,h*0.24,INK)
        return encode_patch(img,w,h,left,top)

    if prefix in FX_PREFIXES or prefix in ('BEXP','BAL1','BAL2','BAL7','APLS','MISL','BFS1','BFE1','BFE2','BLUD','PUFF','IFOG','TFOG','PLSE','PLSS'):
        phase=ord(frame)-65 if frame.isalpha() else 0
        cx=w/2.0; cy=h/2.0; r=min(w,h)*0.42
        if prefix in ('APLS','PLSE','PLSS','BFS1','BFE1','BFE2'):
            cols=(BLUE,PALE,CREAM)
        elif prefix in ('BLUD','TFOG'):
            cols=(DARK,BRIGHTRED,CREAM if prefix=='TFOG' else RED)
        elif prefix in ('IFOG',):
            cols=(STEEL,PALE,CREAM)
        elif prefix in ('PUFF',):
            cols=(CHAR,STONE,LIGHTSTONE)
        elif prefix in ('BLUD',):
            cols=(RED,BRIGHTRED,CREAM)
        else:
            cols=(RED,BRIGHTRED,GOLD)
        def arc(cx,cy,rad,thick,a0,a1,col,steps=14):
            prev=None
            for k in range(steps):
                a=a0+(a1-a0)*k/(steps-1)
                p=(cx+math.cos(a)*rad,cy+math.sin(a)*rad)
                if prev is not None: line(prev[0],prev[1],p[0],p[1],col,max(1,int(thick)))
                prev=p
        if prefix in ('MISL','BFS1','APLS'):
            cols=st_cols=(GOLD,CREAM,WHITE) if prefix=='BFS1' else ((BRIGHTRED,GOLD,CREAM) if prefix=='MISL' else (PALE,GOLD,WHITE))
            if prefix=='MISL':
                line(w*0.18,h*0.72,w*0.82,h*0.28,INK,max(4,int(min(w,h)*0.15)))
                line(w*0.19,h*0.71,w*0.81,h*0.29,STEEL,max(3,int(min(w,h)*0.10)))
                line(w*0.22,h*0.67,w*0.78,h*0.31,PALE,2)
                line(w*0.20,h*0.70,w*0.50,h*0.50,GOLD,2)
                arc(w*0.46,h*0.52,min(w,h)*0.42,max(2,min(w,h)*0.08),-0.9,0.8,cols[0])
                arc(w*0.46,h*0.52,min(w,h)*0.36,max(2,min(w,h)*0.05),-0.8,0.7,cols[1])
            else:
                rr=min(w,h)*0.34
                arc(cx-w*0.05,cy,rr,max(2,min(w,h)*0.13),-1.15,1.15,cols[0])
                arc(cx-w*0.05,cy,rr*0.86,max(2,min(w,h)*0.09),-1.0,1.0,cols[1])
                arc(cx-w*0.05,cy,rr*0.68,max(2,min(w,h)*0.045),-0.8,0.8,cols[2])
                for k in range(4):
                    a=-0.8+0.55*k
                    setp(cx-w*0.05+math.cos(a)*rr*1.06,cy+math.sin(a)*rr*1.06,cols[2])
        elif prefix in ('PUFF','PLSE','PLSS'):
            cols=(CREAM,GOLD,WHITE) if prefix!='PUFF' else (LIGHTSTONE,CREAM,BRIGHTRED)
            for ang in (-0.7,0.7,0.0):
                dx=math.cos(ang)*r*0.85; dy=math.sin(ang)*r*0.85
                line(cx-dx,cy-dy,cx+dx,cy+dy,cols[0],max(1,min(w,h)*0.09))
                line(cx-dx*0.7,cy-dy*0.7,cx+dx*0.7,cy+dy*0.7,cols[1],max(1,min(w,h)*0.05))
            ell(cx,cy,max(1,r*0.25),max(1,r*0.25),cols[2])
        elif prefix in ('BEXP','RXPLOD'):
            for k in range(10):
                a=k*math.tau/10+phase*0.4
                ell(cx+math.cos(a)*r*0.7,cy+math.sin(a)*r*0.7,r*0.26,r*0.26,GOLD if k%2 else CREAM)
            ell(cx,cy,r*0.72,r*0.72,BRIGHTRED)
            ell(cx,cy,r*0.45,r*0.45,CREAM)
            ell(cx,cy,r*0.22,r*0.22,GOLD)
        elif prefix in ('PUFF','IFOG','TFOG'):
            for k in range(4):
                a=k*math.tau/4+phase*0.3
                rr=r*(0.45+0.08*phase)
                ell(cx+math.cos(a)*r*0.25,cy+math.sin(a)*r*0.25,rr,rr*0.8,cols[k%3])
        elif prefix in ('BLUD',):
            for _ in range(10):
                xx=cx+rnd.uniform(-r,r)*0.7; yy=cy+rnd.uniform(-r,r)*0.7
                ell(xx,yy,rnd.uniform(1,max(1,w*0.08)),rnd.uniform(1,max(1,h*0.08)),cols[rnd.randrange(3)])
        else:
            ell(cx,cy,r,r*0.85,cols[0])
            ell(cx-w*0.05,cy-h*0.05,r*0.70,r*0.62,cols[1])
            ell(cx-w*0.10,cy-h*0.10,r*0.34,r*0.30,cols[2])
        return encode_patch(img,w,h,left,top)

    if prefix=='CEYE':
        cx=w/2.0; cy=h/2.0; r=min(w,h)*0.40
        for k in range(5):
            a=k*math.tau/5
            ell(cx+math.cos(a)*r*0.65,cy+math.sin(a)*r*0.65,r*0.36,r*0.32,CREAM)
        ell(cx,cy,r,r*0.9,LIGHT)
        ell(cx,cy,r*0.55,r*0.55,INK)
        ell(cx+r*0.18,cy-r*0.05,r*0.20,r*0.20,BRIGHTRED)
        setp(cx+r*0.26,cy-r*0.08,CREAM)
        return encode_patch(img,w,h,left,top)

    if prefix.startswith('GOR'):
        cx=w/2.0; by=h-1
        ell(cx,by-h*0.18,w*0.34,h*0.18,INK)
        ell(cx-w*0.08,by-h*0.28,w*0.20,h*0.16,CHAR)
        rect(cx-w*0.12,by-h*0.36,cx+w*0.10,by-h*0.30,CREAM)
        rect(cx-w*0.04,by-h*0.34,cx+w*0.02,by-h*0.32,BRIGHTRED)
        line(cx+w*0.05,by-h*0.23,cx+w*0.30,by-h*0.05,STEEL,max(2,w*0.07))
        for k in range(3):
            ell(cx-w*0.22+k*w*0.14,by-h*0.08,max(1,w*0.045),max(1,w*0.045),BRIGHTRED if k else DARK)
        return encode_patch(img,w,h,left,top)

    # generic themed trinket / planter so no Freedoom sprite prefix remains untouched
    cx=w/2.0; by=h-1; r=min(w,h)*0.36
    ell(cx,by-r*0.8,r,r,(CHAR if rnd.random()<0.5 else MOSS))
    ell(cx,by-r*0.9,r*0.68,r*0.68,LIGHT if hash_name(name)%2 else STEEL)
    petal_cluster(cx,by-r*1.1,r*0.75,CREAM,BRIGHTRED if hash_name(name)%3 else GOLD)
    return encode_patch(img,w,h,left,top)

# ---------- themed sound effects ----------
def _sfx_add(buf,sr,t0,dur,f0,f1,amp=0.5,wave='sine',noise=0.0,attack=0.006,decay=5.0,release=0.04,vibrato=0.0,dark=0.25,harm=6,rnd=None):
    if rnd is None: rnd=random.Random(1)
    n=max(1,int(dur*sr)); start=max(0,int(t0*sr)); length=len(buf)
    phase=0.0; nstate=0.0
    for i in range(n):
        idx=start+i
        if idx>=length: break
        u=i/n; t=i/sr
        f=f0*pow(max(0.001,f1/f0),u) if f1>0 else f0
        if vibrato: f*=1.0+vibrato*math.sin(t*34.0)
        phase += f/sr
        if wave=='sine':
            v=math.sin(math.tau*phase)
        elif wave=='tri':
            v=2.0*abs(2.0*(phase-math.floor(phase+0.5)))-1.0
        elif wave=='square':
            v=0.0
            k=1
            while k<=harm:
                if k*f < sr*0.42: v += math.sin(math.tau*k*phase)/k
                k+=2
            v*=4.0/math.pi
        elif wave=='saw':
            v=0.0
            for k in range(1,harm+1):
                if k*f < sr*0.42: v += math.sin(math.tau*k*phase)/k
            v*=2.0/math.pi
        elif wave=='soft':
            v=math.sin(math.tau*phase)+0.22*math.sin(math.tau*2*phase)+0.10*math.sin(math.tau*3*phase)
        else:
            v=0.0
        if noise:
            nstate += dark*(rnd.uniform(-1.0,1.0)-nstate)
            v=v*(1.0-noise)+nstate*noise*1.5
        a=min(1.0,max(0.0,t/max(0.0005,attack)))
        a=a*a*(3.0-2.0*a)
        r=min(1.0,max(0.0,(dur-t)/max(0.0005,release)))
        env=a*r*math.exp(-decay*u)
        buf[idx]+=v*amp*env

def make_sfx(name):
    n=name[2:].upper()
    sr=22050
    rnd=random.Random(hash_name(name))
    dur=0.26; ev=[]
    def E(t,d,f0,f1,amp,wave='sine',**kw):
        kw.update(t0=t,dur=d,f0=f0,f1=f1,amp=amp,wave=wave)
        ev.append(kw)
    def bell(t,f,d=0.32,amp=0.2,oct=2.0):
        E(t,d,f,f*1.003,amp,'soft',decay=6.5,attack=0.006,release=0.16)
        E(t,d*0.7,f*oct,f*oct,amp*0.32,'sine',decay=9,attack=0.008,release=0.12)
    def thump(t,f0,f1,d=0.22,amp=0.5,decay=10):
        E(t,d,f0,f1,amp,'sine',decay=decay,attack=0.004,release=0.10)
        E(t,d*0.35,f0*2.02,f1*1.7,amp*0.18,'tri',decay=decay*1.2,attack=0.004,release=0.06)

    if n=='PISTOL':
        # ranged sword: light arc slash + singing blade
        dur=0.36
        E(0,.24,0,0,.26,'none',noise=.30,dark=.14,decay=8,attack=.012,release=.08)
        E(0,.24,260,820,.18,'soft',decay=7,attack=.015,release=.08)
        bell(.05,1175,.30,.13,2.0)
        bell(.08,1760,.22,.075,1.5)
    elif n=='SHOTGN':
        # heavy greatsword arc
        dur=0.58
        E(0,.44,0,0,.36,'none',noise=.34,dark=.11,decay=6,attack=.014,release=.12)
        E(0,.42,150,520,.22,'soft',decay=6,attack=.016,release=.12)
        E(.02,.36,300,70,.15,'sine',decay=7,attack=.012,release=.1)
        bell(.07,784,.4,.14,2.0)
        bell(.10,1175,.32,.08,1.5)
    elif n=='SGCOCK':
        # guard/blade ring
        dur=0.34
        bell(0,1046,.24,.12,2.0)
        bell(.10,1568,.22,.065,1.5)
        E(0,.06,0,0,.055,'none',noise=.12,dark=.35,decay=20,attack=.003,release=.02)
    elif n.startswith('SAW'):
        # direct flurry sword: quick airy slices
        dur=.40 if n=='SAWUP' else .30
        if n=='SAWIDL':
            E(0,dur,150,170,.10,'soft',decay=3,attack=.04,release=.1)
            E(0,dur,0,0,.035,'none',noise=.10,dark=.08,decay=3,attack=.05,release=.1)
        else:
            E(0,dur*0.8,0,0,.26,'none',noise=.30,dark=.15,decay=10,attack=.01,release=.06)
            E(0,dur*0.8,220,760,.16,'soft',decay=9,attack=.012,release=.06)
            bell(dur*0.35,1320 if n=='SAWHIT' else 990,.2,.09,2.0)
    elif n=='RLAUNC':
        # greatsword swing
        dur=.52
        E(0,.42,0,0,.34,'none',noise=.34,dark=.11,decay=6,attack=.018,release=.12)
        E(0,.42,110,430,.22,'soft',decay=6,attack=.02,release=.12)
        E(.02,.3,78,48,.18,'sine',decay=7,attack=.014,release=.1)
        bell(.06,392,.4,.12,2.0)
        bell(.10,587,.3,.07,1.5)
    elif n in ('RXPLOD','FIRXPL','BAREXP'):
        dur=.92
        E(0,.86,76,26,.68,'sine',decay=4.5,attack=.003,release=.18)
        E(0,.78,152,52,.25,'soft',decay=5.5,attack=.004,release=.16)
        E(0,.7,0,0,.40,'none',noise=.38,dark=.09,decay=4.8,attack=.004,release=.16)
        E(.02,.45,300,90,.08,'tri',decay=7,attack=.01,release=.12)
        bell(.05,147,.5,.06,1.5)
    elif n=='FIRSHT':
        # ranged energy slash
        dur=.42
        E(0,.3,360,1120,.22,'soft',decay=7,attack=.01,release=.1)
        E(0,.26,0,0,.16,'none',noise=.20,dark=.14,decay=8,attack=.008,release=.08)
        bell(0,880,.32,.11,1.5)
        bell(.05,1320,.24,.055,1.5)
    elif n in ('PSTART','PSTOP'):
        dur=.3; f0,f1=(165,520) if n=='PSTART' else (520,160)
        E(0,dur,f0,f1,.20,'soft',decay=4,attack=.03,release=.07)
        E(0,dur,f0*.5,f1*.5,.10,'sine',decay=5,attack=.03,release=.07)
        E(0,dur,0,0,.04,'none',noise=.10,dark=.12,decay=4,attack=.04,release=.08)
    elif n in ('DOROPN','DORCLS'):
        dur=.72; up=(n=='DOROPN')
        E(0,dur,56,98 if up else 54,.24,'soft',decay=2.4,attack=.05,release=.14)
        E(0,dur,112,196 if up else 108,.10,'sine',decay=3.2,attack=.06,release=.14)
        E(.02,dur*.8,0,0,.085,'none',noise=.16,dark=.10,decay=3,attack=.07,release=.16)
        if up: bell(.42,392,.26,.075,1.5)
    elif n in ('BDOPN','BDCLS'):
        dur=.9; up=(n=='BDOPN')
        E(0,dur,42,47 if up else 40,.36,'sine',decay=2,attack=.06,release=.18)
        E(0,dur,84,96 if up else 82,.14,'soft',decay=2.5,attack=.07,release=.18)
        E(.03,dur*.8,0,0,.10,'none',noise=.15,dark=.10,decay=2.6,attack=.08,release=.18)
    elif n=='STNMOV':
        dur=.44
        E(0,dur,52,48,.25,'sine',decay=2.6,attack=.05,release=.12)
        E(0,dur,104,96,.08,'soft',decay=3,attack=.05,release=.12)
        E(0,dur,0,0,.08,'none',noise=.14,dark=.11,decay=3,attack=.06,release=.12)
    elif n in ('SWTCHN','SWTCHX'):
        dur=.36; hi=(n=='SWTCHN')
        bell(0,587 if hi else 440,.28,.20,2.0)
        bell(.07,880 if hi else 659,.3,.15,1.5)
        E(0,.03,1200,800,.055,'tri',decay=30,attack=.001,release=.012,noise=.05,dark=.4)
    elif n in ('PLPAIN','DMPAIN','POPAIN','OOF','OUCH'):
        dur=.34; f0=190+hash_name(n)%70
        E(0,dur,f0,f0*.55,.25,'soft',decay=6,attack=.012,release=.08,vibrato=.04)
        E(0,dur*.7,f0*1.5,f0*.85,.10,'sine',decay=8,attack=.015,release=.07,vibrato=.03)
        E(0,dur*.5,0,0,.045,'none',noise=.10,dark=.3,decay=8,attack=.015,release=.06)
    elif any(k in n for k in ('DETH','DIEHI','SKLDTH','CYBDTH')) or n.startswith('PODTH'):
        dur=1.0 if n=='PDIEHI' else .8; f0=250+hash_name(n)%70
        E(0,dur,f0,44,.34,'soft',decay=3,attack=.012,release=.16,vibrato=.045)
        E(.02,dur*.8,f0*1.5,58,.15,'sine',decay=3.6,attack=.018,release=.16,vibrato=.03)
        E(.04,dur*.6,0,0,.09,'none',noise=.16,dark=.24,decay=6,attack=.03,release=.14)
        bell(.05,196,.45,.06,2.0)
    elif any(k in n for k in ('SIT','SGTATK','POSACT','BGACT','DMACT','SKLATK','CLAW')):
        if any(k in n for k in ('ATK','ACT','CLAW')):
            dur=.36
            if n=='CLAW':
                dur=.22
                E(0,.16,0,0,.28,'none',noise=.4,dark=.26,decay=16,attack=.004,release=.04)
                E(0,.16,620,300,.14,'soft',decay=15,attack=.004,release=.04)
            else:
                E(0,.18,680,240,.24,'soft',decay=11,attack=.006,release=.05)
                E(0,.14,1360,480,.09,'sine',decay=14,attack=.006,release=.05)
                E(0,.08,0,0,.07,'none',noise=.14,dark=.2,decay=22,attack=.002,release=.03)
        else:
            dur=.42; f0=430+hash_name(n)%180
            E(0,.14,f0,f0*1.5,.22,'soft',decay=8,attack=.01,release=.05)
            E(.09,.14,f0*1.5,f0*1.18,.18,'sine',decay=8,attack=.01,release=.05)
            E(.18,.18,f0*1.18,f0*.78,.15,'soft',decay=7,attack=.012,release=.08)
            bell(.19,f0*0.75,.2,.045,2.0)
    elif n=='PLASMA':
        # golden energy slash
        dur=.36
        E(0,.24,620,1480,.20,'soft',decay=9,attack=.006,release=.08)
        E(0,.2,0,0,.12,'none',noise=.18,dark=.12,decay=10,attack=.006,release=.06)
        bell(0,1175,.3,.11,2.0)
        bell(.04,1568,.22,.055,1.5)
    elif n=='BFG':
        # requiem blade: rising shimmer + wide slash
        dur=1.05
        E(0,.66,140,760,.28,'soft',decay=2,attack=.07,release=.16)
        E(0,.56,280,1520,.11,'sine',decay=3,attack=.06,release=.14)
        E(.24,.5,0,0,.26,'none',noise=.28,dark=.12,decay=5,attack=.02,release=.18)
        E(.28,.5,96,38,.44,'sine',decay=7,attack=.014,release=.2)
        bell(.34,392,.55,.12,2.0)
        bell(.38,587,.48,.09,1.5)
        bell(.42,1175,.4,.055,1.5)
    elif n in ('PUNCH','HOOF'):
        # direct sword cut
        dur=.26
        E(0,.2,0,0,.24,'none',noise=.30,dark=.16,decay=11,attack=.008,release=.06)
        E(0,.2,300,860,.16,'soft',decay=9,attack=.01,release=.06)
        bell(.03,1320,.24,.09,2.0)
    elif n in ('TINK','METAL'):
        dur=.36; f0=760+hash_name(n)%200
        E(0,.32,f0,f0*.95,.16,'soft',decay=9,attack=.004,release=.1)
        E(0,.24,f0*2.01,f0*1.94,.065,'sine',decay=12,attack=.004,release=.08)
        E(0,.03,0,0,.045,'none',noise=.18,dark=.2,decay=36,attack=.001)
    elif n=='SLOP':
        dur=.28
        E(0,.24,0,0,.28,'none',noise=.5,dark=.07,decay=8,attack=.015,release=.08)
        E(0,.24,210,95,.13,'sine',decay=8,attack=.015,release=.08)
    elif n=='NOWAY':
        dur=.44
        bell(0,330,.24,.15,2.0); bell(.16,262,.28,.14,2.0)
    elif n in ('ITEMUP','WPNUP','ITMBK','GETPOW'):
        dur=.58 if n!='GETPOW' else .8
        notes={'ITEMUP':(523,784,1046),'WPNUP':(440,659,880),'ITMBK':(880,1175),'GETPOW':(392,587,784,1175)}[n]
        for k,f in enumerate(notes):
            bell(k*.075,f,.34,.15,2.0)
    elif n=='TELEPT':
        dur=.7
        E(0,.62,220,1500,.18,'sine',decay=2.4,attack=.05,release=.18)
        E(0,.5,440,3000,.075,'soft',decay=3.8,attack=.05,release=.14,noise=.06,dark=.12)
        bell(.32,1175,.35,.06,2.0)
    elif n=='JUMP':
        dur=.24
        E(0,.22,230,600,.14,'soft',decay=5,attack=.025,release=.08,noise=.12,dark=.12)
    else:
        dur=.3; f0=330+hash_name(n)%260
        bell(0,f0,.3,.15,2.0)
    N=int(dur*sr); buf=[0.0]*N
    for item in ev: _sfx_add(buf,sr,rnd=rnd,**item)
    # soft single-tap echo for a bit of space
    dry=buf[:]
    d=int(sr*0.085)
    for i in range(d,N):
        buf[i]+=dry[i-d]*0.14
    d2=int(sr*0.17)
    for i in range(d2,N):
        buf[i]+=dry[i-d2]*0.055
    peak=max(1e-6,max(abs(v) for v in buf))
    norm=0.9/peak
    out=[]
    for v in buf:
        y=math.tanh(v*norm*1.05)/math.tanh(1.05)
        out.append(max(0,min(255,int(round(128+y*116)))))
    pcm=bytes(out)
    return struct.pack('<BBHI',3,0,sr,len(pcm))+pcm

# ---------- E1M1 decoration placement ----------
def patch_e1m1_things(payload, ml=None):
    src=ml if ml is not None else map_lumps
    def getlump(nm):
        for n,p in src:
            if n==nm: return p
        raise KeyError(nm)
    verts=getlump('VERTEXES'); V=[struct.unpack_from('<hh',verts,i) for i in range(0,len(verts)-3,4)]
    ld=getlump('LINEDEFS'); segs=[]
    for k in range(0,len(ld),14):
        v1,v2=struct.unpack_from('<HH',ld,k); x1,y1=V[v1]; x2,y2=V[v2]; segs.append((x1,y1,x2,y2))
    def orient(ax,ay,bx,by,cx,cy):
        return (bx-ax)*(cy-ay)-(by-ay)*(cx-ax)
    def crosses(ax,ay,bx,by):
        for x1,y1,x2,y2 in segs:
            o1=orient(ax,ay,bx,by,x1,y1); o2=orient(ax,ay,bx,by,x2,y2)
            o3=orient(x1,y1,x2,y2,ax,ay); o4=orient(x1,y1,x2,y2,bx,by)
            if ((o1>0 and o2<0) or (o1<0 and o2>0)) and ((o3>0 and o4<0) or (o3<0 and o4>0)):
                return True
        return False
    entries=[]
    for k in range(0,len(payload),10):
        x,y,ang,typ,flags=struct.unpack_from('<hhHHH',payload,k)
        entries.append([x,y,ang,typ,flags])
    base_types={43,54,2028,34,35,44,45,46}
    bases=[e for e in entries if e[3] in base_types]
    all_xy=[(e[0],e[1]) for e in entries]
    extra_types=[34,35,44,45,46,35,34,44]
    added=[]; idx=0
    for x,y,ang,typ,flags in bases:
        count=2 if typ in (54,2028) else 1
        for j in range(count):
            for attempt in range(10):
                a=math.radians((ang+80+j*140+idx*37+attempt*47)%360)
                rad=22+(idx%3)*8+j*6
                nx=int(round(x+math.cos(a)*rad)); ny=int(round(y+math.sin(a)*rad))
                if any((nx-ex)**2+(ny-ey)**2 < 15*15 for ex,ey in all_xy): continue
                if crosses(x,y,nx,ny): continue
                nt=extra_types[idx%len(extra_types)]
                added.append((nx,ny,(ang+idx*41)%360,nt,flags&0x1f))
                all_xy.append((nx,ny)); idx+=1; break
    starts=[e for e in entries if e[3]==1]
    for sx,sy,ang,_,flags in starts:
        for k,(da,rad,nt) in enumerate(((-26,42,34),(26,42,35),(-46,50,44),(46,50,44))):
            for attempt in range(8):
                a=math.radians((ang+da+attempt*9)%360)
                nx=int(round(sx+math.cos(a)*(rad+attempt*4))); ny=int(round(sy+math.sin(a)*(rad+attempt*4)))
                if any((nx-ex)**2+(ny-ey)**2 < 15*15 for ex,ey in all_xy): continue
                if crosses(sx,sy,nx,ny): continue
                added.append((nx,ny,(ang+k*47)%360,nt,flags&0x1f))
                all_xy.append((nx,ny)); break
    out=bytearray(payload)
    for e in added: out+=struct.pack('<hhHHH',e[0],e[1],e[2],e[3],e[4])
    print('added map flowers/decor',len(added))
    return bytes(out)

# ---------- build final lumps ----------
map_marker_re=__import__('re').compile(r'^(E[1-4]M[1-9]|MAP\d\d)$')

# add flower/plant decorations to E1M1 THINGS before emitting the map
e1_things_idx=next(i for i,(n,p) in enumerate(orig_lumps) if n=='E1M1')+1
if (not USE_GARDEN_MAP) and orig_lumps[e1_things_idx][0]=='THINGS':
    orig_lumps[e1_things_idx][1]=patch_e1m1_things(orig_lumps[e1_things_idx][1])

# E1M2 (Requiem Depot): custom depot-map.wad if present, else adapted Freedoom E1M1
e1m2_lumps=[[n,p] for n,p in depot_lumps]
if (not DEPOT_CUSTOM) and len(e1m2_lumps)>1 and e1m2_lumps[1][0]=='THINGS':
    e1m2_lumps[1][1]=patch_e1m1_things(e1m2_lumps[1][1], e1m2_lumps)

# find marker indices in original
marker_idx={}
for i,(n,p) in enumerate(orig_lumps):
    if n in ('P_START','P_END','S_START','S_END','F_START','F_END','P1_START','P1_END','P2_START','P2_END','P3_START','P3_END'):
        marker_idx.setdefault(n,[]).append(i)

# locate P_START..P_END span (outer)
pstart=marker_idx['P_START'][0]; pend=marker_idx['P_END'][0]
# remove maps except E1M1: iterate
out=[]
i=0
in_sprites=False
while i < len(orig_lumps):
    name,payload=orig_lumps[i]
    if name=='S_START': in_sprites=True
    elif name=='S_END': in_sprites=False
    if map_marker_re.match(name):
        if name!='E1M1':
            # skip marker + next 10 map lumps (or until next marker)
            j=i+1
            while j < len(orig_lumps) and not map_marker_re.match(orig_lumps[j][0]) and orig_lumps[j][0] not in ('PLAYPAL',):
                j+=1
            i=j; continue
    if name=='P_START':
        # append new patches section
        out.append(['P_START',b''])
        out.append(['LZGEN',gen_patch_bytes])
        for pn,pb in new_patches: out.append([pn,pb])
        out.append(['P_END',b''])
        i=pend+1; continue
    # replace lumps by name
    if name=='PLAYPAL': payload=bytes(new_playpal)
    elif name=='PNAMES': payload=pnames_blob
    elif name=='TEXTURE1': payload=tex_blob
    elif name=='TEXTURE2': i+=1; continue
    elif name=='COLORMAP': payload=NEW_COLORMAP
    elif name=='STBAR': payload=encode_patch(make_stbar(),320,32)
    elif name.startswith('STTNUM') and len(name)==7 and name[-1].isdigit():
        payload=make_digit_patch(payload,name[-1],INK)
    elif name=='STTPRCNT': payload=make_digit_patch(payload,'%',INK)
    elif name=='STTMINUS': payload=make_minus_patch(payload)
    elif name=='STARMS': payload=encode_patch(make_arms_bg(38,32),38,32)
    elif name.startswith('STKEYS') and len(name)==7 and name[-1].isdigit():
        payload=make_key_patch(payload,int(name[-1]))
    elif name.startswith('STYSNUM') and name[-1].isdigit():
        payload=make_digit_patch(payload,name[-1],RED)
    elif name.startswith('STGNUM') and name[-1].isdigit():
        payload=make_digit_patch(payload,name[-1],LIGHTSTONE)
    elif name.startswith('STF'):
        payload=make_face_patch(payload, hash_name(name), name)
    elif name.startswith('STCFN') and len(name)>=8 and name[5:].isdigit():
        payload=make_stcfn_patch(payload, int(name[5:]))
    elif name in ('TITLEPIC','INTERPIC','CREDIT','HELP1','HELP2','ENDPIC','VICTORY2','PFUB1','PFUB2','BOSSBACK','WIMAP0','WIMAP1','WIMAP2'):
        payload=make_screen_patch(name,payload)
    elif name.startswith('WILV') and len(name)==6 and name[4:].isdigit():
        payload=make_wilv_patch(name,payload)
    elif name in WI_TEXT_NAMES or name.startswith('WINUM') or (name.startswith('WIP') and len(name)==4 and name[-1].isdigit()) or name.startswith('WIBP'):
        payload=make_wi_patch(name,payload)
    elif name.startswith('M_'):
        payload=make_menu_patch(name,payload)
    elif name.startswith(enemy_prefixes):
        payload=make_enemy_patch(name,payload)
    elif name.startswith(weapon_prefixes):
        payload=make_weapon_patch(name,payload)
    elif in_sprites and name not in ('S_START','S_END'):
        payload=make_misc_patch(name,payload)
    elif name.startswith('DS'):
        payload=make_sfx(name)
    # flats
    # need know if inside F_START..F_END
    out.append([name,payload])
    i+=1

# flats replacement: find indices in out group
fstart=next(i for i,(n,p) in enumerate(out) if n=='F_START')
fend=next(i for i,(n,p) in enumerate(out) if n=='F_END')
for k in range(fstart+1,fend):
    n,p=out[k]
    if len(p)==4096 and not n.endswith('START') and not n.endswith('END') and n not in ('F_SKY1',):
        out[k][1]=bytes(make_flat(n))
# ensure F_SKY1 flat? if exists 4096 replace too actually; remove skip? keep as custom flat maybe
for k in range(fstart+1,fend):
    n,p=out[k]
    if n=='F_SKY1' and len(p)==4096:
        out[k][1]=bytes(make_flat(n))

# remove music/demo lumps (names D_* and DEMO*) outside maps? do after; check
removed_music=[]
final=[]
for n,p in out:
    if n in ('DEMO1','DEMO2','DEMO3','DEMO4','FREEDOOM','FREEDM'):
        removed_music.append(n); continue
    final.append([n,p])
final.extend(e1m2_lumps)
audio_dir=os.path.join(os.path.dirname(__file__),'audio')
for lump,filename in (('LZREQ','requiem.ogg'),('LZLLB','lullaby.ogg'),('LZFLT','requiem-garden.ogg')):
    ap=os.path.join(audio_dir,filename)
    if not os.path.exists(ap):
        raise SystemExit(f'missing audio asset {ap}')
    final.append([lump,open(ap,'rb').read()])
final.append(['LZMENU',encode_patch(make_menu_panel(),320,168)])
print('embedded music',len(final)-1,'remaining lumps',len(final),'size MB',round(sum(len(p) for _,p in final)/1024/1024,2))

write_wad(final,OUT)
print('wrote',OUT, os.path.getsize(OUT))
