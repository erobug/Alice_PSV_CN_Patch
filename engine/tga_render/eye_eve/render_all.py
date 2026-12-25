# -*- coding: utf-8 -*-
"""Render all Japanese eye_eve e/o labels with the approved font/style, right aligned."""
from pathlib import Path
import csv
from PIL import Image, ImageDraw, ImageFont
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent
SRC=ROOT/'resource_unpack'/'cg'/'TGA_EVENT_CG'
CSV=ROOT/'image_eve_samples'/'eye_eve_texts.csv'
OUT=HERE/'out'; OUT.mkdir(parents=True,exist_ok=True)
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_EVE') or r'E:\BDRIP\超级字体整合包 XZ\完整包\Founder Type（方正）\简繁\ttf\方正兰亭圆_GBK_粗.ttf')
W,H=670,62; SS=3; RED=(220,34,4,255); WHITE=(255,255,255,255)

def render(text, base_size=46):
    font=ImageFont.truetype(str(FONT),base_size*SS)
    while True:
        tmp=Image.new('RGBA',(W*SS*2,H*SS*2),(0,0,0,0)); d=ImageDraw.Draw(tmp)
        d.text((40,40),text,font=font,fill=RED,stroke_width=6*SS,stroke_fill=WHITE)
        bb=tmp.getbbox(); g=tmp.crop(bb)
        w,h=g.size; shear=0.20; pad=int(shear*h)+2
        sheared=g.transform((w+pad,h),Image.Transform.AFFINE,(1,shear,-shear*h,0,1,0),resample=Image.Resampling.BICUBIC)
        bb2=sheared.getbbox(); sheared=sheared.crop(bb2)
        if sheared.width <= 660*SS or base_size <= 28:
            break
        base_size -= 2; font=ImageFont.truetype(str(FONT),base_size*SS)
    layer=Image.new('RGBA',(W*SS,H*SS),(0,0,0,0))
    layer.alpha_composite(sheared,((666*SS)-sheared.width,int(30.5*SS-sheared.height/2)))
    return layer.resize((W,H),Image.Resampling.LANCZOS)

rows=[r for r in csv.DictReader(CSV.open(encoding='utf-8-sig')) if r['filename'].startswith('eye_eve_')]
count=0
for r in rows:
    stem=Path(r['filename']).stem; text=r['translation'].strip()
    if not text: continue
    im=render(text)
    im.save(OUT/(stem+'.png')); im.save(OUT/(stem+'.tga'),format='TGA',compression=None)
    count+=1
print('rendered',count)
