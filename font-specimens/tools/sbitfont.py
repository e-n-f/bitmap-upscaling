"""Bitmap-only sfnt fonts (Apple 'bloc'/'bdat' or OpenType 'EBLC'/'EBDT'), such as the OS X .dfont conversions of
classic Mac bitmap fonts: read one strike exactly, with its metrics. No fontTools needed.

SbitFont(path_or_bytes, ppem=None).glyph(code) -> (bits HxW trimmed to the ink columns, x offset from pen, advance),
like specimen2.BitmapFont; codes are Unicode code points from the font's cmap, or with mac_bytes=True the original
Macintosh byte codes from its (1, 0) cmap. A .dfont path is unwrapped first."""
import struct
import numpy as np


def _tables(d):
    n = struct.unpack(">H", d[4:6])[0]
    return {d[12 + 16 * i:16 + 16 * i].decode("latin-1"): struct.unpack(">II", d[20 + 16 * i:28 + 16 * i]) for i in range(n)}


def _cmap(d, T, mac_bytes=False):
    co = T["cmap"][0]; n = struct.unpack(">H", d[co + 2:co + 4])[0]; subs = {}
    for i in range(n):
        pid, eid, off = struct.unpack(">HHI", d[co + 4 + 8 * i:co + 12 + 8 * i]); subs[(pid, eid)] = co + off
    order = ((1, 0),) if mac_bytes else ((3, 10), (0, 4), (3, 1), (0, 3), (0, 1), (0, 0), (1, 0))
    for key in order:
        if key not in subs:
            continue
        o = subs[key]; fmt = struct.unpack(">H", d[o:o + 2])[0]; m = {}
        if fmt == 0:
            m = {c: d[o + 6 + c] for c in range(256)}
            if key == (1, 0) and not mac_bytes:                # Mac Roman bytes -> Unicode
                m = {ord(bytes([c]).decode("mac_roman")): g for c, g in m.items()}
        elif fmt == 4:
            segx2 = struct.unpack(">H", d[o + 6:o + 8])[0]; s = segx2 // 2
            ends = struct.unpack(f">{s}H", d[o + 14:o + 14 + segx2])
            starts = struct.unpack(f">{s}H", d[o + 16 + segx2:o + 16 + 2 * segx2])
            deltas = struct.unpack(f">{s}h", d[o + 16 + 2 * segx2:o + 16 + 3 * segx2])
            ro = o + 16 + 3 * segx2; ranges = struct.unpack(f">{s}H", d[ro:ro + segx2])
            for k in range(s):
                for c in range(starts[k], ends[k] + 1):
                    if c == 0xFFFF:
                        continue
                    if ranges[k] == 0:
                        g = (c + deltas[k]) & 0xFFFF
                    else:
                        a = ro + 2 * k + ranges[k] + 2 * (c - starts[k]); g = struct.unpack(">H", d[a:a + 2])[0]
                        g = (g + deltas[k]) & 0xFFFF if g else 0
                    m[c] = g
        elif fmt == 6:
            first, cnt = struct.unpack(">HH", d[o + 6:o + 10])
            m = {first + k: struct.unpack(">H", d[o + 10 + 2 * k:o + 12 + 2 * k])[0] for k in range(cnt)}
        elif fmt == 12:
            ng = struct.unpack(">I", d[o + 12:o + 16])[0]
            for k in range(ng):
                a, b, g0 = struct.unpack(">III", d[o + 16 + 12 * k:o + 28 + 12 * k])
                m.update({c: g0 + c - a for c in range(a, b + 1)})
        if m:
            return {c: g for c, g in m.items() if g}
    return {}


class SbitFont:
    def __init__(self, src, ppem=None, mac_bytes=False):
        d = src if isinstance(src, bytes) else open(src, "rb").read()
        if not isinstance(src, bytes) and src.lower().endswith(".dfont"):
            from rsrc import resources
            d = next(x for t, i, n, x in resources(d) if t == "sfnt")
        T = _tables(d); self.cmap = _cmap(d, T, mac_bytes)
        lo = T.get("bloc", T.get("EBLC"))[0]; do = T.get("bdat", T.get("EBDT"))[0]
        nsz = struct.unpack(">I", d[lo + 4:lo + 8])[0]
        sizes = [lo + 8 + 48 * k for k in range(nsz)]
        b = next(s for s in sizes if ppem is None or d[s + 44] == ppem)
        self.ppem = d[b + 44]
        assert d[b + 46] == 1, "only 1-bit strikes"
        arr_off, _, nsub = struct.unpack(">III", d[b:b + 12])
        self.ascent, self.descent = struct.unpack(">bb", d[b + 16:b + 18]); self.descent = -self.descent
        self.height = self.ascent + self.descent
        self.g = {}
        for k in range(nsub):
            e = lo + arr_off + 8 * k
            first, last, add = struct.unpack(">HHI", d[e:e + 8])
            h = lo + arr_off + add
            ifmt, imgfmt, imgoff = struct.unpack(">HHI", d[h:h + 8])
            n = last - first + 1
            if ifmt == 1:
                offs = struct.unpack(f">{n + 1}I", d[h + 8:h + 8 + 4 * (n + 1)]); gl = [(first + j, offs[j], offs[j + 1]) for j in range(n)]
                big = None
            elif ifmt == 3:
                offs = struct.unpack(f">{n + 1}H", d[h + 8:h + 8 + 2 * (n + 1)]); gl = [(first + j, offs[j], offs[j + 1]) for j in range(n)]
                big = None
            elif ifmt == 2:
                isz = struct.unpack(">I", d[h + 8:h + 12])[0]; big = d[h + 12:h + 20]
                gl = [(first + j, j * isz, (j + 1) * isz) for j in range(n)]
            elif ifmt == 4:
                ng = struct.unpack(">I", d[h + 8:h + 12])[0]
                pairs = [struct.unpack(">HH", d[h + 12 + 4 * j:h + 16 + 4 * j]) for j in range(ng + 1)]
                gl = [(pairs[j][0], pairs[j][1], pairs[j + 1][1]) for j in range(ng)]; big = None
            elif ifmt == 5:
                isz = struct.unpack(">I", d[h + 8:h + 12])[0]; big = d[h + 12:h + 20]
                ng = struct.unpack(">I", d[h + 20:h + 24])[0]
                ids = struct.unpack(f">{ng}H", d[h + 24:h + 24 + 2 * ng])
                gl = [(ids[j], j * isz, (j + 1) * isz) for j in range(ng)]
            else:
                raise ValueError(f"index format {ifmt}")
            for gid, s0, s1 in gl:
                if s1 <= s0:
                    continue
                p = do + imgoff + s0
                if imgfmt in (1, 2, 8):
                    H_, W_, bx, by, adv = struct.unpack(">BBbbB", d[p:p + 5]); p += 5
                elif imgfmt in (6, 7, 9):
                    H_, W_, bx, by, adv = struct.unpack(">BBbbB", d[p:p + 5]); p += 8
                elif imgfmt == 5:
                    H_, W_, bx, by, adv = struct.unpack(">BBbbB", big[:5])
                else:
                    raise ValueError(f"image format {imgfmt}")
                if imgfmt in (1, 6):                                   # byte-aligned rows
                    rb = (W_ + 7) // 8
                    rows = np.unpackbits(np.frombuffer(d[p:p + rb * H_], np.uint8)).reshape(H_, rb * 8)[:, :W_]
                else:                                                  # bit-aligned
                    nbits = W_ * H_; raw = np.unpackbits(np.frombuffer(d[p:p + (nbits + 7) // 8], np.uint8))[:nbits]
                    rows = raw.reshape(H_, W_) if nbits else np.zeros((H_, W_), np.uint8)
                self.g[gid] = (rows.astype(bool), bx, by, adv)

    def codes(self):
        return sorted(c for c, g in self.cmap.items() if g in self.g)

    def glyph(self, code):
        gid = self.cmap.get(code)
        if gid is None or gid not in self.g:
            return None
        rows, bx, by, adv = self.g[gid]
        full = np.zeros((self.height, rows.shape[1]), bool)
        top = self.ascent - by                         # by = bearingY: rows above the baseline to the bitmap top
        for r in range(rows.shape[0]):
            if 0 <= top + r < self.height:
                full[top + r] = rows[r]
        cols = np.where(full.any(0))[0]
        if len(cols) == 0:
            return np.zeros((self.height, 0), bool), 0, adv
        return full[:, cols[0]:cols[-1] + 1], bx + int(cols[0]), adv
