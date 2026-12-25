# -*- coding: utf-8 -*-
from PIL import Image, ImageDraw, ImageFilter


def with_glow(lay, radius=4.0, opacity=0.45, color=(255, 255, 255)):
    """Add a soft outer glow behind an RGBA text layer."""
    a = lay.getchannel('A').filter(ImageFilter.GaussianBlur(radius)).point(lambda v: int(v * opacity))
    g = Image.new('RGBA', lay.size, (*color, 0))
    g.putalpha(a)
    return Image.alpha_composite(g, lay)


def _masks(w, h, text, font, sw):
    big = (w * 2, h * 2)
    m = Image.new('L', big, 0)
    d = ImageDraw.Draw(m)
    d.text((20, 20), text, font=font, fill=255, stroke_width=sw, stroke_fill=255)
    bb = m.getbbox()
    outline = m.crop(bb)
    f = Image.new('L', big, 0)
    d2 = ImageDraw.Draw(f)
    d2.text((20, 20), text, font=font, fill=255)
    fill = f.crop(bb)
    return outline, fill


def _vertical_gradient(size, top, bottom):
    w, h = size
    g = Image.new('RGBA', size)
    p = g.load()
    for y in range(h):
        t = y / max(1, h - 1)
        c = tuple(int(round(top[i] + (bottom[i] - top[i]) * t)) for i in range(3)) + (255,)
        for x in range(w):
            p[x, y] = c
    return g


def grad_layer(w, h, text, font, cx=None, cy=None, top=(246, 135, 182), bottom=(180, 0, 62),
               stroke=(255, 255, 255), sw=2, left=None, right=None):
    """Render text with a top-to-bottom gradient fill and an opaque outline."""
    outline, fill = _masks(w, h, text, font, sw)
    gw, gh = outline.size
    grad = _vertical_gradient((gw, gh), top, bottom)
    fill_layer = Image.new('RGBA', (gw, gh), (0, 0, 0, 0))
    fill_layer.paste(grad, (0, 0), fill)
    outline_layer = Image.new('RGBA', (gw, gh), (*stroke, 0))
    outline_layer.putalpha(outline)
    glyph = Image.alpha_composite(outline_layer, fill_layer)
    if left is not None:
        if left + gw > w:
            raise ValueError('overflow %r width %d' % (text, gw))
        px, py = left, int(round(cy - gh / 2))
    elif right is not None:
        if right - gw < 0:
            raise ValueError('overflow %r width %d' % (text, gw))
        px, py = right - gw, int(round(cy - gh / 2))
    else:
        if cx - gw / 2 < 0 or cx + gw / 2 > w or cy - gh / 2 < 0 or cy + gh / 2 > h:
            raise ValueError('overflow %r' % text)
        px, py = int(round(cx - gw / 2)), int(round(cy - gh / 2))
    lay = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    lay.alpha_composite(glyph, (px, py))
    return lay
