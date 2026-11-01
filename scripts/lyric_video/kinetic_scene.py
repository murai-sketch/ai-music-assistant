# -*- coding: utf-8 -*-
"""
kinetic_scene.py
動きつき構図（kind: motion）と、立体・紙の変形（kind: surface）の増補。群は scene。意匠は decos/scene/<原理>/<意匠>.json（kinetic_deco.py の置き場の仕組みと同じ）。
原理は kinetic_scene_p.py（動きつき構図）・kinetic_scene_q.py（立体・紙の変形）のコード。direction の行の項目 scene で名指しする。

この群の行は、字を1字ずつ組む今までの経路（_Cut.draw）を通らず、**行を語に分けて、語（または字）ごとに任意の行列で描く**（SceneEnv.text / text_aff）。
行まるごとの動き・面・箱・紙の折れを、時刻 lt の関数として描く。履歴に依らない（前のフレームを覚えない）。乱数は kinetic_points._crc から。
語の切り方は、プランの rows（行の語・句）を、多すぎれば隣どうしで結び、少なすぎれば長いものを割る。語の時刻は行の前半に均等に広げる（拍には合わせない）。

描き方：文字は PIL で 1 回だけ 'L' のマスクに起こして（大きさは段階に丸め、端数は行列の拡縮で出す）、行列で写して色を重ねる。
重い処理は面ごとの写し替え（Image.transform）と、1フレームの中の字・面の数に比例する。1フレームあたりの費用は measure_parts.py の --cost で意匠ごとに測る。

公開されているアプリの部品を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。
"""

import math

import numpy as np
from PIL import Image, ImageDraw

import kinetic_deco as kd
from kinetic_deco import FONT_BODY, FONT_HEAVY, FONT_MONO, FONT_SERIF, Env, Pen, clamp, contrast, lerp, lum, mix

DEG = math.pi / 180.0
TAU = math.tau

_MASK_CACHE = {}


def _font_key(font):
    return tuple(font) if isinstance(font, (tuple, list)) else font


def raster(fonts, font, text, size, track=0.0, lead=1.2, align="c", vertical=False, outline=0):
    """文字を 'L' のマスクにする。戻り値 (マスク, 字の箱の幅, 高さ)。マスクの中心が字の箱の中心。大きさは整数（rs）で描く。outline＞0 は縁だけ（太さ px の白抜き）"""
    key = (_font_key(font), text, int(size), round(track, 3), round(lead, 3), align, vertical, int(outline))
    hit = _MASK_CACHE.get(key)
    if hit is not None:
        return hit
    if len(_MASK_CACHE) > 400:
        _MASK_CACHE.clear()
    f = fonts.get(font, int(size))
    lines = text.split("\n")
    if vertical:
        adv = size * (1 + track)
        cw = size * lead
        Wd = max(1.0, len(lines) * cw)
        Hd = max(adv, max(len(ln) for ln in lines) * adv)
    else:
        widths = [sum(f.getlength(ch) + track * size for ch in ln) - track * size if track else f.getlength(ln) for ln in lines]
        Wd = max(1.0, max(widths))
        Hd = max(size, len(lines) * size * lead)
    pad = int(size * 0.25) + 4
    L = Image.new("L", (int(math.ceil(Wd)) + 2 * pad, int(math.ceil(Hd)) + 2 * pad), 0)
    d = ImageDraw.Draw(L)
    ox, oy = pad, pad
    if vertical:
        for ci, ln in enumerate(lines):
            cx = ox + Wd - (ci + 0.5) * size * lead
            for i, ch in enumerate(ln):
                d.text((cx, oy + (i + 0.5) * adv), ch, font=f, fill=255, anchor="mm")
    else:
        for li, ln in enumerate(lines):
            y = oy + (li + 0.5) * size * lead
            w = widths[li]
            x = ox + (0 if align == "l" else (Wd - w) if align == "r" else (Wd - w) / 2)
            if track:
                for ch in ln:
                    d.text((x, y), ch, font=f, fill=255, anchor="lm")
                    x += f.getlength(ch) + track * size
            else:
                d.text((x, y), ln, font=f, fill=255, anchor="lm")
    if outline > 0:
        from PIL import ImageChops
        L2 = Image.new("L", L.size, 0)
        d2 = ImageDraw.Draw(L2)
        ox, oy = pad, pad
        if vertical:
            for ci, ln in enumerate(lines):
                cx = ox + Wd - (ci + 0.5) * size * lead
                for i, ch in enumerate(ln):
                    d2.text((cx, oy + (i + 0.5) * adv), ch, font=f, fill=255, anchor="mm", stroke_width=int(outline))
        else:
            for li, ln in enumerate(lines):
                y = oy + (li + 0.5) * size * lead
                w = widths[li]
                x = ox + (0 if align == "l" else (Wd - w) if align == "r" else (Wd - w) / 2)
                if track:
                    for ch in ln:
                        d2.text((x, y), ch, font=f, fill=255, anchor="lm", stroke_width=int(outline))
                        x += f.getlength(ch) + track * size
                else:
                    d2.text((x, y), ln, font=f, fill=255, anchor="lm", stroke_width=int(outline))
        L = ImageChops.subtract(L2, L)
    hit = (L, Wd, Hd)
    _MASK_CACHE[key] = hit
    return hit


def _step(size):
    return max(1, int(size * 0.04))


def bucket(size):
    """マスクを起こす大きさ（整数）。大きさが少しずつ変わる動きでも、起こし直す回数が増えないように、約4%刻みに丸める"""
    size = max(size, 6.0)
    st = _step(size)
    return max(6, int(round(size / st)) * st)


class SceneEnv(Env):
    """scene の原理に渡す材料（kinetic_deco.Env に、文字を描く道具を足したもの）。font＝読み字の書体（パスか (パス, 番号)）、font2＝明朝、mono＝等幅、
    ink＝面に使う濃い色（本文色）、cut＝プランのカット、units(max, min)＝語、onsets(n, frac, gap)＝語の時刻"""

    def __init__(self, name, frame, fonts, t, lt, dur, fg, acc, bg, cut, font, params, size=kd.VIDEO_SIZE):
        super().__init__("scene", name, frame=frame, fonts=fonts, t=t, lt=lt, dur=dur, fg=fg, acc=acc, bg=bg, cut=cut, seed=int(cut["index"]),
                         params=params, size=size)
        self.font = font or FONT_HEAVY
        self.font2 = FONT_SERIF
        self.mono = FONT_MONO
        self.body = FONT_BODY
        self.ink = self.fg
        self.port = self.H > self.W * 1.08
        self.step = int(lt * 30 + 1e-6)
        self._units = {}

    # --- 色
    def acc_on(self):
        return self.acc if contrast(self.acc, self.bg) >= 1.7 else self.fg

    def on_col(self, fill):
        best, bv = None, 0.0
        for c in (self.bg, self.fg, self.acc, self.sub):
            if tuple(c) == tuple(fill):
                continue
            k = contrast(c, fill)
            if k > bv:
                best, bv = c, k
        if bv >= 2.6:
            return best
        return (17, 17, 17) if lum(fill) > 0.5 else (255, 255, 255)

    def shade(self, c, s):
        light = self.fg if lum(self.fg) > lum(self.bg) else self.bg
        dark = self.bg if lum(self.fg) > lum(self.bg) else self.fg
        return mix(c, light, min(0.9, s)) if s >= 0 else mix(c, dark, min(0.9, -s))

    def light(self):
        return self.fg if lum(self.fg) > lum(self.bg) else self.bg

    def dark_c(self):
        return self.bg if lum(self.fg) > lum(self.bg) else self.fg

    def plate_col(self, prefs):
        for c in prefs:
            if c is not None and contrast(c, self.bg) >= 1.6:
                return c
        return self.fg

    def brk(self, max_per):
        """行の字数が max_per を超えるとき、語の切れ目で均等な行に割る（\n 区切りの文字列）"""
        t = self.flat()
        n = len([c for c in t if not c.isspace()])
        if n <= max_per:
            return t
        k = int(math.ceil(n / max_per))
        return "\n".join(self.units(k, k))

    # --- 出入り
    def out(self):
        return 1 - kd.in_cubic(self.p_out)

    # --- 語
    def units(self, max_u=6, min_u=1):
        key = (max_u, min_u)
        hit = self._units.get(key)
        if hit is not None:
            return hit
        rows = [str(r).strip() for r in (self.cut.get("rows") or []) if str(r).strip()]
        if not rows:
            rows = [" ".join(str(self.cut.get("text", "")).split()) or "…"]
        lat = any("a" <= ch.lower() <= "z" for r in rows for ch in r)

        def g(s):
            return len([c for c in s if not c.isspace()])

        w = list(rows)
        while len(w) > max_u:
            bi, bv = 0, 1e9
            for i in range(len(w) - 1):
                v = g(w[i]) + g(w[i + 1])
                if v < bv:
                    bi, bv = i, v
            w[bi:bi + 2] = [w[bi] + (" " if lat else "") + w[bi + 1]]
        for _ in range(8):
            if len(w) >= min_u:
                break
            bi, bv = -1, 1
            for i, s in enumerate(w):
                n = g(s)
                ok = (" " in s.strip()) or (not lat and n >= 2)
                if ok and n > bv:
                    bv, bi = n, i
            if bi < 0:
                break
            s = w[bi].strip()
            if " " in s:
                mid = len(s) / 2
                cut_at = min([i for i, ch in enumerate(s) if ch == " "], key=lambda i: abs(i - mid))
                parts = [s[:cut_at].strip(), s[cut_at + 1:].strip()]
            else:
                h = (len(s) + 1) // 2
                parts = [s[:h], s[h:]]
            if len(parts) < 2 or not parts[0] or not parts[1]:
                break
            w[bi:bi + 1] = parts
        self._units[key] = w
        return w

    def flat(self):
        lat = any("a" <= ch.lower() <= "z" for ch in str(self.cut.get("text", "")))
        t = str(self.cut.get("text", ""))
        return " ".join(t.split()) if lat else "".join(t.split())

    def onsets(self, n, frac=0.5, gap=0.38, t0=0.0):
        dur = self.dur
        last = max(0.0, min(dur * frac, (n - 1) * gap))
        return [t0 + (last * i / (n - 1) if n > 1 else 0.0) for i in range(n)]

    @staticmethod
    def cur_idx(ts, t):
        k = -1
        for i, x in enumerate(ts):
            if t >= x:
                k = i
        return k

    # --- 測る
    def measure(self, text, size, font=None, track=0.0, lead=1.2, vertical=False):
        """字の箱の (幅, 高さ)"""
        base = max(6, int(round(size)))
        k = size / base
        f = self.fonts.get(font or self.font, base)
        lines = text.split("\n")
        if vertical:
            return max(1.0, len(lines) * size * lead), max(len(ln) for ln in lines) * size * (1 + track)
        widths = [sum(f.getlength(ch) + track * base for ch in ln) - track * base if track else f.getlength(ln) for ln in lines]
        return max(widths) * k, len(lines) * size * lead

    def em(self, text, font=None, track=0.0):
        return self.measure(text, 100, font, track)[0] / 100.0

    def fit_size(self, text, max_w, max_h, font=None, track=0.0, lead=1.2, vertical=False):
        w, h = self.measure(text, 100, font, track, lead, vertical)
        return min(max_w / max(w, 1e-6), max_h / max(h, 1e-6)) * 100.0

    # --- 描く
    def text(self, text, x, y, size, font=None, rot=0.0, sx=1.0, sy=1.0, skew=0.0, alpha=1.0, color=None, align="c", track=0.0, lead=1.2,
             clip=None, vertical=False, outline=0, clip_box=None, blur=0.0):
        """文字を (x, y)（align が c なら字の箱の中心、l なら左端、r なら右端）に、回転 rot（度）・拡縮・斜め skew（度）で描く。戻り値は画面の外接矩形か None"""
        if alpha <= 0.004 or size < 1.0 or not text.strip():
            return None
        ang = rot * DEG
        c, s = math.cos(ang), math.sin(ang)
        R = np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])
        Sk = np.array([[1, math.tan(skew * DEG), 0], [0, 1, 0], [0, 0, 1.0]])
        S = np.array([[sx, 0, 0], [0, sy, 0], [0, 0, 1.0]])
        T = np.array([[1, 0, x], [0, 1, y], [0, 0, 1.0]])
        return self.text_aff(text, T @ R @ Sk @ S, size, font, alpha, color, align, track, lead, clip, vertical, outline, clip_box, blur)

    def text_aff(self, text, M, size, font=None, alpha=1.0, color=None, align="c", track=0.0, lead=1.2, clip=None, vertical=False, outline=0,
                 clip_box=None, blur=0.0):
        """M（3×3。字の箱の座標（アンカーが原点）→ 画面）で文字を描く。align が l / r のとき、アンカーは字の箱の左端 / 右端"""
        if alpha <= 0.004 or size < 1.0 or not text.strip():
            return None
        rs = bucket(size)
        L, Wd, Hd = raster(self.fonts, font or self.font, text, rs, track, lead, align, vertical, int(round(outline * rs / max(size, 1e-6))) if outline else 0)
        k = size / rs
        mw, mh = L.size
        ax = (-Wd * k / 2) if align == "l" else (Wd * k / 2) if align == "r" else 0.0
        # マスクの画素 → 字の箱（中心が原点）→ アンカーが原点の座標 → 画面
        P = M @ np.array([[1, 0, -ax], [0, 1, 0], [0, 0, 1.0]]) @ np.array([[k, 0, -mw / 2 * k], [0, k, -mh / 2 * k], [0, 0, 1.0]])
        return self._paste_mask(L, P, alpha, color or self.fg, clip, clip_box, blur)

    def _paste_mask(self, L, P, alpha, color, clip=None, clip_box=None, blur=0.0):
        """マスク L（画素の座標）を 3×3 の P で画面へ写して、色を重ねる。戻り値は画面の外接矩形（クリップ前）か None"""
        mw, mh = L.size
        pts = [P @ np.array([x, y, 1.0]) for x, y in ((0, 0), (mw, 0), (mw, mh), (0, mh))]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        bx = (min(xs), min(ys), max(xs), max(ys))
        W, H = self.W, self.H
        x0, y0 = max(int(math.floor(bx[0])), 0), max(int(math.floor(bx[1])), 0)
        x1, y1 = min(int(math.ceil(bx[2])), W), min(int(math.ceil(bx[3])), H)
        if clip_box is not None:
            x0, y0 = max(x0, int(math.floor(clip_box[0]))), max(y0, int(math.floor(clip_box[1])))
            x1, y1 = min(x1, int(math.ceil(clip_box[2]))), min(y1, int(math.ceil(clip_box[3])))
        if x1 <= x0 or y1 <= y0:
            return bx
        if abs(P[0, 1]) < 1e-9 and abs(P[1, 0]) < 1e-9 and abs(P[0, 0] - 1) < 1e-9 and abs(P[1, 1] - 1) < 1e-9:
            # 平行移動だけ：写し替えず、切り出して貼る
            ox, oy = int(round(P[0, 2])), int(round(P[1, 2]))
            m = L.crop((x0 - ox, y0 - oy, x1 - ox, y1 - oy))
        else:
            Pi = np.linalg.inv(P)
            # 出力の画素 (X, Y) の中心 → 入力の画素。出力の座標は (x0, y0) からの相対
            t = Pi @ np.array([[1, 0, x0], [0, 1, y0], [0, 0, 1.0]])
            m = L.transform((x1 - x0, y1 - y0), Image.AFFINE, (t[0, 0], t[0, 1], t[0, 2], t[1, 0], t[1, 1], t[1, 2]), resample=Image.BILINEAR)
        if clip is not None:
            arr = np.asarray(m)
            xs_ = np.arange(x0, x1)
            keep = (xs_ >= clip[0]) & (xs_ <= clip[1])
            if not keep.all():
                m = Image.fromarray(np.where(keep[None, :], arr, 0).astype(np.uint8))
        if blur > 0.3:
            from PIL import ImageFilter
            m = m.filter(ImageFilter.GaussianBlur(blur))
        if alpha < 0.999:
            m = m.point(lambda v: int(v * alpha))
        self.frame.paste(Image.new("RGB", m.size, tuple(int(v) for v in color)), (x0, y0), m)
        return bx

    # --- 形（kinetic_deco.Pen の薄い写し）
    def line(self, pts, color, w=1.0, a=1.0):
        self.pen.line(pts, color, w, a)

    def poly(self, pts, color, a=1.0):
        self.pen.poly(pts, color, a)

    def fill_rect(self, x, y, w, h, color, a=1.0):
        self.pen.rect(x, y, w, h, color, a)

    def circle(self, cx, cy, r, fill=None, outline=None, w=1.0, a=1.0):
        self.pen.circle(cx, cy, r, fill, outline, w, a)

    def rrect(self, x, y, w, h, r, fill=None, outline=None, ow=1.0, a=1.0):
        if a <= 0.004 or w <= 0 or h <= 0:
            return
        self.pen.d.rounded_rectangle([x, y, x + w - 1, y + h - 1], radius=max(0, min(r, w / 2, h / 2)), fill=self.pen._c(fill, a) if fill else None,
                                     outline=self.pen._c(outline, a) if outline else None, width=max(1, int(round(ow))))


def flow_units(env, units, font, max_w, max_h, max_lines=4, max_size=1e9, track=0.0, lead=1.22, sp=None):
    """語を、箱に収まる均等な行に流す。戻り値 dict(size, pos=[{x,y,w,li}…（箱の中心からの相対）], L, w, h)"""
    lat = any("a" <= ch.lower() <= "z" for u in units for ch in u)
    sp = sp if sp is not None else (0.32 if lat else 0.08)
    ws = [env.em(u, font, track) for u in units]
    n = len(units)

    def partitions(n_, L):
        out = []

        def rec(start, left, acc):
            if left == 1:
                out.append(acc + [(start, n_)])
                return
            for e in range(start + 1, n_ - left + 2):
                rec(e, left - 1, acc + [(start, e)])
        if 1 <= L <= n_:
            rec(0, L, [])
        return out

    best = None
    for L in range(1, min(n, max_lines) + 1):
        bp, bw = None, 1e9
        for pt in partitions(n, L)[:80]:
            lw = []
            for a, b in pt:
                w = 0.0
                for i in range(a, b):
                    w += ws[i] + (sp if i > a else 0)
                lw.append(w)
            mw = max(lw)
            if mw < bw:
                bw, bp = mw, (pt, lw)
        if bp is None:
            continue
        size = min(max_w / bw, max_h / (L * lead - (lead - 1)), max_size)
        if best is None or size > best["size"] * 1.1:
            best = {"size": size, "L": L, "pt": bp[0], "lw": bp[1]}
    size = best["size"]
    pos = [None] * n
    for li, (a, b) in enumerate(best["pt"]):
        y = (li - (best["L"] - 1) / 2) * lead * size
        x = -best["lw"][li] * size / 2
        for i in range(a, b):
            w = ws[i] * size
            pos[i] = {"x": x + w / 2, "y": y, "w": w, "li": li}
            x += w + sp * size
    return {"size": size, "pos": pos, "L": best["L"], "w": max(best["lw"]) * size, "h": (best["L"] * lead - (lead - 1)) * size, "ws": ws}


def sprg(t, k=7.0, f=18.0):
    """1 → 0 に向かう減衰ばね（0 を行き過ぎる）。t は秒"""
    return 1.0 if t <= 0 else math.exp(-k * t) * math.cos(f * t)


def rot_v(x, y, a):
    c, s = math.cos(a * DEG), math.sin(a * DEG)
    return x * c - y * s, x * s + y * c


def aff(a=0.0, b=0.0, c=0.0, d=1.0, e=0.0, f=0.0):
    """キャンバスの transform(a, b, c, d, e, f)（x' = a x + c y + e、y' = b x + d y + f）の 3×3 行列"""
    return np.array([[a, c, e], [b, d, f], [0, 0, 1.0]])


def draw_scene(name, frame, fonts, cut, tl, dur, fg, acc, bg, font):
    """行を scene の原理で描く（frame は PIL RGB）。tl はカットの始まりからの秒"""
    kd._load_principles()
    d = kd.load_design("scene", name)
    env = SceneEnv(name, frame, fonts, cut["start"] + tl, tl, dur, fg, acc, bg, cut, font, d["params"])
    kd.PRINCIPLES[("scene", d["principle"])]["fn"](env, env.P)
    return env
