# -*- coding: utf-8 -*-
"""Render sys_plate labels (text-only transparent images), item-by-item centered."""
from pathlib import Path
import argparse, csv
from PIL import Image, ImageDraw, ImageFont
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent
SRC=ROOT/'resource_unpack'/'icons_ui'/'TGA_SCREEN_SYSMENU'
CSV=HERE/'screen_plate_translations.csv'
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_SYSMENU') or '')

def draw_line(w,h,text,font,cx,cy,fill=(50,29,0,255),stroke=(255,225,230,255),sw=2):
    tmp=Image.new('RGBA',(w*2,h*2),(0,0,0,0)); d=ImageDraw.Draw(tmp)
    d.text((20,20),text,font=font,fill=fill,stroke_width=sw,stroke_fill=stroke)
    bb=tmp.getbbox(); g=tmp.crop(bb); gw,gh=g.size
    lay=Image.new('RGBA',(w,h),(0,0,0,0)); lay.alpha_composite(g,(int(round(cx-gw/2)),int(round(cy-gh/2))))
    return lay

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default=str(HERE/'out_plate')); ap.add_argument('--preview',default=str(HERE/'preview_plate')); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); prev=Path(a.preview); prev.mkdir(parents=True,exist_ok=True)
    lab=(ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 18))
    for row in csv.DictReader(CSV.read_text(encoding='utf-8-sig').splitlines()):
        stem=row['image'].replace('.tga',''); src=Image.open(SRC/(stem+'.png')).convert('RGBA'); w,h=src.size
        centers=[float(x) for x in row['item_centers'].split('|')]
        texts=row['chinese'].split('|'); font=ImageFont.truetype(str(FONT),int(row['font_size']))
        im=Image.new('RGBA',(w,h),(0,0,0,0))
        for t,cx in zip(texts,centers):
            im=Image.alpha_composite(im,draw_line(w,h,t,font,cx,39.0))
        im.save(out/(stem+'.png')); im.save(out/(stem+'.tga'),format='TGA',compression=None)
        bg=Image.new('RGBA',(w,h),(245,245,245,255)); bg.alpha_composite(src); s1=bg.convert('RGB')
        bg2=Image.new('RGBA',(w,h),(245,245,245,255)); bg2.alpha_composite(im); s2=bg2.convert('RGB')
        sheet=Image.new('RGB',(w+10,h*2+60),(40,40,40)); d=ImageDraw.Draw(sheet); d.text((4,2),stem+' ORIGINAL',fill=(255,220,80),font=lab); sheet.paste(s1,(5,26)); d.text((4,h+32),stem+' CN',fill=(150,240,150),font=lab); sheet.paste(s2,(5,h+54)); (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev/(stem+'_preview.png')))
        print(stem)
    print('done ->',out)
if __name__=='__main__': main()
