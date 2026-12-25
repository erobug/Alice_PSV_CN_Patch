# -*- coding: utf-8 -*-
"""sys_vname_cha01..10/99: precise old-name cleanup, Chinese names, gradient + glow."""
from pathlib import Path
import argparse, csv
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from sysbtn_draw import with_glow, grad_layer
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent
SRC=ROOT/'resource_unpack'/'icons_ui'/'TGA_SCREEN_SYSMENU'
CSV=HERE/'screen_vname_translations.csv'
CLEAN=HERE/'vname_clean_cha99.png'
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_SYSMENU') or '')
W,H=236,156

def pixel_dark(p): return p[3]>=230 and p[0]<115 and p[1]<90 and p[2]<65 and p[0]>=p[1]>=p[2]
def pixel_pink(p): return p[3]>=230 and p[0]>150 and p[0]-p[1]>65

def text_mask(im, r=3):
    px=im.load(); core=Image.new('L',(W,78),0); cp=core.load()
    for y in range(78):
        for x in range(100,W):
            if pixel_dark(px[x,y]) and pixel_pink(px[x,y+78]):
                cp[x,y]=255
    m_top=core.filter(ImageFilter.MaxFilter(2*r+1))
    m_bot=core.filter(ImageFilter.MaxFilter(2*r+1))
    return m_top,m_bot

def layer(w,h,text,font,cx,cy,fill,stroke,sw=2):
    tmp=Image.new('RGBA',(w*2,h*2),(0,0,0,0)); d=ImageDraw.Draw(tmp)
    d.text((20,20),text,font=font,fill=fill,stroke_width=sw,stroke_fill=stroke)
    bb=tmp.getbbox(); g=tmp.crop(bb); gw,gh=g.size
    lay=Image.new('RGBA',(w,h),(0,0,0,0)); lay.alpha_composite(g,(int(round(cx-gw/2)),int(round(cy-gh/2))))
    return lay

def overwrite_rect(base, clean, box):
    """Direct RGBA overwrite (no alpha compositing / no ghosting)."""
    x0,y0,x1,y1=box
    base.paste(clean.crop(box),(x0,y0))

def overwrite_mask(base, clean, mask, y0, guard=None):
    bp=base.load(); sp=clean.crop((0,y0,W,y0+78)).load(); mp=mask.load()
    for y in range(78):
        for x in range(W):
            if mp[x,y] and (guard is None or not guard(x,y+y0)):
                bp[x,y+y0]=sp[x,y]

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default=str(HERE/'out_vname')); ap.add_argument('--preview',default=str(HERE/'preview_vname')); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); prev=Path(a.preview); prev.mkdir(parents=True,exist_ok=True)
    clean=Image.open(CLEAN).convert('RGBA'); clean.load()
    lab=(ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 18))
    ft=ImageFont.truetype(str(FONT),26); fb=ImageFont.truetype(str(FONT),26)
    # low-coverage names: small clean rectangles cover the old text tails
    rects={
        'sys_vname_cha02':(118,220),
        'sys_vname_cha05':(124,214),
        'sys_vname_cha06':(135,205),
        'sys_vname_cha07':(116,222),
        'sys_vname_cha09':(126,213),
    }
    for row in csv.DictReader(CSV.read_text(encoding='utf-8-sig').splitlines()):
        stem=row['image'].replace('.tga',''); im=Image.open(SRC/(stem+'.png')).convert('RGBA')
        base=im.copy(); mt,mb=text_mask(im,3)
        # top black text (same size/location as the pink state), bottom pink gradient
        top=with_glow(layer(W,H,row['chinese'],ft,168.5,38.5,(46,25,0,255),(255,225,230,255),2),radius=3.0,opacity=0.35,color=(255,225,230))
        bot=with_glow(grad_layer(W,H,row['chinese'],fb,cx=168.5,cy=116.5,top=(242,122,172),bottom=(201,40,99),stroke=(255,255,255),sw=2),radius=4.0,opacity=0.65,color=(255,255,255))
        if stem in rects:
            x0,x1=rects[stem]
            overwrite_rect(base,clean,(x0,20,x1,65))
            overwrite_rect(base,clean,(x0,96,x1,142))
        elif stem=='sys_vname_cha01':
            # precise old pixels only; keep shoulder/heart pixels untouched
            def guard(x,y):
                if y>=126 and x<=142: return True
                if y>=46 and x<=143: return True
                return False
            overwrite_mask(base,clean,mt,0,guard)
            overwrite_mask(base,clean,mb,78,guard)
        elif stem=='sys_vname_cha03':
            # small, targeted refills; keep the scythe (handle/blade) from the original
            boxes=[(112,107,123,113),(141,112,146,120),(167,108,174,116),(164,117,174,128),(184,102,236,132)]
            for x0,y0,x1,y1 in boxes:
                overwrite_rect(base,clean,(x0,y0-78,x1,y1-78))
                overwrite_rect(base,clean,(x0,y0,x1,y1))
            def scythe_guard(x,y):
                yt = y if y < 78 else y - 78
                if x <= 143 and yt <= 33:
                    return True
                xr = round(166.5 - (yt - 25) * 0.28)
                if 152 <= x <= xr and yt <= 42:
                    return True
                if 142 <= x <= round(161 - (yt - 42) * 0.5) and yt >= 42:
                    return True
                return False
            overwrite_mask(base,clean,mt,0,scythe_guard)
            overwrite_mask(base,clean,mb,78,scythe_guard)
            # old 'ー' right tip on the blade: clone from clean blade above (slope 1/4)
            op=base.load(); oo=im.load()
            for y in list(range(37,42))+list(range(115,120)):
                for x in range(154,164):
                    op[x,y]=oo[x+2,y-8]
        elif stem=='sys_vname_cha99':
            overwrite_rect(base,clean,(144,20,195,60))
            # bottom: clean old glyph pixels; then rebuild the top-of-人 region from
            # a pure row gradient and restore the intact big heart from the original
            overwrite_mask(base,clean,mb,78)
            op=base.load(); ip=im.load()
            # rebuild the whole old-name strip as smooth background (no hard vertical cut)
            for y in range(98,129):
                rgb=ip[234,y][:3]; al=ip[130,y][3]; ar=ip[234,y][3]
                for x in range(145,207):
                    t=(x-130)/(234-130)
                    op[x,y]=(*rgb,int(round(al+(ar-al)*t)))
            # then put the intact big heart back from the original
            for y in range(107,125):
                for x in range(191,207):
                    op[x,y]=ip[x,y]
            for y in range(112,120):
                op[190,y]=ip[190,y]
        else:
            overwrite_mask(base,clean,mt,0)
            overwrite_mask(base,clean,mb,78)
        imout=Image.alpha_composite(base,top); imout=Image.alpha_composite(imout,bot)
        imout.save(out/(stem+'.png')); imout.save(out/(stem+'.tga'),format='TGA',compression=None)
        sheet=Image.new('RGB',(W+20,H*2+70),(40,40,40)); d=ImageDraw.Draw(sheet)
        def flat(x):
            b=Image.new('RGBA',x.size,(40,40,40,255)); b.alpha_composite(x); return b.convert('RGB')
        d.text((6,4),stem+' ORIGINAL',fill=(255,220,80),font=lab); sheet.paste(flat(im),(10,26))
        d.text((6,H+36),stem+' CN',fill=(150,240,150),font=lab); sheet.paste(flat(imout),(10,H+58))
        (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev/(stem+'_preview.png'))); print(stem)
    print('done ->',out)
if __name__=='__main__': main()
