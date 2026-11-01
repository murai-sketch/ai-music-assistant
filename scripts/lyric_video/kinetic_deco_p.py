# -*- coding: utf-8 -*-
"""
kinetic_deco_p.py
装飾（decor）の原理。意匠は decos/decor/<原理>/<意匠>.json（kinetic_deco.py）。
どれも env.pen（PIL の ImageDraw）で frame に直接描く。字より下に描く（読み字は後から上に乗る）。読み字の外接矩形（env.bb）を避ける。
時刻 env.lt（カットの始まりから）の関数で、前のフレームを覚えない。乱数は env.r（kinetic_points._crc）から。

公開されているアプリの部品を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。
"""

import math

import numpy as np
from PIL import Image

from kinetic_deco import (FONT_BODY, FONT_HEAVY, FONT_MONO, FONT_SERIF, PRINCIPLES, bell, clamp, contrast, in_cubic, in_out_cubic, in_out_sine,
                          lerp, mix, noise1, out_back, out_cubic, out_expo, register, wrap)

DEG = math.pi / 180.0
TAU = math.tau


def _fmt_time(t):
    return f"{int(t // 60):02d}:{t % 60:04.1f}"


def _lyric_char(env, k):
    row = env.text_row()
    chars = [c for c in row if c not in "、。，．・！？!?…‥」』）〉》】〕］｝「『（〈《【〔［｛〜～ー—―"]
    return chars[k % len(chars)] if chars else None


def _line_text(env, limit):
    t = " ".join(str(env.cut.get("text", "")).split())
    return t if len(t) <= limit else t[:limit - 1] + "…"


def _frame_noise(k):
    if k not in _NOISE:
        rng = np.random.default_rng(5511 + k)
        v = (rng.random((96, 128)) ** 1.3 * 255).astype(np.uint8)
        _NOISE[k] = v
    return _NOISE[k]


_NOISE = {}


def _blend_mask(env, mask, color, a):
    """'L' のマスク（画面と同じ大きさ）で、色を不透明度 a で重ねる"""
    if a <= 0.004:
        return
    m = mask.point(lambda v: int(v * a)) if a < 0.999 else mask
    env.frame.paste(Image.new("RGB", env.frame.size, tuple(color)), (0, 0), m)


# ---------------------------------------------------------------------------
# 引っ掻き傷：言葉のまわりに、平行な爪痕が走る

@register("decor", "claw_scratches", {"n_groups": ("num", 1, 4, 2)})
def claw_scratches(env, P):
    bb, W, H, u = env.bb, env.W, env.H, min(env.W, env.H)
    out = env.out_e()
    n = int(P.n_groups)
    for g in range(n):
        e = out_expo((env.lt - 0.08 - g * 0.18) / 0.16) * out
        if e <= 0:
            continue
        corner = (g + (P.v or 0)) % 4
        right, low = corner % 2 == 1, corner >= 2
        L = u * env.rr(0.28, 0.42, g, 1)
        ang = (-1 if right else 1) * env.rr(55, 75, g, 2) * DEG * (-1 if low else 1)
        cx = env.rr(W * 0.72, W * 0.9, g, 3) if right else env.rr(W * 0.1, W * 0.28, g, 3)
        cy = env.rr(H * 0.72, H * 0.88, g, 4) if low else env.rr(H * 0.12, H * 0.28, g, 4)
        if env.hit(cx - L / 2, cy - L / 2, cx + L / 2, cy + L / 2, u * 0.02):
            cy = max(cy, bb.y1 + L * 0.6) if low else min(cy, bb.y0 - L * 0.6)
        dx, dy, px, py = math.sin(ang), -math.cos(ang), math.cos(ang), math.sin(ang)
        col = env.acc if (g % 2 and contrast(env.acc, env.bg) > 1.8) else env.fg
        for k in range(4):
            off = (k - 1.5) * u * 0.042
            ln = L * (0.75 + 0.3 * env.r(g, k, 5)) * e
            st = env.r(g, k, 6) * L * 0.1
            x0 = cx + px * off - dx * L / 2 + dx * st
            y0 = cy + py * off - dy * L / 2 + dy * st
            m = 10
            pts = []
            for i in range(m + 1):
                f = i / m
                j = env.rs(g, k, i) * u * 0.004
                pts.append((x0 + dx * ln * f + px * j, y0 + dy * ln * f + py * j))
            lw = u * 0.011
            for i in range(m):
                env.pen.line([pts[i], pts[i + 1]], col, max(1, lw * math.sin(math.pi * (i + 0.5) / m)), 0.85)


# ---------------------------------------------------------------------------
# 魔法陣：ゆっくり回る記号の輪と七芒星を、細い線で言葉の裏に

@register("decor", "sigil", {})
def sigil(env, P):
    bb, u = env.bb, min(env.W, env.H)
    e = in_out_sine(env.lt / 1.2)
    out = env.out_e()
    if out <= 0:
        return
    cx, cy = bb.cx, bb.cy
    R = min(u * 0.46, max(bb.w, bb.h) * 0.62 + u * 0.08)
    col = mix(env.bg, env.fg, 0.3 if env.dark else 0.28)
    lw = max(1.2, u * 0.0022)
    rot = env.lt * 4 * (-1 if P.right else 1) * DEG
    a = out
    pen = env.pen
    pen.arc(cx, cy, R, -90, -90 + 360 * e, col, lw * 1.4, a)
    pen.arc(cx, cy, R * 0.9, 90, 90 + 360 * e, col, lw, a)
    pen.arc(cx, cy, R * 0.62, -90, -90 + 360 * e, col, lw, a * 0.8)
    pts = []
    for i in range(8):
        an = rot - math.pi / 2 + ((i * 3) % 7) / 7 * TAU
        pts.append((cx + math.cos(an) * R * 0.9, cy + math.sin(an) * R * 0.9))
    pts[-1] = pts[0]
    pen.poly_partial(pts, clamp((env.lt - 0.3) / 1.2), col, lw, a)
    m = 42
    for i in range(int(m * e)):
        an = rot * -0.6 + i / m * TAU
        t = env.h(i, 3) % 4
        r0, r1 = R * 0.915, R * 0.985
        c, sn = math.cos(an), math.sin(an)
        if t == 0:
            pen.line([(cx + c * r0, cy + sn * r0), (cx + c * r1, cy + sn * r1)], col, lw, a)
        elif t == 1:
            pen.circle(cx + c * (r0 + r1) / 2, cy + sn * (r0 + r1) / 2, R * 0.012, outline=col, w=lw, a=a)
        elif t == 2:
            q, d = (r0 + r1) / 2, R * 0.018
            pen.line([(cx + c * q - sn * d, cy + sn * q + c * d), (cx + c * q + sn * d, cy + sn * q - c * d)], col, lw, a)


# ---------------------------------------------------------------------------
# 見ている目：隅の目が開き、言葉を追い、変なときにまばたきする

@register("decor", "watch_eye", {"big": ("bool", False)})
def watch_eye(env, P):
    bb, W, H, u = env.bb, env.W, env.H, min(env.W, env.H)
    ew = u * (0.22 if P.big else 0.16)
    eh = ew * 0.26
    x = W - u * 0.07 - ew / 2 if P.right else u * 0.07 + ew / 2
    y = H - u * 0.08 - eh if P.low else u * 0.08 + eh
    if env.hit(x - ew / 2, y - eh, x + ew / 2, y + eh, u * 0.02):
        y = max(y, min(H - eh * 1.2, bb.y1 + eh * 1.6)) if P.low else min(y, max(eh * 1.2, bb.y0 - eh * 1.6))
    out = env.out_e()
    opened = out_cubic((env.lt - 0.2) / 0.6) * out
    for k in range(3):
        at = 0.9 + env.r(k, 5) * 3 + k * 1.3
        d = abs(env.lt - at)
        if d < 0.08:
            opened *= d / 0.08
    pen = env.pen
    col, lw = env.fg, max(1.2, u * 0.003)
    if opened <= 0.01:
        pen.line([(x - ew / 2, y), (x + ew / 2, y)], col, lw, 0.8 * out * clamp(env.lt / 0.2))
        return
    top, bot = [], []
    for i in range(17):
        f = i / 16
        xx = x - ew / 2 + ew * f
        top.append((xx, y - math.sin(math.pi * f) * eh * opened))
        bot.append((xx, y + math.sin(math.pi * f) * eh * opened))
    tx, ty = bb.cx, bb.cy
    an = math.atan2(ty - y, tx - x)
    look = min(1.0, math.hypot(tx - x, ty - y) / u)
    ix = x + math.cos(an) * ew * 0.18 * look + noise1(env.lt * 0.8, env.seed) * ew * 0.03
    iy = y + math.sin(an) * eh * 0.3 * look
    # 目の開きの内側だけに黒目を描く（小さな画像に描いて多角形で切る）
    x0, y0 = int(x - ew / 2) - 2, int(y - eh) - 2
    w_, h_ = int(ew) + 4, int(eh * 2) + 4
    tile = Image.new("RGBA", (w_, h_), (0, 0, 0, 0))
    from PIL import ImageDraw
    td = ImageDraw.Draw(tile)
    td.ellipse([ix - x0 - eh * 0.78, iy - y0 - eh * 0.78, ix - x0 + eh * 0.78, iy - y0 + eh * 0.78], outline=col + (255,), width=max(1, int(lw)))
    pupil = env.accent() if env.dark else env.fg
    td.ellipse([ix - x0 - eh * 0.34, iy - y0 - eh * 0.34, ix - x0 + eh * 0.34, iy - y0 + eh * 0.34], fill=pupil + (255,))
    mask = Image.new("L", (w_, h_), 0)
    ImageDraw.Draw(mask).polygon([(px - x0, py - y0) for px, py in top + bot[::-1]], fill=255)
    tile.putalpha(Image.composite(tile.getchannel("A"), Image.new("L", (w_, h_), 0), mask))
    env.frame.paste(tile, (x0, y0), tile)
    pen.line(top, col, lw * 1.3, 1.0)
    pen.line(bot, col, lw, 1.0)
    for k in range(5):
        f = 0.2 + k * 0.15
        p = top[int(round(f * 16))]
        pen.line([p, (p[0] + (f - 0.5) * ew * 0.12, p[1] - eh * 0.35 * opened)], col, lw * 0.8, 0.8)


# ---------------------------------------------------------------------------
# 砂嵐の欠片：画面の縁に小さな砂嵐の四角がちらつく

@register("decor", "static_patch", {"pieces": ("num", 1, 4, 2)})
def static_patch(env, P):
    W, H, u = env.W, env.H, min(env.W, env.H)
    a0 = env.inout(0.2)
    if a0 <= 0:
        return
    st = int(env.lt * 24)       # 24Hz 以下の時計
    n = 3 + int(P.pieces) * 2
    for k in range(n):
        if env.r(k, st, 1) < 0.35:
            continue
        w = u * env.rr(0.06, 0.2, k, 2)
        h = u * env.rr(0.02, 0.07, k, 3)
        edge = env.h(k, 4) % 4
        x = env.r(k, 5) * (W - w)
        y = env.r(k, 6) * (H - h)
        if edge == 0:
            y = env.rr(0.02, 0.18, k, 7) * H
        elif edge == 1:
            y = H - h - env.rr(0.02, 0.18, k, 7) * H
        elif edge == 2:
            x = env.rr(0.01, 0.1, k, 7) * W
        else:
            x = W - w - env.rr(0.01, 0.1, k, 7) * W
        x += env.rs(k, st >> 1, 8) * u * 0.02
        if env.hit(x, y, x + w, y + h, u * 0.02):
            continue
        N = _frame_noise((st + k) % 4)
        sx, sy = int(env.r(k, st, 9) * 64), int(env.r(k, st, 10) * 48)
        patch = Image.fromarray(N[sy:sy + 24, sx:sx + 48]).resize((max(1, int(w)), max(1, int(h))), Image.NEAREST)
        a = a0 * env.rr(0.45, 0.85, k, st, 11)
        env.frame.paste(Image.merge("RGB", (patch, patch, patch)), (int(x), int(y)), patch.point(lambda v: int(255 * a)))


# ---------------------------------------------------------------------------
# 光の筋と埃：高い窓からの斜めの光に、埃が漂う

@register("decor", "dust_beam", {})
def dust_beam(env, P):
    W, H, u = env.W, env.H, min(env.W, env.H)
    a = env.inout(0.8)
    if a <= 0:
        return
    L = env.fg if env.dark else env.bg
    L = env.fg if np.mean(env.fg) > np.mean(env.bg) else env.bg
    right = bool(P.right)
    x0 = W * 0.78 if right else W * 0.22
    w0, w1 = W * 0.12, W * 0.34
    sl = (-1 if right else 1) * W * 0.28
    k = 0.1 if env.dark else 0.22
    # 半分の解像度で斜めの帯の濃さ（上が濃く、下に向かって消える）を作る
    hw, hh_ = W // 2, H // 2
    ys = (np.arange(hh_, dtype=np.float32) + 0.5) / hh_
    xs = (np.arange(hw, dtype=np.float32) + 0.5) * 2.0
    cx = x0 + sl * ys
    wd = w0 + (w1 - w0) * ys
    inside = (np.abs(xs[None, :] - cx[:, None]) <= (wd[:, None] / 2)).astype(np.float32)
    grad = (1 - ys)[:, None]
    m = (inside * grad * 255).astype(np.uint8)
    mask = Image.fromarray(m).resize((W, H), Image.BILINEAR)
    if not env.dark:
        # 明るい紙では、光の帯のまわりの部屋を少し暗くする
        room = Image.fromarray(((1 - inside) * 255 * 0.12).astype(np.uint8)).resize((W, H), Image.BILINEAR)
        env.frame.paste(Image.new("RGB", (W, H), mix(env.bg, (0, 0, 0), 0.9)), (0, 0), room.point(lambda v: int(v * a)))
    _blend_mask(env, mask, L, k * a)
    dust = env.fg if env.dark else env.sub
    t = env.lt
    pen = env.pen
    for i in range(46):
        fy = wrap(env.r(i, 1) + t * env.rr(0.004, 0.02, i, 2), 1)
        y = fy * H
        f = env.r(i, 3)
        cxx = x0 + sl * fy
        ww = w0 + (w1 - w0) * fy
        x = cxx + (f - 0.5) * ww + math.sin(t * 0.7 + i) * u * 0.01
        pen.circle(x, y, max(1.0, u * env.rr(0.0012, 0.0035, i, 4)), fill=dust, a=a * (0.35 + 0.35 * math.sin(t * 1.5 + i)) * (1 - fy * 0.6))


# ---------------------------------------------------------------------------
# 垂れる墨：画面の上端から、黒い墨がゆっくり垂れる

@register("decor", "ink_drips", {"count": ("num", 3, 14, 8)})
def ink_drips(env, P):
    bb, W, H, u = env.bb, env.W, env.H, min(env.W, env.H)
    out = env.out_e()
    if out <= 0:
        return
    col = mix(env.acc, env.bg, 0.35) if env.dark else mix(env.bg, (0, 0, 0), 0.9)
    band = u * 0.03 * out_cubic(env.lt / 0.4)
    pts = [(-4, -4), (W + 4, -4)]
    for i in range(40, -1, -1):
        pts.append((W * i / 40, band * (0.6 + 0.6 * env.r(i, 1))))
    pen = env.pen
    pen.poly(pts, col, 0.9 * out)
    n = int(P.count) + (P.n or 0) * 3
    lim = max(band * 2, bb.y0 - u * 0.05)
    for k in range(n):
        x = W * (0.03 + 0.94 * env.r(k, 2))
        g = out_cubic((env.lt - env.r(k, 3) * 0.8) / (2.5 + env.r(k, 4) * 3))
        L = u * env.rr(0.06, 0.3, k, 5) * g
        if bb.x0 - u * 0.03 < x < bb.x1 + u * 0.03:
            L = min(L, lim - band)
        if L <= 1:
            continue
        w = u * env.rr(0.004, 0.012, k, 6)
        pen.poly([(x - w, band * 0.5), (x + w, band * 0.5), (x + w * 0.7, band + L), (x - w * 0.7, band + L)], col, 0.9 * out)
        pen.circle(x, band + L, w * 1.35, fill=col, a=0.9 * out)


# ---------------------------------------------------------------------------
# ひび割れ：角から細い亀裂が伸びる

@register("decor", "cracks", {})
def cracks(env, P):
    bb, W, H, u = env.bb, env.W, env.H, min(env.W, env.H)
    out = env.out_e()
    if out <= 0:
        return
    e = out_cubic(env.lt / 1.6)
    ox, oy = (W if P.right else 0), (H if P.low else 0)
    col, lw = env.fg, max(1.0, u * 0.0018)
    base = math.atan2(H / 2 - oy, W / 2 - ox)
    pen = env.pen

    def branch(x, y, an, ln, depth, ident):
        pts = [(x, y)]
        cx, cy = x, y
        m = 7
        for i in range(1, m + 1):
            a = an + env.rs(ident, i, 1) * 0.5
            cx += math.cos(a) * ln / m
            cy += math.sin(a) * ln / m
            if env.hit(cx, cy, cx, cy, u * 0.03):
                break
            pts.append((cx, cy))
        pen.poly_partial(pts, clamp(e * (1 + depth * 0.2) - depth * 0.25), col, max(1.0, lw * (1.4 - depth * 0.35)), 0.75 * out)
        if depth < 2 and len(pts) > 2:
            for k in range(2):
                j = 2 + (env.h(ident, k, 3) % (len(pts) - 1))
                p = pts[min(j, len(pts) - 1)]
                branch(p[0], p[1], an + (0.6 if k else -0.6) * env.rr(0.6, 1.2, ident, k, 4), ln * 0.5, depth + 1, ident * 3 + k + 1)

    for r in range(3):
        branch(ox, oy, base + (r - 1) * 0.35 + env.rs(r, 9) * 0.15, u * env.rr(0.28, 0.42, r, 10), 0, r + 1)


# ---------------------------------------------------------------------------
# 追従スピード線：言葉の後ろから流れる速度線

@register("decor", "speed_trail", {"lines": ("num", 6, 24, 8)})
def speed_trail(env, P):
    bb, W, H, u = env.bb, env.W, env.H, min(env.W, env.H)
    o = out_cubic(env.lt / 0.3) * env.out_e()
    if o <= 0.01:
        return
    vert = bb.h > bb.w * 1.3
    room_a = bb.y0 if vert else bb.x0
    room_b = (H - bb.y1) if vert else (W - bb.x1)
    side = (1 if P.right else -1) if abs(room_a - room_b) < u * 0.05 else (1 if room_b > room_a else -1)
    N = int(P.lines) + (P.n or 0) * 3
    t = env.lt
    col = env.sub if contrast(env.sub, env.bg) >= 1.4 else env.fg
    span = bb.w if vert else bb.h
    ln_ = bb.h if vert else bb.w
    for i in range(N):
        r = lambda k: env.r(i, k)
        f = (i + 0.5) / N
        lw = max(1.5, u * (0.003 + r(1) * 0.006))
        L = u * (0.18 + r(2) * 0.3) * o
        tight = max(room_a, room_b) < u * 0.14
        st = ln_ * (0.2 + r(3) * 0.3) if tight else -u * (0.015 + 0.02 * r(3))
        ph = (t * (1.3 + r(4) * 1.5) + r(5)) % 1
        s0 = st * -1 + ph * L * 0.6
        s1 = s0 + L * (0.35 + 0.65 * (1 - ph))
        a = (0.35 + 0.35 * r(6)) * o * (1 - ph * 0.5)
        if tight:
            c = ((bb.x1 if vert else bb.y1) + span * (0.05 + 0.3 * f)) if i % 2 else ((bb.x0 if vert else bb.y0) - span * (0.05 + 0.3 * f))
        else:
            c = lerp(bb.x0 if vert else bb.y0, bb.x1 if vert else bb.y1, 0.08 + 0.84 * f) + (r(7) - 0.5) * span * 0.04
        e0 = (bb.y0 if vert else bb.x0) if side < 0 else (bb.y1 if vert else bb.x1)
        p0, p1 = e0 + side * s0, e0 + side * s1
        env.pen.line([(c, p0), (c, p1)] if vert else [(p0, c), (p1, c)], col, lw, a)


# ---------------------------------------------------------------------------
# 語カウンター：語が来るたびに1目盛りずつ埋まる小さな棒と、通しの数

def word_times(cut, dur, n_max=6, n_words=None):
    """行の語の出る時刻（秒）。語の数は rows の数（2〜n_max、足りなければ 2）。出る時刻は行の前半に広げる（間隔は 0.38 秒まで）"""
    rows = cut.get("rows") or []
    n = n_words or max(1, min(n_max, len(rows) or 1))
    if n < 2 and dur > 1.2:
        n = 2
    last = max(0.0, min(dur * 0.5, (n - 1) * 0.38))
    return [last * i / (n - 1) if n > 1 else 0.0 for i in range(n)]


def cur_idx(ts, t):
    k = -1
    for i, x in enumerate(ts):
        if t >= x:
            k = i
    return k


@register("decor", "word_ticks", {})
def word_ticks(env, P):
    bb, W, H, u = env.bb, env.W, env.H, min(env.W, env.H)
    o = out_cubic(env.lt / 0.35) * env.out_e()
    if o <= 0.01:
        return
    ts = word_times(env.cut, env.dur)
    n = len(ts)
    k = cur_idx(ts, env.lt)
    seg_w, seg_h, g = u * 0.06, max(4, u * 0.011), u * 0.014
    tot = n * seg_w + (n - 1) * g
    below = bb.y1 + u * 0.08 < H * 0.93
    y = bb.y1 + u * 0.06 if below else bb.y0 - u * 0.06
    cx = clamp(bb.cx, tot / 2 + W * 0.06, W * 0.94 - tot / 2)
    x0 = cx - tot / 2
    acc = env.accent(1.6)
    pen = env.pen
    for i in range(n):
        x = x0 + i * (seg_w + g)
        f = out_expo((env.lt - ts[i]) / 0.18) if i <= k else 0.0
        pen.rect(x, y - seg_h / 2, seg_w, seg_h, env.sub, 0.35 * o)
        if f > 0:
            hh_ = seg_h * (1 + 1.2 * (1 - f)) if i == k else seg_h
            pen.rect(x, y - seg_h / 2 - (seg_h * 0.6 * (1 - f) if i == k else 0), seg_w * f, hh_, acc, o)
    fs = clamp(u * 0.028, 14, 32)
    pen.text(f"{max(1, k + 1):02d} / {n:02d}", x0 + tot + u * 0.02, y, FONT_MONO, fs, env.sub, o)


# ---------------------------------------------------------------------------
# 奥付：行の番号・時間・字数を、空いた隅に小さな版元表示のように打つ

@register("decor", "colophon", {})
def colophon(env, P):
    u = env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    fs = max(12, 16 * u) * 1.1
    lead = fs * 1.7
    n_chars = len(env.text_row())
    lines = [(_line_text(env, 17), FONT_BODY, env.fg),
             (f"No.{int(env.cut.get('index', 1)):02d}  {_fmt_time(env.cut['start'])} – {_fmt_time(env.cut['end'])}", FONT_MONO, env.sub),
             (f"{n_chars} CHARS", FONT_MONO, env.sub)]
    w = max(env.pen.text_w(t, f, fs, 0.12) for t, f, _c in lines)
    h = lead * len(lines)

    class _P:
        right = P.right
        low = P.low is not False
    X, Y, ok, _sx, _sy = env.corner_spot(w + fs * 1.4, h, _P)
    if not ok:
        return
    x = X + fs * 1.4
    e = out_expo(env.lt / 0.6) * o
    env.pen.line([(X, Y), (X, Y + h * e)], env.accent(), max(1.5, 2 * u), o)
    for i, (t, f, c) in enumerate(lines):
        k = int(len(t) * clamp((env.lt - 0.1 - i * 0.14) / 0.45))
        if k > 0:
            env.pen.text(t[:k], x, Y + lead * (i + 0.5), f, fs, c, o * (0.85 if i else 1), track=0.12)


# ---------------------------------------------------------------------------
# 柱とノンブル：上端に行の番号と本文、下端にページ番号

@register("decor", "running_head", {})
def running_head(env, P):
    bb, W, H, u = env.bb, env.W, env.H, env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    m = env.margin()
    fs = max(12, 16 * u) * 0.9
    e = out_expo(env.lt / 0.7) * o
    lw = max(1, u)
    yH = m + fs * 0.6
    if not env.hit(0, yH - fs, W, yH + fs, 8 * u):
        head = f"{int(env.cut.get('index', 1)):02d}　" + _line_text(env, 30)
        tw = env.pen.text_w(head, FONT_BODY, fs, 0.2)
        right = bool(P.right)
        x0 = W - m - tw if right else m
        env.pen.text(head, x0, yH, FONT_BODY, fs, env.sub, e, track=0.2)
        a0 = x0 - fs if right else x0 + tw + fs
        a1 = m if right else W - m
        if (a1 - a0) * (-1 if right else 1) > 20:
            env.pen.line([(a0, yH), (lerp(a0, a1, e), yH)], env.sub, lw, 0.6 * o)
    yF = H - m - fs * 0.2
    folio = f"{int(env.cut.get('index', 1)):03d}"
    fw = env.pen.text_w(folio, FONT_MONO, fs * 1.3, 0.2)
    xF = m + fw / 2 if P.right else W - m - fw / 2
    if not env.hit(xF - fw, yF - fs * 1.2, xF + fw, yF + fs, 8 * u):
        a = out_cubic((env.lt - 0.2) / 0.4) * o
        env.pen.text(folio, xF, yF, FONT_MONO, fs * 1.3, env.fg, a, align="c", track=0.2)
        env.pen.line([(xF - fw * 0.9, yF - fs * 1.1), (xF + fw * 0.9, yF - fs * 1.1)], env.accent(), max(1.5, 2 * u), a)


# ---------------------------------------------------------------------------
# 字割り線：字の枠の縁に、言葉から縁へ向かう細い線を引く（書体見本のように）

@register("decor", "glyph_body_lines", {})
def glyph_body_lines(env, P):
    bb, W, H, u = env.bb, env.W, env.H, env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    if bb.h > bb.w * 1.3:
        return      # 縦組みの行：横に割るものが無い
    m = env.margin() * 0.6
    n = max(1, min(16, len(env.text_row())))
    xs = [lerp(bb.x0, bb.x1, i / n) for i in range(n + 1)]       # 字の枠は等分で近似する（字ごとの枠は持たない）
    gap = 10 * u + bb.h * 0.06
    lw = max(1, round(0.9 * u))
    a = 0.45 * o
    pen = env.pen
    for i, x in enumerate(xs):
        e = out_expo((env.lt - i * 0.015) / 0.7)
        if e <= 0:
            continue
        t0, b0 = bb.y0 - gap, bb.y1 + gap
        t1 = t0 - (t0 - m) * e
        b1 = b0 + (H - m - b0) * e
        if t0 > m:
            pen.line([(x, t0), (x, t1)], env.sub, lw, a)
        if b0 < H - m:
            pen.line([(x, b0), (x, b1)], env.sub, lw, a)
    e = out_expo((env.lt - 0.1) / 0.8) * o
    for y in (bb.y0, bb.y1):
        pen.line([(bb.x0 - gap, y), (bb.x0 - gap - (bb.x0 - gap - m) * e, y)], env.sub, lw, a)
        pen.line([(bb.x1 + gap, y), (bb.x1 + gap + (W - m - bb.x1 - gap) * e, y)], env.sub, lw, a)
    fs = max(12, 16 * u) * 0.75
    if bb.y0 - gap > m + fs * 2:
        pen.text(f"{n:02d} / W{int(bb.w / u)}", xs[0] + 4 * u, bb.y0 - gap - fs * 0.8, FONT_MONO, fs, env.accent(), e, track=0.12)


# ---------------------------------------------------------------------------
# 文字罫：行の文字を小さく繰り返した罫が、上端と下端を逆向きに流れる

@register("decor", "text_rule", {"both": ("bool", True)})
def text_rule(env, P):
    bb, W, H, u = env.bb, env.W, env.H, env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    m = env.margin()
    fs = max(12, 16 * u) * 0.72
    font = FONT_MONO if (P.v or 0) % 2 else FONT_BODY
    unit = _line_text(env, 40) + "　／　"
    per = env.pen.text_w(unit, font, fs, 0.18)
    if per < 4:
        return
    rows = [m * 0.75, H - m * 0.75] if P.both else [H - m * 0.75 if P.low else m * 0.75]
    for k, y in enumerate(rows):
        if env.hit(0, y - fs, W, y + fs, 6 * u):
            continue
        e = out_expo((env.lt - k * 0.1) / 0.8)
        d = 1 if k % 2 else -1
        off = ((env.lt * 26 * u * d) % per + per) % per
        L = (W - m * 1.2) * e
        x0 = (W - L) / 2
        # 帯の長さで切る：小さな画像に描いて貼る
        tile = Image.new("RGBA", (max(1, int(L)), int(fs * 2)), (0, 0, 0, 0))
        from kinetic_deco import Pen
        tp = Pen(tile, env.fonts)
        reps = min(30, int(W * 1.2 / per) + 2)
        xx = -per + off
        for _ in range(reps):
            tp.text(unit, xx, fs, font, fs, env.sub, 0.8 * o, track=0.18)
            xx += per
        env.frame.paste(tile, (int(x0), int(y - fs)), tile)
        ry = y + (-1 if (k or P.low) else 1) * fs * 1.05
        env.pen.line([(x0, ry), (x0 + L, ry)], env.sub, max(1, round(0.8 * u)), 0.5 * o)


# ---------------------------------------------------------------------------
# 級数見本：行の鍵の字を、5つの大きさで同じ基線に並べる（隅に）

@register("decor", "type_scale", {})
def type_scale(env, P):
    u = env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    ch = _lyric_char(env, 0)
    row = env.text_row()
    kanji = [c for c in row if "一" <= c <= "鿿"]
    ch = kanji[0] if kanji else ch
    if not ch:
        return
    S0 = min(env.W, env.H) * 0.085
    ks = [1, 0.72, 0.52, 0.37, 0.26]
    font = FONT_SERIF if (P.v or 0) % 2 else FONT_HEAVY
    gap_k = 0.18
    w = sum(S0 * k * (1 + gap_k) for k in ks)
    fs = max(12, 16 * u) * 0.7
    h = S0 + fs * 2.2
    X, Y, ok, _sx, _sy = env.corner_spot(w, h)
    if not ok:
        return
    yb = Y + S0 * 0.95
    x = X
    for i, k in enumerate(ks):
        s = S0 * k
        a = out_cubic((env.lt - 0.1 - i * 0.07) / 0.3) * o
        if a > 0:
            env.pen.text(ch, x + s / 2, yb - s * 0.46, font, s, env.fg if i == 0 else env.sub, a, align="c")
            env.pen.text(str(int(round(s / u * 0.75))), x + s / 2, yb + fs * 1.1, FONT_MONO, fs, env.sub, a * 0.9, align="c", track=0.05)
        x += s * (1 + gap_k)
    e = out_expo(env.lt / 0.6) * o
    env.pen.line([(X, yb + fs * 0.25), (X + (x - X) * e, yb + fs * 0.25)], env.accent(), max(1, u), 0.8 * o)


# ---------------------------------------------------------------------------
# 大きな約物：言葉の対角に、薄く大きな「 」を置く

@register("decor", "big_punct", {})
def big_punct(env, P):
    bb, W, H = env.bb, env.W, env.H
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    pairs = [("「", "」"), ("『", "』"), ("“", "”")]
    v = (P.v or 0) % 3
    a0, a1 = pairs[v]
    quote = v == 2
    S = clamp(bb.h * (1.6 if quote else 2.1), min(W, H) * 0.22, min(W, H) * 0.55)
    gap = S * 0.04
    e = out_cubic(env.lt / 0.7)
    sl = (1 - e) * S * 0.25
    col = mix(env.bg, env.acc, 0.42) if P.accent else mix(env.bg, env.fg, 0.2)
    if not quote:
        xl, yt = bb.x0 - gap - 0.2 * S, bb.y0 - gap + 0.4 * S
        xr, yb = bb.x1 + gap + 0.2 * S, bb.y1 + gap - 0.4 * S
    else:
        xl, yt = bb.x0 - gap - 0.22 * S, bb.y0 + 0.42 * S
        xr, yb = bb.x1 + gap + 0.22 * S, bb.y1 + 0.12 * S
    env.pen.text(a0, xl - sl, yt - sl, FONT_SERIF, S, col, e * o, align="c")
    env.pen.text(a1, xr + sl, yb + sl, FONT_SERIF, S, col, e * o, align="c")


# ---------------------------------------------------------------------------
# 引き出し線：言葉の角から線を引き、ラベルを付ける

@register("decor", "leaders", {})
def leaders(env, P):
    bb, W, H, u = env.bb, env.W, env.H, env.U
    e = out_expo((env.lt - 0.1) / 0.45) * env.out_e()
    if e <= 0:
        return
    labels = [f"No.{int(env.cut.get('index', 1)):02d} / {_fmt_time(env.cut['start'])}", f"{len(env.text_row())} CHARS", "─"]
    fs = clamp(H * 0.018, 11, 20)
    anchors = [(bb.x1, bb.y0), (bb.x0, bb.y1), (bb.x1, bb.y1)]
    for k in range(2):
        ax, ay = anchors[k]
        sx = -1 if k == 1 else 1
        tx = clamp(ax + sx * W * env.rr(0.06, 0.14, k, 1), W * 0.06, W * 0.94)
        ty = clamp(ay + (-1 if k == 0 else 1) * H * env.rr(0.08, 0.16, k, 2), H * 0.08, H * 0.92)
        env.pen.poly_partial([(ax, ay), (tx, ty), (tx + sx * W * 0.05, ty)], e, env.sub, 1.2, 1.0)
        env.pen.circle(ax, ay, 3.5, fill=env.accent(), a=e)
        env.pen.text(labels[k], tx + sx * W * 0.055, ty - fs * 0.9, FONT_MONO if k else FONT_BODY, fs, env.fg, e, align="r" if k == 1 else "l", track=0.06)


# ---------------------------------------------------------------------------
# 落款：言葉の字を1つ彫った赤い印を、そばに押す

@register("decor", "seal", {})
def seal(env, P):
    u = env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0.08:
        return
    ch = _lyric_char(env, 3 + (P.v or 0))
    if not ch:
        return
    S = clamp(min(env.W, env.H) * 0.074, 48 * u, 92 * u)

    class _P:
        right = (P.v or 0) % 3 != 2
        low = True
        corner = P.corner
        v = P.v
    X, Y, cx, cy, ok = env.near_spot(S * 1.3, S * 1.3, 14 * u, _P)
    p = clamp((env.lt - 0.08) / 0.3)
    q = out_cubic(p)
    a = clamp(p * 4) * o * (1 if ok else 0.4)
    s = lerp(1.5, 1, q)
    rot = (env.rs(1) * 5 - (1 - q) * 12) * DEG
    round_ = (P.v or 0) % 2 == 1
    h = S / 2 * s
    cs, sn = math.cos(rot), math.sin(rot)

    def T(x, y):
        return (cx + (x * cs - y * sn) * s, cy + (x * sn + y * cs) * s)

    pts = []
    if round_:
        for i in range(28):
            an = i / 28 * TAU
            r = S / 2 * (1 + env.rs(i, 2) * 0.025)
            pts.append(T(math.cos(an) * r, math.sin(an) * r))
    else:
        c = [(-S / 2, -S / 2), (S / 2, -S / 2), (S / 2, S / 2), (-S / 2, S / 2)]
        for k in range(4):
            p0, p1 = c[k], c[(k + 1) % 4]
            for i in range(4):
                t = i / 4
                j = env.rs(k, i, 3) * 1.3 * u
                pts.append(T(lerp(p0[0], p1[0], t) + (j if k % 2 else 0), lerp(p0[1], p1[1], t) + (0 if k % 2 else j)))
    env.pen.poly(pts, env.acc if contrast(env.acc, env.bg) > 1.8 else (190, 40, 40), a * 0.95)
    inner = (P.v or 0) % 3 == 2
    if inner:
        if round_:
            env.pen.circle(cx, cy, S / 2 * 0.84 * s, outline=env.bg, w=1.6 * u, a=a)
        else:
            q4 = [T(-S / 2 * 0.84, -S / 2 * 0.84), T(S / 2 * 0.84, -S / 2 * 0.84), T(S / 2 * 0.84, S / 2 * 0.84), T(-S / 2 * 0.84, S / 2 * 0.84)]
            env.pen.line(q4 + [q4[0]], env.bg, 1.6 * u, a)
    env.pen.text(ch, cx, cy + S * 0.02, FONT_SERIF, S * 0.62 * s, env.bg, a, align="c")
    for i in range(9):
        px, py = T(env.rs(i, 5) * S / 2 * 0.9, env.rs(i, 6) * S / 2 * 0.9)
        env.pen.circle(px, py, (0.6 + env.r(i, 7) * 1.6) * u, fill=env.bg, a=a * 0.7)


# ---------------------------------------------------------------------------
# 家紋：二重の輪の内側に、円と弧だけの紋を描く

def _arc_pts(cx, cy, r, a0, a1, n=32):
    return [(cx + r * math.cos((a0 + (a1 - a0) * i / n) * DEG), cy + r * math.sin((a0 + (a1 - a0) * i / n) * DEG)) for i in range(n + 1)]


def _kamon_paths(kind):
    out = []
    if kind == 0:       # 三つ巴
        for k in range(3):
            th0 = (-90 + k * 120) * DEG
            sw, h0, M = 150 * DEG, 0.27, 30
            outer, inner = [], []
            for i in range(M + 1):
                t = i / M
                th = th0 + t * sw
                rc = 0.38 + 0.46 * t
                w = h0 * (1 - t) ** 0.85
                outer.append((math.cos(th) * (rc + w), math.sin(th) * (rc + w)))
                inner.append((math.cos(th) * (rc - w), math.sin(th) * (rc - w)))
            hc = (math.cos(th0) * 0.38, math.sin(th0) * 0.38)
            rh = (math.cos(th0), math.sin(th0))
            tg = (-math.sin(th0), math.cos(th0))
            cap = []
            for i in range(1, 16):
                f = i / 16 * math.pi
                cap.append((hc[0] + h0 * (-rh[0] * math.cos(f) - tg[0] * math.sin(f)), hc[1] + h0 * (-rh[1] * math.cos(f) - tg[1] * math.sin(f))))
            out.append(outer + inner[::-1] + cap + [outer[0]])
    elif kind == 1:     # 七宝
        for k in range(4):
            a = k * 90
            out.append(_arc_pts(math.cos(a * DEG) * 0.5, math.sin(a * DEG) * 0.5, 0.5, a + 180, a + 540, 40))
        out.append(_arc_pts(0, 0, 0.13, -90, 270, 20))
    elif kind == 2:     # 梅鉢
        for k in range(5):
            a = -90 + k * 72
            out.append(_arc_pts(math.cos(a * DEG) * 0.6, math.sin(a * DEG) * 0.6, 0.3, a + 180, a + 540, 32))
        out.append(_arc_pts(0, 0, 0.17, -90, 270, 20))
    elif kind == 3:     # 輪違い
        out += [_arc_pts(-0.3, 0, 0.55, 0, 360, 48), _arc_pts(0.3, 0, 0.55, 180, 540, 48)]
    else:               # 三つ輪
        for k in range(3):
            a = -90 + k * 120
            out.append(_arc_pts(math.cos(a * DEG) * 0.4, math.sin(a * DEG) * 0.4, 0.46, a + 180, a + 540, 40))
    return out


KAMON_NAMES = ("丸に三つ巴", "丸に七宝", "丸に梅鉢", "丸に輪違い", "丸に三つ輪")


@register("decor", "kamon", {})
def kamon(env, P):
    u = env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    R = clamp(min(env.W, env.H) * 0.075, 48 * u, 96 * u)
    fs = max(12, 16 * u) * 0.85
    X, Y, ok, _sx, _sy = env.corner_spot(R * 2.3, R * 2.3 + fs * 2.2, P)
    cx, cy = X + R * 1.15, Y + R * 1.15
    a = o * (1 if ok else 0.35)
    kind = ((P.v or 0) + env.h("k") % 3) % 5
    lw = max(1, 1.5 * u)
    e0 = in_out_cubic(env.lt / 0.6)
    pen = env.pen
    pen.arc(cx, cy, R, -90, -90 + 360 * e0, env.fg, lw, a)
    pen.arc(cx, cy, R * 0.9, 90, 90 + 360 * e0, env.fg, max(1, 0.8 * u), a * 0.55)
    spin = env.lt * 8 * (1 if P.right else -1) if kind in (0, 4) else 0
    ang = ((1 - out_expo(env.lt / 0.9)) * -70 + spin + (env.r("r") * 120 if kind == 0 else 0)) * DEG
    col = env.accent() if P.accent else env.fg
    s = R * 0.8
    c_, s_ = math.cos(ang), math.sin(ang)
    for i, p in enumerate(_kamon_paths(kind)):
        e = in_out_cubic((env.lt - 0.12 - i * 0.07) / 0.55)
        if e <= 0:
            continue
        pts = [(cx + (x * c_ - y * s_) * s, cy + (x * s_ + y * c_) * s) for x, y in p]
        pen.poly_partial(pts, e, col, lw * 1.1, a)
    pen.circle(cx, cy, 2.2 * u, fill=env.accent(), a=a * out_expo((env.lt - 0.5) / 0.3))
    pen.text(KAMON_NAMES[kind], cx, cy + R + fs * 1.35, FONT_SERIF, fs, env.sub, a * out_cubic((env.lt - 0.45) / 0.4), align="c", track=0.32)


# ---------------------------------------------------------------------------
# 青海波：角から広がる、重なる同心円弧の波

@register("decor", "seigaiha", {})
def seigaiha(env, P):
    W, H, u = env.W, env.H, env.U
    if env.lt < 0:
        return
    o = env.out_e()
    if o <= 0.003:
        return
    r = clamp(min(W, H) * 0.05, 34 * u, 60 * u)
    sx = 1 if P.right else -1
    sy = 1 if P.low else -1
    ox, oy = (W if sx > 0 else 0), (H if sy > 0 else 0)
    pw = W * env.rr(0.42, 0.62, 1)
    ph = H * env.rr(0.45, 0.65, 2)
    grow = out_cubic(env.lt / 1.0) * 1.3
    drift = ((env.lt * 7 * u) % (2 * r)) * -sx
    NR = 4
    gam = []
    for k in range(NR):
        rho = r * (1 - k / NR)
        ca = (rho * rho + 1.25 * r * r - r * r) / (2 * rho * 1.118 * r)
        gam.append(max(0.0, math.acos(clamp(ca, -1, 1)) - 26.565 * DEG))
    buckets = [[], [], [], []]
    rows = int(math.ceil(ph / (r / 2))) + 2
    cols = int(math.ceil(pw / (2 * r))) + 2
    y0 = H - ph if sy > 0 else -r
    x0 = W - pw - 2 * r if sx > 0 else -2 * r
    for j in range(min(rows, 80)):
        y = y0 + j * r / 2
        for i in range(min(cols, 60)):
            x = x0 + i * 2 * r + (j % 2) * r + drift
            d = math.hypot((x - ox) / pw, (y - oy) / ph)
            f = clamp(1 - d) ** 0.6 * clamp((grow - d) * 3)
            if f <= 0.04:
                continue
            b = min(3, int(f * 4))
            buckets[b].append((x, y))
    col = env.accent() if P.accent else env.sub
    base = (0.5 if P.accent else 0.46) * (1 if env.dark else 0.8) * o
    lw = max(1, round(1.3 * u))
    for b, lst in enumerate(buckets):
        a = base * (b + 1) / 4
        for x, y in lst:
            for k in range(NR):
                rho = r * (1 - k / NR)
                # 上半分（π+gam → 2π−gam）の円弧
                env.pen.arc(x, y, rho, math.degrees(math.pi + gam[k]), math.degrees(TAU - gam[k]), col, lw, a)


# ---------------------------------------------------------------------------
# 提灯：上端から吊り下がって揺れる提灯が、言葉の字を1つずつ掲げる

@register("decor", "chochin", {})
def chochin(env, P):
    bb, W, H, u = env.bb, env.W, env.H, env.U
    o = env.out_e()
    if o <= 0.003 or env.lt < 0:
        return
    m = env.margin()
    lw0 = clamp(min(W, H) * 0.066, 42 * u, 86 * u)
    lh = lw0 * 1.32
    gap = 24 * u
    K = max(5, int((W - 2 * m) // (lw0 * 1.9)))
    cands = []
    for i in range(K):
        x = m + lw0 * 0.7 + (W - 2 * m - lw0 * 1.4) * i / max(1, K - 1)
        over = x + lw0 * 0.75 > bb.x0 - gap and x - lw0 * 0.75 < bb.x1 + gap
        floor = (bb.y0 - gap) if over else H * 0.62
        room = floor - lh * 1.3 - 10 * u
        if room >= 16 * u:
            cands.append((x, room, i))
    want = min(K, 3 + (P.n or 0) % 3)
    pick = []
    for j in range(want):
        ideal = round((j + 0.5) * K / want - 0.5 + env.rs(j, 4) * 0.4)
        pool = [c for c in cands if all(abs(p[0] - c[0]) > lw0 * 1.6 for p in pick)]
        pool.sort(key=lambda c: abs(c[2] - ideal))
        if pool and abs(pool[0][2] - ideal) <= max(1, K / want / 2):
            pick.append(pool[0])
    pick.sort()
    body = env.vis(env.acc)
    rib = mix(body, env.bg, 0.45)
    cap = env.fg if env.dark else mix(env.bg, (0, 0, 0), 0.85)
    txt_c = (0, 0, 0) if sum(body) / 3 > 140 else env.bg
    pen = env.pen
    for j, (px, room, idx) in enumerate(pick):
        q = clamp((env.lt - 0.03 - j * 0.08) / 0.6)
        if q <= 0:
            continue
        Lf = min(room, room * (0.25 + 0.6 * env.r(idx, 2)) + 20 * u)
        L = lerp(-lh * 1.6, Lf, out_back(q, 1.4))
        amp = (2.5 + 8 * math.exp(-env.lt * 1.5)) * (1 if env.r(j, 3) < 0.5 else -1)
        ang = amp * math.sin(env.lt * (1.7 + j * 0.23) + j * 1.3) * DEG
        cs, sn = math.cos(ang), math.sin(ang)

        def T(x, y, px=px, cs=cs, sn=sn):
            return (px + x * cs - y * sn, x * sn + y * cs)

        top = L
        cy = top + lh / 2
        if top > 0:
            pen.line([T(0, 0), T(0, top)], env.sub, max(1, u), 0.8 * o)
        shape = []
        for i in range(33):
            t = i / 32 * TAU
            c_, s_ = math.cos(t), math.sin(t)
            shape.append(T(math.copysign(abs(c_) ** 0.8, c_) * lw0 / 2, math.copysign(abs(s_) ** 0.9, s_) * lh * 0.42 + cy))
        pen.poly(shape, body, 0.94 * o)
        for k in range(1, 8):
            yy = -lh * 0.42 + lh * 0.84 * k / 8
            sn2 = (abs(yy) / (lh * 0.42)) ** (1 / 0.9)
            f = math.sqrt(max(0, 1 - sn2 * sn2)) ** 0.8 * lw0 / 2 - 1.5 * u
            if f > 2 * u:
                pen.line([T(-f, cy + yy), T(f, cy + yy)], rib, max(1, 1.1 * u), 0.7 * o)
        for yy, hh_ in ((cy - lh * 0.5, lh * 0.1), (cy + lh * 0.4, lh * 0.1)):
            pen.poly([T(-lw0 * 0.27, yy), T(lw0 * 0.27, yy), T(lw0 * 0.27, yy + hh_), T(-lw0 * 0.27, yy + hh_)], cap, o)
        ch = _lyric_char(env, idx * 7 + 1)
        if ch:
            tx, ty = T(0, cy + lw0 * 0.02)
            pen.text(ch, tx, ty, FONT_SERIF, lw0 * 0.5, txt_c, o * clamp((q - 0.35) / 0.4), align="c")
        for k in range(-2, 3):
            pen.line([T(k * 2.4 * u, cy + lh * 0.5), T(k * 3.2 * u, cy + lh * 0.5 + lh * 0.24)], body, max(1, u), 0.85 * o)
