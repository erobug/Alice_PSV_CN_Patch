# -*- coding: utf-8 -*-
"""sys_reset: clear old JP label, keep icons/hearts, draw CN label."""
from pathlib import Path
import argparse
from PIL import Image, ImageDraw, ImageFont
from sysbtn_draw import with_glow, grad_layer
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent
SRC=ROOT/'resource_unpack'/'icons_ui'/'TGA_SCREEN_SYSMENU'/'sys_reset.png'
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_SYSMENU') or '')

def solid(w,h,text,font,left,cy,fill,stroke,sw=2):
    tmp=Image.new('RGBA',(w*2,h*2),(0,0,0,0)); d=ImageDraw.Draw(tmp)
    d.text((20,20),text,font=font,fill=fill,stroke_width=sw,stroke_fill=stroke)
    bb=tmp.getbbox(); g=tmp.crop(bb); gw,gh=g.size
    lay=Image.new('RGBA',(w,h),(0,0,0,0)); lay.alpha_composite(g,(left,int(round(cy-gh/2))))
    return lay

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default=str(HERE/'out_reset')); ap.add_argument('--preview',default=str(HERE/'preview_reset')); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); prev=Path(a.preview); prev.mkdir(parents=True,exist_ok=True)
    src=Image.open(SRC).convert('RGBA'); base=src.copy()
    # clear only the old text strips; preserve left icon/colon and hearts
    base.paste((0,0,0,0),(52,43,206,72))
    base.paste((0,0,0,0),(52,120,177,153))
    font=ImageFont.truetype(str(FONT),20); text='恢复初始设定'
    top=with_glow(solid(236,156,text,font,56,57.0,(46,25,0,255),(255,225,230,255),2),radius=3.0,opacity=0.35,color=(255,225,230))
    bot=with_glow(grad_layer(236,156,text,font,left=56,cy=135.0,top=(246,135,182),bottom=(180,0,62),stroke=(255,255,255),sw=2),radius=4.0,opacity=0.65,color=(255,255,255))
    im=Image.alpha_composite(base,top); im=Image.alpha_composite(im,bot)
    im.save(out/'sys_reset.png'); im.save(out/'sys_reset.tga',format='TGA',compression=None)
    lab=(ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 18))
    sheet=Image.new('RGB',(256,156*2+70),(40,40,40)); d=ImageDraw.Draw(sheet)
    def flat(x):
        b=Image.new('RGBA',x.size,(40,40,40,255)); b.alpha_composite(x); return b.convert('RGB')
    d.text((6,4),'sys_reset ORIGINAL',fill=(255,220,80),font=lab); sheet.paste(flat(src),(10,26))
    d.text((6,190),'sys_reset CN',fill=(150,240,150),font=lab); sheet.paste(flat(im),(10,212))
    (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev/'sys_reset_preview.png')); print('done')
if __name__=='__main__': main()
