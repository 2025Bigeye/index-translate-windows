"""Render draft raster previews for the Index-Translate icon set.
The SVG masters in this folder are the editable source; this script is for
previewing the design concepts at ICO-friendly sizes using Pillow only.
"""
from pathlib import Path
import math, sys
from PIL import Image, ImageDraw, ImageFilter

OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "_raster_tmp"
OUT.mkdir(parents=True, exist_ok=True)

PALETTES = {
 'app':     {'bg1':'#1C3457','bg2':'#10223C','accent':'#42E0C4','accent2':'#85F2DD','ink':'#F7FCFF'},
 'gui':     {'bg1':'#1C3457','bg2':'#10223C','accent':'#42E0C4','accent2':'#85F2DD','ink':'#F7FCFF'},
 'cli':     {'bg1':'#172E31','bg2':'#0D1C20','accent':'#55E6A5','accent2':'#8BFFCA','ink':'#F7FCFF'},
 'service': {'bg1':'#254477','bg2':'#13274A','accent':'#70D6FF','accent2':'#B0ECFF','ink':'#F7FCFF'},
 'config':  {'bg1':'#3A3155','bg2':'#211C3A','accent':'#F7BC6A','accent2':'#FFDDAA','ink':'#F7FCFF'},
 'uninstall':{'bg1':'#4A2E4A','bg2':'#2A1D31','accent':'#FF9DAA','accent2':'#FFC6CF','ink':'#F7FCFF'},
}

def gradient_bg(img, pal):
    w,h=img.size
    c1=tuple(int(pal['bg1'][i:i+2],16) for i in (1,3,5)); c2=tuple(int(pal['bg2'][i:i+2],16) for i in (1,3,5))
    px=img.load()
    for y in range(h):
        for x in range(w):
            t=0.56*(x/(w-1))+0.44*(y/(h-1))
            r=int(c1[0]+(c2[0]-c1[0])*t); g=int(c1[1]+(c2[1]-c1[1])*t); b=int(c1[2]+(c2[2]-c1[2])*t)
            dist=math.hypot((x/w)-0.26,(y/h)-0.20); hi=max(0.0,1.0-dist*2.2)*0.12
            px[x,y]=(min(255,int(r+255*hi)),min(255,int(g+255*hi)),min(255,int(b+255*hi)))
    return img

def draw_base(pal, sz=256):
    img=Image.new('RGBA',(sz,sz),(0,0,0,0)); bg=Image.new('RGB',(sz,sz)); gradient_bg(bg,pal)
    img.alpha_composite(bg.convert('RGBA'))
    m=Image.new('L',(sz*4,sz*4),0); ImageDraw.Draw(m).rounded_rectangle((0,0,sz*4-1,sz*4-1),radius=225*4,fill=255)
    img.putalpha(m.resize((sz,sz),Image.Resampling.LANCZOS))
    d=ImageDraw.Draw(img,'RGBA'); sc=sz/1024
    d.rounded_rectangle((2*sc,2*sc,1022*sc,1022*sc),radius=224*sc,outline=(255,255,255,40),width=max(1,int(7*sc)))
    return img,d,sc

def draw_app(sz=256):
    pal=PALETTES['app']; img,d,sc=draw_base(pal,sz)
    def P(*v): return tuple(int(round(x*sc)) for x in v)
    d.rounded_rectangle(P(270,270,650,565),radius=72*sc,fill='#30568B',outline='#5D8DC8',width=max(2,int(9*sc)))
    d.rounded_rectangle(P(372,385,762,684),radius=72*sc,fill=pal['accent'],outline='#9AF5E4',width=max(1,int(6*sc)))
    ink=pal['bg2']; rad=13*sc; writech='#BFD9F2'
    d.rounded_rectangle(P(332,344,558,373),radius=rad,fill=writech)
    d.rounded_rectangle(P(332,409,492,438),radius=rad,fill=writech)
    d.rounded_rectangle(P(332,474,430,503),radius=rad,fill=writech)
    d.rounded_rectangle(P(432,463,702,492),radius=rad,fill=ink)
    d.rounded_rectangle(P(432,531,636,560),radius=rad,fill=ink)
    d.rounded_rectangle(P(432,599,570,628),radius=rad,fill=ink)
    d.ellipse(P(700,640,815,755),fill=pal['bg1'],outline=pal['accent2'],width=max(2,int(10*sc)))
    col=pal['accent2']; aw=max(2,int(14*sc))
    d.line(P(723,697,792,697),fill=col,width=aw); d.line(P(792,697,764,669),fill=col,width=aw); d.line(P(792,697,764,725),fill=col,width=aw)
    d.ellipse(P(786,230,838,282),fill=pal['accent2']); d.ellipse(P(842,337,866,361),fill='#9AD8EC')
    return img

def draw_cli(sz=256):
    pal=PALETTES['cli']; img,d,sc=draw_base(pal,sz)
    def P(*v): return tuple(int(round(x*sc)) for x in v)
    d.rounded_rectangle(P(216,274,808,750),radius=84*sc,fill='#10252A',outline='#4E7477',width=max(2,int(12*sc)))
    for x,c in [(280,'#FF8D99'),(350,'#FFD36B'),(420,'#6DE1B0')]: d.ellipse(P(x-18,345-18,x+18,345+18),fill=c)
    d.line(P(250,408,774,408),fill='#355458',width=max(1,int(5*sc)))
    col=pal['accent']; w=max(3,int(48*sc)); r=24*sc
    d.line(P(315,485,412,558),fill=col,width=w); d.line(P(412,558,315,631),fill=col,width=w)
    for xx,yy in [(315,485),(412,558),(315,631)]: d.ellipse(P(xx-r,yy-r,xx+r,yy+r),fill=col)
    d.rounded_rectangle(P(465,641,708,682),radius=20*sc,fill=pal['accent2'])
    d.ellipse(P(746,252,800,306),fill=pal['accent2'])
    return img

def draw_service(sz=256, mode='play'):
    if mode=='play': pal=PALETTES['service']
    else: pal={'bg1':'#512E49','bg2':'#2C1A2F','accent':'#FFAE9C','accent2':'#FFD4C9','ink':'#F7FCFF'}
    img,d,sc=draw_base(pal,sz)
    def P(*v): return tuple(int(round(x*sc)) for x in v)
    col=pal['accent']
    d.ellipse(P(267,267,783,783),fill=None,outline='#4A7DB0' if mode=='play' else '#9A607C',width=max(2,int(18*sc)))
    d.ellipse(P(330,330,720,720),fill='#173760' if mode=='play' else '#3A223A',outline=col,width=max(2,int(14*sc)))
    if mode=='play':
        d.polygon([P(472,405),P(472,655),P(660,530)],fill=pal['accent'])
    else:
        d.rounded_rectangle(P(447,451,613,617),radius=28*sc,fill=pal['accent'])
    d.ellipse(P(258,730,330,802),fill=pal['accent2'])
    return img

def draw_config(sz=256):
    pal=PALETTES['config']; img,d,sc=draw_base(pal,sz)
    def P(*v): return tuple(int(round(x*sc)) for x in v)
    d.rounded_rectangle(P(235,275,775,755),radius=90*sc,fill='#2B2547',outline='#8872A8',width=max(2,int(11*sc)))
    for y,kx in [(372,420),(525,551),(678,480)]:
        d.rounded_rectangle(P(306,y-17,730,y+17),radius=17*sc,fill='#4A4069')
        d.rounded_rectangle(P(306,y-17,kx+17,y+17),radius=17*sc,fill=pal['accent'] if y==525 else '#917DC0')
        d.ellipse(P(kx-36,y-36,kx+36,y+36),fill=pal['ink'])
    d.ellipse(P(770,235,823,288),fill=pal['accent2'])
    return img

def draw_uninstall(sz=256):
    pal=PALETTES['uninstall']; img,d,sc=draw_base(pal,sz)
    def P(*v): return tuple(int(round(x*sc)) for x in v)
    d.rounded_rectangle(P(333,378,691,757),radius=58*sc,fill='#3B243B',outline='#D98E9B',width=max(2,int(13*sc)))
    d.rounded_rectangle(P(288,330,736,398),radius=30*sc,fill='#FFBFA8',outline='#FFD8CF',width=max(2,int(8*sc)))
    d.rounded_rectangle(P(433,268,591,332),radius=28*sc,fill='#4A2E4A',outline='#FFBFA8',width=max(2,int(12*sc)))
    for x in (413,512,611): d.line(P(x,469,x,657),fill=pal['accent'],width=max(2,int(20*sc)))
    d.ellipse(P(674,654,802,782),fill='#2A1A2B',outline='#FFD0B7',width=max(2,int(10*sc)))
    d.line(P(711,696,765,744),fill=pal['ink'],width=max(2,int(13*sc))); d.line(P(765,696,711,744),fill=pal['ink'],width=max(2,int(13*sc)))
    return img

DRAWERS={'app':draw_app,'gui':draw_app,'cli':draw_cli,'service':lambda sz:draw_service(sz,'play'),'service-start':lambda sz:draw_service(sz,'play'),'service-stop':lambda sz:draw_service(sz,'stop'),'config':draw_config,'uninstall':draw_uninstall}
if __name__=='__main__':
    for name,fn in DRAWERS.items():
        img=fn(256); img.save(OUT/f'{name}-256.png')
    print('previews written to',OUT)
