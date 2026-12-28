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
    'neutral': [(8,(8,8,9)),(0.22,(26,25,23)),(0.45,(58,54,48)),(0.68,(105,99,88)),(0.86,(162,155,138)),(1.0,(235,229,214))],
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
        col=data[off:]
        i=0
        while i < len(col):
            td=col[i]; i+=1
            if td==0xff: break
            if i+1>=len(col): break
            ln=col[i]; i+=2
            # skip pad at i? actually topdelta, length, unused pad
            # after reading td, i points at length; i+1 is pad; data at i+2
            i+=1
            for k in range(ln):
                y=td+k
                if 0<=y<h and i+k < len(col) and x < w:
                    pix[y*w+x]=col[i+k]
            i+=ln
            if i < len(col): i+=1 # final unused byte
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

# E1M1 map lump slice
e1=next(i for i,(n,p) in enumerate(orig_lumps) if n=='E1M1')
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
print('map textures',len(map_tex),'flats',len(map_flats))

anim_prefixes=('BLODGR','SLADRIP','BLODRIP','FIRE','GSTFONT','ROCKRED','BFALL','SFALL','WFALL','DBRAIN')
anim_names=set()
for t in all_tex:
    if t[0].startswith(anim_prefixes): anim_names.add(t[0])
switch_names=set(t[0] for t in all_tex if t[0].startswith('SW1') or t[0].startswith('SW2'))
custom_tex=set(map_tex) | switch_names | anim_names

def draw_line(img,w,h,x0,y0,x1,y1,c,thick=1):
    thick=max(1,int(thick)); ci=P(c); x0=int(x0); y0=int(y0); x1=int(x1); y1=int(y1)
    dx=abs(x1-x0); dy=abs(y1-y0); sx=1 if x0<x1 else -1; sy=1 if y0<y1 else -1; err=dx-dy
    while True:
        for oy in range(-thick//2,thick//2+1):
            for ox in range(-thick//2,thick//2+1):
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
        for y in range(h):
            t=y/max(1,h-1)
            c=eval_ramp('steel',0.08+0.38*t)
            for x in range(w): put(x,y,c)
        for i in range(max(10,w*h//360)):
            x=rnd.randrange(w); y=rnd.randrange(max(1,h*3//5))
            put(x,y,CREAM if rnd.random()<.6 else PALE)
        cx=w*0.72; cy=h*0.27; r=max(6,min(w,h)*0.11)
        for y in range(h):
            for x in range(w):
                dx=x-cx; dy=y-cy; d=(dx*dx+dy*dy)**0.5
                if d<r: put(x,y,CREAM if dx+dy<-r*0.15 else LIGHT)
                elif d<r+2.0: put(x,y,RED)
                elif d<r+3.4 and dx>0 and dy>0: put(x,y,GOLD)
        for x in range(w):
            bh=(int(nrand(n,x,0,7)*3)+1)*max(1,h//20)
            for y in range(h-bh,h):
                put(x,y,INK if ((x//6)%2==0) else CHAR)
                if (x%5==0) and ((y+x)%7==0) and y>h-bh+2: put(x,y,AMBER)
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
new_patches=[]
for idx,t in enumerate(all_tex):
    name,w,h,_=t
    if name in custom_tex:
        pname=f'LZ{idx:05d}'
        custom_patch_names[name]=pname
        img=make_wall(name,max(8,w),max(8,h))
        new_patches.append((pname, encode_patch(img,w,h)))

# rewrite PNAMES/TEXTURE1
pnames_new=['LZGEN']+[p for p,_ in new_patches]
pnames_blob=struct.pack('<I',len(pnames_new))+b''.join(n.encode('latin1')[:8].ljust(8,b'\0') for n in pnames_new)
pindex={n:i for i,n in enumerate(pnames_new)}
tex_defs=bytearray(); tex_offsets=[]
tex_base=4+4*len(all_tex)
for t in all_tex:
    name,w,h,_=t
    tex_offsets.append(tex_base+len(tex_defs))
    if name in custom_patch_names:
        pn=custom_patch_names[name]; pi=pindex[pn]; tw,th=w,h
    else:
        pi=0; tw,th=64,64
    # maptexture: name8, masked i32, width i16, height i16, coldir i32, patchcount i16, patch(10)
    entry=bytearray(name.encode('latin1')[:8].ljust(8,b'\0'))
    entry += struct.pack('<ihhih',0,tw,th,0,1)
    entry += struct.pack('<hhHHH',0,0,pi,0,0)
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
                else: c=PALE if t>.68 else eval_ramp('steel',0.28+0.34*t)
                put(x,y,c)
        for _ in range(14):
            x=rnd.randrange(w); y=rnd.randrange(h)
            col=CREAM if 'NUKAGE' not in n else MOSS
            put(x,y,col); put((x+1)%w,y,col)
        return img
    if any(k in n for k in ('GRASS','MOSS','DIRT')):
        for y in range(h):
            for x in range(w):
                t=0.38+(nrand(n,x//2,y//2,11)-.5)*0.18
                put(x,y,eval_ramp('moss' if 'GRASS' in n else 'olive',t))
        for _ in range(90):
            x=rnd.randrange(w); y=rnd.randrange(h)
            hgt=rnd.randint(2,5)
            for k in range(hgt): put(x,(y+k)%h,eval_ramp('moss',0.65))
        if 'GRASS' in n:
            for _ in range(12):
                x=rnd.randrange(w); y=rnd.randrange(h)
                c=CREAM if rnd.random()<.7 else (RED if rnd.random()<.7 else GOLD)
                put(x,y,c); put((x+1)%w,y,c); put(x,(y+1)%h,c)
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
        for oy in range(-thick//2,thick//2+1):
            for ox in range(-thick//2,thick//2+1):
                xx=x0+ox; yy=y0+oy
                if 0<=xx<w and 0<=yy<h: img[yy*w+xx]=ci
        if x0==x1 and y0==y1: break
        e2=2*err
        if e2>-dy: err-=dy; x0+=sx
        if e2<dx: err+=dx; y0+=sy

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
    draw_text(img,w,h,7,23,'ARMS',CREAM)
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

def make_face_patch(olddata, variant, name=''):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0 or w>160 or h>160:
        return encode_patch([-1]*(max(1,w)*max(1,h)),max(1,w),max(1,h))
    img=[-1]*(w*h)
    if name.startswith('STFB'):
        # face background plate
        for y in range(h):
            for x in range(w):
                c=INK if x in (0,w-1) or y in (0,h-1) else (CHAR if (x+y)%4 else DARK)
                img[y*w+x]=P(c)
        return encode_patch(img,w,h,left,top)
    hurt = (variant % 5 == 0)
    margin=max(0,min(1,min(w,h)//16))
    draw_android_bust(img,w,h,margin,margin,max(1,w-margin*2),max(1,h-margin*2),hurt)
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
def make_weapon_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0 or w>320 or h>240: return olddata
    img=[-1]*(w*h)
    def setp(x,y,c):
        if 0<=x<w and 0<=y<h: img[y*w+x]=P(c)
    rnd=random.Random(hash_name(name))
    kind=next((p for p in weapon_prefixes if name.startswith(p)), 'PISG')
    flash=('F' in kind[-2:] or name[4:5]=='F')
    cx=w//2; base=h-1
    # bright original android forearm: broad cream armored sleeve with dark seams
    aw=max(10,int(w*0.42)); ah=max(14,int(h*0.42))
    ax=cx
    for y in range(base-ah, base+1):
        t=(y-(base-ah))/max(1,ah)
        half=max(3,int(aw*(0.32+0.22*t)))
        for x in range(ax-half, ax+half+1):
            edge=abs(x-ax)>=half-1 or y==base-ah or y==base
            band=(abs(x-ax)<=max(1,half//4)) or ((y-base)%7==0)
            c = INK if edge else (DARK if band else (CREAM if (x+y)%11 else WHITE))
            setp(x,y,c)
        # red stripe on armor
        if (y-base)%12<3:
            for x in range(ax-half+3, ax+half-2):
                setp(x,y,RED if (x%3) else BRIGHTRED)
    # angular gun body
    gw=max(14,int(w*0.42)); gh=max(12,int(h*0.36))
    gx=cx-gw//2; gy=max(4, base-ah-gh+4)
    for y in range(gy,gy+gh):
        for x in range(gx,gx+gw):
            dx=x-gx; dy=y-gy
            # chamfered corners
            if (dx+dy<3) or (gw-1-dx+dy<3) or (dx+(gh-1-dy)<3) or ((gw-1-dx)+(gh-1-dy)<3):
                continue
            edge = dx in (0,gw-1) or dy in (0,gh-1) or dx+dy==3 or (gw-1-dx)+dy==3 or dx+(gh-1-dy)==3 or (gw-1-dx)+(gh-1-dy)==3
            c = INK if edge else (LIGHTSTONE if dy<3 else (STEEL if dy<gh//2 else DARK))
            if dy==gh//2: c=CHAR
            if dx in (3,gw-4) and 4<=dy<gh-3: c=AMBER
            setp(x,y,c)
    # top highlight
    for x in range(gx+4,gx+gw-4):
        setp(x,gy+1,WHITE)
        if x%4<2: setp(x,gy+2,RED)
    # barrel / pod nose
    bw=max(4,gw//4); bh=max(4,gh//4)
    for y in range(gy-bh,gy+2):
        for x in range(cx-bw//2,cx+bw//2+1):
            setp(x,y, PALE if x==cx-bw//2+1 else (STEEL if x%2 else DARK))
    # side sensor light
    for i in range(3):
        setp(gx+5+i*4, gy+gh-4, BRIGHTRED if i==0 else (GOLD if i==1 else CREAM))
    # muzzle flare
    if flash or 'F' in kind:
        fx=cx; fy=gy-bh
        for _ in range(max(12,w//5)):
            ang=rnd.random()*6.283
            dist=rnd.randint(1,max(4,w//12))
            x=int(fx+math.cos(ang)*dist); y=int(fy+math.sin(ang)*dist)
            setp(x,y, CREAM if rnd.random()<.5 else GOLD)
        for dx in range(-bw//2-2,bw//2+3):
            setp(cx+dx,fy,WHITE if abs(dx)<=1 else GOLD)
        for dy in range(-bh//2-2,2):
            setp(cx,fy+dy,WHITE if dy>=-1 else AMBER)
    return encode_patch(img,w,h,left,top)

def make_stcfn_patch(olddata, code):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    img=[-1]*(w*h)
    ch=chr(code)
    if 'a'<=ch<='z': ch=ch.upper()
    glyph=FONT.get(ch,FONT.get(' '))
    if glyph is not None:
        scale=max(1,min((w-1)//5,(h-1)//7))
        if scale<1: scale=1
        gw=5*scale; gh=7*scale
        x0=max(0,(w-gw)//2); y0=max(0,(h-gh)//2)
        if w>gw+1 and h>gh+1:
            for ry,row in enumerate(glyph):
                for rx,bit in enumerate(row):
                    if bit=='1':
                        for sy in range(scale):
                            for sx in range(scale):
                                x=x0+rx*scale+sx+1; y=y0+ry*scale+sy+1
                                if 0<=x<w and 0<=y<h: img[y*w+x]=P(INK)
        for ry,row in enumerate(glyph):
            for rx,bit in enumerate(row):
                if bit=='1':
                    for sy in range(scale):
                        for sx in range(scale):
                            x=x0+rx*scale+sx; y=y0+ry*scale+sy
                            if 0<=x<w and 0<=y<h: img[y*w+x]=P(CREAM)
    return encode_patch(img,w,h,left,top)

# ---------- menu, screens and enemy sprites ----------
MENU_LABELS = {
    'M_DOOM':'DOOM', 'M_EPISOD':'EPISODE', 'M_RDTHIS':'READ THIS', 'M_OPTION':'OPTIONS',
    'M_QUITG':'QUIT GAME?', 'M_NGAME':'NEW GAME', 'M_ENDGAM':'END GAME', 'M_PAUSE':'PAUSED',
    'M_MESSG':'MESSAGES', 'M_MSGON':'ON', 'M_MSGOFF':'OFF', 'M_HURT':'HURT ME PLENTY',
    'M_JKILL':"I'M TOO YOUNG TO DIE", 'M_ROUGH':'HEY, NOT TOO ROUGH', 'M_SKILL':'SKILL',
    'M_NEWG':'NEW GAME', 'M_ULTRA':'ULTRA-VIOLENCE', 'M_NMARE':'NIGHTMARE', 'M_SVOL':'SOUND VOLUME',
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

def make_wilv_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    try:
        ep=int(name[4]); mp=int(name[5]); idx=(ep%10)*10+mp
    except Exception:
        idx=0
    names=['DEPOT 01','REACTOR HALL','TOXIN WORKS','COMMAND HUB','REQUIEM YARD','FOUNDRY','CONTROL CORE','SKYLINE','ANOMALY']
    label=names[mp%9] if ep in (0,1) else f'SECTOR {ep}-{mp}'
    if len(label)>18: label=label[:18]
    img=[-1]*(w*h)
    scale=2 if h>=24 and len(label)<=16 else 1
    if w<len(label)*6*scale: scale=1
    tw=len(label)*6*scale-scale
    x0=max(1,(w-tw)//2); y0=max(1,(h-7*scale)//2)
    draw_text(img,w,h,x0+1,y0+1,label,INK,scale)
    draw_text(img,w,h,x0,y0,label,CREAM,scale)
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
        w=max(w,14); h=max(h,14)
        img=[-1]*(w*h)
        for y in range(h):
            for x in range(w):
                if abs(x-w/2) <= (y-h/2)*0.8+(w*0.36 if name=='M_SKULL2' else 0) and abs(y-h/2)<=h*0.38:
                    img[y*w+x]=P(CREAM if name=='M_SKULL1' else RED)
        return encode_patch(img,w,h,0,0)
    if name=='M_DOOM':
        ow,oh=160,34
        img=[-1]*(ow*oh)
        l1='MACHINE'; l2='REQUIEM'
        s1=2; s2=2
        tw1=len(l1)*6*s1-s1; tw2=len(l2)*6*s2-s2
        x1=(ow-tw1)//2; x2=(ow-tw2)//2
        draw_text(img,ow,oh,x1+1,2,l1,INK,s1); draw_text(img,ow,oh,x1,1,l1,CREAM,s1)
        draw_text(img,ow,oh,x2+1,19,l2,INK,s2); draw_text(img,ow,oh,x2,18,l2,CREAM,s2)
        for x in range(34,126):
            if x%7<4: img[16*ow+x]=P(RED)
        return encode_patch(img,ow,oh,0,0)
    label=MENU_LABELS.get(name, name[2:].replace('_',' ') if name.startswith('M_') else name)
    if not label or label=='-':
        return olddata
    # Left-aligned, same baseline and font size for all menu entries, matching
    # Doom's fixed menu origin so entries line up exactly.
    scale=2
    if len(label)>23: scale=1
    tw=len(label)*6*scale-scale; th=7*scale
    ow=max(w,tw+3); oh=max(h,th+3)
    img=[-1]*(ow*oh)
    x0=1; y0=1
    draw_text(img,ow,oh,x0+1,y0+1,label,INK,scale)
    draw_text(img,ow,oh,x0,y0,label,CREAM,scale)
    return encode_patch(img,ow,oh,0,0)

def make_screen_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    if w>320 or h>200: return olddata
    img=[P(INK)]*(w*h)
    if name.startswith('WIMAP'):
        for y in range(h):
            for x in range(w):
                c=INK if (x//16+y//16)%2 else CHAR
                if x%32==0 or y%32==0: c=DARK
                if abs(x-w*0.50)+abs(y-h*0.52)<h*0.25 and (x+y)%7==0: c=eval_ramp('steel',0.3)
                img[y*w+x]=P(c)
        for i in range(5):
            x0=int(w*0.08+i*w*0.18); y0=int(h*0.28+math.sin(i*1.7)*h*0.12)
            for k in range(int(h*0.34)):
                img[(y0+k)*w+x0]=P(STEEL)
                if k%4==0: img[(y0+k)*w+min(w-1,x0+1)]=P(LIGHTSTONE)
            cx=x0-int(w*0.09); cy=y0; rr=int(w*0.045)
            for yy in range(cy-rr,cy+rr+1):
                for xx in range(cx-rr,cx+rr+1):
                    if 0<=xx<w and 0<=yy<h and (xx-cx)**2+(yy-cy)**2<=rr*rr: img[yy*w+xx]=P(AMBER if i%2 else CREAM)
        draw_text(img,w,h,7,7,'MACHINE REQUIEM // SECTOR MAP',CREAM,1)
        for x in range(7,w-8):
            if x%9<6: img[15*w+x]=P(RED)
        return encode_patch(img,w,h,0,0)
    # paper/dark diagonal composition
    for y in range(h):
        for x in range(w):
            c=INK if ((x*3+y*2)//40)%3 else CHAR
            if x < w*0.58 and y < h*0.78:
                c=eval_ramp('neutral',0.72+0.16*((x+y)/(w+h)))
            if abs((x+y)-int(w*0.72))<4: c=RED
            if abs((x-y)-int(w*0.15))<2 and x>w*0.5: c=AMBER
            if x%40==0 or y%40==0: c=DARK if c!=INK else CHAR
            img[y*w+x]=P(c)
    # frame lines
    for x in range(w):
        img[x]=P(INK); img[(h-1)*w+x]=P(INK)
    for y in range(h):
        img[y*w]=P(INK); img[y*w+w-1]=P(INK)
    # large android portrait on the right
    draw_android_bust(img,w,h,int(w*0.57),int(h*0.12),int(w*0.35),int(h*0.78),False)
    title={'TITLEPIC':'MACHINE','INTERPIC':'DEPLOYMENT','CREDIT':'CREDITS','HELP1':'CONTROLS','HELP2':'CONTROLS','ENDPIC':'REQUIEM','VICTORY2':'ASCENSION','PFUB1':'REQUIEM','PFUB2':'REQUIEM','BOSSBACK':'MACHINE'}.get(name,'MACHINE')
    maxs=max(1,min(int(w*0.5)//max(1,len(title)*6), int(h*0.22)//7))
    scale=max(1,min(6,maxs))
    draw_text(img,w,h,int(w*0.07),int(h*0.20),title,INK,scale)
    draw_text(img,w,h,int(w*0.075),int(h*0.205),title,CREAM,scale)
    # accent bar and subtitle
    bx=int(w*0.075); by=int(h*0.20)+7*scale+6
    for x in range(bx,min(w-1,bx+int(w*0.36))):
        if x%7<5: img[by*w+x]=P(RED)
    small='REQUIEM'
    maxs2=max(1,min(int(w*0.4)//(len(small)*6), int(h*0.12)//7))
    draw_text(img,w,h,bx,by+12,small,INK,maxs2)
    draw_text(img,w,h,bx+1,by+13,small,CREAM,maxs2)
    draw_text(img,w,h,bx,by+20+7*maxs2,'LZCC // WASM32-WASI',INK,1)
    return encode_patch(img,w,h,0,0)

enemy_prefixes=('POSS','SPOS','TROO','SARG','VILE','FATT','CPOS','HEAD','BOSS','BOS2','SKUL','SPID','BSPI','CYBR','PAIN','SSWV','KEEN','BBRN','BOSF','PLAY')

def make_enemy_patch(name, olddata):
    w,h,left,top=patch_dims(olddata)
    if w<=0 or h<=0: return olddata
    prefix=name[:4]
    frame=name[4] if len(name)>4 else 'A'
    rot=int(name[5]) if len(name)>5 and name[5].isdigit() else 1
    fi=ord(frame)-65 if frame.isalpha() else 0
    if fi<0: fi=0
    phase=fi*0.85+rot*0.55
    img=[-1]*(w*h)
    def put(x,y,c):
        if 0<=x<w and 0<=y<h: img[int(y)*w+int(x)]=P(c)
    rnd=random.Random(hash_name(name))
    # color scheme per robot class
    if prefix=='SPOS': primary=CREAM; secondary=CHAR; accent=AMBER
    elif prefix=='TROO': primary=LIGHTSTONE; secondary=INK; accent=AMBER
    elif prefix=='SARG': primary=STEEL; secondary=INK; accent=BRIGHTRED
    elif prefix=='PLAY': primary=CREAM; secondary=INK; accent=RED
    else: primary=CREAM; secondary=CHAR; accent=RED if rnd.random()<.6 else GOLD
    cx=w/2.0; bottom=h-2.0
    fallen = fi>=7 and prefix not in ('SPID','BSPI','HEAD','BOSS')
    if fallen:
        # collapsed android/mech heap
        fill_ellipse(img,w,h,cx,bottom-h*0.18,w*0.34,h*0.18,secondary)
        fill_ellipse(img,w,h,cx-w*0.05,bottom-h*0.24,w*0.22,h*0.14,primary)
        fill_ellipse(img,w,h,cx-w*0.02,bottom-h*0.3,w*0.11,h*0.11,LIGHT)
        fill_rect(img,w,h,cx-w*0.04,bottom-h*0.29,cx+w*0.04,bottom-h*0.26,INK)
        fill_rect(img,w,h,cx-w*0.18,bottom-h*0.15,cx+w*0.12,bottom-h*0.13,accent)
        return encode_patch(img,w,h,left,top)
    if prefix in ('SARG','SPID','BSPI'):
        # quadruped / crawler mech
        bh=h*0.52; bw=min(w*0.72,bh*1.45)
        body_y=bottom-bh*0.55
        fill_ellipse(img,w,h,cx,body_y,bw*0.48,bh*0.33,secondary)
        fill_ellipse(img,w,h,cx-w*0.04,body_y-bh*0.05,bw*0.36,bh*0.25,primary)
        fill_ellipse(img,w,h,cx+bw*0.28,body_y-bh*0.1,bw*0.2,bh*0.16,primary)
        # red visor/eye
        fill_rect(img,w,h,cx+bw*0.22,body_y-bh*0.16,cx+bw*0.36,body_y-bh*0.08,accent)
        # four/six legs
        nlegs=6 if prefix in ('SPID','BSPI') else 4
        for k in range(nlegs):
            lx=cx-bw*0.35+bw*0.7*k/(nlegs-1)
            swing=math.sin(phase+(k%2)*1.7)*bh*0.12
            draw_line(img,w,h,lx,body_y+bh*0.1,lx+swing,bottom-h*0.04,secondary,2)
            draw_line(img,w,h,lx+swing,bottom-h*0.04,lx+swing+w*0.03,bottom-h*0.04,primary,1)
        # antenna / sensor
        draw_line(img,w,h,cx+bw*0.28,body_y-bh*0.25,cx+bw*0.28,bottom-h*0.02,accent,1)
        return encode_patch(img,w,h,left,top)
    # humanoid android: 9S-like white hair/visor, dark coat, light armor
    bh=min(h*0.86,h-3); head_h=bh*0.20; torso_h=bh*0.32; leg_h=bh*0.40
    body_top=bottom-bh
    walk=math.sin(phase)*w*0.045
    # legs
    hip_y=bottom-leg_h
    for side in (-1,1):
        lx=cx+side*w*0.09
        step=walk*side
        draw_line(img,w,h,lx,hip_y,lx+step,bottom-h*0.02,secondary,max(1,w//18))
        draw_line(img,w,h,lx+step,bottom-h*0.025,lx+step+w*0.04,bottom-h*0.02,primary,1)
    # torso armor coat
    hipw=w*0.16; shw=w*0.22
    fill_rect(img,w,h,cx-hipw,hip_y-torso_h,cx+hipw,hip_y,secondary)
    fill_rect(img,w,h,cx-shw,body_top+head_h*0.9,cx+shw,body_top+head_h*0.9+torso_h*0.78,primary)
    fill_rect(img,w,h,cx-w*0.06,body_top+head_h*0.95,cx+w*0.06,hip_y-torso_h*0.2,secondary)
    fill_rect(img,w,h,cx-w*0.025,body_top+head_h*1.0,cx+w*0.025,hip_y-torso_h*0.25,accent)
    # arms
    for side in (-1,1):
        sx=cx+side*shw; sy=body_top+head_h*1.0
        swing=math.sin(phase+1.2)*w*0.04
        ex=sx+side*w*0.08+swing; ey=hip_y-torso_h*0.18
        draw_line(img,w,h,sx,sy,ex,ey,secondary,max(1,w//18))
        fill_ellipse(img,w,h,ex,ey,w*0.065,w*0.065,primary)
    # head: pale face, white hair, black blindfold
    hx=cx+(math.sin(phase*0.5)*w*0.01); hy=body_top+head_h*0.42
    hrx=max(2,w*0.14); hry=max(2,head_h*0.42)
    fill_ellipse(img,w,h,hx,hy,hrx*1.18,hry*1.18,LIGHT if prefix!='PLAY' else WHITE)
    fill_ellipse(img,w,h,hx,hy+head_h*0.02,hrx,hry,CREAM)
    # hair top/sides
    fill_ellipse(img,w,h,hx,hy-hry*0.42,hrx*1.10,hry*0.62,LIGHT)
    fill_ellipse(img,w,h,hx-hrx*0.8,hy,hrx*0.35,hry*0.7,LIGHT)
    fill_ellipse(img,w,h,hx+hrx*0.8,hy,hrx*0.35,hry*0.7,LIGHT)
    # blindfold
    fill_rect(img,w,h,hx-hrx*0.92,hy-hry*0.15,hx+hrx*0.92,hy+hry*0.24,INK)
    # eye glint / accent
    put(hx+hrx*0.35,hy+hry*0.02,accent)
    # weapon / emitter
    if prefix in ('POSS','SPOS'):
        wy=body_top+head_h+torso_h*0.55
        fill_rect(img,w,h,cx+w*0.05,wy,cx+w*0.36,wy+max(2,h*0.055),CHAR)
        fill_rect(img,w,h,cx+w*0.12,wy-h*0.02,cx+w*0.27,wy+h*0.015,STEEL)
        fill_rect(img,w,h,cx+w*0.30,wy+h*0.01,cx+w*0.36,wy+h*0.03,accent)
        if fi in (1,2):
            fill_ellipse(img,w,h,cx+w*0.39,wy,max(2,w*0.08),max(2,w*0.045),GOLD)
    elif prefix=='TROO':
        ey=body_top+head_h+torso_h*0.65
        fill_ellipse(img,w,h,cx+w*0.27,ey,max(2,w*0.11),max(2,w*0.09),STEEL)
        fill_ellipse(img,w,h,cx+w*0.29,ey,max(1,w*0.06),max(1,w*0.05),accent)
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

    if prefix in COLUMN_PREFIXES or prefix in FLOWER_PREFIXES:
        col_main=CREAM if prefix=='COLU' else (LIGHTSTONE if prefix.endswith(('1','3','5')) else PALE)
        cw=max(3,int(w*0.46)); cx=w//2
        rect(cx-cw//2,h*0.10,cx+cw//2,h*0.90,col_main)
        rect(cx-cw//2,h*0.10,cx-cw//2+max(1,cw//4),h*0.90,LIGHTSTONE)
        rect(cx+cw//2-max(1,cw//4),h*0.10,cx+cw//2,h*0.90,STONE)
        rect(cx-cw//2-2,h*0.06,cx+cw//2+2,h*0.13,CREAM)
        rect(cx-cw//2-2,h*0.87,cx+cw//2+2,h*0.95,CREAM)
        for k in range(3):
            xx=cx-cw//4+k*cw//4
            line(xx,h*0.15,xx,h*0.84,DARK)
        for y in range(int(h*0.12),int(h*0.88)):
            x=0 if False else int(cx + math.sin(y*0.18)*cw*0.55)
            setp(x,y,(84,112,74))
            if y%5==0: setp(x+1,y,(122,146,96))
            if y%11==0:
                col=CREAM if (y//11)%3 else (RED if (y//11)%2 else GOLD)
                ell(x-2 if (y//22)%2 else x+2,y,max(1,w*0.055),max(1,w*0.045),col)
        for k in range(3):
            bx=cx-cw//2+rnd.randrange(max(1,cw+1)); by=h*0.18+rnd.randrange(max(1,int(h*0.62)))
            ell(bx,by,max(1,w*0.08),max(1,w*0.06),MOSS)
            ell(bx+1,by,max(1,w*0.035),max(1,w*0.035),CREAM)
        return encode_patch(img,w,h,left,top)

    if prefix in GLOW_PREFIXES:
        phase=(ord(frame)-65) if frame.isalpha() else 0
        color={'TBLU':BLUE,'SMBT':BLUE,'TGRN':MOSS,'SMGT':MOSS,'TRED':BRIGHTRED,'SMRT':BRIGHTRED}.get(prefix,GOLD)
        if prefix.startswith('POL'): color=GOLD if prefix in ('POL1','POL2','POL3') else BRIGHTRED
        cx=w/2.0
        line(cx,h*0.96,cx+math.sin(phase*0.8)*w*0.04,h*0.38,(72,96,62),max(2,w//16))
        for side in (-1,1):
            for k in range(3):
                yy=h*(0.50+0.12*k)
                line(cx,yy,cx+side*w*0.22,yy+h*0.04,(92,116,74),max(1,w//22))
                ell(cx+side*w*0.22,yy+h*0.04,max(1,w*0.10),max(1,w*0.055),(104,130,82))
        r=max(4,min(w,h)*0.20)
        cy=h*0.30
        for k in range(6):
            a=k*math.tau/6 + phase*0.5
            ell(cx+math.cos(a)*r*0.85,cy+math.sin(a)*r*0.65,r*0.55,r*0.5,color)
        ell(cx,cy,r*0.72,r*0.72,CREAM if prefix.startswith('POL') else LIGHT)
        ell(cx,cy,r*0.34,r*0.34,GOLD if color!=GOLD else CREAM)
        for k in range(3):
            ell(cx+(rnd.random()-.5)*w*0.6,(0.35+rnd.random()*0.4)*h,max(1,w*0.035),max(1,w*0.035),CREAM)
        return encode_patch(img,w,h,left,top)

    if prefix in POT_PREFIXES:
        base_y=h-1
        pot_w=max(5,int(w*0.58)); pot_h=max(4,int(h*0.28)); px=w//2-pot_w//2; py=base_y-pot_h
        rect(px,py,px+pot_w,base_y,CHAR)
        rect(px+1,py+1,px+pot_w-1,base_y-1,DARK)
        rect(px,py,px+pot_w,py+1,STONE)
        if prefix=='FCAN':
            rect(px+2,py+2,px+pot_w-2,base_y-2,MOSS)
        stems=3 if prefix=='CBRA' else 1
        for k in range(stems):
            sx=w//2+(k-(stems-1)/2)*w*0.22
            top_y=h*0.25+(abs(k-(stems-1)/2))*h*0.06
            line(sx,py,sx,top_y,(80,110,68),max(1,w//18))
            line(sx,py-h*0.12,sx-w*0.12,py-h*0.22,(98,124,78),max(1,w//22))
            ell(sx-w*0.13,py-h*0.23,max(1,w*0.12),max(1,w*0.06),(104,130,82))
            petal_cluster(sx,top_y,max(2,w*0.13),CREAM if (k%2==0) else LIGHT,RED if k%3 else GOLD)
        if prefix in ('CAND','FCAN'):
            petal_cluster(w*0.68,h*0.62,max(2,w*0.10),CREAM,GOLD)
        return encode_patch(img,w,h,left,top)

    if prefix in ITEM_KINDS:
        kind=ITEM_KINDS[prefix]
        cx=w/2.0; by=h-1
        if kind=='ammo' or kind=='shell' or kind=='rocket' or kind=='cell' or kind=='backpack':
            col={'ammo':AMBER,'shell':RED,'rocket':OLIVE,'cell':BLUE,'backpack':CHAR}[kind]
            bw=min(w-2,max(6,int(w*0.72))); bh=min(h-2,max(6,int(h*0.55)))
            x0=(w-bw)/2; y0=by-bh
            rect(x0,y0,x0+bw,by,DARK if kind!='backpack' else CHAR)
            rect(x0+1,y0+1,x0+bw-1,y0+max(2,bh*0.35),col)
            rect(x0,by-1,x0+bw,by,INK)
            if kind in ('ammo','shell'):
                for k in range(3):
                    sx=x0+bw*0.25+k*bw*0.25
                    rect(sx,by-bh*0.55,sx+max(1,bw*0.10),by-bh*0.15,GOLD if kind=='shell' else CREAM)
                    rect(sx,by-bh*0.55,sx+max(1,bw*0.10),by-bh*0.45,BRIGHTRED if kind=='shell' else STEEL)
            elif kind=='cell':
                for k in range(2): rect(x0+bw*0.25+k*bw*0.4,y0+bh*0.42,x0+bw*0.25+k*bw*0.4+max(1,bw*0.18),by-2,PALE)
            elif kind=='rocket':
                rect(x0+bw*0.25,y0+1,x0+bw*0.45,by-2,STEEL); rect(x0+bw*0.45,y0+2,x0+bw*0.85,y0+max(3,bh*0.30),BRIGHTRED)
            else:
                for k in range(2):
                    rect(x0+bw*0.2+k*bw*0.35,y0+bh*0.45,x0+bw*0.2+k*bw*0.35+bw*0.2,by-2,DARK)
                rect(cx-1,by-bh*0.45,cx+1,by-bh*0.15,RED)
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
        else:  # weapon pickup
            col={'PIST':STEEL,'SHOT':DEEP,'MGUN':STEEL,'LAUN':OLIVE,'PLAS':BLUE,'CSAW':LIGHTSTONE,'BFUG':CREAM}.get(prefix,STEEL)
            acc={'PIST':CREAM,'SHOT':AMBER,'MGUN':GOLD,'LAUN':BRIGHTRED,'PLAS':PALE,'CSAW':BRIGHTRED,'BFUG':GOLD}.get(prefix,AMBER)
            bw=min(w-2,max(8,int(w*0.82))); bh=min(h-2,max(5,int(h*0.45))); x0=(w-bw)/2; y0=by-bh
            if prefix=='PIST':
                rect(x0+bw*0.15,y0+bh*0.25,x0+bw*0.85,y0+bh*0.52,STEEL)
                rect(x0+bw*0.35,y0+bh*0.5,x0+bw*0.55,by,DARK)
                rect(x0+bw*0.72,y0+bh*0.30,x0+bw*0.86,y0+bh*0.45,CREAM)
            elif prefix=='SHOT':
                line(x0+bw*0.10,by-bh*0.35,x0+bw*0.90,y0+bh*0.30,LIGHTSTONE,max(2,h*0.11))
                line(x0+bw*0.08,by-bh*0.25,x0+bw*0.42,by-bh*0.10,DEEP,max(2,h*0.12))
                line(x0+bw*0.76,y0+bh*0.25,x0+bw*0.90,y0+bh*0.42,STEEL,max(1,h*0.08))
            elif prefix=='MGUN':
                rect(x0+bw*0.15,y0+bh*0.38,x0+bw*0.70,y0+bh*0.72,DARK)
                for k in range(4): rect(x0+bw*(0.62+k*0.07),y0+bh*0.42,x0+bw*(0.62+k*0.07)+max(1,bw*0.04),by-bh*0.05,STEEL)
                rect(x0+bw*0.22,y0+bh*0.52,x0+bw*0.45,y0+bh*0.62,AMBER)
            elif prefix=='LAUN':
                rect(x0+bw*0.12,by-bh*0.72,x0+bw*0.88,by-bh*0.35,OLIVE)
                rect(x0+bw*0.12,by-bh*0.52,x0+bw*0.88,by-bh*0.47,DARK)
                rect(x0+bw*0.70,by-bh*0.80,x0+bw*0.86,by-bh*0.65,BRIGHTRED)
            elif prefix=='PLAS':
                rect(x0+bw*0.15,y0+bh*0.35,x0+bw*0.75,y0+bh*0.68,STEEL)
                rect(x0+bw*0.55,y0+bh*0.25,x0+bw*0.86,y0+bh*0.55,BLUE)
                rect(x0+bw*0.25,y0+bh*0.48,x0+bw*0.45,y0+bh*0.58,PALE)
            elif prefix=='CSAW':
                rect(x0+bw*0.35,by-bh*0.75,x0+bw*0.55,by,CHAR)
                for k in range(4): rect(x0+bw*(0.10+k*0.19),y0+bh*0.22,x0+bw*(0.10+k*0.19)+bw*0.12,by-bh*0.18,STEEL)
                for k in range(4): rect(x0+bw*(0.12+k*0.19),y0+bh*0.18,x0+bw*(0.12+k*0.19)+bw*0.04,by-bh*0.22,LIGHTSTONE)
            else:
                rect(x0+bw*0.12,by-bh*0.78,x0+bw*0.88,by-bh*0.30,CREAM)
                rect(x0+bw*0.35,by-bh*0.68,x0+bw*0.65,by-bh*0.40,BLUE)
                ell(x0+bw*0.5,by-bh*0.54,bw*0.10,bh*0.12,GOLD)
                rect(x0+bw*0.26,by-bh*0.30,x0+bw*0.42,by,CHAR)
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
        if prefix in ('BEXP','RXPLOD'):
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
def _sfx_tone(buf, sr, t0, dur, f0, f1, amp, wave='sine', noise=0.0, attack=0.004, decay=5.0, rnd=None, release=0.025, vibrato=0.0):
    if rnd is None: rnd=random.Random(1)
    n=max(1,int(dur*sr)); start=max(0,int(t0*sr))
    phase=0.0; length=len(buf)
    for i in range(n):
        idx=start+i
        if idx>=length: break
        u=i/n; t=i/sr
        f=f0*pow(max(0.001,f1/f0),u) if f1>0 else f0
        if vibrato: f*=1.0+vibrato*math.sin(t*38.0)
        phase += f/sr
        ph=phase-math.floor(phase)
        if wave=='sine': v=math.sin(math.tau*phase)
        elif wave=='square': v=1.0 if math.sin(math.tau*phase)>=0 else -1.0
        elif wave=='saw': v=2.0*ph-1.0
        elif wave=='tri': v=4.0*abs(ph-0.5)-1.0
        else: v=0.0
        v=v*(1.0-noise)+rnd.uniform(-1.0,1.0)*noise
        env=min(1.0,t/max(0.0001,attack))*math.exp(-decay*u)
        env*=min(1.0,max(0.0,(dur-t)/max(0.0001,release)))
        buf[idx]+=v*amp*env

def make_sfx(name):
    n=name[2:].upper()
    sr=11025
    rnd=random.Random(hash_name(name))
    dur=0.22; events=[]
    if n=='PISTOL':
        dur=0.16; events=[(0,.035,330,140,.75,'square',.05,2,0),(0,.14,110,55,.55,'sine',.65,18,0),(0,.06,900,300,.25,'tri',.1,25,0.2)]
    elif n=='SHOTGN':
        dur=0.5; events=[(0,.09,520,160,.65,'square',.05,10,0),(0,.42,95,38,.85,'sine',.82,10,0),(0,.35,300,90,.3,'saw',.65,8,0.4)]
    elif n=='SGCOCK':
        dur=0.26; events=[(0,.05,900,380,.45,'square',.15,25,0),(0,.02,1400,700,.2,'tri',.1,40,0),(.10,.06,760,320,.38,'square',.12,22,0)]
    elif n.startswith('SAW'):
        dur=0.42 if n=='SAWUP' else 0.30
        f0,f1=(46,120) if n=='SAWUP' else ((76,80) if n=='SAWIDL' else ((88,100) if n=='SAWFUL' else (120,36)))
        events=[(0,dur,f0,f1,.42,'saw',.28,3,0.08),(0,dur,f0*2,f1*2,.18,'square',.1,4,0.1)]
        if n=='SAWHIT': events.append((0,.16,900,300,.45,'tri',.65,15,0.5))
    elif n=='RLAUNC':
        dur=0.36; events=[(0,.30,170,55,.55,'saw',.65,9,0.35),(0,.10,700,220,.35,'square',.1,20,0)]
    elif n in ('RXPLOD','FIRXPL','BAREXP'):
        dur=0.58; events=[(0,.52,92,28,.95,'sine',.88,9,0),(0,.40,260,70,.35,'saw',.7,14,0.5),(.02,.2,1100,260,.22,'tri',.65,22,0.5)]
    elif n=='FIRSHT':
        dur=0.30; events=[(0,.25,520,130,.55,'saw',.35,10,0.3),(0,.1,850,260,.3,'square',.1,20,0)]
    elif n in ('PSTART','PSTOP'):
        dur=0.22; f0,f1=(190,520) if n=='PSTART' else (520,180)
        events=[(0,dur,f0,f1,.36,'square',.18,5,0)]
    elif n in ('DOROPN','DORCLS'):
        dur=0.55; f0,f1=(65,62) if n=='DOROPN' else (62,54)
        events=[(0,dur,f0,f1,.45,'square',.3,1.5,0),(0,dur,150,230 if n=='DOROPN' else 150,.22,'saw',.15,3,0.12),(.04,dur*.8,460,320,.12,'tri',.2,6,0.25)]
    elif n in ('BDOPN','BDCLS'):
        dur=0.72; events=[(0,dur,54,44,.6,'square',.35,1.2,0),(0,dur,130,90,.22,'saw',.22,2.5,0.1),(.05,dur*.7,720,380,.12,'tri',.3,5,0.3)]
    elif n=='STNMOV':
        dur=0.40; events=[(0,dur,58,52,.48,'square',.35,1.5,0),(0,dur,210,180,.2,'tri',.2,4,0.1)]
    elif n in ('SWTCHN','SWTCHX'):
        dur=0.16; events=[(0,.02,1300,700,.28,'tri',.1,35,0),(.01,.13,680 if n=='SWTCHN' else 520,960 if n=='SWTCHN' else 720,.42,'sine',.05,7,0),(.01,.08,1360,1800,.16,'tri',.05,15,0.1)]
    elif n in ('PLPAIN','DMPAIN','POPAIN','OOF','OUCH'):
        dur=0.28; f0=240+hash_name(n)%160; events=[(0,dur,f0,f0*0.42,.5,'saw',.16,7,0.06),(0,.14,f0*2,f0*0.8,.22,'square',.1,10,0.06)]
    elif any(k in n for k in ('DETH','DIEHI','SKLDTH','CYBDTH')) or n.startswith('PODTH'):
        dur=0.65 if n!='PDIEHI' else 0.85; f0=330+hash_name(n)%140
        events=[(0,dur,f0,42,.52,'saw',.25,3.5,0.09),(0,dur*.8,f0*1.5,55,.22,'square',.18,4.5,0.14),(.05,dur*.6,700,90,.16,'tri',.35,7,0.3)]
    elif any(k in n for k in ('SIT','SGTATK','POSACT','BGACT','DMACT','SKLATK','CLAW')) or n in ('CLW'):
        dur=0.34
        if 'ATK' in n or 'ACT' in n or 'CLAW' in n:
            events=[(0,.18,900,220,.5,'saw',.25,12,0.3),(0,.1,320,160,.32,'square',.1,20,0)]
        else:
            f0=480+hash_name(n)%300
            events=[(0,.12,f0,f0*1.7,.4,'square',.08,8,0.2),(.10,.16,f0*1.7,f0*0.9,.34,'tri',.08,9,0.3)]
    elif n=='PLASMA':
        dur=0.24; events=[(0,.16,1000,260,.44,'saw',.15,10,0.45),(0,.08,1800,600,.22,'tri',.1,18,0.2)]
    elif n=='BFG':
        dur=0.75; events=[(0,.5,130,650,.55,'saw',.22,2,0.18),(0.35,.4,100,35,.8,'sine',.65,8,0.3)]
    elif n in ('PUNCH','HOOF'):
        dur=0.16; events=[(0,.14,125,48,.65,'sine',.45,16,0.5),(0,.05,500,140,.22,'square',.2,20,0)]
    elif n in ('TINK','METAL'):
        dur=0.24; f0=980+hash_name(n)%260; events=[(0,.2,f0,f0*0.82,.42,'tri',.05,9,0.2),(0,.12,f0*1.5,f0*1.1,.18,'sine',.02,12,0.1)]
    elif n=='SLOP':
        dur=0.22; events=[(0,.2,240,70,.42,'saw',.65,10,0.8)]
    elif n=='NOWAY':
        dur=0.26; events=[(0,.12,210,170,.38,'square',.05,4,0),(.12,.12,190,150,.36,'square',.05,4,0)]
    elif n in ('ITEMUP','WPNUP','ITMBK','GETPOW'):
        dur=0.45 if n!='GETPOW' else 0.65
        notes=(660,880,990) if n!='GETPOW' else (440,660,880,1320)
        for k,f in enumerate(notes):
            events.append((k*0.075,0.22,f,f*1.01,.34,'sine',0.01,8,0.25))
            events.append((k*0.075,0.12,f*2,f*2,.12,'tri',0.01,12,0.1))
    elif n=='TELEPT':
        dur=0.55; events=[(0,.5,210,1500,.32,'sine',.12,2.5,0.5),(0,.4,410,3000,.16,'tri',.12,4,0.4)]
    elif n=='JUMP':
        dur=0.2; events=[(0,.18,240,620,.24,'saw',.6,5,0.4)]
    elif n.startswith('SAW'):
        dur=0.32; events=[(0,dur,80,95,.4,'saw',.25,3,0.08)]
    else:
        dur=0.24; f0=360+hash_name(n)%520
        events=[(0,.2,f0,f0*0.72,.35,'tri',.14,8,0.2)]
    N=int(dur*sr); buf=[0.0]*N
    for ev in events:
        t0,d,f0,f1,amp,wave,noise,decay,vib=ev
        _sfx_tone(buf,sr,t0,d,f0,f1,amp,wave,noise,attack=0.004,decay=decay,rnd=rnd,release=0.03,vibrato=vib)
    peak=max(1e-6,max(abs(v) for v in buf))
    norm=0.86/peak
    pcm=bytes(max(0,min(255,int(round(128+v*norm*120)))) for v in buf)
    return struct.pack('<BBHI',3,0,sr,len(pcm))+pcm

# ---------- E1M1 decoration placement ----------
def patch_e1m1_things(payload):
    verts=raw('VERTEXES'); V=[struct.unpack_from('<hh',verts,i) for i in range(0,len(verts)-3,4)]
    ld=raw('LINEDEFS'); segs=[]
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
        for k,(da,rad,nt) in enumerate(((-28,46,34),(28,46,35),(-48,54,44),(48,54,44))):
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
if orig_lumps[e1_things_idx][0]=='THINGS':
    orig_lumps[e1_things_idx][1]=patch_e1m1_things(orig_lumps[e1_things_idx][1])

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
    elif name=='COLORMAP': payload=payload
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
    elif name.startswith('WINUM') and name[-1].isdigit():
        payload=make_digit_patch(payload,name[-1],CREAM)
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
audio_dir=os.path.join(os.path.dirname(__file__),'audio')
for lump,filename in (('LZREQ','requiem.ogg'),('LZLLB','lullaby.ogg')):
    ap=os.path.join(audio_dir,filename)
    if not os.path.exists(ap):
        raise SystemExit(f'missing audio asset {ap}')
    final.append([lump,open(ap,'rb').read()])
print('embedded music',len(final)-1,'remaining lumps',len(final),'size MB',round(sum(len(p) for _,p in final)/1024/1024,2))

write_wad(final,OUT)
print('wrote',OUT, os.path.getsize(OUT))
