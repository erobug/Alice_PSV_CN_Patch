# -*- coding: utf-8 -*-
"""Render centered sys_btn01..10 on cleaned button backgrounds."""
from pathlib import Path
import argparse, csv
from PIL import Image, ImageDraw, ImageFont
from sysbtn_draw import with_glow, grad_layer
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent
SRC=ROOT/'resource_unpack'/'icons_ui'/'TGA_SCREEN_SYSMENU'
CSV=HERE/'screen_sysbtn_center_translations.csv'
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_SYSMENU') or '')
def layer(w,h,text,font,cx,cy,fill,stroke,sw=2,right=None):
    tmp=Image.new('RGBA',(w*2,h*2),(0,0,0,0)); d=ImageDraw.Draw(tmp)
    d.text((20,20),text,font=font,fill=fill,stroke_width=sw,stroke_fill=stroke)
    bb=tmp.getbbox(); g=tmp.crop(bb); gw,gh=g.size
    if right is not None:
        px=right-gw
    else:
        if cx-gw/2<0 or cx+gw/2>w or cy-gh/2<0 or cy+gh/2>h: raise ValueError('overflow %r'%text)
        px=int(round(cx-gw/2))
    lay=Image.new('RGBA',(w,h),(0,0,0,0)); lay.alpha_composite(g,(px,int(round(cy-gh/2))))
    return lay
def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default=str(HERE/'out_btn_center')); ap.add_argument('--preview',default=str(HERE/'preview_btn_center')); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); prev=Path(a.preview); prev.mkdir(parents=True,exist_ok=True)
    lab=(ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 18))
    for row in csv.DictReader(CSV.read_text(encoding='utf-8-sig').splitlines()):
        stem=row['image'].replace('.tga',''); bg=Image.open(HERE/row['bg']).convert('RGBA'); w,h=bg.size
        right_align = stem in {'sys_btn01','sys_btn02','sys_btn03','sys_btn04','sys_btn05'}
        if right_align:
            top=layer(w,h,row['chinese'],ImageFont.truetype(str(FONT),int(row['top_size'])),0,float(row['top_y']),(46,25,0,255),(255,170,195,255),right=303)
            bot=with_glow(grad_layer(w,h,row['chinese'],ImageFont.truetype(str(FONT),int(row['bottom_size'])),cy=float(row['bottom_y']),top=(246,135,182),bottom=(180,0,62),stroke=(255,255,255),sw=2,right=303))
        else:
            top=layer(w,h,row['chinese'],ImageFont.truetype(str(FONT),int(row['top_size'])),float(row['top_x']),float(row['top_y']),(46,25,0,255),(255,170,195,255))
            bot=with_glow(grad_layer(w,h,row['chinese'],ImageFont.truetype(str(FONT),int(row['bottom_size'])),cx=float(row['bottom_x']),cy=float(row['bottom_y']),top=(246,135,182),bottom=(180,0,62),stroke=(255,255,255),sw=2))
        im=Image.alpha_composite(bg,top); im=Image.alpha_composite(im,bot)
        im.save(out/(stem+'.png')); im.save(out/(stem+'.tga'),format='TGA',compression=None)
        src=Image.open(SRC/(stem+'.png')).convert('RGBA'); sheet=Image.new('RGB',(max(w,src.width)+20,h*2+70),(40,40,40)); d=ImageDraw.Draw(sheet)
        def flat(x):
            b=Image.new('RGBA',x.size,(40,40,40,255)); b.alpha_composite(x); return b.convert('RGB')
        d.text((6,4),stem+' ORIGINAL',fill=(255,220,80),font=lab); sheet.paste(flat(src),(10,26))
        d.text((6,h+34),stem+' CN',fill=(150,240,150),font=lab); sheet.paste(flat(im),(10,h+56))
        (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev/(stem+'_preview.png'))); print(stem)
    print('done ->',out)
if __name__=='__main__': main()
