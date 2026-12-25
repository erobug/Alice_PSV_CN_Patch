# -*- coding: utf-8 -*-
"""Render sys_btn_bgm..voice (left aligned) on exact shared bottom background."""
from pathlib import Path
import argparse, csv
from PIL import Image, ImageDraw, ImageFont
from sysbtn_draw import with_glow, grad_layer
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent
SRC=ROOT/'resource_unpack'/'icons_ui'/'TGA_SCREEN_SYSMENU'
DEFAULT_CSV=HERE/'screen_sysmenu_translations.csv'
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_SYSMENU') or '')
BG=HERE/'clean_btn_bgm_voice.png'


def layer(w,h,text,font,left,cy,fill,stroke,sw=2):
    tmp=Image.new('RGBA',(w*2,h*2),(0,0,0,0)); d=ImageDraw.Draw(tmp)
    d.text((20,20),text,font=font,fill=fill,stroke_width=sw,stroke_fill=stroke)
    bb=tmp.getbbox(); g=tmp.crop(bb); gw,gh=g.size
    if left+gw>w: raise ValueError('overflow %r width %d' % (text,gw))
    lay=Image.new('RGBA',(w,h),(0,0,0,0)); lay.alpha_composite(g,(left,int(round(cy-gh/2))))
    return lay


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default=str(HERE/'out_btn12')); ap.add_argument('--preview',default=str(HERE/'preview_btn12')); args=ap.parse_args()
    out=Path(args.out); out.mkdir(parents=True,exist_ok=True); prev=Path(args.preview); prev.mkdir(parents=True,exist_ok=True)
    bg=Image.open(BG).convert('RGBA'); rows=list(csv.DictReader(DEFAULT_CSV.read_text(encoding='utf-8-sig').splitlines()))
    lab=(ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 18))
    for row in rows:
        stem=row['image'].replace('.tga',''); text=row['chinese']
        ft=ImageFont.truetype(str(FONT),int(row['font_size_top'])); fb=ImageFont.truetype(str(FONT),int(row['font_size_bottom']))
        top=layer(236,156,text,ft,16,38.5,(46,25,0,255),(255,170,195,255),2)
        bot=with_glow(grad_layer(236,156,text,fb,left=16,cy=116.0,top=(246,135,182),bottom=(180,0,62),stroke=(255,255,255),sw=2))
        im=Image.alpha_composite(bg,top); im=Image.alpha_composite(im,bot)
        im.save(out/(stem+'.png')); im.save(out/(stem+'.tga'),format='TGA',compression=None)
        src=Image.open(SRC/(stem+'.png')).convert('RGBA')
        sheet=Image.new('RGB',(256,156*2+80),(40,40,40)); d=ImageDraw.Draw(sheet)
        d.text((6,4),stem+' ORIGINAL',fill=(255,220,80),font=lab); sheet.paste(_flat(src),(10,28))
        d.text((6,200),stem+' CN',fill=(150,240,150),font=lab); sheet.paste(_flat(im),(10,224))
        (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev/(stem+'_preview.png'))); print(stem)
    print('done ->',out)

def _flat(im):
    b=Image.new('RGBA',im.size,(40,40,40,255)); b.alpha_composite(im.convert('RGBA')); return b.convert('RGB')

if __name__=='__main__': main()
