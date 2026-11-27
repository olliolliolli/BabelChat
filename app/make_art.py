"""Dev tool (not part of the app): draws BabelChat's WoW-style chrome - buttons, tabs,
input field, icons - anti-aliased with Pillow and writes it into bc_art.py as base64 PNGs,
together with the colour palettes. Run after changing a palette or a shape:
    python make_art.py
The app itself needs no Pillow: Tk shows the PNGs, 1-px columns are stretched with zoom()."""
import io, os, base64
from PIL import Image, ImageDraw, ImageFilter

SS = 4   # supersampling

# Chrome colours. 'Classic WoW' is taken from the design concept (dark brown-black frame,
# gold-edged tabs, gold icons); 'RevUI' is the RevUI palette (deep green, soft gold).
PALETTE = {
 'Classic WoW': dict(
    frame='#0b0907', edge='#4d463d', edge_top='#6e675c',
    bar_top='#2a241d', bar_bot='#181410', bar_line='#3d372e', bar_shade='#0a0806',
    strip_top='#1a1612', strip_bot='#15120f', box='#16120f', box_line='#4f4538',
    in_top='#221d16', in_bot='#18140f', in_line='#3d372e',
    field='#0f0c0a', field_edge='#93763a', field_edge_bot='#6e5a2a',
    gold_hi='#fff0a8', gold='#f2c23a', gold_lo='#a8721a', gold_dark='#2e1f05',
    btn_top='#29241e', btn_bot='#121010', btn_edge='#5a5349', btn_edge_hi='#8a8276',
    btn_hot_top='#3a332a', btn_hot_bot='#1c1814', btn_hot_edge='#a0968a',
    close_top='#681610', close_bot='#3a0806', close_edge='#8c3226', close_hot_top='#b0301f', close_hot_bot='#661209',
    logo_top='#1f1b16', logo_bot='#0f0d0a', logo_edge_hi='#b0aa9e', logo_edge='#5a554c',
    tab_top='#231b12', tab_bot='#130e09', tab_edge='#403a31',
    tab_hot_top='#2e2416', tab_hot_bot='#19130c', tab_hot_edge='#615849',
    tab_sel_top='#4d3711', tab_sel_bot='#271a08', tab_sel_edge='#c99f2c', tab_sel_hi='#f2cd5e',
    title='#ffd100', tab_fg='#a8956f', tab_hot_fg='#e0cfa6', tab_sel_fg='#ffd24a', tab_new_fg='#fff3c4',
    text='#ffffff', stamp='#9d9589', hint='#87827c', menu='#1a1612', menu_hot='#3a2c12', grip='#8a7a52'),
 'RevUI': dict(
    frame='#06100b', edge='#2c3b2f', edge_top='#3e5242',
    bar_top='#17271f', bar_bot='#0f1a15', bar_line='#2c3b2f', bar_shade='#050b08',
    strip_top='#0f1a15', strip_bot='#0c1611', box='#0a130f', box_line='#2c3b2f',
    in_top='#13221b', in_bot='#0f1a15', in_line='#2c3b2f',
    field='#08100c', field_edge='#696545', field_edge_bot='#4f4c34',
    gold_hi='#f6e3b4', gold='#d9b26d', gold_lo='#8f6f38', gold_dark='#1f1708',
    btn_top='#1a2b22', btn_bot='#0d1611', btn_edge='#2c3b2f', btn_edge_hi='#3d5142',
    btn_hot_top='#243a2e', btn_hot_bot='#122019', btn_hot_edge='#4d6552',
    close_top='#4a1a14', close_bot='#2a0c09', close_edge='#6a2c22', close_hot_top='#64231a', close_hot_bot='#36100b',
    logo_top='#15251d', logo_bot='#0a130f', logo_edge_hi='#696545', logo_edge='#2c3b2f',
    tab_top='#152620', tab_bot='#0e1914', tab_edge='#2c3b2f',
    tab_hot_top='#1c3128', tab_hot_bot='#122019', tab_hot_edge='#47604c',
    tab_sel_top='#25402f', tab_sel_bot='#15241b', tab_sel_edge='#696545', tab_sel_hi='#d9b26d',
    title='#d9b26d', tab_fg='#9aa88f', tab_hot_fg='#e6dcc0', tab_sel_fg='#f1e6c8', tab_new_fg='#f6e3b4',
    text='#f1e6c8', stamp='#7f8c80', hint='#6f7c70', menu='#0f1a15', menu_hot='#25402f', grip='#696545'),
}

# sizes at 1x (the app uses the same numbers)
TITLE_H, TAB_H, CAP, FIELD_H, INPUT_H = 28, 22, 6, 24, 34
BTN, LOGO, IBTN = (26, 22), (30, 26), (30, 26)


def rgb(h): h = h.lstrip('#'); return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def grad(w, h, stops):
    """vertical gradient (RGB), stops = [(0..1, '#rrggbb'), ...]"""
    col = Image.new('RGB', (1, h))
    for y in range(h):
        t = y / max(1, h - 1)
        for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
            if p0 <= t <= p1:
                k = 0 if p1 == p0 else (t - p0) / (p1 - p0)
                a, b = rgb(c0), rgb(c1)
                col.putpixel((0, y), tuple(round(a[j] + (b[j] - a[j]) * k) for j in range(3)))
                break
    return col.resize((w, h), Image.NEAREST)


def paint(im, mask, fill):
    src = (Image.new('RGB', im.size, rgb(fill)) if isinstance(fill, str) else fill).convert('RGBA')
    src.putalpha(mask)
    im.alpha_composite(src)


def rrect(size, box, r, extend_down=0):
    """L mask with a rounded rectangle; extend_down pushes the bottom edge out of the
    image so only the top corners are round (tabs)"""
    m = Image.new('L', size, 0)
    x0, y0, x1, y1 = box
    ImageDraw.Draw(m).rounded_rectangle((x0, y0, x1, y1 + extend_down), radius=max(0, r), fill=255)
    return m


def down(im, w, h):
    """supersampled RGBA -> 1x, premultiplied so edges do not get dark halos"""
    return im.convert('RGBa').resize((w, h), Image.LANCZOS).convert('RGBA')


def framed(w, h, r, top, bot, edge, edge_hi=None, outer=None, extend_down=0, inner_hi=None):
    """rounded box: optional dark outer ring, 1px edge (lighter on top), gradient fill"""
    W, H = w * SS, h * SS
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    k = 0
    if outer:
        paint(im, rrect((W, H), (0, 0, W - 1, H - 1), r * SS, extend_down), outer); k = SS
    ring = rrect((W, H), (k, k, W - 1 - k, H - 1 - k), r * SS - k, extend_down)
    paint(im, ring, grad(W, H, [(0, edge_hi or edge), (0.35, edge), (1, edge)]))
    s = k + SS
    paint(im, rrect((W, H), (s, s, W - 1 - s, H - 1 - s), r * SS - s, extend_down), grad(W, H, [(0, top), (1, bot)]))
    if inner_hi:   # thin light line just inside the top edge (selected tab)
        hi = rrect((W, H), (s, s, W - 1 - s, H - 1 - s), r * SS - s, extend_down)
        cut = rrect((W, H), (s, s + SS, W - 1 - s, H - 1 - s), r * SS - s, extend_down)
        from PIL import ImageChops
        line = ImageChops.subtract(hi, cut).point(lambda v: v * 0.55)
        paint(im, line, inner_hi)
    return im


def gold(w, h, shape, P, outline=1.0):
    """gold icon with a dark outline: shape(draw, W, H, ss) draws white on a mask; it may
    return a second mask with dark details (dots, face)"""
    W, H = w * SS, h * SS
    m = Image.new('L', (W, H), 0)
    det = shape(ImageDraw.Draw(m), W, H, SS)
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    n = max(3, int(outline * SS) * 2 + 1)
    paint(im, m.filter(ImageFilter.MaxFilter(n)), P['gold_dark'])
    paint(im, m, grad(W, H, [(0, P['gold_hi']), (0.42, P['gold']), (1, P['gold_lo'])]))
    if det is not None:
        paint(im, det, P['gold_dark'])
    return im


# ---------- icon shapes (W, H at supersampled size) ----------
def bubble(dots):
    def f(d, W, H, s):
        d.ellipse((0.06 * W, 0.04 * H, 0.94 * W, 0.78 * H), fill=255)
        d.polygon([(0.22 * W, 0.62 * H), (0.14 * W, 0.98 * H), (0.48 * W, 0.70 * H)], fill=255)
        if not dots: return None
        m = Image.new('L', (W, H), 0); dd = ImageDraw.Draw(m)
        r = 0.065 * W
        for cx in (0.31, 0.5, 0.69):
            dd.ellipse((cx * W - r, 0.41 * H - r, cx * W + r, 0.41 * H + r), fill=255)
        return m
    return f


def gear(d, W, H, s):
    import math
    cx, cy = W / 2, H / 2
    R, r_in, hole = 0.47 * W, 0.33 * W, 0.15 * W
    pts = []
    teeth = 8
    for i in range(teeth * 4):
        a = (i / (teeth * 4)) * 2 * math.pi
        rr = R if (i % 4) in (1, 2) else r_in + 0.03 * W
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=255)
    d.ellipse((cx - r_in - 0.03 * W, cy - r_in - 0.03 * W, cx + r_in + 0.03 * W, cy + r_in + 0.03 * W), fill=255)
    d.ellipse((cx - hole, cy - hole, cx + hole, cy + hole), fill=0)
    return None


def minus(d, W, H, s):
    d.rounded_rectangle((0.1 * W, 0.42 * H, 0.9 * W, 0.62 * H), radius=0.06 * H, fill=255)
    return None


def cross(d, W, H, s):
    w = 0.2 * W
    for a, b in (((0.2, 0.2), (0.8, 0.8)), ((0.8, 0.2), (0.2, 0.8))):
        d.line((a[0] * W, a[1] * H, b[0] * W, b[1] * H), fill=255, width=int(w))
        for x, y in (a, b):
            d.ellipse((x * W - w / 2, y * H - w / 2, x * W + w / 2, y * H + w / 2), fill=255)
    return None


def smiley(d, W, H, s):
    d.ellipse((0.04 * W, 0.04 * H, 0.96 * W, 0.96 * H), fill=255)
    m = Image.new('L', (W, H), 0); dd = ImageDraw.Draw(m)
    for cx in (0.35, 0.65):
        dd.ellipse((cx * W - 0.07 * W, 0.28 * H, cx * W + 0.07 * W, 0.47 * H), fill=255)
    dd.arc((0.24 * W, 0.22 * H, 0.76 * W, 0.76 * H), start=25, end=155, fill=255, width=int(0.085 * W))
    return m


def plus(d, W, H, s):
    t = 0.16 * W
    d.rectangle((0.15 * W, 0.5 * H - t / 2, 0.85 * W, 0.5 * H + t / 2), fill=255)
    d.rectangle((0.5 * W - t / 2, 0.15 * H, 0.5 * W + t / 2, 0.85 * H), fill=255)
    return None


# ---------- pieces ----------
def button(P, kind, hot, icon, iw, ih):
    w, h = BTN
    if kind == 'close':
        base = framed(w, h, 4, P['close_hot_top' if hot else 'close_top'], P['close_hot_bot' if hot else 'close_bot'],
                      P['close_edge'], P['close_edge'], outer=P['frame'])
    else:
        base = framed(w, h, 4, P['btn_hot_top' if hot else 'btn_top'], P['btn_hot_bot' if hot else 'btn_bot'],
                      P['btn_hot_edge' if hot else 'btn_edge'], P['btn_edge_hi'] if not hot else P['btn_hot_edge'], outer=P['frame'])
    ic = gold(iw, ih, icon, P, outline=0.6)
    base.alpha_composite(ic, ((w - iw) * SS // 2, (h - ih) * SS // 2))
    return down(base, w, h)


def input_button(P, hot, icon, iw, ih):
    w, h = IBTN
    base = framed(w, h, 4, P['btn_hot_top' if hot else 'btn_top'], P['btn_hot_bot' if hot else 'btn_bot'],
                  P['btn_hot_edge' if hot else 'btn_edge'], P['btn_hot_edge'] if hot else P['btn_edge_hi'], outer=P['frame'])
    ic = gold(iw, ih, icon, P, outline=0.6)
    base.alpha_composite(ic, ((w - iw) * SS // 2, (h - ih) * SS // 2))
    return down(base, w, h)


def logo(P):
    w, h = LOGO
    base = framed(w, h, 6, P['logo_top'], P['logo_bot'], P['logo_edge'], P['logo_edge_hi'], outer=P['frame'])
    ic = gold(20, 16, bubble(True), P, outline=0.7)
    base.alpha_composite(ic, ((w - 20) * SS // 2, (h - 16) * SS // 2 + SS // 2))
    return down(base, w, h)


def tab(P, state, width=40):
    k = {'n': ('tab_top', 'tab_bot', 'tab_edge', None), 'h': ('tab_hot_top', 'tab_hot_bot', 'tab_hot_edge', None),
         's': ('tab_sel_top', 'tab_sel_bot', 'tab_sel_edge', 'tab_sel_hi')}[state]
    im = framed(width, TAB_H, 4, P[k[0]], P[k[1]], P[k[2]], P[k[2]], extend_down=8 * SS,
                inner_hi=P[k[3]] if k[3] else None)
    im = down(im, width, TAB_H)
    return im.crop((0, 0, CAP, TAB_H)), im.crop((CAP, 0, CAP + 1, TAB_H)), im.crop((width - CAP, 0, width, TAB_H))


def field(P, width=40):
    W, H = width * SS, FIELD_H * SS
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    paint(im, rrect((W, H), (0, 0, W - 1, H - 1), 3 * SS), grad(W, H, [(0, P['field_edge']), (1, P['field_edge_bot'])]))
    s = SS
    paint(im, rrect((W, H), (s, s, W - 1 - s, H - 1 - s), 2 * SS), grad(W, H, [(0, '#000000'), (0.18, P['field']), (1, P['field'])]))
    im = down(im, width, FIELD_H)
    return im.crop((0, 0, CAP, FIELD_H)), im.crop((CAP, 0, CAP + 1, FIELD_H)), im.crop((width - CAP, 0, width, FIELD_H))


def grip(P):
    W = 12 * SS
    im = Image.new('RGBA', (W, W), (0, 0, 0, 0))
    m = Image.new('L', (W, W), 0); d = ImageDraw.Draw(m)
    for k in (3, 6.5, 10):
        d.line((W - 1, (12 - k) * SS, (12 - k) * SS, W - 1), fill=255, width=int(1.3 * SS))
    paint(im, m, P['grip'])
    return down(im, 12, 12)


def column(h, stops):
    return grad(1, h, stops).convert('RGBA')


def b64(im):
    buf = io.BytesIO(); im.save(buf, 'PNG', optimize=True)
    return base64.b64encode(buf.getvalue()).decode('ascii')


def build(P):
    out = {}
    for hot in (False, True):
        sfx = '_hot' if hot else ''
        out['btn_gear' + sfx] = button(P, 'btn', hot, gear, 15, 15)
        out['btn_min' + sfx] = button(P, 'btn', hot, minus, 14, 14)
        out['btn_close' + sfx] = button(P, 'close', hot, cross, 13, 13)
        out['btn_chat' + sfx] = input_button(P, hot, bubble(False), 18, 15)
        out['btn_smile' + sfx] = input_button(P, hot, smiley, 17, 17)
    out['logo'] = logo(P)
    for st in 'nhs':
        l, m, r = tab(P, st)
        out['tab_%s_l' % st], out['tab_%s_m' % st], out['tab_%s_r' % st] = l, m, r
    out['plus'] = down(gold(9, 9, plus, P, outline=0.5), 9, 9)
    l, m, r = field(P)
    out['field_l'], out['field_m'], out['field_r'] = l, m, r
    out['grip'] = grip(P)
    out['col_bar'] = column(TITLE_H, [(0, P['bar_top']), (1, P['bar_bot'])])
    out['col_strip'] = column(TAB_H + 4, [(0, P['strip_top']), (1, P['strip_bot'])])
    out['col_input'] = column(INPUT_H, [(0, P['in_top']), (1, P['in_bot'])])
    return out


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    art, prev = {}, {}
    for name, P in PALETTE.items():
        imgs = build(P)
        art[name] = {k: b64(v) for k, v in imgs.items()}
        prev[name] = imgs
    with open(os.path.join(here, 'bc_art.py'), 'w', encoding='utf-8') as f:
        f.write('# Generated by make_art.py - do not edit by hand.\n')
        f.write('SIZES = %r\n' % dict(TITLE_H=TITLE_H, TAB_H=TAB_H, CAP=CAP, FIELD_H=FIELD_H, INPUT_H=INPUT_H, BTN=BTN, LOGO=LOGO, IBTN=IBTN))
        f.write('PALETTE = %r\n' % PALETTE)
        f.write('ART = {\n')
        for name, d in art.items():
            f.write(' %r: {\n' % name)
            for k, v in d.items():
                f.write('  %r: %r,\n' % (k, v))
            f.write(' },\n')
        f.write('}\n')
    # contact sheet for a quick look
    sheet = Image.new('RGBA', (420, 2 * 60), (40, 40, 40, 255))
    for row, (name, imgs) in enumerate(prev.items()):
        x = 4
        for k in ('logo', 'btn_gear', 'btn_gear_hot', 'btn_min', 'btn_close', 'btn_close_hot', 'btn_chat', 'btn_smile', 'grip', 'plus'):
            im = imgs[k]; sheet.alpha_composite(im, (x, 4 + row * 60)); x += im.width + 4
        x = 4
        for st in 'nhs':
            l, m, r = imgs['tab_%s_l' % st], imgs['tab_%s_m' % st], imgs['tab_%s_r' % st]
            t = Image.new('RGBA', (60, TAB_H)); t.alpha_composite(l, (0, 0))
            for i in range(CAP, 60 - CAP): t.alpha_composite(m, (i, 0))
            t.alpha_composite(r, (60 - CAP, 0)); sheet.alpha_composite(t, (x, 32 + row * 60)); x += 64
    out = os.environ.get('ART_SHEET')
    if out: sheet.resize((sheet.width * 3, sheet.height * 3), Image.NEAREST).save(out)
    print('bc_art.py written:', sum(len(v) for d in art.values() for v in d.values()) // 1024, 'KB of base64')


if __name__ == '__main__':
    main()
