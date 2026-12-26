"""Generate readable 16:9 title and scene cards; these are graphic cards, not AI photographs."""
from pathlib import Path
import hashlib, textwrap
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H = 1920, 1080
PALETTES = [((12,35,29),(41,105,76)), ((20,32,54),(54,104,145)), ((50,30,58),(130,72,91))]
def _font(size):
    for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf","/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]:
        try: return ImageFont.truetype(p,size)
        except OSError: pass
    return ImageFont.load_default()
def make_card(title, body, path):
    seed=int(hashlib.sha256((title+body).encode()).hexdigest()[:8],16)
    c1,c2=PALETTES[seed%len(PALETTES)]
    x=np.linspace(0,1,W,dtype=np.float32)[None,:,None]
    y=np.linspace(0,1,H,dtype=np.float32)[:,None,None]
    t=np.clip((x+y)/2,0,1)
    a=np.array(c1,dtype=np.float32)[None,None,:]
    b=np.array(c2,dtype=np.float32)[None,None,:]
    arr=(a*(1-t)+b*t).clip(0,255).astype("uint8")
    img=Image.fromarray(arr)
    draw=ImageDraw.Draw(img)
    draw.rectangle((90,90,W-90,H-90),outline=(210,232,197),width=3)
    draw.text((140,150),"SHINING SAVE STUDIO",font=_font(28),fill=(205,235,160))
    y0=420
    for line in textwrap.wrap(title, width=30)[:3]:
        draw.text((140,y0),line,font=_font(76),fill="white",stroke_width=2,stroke_fill=(0,0,0))
        y0+=100
    draw.rectangle((140,y0+25,430,y0+33),fill=(205,235,160))
    y0+=85
    for line in textwrap.wrap(body, width=75)[:6]:
        draw.text((140,y0),line,font=_font(34),fill=(239,243,232))
        y0+=52
    img.save(path,"PNG")
    return str(path)
