"""Alignment-test specimen: the same few lines of a font repeated at all 16 combinations of x%4 and y%4.

usage: python -I phase_grid.py OUT_PREFIX (--mac APPLEDOUBLE --res FONT:396 | --font FONT.F|FONT.ttf|FONT.bdf|FONT.dfont) [--letterspacing N]
Writes OUT_PREFIX.png (1x, pure black and white) and OUT_PREFIX.json (every glyph's box and its block's phase).

The image is a 4x4 grid of blocks. The block in column i, row j has its lines' origins at x = 4*k + i and y = 4*m + j
(the same base positions otherwise), so each glyph appears once at every horizontal and vertical phase modulo 4.
There are no labels in the image (labels might influence an upscaler); the JSON records which block is which.

--short-lines splits the text into five shorter lines (A-M, N-Z, a-m, n-z, 0-9), and --square arranges the 16 blocks
in whichever number of columns (1 to 16; the last row may have empty cells) makes the whole image closest to square. Each block keeps its own
x and y phase wherever it is placed; "block" in the JSON is [x phase, y phase] and "cell" is [column, row].

--ascii adds three lines with the other 32 printable ASCII characters (!"#$%&'()*+,- ./:;<=>?@[\\]^ _`{|}~).

--macroman then adds every other inked glyph the font defines, 13 per line, in code order: Mac Roman 128-255 and
any special glyphs below 32 (Chicago has the command key, check mark, diamond and Apple logo at 0x11-0x14). Each box
in the JSON has "code" (the font's byte code) and "char" (its Unicode equivalent; codes below 32 are written <11> etc.).

--letterspacing N adds N blank pixels between glyphs, and each glyph also advances past any ink that overhangs its
normal advance width, so kerned glyphs no longer touch. Each box in the JSON then also has x0_unspaced and x1_unspaced:
where that glyph sits on an unspaced line, so the spacing can be taken out again after upscaling.

Font metrics: the JSON's "ascent" is the font's ascent (rows from the top of a glyph box to the baseline), and each
box has "advance" (the glyph's advance width) and "x_offset" (from the pen position to the glyph's first ink column),
both in source pixels, so the pen position of a glyph is x0 - x_offset and its baseline is y0 + ascent.
"""
import argparse, json, os, sys
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from specimen2 import draw_line, BitmapFont, BDFFont, PixelTTF

LONG_LINES = ["ABCDEFGHIJKLMNOPQRSTUVWXYZ", "abcdefghijklmnopqrstuvwxyz", "0123456789"]
SHORT_LINES = ["ABCDEFGHIJKLM", "NOPQRSTUVWXYZ", "abcdefghijklm", "nopqrstuvwxyz", "0123456789"]
ASCII_PUNCT_LINES = ["!\"#$%&'()*+,-", "./:;<=>?@[\\]^", "_`{|}~"]       # the other 32 printable ASCII characters

ap = argparse.ArgumentParser()
ap.add_argument("out"); ap.add_argument("--font"); ap.add_argument("--mac"); ap.add_argument("--res")
ap.add_argument("--letterspacing", type=int, default=0)
ap.add_argument("--short-lines", action="store_true"); ap.add_argument("--square", action="store_true")
ap.add_argument("--ascii", action="store_true", help="also include all printable ASCII punctuation and symbols")
ap.add_argument("--macroman", action="store_true", help="also include every other inked glyph the font has (codes "
                                                         "128-255 and special low codes such as Chicago's Apple logo)")
ap.add_argument("--extra", default="", help="also include these codes (hex, comma-separated, ranges with '-', e.g. "
                                              "E000-E07F,01-1F), 13 per line, skipping empty glyphs and any whose bitmap and "
                                              "advance equal a glyph already shown (raw ROM ranges duplicate ASCII)")
ap.add_argument("--caption", help="text drawn in a bitmap font in a band above the grid (the grid moves down by a "
                                  "multiple of 4 px, so all phases are unchanged)")
ap.add_argument("--caption-font", default=None, help="APPLEDOUBLE:TYPE:ID of the caption's bitmap font "
                                                      "(default: Geneva 9 from the same suitcase as --mac, else the grid's font)")
a = ap.parse_args()
LINES = (SHORT_LINES if a.short_lines else LONG_LINES) + (ASCII_PUNCT_LINES if a.ascii else [])
if a.mac:
    from macspecimens import collect, QDFont
    rtype, rid = a.res.split(":")
    font = next(QDFont(c[6]) for c in collect(a.mac) if c[1] == rtype and c[2] == int(rid))
    code = lambda ch: ch.encode("mac_roman")[0]
else:
    ext = a.font.lower().rsplit(".", 1)[-1]
    if ext == "dfont":                           # bitmap-only sfnt in a .dfont (OS X conversions of Mac bitmap fonts)
        from sbitfont import SbitFont
        font = SbitFont(a.font, mac_bytes=True)          # keyed by original Mac byte codes, like the QuickDraw fonts
    else:
        font = PixelTTF(a.font) if ext == "ttf" else BDFFont(a.font) if ext == "bdf" else BitmapFont(a.font)
    code = ord if ext in ("ttf", "bdf") else (lambda ch: ch.encode("mac_roman")[0])

LOW_NAMES = {}                                    # codes below 32 have no Mac Roman meaning; label them <11> etc.


def label(c):
    if c < 32 or (c == 127 and a.font and a.font.lower().endswith(".bdf")):
        return f"<{c:02X}>"
    if a.mac or not a.font.lower().endswith((".ttf", ".bdf")):
        return bytes([c]).decode("mac_roman")
    return chr(c)


code_lines = [[code(c) for c in t] for t in LINES]
if a.macroman:
    used = {c for l in code_lines for c in l}
    extra = [c for c in font.codes() if c not in used and c != 32 and (c < 32 or c >= 127)
             and (g := font.glyph(c)) is not None and g[0].any()]
    code_lines += [extra[i:i + 13] for i in range(0, len(extra), 13)]
if a.extra:
    seen = set()
    def sig(c):
        g = font.glyph(c)
        return None if g is None or not g[0].any() else (g[0].tobytes(), g[0].shape, g[1], g[2])
    for l in code_lines:
        for c in l:
            if (s_ := sig(c)) is not None:
                seen.add(s_)
    extra = []
    for part in a.extra.split(","):
        lo, _, hi = part.partition("-")
        for c in range(int(lo, 16), int(hi or lo, 16) + 1):
            s_ = sig(c)
            if s_ is not None and s_ not in seen:
                seen.add(s_); extra.append(c)
    code_lines += [extra[i:i + 13] for i in range(0, len(extra), 13)]
lines = []
for cl in code_lines:
    pos, plain = [], []
    draw_line(font, cl, positions=plain)                                        # normal (unspaced) positions
    lines.append((draw_line(font, cl, gap=a.letterspacing, positions=pos), pos, cl, plain))
line_w = max(l[0].shape[1] for l in lines)
H = font.height
pitch_y = -(-(H + 3) // 4) * 4                          # line pitch, a multiple of 4
block_w = -(-(line_w + 12) // 4) * 4                    # block width and height, multiples of 4
block_h = -(-(pitch_y * len(lines) + 12) // 4) * 4
margin = 8
if a.square:      # columns of blocks giving the most nearly square image
    # any number of columns; the last row may have empty cells. Prefer squareness, then fewer empty cells.
    cols = min(range(1, 17), key=lambda c: (round(abs(np.log((c * (block_w + 4)) / (-(-16 // c) * (block_h + 4)))), 2),
                                              -(-16 // c) * c - 16))
else:
    cols = 4
rows_ = -(-16 // cols)
step_x, step_y = (block_w + 4, block_h + 4) if a.square else (block_w, block_h)   # original layout without --square
W, Hh = (2 * margin + cols * step_x, 2 * margin + rows_ * step_y) if a.square else (2 * margin + 4 * block_w + 4, 2 * margin + 4 * block_h + 4)
img = np.zeros((Hh, W), bool)
boxes = []
for n in range(16):
    xp, yp = n % 4, n // 4                     # this block's phase
    c, r = (xp, yp) if cols == 4 else (n % cols, n // cols)
    bx, by = margin + c * step_x + xp, margin + r * step_y + yp     # margin and the steps are multiples of 4
    assert bx % 4 == xp and by % 4 == yp
    for li, (bits, pos, text, plain) in enumerate(lines):
        ox, oy = bx, by + li * pitch_y
        img[oy:oy + H, ox:ox + bits.shape[1]] |= bits
        for (ch_code, x0, x1), (_, u0, u1) in zip(pos, plain):
            _, x_off, adv = font.glyph(ch_code)
            boxes.append(dict(char=label(ch_code), code=ch_code, advance=int(adv), x_offset=int(x_off),
                              x0=ox + x0, x1=ox + x1, y0=oy, y1=oy + H,
                              x0_unspaced=ox + u0, x1_unspaced=ox + u1,
                              x_phase=ox % 4, y_phase=oy % 4, block=[xp, yp], cell=[c, r], line=li))
if a.caption:
    cfont = None
    if a.caption_font:
        from macspecimens import collect, QDFont
        f_, t_, i_ = a.caption_font.rsplit(":", 2)
        cfont = next(QDFont(c[6]) for c in collect(f_) if c[1] == t_ and c[2] == int(i_))
    elif a.mac:
        cfont = next((QDFont(c[6]) for c in collect(a.mac) if c[1] == "FONT" and c[2] == 393), None)   # Geneva 9
    cfont = cfont or font
    cap = draw_line(cfont, [ch.encode("mac_roman", "replace")[0] for ch in a.caption])
    band = -(-(cfont.height + 2 * margin) // 4) * 4            # multiple of 4, so phases are unchanged
    if cap.shape[1] + 2 * margin > W:                          # widen the canvas on the right if the caption needs it
        W2 = -(-(cap.shape[1] + 2 * margin) // 4) * 4
        img = np.hstack([img, np.zeros((Hh, W2 - W), bool)]); W = W2
    top = np.zeros((band, W), bool)
    top[margin:margin + cfont.height, margin:margin + cap.shape[1]] = cap[:, :W - margin]
    img = np.vstack([top, img]); Hh += band
    for b in boxes:
        b["y0"] += band; b["y1"] += band
        assert b["y0"] % 4 == b["y_phase"]
Image.fromarray(np.where(img, 0, 255).astype(np.uint8)).convert("1").save(a.out + ".png")
json.dump(dict(width=W, height=Hh, glyph_height=H, ascent=int(font.ascent), letterspacing=a.letterspacing, caption=a.caption or "", boxes=boxes),
          open(a.out + ".json", "w"))
print(f"{a.out}.png {W}x{Hh}; line origins have x%4 in {sorted({b['x_phase'] for b in boxes})} and "
      f"y%4 in {sorted({b['y_phase'] for b in boxes})}; {len(boxes)} glyphs")
