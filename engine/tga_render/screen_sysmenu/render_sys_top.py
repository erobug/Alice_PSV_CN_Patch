# -*- coding: utf-8 -*-
"""sys_top_bg01_cha01..10: cover tiny description area with bg99 crop, then draw Chinese."""
from pathlib import Path
import argparse, csv
from PIL import Image, ImageDraw, ImageFont
HERE=Path(__file__).resolve().parent; ROOT=HERE.parent
SRC=ROOT/'resource_unpack'/'icons_ui'/'TGA_SCREEN_SYSMENU'
CSV=HERE/'screen_top_translations.csv'
FONT=Path(__import__("os").environ.get('ALICE_FONT_IMG_SYSMENU') or '')
# only the text rectangle, not the whole pill; bg99 is the clean reference for this small region
CROP=(602,466,716,515)
LINES=[('剧情进度',477.5),('当前好感度',501.5)]

def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--out',default=str(HERE/'out_top')); ap.add_argument('--preview',default=str(HERE/'preview_top')); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); prev=Path(a.preview); prev.mkdir(parents=True,exist_ok=True)
    ref=Image.open(SRC/'sys_top_bg99.png').convert('RGBA')
    lab=(ImageFont.load_default() if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' or not Path(r'C:\Windows\Fonts\msyh.ttc').exists() else ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc', 18))
    for row in csv.DictReader(CSV.read_text(encoding='utf-8-sig').splitlines()):
        stem=row['image'].replace('.tga',''); src=Image.open(SRC/(stem+'.png')).convert('RGBA')
        clean=src.copy(); clean.paste(ref.crop(CROP),(CROP[0],CROP[1]))
        font=ImageFont.truetype(str(FONT),int(row['font_size']))
        layer=Image.new('RGBA',src.size,(0,0,0,0)); d=ImageDraw.Draw(layer)
        lines=row['chinese'].replace('[br]','\n').split('\n')
        for idx, txt in enumerate(lines):
            cy = 477.5 if idx == 0 else 501.5
            tmp=Image.new('RGBA',(src.width*2,src.height*2),(0,0,0,0)); td=ImageDraw.Draw(tmp)
            td.text((20,20),txt,font=font,fill=(46,25,0,255),stroke_width=1,stroke_fill=(255,225,230,255))
            bb=tmp.getbbox(); g=tmp.crop(bb); gw,gh=g.size
            layer.alpha_composite(g,(607,int(round(cy-gh/2))))
        im=Image.alpha_composite(clean,layer)
        im.save(out/(stem+'.png')); im.save(out/(stem+'.tga'),format='TGA',compression=None)
        b=Image.new('RGBA',src.size,(40,40,40,255)); b.alpha_composite(src); s1=b.convert('RGB')
        b2=Image.new('RGBA',src.size,(40,40,40,255)); b2.alpha_composite(im); s2=b2.convert('RGB')
        sheet=Image.new('RGB',(760,2*150+50),(35,35,35)); sh=ImageDraw.Draw(sheet)
        sh.text((4,2),stem+' ORIGINAL',fill=(255,220,80),font=lab); sheet.paste(s1.crop((560,430,950,530)).resize((780,200)),(0,22))
        sh.text((4,222),stem+' CN',fill=(150,240,150),font=lab); sheet.paste(s2.crop((560,430,950,530)).resize((780,200)),(0,242))
        (None if __import__('os').environ.get('ALICE_NO_PREVIEW') == '1' else sheet.save(prev/(stem+'_preview.png')))
        print(stem)
    print('done ->',out)
if __name__=='__main__': main()
