# -*- coding: utf-8 -*-
"""
kinetic_scene_q.py
立体・紙の変形（scene 群の kind: surface）の原理 20 件。行を、面（立方体・円筒・蛇腹・旗・リボン・折り紙・ジッパー・幕…）や、
面に写った像（鏡像・遠近・魚眼・万華鏡・影）にして描く。字は面の行列（アフィン）で写し、面は多角形で描く。重い処理は 1 フレームの中の面・字の数に比例する。
SceneEnv（kinetic_scene.py）の text_aff で描く。公開されているアプリの部品を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。
"""

import math

import numpy as np
from PIL import Image, ImageDraw

import kinetic_deco as kd
from kinetic_deco import bell, clamp, in_cubic, in_out_cubic, in_out_sine, lerp, mix, noise1, out_back, out_cubic, out_expo, register
from kinetic_scene import DEG, TAU, aff, flow_units, rot_v

SQ = lambda s: [(-s, -s), (s, -s), (s, s), (-s, s)]


def _m6(m, x, y):
    return (m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5])


def _pts(m, pts):
    return [_m6(m, x, y) for x, y in pts]


def _pick(env, key, options):
    return options[env.h(key) % len(options)]


def _smooth(a, b, x):
    t = clamp((x - a) / (b - a)) if b != a else (1.0 if x >= b else 0.0)
    return t * t * (3 - 2 * t)


def _adv(env, ch, font=None):
    return env.em(ch, font)


def _outline(env, pts, col, lw, a=1.0):
    if len(pts) > 1:
        env.line(pts + [pts[0]], col, lw, a)


def _rows(env, max_per):
    """字の列の行（スペースは語の間の空き）。max_per を超えるとき語の切れ目で割る"""
    return [list(r) for r in env.brk(max_per).split("\n")]


# ---------------------------------------------------------------------------
# 1 立方体：直交投影の立方体。面は平行四辺形なので、字は 1 本の行列で面に写る。回りながら現れ、語の数だけ面を替える

def _cube_faces(cx, cy, h, th, ph):
    cp, sp = math.cos(ph), math.sin(ph)
    faces = []
    for f in range(4):
        a = f * math.pi / 2 + th
        ca, sa = math.cos(a), math.sin(a)
        faces.append({"f": f, "vis": ca * cp, "m": (ca, -sa * sp, 0.0, cp, cx + h * sa, cy + h * ca * sp), "nx": sa, "nz": ca})
    ct, s2 = math.cos(th), math.sin(th)
    faces.append({"f": 4, "vis": sp, "m": (ct, -s2 * sp, s2, ct * sp, cx, cy - h * cp), "nx": 0, "nz": 0, "top": True})
    return faces


@register("scene", "cube", {})
def cube(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    n = len([c for c in env.flat() if not c.isspace()])
    mode = "pair" if (n >= 4 and env.r("m1") < 0.45) else "single"
    if n >= 6 and env.dur > 2.6 and env.r("m2") < 0.35:
        mode = "turn"
    k = 2 if mode == "pair" else min(4, max(2, int(math.ceil(n / 5)))) if mode == "turn" else 1
    chunks = env.units(k, k) if k > 1 else [env.flat()]
    mode = "single" if len(chunks) < 2 else mode
    ph = env.rr(20, 30, "pitch") * DEG
    dr = 1 if env.r("dir") < 0.5 else -1
    h = min(W * (0.27 if mode == "pair" else 0.3), H * 0.285, u * 0.36)
    cx, cy = W / 2, H / 2 + h * math.sin(ph) * 0.55
    pc = env.plate_col([env.acc, env.ink] if env.r("face") < 0.33 else [env.ink, env.fg, env.acc])
    tc = env.on_col(pc)
    top_c = env.acc if (env.r("top") < 0.5 and kd.contrast(env.acc, pc) > 1.3) else env.shade(pc, 0.22)
    out = env.out()
    pop = out_back(lt / 0.4, 1.3) * (1 - 0.15 * in_cubic(env.p_out))
    spin_in = 1 - out_back(lt / 0.8, 1.1)
    sway = env.rr(3, 7, "sway")
    hold = math.sin(lt * 0.7) * sway * DEG * 0.875
    away = in_cubic(env.p_out) * 70 * DEG * dr
    kk = len(chunks)
    seg_t = []
    if mode == "turn":
        T = env.dur / kk
        seg_t = [j * T for j in range(kk)]
        acc = sum(in_out_cubic((lt - seg_t[j] + 0.25) / 0.5) for j in range(1, kk))
        th = (-(acc * math.pi / 2) - 20 * DEG - spin_in * 90 * DEG) * dr
    elif mode == "pair":
        th = dr * (-45 * DEG) + spin_in * 100 * DEG * dr
    else:
        th = dr * (-24 * DEG) + spin_in * 100 * DEG * dr
    th += hold + away
    hs = h * pop
    if hs < 1 or out <= 0:
        return
    faces = _cube_faces(cx, cy, hs, th, ph)
    # 接地の影（見えない底面を下へ）
    bm = list(faces[4]["m"])
    bm[5] = cy + hs * math.cos(ph) + hs * 0.14
    env.poly(_pts(bm, [(x * 1.04, y * 1.04) for x, y in SQ(hs)]), env.dark_c(), 0.35 * out)
    lw = max(1.2, u * 0.0022)
    if mode == "turn":
        face_of = lambda f: (f if dr > 0 else (4 - f) % 4) if (f if dr > 0 else (4 - f) % 4) < kk else -1
    elif mode == "pair":
        face_of = (lambda f: 0 if f == 0 else 1 if f == 1 else -1) if dr > 0 else (lambda f: 0 if f == 3 else 1 if f == 0 else -1)
    else:
        face_of = lambda f: 0 if f == 0 else -1
    for F in faces:
        if F["vis"] <= 0.004:
            continue
        light = 0.28 if F.get("top") else (-0.55 * F["nx"] * dr + 0.55 * F["nz"]) * 0.35
        col = top_c if F.get("top") else env.shade(pc, light)
        pts = _pts(F["m"], SQ(hs))
        env.poly(pts, col, out)
        _outline(env, pts, mix(col, env.dark_c(), 0.35), lw, out)
        if F["vis"] < 0.08:
            continue
        m = F["m"]
        lm = aff(m[0], m[1], m[2], m[3], m[4], m[5])
        if F.get("top"):
            env.text_aff(f"No.{int(env.cut.get('index', 1)):02d}", lm, h * 0.2, font=env.mono, color=env.on_col(top_c), alpha=out * 0.9, track=0.2)
            continue
        ci = face_of(F["f"])
        if ci >= 0 and ci < len(chunks):
            t = chunks[ci]
            g = len([c for c in t if not c.isspace()])
            if g > 5 and "\n" not in t:
                half = (g + 1) // 2
                t = t[:half] + "\n" + t[half:]
            size = min(env.fit_size(t, h * 1.64, h * 1.5, lead=1.12, track=0.02), h * 0.9) * (hs / h)
            env.text_aff(t, lm, size, color=tc, alpha=out, track=0.02, lead=1.12)
        elif mode == "single" and F["f"] == (1 if dr > 0 else 3):
            env.text_aff(env.flat()[:12], lm, h * 0.2, font=env.body, color=tc, alpha=0.75 * out * out_expo((lt - 0.3) / 0.4), track=0.08)


# ---------------------------------------------------------------------------
# 2 円筒：行が円筒の正面に巻かれ、字が円周に沿って縮んで回る。上下に同じ行の輪

@register("scene", "cylinder", {"glass": ("bool", True)})
def cylinder(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    rows_t = env.units(2, 2) if n > (7 if port else 9) else [t0]
    R = min(W * (0.38 if port else 0.3), H * 0.42)
    cx = W / 2
    ek = env.rr(0.13, 0.2, "tilt")
    span = 2.1
    size = H * 0.2
    for r in rows_t:
        a = sum(env.em(c) * 1.04 for c in r)
        size = min(size, span * R / max(1.0, a))
    size = min(size, u * (0.15 if len(rows_t) > 1 else 0.19))
    row_gap = size * 1.45
    nR = len(rows_t)
    out = env.out()
    dr = 1 if env.r("dir") < 0.5 else -1
    spin = -(1 - out_cubic(lt / 0.8)) * 1.7 * dr + math.sin(lt * 0.8) * 0.05 * 0.875 + in_cubic(env.p_out) * 1.9 * dr
    ss = max(12, size * 0.3)
    unit = list(env.flat() + _pick(env, "sep", [" ・ ", " / ", " — "]))
    n_sec = _pick(env, "rings", [2, 4, 4, 6])
    y_mid = H / 2
    block_h = nR * row_gap
    ring_y = []
    for i in range(n_sec):
        side = 1 if i % 2 else -1
        kk = i // 2
        ring_y.append({"y": y_mid + side * (block_h / 2 + ss * 0.9 + kk * ss * 1.6), "dir": (1 if i % 2 else -1) * dr, "k": kk})
    y_top = min([y_mid - block_h / 2] + [r["y"] - ss * 0.8 for r in ring_y]) - ek * R - size * 0.12
    y_bot = max([y_mid + block_h / 2] + [r["y"] + ss * 0.8 for r in ring_y]) - ek * R + size * 0.12
    ea = out_cubic(lt / 0.6) * out
    lw = max(1, u * 0.0016)

    def ell(y, a0, a1, N=40):
        return [(cx + R * math.sin(a0 + (a1 - a0) * i / N), y + ek * R * math.cos(a0 + (a1 - a0) * i / N)) for i in range(N + 1)]

    if P.glass and ea > 0:
        env.line(ell(y_top, -math.pi, math.pi, 60), env.sub, lw, 0.45 * ea)
        env.line(ell(y_bot, -math.pi / 2, math.pi / 2), env.sub, lw, 0.45 * ea)
        env.line([(cx - R, y_top), (cx - R, lerp(y_top, y_bot, ea))], env.sub, lw, 0.45 * ea)
        env.line([(cx + R, y_top), (cx + R, lerp(y_top, y_bot, ea))], env.sub, lw, 0.45 * ea)
    band_c = env.plate_col([env.acc, env.ink])
    on_band = env.r("band") < 0.45
    if on_band and ea > 0:
        yb0 = y_mid - block_h / 2 + size * 0.02 - ek * R
        yb1 = y_mid + block_h / 2 - size * 0.02 - ek * R
        # 横方向の明暗（左の暗さ→中ほどの明るさ→右の暗さ）を縦の細い帯で近似する
        NS = 28
        for i in range(NS):
            a0 = -math.pi / 2 + math.pi * i / NS
            a1 = -math.pi / 2 + math.pi * (i + 1) / NS
            f = (i + 0.5) / NS
            shade_k = lerp(-0.5, 0.0, min(1.0, f / 0.35)) if f < 0.35 else lerp(0.0, 0.12, (f - 0.35) / 0.2) if f < 0.55 else lerp(0.12, -0.55, (f - 0.55) / 0.45)
            col = env.shade(band_c, shade_k)
            top = ell(yb0, a0, a1, 3)
            bot = ell(yb1, a0, a1, 3)[::-1]
            env.poly(top + bot, col, ea)
    # 上下の輪：字が円周に沿って並び、裏側は薄い
    for rg in ring_y:
        a = out_cubic((lt - 0.05 - rg["k"] * 0.08) / 0.5) * out
        if a <= 0.01:
            continue
        cnt = min(60, max(len(unit), int(TAU * R / (ss * 1.05))))
        rot0 = lt * env.rr(0.25, 0.45, "speed") * rg["dir"] + rg["k"] * 0.7 + spin * 0.5
        for i in range(cnt):
            t = rot0 + i / cnt * TAU
            c, s = math.cos(t), math.sin(t)
            if abs(c) < 0.06:
                continue
            x = cx + R * s
            y = rg["y"] - ek * R + ek * R * c
            ch = unit[i % len(unit)]
            if ch == " ":
                continue
            aa = a * (0.45 + 0.55 * c if c > 0 else 0.12 + 0.1 * -c)
            env.text(ch, x, y, ss, sx=abs(c), rot=math.atan2(-ek * s, 1) / DEG * 0.8, color=env.sub, alpha=aa)
    # 正面の行
    for ri, row in enumerate(rows_t):
        y0 = y_mid + (ri - (nR - 1) / 2) * row_gap
        chars = list(row)
        ads = [env.em(ch) * size * 1.04 for ch in chars]
        tot = sum(ads)
        acc = -tot / 2
        for i, ch in enumerate(chars):
            a0 = acc + ads[i] / 2
            acc += ads[i]
            if ch == " ":
                continue
            t = a0 / R + spin + ((0.08 if ri % 2 else -0.08) * (1 - out_cubic(lt / 0.9)) if nR > 1 else 0)
            c, s = math.cos(t), math.sin(t)
            if c < 0.03:
                continue
            x = cx + R * s
            y = y0 - ek * R + ek * R * c
            M = aff(c, -ek * s, 0, 1, x, y)
            env.text_aff(ch, M, size, color=env.on_col(band_c) if on_band else env.fg, alpha=(0.35 + 0.65 * c ** 0.6) * out)


# ---------------------------------------------------------------------------
# 3 カードめくり：字を1枚ずつ載せたカードの列が、順にめくれる（縦軸で回転し、遠近で上下が縮む）

@register("scene", "flip_cards", {"table": ("bool", False)})
def flip_cards(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    rows_c = _rows(env, 4 if env.port else 7)
    cards = []
    for r, row in enumerate(rows_c):
        for j, ch in enumerate(row):
            if ch != " ":
                cards.append((ch, r, j, len(row)))
    n = len(cards)
    if not n:
        return
    rows_l = len(rows_c)
    per = max(len(r) for r in rows_c)
    asp, gap = 1.38, 0.16
    k = min(W * 0.86 / (per + (per - 1) * gap), H * 0.7 / (rows_l * asp + (rows_l - 1) * gap), u * 0.26)
    cw, chh = k, k * asp
    sx_, sy_ = k * (1 + gap), chh + k * gap
    out = env.out()
    face_c, face_t = env.light(), env.dark_c()
    back_c = next((c for c in ([env.acc, env.ink] if env.r("back") < 0.5 else [env.ink, env.acc]) + [env.sub, env.dark_c()]
                  if c is not None and kd.contrast(c, face_c) >= 1.6 and kd.contrast(c, env.bg) >= 1.25), mix(face_c, env.dark_c(), 0.6))
    back_l = mix(back_c, env.on_col(back_c), 0.35)
    fd = clamp(env.dur * 0.12, 0.22, 0.36)
    gap_t = clamp(env.dur * 0.34 / n, 0.04, 0.12)
    rank = list(range(n))
    if env.r("order") < 0.33:
        rank.sort(key=lambda i: env.r(i, 31))
    ord_ = [0] * n
    for q, gi in enumerate(rank):
        ord_[gi] = q
    lw = max(1, k * 0.012)
    rr = k * 0.08
    for i, (ch, r, j, cnt) in enumerate(cards):
        x = W / 2 + (j - (cnt - 1) / 2) * sx_
        y = H / 2 + (r - (rows_l - 1) / 2) * sy_
        ti = 0.12 + ord_[i] * gap_t
        p = in_out_cubic((lt - ti) / fd)
        po = clamp(env.p_out * 1.5 - ord_[i] / max(1, n) * 0.5)
        if po > 0:
            p = min(p, 1 - in_out_cubic(po))
        appear = out_cubic((lt - ord_[i] * 0.02) / 0.25) * (1 - in_cubic(clamp((env.p_out - 0.55) / 0.45)))
        ang = p * math.pi
        c, sn = math.cos(ang), math.sin(ang)
        w = cw * max(0.02, abs(c))
        sc2 = 1 + 0.1 * sn
        hL = chh * sc2 * (1 + 0.1 * sn * (1 if c > 0 else -1))
        hR = chh * sc2 * (1 - 0.1 * sn * (1 if c > 0 else -1))
        ws = w * sc2
        pts = [(x - ws / 2, y - hL / 2), (x + ws / 2, y - hR / 2), (x + ws / 2, y + hR / 2), (x - ws / 2, y + hL / 2)]
        up = p >= 0.5
        env.poly([(a + k * 0.05 * (1 + sn * 1.5), b + k * 0.07 * (1 + sn * 1.5)) for a, b in pts], env.dark_c(), 0.25 * appear)
        if up:
            env.poly(pts, face_c, appear)
            _outline(env, pts, mix(face_c, face_t, 0.25), lw, appear)
        else:
            env.poly(pts, back_c, appear)
            ins = k * 0.09
            iw = max(0.0, ws - ins * 2 * abs(c))
            if iw > 2:
                ih = chh * sc2 - ins * 2
                env.rrect(x - iw / 2, y - ih / 2, iw, ih, rr * 0.6, outline=back_l, ow=lw, a=appear)
                d = min(iw, ih) * 0.28
                env.poly([(x, y - d * 1.2), (x + d * abs(c) * 0.9, y), (x, y + d * 1.2), (x - d * abs(c) * 0.9, y)], back_l, appear)
        if not up:
            continue
        hs = (hL + hR) / 2 / chh
        M = aff(abs(c) * sc2, 0, 0, sc2 * hs, x, y)
        env.text_aff(ch, M, k * 0.6, color=face_t, alpha=appear)
        if abs(c) > 0.3:
            is_ = k * 0.15
            env.text_aff(ch, M @ aff(1, 0, 0, 1, -cw * 0.34, -chh * 0.36), is_, color=env.acc, alpha=appear)


# ---------------------------------------------------------------------------
# 4 パタパタ：字ごとの板が、別の字をめくりながら本物の字で止まる（スプリットフラップ）

@register("scene", "flip_board", {"header": ("bool", True)})
def flip_board(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    M_ = u
    chs = [c for c in env.flat() if c != "　"]
    n = len(chs)
    if not n:
        return
    per_max = 5 if env.port else 12
    nrows = int(math.ceil(n / per_max))
    per = int(math.ceil(n / nrows))
    cells = []
    for i, c in enumerate(chs):
        r, j = i // per, i % per
        cnt = min(per, n - r * per)
        cells.append({"ch": c, "i": i, "r": r, "j": j, "cnt": cnt})
    k = min(W * 0.88 / (per * 1.08), H * 0.8 / (nrows * 1.32 * 1.08), M_ * 0.24)
    w, h = k, k * 1.32
    gsz = k * 0.78
    panel = env.plate_col([env.ink, env.fg] if env.r("style") < 0.66 else [env.fg, env.ink])
    flap = mix(panel, env.bg, 0.08)
    gc = env.on_col(panel)
    pool = [c for c in chs if c != " "] + list("あいうえおかきくけこさしすせそたちつてと")
    fd, t0 = 0.065, 0.06
    nflip = _pick(env, "flips", [3, 4, 5])
    out = env.out()
    lw = max(1.5, k * 0.018)
    x0 = y0 = 1e9
    x1 = -1e9
    for c in cells:
        cx = W / 2 + (c["j"] - (c["cnt"] - 1) / 2) * k * 1.08
        cy = H / 2 + (c["r"] - (nrows - 1) / 2) * h * 1.08
        c["x"], c["y"] = cx, cy
        x0, x1, y0 = min(x0, cx - w / 2), max(x1, cx + w / 2), min(y0, cy - h / 2)
        q = out_cubic((lt - c["i"] * 0.02) / 0.18) * out
        if q <= 0:
            continue
        wx, wy = cx - w / 2, cy - h / 2
        env.rrect(wx, wy, w, h, k * 0.07, fill=panel, a=q)
        F = nflip + c["i"] % 3 + int(c["i"] * 0.7)
        settle = t0 + F * fd
        space = c["ch"] == " "

        def ch_at(m):
            return "" if m <= 0 else c["ch"] if m >= F else pool[env.h(c["i"], m) % len(pool)]

        def half(ch, top, sy_):
            if not ch or ch == " " or sy_ <= 0.01:
                return
            clip = (wx, wy, wx + w, cy) if top else (wx, cy, wx + w, wy + h)
            env.text_aff(ch, aff(1, 0, 0, sy_, cx, cy), gsz, color=gc, alpha=q, clip_box=clip)

        uu = (lt - t0) / fd
        if lt >= settle:
            if not space:
                env.text(c["ch"], cx, cy, gsz, color=gc, alpha=q)
        elif uu > 0:
            m = int(math.floor(uu))
            f = uu - m
            A, B = ch_at(m), ch_at(m + 1)
            half(B, True, 1.0)
            half(A, False, 1.0)
            sy = round(abs(math.cos(f * math.pi)) * 6) / 6
            if f < 0.5:
                env.fill_rect(wx, cy - h / 2 * sy, w, h / 2 * sy, flap, q)
                half(A, True, sy)
                env.fill_rect(wx, cy - h / 2 * sy, w, h / 2 * sy, env.bg, q * f * 0.5)
            else:
                env.fill_rect(wx, cy, w, h / 2 * sy, flap, q)
                half(B, False, sy)
                env.fill_rect(wx, cy, w, h / 2 * sy, env.bg, q * (1 - f) * 0.5)
        env.fill_rect(wx, cy - lw / 2, w, lw, env.bg, q)
        env.fill_rect(wx - lw * 0.6, cy - h * 0.07, lw * 1.2, h * 0.14, mix(panel, env.bg, 0.5), q)
        env.fill_rect(wx + w - lw * 0.6, cy - h * 0.07, lw * 1.2, h * 0.14, mix(panel, env.bg, 0.5), q)
    if P.header:
        fs = clamp(k * 0.2, 12, 30)
        a = out_cubic((lt - 0.2) / 0.4) * out
        env.text(f"LINE {int(env.cut.get('index', 1)):02d}", x0, y0 - fs * 1.4, fs, font=env.mono, align="l", track=0.2, color=env.sub, alpha=a)
        env.text(f"{int(env.cut['start'] // 60):02d}:{env.cut['start'] % 60:04.1f}", x1, y0 - fs * 1.4, fs, font=env.mono, align="r", track=0.2, color=env.acc, alpha=a)


# ---------------------------------------------------------------------------
# 5 蛇腹：折り目のある帯に字が載り、折れの角度が揺れて、遠近で上下が交互に縮む

@register("scene", "accordion", {})
def accordion(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    n = len([c for c in env.flat() if not c.isspace()])
    if not n:
        return
    port = env.port
    vert = port and n <= 10 and env.r("orient") < 0.7
    out = env.out()
    fold = env.rr(26, 38, "fold")
    breathe = env.rr(3, 7, "breathe")
    start = 1 if env.r("start") < 0.5 else -1
    opn = out_back((lt - 0.02) / 0.7, 1.25)
    alpha = fold + (1 - opn) * (86 - fold) + math.sin(lt * 2.1) * breathe * 0.875 * clamp(lt / 0.8) + in_cubic(env.p_out) * (88 - fold)
    alpha = clamp(alpha, 2, 88.5) * DEG
    ca, sa = math.cos(alpha), math.sin(alpha)
    rows_a = _rows(env, 10 if vert else 5 if port else 9)
    rows = len(rows_a)
    per = max(len(r) for r in rows_a)
    cA = math.cos(fold * DEG)
    Pw = min((H * 0.82 if vert else W * 0.86) / (per * cA + 0.5), (W * 0.5 if vert else H * 0.62 / rows) / 1.25, u * 0.3)
    Ph = Pw * 1.2
    pc = env.plate_col([env.acc, env.ink] if env.h("plate") % 3 == 2 else [env.fg, env.ink] if env.h("plate") % 3 == 1 else [env.ink, env.fg])
    tc = env.on_col(pc)
    lit, dim = env.shade(pc, 0.1), env.shade(pc, -0.32)
    cov_c = env.plate_col([env.acc, env.ink, env.fg])
    cov_c = env.shade(pc, -0.45) if cov_c == pc else cov_c
    covers = env.r("covers") < 0.7
    kap = 0.13
    lw = max(1, u * 0.0016)
    for r in range(rows):
        row = rows_a[r]
        cnt = len(row)
        pw = Pw * ca
        tot = cnt * pw
        cy = (W if vert else H) / 2 + (r - (rows - 1) / 2) * Ph * 1.3
        c0 = (H if vert else W) / 2 - tot / 2

        def edge_h(j):
            return Ph * (1 + kap * sa * (-1 if (j + (0 if start > 0 else 1)) % 2 else 1))

        def P2(a, b):
            return (b, a) if vert else (a, b)

        sh = [P2(c0 + j * pw + Ph * 0.06, cy + edge_h(j) / 2 + Ph * 0.07) for j in range(cnt + 1)]
        sh += [P2(c0 + j * pw + Ph * 0.06, cy + edge_h(j) / 2 + Ph * 0.02) for j in range(cnt, -1, -1)]
        env.poly(sh, env.dark_c(), 0.3 * out)
        for j in range(cnt):
            a0, a1 = c0 + j * pw, c0 + j * pw + pw
            h0, h1 = edge_h(j), edge_h(j + 1)
            q = clamp((lt - j * 0.03) / 0.2) * out
            if q <= 0:
                continue
            col = dim if h1 > h0 else lit
            pts = [P2(a0, cy - h0 / 2), P2(a1, cy - h1 / 2), P2(a1, cy + h1 / 2), P2(a0, cy + h0 / 2)]
            env.poly(pts, col, q)
            env.line([P2(a0, cy - h0 / 2), P2(a0, cy + h0 / 2)], mix(col, env.dark_c(), 0.4), lw, q)
            ch = row[j]
            if ch == " ":
                continue
            mid = P2((a0 + a1) / 2, cy)
            hs = (h0 + h1) / 2 / Ph
            M = aff(hs, 0, 0, ca, mid[0], mid[1]) if vert else aff(ca, 0, 0, hs, mid[0], mid[1])
            env.text_aff(ch, M, min(Pw * 0.66, Ph * 0.62), color=tc, alpha=q)
        if covers:
            cq = out_cubic(lt / 0.3) * out
            cw2, chh = Ph * 0.09, Ph * 1.16
            for a, hh in ((c0 - cw2, edge_h(0)), (c0 + tot, edge_h(cnt))):
                pts = [P2(a, cy - chh / 2 * hh / Ph), P2(a + cw2, cy - chh / 2 * hh / Ph), P2(a + cw2, cy + chh / 2 * hh / Ph), P2(a, cy + chh / 2 * hh / Ph)]
                env.poly(pts, cov_c, cq)


# ---------------------------------------------------------------------------
# 6 はためく旗：竿に付いた布が風で波打ち、字は布の傾きと伸縮に合わせて写る

@register("scene", "flag", {})
def flag(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    side = 1 if env.r("side") < 0.66 else -1
    mode = "unfurl" if env.r("mode") < 0.66 else "raise"
    swallow = env.r("tail") >= 0.66
    trim = _pick(env, "trim", ["none", "bands", "edge"])
    wind = env.rr(0.7, 1.15, "wind")
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    text = env.brk(5 if port else 5 if n <= 5 else max(4, int(math.ceil(n / 2))))
    Wf = W * (0.78 if port else 0.62)
    Hf = min(H * (0.34 if port else 0.52), Wf * 0.64)
    pole_x = W / 2 - Wf / 2 - W * 0.03 if side > 0 else W / 2 + Wf / 2 + W * 0.03
    out = env.out()
    unf = out_cubic((lt - 0.05) / 0.75) if mode == "unfurl" else 1.0
    raise_ = out_cubic(lt / 0.8) if mode == "raise" else 1.0
    lower = in_cubic(env.p_out) if mode == "raise" else 0.0
    furl = in_cubic(env.p_out) if mode == "unfurl" else 0.0
    y0 = H / 2 - Hf / 2 - H * 0.03 + (1 - raise_) * H * 0.55 + lower * H * 0.6
    ext = max(0.001, unf * (1 - furl))
    A = Hf * 0.1 * wind * (0.5 + 0.7 * 0.7) * (1 + (1 - unf) * 1.2)
    D = Wf * 1.3
    w_, om = 2.1, 3.2 * wind
    tb = lt

    def zf(x):
        return A * max(x, 0) ** 0.85 * math.sin(TAU * w_ * x * 0.5 - om * tb) + A * 0.35 * x * math.sin(TAU * 1.3 * x - om * 0.7 * tb + 1.3)

    N = 30
    cloth_c = env.plate_col([env.ink, env.acc] if env.h("cloth") % 3 == 1 else [env.acc, env.ink])
    tc = env.on_col(cloth_c)
    trim_c = (env.on_col(cloth_c) if cloth_c == env.acc else env.acc) if kd.contrast(env.fg, cloth_c) > 1.5 else env.acc
    S = []
    x_acc = 0.0
    for i in range(N + 1):
        uu = i / N * ext
        z = zf(uu)
        dz = (zf(uu + 0.01) - zf(uu - 0.01)) / 0.02 / Wf
        if i > 0:
            x_acc += (Wf * ext / N) / math.sqrt(1 + dz * dz)
        hs = 1 + z / D
        droop = uu * uu * Hf * 0.05 - z * 0.12
        x = pole_x + side * x_acc
        S.append({"u": uu, "x": x, "top": y0 + droop - (hs - 1) * Hf / 2, "bot": y0 + droop + Hf * hs - (hs - 1) * Hf / 2, "sl": dz, "hs": hs})
    pa = out_cubic(lt / 0.3) * ((1 - in_cubic(clamp((env.p_out - 0.5) / 0.5))) if mode == "raise" else out)
    pw = max(3, u * 0.011)
    ptop = H / 2 - Hf / 2 - H * 0.03 - Hf * 0.3
    env.fill_rect(pole_x - pw / 2, ptop, pw, H * 1.2, env.sub, pa)
    env.circle(pole_x, ptop, pw * 1.5, fill=env.acc, a=pa)
    if unf * out <= 0.001 or y0 > H * 1.2:
        return

    def at(uu):
        f = clamp(uu / ext) * N
        i = min(N - 1, int(math.floor(f)))
        t = f - i
        a, b = S[i], S[i + 1]
        return {k: lerp(a[k], b[k], t) for k in ("x", "top", "bot", "sl", "hs")}

    sil = [(q["x"], q["top"]) for q in S]
    if swallow:
        q = at(ext * 0.86)
        sil.append((q["x"], (q["top"] + q["bot"]) / 2))
    sil += [(S[i]["x"], S[i]["bot"]) for i in range(N, -1, -1)]
    env.poly(sil, cloth_c, out)

    def band(v0, v1, c, a):
        pts = [(q["x"], lerp(q["top"], q["bot"], v0)) for q in S] + [(S[i]["x"], lerp(S[i]["top"], S[i]["bot"], v1)) for i in range(N, -1, -1)]
        env.poly(pts, c, a)

    if trim == "bands":
        band(0.08, 0.15, trim_c, out)
        band(0.85, 0.92, trim_c, out)
    if trim == "edge":
        a, b = S[0], S[min(N, 3)]
        env.poly([(a["x"] - side * 2, a["top"] - 4), (b["x"], b["top"] - 4), (b["x"], b["bot"] + 4), (a["x"] - side * 2, a["bot"] + 4)], trim_c, out)
    for i in range(N):
        a, b = S[i], S[i + 1]
        v = clamp(-(a["sl"] + b["sl"]) / 2 * side * 0.9, -0.4, 0.2)
        if abs(v) < 0.02:
            continue
        env.poly([(a["x"], a["top"]), (b["x"], b["top"]), (b["x"], b["bot"]), (a["x"], a["bot"])], env.dark_c() if v < 0 else env.light(), abs(v) * 0.8 * out)
    env.circle(pole_x + side * pw * 0.2, S[0]["top"] + Hf * 0.04, pw * 0.9, outline=env.sub, w=max(1, pw * 0.3), a=out)
    env.circle(pole_x + side * pw * 0.2, S[0]["bot"] - Hf * 0.04, pw * 0.9, outline=env.sub, w=max(1, pw * 0.3), a=out)
    size = min(env.fit_size(text, Wf * (0.66 if swallow else 0.78), Hf * (0.58 if trim == "bands" else 0.68), track=0.04, lead=1.15), Hf * 0.42)
    lines = text.split("\n")
    u_c = (0.46 if swallow else 0.52) + (0.03 if trim == "edge" else 0)
    for li, ln in enumerate(lines):
        chars = list(ln)
        ads = [env.em(c, track=0.04) * size for c in chars]
        tot = sum(ads)
        gx = -tot / 2
        gy = (li - (len(lines) - 1) / 2) * size * 1.15
        for ci, ch in enumerate(chars):
            cxl = gx + ads[ci] / 2
            gx += ads[ci]
            if ch == " ":
                continue
            uu = u_c + side * cxl / Wf
            if uu > ext or uu < 0:
                continue
            q = at(uu)
            v = 0.5 + gy / Hf
            y = lerp(q["top"], q["bot"], v)
            cs = 1 / math.sqrt(1 + q["sl"] ** 2)
            a1, a2 = at(min(ext, uu + 0.01)), at(max(0.0, uu - 0.01))
            slope = ((a1["top"] + a1["bot"]) - (a2["top"] + a2["bot"])) / 2 / (abs(a1["x"] - a2["x"]) + 1e-3)
            env.text_aff(ch, aff(cs, slope * cs * side, 0, q["hs"], q["x"], y), size, color=tc, alpha=out)


# ---------------------------------------------------------------------------
# 7 リボン：波打つ帯に字が載り、両端は捻れて裏を見せる

@register("scene", "ribbon", {})
def ribbon(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    rows_t = env.units(3 if (n > 12 and port) else 2, 2) if n > (6 if port else 10) else [t0]
    nR = len(rows_t)
    out = env.out()
    pc = env.plate_col([env.ink, env.acc] if env.r("col") >= 0.66 else [env.acc, env.ink])
    back = env.shade(pc, -0.42)
    tc = env.on_col(pc)
    amp_k, freq, ph0 = env.rr(0.05, 0.1, "amp"), env.rr(0.55, 0.9, "freq"), env.rr(0, 6, "ph")
    reveal_left = env.r("reveal") < 0.5
    tilt = env.rr(-6, 6, "tilt")
    x0, x1 = W * 0.09, W * 0.91
    L = x1 - x0
    size = u * 0.16
    for r in rows_t:
        a = sum(env.em(c) * 1.05 for c in r)
        size = min(size, L * 0.58 / max(1.0, a))
    size = min(size, H * 0.62 / (nR * 2.3))
    bw = size * 0.72
    for ri, row in enumerate(rows_t):
        cy = H / 2 + (ri - (nR - 1) / 2) * size * 2.35
        A = H * amp_k * (0.55 if nR > 1 else 1.0) * (1 + 0.12 * math.sin(lt * 1.1 + ri))
        ph = ph0 + ri * 2.1 + lt * 0.9 * 0.7 * 0.6
        tl = math.tan(tilt * DEG) * (-1 if ri % 2 else 1)

        def path(x):
            return (x, cy + A * math.sin(TAU * freq * (x - x0) / L + ph) + (x - W / 2) * tl)

        NS = 90
        pts = [path(x0 + L * i / NS) for i in range(NS + 1)]
        acc = [0.0]
        for i in range(1, NS + 1):
            acc.append(acc[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
        TL = acc[NS]

        def at_s(s):
            s = clamp(s, 0, TL)
            lo, hi = 0, NS
            while hi - lo > 1:
                m = (lo + hi) >> 1
                if acc[m] <= s:
                    lo = m
                else:
                    hi = m
            f = (s - acc[lo]) / max(1e-6, acc[hi] - acc[lo])
            return (lerp(pts[lo][0], pts[hi][0], f), lerp(pts[lo][1], pts[hi][1], f)), math.atan2(pts[hi][1] - pts[lo][1], pts[hi][0] - pts[lo][0])

        def tau(f):
            d = abs(f - 0.5)
            return 1.0 if d < 0.33 else math.cos(math.pi * (d - 0.33) / 0.17)

        e = in_out_cubic((lt - ri * 0.12) / 0.75) * (1 - in_cubic(env.p_out))

        def vis(f):
            return f <= e if reveal_left else abs(f - 0.5) <= e / 2

        NB = 64
        seg = []
        for i in range(NB + 1):
            f = i / NB
            p, ang = at_s(f * TL)
            t = tau(f)
            nx, ny = -math.sin(ang), math.cos(ang)
            seg.append({"f": f, "t": t, "a": (p[0] + nx * bw * t, p[1] + ny * bw * t), "b": (p[0] - nx * bw * t, p[1] - ny * bw * t), "p": p, "ang": ang})
        sh = size * 0.1
        vs = [q for q in seg if vis(q["f"])]
        if len(vs) > 1:
            env.poly([(q["a"][0] + sh, q["a"][1] + sh * 1.4) for q in vs] + [(q["b"][0] + sh, q["b"][1] + sh * 1.4) for q in vs[::-1]], env.dark_c(), 0.22)
        for i in range(NB):
            A0, B0 = seg[i], seg[i + 1]
            if not vis(A0["f"]) or not vis(B0["f"]):
                continue
            t = (A0["t"] + B0["t"]) / 2
            env.poly([A0["a"], B0["a"], B0["b"], A0["b"]], pc if t >= 0 else back, 1.0)
            if abs(t) <= 0.97:
                env.poly([A0["a"], B0["a"], B0["b"], A0["b"]], env.dark_c(), (1 - abs(t)) * 0.4)
        # 字：帯の中心線に沿って置き、帯の幅（捻れ）に合わせて縦を縮める
        chars = list(row)
        ads = [env.em(c) * size * 1.05 for c in chars]
        tot = sum(ads)
        s0 = (TL - tot) / 2
        acc_ = 0.0
        for i, ch in enumerate(chars):
            mid = s0 + acc_ + ads[i] / 2
            acc_ += ads[i]
            if ch == " ":
                continue
            f = mid / TL
            if not vis(f) or abs(f - 0.5) > 0.33:
                continue
            p, ang = at_s(mid)
            t = tau(f)
            if t < 0.3:
                continue
            env.text(ch, p[0], p[1], size, rot=ang / DEG, sy=t, color=tc, alpha=out)


# ---------------------------------------------------------------------------
# 8 折り紙：四角い紙の四隅を中央へ折った面（または扉）が、順に開いて字を見せる

@register("scene", "origami", {})
def origami(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    out = env.out()
    n = len([c for c in env.flat() if not c.isspace()])
    gate = (not port) and n > 6 and env.r("mode") < 0.6 or ((not port) and env.r("mode2") < 0.33)
    paper0 = env.light()
    back = next((c for c in ([env.acc, env.ink] if env.r("col") < 0.66 else [env.ink, env.acc]) if c is not None and kd.contrast(c, paper0) >= 1.5 and kd.contrast(c, env.bg) >= 1.3), env.dark_c())
    paper = mix(paper0, back, 0.05)
    tc = env.dark_c() if kd.contrast(env.dark_c(), paper) > 3 else env.on_col(paper)
    crease = mix(paper, env.dark_c(), 0.22)
    cx, cy = W / 2, H / 2
    fl, st = 0.36, 0.13
    out_f = clamp(env.p_out * 1.3)
    order = env.h("order") % 4

    def flap_ang(k):
        tin0, tout0 = 0.1 + k * st, k * 0.12
        p = in_out_cubic((lt - tin0) / fl) * 166
        if out_f > 0:
            p = min(p, 166 * (1 - in_out_cubic((out_f - tout0 * 0.8) / 0.6)))
        return p * DEG

    shrink = 1 - in_cubic(clamp((env.p_out - 0.75) / 0.25))
    text0 = env.flat()
    if gate:
        text = env.brk(9)
        size = min(env.fit_size(text, W * 0.66, H * 0.4, track=0.04, lead=1.12), u * 0.2)
        mw, mh = env.measure(text, size, None, 0.04, 1.12)
        sw, sh = min(W * 0.86, mw + size * 1.6) * shrink, min(H * 0.72, mh + size * 1.4) * shrink
        if sw < 2:
            return
        x0, y0 = cx - sw / 2, cy - sh / 2
        env.fill_rect(x0 + u * 0.012, y0 + u * 0.018, sw, sh, env.dark_c(), 0.3 * out)
        env.fill_rect(x0, y0, sw, sh, paper, out)
        env.line([(x0 + sw / 4, y0), (x0 + sw / 4, y0 + sh)], crease, 1, 0.8 * out)
        env.line([(x0 + sw * 3 / 4, y0), (x0 + sw * 3 / 4, y0 + sh)], crease, 1, 0.8 * out)

        def draw_gate(under):
            for k in range(2):
                ph = flap_ang(k)
                c = math.cos(ph)
                if (c < 0) != under:
                    continue
                hx = x0 + sw * 3 / 4 if k else x0 + sw / 4
                d = -1 if k else 1
                ex = hx + d * sw / 4 * c
                skew = math.sin(ph) * sh * 0.05
                pts = [(hx, y0), (ex, y0 - skew), (ex, y0 + sh + skew), (hx, y0 + sh)]
                col = env.shade(back, -0.25 * (1 - c)) if c > 0 else env.shade(paper, (-0.09 if k else 0.03) * -c - 0.35 * (1 + c))
                env.poly(pts, col, out)
                if c > 0:
                    env.line([(ex, y0 - skew), (ex, y0 + sh + skew)], env.shade(back, 0.25), 1.5, out)
                else:
                    env.line([(hx, y0), (hx, y0 + sh)], crease, 1, out)

        draw_gate(True)
        env.text(text, cx, cy, size * shrink, track=0.04, lead=1.12, color=tc, alpha=out)
        draw_gate(False)
        return
    S = min(W * 0.84, H * 0.84, u * 0.95) * shrink
    if S < 2:
        return
    R = S / 2
    C = [(cx, cy - R), (cx + R, cy), (cx, cy + R), (cx - R, cy)]
    M = [((C[i][0] + C[(i + 1) % 4][0]) / 2, (C[i][1] + C[(i + 1) % 4][1]) / 2) for i in range(4)]
    env.poly([(x + u * 0.012, y + u * 0.018) for x, y in C], env.dark_c(), 0.3 * out)
    env.poly(C, paper, out)
    for i in range(4):
        env.line([M[i], M[(i + 1) % 4]], crease, 1, 0.8 * out)
    env.line([C[0], C[2]], crease, 1, 0.35 * out)
    env.line([C[1], C[3]], crease, 1, 0.35 * out)
    text = text0 if n <= 4 else env.brk(int(math.ceil(n / 2)) if n <= 9 else int(math.ceil(n / 3)))
    inner = R * 0.94
    size = min(env.fit_size(text, inner * 0.84, inner * 0.84, track=0.02, lead=1.08), u * 0.2)

    def draw_flaps(under):
        for q in range(4):
            k = (q + order) % 4
            ph = flap_ang(q)
            c = math.cos(ph)
            if (c < 0) != under:
                continue
            a, b = M[(k + 3) % 4], M[k]
            hm = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
            apex = (hm[0] + (cx - hm[0]) * c, hm[1] + (cy - hm[1]) * c)
            lk = (0.04, -0.1, -0.05, 0.02)[k]
            col = env.shade(back, -0.3 * (1 - c)) if c > 0 else env.shade(paper, lk * -c - 0.32 * (1 + c))
            env.poly([a, b, apex], col, out)
            if c > -0.95:
                env.line([a, apex, b], env.shade(back, 0.2) if c > 0 else crease, 1, out)
            else:
                env.line([a, b], crease, 1, out)

    draw_flaps(True)
    env.text(text, cx, cy, size * shrink, track=0.02, lead=1.08, color=tc, alpha=out)
    draw_flaps(False)


# ---------------------------------------------------------------------------
# 9 ジッパー：布の2枚が、ジッパーで開いて字が見える（縦組みの行は縦のジッパー）

@register("scene", "zipper", {})
def zipper(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    vert = port and n <= 10 and not any("a" <= c.lower() <= "z" for c in t0)
    out = env.out()
    Lw, Lh = (H, W) if vert else (W, H)

    def S(a, b):
        return (b, a) if vert else (a, b)

    x0, x1 = Lw * 0.05, Lw * 0.95
    text = "\n".join(t0) if False else (t0 if vert else env.brk(5 if port else 9))
    size = min(env.fit_size(text, Lh * 0.44 if vert else Lw * 0.66, Lw * 0.64 if vert else Lh * 0.36, track=0.05, lead=1.1, vertical=vert), u * 0.2)
    mw, mh = env.measure(text, size, None, 0.05, 1.1, vert)
    G = (mw if vert else mh) / 2 + size * 0.55
    t_in = clamp(env.dur * 0.3, 0.45, 1)
    t_out = 0.5
    cin = out_cubic(lt / 0.28)
    cout = in_cubic((lt - (env.dur - 0.22)) / 0.22)
    sp = in_out_cubic((lt - 0.22) / t_in) * (1 - in_out_cubic((lt - (env.dur - t_out - 0.22)) / t_out))
    dr = 1 if env.r("dir") < 0.5 else -1
    xs = lerp(x0, x1, sp) if dr > 0 else lerp(x1, x0, sp)
    a, b = (x0, xs) if dr > 0 else (xs, x1)

    def gap(x):
        if x <= a or x >= b or b - a < 1:
            return 0.0
        return G * math.sin(math.pi * (x - a) / (b - a)) ** 0.75 * (1 + 0.02 * math.sin(lt * 2))

    cy = Lh / 2
    cloth = env.plate_col([env.acc, env.ink] if env.h("cloth") % 3 == 1 else [env.ink, env.acc])
    tape = env.shade(cloth, -0.25)
    tooth_c = mix(env.sub, env.light(), 0.4)
    env.text(text, W / 2, H / 2, size, track=0.05, lead=1.1, color=env.fg, vertical=vert, alpha=out)
    N = 90
    pts = [(lerp(-Lw * 0.02, Lw * 1.02, i / N), gap(lerp(-Lw * 0.02, Lw * 1.02, i / N))) for i in range(N + 1)]
    tw, pitch = u * 0.022, u * 0.02
    off = (1 - cin + cout) * Lh * 0.62
    if off > Lh * 0.6:
        return
    stitch = env.r("stitch") < 0.8
    for s2 in (-1, 1):
        poly = [S(-Lw * 0.05, cy + s2 * (Lh * 0.6 + off))] + [S(x, cy + s2 * (g + off)) for x, g in pts] + [S(Lw * 1.05, cy + s2 * (Lh * 0.6 + off))]
        env.poly(poly, cloth, 1.0)
        env.line([S(x, cy + s2 * (g + tw * 0.5 + off)) for x, g in pts], tape, tw, 1.0)
        if stitch:
            st = [S(x, cy + s2 * (g + tw * 1.6 + off)) for x, g in pts]
            dash = u * 0.022
            acc = 0.0
            seg = [st[0]]
            for i in range(1, len(st)):
                seg.append(st[i])
                acc += math.hypot(st[i][0] - st[i - 1][0], st[i][1] - st[i - 1][1])
                if acc > dash:
                    env.line(seg, env.shade(cloth, 0.25), max(1, u * 0.0022), 0.8 * out)
                    seg = [st[i]]
                    acc = -dash * 0.8
    if off < 1:
        x = x0
        while x <= x1:
            g = gap(x)
            k = round((x - x0) / pitch)
            up = -1 if k % 2 else 1
            d = (gap(x + 1) - gap(x - 1)) / 2
            ang = 0.0 if g < 0.5 else math.atan(up * d)
            tl_, th_ = tw * 0.7, pitch * 0.34
            yc = cy + up * tl_ * 0.28 if g < 0.5 else cy + up * (g + tw * 0.15)
            ca, sa = math.cos(ang), math.sin(ang)
            q = [S(x + p_ * ca - r_ * sa, yc + p_ * sa + r_ * ca) for p_, r_ in ((-th_, -tl_ / 2), (th_, -tl_ / 2), (th_, tl_ / 2), (-th_, tl_ / 2))]
            env.poly(q, tooth_c, out)
            x += pitch
    if off >= 1:
        return
    sxp, syp = xs, cy
    bw, bh = u * 0.05, u * 0.035
    env.poly([S(sxp - bw * 0.6 * dr, syp - bh), S(sxp + bw * 0.5 * dr, syp - bh * 0.7), S(sxp + bw * 0.5 * dr, syp + bh * 0.7), S(sxp - bw * 0.6 * dr, syp + bh)], tooth_c, out)
    tab_l = u * 0.075
    swv = math.sin(lt * 3) * 0.15
    tx, ty = sxp + dr * bw * 0.1, syp + bh * 0.4
    tp = [S(tx + p_ * math.cos(swv) - r_ * math.sin(swv), ty + p_ * math.sin(swv) + r_ * math.cos(swv)) for p_, r_ in ((-bw * 0.28, 0), (bw * 0.28, 0), (bw * 0.34, tab_l), (-bw * 0.34, tab_l))]
    env.poly(tp, mix(tooth_c, env.dark_c(), 0.15), out)
    hole = S(tx - math.sin(swv) * tab_l * 0.75, ty + math.cos(swv) * tab_l * 0.75)
    env.circle(hole[0], hole[1], bw * 0.12, fill=cloth, a=out)


# ---------------------------------------------------------------------------
# 10 幕：字の前を、緞帳が左右・上下・上へ開いて字を見せる

@register("scene", "curtain", {"variant": ("choice", ["side", "shutter", "rise"], "side")})
def curtain(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    drape = env.r("drape") < 0.7
    pleats = env.r("pleats") < 0.75
    var = P.variant
    mt = env.brk(10)
    size = min(env.fit_size(mt, W * (0.7 if (drape and var == "side") else 0.8), H * (0.34 if var == "shutter" else 0.44), track=0.05, lead=1.15), H * 0.2)
    t0 = 0.02
    T = clamp(env.dur * 0.16, 0.22, 0.48)
    env.text(mt, W / 2, H / 2, size, track=0.05, lead=1.15, color=env.fg, alpha=env.out())
    opn = in_out_cubic((lt - t0) / T) * (1 - in_out_cubic(env.p_out))
    dark = env.dark
    col_k = _pick(env, "col", ["velvet", "velvet", "accent", "ink"])
    panel = mix(env.bg, env.acc, 0.38 if dark else 0.6) if col_k == "velvet" else env.plate_col([env.acc, env.ink] if col_k == "accent" else [env.ink, env.acc])
    shade_c, lite = mix(panel, env.bg, 0.22), mix(panel, env.on_col(panel), 0.12)
    lw = max(1, u * 0.002)

    def pleat(x0, x1, y0, y1, k):
        if not pleats:
            return
        w = x1 - x0
        if w < 4:
            return
        for i in range(1, 7):
            x = x0 + w * i / 7
            env.fill_rect(x - lw * 1.5, y0, lw * 3, y1 - y0, shade_c if i % 2 else lite, 0.55 * k)

    if var == "side":
        rest = W * 0.075 if drape else -W * 0.02
        xl, xr = lerp(W / 2, rest, opn), lerp(W / 2, W - rest, opn)
        bulge = math.sin(math.pi * clamp(opn)) * W * 0.02
        env.poly([(-5, -5), (xl, -5), (xl + bulge, H * 0.5), (xl, H + 5), (-5, H + 5)], panel, 1.0)
        env.poly([(W + 5, -5), (xr, -5), (xr - bulge, H * 0.5), (xr, H + 5), (W + 5, H + 5)], panel, 1.0)
        pleat(0, xl, 0, H, 1)
        pleat(xr, W, 0, H, 1)
        if drape and opn > 0.5:
            q = clamp((opn - 0.5) * 2)
            tc_ = env.fg if env.acc == panel else env.acc
            env.fill_rect(xl - W * 0.012, H * 0.62, W * 0.012 + 2, H * 0.018, tc_, q)
            env.fill_rect(xr - 2, H * 0.62, W * 0.012 + 2, H * 0.018, tc_, q)
    elif var == "shutter":
        rest = H * 0.12 if drape else -H * 0.02
        yt, yb = lerp(H / 2, rest, opn), lerp(H / 2, H - rest, opn)
        env.fill_rect(-5, -5, W + 10, yt + 5, panel, 1.0)
        env.fill_rect(-5, yb, W + 10, H - yb + 5, panel, 1.0)
        if drape and opn > 0.9:
            fs = clamp(H * 0.018, 11, 22)
            env.text(f"{int(env.cut.get('index', 1)):02d} ／ {int(env.cut['start'] // 60):02d}:{env.cut['start'] % 60:04.1f}", W * 0.05, yt / 2, fs, font=env.mono,
                     align="l", track=0.3, color=env.on_col(panel), alpha=clamp((opn - 0.9) * 10))
    else:
        rest = H * 0.1 if drape else -H * 0.05
        yb = lerp(H + 5, rest, opn)
        m = 9
        sw = W / m
        dip = min(H * 0.035, max(0, yb) * 0.5)
        pts = [(-5, -5), (W + 5, -5), (W + 5, yb)]
        for i in range(m, -1, -1):
            pts.append((i * sw, yb))
            if i > 0:
                pts.append((i * sw - sw / 2, yb + dip))
        env.poly(pts, panel, 1.0)
        pleat(0, W, 0, max(0, yb), 1)


# ---------------------------------------------------------------------------
# 11 魚眼レンズ：レンズが行の上を渡り、通る所の字だけが膨らんで差し色になる

@register("scene", "fisheye", {"glass": ("choice", ["lens", "grid", "none"], "lens"), "mode": ("choice", ["sweep", "pingpong"], "sweep")})
def fisheye(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    nr = int(math.ceil(n / 6)) if port else 2
    rows_t = env.units(nr, nr) if n > (6 if port else 10) else [t0]
    nR = len(rows_t)
    A = env.rr(0.7, 1.1, "amp")
    s0 = u * 0.16
    for r in rows_t:
        a = sum(env.em(c) for c in r)
        s0 = min(s0, W * 0.84 / (a + A * 1.6))
    s0 = min(s0, H * 0.6 / (nR * (1.4 + A * 0.5)))
    sig = s0 * 1.25
    out = env.out()
    T = clamp((lt - 0.2) / max(0.4, env.dur - 0.5))
    lens_in = out_cubic((lt - 0.1) / 0.4) * (1 - in_cubic(env.p_out))
    lens_pos = None
    accc = env.acc_on()
    for ri, row in enumerate(rows_t):
        chars = list(row)
        base = [env.em(c) * s0 for c in chars]
        tot0 = sum(base)
        cy = H / 2 + (ri - (nR - 1) / 2) * s0 * (1.35 + A * 0.55)
        xL = W / 2 - tot0 / 2
        if P.mode == "sweep":
            f = T * nR - ri
            lx = None if (f < 0 or f > 1) else xL - sig + (tot0 + sig * 2) * in_out_sine(f)
        else:
            lx = xL + tot0 * (0.5 - 0.5 * math.cos(lt * 1.6 + ri * 1.3))
        acc = 0.0
        sc0 = []
        for w in base:
            x = xL + acc + w / 2
            acc += w
            sc0.append(1.0 if lx is None else 1 + A * lens_in * math.exp(-((x - lx) / sig) ** 2))
        widths = [w * k for w, k in zip(base, sc0)]
        tot = sum(widths)
        x = W / 2 - tot / 2
        if lx is not None:
            best = max(range(len(base)), key=lambda i: sc0[i])
            acc2 = sum(widths[:best])
            bw = sc0[best]
            lens_pos = (x + acc2 + widths[best] / 2, cy, s0 * (0.5 + 0.5 * bw) * 0.95)
        for i, ch in enumerate(chars):
            w = widths[i]
            gx = x + w / 2
            x += w
            if ch == " ":
                continue
            k = sc0[i]
            env.text(ch, gx, cy, s0 * k, color=accc if k > 1.35 else env.fg, alpha=out)
        if P.glass == "grid" and lx is not None:
            g = s0 * 0.5
            lw = max(1, u * 0.0012)

            def warp(px, py):
                dx, dy = px - lx, py - cy
                rr_ = math.hypot(dx, dy)
                f_ = 1 + 0.9 * A * lens_in * math.exp(-(rr_ / (sig * 1.4)) ** 2)
                return (lx + dx * f_, cy + dy * f_)

            for k in range(-3, 4):
                env.line([warp(lx + q * g * 0.5, cy + k * g) for q in range(-12, 13)], env.sub, lw, 0.35 * out * lens_in)
            for k in range(-6, 7):
                env.line([warp(lx + k * g, cy + q * g * 0.5) for q in range(-6, 7)], env.sub, lw, 0.35 * out * lens_in)
    if P.glass == "lens" and lens_pos and lens_in > 0.01:
        x, y, r0 = lens_pos
        R = max(r0 * 1.25, s0 * 1.05)
        lw = max(2, u * 0.005)
        env.circle(x, y, R, fill=env.light(), a=0.06 * lens_in)
        env.circle(x, y, R, outline=env.sub, w=lw, a=lens_in)
        env.pen.arc(x, y, R * 0.8, 200, 250, env.light(), lw * 0.8, 0.7 * lens_in)
        a = 50 * DEG
        env.line([(x + math.cos(a) * R, y + math.sin(a) * R), (x + math.cos(a) * R * 1.75, y + math.sin(a) * R * 1.75)], env.sub, lw * 2.6, lens_in)


# ---------------------------------------------------------------------------
# 12 奥行き：床に置いた行の奥へ、同じ行が遠近で縮みながら続いていく

@register("scene", "perspective", {"mode": ("choice", ["floor", "side"], "floor")})
def perspective(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    text = env.brk(6 if port else 12)
    side = P.mode == "side"
    vx = 1 if env.r("vx") < 0.5 else -1
    copies = _pick(env, "copies", [4, 5, 6])
    speed = env.rr(0.25, 0.45, "speed")
    guides = env.r("guides") < 0.7
    size = min(env.fit_size(text, W * (0.7 if side else 0.84), H * 0.22, track=0.03, lead=1.1), u * 0.18)
    mw, mh = env.measure(text, size, None, 0.03, 1.1)
    x0 = W / 2 - vx * W * 0.12 if side else W / 2
    y0 = H * 0.74 - mh / 2 + size * 0.5
    V = (W / 2 + vx * W * 0.36, H * 0.12) if side else (W / 2, H * 0.1)
    out = env.out()
    K = copies
    ph = (lt * speed) % 1
    D = math.hypot(x0 - V[0], y0 - V[1]) * (abs(y0 - V[1]) / max(1.0, math.hypot(x0 - V[0], y0 - V[1])))
    sy0 = 1.0 if side else 0.8
    X = 2 * D / (mh * sy0 * 1.35)
    r = clamp((X - 1) / (X + 1), 0.45, 0.8)

    def at(z):
        k = r ** z
        return k, V[0] + (x0 - V[0]) * k, V[1] + (y0 - V[1]) * k

    if guides:
        e = out_cubic(lt / 0.8) * out
        if e > 0:
            hw = mw / 2 + size * 0.3
            yb = y0 + mh / 2 + size * 0.12
            for q in ((x0 - hw, yb), (x0 + hw, yb)):
                env.pen.poly_partial([q, V], e, env.sub, 1.2, 0.4)
            env.circle(V[0], V[1], u * 0.005, fill=env.acc, a=e)
    ca = out_cubic((lt - 0.05) / 0.4) * out
    for j in range(K, 0, -1):
        z = j + ph
        k, x, y = at(z)
        a = ca * clamp((z - 1) / 0.6) * clamp((K + 1 - z) / 1.2) * (0.8 - 0.45 * (z / (K + 1)))
        if a <= 0.01:
            continue
        sk = -vx * 14 * (1 - k) if side else 0.0
        env.text(text, x, y, size * k, sy=1.0 if side else 0.8, skew=sk, track=0.03, lead=1.1, color=env.sub, alpha=a)
    env.text(text, x0, y0, size, track=0.03, lead=1.1, color=env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 13 奥行き重ね：行の輪郭が、消失点へ向かって小さく重なって続く

@register("scene", "depth_stack", {"style": ("choice", ["outline", "dim", "lines"], "outline")})
def depth_stack(env, P):
    W, H, lt, M_ = env.W, env.H, env.lt, min(env.W, env.H)
    mt = env.brk(9)
    size = min(env.fit_size(mt, W * 0.66, H * 0.3, track=0.03, lead=1.1), H * 0.2)
    ang = (_pick(env, "ang", [-150, -120, -60, -30, 30, 60, 120, 150, -90, 90]) + env.rs("angj") * 12) * DEG
    dx, dy = math.cos(ang), math.sin(ang)
    cx, cy = W / 2 - dx * M_ * 0.05, H / 2 - dy * M_ * 0.05
    N = _pick(env, "copies", [5, 6, 7, 8])
    dist = env.rr(0.42, 0.62, "dist")
    vx, vy = cx + dx * M_ * dist, cy + dy * M_ * dist
    if env.r("sway") < 0.7:
        vx += math.sin(lt * 0.7) * M_ * 0.05
        vy += math.cos(lt * 0.55) * M_ * 0.035
    depth = out_cubic(lt / 0.7) * env.out()
    mw, mh = env.measure(mt, size, None, 0.03, 1.1)
    out = env.out()
    if P.style == "lines" and depth > 0.01:
        sN = 1 / (1 + N * 0.26 * depth)
        for ox, oy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            x0, y0 = cx + ox * mw / 2, cy + oy * mh / 2
            x1 = lerp(cx, vx, 1 - sN) + ox * mw / 2 * sN
            y1 = lerp(cy, vy, 1 - sN) + oy * mh / 2 * sN
            env.line([(x0, y0), (x1, y1)], env.sub, max(1, M_ * 0.0013), 0.5 * out)
    if depth > 0.001:
        for k in range(N, 0, -1):
            s1 = 1 / (1 + k * 0.26 * depth)
            x, y = lerp(cx, vx, 1 - s1), lerp(cy, vy, 1 - s1)
            f = k / N
            if P.style == "dim":
                env.text(mt, x, y, size * s1, track=0.03, lead=1.1, color=mix(env.bg, env.sub, 0.55 - 0.4 * f), alpha=out)
            else:
                env.text(mt, x, y, size * s1, track=0.03, lead=1.1, color=env.acc if k == 1 else env.sub, alpha=(0.85 - 0.6 * f) * out, outline=max(1, size * s1 * 0.014))
    env.text(mt, cx, cy, size, track=0.03, lead=1.1, color=env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 14 壁面パース：部屋の隅の2枚の壁に、行が遠近で写る（片方の壁に大きく、もう片方に小さく）

@register("scene", "wall", {})
def wall(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    side = 1 if env.r("side") < 0.5 else -1
    out = env.out()
    f = max(W, H) * 1.05
    D = f
    yaw_base, orbit = env.rr(36, 46, "yaw"), env.rr(8, 14, "orbit")
    a0 = out_cubic(lt / 0.9)
    yaw = (yaw_base + (1 - a0) * orbit * 2.2 + math.sin(lt * 0.35) * orbit * 0.15 + in_cubic(env.p_out) * orbit * 1.5) * DEG
    dL = (side * math.sin(yaw), math.cos(yaw))
    dO = (-side * math.cos(yaw), math.sin(yaw))
    ccx = W / 2 - side * W * (0.3 if port else 0.22)
    ccy = H * (0.5 + env.rr(-0.06, 0.06, "eye"))

    def Pj(X, Y, Z):
        return (ccx + f * X / Z, ccy + f * Y / Z)

    Ht, Hb = H * (0.26 if port else 0.4), H * (0.2 if port else 0.34)
    LL, LO = D * (1.5 if port else 1.15), D * 1.2

    def at3(d, s, Y):
        return (d[0] * s, Y, D + d[1] * s)

    def face(d, L, y0, y1):
        return [Pj(*at3(d, 0, y0)), Pj(*at3(d, L, y0)), Pj(*at3(d, L, y1)), Pj(*at3(d, 0, y1))]

    wa = out_cubic(lt / 0.5) * out
    plate_tone = env.r("tone") < 0.5
    plate = env.plate_col([env.ink, env.fg]) if plate_tone else mix(env.bg, env.fg, 0.1 if env.dark else 0.07)
    lit_w, dim_w = env.shade(plate, 0.06), env.shade(plate, -0.3)
    tc = env.on_col(plate) if plate_tone else env.fg
    env.fill_rect(0, ccy, W, H - ccy, mix(env.bg, env.dark_c(), 0.35), 0.5 * wa)
    env.line([(0, ccy), (W, ccy)], env.sub, 1, 0.25 * wa)
    env.poly(face(dO, LO * wa, -Ht, Hb), dim_w, out)
    env.poly(face(dL, LL * wa, -Ht, Hb), lit_w, out)
    lw = max(1, u * 0.0016)
    env.line([Pj(0, -Ht, D), Pj(0, Hb, D)], mix(lit_w, env.dark_c(), 0.3), lw * 1.5, out)
    if env.r("stripe") < 0.7:
        for d, L in ((dL, LL), (dO, LO)):
            env.poly(face(d, L * wa, Hb * 0.55, Hb * 0.72), env.acc, 0.9 * out)

    def glyph_m(d, s, Y, flip):
        p0 = Pj(*at3(d, s, Y))
        p1 = Pj(*at3(d, s + (-1 if flip else 1), Y))
        p2 = Pj(*at3(d, s, Y + 1))
        return aff(p1[0] - p0[0], p1[1] - p0[1], p2[0] - p0[0], p2[1] - p0[1], p0[0], p0[1])

    def pos_on(d, L, uu, tot, m0):
        return m0 + uu if d[0] >= 0 else m0 + tot - uu

    oc = env.flat()
    rows_o = 3 if port else 4
    fso = Ht * 0.12
    chars = list(oc + "　・　" + oc + "　・　" + oc)[:40]
    ads = [env.em(c, env.body) * fso * 1.1 for c in chars]
    tot, cnt = 0.0, 0
    for a in ads:
        if tot + a > LO * 0.86:
            break
        tot += a
        cnt += 1
    for r in range(rows_o):
        Y = -Ht * 0.72 + r * fso * 1.9
        uu = 0.0
        for i in range(cnt):
            ch, a = chars[i], ads[i]
            mid = uu + a / 2
            uu += a
            if ch in " 　":
                continue
            env.text_aff(ch, glyph_m(dO, pos_on(dO, LO, mid, tot, LO * 0.07), Y, dO[0] < 0), fso, font=env.body, color=mix(dim_w, env.on_col(dim_w), 0.55),
                         alpha=wa * clamp((lt - 0.2 - r * 0.08) / 0.3))
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    lines = env.units(int(math.ceil(n / 5)) if port else 2, 1) if n > (5 if port else 8) else [t0]
    nl = len(lines)
    g = (Ht + Hb * 0.5) * 0.62 / (nl * 1.15)
    for l in lines:
        a = sum(env.em(c) * 1.04 for c in l)
        g = min(g, LL * 0.86 / max(1.0, a))
    for li, l in enumerate(lines):
        Y = -Ht * 0.25 + (li - (nl - 1) / 2) * g * 1.15
        chars = list(l)
        ads = [env.em(c) * g * 1.04 for c in chars]
        tot = sum(ads)
        uu = 0.0
        for i, ch in enumerate(chars):
            a = ads[i]
            mid = uu + a / 2
            uu += a
            if ch == " ":
                continue
            sp = pos_on(dL, LL, mid, tot, LL * 0.07)
            if sp > LL * wa:
                continue
            env.text_aff(ch, glyph_m(dL, sp, Y, dL[0] < 0), g, color=tc, alpha=out)


# ---------------------------------------------------------------------------
# 15 スライス積層：行を細い横帯に割り、帯ごとにずらし・傾けて積む（ブラインド・積み・波）

@register("scene", "slice_stack", {"mode": ("choice", ["blinds", "stack", "wave"], "blinds")})
def slice_stack(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    text = env.brk(5 if port else 8)
    blinds = P.mode == "blinds"
    size = min(env.fit_size(text, W * (0.74 if blinds else 0.78), H * (0.46 if blinds else 0.42), track=0.02, lead=1.02), u * 0.3)
    mw, mh = env.measure(text, size, None, 0.02, 1.02)
    Sn = _pick(env, "slices", [6, 7, 8, 9]) if blinds else _pick(env, "slices2", [6, 7, 8])
    out = env.out()
    tbx, tby = W / 2, H / 2
    if blinds:
        pad_x, pad_y = size * 0.45, size * 0.3
        bh = mh + pad_y * 2
        hs = bh / Sn
        gp = hs * 0.08
        x0, w = tbx - mw / 2 - pad_x, mw + pad_x * 2
        y_top = tby - bh / 2
        pc = env.plate_col([env.acc, env.ink] if env.r("plate") < 0.5 else [env.ink, env.acc])
        tc = env.on_col(pc)
        back_c = env.shade(pc, -0.45)
        ra = out_cubic(lt / 0.3) * out
        env.fill_rect(x0 - size * 0.08, y_top - hs * 0.55, w + size * 0.16, hs * 0.3, env.shade(pc, -0.2), ra)
        for cxr in (x0 + w * 0.2, x0 + w * 0.8):
            env.line([(cxr, y_top - hs * 0.3), (cxr, y_top + bh * ra)], env.sub, max(1, u * 0.0015), 0.6 * ra)
        for i in range(Sn):
            f = i / (Sn - 1) if Sn > 1 else 0.0
            ph = (1 - out_back((lt - 0.05 - f * 0.25) / 0.45, 1.3)) * 90
            ph += math.sin(lt * 2.4 - i * 0.7) * 16 * 0.875 * clamp((lt - 0.6) / 0.4)
            ph -= in_cubic(env.p_out * 1.3 - f * 0.3) * 90
            c = math.cos(ph * DEG)
            slot_y = y_top + i * hs
            yc = slot_y + hs / 2
            hv = (hs - gp) * abs(c)
            if hv < 0.6:
                continue
            face = c > 0
            env.fill_rect(x0, yc - hv / 2, w, hv, env.shade(pc, -0.35 * (1 - c)) if face else back_c, out)
            env.line([(x0, yc + hv / 2), (x0 + w, yc + hv / 2)], env.dark_c(), max(1, hs * 0.04), 0.35 * out)
            if not face or c < 0.08:
                continue
            ycs = tby - bh / 2 + i * hs + hs / 2        # 帯の元の（縮める前の）中心
            # 帯の内側だけに、字を帯の中心のまわりで縦に c 倍して写す
            env.text_aff(text, aff(1, 0, 0, c, tbx, yc + (tby - ycs) * c), size, color=tc, alpha=out, track=0.02, lead=1.02,
                         clip_box=(x0, yc - hv / 2, x0 + w, yc + hv / 2))
        return
    hs = (mh + size * 0.1) / Sn
    gp = hs * env.rr(0.3, 0.55, "gap")
    tot_h = Sn * hs + (Sn - 1) * gp
    y0 = H / 2 - tot_h / 2
    side_c = env.acc if env.r("side") < 0.66 else mix(env.fg, env.bg, 0.55)
    dep = min(gp * 0.9, size * 0.08)
    amp = size * env.rr(0.08, 0.16, "amp") * (0.5 + 0.7 * 0.7)
    dr = 1 if env.r("dir") < 0.5 else -1
    for i in range(Sn):
        f = i / (Sn - 1) if Sn > 1 else 0.5
        if P.mode == "wave":
            dx = amp * math.sin(f * TAU * 0.9 + lt * 2.2 * dr)
        else:
            dx = amp * 1.4 * (f - 0.5) * 2 * dr * (0.75 + 0.25 * math.cos(lt * 1.1))
        ei = clamp((lt - i * 0.025) / 0.45)
        dx += (1 - out_expo(ei)) * W * 0.7 * (1 if i % 2 else -1)
        dx += in_cubic(env.p_out * 1.3 - f * 0.3) * W * 0.8 * (-1 if i % 2 else 1)
        by0 = tby - (Sn * hs) / 2 + i * hs
        slot_y = y0 + i * (hs + gp)
        dy = slot_y - by0
        env.text(text, tbx + dx + dep * 0.5, tby + dy + dep, size, track=0.02, lead=1.02, color=side_c, alpha=out, clip_box=(0, slot_y + hs - 0.5, W, slot_y + hs + dep))
        env.text(text, tbx + dx, tby + dy, size, track=0.02, lead=1.02, color=env.fg, alpha=out, clip_box=(0, slot_y, W, slot_y + hs + 0.5))


# ---------------------------------------------------------------------------
# 16 連続拡大：行が奥から手前へ、大きくなりながら何重にも流れてくる

@register("scene", "zoom_repeat", {"style": ("choice", ["alt", "outline", "fill"], "alt")})
def zoom_repeat(env, P):
    W, H, lt = env.W, env.H, env.lt
    mt = env.brk(9)
    size = min(env.fit_size(mt, W * 0.64, H * 0.3, track=0.03, lead=1.1), H * 0.2)
    mw, mh = env.measure(mt, size, None, 0.03, 1.1)
    q = env.rr(1.38, 1.6, "q")
    dr = -1 if env.r("dir") >= 0.66 else 1
    twist = env.rr(3, 7, "tw") * (1 if env.r("tws") < 0.5 else -1) if env.r("tw?") < 0.35 else 0.0
    speed = env.rr(0.35, 0.6, "speed")
    Lmax = math.log(max(W / mw, H / mh) * 2.6) / math.log(q)
    e = out_cubic(lt / 0.5)
    out = env.out()
    ph0 = lt * speed * dr + (1 - e) * 1.5 * dr
    ph = ((ph0 % 1) + 1) % 1
    base = math.floor(ph0)
    K = min(9, int(math.ceil(Lmax)) + 1)
    for k in range(K, -1, -1):
        L = k + ph
        if L < 0.3 or L > Lmax:
            continue
        fs = size * q ** L
        a = _smooth(0.3, 0.95, L) * (1 - _smooth(Lmax * 0.35, Lmax, L)) * e * out * 0.7
        if a < 0.02:
            continue
        idx = k - base
        outline = P.style == "outline" or (P.style == "alt" and ((idx % 2) + 2) % 2 == 0)
        if outline:
            env.text(mt, W / 2, H / 2, fs, track=0.03, lead=1.1, rot=twist * L, color=env.sub, alpha=a * 0.75, outline=max(1.5, fs * 0.01))
        else:
            env.text(mt, W / 2, H / 2, fs, track=0.03, lead=1.1, rot=twist * L, color=mix(env.bg, env.sub, 0.16), alpha=a)
    env.text(mt, W / 2, H / 2, size, track=0.03, lead=1.1, color=env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 17 鏡像：行の下に地平線を引き、行の逆さの像が帯ごとに薄れながら水に映る

@register("scene", "mirror", {"ripple": ("bool", False)})
def mirror(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    text = env.brk(6 if port else 12)
    size = min(env.fit_size(text, W * 0.84, H * 0.3, track=0.04, lead=1.15), u * 0.22)
    mw, mh = env.measure(text, size, None, 0.04, 1.15)
    strength = env.rr(0.34, 0.5, "strength")
    squash = _pick(env, "squash", [1.0, 0.7, 0.85])
    ticks = env.r("ticks") < 0.6
    RH = mh * squash + size * 0.1
    cy = H / 2 - RH * 0.42
    hz = cy + mh / 2 + size * 0.08
    out = env.out()
    e = in_out_cubic(lt / 0.7) * out
    if e > 0:
        hw = W * 0.44 * e
        env.line([(W / 2 - hw, hz), (W / 2 + hw, hz)], env.sub, max(1.2, u * 0.0016), 0.85)
        if ticks:
            for k in range(-8, 9):
                x = W / 2 + k * W * 0.05
                if abs(x - W / 2) > hw:
                    continue
                env.line([(x, hz - u * 0.006), (x, hz + u * 0.006 * (2 if k % 4 == 0 else 1))], env.sub, 1.2, 0.6)
        env.circle(W / 2 - hw, hz, u * 0.005, fill=env.acc)
        env.circle(W / 2 + hw, hz, u * 0.005, fill=env.acc)
    K = 9
    for k in range(K):
        y0, y1 = hz + RH * k / K, hz + RH * (k + 1) / K
        a = strength * (1 - (k + 0.5) / K) ** 1.5
        dx = math.sin(lt * 2.4 + k * 0.9) * size * 0.035 * (k + 1) / K if P.ripple else 0.0
        # 地平線 hz を軸に上下を反転し、縦を squash 倍にした像を、帯ごとに切り出して重ねる
        M = aff(1, 0, 0, -squash, W / 2 + dx, hz + (hz - cy) * squash)
        env.text_aff(text, M, size, track=0.04, lead=1.15, color=env.fg, alpha=a * out, clip_box=(0, y0, W, y1 + 0.6))
    env.text(text, W / 2, cy, size, track=0.04, lead=1.15, color=env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 18 縦倒し：行を90度倒して画面の縁に沿わせ、残りの面に小さな添え書きを置く

@register("scene", "sideways", {"side": ("choice", ["left", "right"], "left")})
def sideways(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    text = env.brk(int(math.ceil(n / 2))) if (n > 12 if port else n > 6) else t0
    L_, T_ = H * 0.88, W * (0.4 if port else 0.3)
    size = min(env.fit_size(text, L_, T_, track=0.02, lead=1.02), u * (0.34 if port else 0.3))
    mw, mh = env.measure(text, size, None, 0.02, 1.02)
    left = P.side == "left"
    mx = W * 0.05
    cx = mx + mh / 2 if left else W - mx - mh / 2
    rot = -90 if left else 90
    out = env.out()
    rx = cx + mh / 2 + W * 0.035 if left else cx - mh / 2 - W * 0.035
    if env.r("rule") < 0.75:
        e = in_out_cubic((lt - 0.05) / 0.6) * out
        env.line([(rx, H * 0.06), (rx, H * 0.06 + H * 0.88 * e)], env.acc, max(2, u * 0.003), 1.0)
    ax0 = rx + W * 0.04 if left else W * 0.07
    ax1 = W * 0.93 if left else rx - W * 0.04
    aw = ax1 - ax0
    ca = out_cubic((lt - 0.2) / 0.45) * out
    if ca > 0.01 and aw > u * 0.2:
        ls = clamp(u * 0.024, 13, 32)
        sl = (1 - ca) * u * 0.03
        if env.r("copy") < 0.5:
            ns = min(aw * 0.5, H * 0.3)
            env.text(f"{int(env.cut.get('index', 1)):02d}", ax0 - ns * 0.04, H * 0.1 + ns * 0.45 + sl, ns, align="l", color=env.sub, alpha=ca, outline=max(1.5, ns * 0.012))
        else:
            env.text(f"No.{int(env.cut.get('index', 1)):02d}", ax0, H * 0.1 + sl, ls, font=env.mono, track=0.15, align="l", color=env.acc, alpha=ca)
            env.text(f"{int(env.cut['start'] // 60):02d}:{env.cut['start'] % 60:04.1f}", ax0, H * 0.1 + ls * 1.6 + sl, ls, font=env.mono, track=0.15, align="l", color=env.sub, alpha=ca)
        cs = min(u * 0.05, env.fit_size(env.flat(), aw, H * 0.3, font=env.body, lead=1.5))
        env.text(env.flat()[:24], ax0, H * 0.9 - sl, cs, font=env.body, align="l", color=env.fg, alpha=ca * 0.9)
    env.text(text, cx, H / 2, size, rot=rot, track=0.02, lead=1.02, color=env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 19 影絵：行を床に立て、光源の位置が変わるにつれて影が日時計のように伸びて回る（または壁に大きく映る）

@register("scene", "shadow_play", {"mode": ("choice", ["floor", "wall"], "floor")})
def shadow_play(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    out = env.out()
    dark = env.dark
    text = env.brk(5 if port else 9)
    k = clamp(lt / max(0.5, env.dur))
    sh_c = mix(env.bg, (0, 0, 0), 0.55) if dark else mix(env.dark_c(), env.bg, 0.25)
    dr = 1 if env.r("dir") < 0.5 else -1
    if P.mode == "floor":
        size = min(env.fit_size(text, W * 0.8, H * (0.22 if port else 0.3), track=0.04, lead=1.08), u * 0.22)
        mw, mh = env.measure(text, size, None, 0.04, 1.08)
        yb = H * (0.56 if port else 0.6)
        ty = yb - mh / 2 - size * 0.04
        fa = out_cubic(lt / 0.5) * out
        floor_c = mix(env.bg, env.fg, 0.13 if dark else 0.07)
        env.fill_rect(0, yb, W, (H - yb) * fa + 2, floor_c, fa)
        env.line([(W * 0.5 - W * 0.5 * fa, yb), (W * 0.5 + W * 0.5 * fa, yb)], env.sub, max(1, u * 0.002), 0.6)
        sweep = env.rr(0.7, 1.0, "sweep")
        phi = lerp(74, 38, in_out_sine(k)) * (0.85 + 0.15 * sweep) * dr * DEG
        if env.r("sun") < 0.8:
            sr0 = u * 0.045
            sr = sr0 * out_back((lt - 0.1) / 0.5)
            sx = W / 2 - math.sin(phi) * W * 0.4
            sy = yb - sr0 * 1.6 - (yb - H * 0.1) * math.cos(phi) * 1.1
            if abs(sx - W / 2) < mw / 2 + sr0 * 2.2:
                sy = min(sy, ty - mh / 2 - sr0 * 2.4)
            if sr > 0:
                env.circle(sx, sy, sr * 1.9, fill=env.acc, a=0.12 * out)
                env.circle(sx, sy, sr, fill=env.acc, a=out)
                for i in range(10):
                    a = i / 10 * TAU + lt * 0.4
                    env.line([(sx + math.cos(a) * sr * 1.35, sy + math.sin(a) * sr * 1.35), (sx + math.cos(a) * sr * 1.75, sy + math.sin(a) * sr * 1.75)], env.acc, max(1.5, sr * 0.1), 0.8 * out)
        sh = clamp(math.tan(phi) * 0.75, -1.9, 1.9)
        d = 0.3 + 0.3 * abs(math.sin(phi))
        # 影：地面の線 yb で折り返した、ずらし（せん断）と縦の縮みを持つ行列
        Msh = aff(1, 0, sh, -d, -sh * yb + W / 2 * 0, (1 + d) * yb)
        env.text_aff(text, Msh @ aff(1, 0, 0, 1, W / 2, ty), size, track=0.04, lead=1.08, color=sh_c, alpha=0.85 * out, clip_box=(0, yb, W, H))
        env.text(text, W / 2, ty, size, track=0.04, lead=1.08, color=env.fg, alpha=out)
        return
    size = min(env.fit_size(text, W * 0.6, H * (0.2 if port else 0.26), track=0.04, lead=1.08), u * 0.17)
    tx, ty = W / 2, H * 0.5
    lx = W / 2 + math.sin(lt * 0.45 + (0 if dr > 0 else 2)) * W * 0.16
    ly = H * 0.86 + math.sin(lt * 1.7) * H * 0.006
    kS = 1.42 + 0.1 * math.sin(lt * 0.6)
    flick = 0.92 + 0.08 * env.r(env.step, 3)
    la = out_cubic(lt / 0.5) * out
    if la > 0:
        glow = np.zeros((H // 4, W // 4), np.float32)
        ys, xs = np.mgrid[0:H // 4, 0:W // 4].astype(np.float32)
        dist = np.hypot(xs * 4 + 2 - lx, ys * 4 + 2 - ly) / (max(W, H) * 0.75)
        glow = np.interp(dist, [0, 0.5, 1], [(0.2 if dark else 0.35) * flick, 0.07 if dark else 0.12, 0.0]) * la
        m = Image.fromarray((np.clip(glow, 0, 1) * 255).astype(np.uint8)).resize((W, H), Image.BILINEAR)
        env.frame.paste(Image.new("RGB", (W, H), env.acc if dark else env.light()), (0, 0), m)
    M_ = aff(kS, 0, 0, kS, lx * (1 - kS), ly * (1 - kS)) @ aff(1, 0, 0, 1, tx, ty)
    env.text_aff(text, M_, size, track=0.04, lead=1.08, color=sh_c, alpha=(0.9 if dark else 0.55) * la, blur=size * 0.04)
    fr = u * 0.02
    env.circle(lx, ly, fr * 3.5, fill=env.acc, a=0.15 * la * flick)
    env.poly([(lx, ly - fr * 2.2 * flick), (lx + fr * 0.8, ly - fr * 0.2), (lx, ly + fr * 0.6), (lx - fr * 0.8, ly - fr * 0.2)], env.acc, la)
    env.fill_rect(lx - fr * 0.9, ly + fr * 0.6, fr * 1.8, fr * 1.6, env.sub, la)
    env.text(text, tx, ty, size, track=0.04, lead=1.08, color=env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 20 万華鏡：行の短い語が放射状の楔で映され、中央の円（または帯）に行が読めるように置かれる

@register("scene", "kaleido", {"center": ("choice", ["disc", "band"], "disc")})
def kaleido(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    t0 = env.flat()
    n = len([c for c in t0 if not c.isspace()])
    unit = env.units(int(math.ceil(n / 4)), 1)[0] if n > 5 else t0
    cx, cy = W / 2, H / 2
    N = _pick(env, "N", [6, 8, 8, 10, 12])
    al = TAU / N
    Rr = math.hypot(W, H) * 0.56
    out = env.out()
    e = out_cubic(lt / 0.6)
    speed = env.rr(4, 10, "speed") * (1 if env.r("sd") < 0.5 else -1)
    flow = env.rr(0.15, 0.3, "flow")
    rot0 = (lt * speed + (1 - e) * 60) * DEG
    tint = _pick(env, "tint", ["sub", "accent", "mixed"])
    cols = [env.acc, env.sub, env.sub] if tint == "accent" else [env.sub, env.acc, env.sub, env.sub] if tint == "mixed" else [env.sub, mix(env.sub, env.bg, 0.4)]
    if e > 0:
        Mn = 4
        spacing = 1 / Mn
        ph = (lt * flow) % spacing
        saved = env.frame
        for w in range(N):
            a0 = rot0 + w * al
            # 楔ごとに、黒い下地へ字を写してから、楔の三角でくり抜いて貼る
            tmp = Image.new("L", (W, H), 0)
            env.frame = Image.new("RGB", (W, H), (0, 0, 0))
            env.pen = kd.Pen(env.frame, env.fonts)
            for j in range(Mn + 1):
                f = j * spacing + ph
                r = Rr * (0.12 + f * 0.95)
                sz = r * math.tan(al / 2) * 1.2
                a = min(1.0, f * 4) * (1 - f * 0.55) * out * e
                if a <= 0.02 or sz < 4:
                    continue
                x, y = r, 0.0
                M = aff(1, 0, 0, -1 if w % 2 else 1, 0, 0)
                ca_, sa_ = math.cos(a0 + al / 2), math.sin(a0 + al / 2)
                R_ = np.array([[ca_, -sa_, cx], [sa_, ca_, cy], [0, 0, 1.0]])
                env.text_aff(unit, R_ @ M @ aff(1, 0, 0, 1, x, y) @ np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.0]]), min(sz, r * 0.5), color=(255, 255, 255), alpha=a * 0.5)
            mask = env.frame.convert("L")
            clip = Image.new("L", (W, H), 0)
            ImageDraw.Draw(clip).polygon([(cx, cy), (cx + math.cos(a0) * Rr, cy + math.sin(a0) * Rr), (cx + math.cos(a0 + al) * Rr, cy + math.sin(a0 + al) * Rr)], fill=255)
            from PIL import ImageChops
            m = ImageChops.multiply(mask, clip)
            env.frame = saved
            env.pen = kd.Pen(saved, env.fonts)
            saved.paste(Image.new("RGB", (W, H), cols[w % len(cols)]), (0, 0), m)
    disc = P.center == "disc" and n <= (8 if env.port else 9)
    text = env.brk(4 if n <= 4 else int(math.ceil(n / 2))) if disc else env.brk(5 if env.port else 8)
    if disc:
        Rc = min(W, H) * (0.36 if n > 5 else 0.3)
        size = min(env.fit_size(text, Rc * 1.55, Rc * 1.2, track=0.03, lead=1.1), u * 0.16)
        q = out_back(lt / 0.4, 1.5) * (1 - 0.3 * in_cubic(env.p_out))
        env.circle(cx, cy, Rc * q, fill=env.bg, a=out)
        env.circle(cx, cy, Rc * q, outline=env.acc, w=max(2, u * 0.004), a=out)
        env.circle(cx, cy, Rc * q * 1.06, outline=env.sub, w=1, a=0.6 * out)
    else:
        size = min(env.fit_size(text, W * 0.84, H * 0.26, track=0.03, lead=1.1), u * 0.18)
        mw, mh = env.measure(text, size, None, 0.03, 1.1)
        bh = (mh + size * 0.6) * out_expo(lt / 0.4) * (1 - in_cubic(env.p_out))
        env.fill_rect(0, cy - bh / 2, W, bh, env.bg, 1.0)
        env.line([(0, cy - bh / 2), (W, cy - bh / 2)], env.acc, max(2, u * 0.003), out)
        env.line([(0, cy + bh / 2), (W, cy + bh / 2)], env.acc, max(2, u * 0.003), out)
    env.text(text, cx, cy, size, track=0.03, lead=1.1, color=env.fg, alpha=out)
