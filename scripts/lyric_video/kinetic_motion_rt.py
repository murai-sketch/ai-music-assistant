# -*- coding: utf-8 -*-
"""
kinetic_motion_rt.py
W6（kinetic_motion）の動きを、1カット（kinetic._Cut）の中で走らせて描くところ。

  Runtime      カットごとに1つ。入り・保持・退場の名前（entrance・hold・exit）に W6 の意匠があるときだけ作る。
               時刻 tl での Out（原理の結果）を返し（フレームごとに1回だけ計算して持つ）、glyph_state が使う位置・大きさ・傾き・不透明度に畳む（combine）。
  draw_motion  W6 の動きを持つカットの字を描く（横伸縮・斜め・色の置き換え・字の差し替え・白抜き・窓・多角形の窓・行の複写・線や形・カーソル）。
               W6 の動きを持たないカットは通らない（今までの描き方のまま）

座標：Out の座標は行の座標（アンカーからの相対。傾き base_angle をかける前）。回転は時計回りが正（PIL の rotate の符号は反対なので、tuple の angle には -rot を入れる）。
"""

import collections
import math

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

import kinetic_motion as km

FPS = 30
SS = 3          # 線・形の超サンプリング


def _hexrgb(c):
    if isinstance(c, str):
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(int(v) for v in c[:3])


def names_of(cut):
    """カットの行の W6 の名前 (入り, 保持, 退場)。W6 でないものは None"""
    en, ho, ex = cut.get("entrance"), cut.get("hold"), cut.get("exit")
    return (en if km.is_motion("enter", en) else None, ho if km.is_motion("hold", ho) else None, ex if km.is_motion("exit", ex) else None)


def uses_motion(cut):
    return any(names_of(cut))


def check_cut(cut, vertical, karaoke):
    """W6 の動きと、行の他の項目の組み合わせの検査（止める）。戻り値：なし。止めるときは LookError"""
    from look import LookError

    en, ho, ex = names_of(cut)
    n = cut["index"]
    dur = cut["end"] - cut["start"]
    for ph, nm in (("enter", en), ("hold", ho), ("exit", ex)):
        if nm is None:
            continue
        d = km.load_design(ph, nm)
        if dur + 1e-9 < d["min_cut"]:
            raise LookError(f"行{n}: {ph} '{nm}' は長さ {d['min_cut']} 秒以上の行だけに掛けます（この行は {dur:.2f} 秒）")
        if vertical and d["vertical"] == "none":
            raise LookError(f"行{n}: {ph} '{nm}' は縦組みの行には掛けません")
    if (ho or ex) and (karaoke or cut.get("entrance") in ("karaoke", "mask", "stamp")):
        raise LookError(f"行{n}: 保持・退場の W6 の動き（{ho or ex}）は入り {cut.get('entrance')} の行には掛けません（字の描き方が別の経路）")
    if en and (cut.get("reveal") or cut.get("rule_in") or cut.get("step")):
        raise LookError(f"行{n}: 入り '{en}' は reveal・rule_in・step と一緒に使えません（入りの動きが重なる）")
    if (en or ho) and cut.get("exit") in ("split", "shatter"):
        raise LookError(f"行{n}: 退場 {cut.get('exit')} は W6 の入り・保持と一緒に使えません（字を割る描き方が別の経路）")


class Runtime:
    def __init__(self, o):
        self.o = o
        self.cut = o.cut
        self.names = names_of(o.cut)
        self._geo = None
        self._cache = {}
        self._pal = None

    # --- 材料 ---

    def geo(self):
        if self._geo is None:
            o = self.o
            vert = (o.cut["layout"] == "vertical" and bool(o.cut.get("vertical_typeset"))) or bool(getattr(o, "_slots_vertical", False))
            self._geo = km.Geo(o.glyphs, o.size, vert=vert)
        return self._geo

    def pal(self):
        if self._pal is None:
            o = self.o
            text, stroke, accent = o.colors
            bg = o.palette_bg if o.palette_bg is not None else stroke
            t, b, a = _hexrgb(text), _hexrgb(bg), _hexrgb(accent)
            sub = getattr(o, "_look_sub", None)
            sub = _hexrgb(sub) if sub else km.mix(b, t, 0.45)
            self._pal = {"text": t, "bg": b, "accent": a, "sub": sub}
        return self._pal

    def _beat(self, t_abs):
        import bisect
        beats = self.o.beats
        if not beats:
            return None
        k = bisect.bisect_right(beats, t_abs) - 1
        if k < 0:
            return None
        if k + 1 < len(beats):
            ln = beats[k + 1] - beats[k]
        elif k >= 1:
            ln = beats[k] - beats[k - 1]
        else:
            ln = 0.0
        return (t_abs - beats[k], k, ln)

    def _hold_beat(self, t_abs):
        """保持だけに渡す拍の格子（行の hold_grid {period, t0}。書いた行だけ）。(拍からの秒, 拍の番号 k, 周期)。拍の時刻は毎回 t0 + k×周期で計算する（足し算で積まない）"""
        g = self.cut.get("hold_grid")
        if not g:
            return None
        per, t0 = g["period"], g["t0"]
        k = int(math.floor((t_abs - t0) / per + 1e-9))
        return (t_abs - (t0 + k * per), k, per)

    def lens(self, dur):
        """入り・退場の長さ（秒）"""
        en, ho, ex = self.names
        n = self.geo().n
        li = km.phase_len("enter", en, dur, n) if en else 0.0
        lx = km.phase_len("exit", ex, dur, n) if ex else 0.0
        return li, lx

    # --- 結果 ---

    def outs(self, tl, dur):
        """時刻 tl（カットの始まりからの秒）で効いている群の [(群, 名前, Out)]。同じ時刻は1回だけ計算する"""
        key = (round(tl * 1000), round(dur * 1000))
        hit = self._cache.get(key)
        if hit is not None:
            return hit
        if len(self._cache) > 48:
            self._cache.clear()
        cut = self.cut
        en, ho, ex = self.names
        geo = self.geo()
        o = self.o
        li, lx = self.lens(dur)
        t_abs = cut["start"] + tl
        step = int(math.floor(t_abs * FPS + 1e-6))
        seed = km.hh("cut", cut["index"])
        beat = self._beat(t_abs)
        res = []

        def ctx(phase, p, t, dphase, amt=1.0, beat=beat):
            c = km.Ctx(geo, phase, p, t, amt, step, tl, seed, beat, self.pal(), dur, dphase, cut_n=geo.n)
            c.anchor = o.anchor
            return c

        if en and li > 0:
            p = tl / li
            if p < 1.0:
                res.append(("enter", en, km.run("enter", en, ctx("enter", max(p, 0.0), tl, li))))
        if ex and lx > 0:
            te = tl - (dur - lx)
            if te > 0:
                p = min(te / lx, 1.0)
                res.append(("exit", ex, km.run("exit", ex, ctx("exit", p, te, lx))))
        if ho:
            f = tl * FPS
            E = li * FPS if en else _entrance_frames(o, dur)
            if f > E:
                remain = (dur - tl) * FPS
                since = f - E
                amt = min(since / (0.25 * FPS), 1.0) * min(max(remain, 0.0) / max(lx * FPS if ex else o._exit_frames(dur), 1.0), 1.0)
                if amt > 0:
                    res.append(("hold", ho, km.run("hold", ho, ctx("hold", 0.0, tl, 0.0, amt, self._hold_beat(t_abs) if cut.get("hold_grid") else beat))))
        self._cache[key] = res
        return res

    def state_for(self, gi, outs):
        """字 gi の W6 の状態を畳んだもの：(dx, dy, s, rot, alpha_mult, item_s, item_dx, item_dy, item_rot)"""
        gs_dx = gs_dy = 0.0
        s = 1.0
        rot = 0.0
        a = 1.0
        item_s = 1.0
        idx = idy = irot = 0.0
        for _ph, _nm, out in outs:
            g = out.g[gi] if gi < len(out.g) else None
            if g is not None:
                if g.hide:
                    a = 0.0
                else:
                    gs_dx += g.dx
                    gs_dy += g.dy
                    s *= g.s
                    rot += g.rot
                    a *= g.a
            it = out.item
            a *= it.a
            item_s *= it.s
            idx += it.dx
            idy += it.dy
            irot += it.rot
        return gs_dx, gs_dy, s, rot, a, item_s, idx, idy, irot

    def combine(self, gi, g, tup, tl, dur, hold=True):
        """glyph_state の (dx, dy, scale, angle, alpha, crop_top, crop_right) に W6 の動きを足す。W6 の動きが効いていなければそのまま返す。
        hold＝False は保持の動きを足さない（「止まっている」の判定が、意図した保持の動きを除いて見るため）"""
        outs = self.outs(tl, dur)
        if not hold:
            outs = [x for x in outs if x[0] != "hold"]
        if not outs:
            return tup
        dx, dy, scale, angle, alpha, ct, cr = tup
        o = self.o
        gdx, gdy, s, rot, a, isc, idx, idy, irot = self.state_for(gi, outs)
        if (not gdx and not gdy and s == 1.0 and not rot and a == 1.0 and isc == 1.0 and not idx and not idy and not irot):
            return tup
        rad = math.radians(o.base_angle)
        ca, sa = math.cos(rad), math.sin(rad)
        # 位置：行の座標で、元の中心 (cx*scale, cy*scale) に W6 の動き（字ごと＋行まるごと）を足し、字の大きさの変化は字の中心を動かさない
        bx, by = g["cx"] * scale, g["cy"] * scale
        vx, vy = bx + gdx + idx, by + gdy + idy
        tot_s = scale * isc * s
        if irot:
            c2, s2 = math.cos(math.radians(irot)), math.sin(math.radians(irot))
            vx, vy = vx * c2 - vy * s2, vx * s2 + vy * c2
        if isc != 1.0:
            vx, vy = vx * isc, vy * isc
        # pipeline の中心 = R(cx * tot_s) + d  → d = R(v) - R(cx * tot_s)
        px, py = g["cx"] * tot_s, g["cy"] * tot_s
        ddx = (vx * ca - vy * sa) - (px * ca - py * sa)
        ddy = (vx * sa + vy * ca) - (px * sa + py * ca)
        return dx + ddx, dy + ddy, tot_s, angle - rot - irot, alpha * a, ct, cr

    # --- 描くときの追加の状態 ---

    def extras(self, gi, outs):
        """字 gi の、tuple に畳めない状態（横伸縮 sx・sy、斜め skew、色、字の差し替え、白抜き、窓）。無ければ None"""
        sx = sy = 1.0
        skew = 0.0
        color = ch = None
        outline = False
        cx = cy = None
        pieces = None
        any_ = False
        for _ph, _nm, out in outs:
            g = out.g[gi] if gi < len(out.g) else None
            if g is not None and not g.hide:
                if g.sx != 1.0 or g.sy != 1.0 or g.skew or g.color is not None or g.ch is not None or g.outline or g.clipx or g.clipy:
                    any_ = True
                sx *= g.sx
                sy *= g.sy
                skew += g.skew
                if g.pieces is not None:
                    pieces = g.pieces
                    any_ = True
                if g.color is not None:
                    color = g.color
                if g.ch is not None and ch is None:
                    ch = g.ch
                outline = outline or g.outline
                if g.clipx is not None:
                    cx = g.clipx if cx is None else (max(cx[0], g.clipx[0]), min(cx[1], g.clipx[1]))
                if g.clipy is not None:
                    cy = g.clipy if cy is None else (max(cy[0], g.clipy[0]), min(cy[1], g.clipy[1]))
            if out.item.color is not None and color is None:
                color = out.item.color
                any_ = True
        if not any_:
            return None
        return {"sx": sx, "sy": sy, "skew": skew, "color": color, "ch": ch, "outline": outline, "clipx": cx, "clipy": cy, "pieces": pieces}

    def blank_ok(self, tl, dur, marks_blank=False):
        """時刻 tl で、文字が1つも描かれなくてよいか（意図した空白）。意匠の blank：any＝その群のあいだ、tail＝退場の進み p が 0.7 以上の間。
        入りで線・枠・カーソルを描いている間（Out の post・cursor が見える）も、描かれているものがあるので空とは数えない。
        ただし marks_blank=True（direction の blank_marks）のときは、線・枠・カーソルだけで字の無いコマは空と数える（意匠の blank の指定は従来どおり効く）"""
        for ph, nm, out in self.outs(tl, dur):
            b = km.load_design(ph, nm)["blank"]
            if b == "any" or (b == "tail" and ph == "exit" and out.p >= 0.7):
                return True
            if marks_blank:
                continue
            if out.cursor is not None or any((pr[-1] if pr[0] != "circle" else pr[-1]) > 0.05 for pr in out.post if pr[0] in ("line", "rect", "circle", "poly")):
                return True
        return False

    def at_rest(self, gi, tl, dur):
        """字 gi が、W6 の動きに関して最終の状態にあるか（_read_run が使う。横伸縮・斜め・色・字の差し替え・白抜き・窓・多角形の窓・線や形が無い）"""
        outs = self.outs(tl, dur)
        for _ph, nm, out in outs:
            if _ph == "hold":
                continue          # 保持の動きは止まっているかの判定から除く（hold=False と同じ扱い）
            g = out.g[gi] if gi < len(out.g) else None
            if g is not None and (g.hide or not g.identity()):
                return False
            if out.window is not None or out.mask is not None or out.slices is not None or out.echo is not None or out.post or out.cursor is not None:
                return False
            it = out.item
            if it.dx or it.dy or it.a != 1.0 or it.s != 1.0 or it.rot or it.color is not None:
                return False
        return True


def _entrance_frames(o, dur):
    import kinetic
    return kinetic._entrance_frames_of(o.cut.get("entrance"), dur, len(o.glyphs))


# ---------------------------------------------------------------------------
# 描く

def _tint(img, rgb):
    out = Image.new("RGBA", img.size, tuple(rgb) + (255,))
    out.putalpha(img.getchannel("A"))
    return out


def _outline(img, rgb, px):
    a = img.getchannel("A")
    er = a.filter(ImageFilter.MinFilter(2 * px + 1))
    ring = ImageChops.subtract(a, er)
    out = Image.new("RGBA", img.size, tuple(rgb) + (255,))
    out.putalpha(ring)
    return out


def motion_geom(w, h, sx, sy, skew, angle):
    """motion_image の丸め（倍率 0.02・斜め 0.5度・回転 1度）と、縮めた後の大きさ round(w·|sx|)・round(h·|sy|)。(sx, sy, skew, angle, nw, nh)。
    motion_image が使い、検査（kinetic._head_screen の part_point）も同じ関数で読む（丸めの式を2か所に持たない）"""
    q = lambda v, s: round(v / s) * s
    sx, sy, skew, angle = q(sx, 0.02), q(sy, 0.02), q(skew, 0.5), round(angle)
    return sx, sy, skew, angle, max(int(round(w * abs(sx))), 1), max(int(round(h * abs(sy))), 1)


def motion_image(sprites, key, img, sx, sy, skew, angle, alpha, clipx, clipy, ct, cr, tint, outline, out_rgb):
    """W6 の描画用の画像（横伸縮 sx・sy は倍率。負は反転。skew は度）。作ったものは sprites.xform に入れる（鍵に全部の入力を含める）"""
    # 鍵に入れた量子化した値で作る（量子化する前の値で作ると、同じ鍵に違う画像が入る：入りの途中の大きさ 1.009 で作った画像を、止まっている 1.0 の字が使ってしまう）
    sx, sy, skew, angle, _nw, _nh = motion_geom(img.size[0], img.size[1], sx, sy, skew, angle)
    alpha = round(alpha * 20) / 20
    ct, cr = round(ct * 20) / 20, round(cr * 20) / 20
    clipx = None if clipx is None else (round(clipx[0] / 2) * 2, round(clipx[1] / 2) * 2)
    clipy = None if clipy is None else (round(clipy[0] / 2) * 2, round(clipy[1] / 2) * 2)
    kk = ("mx", key, sx, sy, skew, angle, alpha, clipx, clipy, ct, cr, tint, outline, out_rgb)
    hit = sprites.xform.get(kk)
    if hit is not None or kk in sprites.xform:
        return hit
    if len(sprites.xform) > 6000:
        sprites.xform.clear()
    im = img
    if outline:
        im = _outline(im, out_rgb or (255, 255, 255), max(2, int(round(min(im.size) * 0.035))))
    elif tint is not None:
        im = _tint(im, tint)
    w, h = im.size
    if clipx is not None or clipy is not None or ct > 0 or cr > 0:
        a = np.asarray(im.getchannel("A"), dtype=np.uint8).copy()
        if clipx is not None:
            x0, x1 = int(round(w / 2 + clipx[0])), int(round(w / 2 + clipx[1]))
            a[:, :max(x0, 0)] = 0
            a[:, max(x1, 0):] = 0
        if clipy is not None:
            y0, y1 = int(round(h / 2 + clipy[0])), int(round(h / 2 + clipy[1]))
            a[:max(y0, 0), :] = 0
            a[max(y1, 0):, :] = 0
        if ct > 0:
            a[:int(h * ct), :] = 0
        if cr > 0:
            a[:, max(int(w * (1 - cr)), 0):] = 0
        im = im.copy()
        im.putalpha(Image.fromarray(a, "L"))
    mir = sx < 0
    if mir:
        im = ImageOps.mirror(im)
    nw, nh = _nw, _nh
    if (nw, nh) != (w, h):
        im = im.resize((nw, nh), Image.BILINEAR)
    if skew:
        w2, h2 = im.size
        t = math.tan(math.radians(skew))
        pad = int(math.ceil(abs(t) * h2 / 2.0)) + 1
        im = im.transform((w2 + 2 * pad, h2), Image.AFFINE, (1, -t, -pad + t * h2 / 2.0, 0, 1, 0), resample=Image.BICUBIC)
    if angle:
        im = im.rotate(angle, resample=Image.BILINEAR, expand=True)
    alq = round(alpha * 20) / 20
    if alq < 1.0:
        a = im.getchannel("A").point(lambda v: int(v * alq))
        im = im.copy()
        im.putalpha(a)
    sprites.xform[kk] = im
    return im


_DOT_FALLBACK = ("\u30fb", "\u2022", "\u00b7", ".")   # 中黒・U+2022・U+00B7・ピリオドの順。書体にある最初のもの
_DOT_CACHE = {}


def _dot_for_font(sprites, fpath, gsize):
    """to_dot / dot_grow が替える字（中黒）が書体に無いとき（欧文書体）は豆腐になる。書体にある点の字を返す。
    あれば中黒のまま（和文の書体は従来と同じ）。書体に無い字は、存在しない符号位置の字と同じ画像になることで見分ける"""
    key = (fpath, gsize)
    hit = _DOT_CACHE.get(key)
    if hit is not None:
        return hit
    pick = _DOT_FALLBACK[0]
    try:
        font = sprites.fonts.get(fpath, gsize)
        ref = font.getmask("\U0010FFFF")
        refk = (ref.size, bytes(ref))
        for c in _DOT_FALLBACK:
            m = font.getmask(c)
            if (m.size, bytes(m)) != refk:
                pick = c
                break
    except Exception:
        pass
    _DOT_CACHE[key] = pick
    return pick


def _sub_sprite(o, sprites, g, ch, rgb):
    """字の差し替え（・、番号、打ち間違いの字）の画像。字の大きさ・書体・縁は元の字と同じ"""
    info = g.get("sub")
    if info is None:
        return None
    fpath, gsize, fill, stroke, sw, vflag = info
    if ch == "\u30fb":
        ch = _dot_for_font(sprites, fpath, gsize)
    fill_hex = "#%02X%02X%02X" % tuple(rgb) if rgb is not None else fill
    key = ("msub", ch, fpath, gsize, fill_hex, stroke, sw, vflag)
    hit = sprites.xform.get(key)
    if hit is not None:
        return key, hit
    try:
        if vflag:
            gg = sprites.glyph_v(ch, fpath, gsize, fill_hex, stroke, sw, 0.0)
        else:
            gg = sprites.glyph(ch, fpath, gsize, fill_hex, stroke, sw)
    except Exception:
        return None
    sprites.xform[key] = gg[0]
    return key, gg[0]


def _poly_mask(size, polys, offset, inside):
    """多角形（画面の座標）から 'L' のマスク。offset は画像の左上の画面座標。inside＝True なら多角形の内側が 255"""
    w, h = size
    m = Image.new("L", (w * 2, h * 2), 0 if inside else 255)
    d = ImageDraw.Draw(m)
    for pts in polys:
        d.polygon([((x - offset[0]) * 2, (y - offset[1]) * 2) for x, y in pts], fill=255 if inside else 0)
    return m.resize((w, h), Image.BILINEAR)


def _draw_overlay(frame, o, outs, tl):
    """線・長方形・円・多角形・カーソル（行の座標＝アンカーからの相対。傾き base_angle で回して画面へ）。超サンプリングで描いて縮め、アルファ合成する"""
    prims = []
    for _ph, _nm, out in outs:
        prims += out.post
        if out.cursor is not None:
            x, y0, y1, col = out.cursor
            w = max(2.0, o.size * 0.05)
            prims.append(("rect", x, y0, w, y1 - y0, col, 1.0 if (int(tl * FPS) // 8) % 2 == 0 else 0.0))
    if not prims:
        return
    ax, ay = o.anchor
    rad = math.radians(o.base_angle)
    ca, sa = math.cos(rad), math.sin(rad)

    def S(x, y):
        return ax + x * ca - y * sa, ay + x * sa + y * ca

    W, H = frame.size
    ov = Image.new("RGBA", (W * 1, H * 1), (0, 0, 0, 0))
    # 全面の超サンプリングは重いので、描く範囲の箱だけ
    pts_all = []
    for pr in prims:
        k = pr[0]
        if k in ("line", "poly"):
            pts_all += [S(x, y) for x, y in pr[1]]
        elif k == "rect":
            pts_all += [S(pr[1], pr[2]), S(pr[1] + pr[3], pr[2] + pr[4])]
        elif k in ("circle", "ring"):
            pts_all += [S(pr[1] - pr[3] - 6, pr[2] - pr[3] - 6), S(pr[1] + pr[3] + 6, pr[2] + pr[3] + 6)]
    if not pts_all:
        return
    pad = 12
    x0 = int(max(min(p[0] for p in pts_all) - pad, 0))
    y0 = int(max(min(p[1] for p in pts_all) - pad, 0))
    x1 = int(min(max(p[0] for p in pts_all) + pad, W))
    y1 = int(min(max(p[1] for p in pts_all) + pad, H))
    if x1 <= x0 or y1 <= y0:
        return
    bw, bh = x1 - x0, y1 - y0
    layer = Image.new("RGBA", (bw * SS, bh * SS), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    def P(x, y):
        sx_, sy_ = S(x, y)
        return ((sx_ - x0) * SS, (sy_ - y0) * SS)

    for pr in prims:
        k = pr[0]
        if k == "line":
            _, pts, col, wpx, a = pr
            if a <= 0.01:
                continue
            q = [P(x, y) for x, y in pts]
            wd = max(int(round(wpx * SS)), 1)
            d.line(q, fill=tuple(col) + (int(255 * min(a, 1.0)),), width=wd, joint="curve")
        elif k == "rect":
            _, x, y, w, h, col, a = pr
            if a <= 0.01:
                continue
            q = [P(x, y), P(x + w, y), P(x + w, y + h), P(x, y + h)]
            d.polygon(q, fill=tuple(col) + (int(255 * min(a, 1.0)),))
        elif k == "circle":
            _, x, y, r, col, a = pr
            if a <= 0.01:
                continue
            c = P(x, y)
            rr_ = r * SS
            d.ellipse([c[0] - rr_, c[1] - rr_, c[0] + rr_, c[1] + rr_], fill=tuple(col) + (int(255 * min(a, 1.0)),))
        elif k == "ring":
            _, x, y, r, col, wpx, a = pr
            if a <= 0.01:
                continue
            c = P(x, y)
            rr_ = r * SS
            d.ellipse([c[0] - rr_, c[1] - rr_, c[0] + rr_, c[1] + rr_], outline=tuple(col) + (int(255 * min(a, 1.0)),), width=max(int(round(wpx * SS)), 1))
        elif k == "poly":
            _, pts, col, a = pr
            if a <= 0.01:
                continue
            d.polygon([P(x, y) for x, y in pts], fill=tuple(col) + (int(255 * min(a, 1.0)),))
    layer = layer.resize((bw, bh), Image.LANCZOS)
    frame.paste(layer, (x0, y0), layer)


def draw_shadow(o, frame, tl, dur, sprites, dim):
    """W6 の行の字の影（treat の shadow）：字と同じ横伸縮・斜め・窓・丸めで描く（字だけ動いて影が置いていかれない）。
    色の差し替え・縁取りは影に当てない（影は影の色）。字の差し替え（ch）・小片（pieces）・slices・mask・echo の字には影を描かない
    （元の字の影が残って、差し替えた字・割った字の後ろに別の字が見えるのを防ぐ）。差し替えの無い字は、これまでと同じ影"""
    rt = o.mot
    outs = rt.outs(tl, dur)
    if any(out.slices or out.mask is not None or out.echo is not None for _ph, _nm, out in outs):
        return
    windows = [out.window for _ph, _nm, out in outs if out.window is not None]
    ax, ay = o.anchor
    base_angle = o.base_angle
    for gi, g in enumerate(o.glyphs):
        dx, dy, scale, angle, alpha, ct, cr = o.glyph_state(g, tl, dur)
        alpha *= dim
        if alpha <= 0.02:
            continue
        ex = rt.extras(gi, outs)
        sx = sy = 1.0
        skew = 0.0
        clipx = clipy = None
        if ex is not None:
            sx, sy, skew = ex["sx"], ex["sy"], ex["skew"]
            clipx, clipy = ex["clipx"], ex["clipy"]
            if ex["ch"] is not None or ex["pieces"] is not None:
                continue
        gcx, gcy = o.glyph_center(g, scale, dx, dy)
        im = motion_image(sprites, o._treat_shadow_key(g), o._treat_shadow_img(g), sx * scale, sy * scale, skew,
                          base_angle + angle + g["angle"], alpha, clipx, clipy, ct, cr, None, False, (0, 0, 0))
        if im is None:
            continue
        px, py = int(gcx - im.size[0] / 2), int(gcy - im.size[1] / 2)
        im = _window_cut(im, px, py, windows, ax, ay)
        if im is None:
            continue
        frame.paste(im, (px, py), im)


# 字1つ分の描かれる画像の1枚（小片に割った字は小片ごとに1枚）。w・h は motion_image に渡した元の画像の大きさ、sx・sy・skew・ang は渡した値（丸める前）、
# cx・cy は元の画像の中心が「字の画像の中心」からどれだけずれているか（小片のとき。丸ごとの字は 0）、sub は差し替えの字、rect は小片の元の画像での範囲（x0, x1, y0, y1。丸ごとなら None）
Part = collections.namedtuple("Part", "im px py w h cx cy sx sy skew ang sub rect")


def _window_cut(im, px, py, windows, ax, ay):
    """窓（行の座標の範囲。傾きの無い行では画面の軸と同じ）の外を透明にする。画像の大きさ・位置は変えない。窓の外に出きって何も残らなければ None。
    描く側（draw_motion）・影（draw_shadow）・検査（kinetic._head_screen が使う glyph_parts）が、この1つの関数を通る"""
    for axis, lo, hi in windows:
        if axis == "x":
            a0, a1 = int(round(ax + lo)), int(round(ax + hi))
            c0, c1 = max(a0 - px, 0), min(a1 - px, im.size[0])
            if c1 <= c0:
                return None
            im = _crop_keep(im, (c0, 0, c1, im.size[1]))
        else:
            a0, a1 = int(round(ay + lo)), int(round(ay + hi))
            c0, c1 = max(a0 - py, 0), min(a1 - py, im.size[1])
            if c1 <= c0:
                return None
            im = _crop_keep(im, (0, c0, im.size[0], c1))
    return im


def glyph_parts(o, sprites, g, gi, outs, tl, dur, dim=1.0, eoff=None, hold=True):
    """字 g（o.glyphs の gi 番目）を時刻 tl に画面へ描く画像の一覧 (parts, why)。draw_motion（描く側）と検査（kinetic._head_screen）が同じこの関数を通る。
    parts は Part の並び（描かれない字は空）、why は描かれない理由の文（描かれるときは None）。outs は Runtime.outs（検査は保持を外したもの）、hold=False は glyph_state の保持の動きを足さない、
    eoff は行の複写（echo）のずれ。貼る位置は描く側と同じ int の位置（px, py）"""
    rt = o.mot
    base_angle = o.base_angle
    rad = math.radians(base_angle)
    ca, sa = math.cos(rad), math.sin(rad)
    ax, ay = o.anchor
    windows = [out.window for _ph, _nm, out in outs if out.window is not None]
    pal = rt.pal()
    dx, dy, scale, angle, alpha, ct, cr = o.glyph_state(g, tl, dur, hold=hold)
    if dim != 1.0:
        alpha *= dim
    if alpha <= 0.02:
        return [], "字が描かれていません（不透明度 0.02 以下）"
    ex = rt.extras(gi, outs)
    gcx, gcy = o.glyph_center(g, scale, dx, dy)
    if eoff is not None:
        gcx += eoff[0] * ca - eoff[1] * sa
        gcy += eoff[0] * sa + eoff[1] * ca
        alpha *= eoff[2]
    total = base_angle + angle + g["angle"]
    key, img = g["key"], g["img"]
    sx = sy = 1.0
    skew = 0.0
    tint = None
    outline = False
    clipx = clipy = None
    sub = False
    if ex is not None:
        sx, sy, skew = ex["sx"], ex["sy"], ex["skew"]
        tint = ex["color"]
        outline = ex["outline"]
        clipx, clipy = ex["clipx"], ex["clipy"]
        if ex["ch"] is not None:
            got = _sub_sprite(o, sprites, g, ex["ch"], tint)
            if got is not None:
                key, img = got
                tint = None if ex["color"] is not None else tint
                sub = True
    if ex is not None and ex["pieces"] is not None:
        got = _piece_parts(o, sprites, g, ex, gcx, gcy, scale, total, alpha, sx, sy, tint, ct, cr, ca, sa)
        if got is not None:
            return got, (None if got else "点を含む小片が描かれていません")
    out_rgb = tint if tint is not None else pal["text"]
    im = motion_image(sprites, key, img, sx * scale, sy * scale, skew, total, alpha, clipx, clipy, ct, cr, tuple(tint) if tint is not None else None,
                      outline, tuple(out_rgb))
    if im is None:
        return [], "字の画像を作れません"
    px, py = int(gcx - im.size[0] / 2), int(gcy - im.size[1] / 2)
    im = _window_cut(im, px, py, windows, ax, ay)
    if im is None:
        return [], "字が窓の外で描かれていません"
    return [Part(im, px, py, img.size[0], img.size[1], 0.0, 0.0, sx * scale, sy * scale, skew, total, sub, None)], None


def part_point(part, lx, ly):
    """Part の元の画像の点（字の画像の中心からの (lx, ly)・画像の px・y は下向き）が、画面のどこに描かれるか（連続の座標）と、その点の画素が描かれているか。
    描いた画像の貼る位置 (px, py) と大きさの中心を支点に、motion_image と同じ丸め（motion_geom）・縮めた後の大きさの比（nw／w）・斜め・回転を当てる"""
    sx, sy, skew, ang, nw, nh = motion_geom(part.w, part.h, part.sx, part.sy, part.skew, part.ang)
    u = (lx - part.cx) * (nw / part.w) * (-1.0 if sx < 0 else 1.0)
    v = (ly - part.cy) * (nh / part.h)
    if skew:
        u += math.tan(math.radians(skew)) * v
    th = math.radians(ang)
    X = part.px + part.im.size[0] / 2 + u * math.cos(th) + v * math.sin(th)
    Y = part.py + part.im.size[1] / 2 - u * math.sin(th) + v * math.cos(th)
    ix, iy = int(math.floor(X - part.px)), int(math.floor(Y - part.py))
    drawn = 0 <= ix < part.im.size[0] and 0 <= iy < part.im.size[1] and part.im.getpixel((ix, iy))[3] > 0
    return X, Y, drawn


def draw_motion(o, frame, tl, dur, sprites, dim, alpha_step):
    """W6 の動きを持つカットの字を描く。戻り値なし（frame に貼る）"""
    rt = o.mot
    outs = rt.outs(tl, dur)
    base_angle = o.base_angle
    rad = math.radians(base_angle)
    ca, sa = math.cos(rad), math.sin(rad)
    ax, ay = o.anchor
    mask = echo = None
    for _ph, _nm, out in outs:
        if out.mask is not None:
            mask = out.mask
        if out.echo is not None:
            echo = out.echo

    def render(eoff):
        items = []
        for gi, g in enumerate(o.glyphs):
            parts, _why = glyph_parts(o, sprites, g, gi, outs, tl, dur, dim, eoff)
            items.extend((pt.im, pt.px, pt.py) for pt in parts)
        return items

    layers = [render(None)]
    if echo is not None:
        layers.append(render(echo))
    allitems = [it for ly in layers for it in ly]
    slices = [sl for _ph, _nm, out in outs if out.slices for sl in out.slices]
    if slices:
        if allitems:
            _draw_slices(frame, o, allitems, slices, ax, ay)
        _draw_overlay(frame, o, outs, tl)
        return
    if not allitems:
        _draw_overlay(frame, o, outs, tl)
        return
    if mask is None:
        for im, px, py in allitems:
            frame.paste(im, (px, py), im)
    else:
        layer, x0, y0 = _masked_layer(allitems, mask, ax, ay, ca, sa)
        frame.paste(layer, (x0, y0), layer)
    _draw_overlay(frame, o, outs, tl)


def _masked_layer(allitems, mask, ax, ay, ca, sa):
    """字の画像の一覧を1枚に重ね、多角形の窓（mask）で切った層と、その左上 (x0, y0)。描く側（draw_motion）と空白の検査（ink_drawn）が同じこの関数を通る"""
    x0 = min(px for _im, px, _py in allitems)
    y0 = min(py for _im, _px, py in allitems)
    x1 = max(px + im.size[0] for im, px, _py in allitems)
    y1 = max(py + im.size[1] for im, _px, py in allitems)
    layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    for im, px, py in allitems:
        layer.alpha_composite(im, (px - x0, py - y0))
    kind, polys = mask
    scr = [[(ax + x * ca - y * sa, ay + x * sa + y * ca) for x, y in pts] for pts in polys]
    m = _poly_mask(layer.size, scr, (x0, y0), inside=(kind == "keep"))
    a = ImageChops.multiply(layer.getchannel("A"), m)
    layer.putalpha(a)
    return layer, x0, y0


def ink_drawn(o, sprites, tl, dur, gis):
    """字 gis（o.glyphs の番号の並び）のうち、時刻 tl に画素が1つでも描かれるものがあるか。空白の検査（kinetic._check_no_blank_frames）が使う。
    窓（window）・切り（clipx・clipy）・小片・差し替えは glyph_parts の中で、多角形の窓（mask）は _masked_layer で、描く側と同じ関数が当たる。
    行の複写（echo）・切り口の片（slices）は見ない（描かれる字があれば描かれているとみなす＝今までと同じ側）"""
    rt = o.mot
    outs = rt.outs(tl, dur)
    rad = math.radians(o.base_angle)
    ca, sa = math.cos(rad), math.sin(rad)
    ax, ay = o.anchor
    mask = None
    for _ph, _nm, out in outs:
        if out.mask is not None:
            mask = out.mask
    items = []
    for gi in gis:
        parts, _why = glyph_parts(o, sprites, o.glyphs[gi], gi, outs, tl, dur)
        items.extend((pt.im, pt.px, pt.py) for pt in parts)
    if not items:
        return False
    if mask is None:
        return any(im.getchannel("A").getbbox() is not None for im, _px, _py in items)
    layer, _x0, _y0 = _masked_layer(items, mask, ax, ay, ca, sa)
    return layer.getchannel("A").getbbox() is not None


def _crop_keep(im, box):
    """画像の大きさを変えずに、box の外を透明にする（位置が動かない）"""
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(im.crop(box), (box[0], box[1]))
    return out


def _piece_parts(o, sprites, g, ex, gcx, gcy, scale, total, alpha, sx, sy, tint, ct, cr, ca, sa):
    """字を格子の小片に割って、小片ごとに動かす。[Part]（小片ごとの画像と、元の画像での範囲 rect）。全部の小片が「そのまま」なら None（字を丸ごと描く＝継ぎ目を出さない）"""
    nx, ny, fn = ex["pieces"]
    img, key = g["img"], g["key"]
    w, h = img.size
    res = []
    all_id = True
    for pj in range(ny):
        for pi in range(nx):
            cx, cy = (pi + 0.5) / nx - 0.5, (pj + 0.5) / ny - 0.5
            r = fn(cx, cy, pi, pj)
            if r is None:
                all_id = False
                continue
            if r == "id":
                dx = dy = rot = 0.0
                psx = psy = pa = 1.0
            else:
                all_id = False
                dx, dy, rot, psx, psy, pa = r
            x0, x1 = int(round(pi * w / nx)), int(round((pi + 1) * w / nx))
            y0, y1 = int(round(pj * h / ny)), int(round((pj + 1) * h / ny))
            if x1 <= x0 or y1 <= y0:
                continue
            pk = ("pc", key, nx, ny, pi, pj)
            pim = sprites.xform.get(pk)
            if pim is None:
                pim = img.crop((x0, y0, x1, y1))
                sprites.xform[pk] = pim
            lx = (x0 + x1) / 2 - w / 2          # 小片の中心の、字の画像の中心からのずれ（画像の px）
            ly = (y0 + y1) / 2 - h / 2
            px_ = gcx + (lx * scale * sx) * ca - (ly * scale * sy) * sa + dx * ca - dy * sa
            py_ = gcy + (lx * scale * sx) * sa + (ly * scale * sy) * ca + dx * sa + dy * ca
            im = motion_image(sprites, pk, pim, sx * scale * psx, sy * scale * psy, 0.0, total - rot, alpha * pa, None, None, ct, cr,
                              tuple(tint) if tint is not None else None, False, tuple(tint) if tint is not None else (255, 255, 255))
            if im is None:
                continue
            res.append(Part(im, int(px_ - im.size[0] / 2), int(py_ - im.size[1] / 2), pim.size[0], pim.size[1], lx, ly,
                            sx * scale * psx, sy * scale * psy, 0.0, total - rot, False, (x0, x1, y0, y1)))
    if all_id:
        return None
    return res


def _compose(layer, im, px, py):
    """layer（RGBA）に im をアルファ合成する。範囲の外へはみ出す分は捨てる"""
    W, H = layer.size
    x0, y0 = max(px, 0), max(py, 0)
    x1, y1 = min(px + im.size[0], W), min(py + im.size[1], H)
    if x1 <= x0 or y1 <= y0:
        return
    crop = im.crop((x0 - px, y0 - py, x1 - px, y1 - py)) if (x0 != px or y0 != py or x1 != px + im.size[0] or y1 != py + im.size[1]) else im
    layer.alpha_composite(crop, (x0, y0))


def _draw_slices(frame, o, items, slices, ax, ay):
    """描いた行（items）を切り口ごとの片（slices）に割って、片ごとに動かして frame に貼る。座標は行の座標＋アンカー（傾き base_angle は考えない＝傾きの無い行向け）。
    片：kind が band（縦の帯。dy だけ動く）／poly（多角形の内側。pivot まわりに rot、dx・dy）／half（法線 n・位置 s の半平面の側。mirror があれば折り目で裏返す）"""
    W, H = frame.size
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for im, px, py in items:
        _compose(layer, im, px, py)
    for sl in slices:
        kind = sl["kind"]
        a = sl.get("a", 1.0)
        if a <= 0.01:
            continue
        if kind == "band":
            x0, x1 = int(round(ax + sl["x0"])), int(round(ax + sl["x1"]))
            x0, x1 = max(x0, 0), min(x1, W)
            if x1 <= x0:
                continue
            strip = layer.crop((x0, 0, x1, H))
            dy = int(round(sl["dy"]))
            if a < 0.999:
                strip = strip.copy()
                strip.putalpha(strip.getchannel("A").point(lambda v: int(v * a)))
            frame.paste(strip, (x0, dy), strip)
            continue
        base = layer
        if sl.get("mirror") is not None:
            nx, ny, s_ = sl["mirror"]
            ss = s_ + nx * ax + ny * ay
            data = (1 - 2 * nx * nx, -2 * nx * ny, 2 * ss * nx, -2 * nx * ny, 1 - 2 * ny * ny, 2 * ss * ny)
            base = base.transform((W, H), Image.AFFINE, data, resample=Image.BILINEAR)
        mask = None
        if kind == "poly":
            mask = Image.new("L", (W, H), 0)
            ImageDraw.Draw(mask).polygon([(ax + x, ay + y) for x, y in sl["pts"]], fill=255)
        elif kind == "half" and sl.get("keep_after", True):
            nx, ny = sl["n"]
            ss = sl["s"] + nx * ax + ny * ay
            yy, xx = np.mgrid[0:H, 0:W]
            mask = Image.fromarray(((xx * nx + yy * ny) >= ss).astype(np.uint8) * 255, "L")
        if mask is not None:
            base = base.copy()
            base.putalpha(ImageChops.multiply(base.getchannel("A"), mask))
        tint = sl.get("tint")
        if tint is not None:
            col, k = tint
            arr = np.asarray(base).copy()
            arr[..., :3] = (arr[..., :3] * (1 - k) + np.array(col, dtype=np.float32) * k).astype(np.uint8)
            base = Image.fromarray(arr, "RGBA")
        rot, dx, dy = sl.get("rot", 0.0), sl.get("dx", 0.0), sl.get("dy", 0.0)
        if rot or dx or dy:
            piv = sl.get("pivot")
            center = (ax + piv[0], ay + piv[1]) if piv is not None else None
            base = base.rotate(-rot, resample=Image.BILINEAR, center=center, translate=(dx, dy))
        if a < 0.999:
            base = base.copy()
            base.putalpha(base.getchannel("A").point(lambda v: int(v * a)))
        frame.paste(base, (0, 0), base)
