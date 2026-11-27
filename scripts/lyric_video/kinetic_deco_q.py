# -*- coding: utf-8 -*-
"""
kinetic_deco_q.py
背景（bg）・カメラ（cam）・画面効果（fx）の原理。意匠は decos/<群>/<原理>/<意匠>.json（kinetic_deco.py）。

  bg   env.pen と numpy で frame（背景の 1 枚）に重ねる。時刻 env.t（曲の秒）と、この背景の始まりからの秒 env.lt の関数。
  cam  画面全体の姿勢（dict）を返す。時刻はカットの始まりからの秒 env.lt。描くのは kinetic.KineticRenderer._foreground の最後のアフィン変換
  fx   完成した 1 枚（背景＋装飾＋字）を受け取り、効果をかけた画を返す。区間（direction の interludes）の中だけ。出入りの強さ env.strength

どれも履歴に依らない。公開されているアプリの部品を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。
"""

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from kinetic_deco import (FONT_MONO, bell, clamp, contrast, in_cubic, in_out_cubic, in_out_sine, lerp, lum, mix, noise1, out_back, out_cubic, out_expo,
                          register, wrap)
from kinetic_deco_p import cur_idx, word_times

DEG = math.pi / 180.0
TAU = math.tau


def _layer(env, mask_u8, color, alpha):
    """'L' の配列（画面と同じ大きさ）をマスクにして、色を重ねる"""
    if alpha <= 0.004:
        return
    m = Image.fromarray(mask_u8)
    if alpha < 0.999:
        m = m.point(lambda v: int(v * alpha))
    env.frame.paste(Image.new("RGB", env.frame.size, tuple(color)), (0, 0), m)


def _radial(W, H, cx, cy, stops, scale=2):
    """中心 (cx, cy) からの距離で決まる 0〜1 の濃さ（float32、半分の解像度を画面の大きさに引き伸ばす前の配列）。stops＝[(距離 px, 濃さ), …]（距離の昇順）"""
    hw, hh = W // scale, H // scale
    ys, xs = np.mgrid[0:hh, 0:hw].astype(np.float32)
    d = np.hypot(xs * scale + scale / 2 - cx, ys * scale + scale / 2 - cy)
    ds = [s[0] for s in stops]
    vs = [s[1] for s in stops]
    return np.interp(d, ds, vs).astype(np.float32)


def _up(arr, W, H):
    return np.asarray(Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR))


def _light_of(env):
    return env.fg if lum(env.fg) > lum(env.bg) else env.bg


def _night(env):
    return mix(env.bg, (0, 0, 0), 0.72 if env.dark else 0.9)


def _lamp(t, seed, rate=1.0):
    """切れかけの灯の明るさ 0〜1（24Hz 以下の時計。たいていは点いていて、ときどき途切れる）"""
    from kinetic_deco import hh
    st = int(math.floor(t * 24))
    run = st >> 2
    if hh("lamp", seed, run, 7) / 4294967296.0 < 0.1 * rate:
        return 0.15 if hh("lamp", seed, st, 8) / 4294967296.0 < 0.5 else 0.55
    return 0.88 + 0.12 * (hh("lamp", seed, st, 9) / 4294967296.0)


# ---------------------------------------------------------------------------
# 背景

@register("bg", "failing_lamp", {"rate": ("num", 0.3, 2.0, 1.0)})
def failing_lamp(env, P):
    W, H, u = env.W, env.H, min(env.W, env.H)
    lv = _lamp(env.t, env.seed, P.rate)
    fi = out_cubic(env.lt / 0.6)
    L = _light_of(env)
    dk = _night(env)
    cx = W * env.rr(0.35, 0.65, 1)
    cy = -u * 0.1
    R = math.hypot(W, H) * 0.9
    k = 0.16 if env.dark else 0.3
    a = _radial(W, H, cx, cy, [(0, 1.0), (R * 0.5, 0.25), (R, 0.0)])
    _layer(env, _up(a, W, H), L, k * lv * fi)
    v = _radial(W, H, W / 2, H / 2, [(0, 0), (u * 0.3, 0), (math.hypot(W, H) * 0.6, 1.0)])
    _layer(env, _up(v, W, H), dk, (0.75 - 0.25 * lv) * fi)
    tube = mix(env.bg, env.fg, 0.35 if env.dark else 0.15)
    env.pen.rect(cx - u * 0.12, u * 0.012, u * 0.24, max(2, u * 0.006), tube, (0.25 + 0.5 * lv) * fi)


@register("bg", "corridor", {"doors": ("bool", True)})
def corridor(env, P):
    W, H, u = env.W, env.H, min(env.W, env.H)
    t = env.lt
    fi = out_cubic(t / 0.6)
    vx = W * env.rr(0.44, 0.56, 1)
    vy = H * env.rr(0.44, 0.54, 2)
    spd = env.rr(0.25, 0.45, 3)
    bw, bh = W * 0.08, H * 0.1
    col = mix(env.bg, env.fg, 0.28 if env.dark else 0.22)
    lw = max(1.2, u * 0.0026)
    corners = [(0, 0), (W, 0), (W, H), (0, H)]
    back = [(vx - bw, vy - bh), (vx + bw, vy - bh), (vx + bw, vy + bh), (vx - bw, vy + bh)]
    lv = _lamp(env.t, env.seed + 1)
    g = _radial(W, H, vx, vy, [(0, 1.0), (max(bw, bh) * 3, 0.0)])
    _layer(env, _up(g, W, H), _light_of(env), (0.22 if env.dark else 0.3) * lv * fi)
    pen = env.pen
    a = fi
    for i in range(4):
        pen.line([corners[i], back[i]], col, lw, a)
    pen.line(back + [back[0]], col, lw, a)
    n = 7
    for k in range(n):
        f = wrap(k / n + t * spd * 0.12, 1)
        z = f ** 2.2
        x0, x1 = lerp(vx - bw, 0, z), lerp(vx + bw, W, z)
        y0, y1 = lerp(vy - bh, 0, z), lerp(vy + bh, H, z)
        pen.line([(x0, y0), (x1, y0)], col, lw, a)
        pen.line([(x0, y1), (x1, y1)], col, lw, a)
        if P.doors and k % 2 == 0:
            z2 = wrap(f + 0.05, 1) ** 2.2
            if z2 > z:
                for side in (0, 1):
                    xa = x1 if side else x0
                    xb = lerp(vx + bw, W, z2) if side else lerp(vx - bw, 0, z2)
                    ya = lerp(y0, y1, 0.25)
                    yb = lerp(lerp(vy - bh, 0, z2), lerp(vy + bh, H, z2), 0.25)
                    pen.line([(xa, y1), (xa, ya), (xb, yb), (xb, lerp(vy + bh, H, z2))], col, lw, a)
    v = _radial(W, H, vx, vy, [(0, 0), (u * 0.2, 0), (math.hypot(W, H) * 0.65, 1.0)])
    _layer(env, _up(v, W, H), _night(env), 0.55 * fi)


@register("bg", "mold", {"stains": ("num", 2, 6, 4), "strength": ("num", 0.05, 0.2, 0.1)})
def mold(env, P):
    W, H, u = env.W, env.H, min(env.W, env.H)
    t = env.lt
    k = P.strength
    if env.dark:
        stain = mix(env.bg, mix(env.fg, env.acc, 0.5), k)
        rim = mix(env.bg, env.fg, k * 1.6)
    else:
        stain = mix(env.bg, mix(env.sub, (0, 0, 0), 0.3), k * 1.4)
        rim = mix(env.bg, (0, 0, 0), k * 1.3)
    pen = env.pen
    for i in range(int(P.stains)):
        edge = env.h(i, 1) % 4
        f = env.r(i, 2)
        cx = f * W if edge == 0 else W if edge == 1 else f * W if edge == 2 else 0
        cy = 0 if edge == 0 else f * H if edge == 1 else H if edge == 2 else f * H
        R = u * env.rr(0.25, 0.5, i, 3) * (0.35 + 0.65 * out_cubic(t / env.rr(8, 14, i, 4))) * out_cubic(t / 0.8)
        m = 36
        pts = []
        for j in range(m):
            a = j / m * TAU
            r = R * (0.7 + 0.45 * noise1(j * 0.45, env.seed + i) + 0.04 * math.sin(t * 0.3 + j))
            pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
        pen.poly(pts, stain, 0.9)
        pen.line(pts + [pts[0]], rim, max(1, u * 0.003), 0.6)
        for j in range(14):
            a = env.r(i, j, 5) * TAU
            r = R * env.rr(1.02, 1.25, i, j, 6)
            pen.circle(cx + math.cos(a) * r, cy + math.sin(a) * r, u * env.rr(0.002, 0.008, i, j, 7), fill=stain, a=0.9)


@register("bg", "dead_trees", {"trees": ("num", 4, 9, 6), "fog": ("num", 0.05, 0.3, 0.15)})
def dead_trees(env, P):
    W, H, u = env.W, env.H, min(env.W, env.H)
    t = env.t
    fi = out_cubic(env.lt / 0.8)
    pen = env.pen
    layers = [(0.07, 0.75, 0.8), (0.13, 1.0, 1.15)]
    for l, (k, hk, sk) in enumerate(layers):
        col = mix(env.bg, env.fg, k * 0.9) if env.dark else mix(env.bg, (0, 0, 0), k * 1.6)
        n = int(P.trees) + l * 2
        for i in range(n):
            x = W * (i + 0.5 + env.rs(l, i, 1) * 0.35) / n
            h = H * env.rr(0.7, 1.05, l, i, 2) * hk
            sw = math.sin(t * 0.4 + i + l) * 0.012

            def seg(x0, y0, an, ln, d, ident):
                x1, y1 = x0 + math.cos(an) * ln, y0 + math.sin(an) * ln
                pen.line([(x0, y0), (x1, y1)], col, max(1, u * 0.02 * sk * 0.55 ** d), fi, cap=True)
                if d >= 4:
                    return
                for b in range(2):
                    seg(x1, y1, an + (1 if b else -1) * env.rr(0.25, 0.7, ident, b, 3) + sw * (d + 1), ln * env.rr(0.55, 0.78, ident, b, 4), d + 1, ident * 2 + b + 1)

            seg(x, H + 2, -math.pi / 2 + env.rs(l, i, 5) * 0.08, h * 0.42, 0, (l * 50 + i) * 64 + 1)
    hh_ = H // 2
    ys = (np.arange(hh_, dtype=np.float32) + 0.5) * 2
    ramp = np.clip((ys - H * 0.45) / (H * 0.55), 0, 1)[:, None] * np.ones((1, W // 2), np.float32)
    fogc = mix(env.bg, env.fg, 0.5) if env.dark else env.bg
    _layer(env, _up(ramp, W, H), fogc, P.fog * fi)


@register("bg", "scan_bars", {"bars": ("num", 1, 4, 2), "speed": ("num", 0.03, 0.2, 0.09), "strength": ("num", 0.02, 0.15, 0.06)})
def scan_bars(env, P):
    W, H = env.W, env.H
    k = P.strength
    for i in range(int(P.bars)):
        h = int(H * (0.12 + 0.12 * env.r(i, 1)))
        # 時刻は背景の始まりから。1本目は始まりで画面の上 0〜0.7H に置く（ゆっくり下へ流れるので、行の間は画に残る）
        base = (env.rr(0.3, 1.0, i, 3) if i == 0 else env.r(i, 3) * 1.5) * H
        y = int(wrap(env.lt * H * P.speed * (0.8 + 0.4 * env.r(i, 2)) + base, H * 1.5) - H * 0.3)
        ramp = np.zeros(h, np.float32)
        ys = np.arange(h, dtype=np.float32) / max(h - 1, 1)
        ramp = np.where(ys < 0.85, ys / 0.85, (1 - ys) / 0.15)
        strip = np.tile((ramp * 255 * k).astype(np.uint8)[:, None], (1, W))
        m = Image.fromarray(strip)
        env.frame.paste(Image.new("RGB", (W, h), env.fg), (0, y), m)
        env.pen.rect(0, y + h * 0.86, W, max(2, H * 0.0018), env.fg, k * 1.6)


# ---------------------------------------------------------------------------
# カメラ（画面全体）

def _km(env):
    return 0.875        # JIZURA の動きの強さ 0.7 × 1.25（上限 1.25）。この組み立てには動きの強さの項目が無いので固定する


def _words(env):
    return word_times(env.cut, env.dur, 6, getattr(env, "words_n", None))


@register("cam", "nervous", {})
def nervous(env, P):
    K, W, H = _km(env), env.W, env.H
    f = env.rr(0.9, 1.3, "f")
    jerk = env.rr(0.6, 1.0, "j")
    t, sd = env.lt, env.seed
    x = (noise1(t * f * 1.7, sd) * 0.6 + noise1(t * f * 5.3, sd + 1) * 0.4) * W * 0.009 * K
    y = (noise1(t * f * 1.4, sd + 2) * 0.6 + noise1(t * f * 4.7, sd + 3) * 0.4) * H * 0.011 * K + math.sin(t * 2.2) * H * 0.004 * K
    rot = noise1(t * f * 1.1, sd + 4) * 1.2 * K
    per = 1.6
    cyc = math.floor(t / per)
    since = t - cyc * per - env.r(cyc, 5) * per * 0.6
    if since > 0 and env.r(cyc, 6) < 0.65 * jerk:
        d = math.exp(-since * 9) * K
        x += env.rs(cyc, 7) * W * 0.025 * d
        y += env.rs(cyc, 8) * H * 0.03 * d
        rot += env.rs(cyc, 9) * 3 * d
    return {"x": x, "y": y, "rot": rot, "s": 1.03}


@register("cam", "dutch_snap", {})
def dutch_snap(env, P):
    K, H = _km(env), env.H
    at = env.rr(0.45, 0.65, "at")
    a = env.rr(3, 4.8, "a") * (1 if env.r("dir") < 0.5 else -1)
    d = env.dur
    u = clamp(env.lt / max(0.3, d))
    q = clamp((env.lt - d * at) / 0.1)
    e = out_back(q, 2.5)
    return {"s": 1 + 0.045 * K * in_out_sine(u) + 0.02 * K * e, "rot": a * min(1, K) * e, "y": -H * 0.006 * K * e}


@register("cam", "read_pan", {})
def read_pan(env, P):
    ts = _words(env)
    n = len(ts)
    K, W = _km(env), env.W
    A = W * env.rr(0.026, 0.036, "a") * K
    lt = env.lt
    if n < 2:
        return {"s": 1.03, "x": A * (1 - 2 * in_out_sine(lt / max(0.4, env.dur))) * 0.5}

    def pos(k):
        return A * (1 - 2 * k / (n - 1))

    k = max(0, cur_idx(ts, lt))
    e = out_back((lt - ts[k]) / 0.2, 1.8) if k > 0 else 1.0
    x = lerp(pos(k - 1), pos(k), e) if k > 0 else pos(0)
    tb = ts[n - 1] + 0.55
    rb = in_out_cubic((lt - tb) / 0.5)
    x *= 1 - rb
    whip = bell((lt - ts[k]) / 0.14) if k > 0 else 0.0
    return {"x": x, "s": 1.035, "skx": -math.copysign(1, A) * 2.5 * whip * K, "blur": 3 * whip * K}


@register("cam", "tilt_kick", {})
def tilt_kick(env, P):
    ts = _words(env)
    n = len(ts)
    K = min(1.0, _km(env))
    dr = 1 if env.r("dir") < 0.5 else -1
    A = env.rr(2.4, 3.4, "a") * K * dr

    def ang(k):
        return 0.0 if k >= n - 1 else (-A if k % 2 else A)

    k = max(0, cur_idx(ts, env.lt))
    d = env.lt - ts[k]
    frm = ang(k - 1) if k > 0 else 0.0
    to = ang(k)
    sp = math.exp(-d * 7) * math.cos(d * 17)
    r = to + (frm - to) * sp
    return {"rot": clamp(r, -5, 5), "s": 1.03 + 0.012 * abs(r) / 3}


@register("cam", "card_flip", {"vertical": ("bool", False)})
def card_flip(env, P):
    ts = _words(env)
    lt, K = env.lt, min(1.0, _km(env))
    d = 1 if env.r("dir") < 0.5 else -1
    q = clamp(lt / 0.42)
    th = 90 * (1 - out_back(q, 1.7))
    f = max(0.04, abs(math.cos(th * DEG)))
    for i in range(1, len(ts)):
        dd = lt - ts[i]
        if 0 < dd < 0.24:
            f *= 1 - 0.1 * K * bell(dd / 0.24)
    sk = 7 * math.sin(th * DEG) * d * K
    if P.vertical:
        return {"sy": f, "s": 1.01, "y": -env.H * 0.02 * math.sin(th * DEG), "cover": False, "fill": env.bg}
    return {"sx": f, "s": 1.01, "skx": sk * 0.4, "x": env.W * 0.02 * math.sin(th * DEG) * d, "cover": False, "fill": env.bg}


def _enter_len(env, what):
    """入りの間だけ動く版（enter_only）が使う、行の W6 の入りの長さ（秒）。入りの無い行では使えないので止める"""
    li = getattr(env, "enter_len", None)
    if li is None:
        raise ValueError(f"カメラ {env.name} は、行の W6 の入り（entrance）の長さに合わせて{what}ます。この行には W6 の入りがありません。入りを持つ行にだけ使ってください")
    return li


def _smooth_down(lt, t0, t1):
    """lt が t0 以前なら 1、t1 以後なら 0、間は滑らかに下がる"""
    if lt <= t0:
        return 1.0
    if lt >= t1:
        return 0.0
    x = (lt - t0) / (t1 - t0)
    return 1.0 - x * x * (3 - 2 * x)


@register("cam", "shear_kick", {"enter_only": ("bool", False), "settle_s": ("num", 0.05, 1.0, 0.30)})
def shear_kick(env, P):
    ts = _words(env)
    lt, K = env.lt, min(1.1, _km(env))
    g = 1.0
    if P.enter_only:
        # 蹴るのは入りの間に始まる語だけ。入りの終わりの settle_s 秒前から、入りの終わりの1コマ前までに、せん断・横のずれ・倍率の上乗せを 0 へ落とす
        li = _enter_len(env, "蹴りを止め")
        ts = [x for x in ts if x < li] or ts[:1]
        g = _smooth_down(lt, li - P.settle_s, li - 1.0 / 30)
    idx = max(0, cur_idx(ts, lt))
    since = lt - ts[idx]
    w = math.exp(-since * 8) * math.cos(since * 22)
    sg = 1 if idx % 2 else -1
    a = env.rr(5, 8, "a")
    return {"skx": a * K * w * sg * g, "x": env.W * 0.006 * K * w * sg * g, "s": 1 + 0.02 * g}


@register("cam", "jump_cut", {"enter_only": ("bool", False)})
def jump_cut(env, P):
    ts = _words(env)
    n = len(ts)
    lt, K = env.lt, min(1.0, _km(env))
    if P.enter_only:
        # 切るのは入りの間に始まる語だけ。入りの終わりの1コマ前に、寄りと横ずれを 1.0・0 へ切りで戻す（滑らかに戻さない）。以後は動かさない
        li = _enter_len(env, "切り替え")
        if lt >= li - 1.0 / 30:
            return {"s": 1.0, "x": 0.0, "y": 0.0}
        ts = [x for x in ts if x < li - 1.0 / 30]
        n = len(ts)
    k = max(0, cur_idx(ts, lt))
    if not P.enter_only and (lt > ts[-1] + 0.5 or n < 2):
        return {"s": 1.02}
    if n < 1:
        return {"s": 1.0, "x": 0.0, "y": 0.0}
    sd = env.seed + env.h("s0") % 100
    S = [1.0, 1.12, 1.05, 1.14, 1.08, 1.13][(k + (sd % 3)) % 6]
    sg = 1 if k % 2 else -1
    r1 = env.r(sd, k, 1)
    r2 = env.rs(sd, k, 2)
    return {"s": 1 + (S - 1) * K, "x": sg * (0.5 + 0.5 * r1) * env.W * 0.04 * K * (1 if k else 0), "y": r2 * env.H * 0.035 * K}


@register("cam", "rush_in", {"drift": ("num", 0.0, 0.05, 0.01)})
def rush_in(env, P):
    K = min(1.0, _km(env))
    q = clamp(env.lt / 0.34)
    z = env.rr(0.66, 0.76, "z")
    r0 = env.rr(-4, 4, "r")
    if q >= 1:
        return {"s": 1 + P.drift * clamp((env.lt - 0.34) / max(0.3, env.dur))}
    e = out_back(q, 1.9)
    s = lerp(1 - (1 - z) * K, 1, e)
    return {"s": s, "rot": r0 * (1 - out_cubic(q)) * K, "blur": 9 * K * (1 - out_cubic(q)), "cover": False, "fill": env.bg}


# ---------------------------------------------------------------------------
# 画面効果

def _event(env, period, dur_s, tag=0):
    """区間の中で period 秒ごとに起きる出来事。戻り値 (進み k=0〜1, 出来事の番号) か None。起きる位置は周期ごとに乱数で決める（履歴に依らない）"""
    t = env.lt
    cyc = int(math.floor(t / period))
    if cyc == 0:
        start = env.rr(0.45, max(0.46, min(1.4, period - dur_s - 0.05)), cyc, tag)       # 区間の最初の周期は、出入りの弱い所（頭の 0.35 秒）を避けて、前のほうで1回起こす
    else:
        start = cyc * period + env.rr(0.15, max(0.16, period - dur_s - 0.05), cyc, tag)
    if start <= t < start + dur_s:
        return (t - start) / dur_s, cyc
    return None


def _arr(frame):
    return np.asarray(frame, dtype=np.int16)


def _img(arr):
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


@register("fx", "subliminal", {"period": ("num", 1.6, 6.0, 2.4)})
def subliminal(env, P):
    ev = _event(env, P.period, 2 / 30.0, 1)
    if ev is None or env.strength < 0.5:
        return None
    k, cyc = ev
    if k > 0.55:
        return None
    W, H = env.frame.size
    z = 1.25 + 0.2 * env.r(cyc, 1)
    cx, cy = W * (0.5 + env.rs(cyc, 2) * 0.08), H * (0.5 + env.rs(cyc, 3) * 0.08)
    a = 1 / z
    zoomed = env.frame.transform((W, H), Image.AFFINE, (a, 0, cx - a * cx, 0, a, cy - a * cy), resample=Image.BILINEAR)
    arr = 255 - _arr(zoomed)                        # 反転
    tint = np.array(mix(env.acc, (255, 255, 255), 0.35), dtype=np.float32)
    arr = (arr.astype(np.float32) * tint / 255.0) * 0.75      # 差し色を掛けて、25% 暗くする
    return _img(arr)


@register("fx", "signal_loss", {"period": ("num", 2.0, 8.0, 3.2)})
def signal_loss(env, P):
    ev = _event(env, P.period, 9 / 30.0, 2)
    if ev is None or env.strength < 0.5:
        return None
    k, cyc = ev
    W, H = env.frame.size
    S = env.frame
    st = int(env.lt * 30) * 7 + cyc
    if k < 0.3:
        q = k / 0.3
        n = 10
        out = S.copy()
        for i in range(n):
            y = H * i // n
            h = int(math.ceil(H / n))
            if env.r(st, i, 1) < 0.5 * q:
                dx = int(env.rs(st, i, 2) * W * 0.12 * q)
                band = S.crop((0, y, W, y + h))
                out.paste(band, (dx, y))
                out.paste(band, (dx - W if dx > 0 else dx + W, y))
        return Image.blend(out, Image.new("RGB", (W, H), (0, 0, 0)), 0.5 * q)
    if k < 0.78:
        out = Image.new("RGB", (W, H), (0, 0, 0))
        fs = max(10, round(min(W, H) * 0.035))
        pen = ImageDraw.Draw(out, "RGBA")
        from kinetic_deco import Pen
        p = Pen(out, env.fonts)
        a1 = 0.85 if (int(env.lt * 30) % 4) < 3 else 0.3
        p.text("NO SIGNAL", W * 0.06, H * 0.08, FONT_MONO, fs, (255, 255, 255), a1)
        p.text(f"CH {3 + (cyc % 9):02d}", W * 0.06, H * 0.08 + fs * 1.5, FONT_MONO, fs, (255, 255, 255), 0.6)
        return out
    q = (k - 0.78) / 0.22
    oy = round((1 - q) * H * 0.5)
    out = Image.new("RGB", (W, H), (0, 0, 0))
    out.paste(S, (0, oy))
    out.paste(S, (0, oy - H))
    ImageDraw.Draw(out).rectangle([0, oy - max(3, int(H * 0.03)), W, oy], fill=(0, 0, 0))
    return out


@register("fx", "passing_shadow", {"period": ("num", 1.2, 6.0, 2.6)})
def passing_shadow(env, P):
    ev = _event(env, P.period, 5 / 30.0, 3)
    if ev is None or env.strength < 0.3:
        return None
    k, cyc = ev
    W, H = env.frame.size
    d = 1 if env.r(cyc, 1) < 0.5 else -1
    M = min(W, H)
    x = lerp(-W * 0.25, W * 1.25, k) if d > 0 else lerp(W * 1.25, -W * 0.25, k)
    w = M * env.rr(0.22, 0.32, cyc, 2)
    h = H * 1.1
    top = H * env.rr(0.05, 0.2, cyc, 3)
    dk = env.dark
    col = mix(env.fg, env.bg, 0.35) if dk else (0, 0, 0)
    out = env.frame.copy()
    pen = ImageDraw.Draw(out, "RGBA")

    def fig(g, a):
        c = (col[0], col[1], col[2], int(255 * a * env.strength))
        pen.ellipse([x - w * 0.3 * g, top + w * 0.35 - w * 0.38 * g, x + w * 0.3 * g, top + w * 0.35 + w * 0.38 * g], fill=c)
        # 肩から下へ広がる体（折れ線で近似）
        body = [(x - w * 0.5 * g, h), (x - w * 0.55 * g, top + w * 0.75), (x, top + w * (0.7 - 0.05 * g)), (x + w * 0.55 * g, top + w * 0.75), (x + w * 0.5 * g, h)]
        pen.polygon(body, fill=c)

    fig(1.12, 0.15 if dk else 0.3)
    fig(1.0, 0.3 if dk else 0.65)
    return out


@register("fx", "dust_scratches", {"period": ("num", 0.8, 4.0, 1.6)})
def dust_scratches(env, P):
    ev = _event(env, P.period, 8 / 30.0, 4)
    if ev is None:
        return None
    k, cyc = ev
    W, H = env.frame.size
    M = min(W, H)
    a = clamp(k / 0.08) * clamp((1 - k) / 0.3) * 0.7 * env.strength
    if a < 0.02:
        return None
    st = int(env.lt * 30) * 31 + cyc
    dk = env.dark
    LT, DK = (255, 253, 245), (24, 16, 8)
    out = env.frame.copy()
    pen = ImageDraw.Draw(out, "RGBA")
    lw = max(1, round(M * 0.0017))
    tint = LT if env.r(st, 1) < 0.5 else DK
    pen.rectangle([0, 0, W, H], fill=tint + (int(255 * 0.06 * a * env.r(st, 2)),))
    nS = 1 + env.h(cyc, 3) % 3
    for i in range(nS):
        if env.r(st, i, 4) < 0.18:
            continue
        x = W * (0.1 + 0.8 * env.r(cyc, i, 5)) + env.rs(st, i, 6) * M * 0.012
        y0 = -2 if env.r(cyc, i, 7) < 0.5 else H * 0.5 * env.r(st, i, 8)
        y1 = H + 2 if env.r(cyc, i, 9) < 0.5 else y0 + H * env.rr(0.3, 0.7, st, i, 10)
        xm = x + env.rs(st, i, 12) * M * 0.008
        xe = x + env.rs(cyc, i, 13) * M * 0.006
        c = (LT if dk else DK) + (int(255 * 0.55 * a),)
        pen.line([(x, y0), (xm, (y0 + y1) / 2), (xe, y1)], fill=c, width=max(1, round(lw * env.rr(0.7, 1.7, cyc, i, 11))))
    nD = 7 + env.h(st, 14) % 9
    for i in range(nD):
        x, y = env.r(st, i, 15) * W, env.r(st, i, 16) * H
        r = M * env.rr(0.0018, 0.007, st, i, 17)
        cc = LT if env.r(st, i, 18) < (0.7 if dk else 0.25) else DK
        al = int(255 * env.rr(0.45, 0.9, st, i, 19) * a)
        if env.r(st, i, 20) < 0.72:
            pen.ellipse([x - r, y - r * env.rr(0.45, 1, st, i, 21), x + r, y + r * env.rr(0.45, 1, st, i, 21)], fill=cc + (al,))
        else:
            L = M * env.rr(0.02, 0.06, st, i, 23)
            an = env.r(st, i, 24) * TAU
            pts = [(x, y), (x + math.cos(an) * L * 0.4 + env.rs(st, i, 25) * L * 0.4, y + math.sin(an) * L * 0.4),
                   (x + math.cos(an + 0.8) * L * 0.8, y + math.sin(an + 0.8) * L * 0.8), (x + math.cos(an + 0.3) * L, y + math.sin(an + 0.3) * L)]
            pen.line(pts, fill=cc + (al,), width=max(1, round(lw * 0.8)))
    return out
