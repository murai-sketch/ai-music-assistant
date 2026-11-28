# -*- coding: utf-8 -*-
"""
kinetic_motion_p.py
動きの原理（kinetic_motion.py の W6）。群ごとに原理の関数を登録する。意匠（JSON）は原理の関数に params を渡す。
座標は行の座標（アンカーからの相対 px。読む向きが縦組みなら y）。回転は時計回りが正（画面の座標は y が下）。
乱数は kinetic_motion.hh／rr／rs（同じ鍵・同じフレームなら同じ答え）。字数・語・行・鍵の字は kinetic_motion.Geo。
"""

import math

from kinetic_motion import (
    GS, HIDE, KANJI, Ctx, Out, bell, bounce_e, clamp, hh, in_cubic, in_out_cubic, in_out_sine, in_quad, kick, lerp, mix, noise1,
    out_back, out_cubic, out_elastic, out_expo, register, rot_v, rr, rs, smooth, stagger)

MOTION = 0.7        # 動きの強さ（公開されているアプリの fx.motion の既定）。保持の量は 0.4 + MOTION を掛ける
MK = 0.4 + MOTION


def _gs(out, i, **k):
    out.g[i] = GS(**k)


def _about(geo, i, cx, cy, s):
    """字 i を (cx, cy) を中心に s 倍にしたとき、字の中心が動く量"""
    return (geo.cx[i] - cx) * (s - 1.0), (geo.cy[i] - cy) * (s - 1.0)


def _word_of(geo, i):
    return geo.words[geo.word_of[i]]


def _line_pos(geo, i):
    """行の中での位置（0 始まり）と行の字数"""
    L = geo.line_of(i)
    return L["js"].index(i), len(L["js"])


def _window_to_clip(out, geo, axis, lo, hi):
    out.window = (axis, lo, hi)


# ===========================================================================
# 入り

# --- word_land：語ごとに、遅れて着地する --------------------------------------------------------

_LAND = {
    "mode": ("choice", ["slam", "type", "spin", "dive", "hinge", "stretch"], "slam"),
    "spread": ("num", 0.0, 0.9, 0.6),
    "s_from": ("num", 0.1, 8.0, 3.1),          # 着地の前の大きさ（倍）。slam・spin・dive
    "rot_from": ("num", 0.0, 360.0, 7.0),      # 着地の前の傾き（度。隣り合う語は逆向き）。slam・spin
    "alpha_k": ("num", 0.5, 20.0, 7.0),        # 不透明度の立ち上がりの速さ
    "back": ("num", 0.0, 4.0, 1.6),            # 行き過ぎ（outBack の強さ）。spin・type
    "knock": ("num", 0.0, 0.3, 0.09),          # 先に着地した語が、後の語の着地で受ける揺れ（字の大きさの割合）。slam
    "hinge_deg": ("num", 10.0, 180.0, 88.0),   # 蝶番で開く角度。hinge
    "type_frac": ("num", 0.2, 0.9, 0.55),      # 打ち込みに使う時間の割合。type
    "type_s": ("num", 0.1, 1.0, 0.42),         # 打ち込み中の小さな大きさ。type
}


@register("enter", "word_land", _LAND)
def word_land(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.nw
    mode, p = P["mode"], ctx.p
    sp = P["spread"] if n > 1 else 0.0
    dirn = 1 if hh(ctx.seed, 61) & 1 else -1
    for i in range(geo.n):
        j = geo.word_of[i]
        w = geo.words[j]
        q = stagger(p, j, n, sp)
        if q <= 0:
            out.g[i] = HIDE
            continue
        gx, gy = geo.cx[i], geo.cy[i]
        if mode == "slam":
            e = out_expo(clamp(q * 1.35))
            s = 1 + (P["s_from"] - 1) * (1 - e)
            dy = 0.0
            secs = ctx.dur * (1 - sp)
            for j2 in range(n - 1, j, -1):
                q2 = stagger(p, j2, n, sp)
                if q2 >= 0.74:
                    dy = ctx.size * P["knock"] * kick((q2 - 0.74) * secs, 11, 30)
                    break
            dy *= clamp((1 - p) * 10)
            ox, oy = _about(geo, i, w["cx"], w["cy"], s)
            _gs(out, i, s=s, dx=ox, dy=oy + dy, a=clamp(q * P["alpha_k"]), rot=(1 - e) * P["rot_from"] * (7 / 7) * (1 if j % 2 else -1))
        elif mode == "type":
            tq = P["type_frac"]
            cnt = w["n"]
            if q < tq and geo.in_word[i] >= int(math.floor(q / tq * cnt + 1e-6)) + 1:
                out.g[i] = HIDE
                continue
            e = 0.0 if q < tq else out_back(clamp((q - tq) / (1 - tq)), P["back"])
            s = lerp(P["type_s"], 1, e)
            ax, ay = (w["cx"], w["y0"]) if geo.vert else (w["x0"], w["cy"])
            _gs(out, i, s=s, dx=(gx - ax) * (s - 1), dy=(gy - ay) * (s - 1), a=0.85 if q < tq else 1.0)
        elif mode == "spin":
            e = out_back(q, P["back"])
            th = (1 - out_cubic(q)) * P["rot_from"] * (-1 if j % 2 else 1)
            s = lerp(P["s_from"], 1, e)
            rx, ry = rot_v((gx - w["cx"]) * s, (gy - w["cy"]) * s, th)
            _gs(out, i, dx=w["cx"] + rx - gx, dy=w["cy"] + ry - gy, rot=th, s=s, a=clamp(q * P["alpha_k"]))
        elif mode == "dive":
            e = out_cubic(q)
            s = lerp(P["s_from"], 1, e)
            _gs(out, i, s=s, dx=(gx - w["cx"]) * (s - 1) + (w["cx"] - geo.bx) * (s - 1) * 0.6, dy=(gy - w["cy"]) * (s - 1),
                a=clamp(q * P["alpha_k"]) * lerp(0.35, 1, e))
        elif mode == "hinge":
            th = -P["hinge_deg"] * dirn * (1 - bounce_e(q))
            px, py = (w["x0"] if dirn > 0 else w["x1"]), w["y1"]
            rx, ry = rot_v(gx - px, gy - py, th)
            _gs(out, i, dx=px + rx - gx, dy=py + ry - gy, rot=th, a=clamp(q * P["alpha_k"]))
        else:   # stretch：語の頭の字から巻き尺のように伸びて戻る
            s = 1.0 if q >= 1 else max(0.02, out_elastic(q))
            if geo.vert:
                _gs(out, i, dy=(gy - w["y0"]) * (s - 1), sy=s, a=clamp(q * P["alpha_k"]))
            else:
                _gs(out, i, dx=(gx - w["x0"]) * (s - 1), sx=s, a=clamp(q * P["alpha_k"]))
    return out


# --- word_cycle：語が1つずつ真ん中に大きく出ては入れ替わり、最後に全部が持ち場へ飛ぶ ----------------------

_CYCLE = {"cycle_frac": ("num", 0.1, 0.9, 0.7), "big_max": ("num", 1.0, 4.0, 2.4), "pop": ("num", 0.0, 1.0, 0.35)}


@register("enter", "word_cycle", _CYCLE)
def word_cycle(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.nw
    T = P["cycle_frac"] if n > 1 else 0.2
    p = ctx.p
    bw = max(1e-3, (geo.y1 - geo.y0) if geo.vert else (geo.x1 - geo.x0))
    fly = out_expo(clamp((p - T) / (1 - T)))
    for i in range(geo.n):
        j = geo.word_of[i]
        w = geo.words[j]
        ww = max(1e-3, (w["y1"] - w["y0"]) if geo.vert else (w["x1"] - w["x0"]))
        big = min(P["big_max"], max(1.0, bw / ww * 0.8))
        a = 1.0
        if p < T:
            cur = min(n - 1, int(math.floor(p / T * n + 1e-9)))       # いま真ん中に出ている語（窓は隙間なく並べる。境目の丸めで全部が消えるフレームを出さない）
            if j != cur:
                out.g[i] = HIDE
                continue
            q = clamp(p / T * n - cur)
            s = big * (1 + P["pop"] * math.exp(-q * 9))
            cx, cy = geo.bx, geo.by
            a = max(clamp(q * 8), 0.05)       # 語が替わる瞬間に全部が消えるフレームを出さない（文字が1つも描かれないフレームの検査）
        else:
            last = j == n - 1
            s0 = big if last else 0.3
            s = lerp(s0, 1, fly)
            cx, cy = lerp(geo.bx, w["cx"], fly), lerp(geo.by, w["cy"], fly)
            a = 1.0 if last else clamp(fly * 3)
        gx, gy = geo.cx[i], geo.cy[i]
        _gs(out, i, s=s, dx=cx + (gx - w["cx"]) * s - gx, dy=cy + (gy - w["cy"]) * s - gy, a=a)
    return out


# --- train：字が列になって、先頭から順に動く（周回・急ブレーキ・急発進） -------------------------------

_TRAIN_E = {"mode": ("choice", ["loop", "brake"], "loop"), "dist": ("num", 0.1, 2.0, 0.55), "spread": ("num", 0.0, 0.8, 0.5),
            "over": ("num", 0.0, 4.0, 2.1), "stretch": ("num", 0.0, 0.3, 0.08)}
_TRAIN_X = {"mode": ("choice", ["launch"], "launch"), "dist": ("num", 0.1, 2.0, 1.25), "spread": ("num", 0.0, 0.8, 0.35),
            "stretch": ("num", 0.0, 1.0, 0.35)}


def _train(ctx, P, phase):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, mode, vert = ctx.p, P["mode"], geo.vert
    dirn = 1 if hh(ctx.seed, 63 if mode == "loop" else 67 if mode == "brake" else 71) & 1 else -1
    for i in range(n):
        r = geo.rank[i]
        if mode == "loop":
            D = min(ctx.W, ctx.H) * P["dist"]
            R = D / math.tau * 1.5
            q = stagger(p, r if dirn > 0 else n - 1 - r, n, P["spread"])
            if q <= 0:
                out.g[i] = HIDE
                continue
            v = 1 - out_cubic(q)
            ph = math.tau * v
            a0 = v * D - R * math.sin(ph)
            b0 = -R * (1 - math.cos(ph))
            ta = D - math.tau * R * math.cos(ph)
            tb = -math.tau * R * math.sin(ph)
            ang = math.degrees(math.atan2(tb, ta * dirn)) * min(1.0, v * 4)
            if vert:
                _gs(out, i, dx=b0, dy=-a0 * dirn, rot=ang, a=clamp(q * 6))
            else:
                _gs(out, i, dx=a0 * dirn, dy=b0, rot=ang, a=clamp(q * 6))
        elif mode == "brake":
            D = (ctx.H if vert else ctx.W) * P["dist"]
            back = ((n - 1 - r) / (n - 1) if dirn > 0 else r / (n - 1)) if n > 1 else 0.0
            q = clamp((p - back * 0.3) / 0.7)
            e = out_back(q, P["over"])
            v = (out_back(min(1.0, q + 0.02), P["over"]) - e) / 0.02
            off = -dirn * D * (1 - e)
            st = 1 + min(0.5, abs(v) * P["stretch"])
            sq = 1 - 0.18 * back * bell((q - 0.55) / 0.45) if q > 0.55 else 1.0
            if vert:
                _gs(out, i, dy=off, sy=st * sq, sx=1 / st)
            else:
                _gs(out, i, dx=off, sx=st * sq, sy=1 / st)
        else:   # launch（退場）
            D = (ctx.H if vert else ctx.W) * P["dist"]
            back = ((n - 1 - r) / (n - 1) if dirn > 0 else r / (n - 1)) if n > 1 else 0.0
            q = clamp((p - back * P["spread"]) / (1 - P["spread"]))
            antic = -0.06 * bell(clamp(p / 0.18))
            e = in_cubic(q) + antic
            v = 3 * q * q
            st = 1 + min(1.2, v * P["stretch"])
            if q >= 1:
                out.g[i] = HIDE
                continue
            if vert:
                _gs(out, i, dy=dirn * D * e, sy=st, sx=1 / math.sqrt(st))
            else:
                _gs(out, i, dx=dirn * D * e, sx=st, sy=1 / math.sqrt(st))
    return out


@register("enter", "train", _TRAIN_E)
def train_in(ctx, P):
    return _train(ctx, P, "enter")


@register("exit", "train", _TRAIN_X)
def train_out(ctx, P):
    return _train(ctx, P, "exit")


# --- push_steps：行を語の幅ずつ送る ---------------------------------------------------------------

_PUSH_E = {"back": ("num", 0.0, 4.0, 1.5), "step_frac": ("num", 0.3, 1.0, 0.75), "lead": ("num", 0.0, 2.0, 0.6)}
_PUSH_X = {"back": ("num", 0.0, 4.0, 1.6), "step_frac": ("num", 0.3, 1.0, 0.8), "fade_em": ("num", 0.1, 2.0, 0.45)}


def _word_lines(geo):
    """行ごとの語の番号の並び {行: [語…]}（読む順）"""
    m = {}
    for j, w in enumerate(geo.words):
        m.setdefault(w["row"], []).append(j)
    return m


@register("enter", "push_steps", _PUSH_E)
def push_in(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.nw
    vert = geo.vert
    f = ctx.p * n
    k0 = min(n - 1, int(math.floor(f)))
    e = out_back(clamp((f - k0) / P["step_frac"]), P["back"])
    S = {}
    for row, js in _word_lines(geo).items():
        end = geo.words[js[-1]]["y1" if vert else "x1"]

        def far(j):
            return end - geo.words[j]["y1" if vert else "x1"]

        vis = [j for j in js if j <= k0]
        if not vis:
            continue
        last = vis[-1]
        prev = vis[-2] if len(vis) > 1 else -1
        v = far(last)
        if last == k0:
            if prev >= 0:
                v += (far(prev) - far(last)) * (1 - e)
            else:
                v += (end - geo.words[last]["y0" if vert else "x0"]) * P["lead"] * (1 - e)
        S[row] = v
    for i in range(geo.n):
        j = geo.word_of[i]
        if j > k0:
            out.g[i] = HIDE
            continue
        a = clamp(e * 3) if j == k0 else 1.0
        v = S.get(geo.words[j]["row"], 0.0)
        _gs(out, i, a=a, **({"dy": v} if vert else {"dx": v}))
    return out


@register("exit", "push_steps", _PUSH_X)
def push_out(ctx, P):
    geo, out = ctx.geo, ctx.new()
    vert, p = geo.vert, ctx.p
    st = lambda j: geo.words[j]["y0" if vert else "x0"]
    en = lambda j: geo.words[j]["y1" if vert else "x1"]
    S, start = {}, {}
    for row, js in _word_lines(geo).items():
        m = len(js)
        s0 = st(js[0])
        f = p * m
        k0 = min(m - 1, int(math.floor(f)))
        e = out_back(clamp((f - k0) / P["step_frac"]), P["back"])

        def to(q):
            return en(js[m - 1]) - s0 + 0.2 if q >= m else st(js[q]) - s0

        S[row] = lerp(to(k0), to(k0 + 1), e)
        start[row] = s0
    for i in range(geo.n):
        w = geo.words[geo.word_of[i]]
        row = w["row"]
        sh = S.get(row, 0.0)
        along = geo.cy[i] if vert else geo.cx[i]
        pos = along - sh
        over = start.get(row, 0.0) - pos
        a = (1 - clamp(over / (P["fade_em"] * geo.em[i]))) * (1 - smooth(0.72, 1, p))
        if a <= 0.01:
            out.g[i] = HIDE
            continue
        _gs(out, i, a=a, **({"dy": -sh} if vert else {"dx": -sh}))
    if p > 0.97:
        out.item.a *= 1 - clamp((p - 0.97) / 0.03)
    return out


# --- key_focus：鍵の字を中心に、ほかの字が寄る・離れる -----------------------------------------------

_KEY_E = {"key_frac": ("num", 0.1, 0.9, 0.42), "start": ("num", 0.0, 0.8, 0.3), "span": ("num", 0.1, 0.9, 0.35), "key_s": ("num", 1.0, 4.0, 2.1)}
_KEY_X = {"key_start": ("num", 0.0, 0.9, 0.45), "swell": ("num", 0.0, 4.0, 1.8), "others_frac": ("num", 0.1, 0.9, 0.45), "lead": ("num", 0.0, 0.6, 0.2)}


@register("enter", "key_focus", _KEY_E)
def key_first(ctx, P):
    geo, out = ctx.geo, ctx.new()
    p = ctx.p
    if geo.n <= 1:
        q = clamp(p / 0.7)
        if geo.n:
            out.g[0] = HIDE if q <= 0 else GS(s=lerp(1.9, 1, out_expo(q)), a=clamp(q * 4))
        return out
    ki = geo.key
    kr = geo.rank[ki]
    md = max(1, max(abs(geo.rank[i] - kr) for i in range(geo.n)))
    kq = clamp(p / P["key_frac"])
    for i in range(geo.n):
        if i == ki:
            out.g[i] = HIDE if kq <= 0 else GS(s=lerp(P["key_s"], 1, out_expo(kq)), a=clamp(kq * 4))
            continue
        d = abs(geo.rank[i] - kr) / md
        q = clamp((p - P["start"] - d * P["span"]) / P["span"])
        if q <= 0:
            out.g[i] = HIDE
            continue
        e = out_expo(q)
        _gs(out, i, dx=(geo.cx[ki] - geo.cx[i]) * (1 - e), dy=(geo.cy[ki] - geo.cy[i]) * (1 - e), s=lerp(0.4, 1, e), a=clamp(q * 2.5))
    return out


@register("exit", "key_focus", _KEY_X)
def key_last(ctx, P):
    geo, out = ctx.geo, ctx.new()
    p = ctx.p
    if not geo.n:
        return out
    ki = geo.key if geo.n > 1 else 0
    kr = geo.rank[ki]
    md = max(1, max(abs(geo.rank[i] - kr) for i in range(geo.n)))
    for i in range(geo.n):
        if i == ki:
            q = clamp((p - P["key_start"]) / (1 - P["key_start"]))
            out.g[i] = HIDE if q >= 1 else GS(s=1 + in_cubic(q) * P["swell"], a=1 - in_cubic(q))
            continue
        d = abs(geo.rank[i] - kr) / md
        q = clamp((p - (1 - d) * P["lead"]) / P["others_frac"])
        if q <= 0:
            continue
        if q >= 1:
            out.g[i] = HIDE
            continue
        e = in_cubic(q)
        _gs(out, i, dx=(geo.cx[ki] - geo.cx[i]) * e, dy=(geo.cy[ki] - geo.cy[i]) * e, s=1 - 0.6 * e, a=1 - e)
    return out


# --- glyph_zoom：字を1つずつ、真ん中に大きく出してから持ち場へ ------------------------------------------

_ZOOM = {"big_max": ("num", 1.1, 4.0, 2.6), "hold_frac": ("num", 0.1, 0.8, 0.38)}


@register("enter", "glyph_zoom", _ZOOM)
def glyph_zoom(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    if not n:
        return out
    big = clamp(min(ctx.W, ctx.H) * 0.5 / max(1.0, ctx.size), 1.15, P["big_max"])
    L = min(0.55, 2.2 / (n + 1)) if n > 1 else 1.0
    for i in range(n):
        k = geo.rank[i]
        s0 = k / (n - 1) * (1 - L) if n > 1 else 0.0
        q = clamp((ctx.p - s0) / L)
        if q <= 0:
            out.g[i] = HIDE
            continue
        cx, cy = geo.bx - geo.cx[i], geo.by - geo.cy[i]
        hf = P["hold_frac"]
        if q < hf:
            u = out_cubic(q / hf)
            _gs(out, i, dx=cx, dy=cy, s=lerp(big * 1.25, big, u), a=clamp(q / 0.1))
        else:
            e = in_out_cubic((q - hf) / (1 - hf))
            _gs(out, i, dx=cx * (1 - e), dy=cy * (1 - e), s=lerp(big, 1, e))
    return out


# --- rule_line：線を引いて、字がそこから立つ・そこへ沈む・線で消える・線に沿って現れる -----------------------

_RULE_E = {"style": ("choice", ["wipe", "lift"], "wipe"), "line_em": ("num", 0.2, 1.0, 0.64), "width_em": ("num", 0.01, 0.2, 0.05),
           "head_lead": ("num", 0.0, 2.0, 0.0)}   # head_lead（wipe だけ）：各段のワイプの端を、その段の入りの頭（局所の進み 0）で、段の頭から「字の大きさ×head_lead」進んだ所から出す。0＝従来の画のまま
_RULE_X = {"style": ("choice", ["strike", "sink"], "strike"), "line_em": ("num", 0.0, 1.0, 0.56), "width_em": ("num", 0.01, 0.2, 0.07)}


def _rule_line(out, ctx, L, a, b, off, w, color, alpha):
    if b - a < 1:
        return
    pts = [(off, a), (off, b)] if ctx.geo.vert else [(a, off), (b, off)]
    out.post.append(("line", pts, color, w, alpha))


def _rule(ctx, P):
    geo, out = ctx.geo, ctx.new()
    p, style, V = ctx.p, P["style"], geo.vert
    ac = ctx.accent()
    size = ctx.size
    lines = geo.lines
    nL = max(1, len(lines))
    if style == "wipe":
        st = min(0.28, 0.6 / nL)
        qs = {L["row"]: in_out_cubic(clamp((p - k * st) / (1 - (nL - 1) * st))) for k, L in enumerate(lines)}
        lead = P["head_lead"] * size
        started = {L["row"]: (p - k * st) >= 0 for k, L in enumerate(lines)}   # まだ始まっていない段（2段目以降）は頭出しをせず、今のまま隠す

        def _edge(L, q):
            if lead > 0 and started[L["row"]]:
                return lerp(min(L["a0"] + lead, L["a1"]), L["a1"], q)
            return lerp(L["a0"], L["a1"], q)

        for i in range(geo.n):
            L = geo.line_of(i)
            q = qs[L["row"]]
            if q >= 1:
                continue
            edge = _edge(L, q)
            em = geo.em[i]
            start = (geo.cy[i] if V else geo.cx[i]) - em / 2
            f = (edge - start) / max(1.0, em)
            if f <= 0:
                out.g[i] = HIDE
                continue
            if f >= 1:
                continue
            lim = (-0.6 + 1.2 * f) * em
            g = GS()
            if V:
                g.clipy = (-0.7 * em, lim)
            else:
                g.clipx = (-0.7 * em, lim)
            out.g[i] = g
        lw = max(2.0, size * P["width_em"])
        for L in lines:
            q = qs[L["row"]]
            if q >= 1:
                continue
            a = lerp(L["a0"], L["a1"], in_cubic(clamp(q * 1.4 - 0.4)))
            b = _edge(L, q)
            _rule_line(out, ctx, L, a, b, L["c"] + size * P["line_em"], lw, ac, 1.0)
    elif style == "lift":
        multi = geo.n > 1
        for i in range(geo.n):
            o = geo.reading(i) if multi else 0.0
            q = clamp((p - 0.22 - o * 0.38) / 0.4)
            if q <= 0:
                out.g[i] = HIDE
                continue
            if q >= 1:
                continue
            e = max(0.02, out_back(q, 1.5))
            if V:
                _gs(out, i, sx=e, dx=-(1 - e) * geo.w[i] * 0.45)
            else:
                _gs(out, i, sy=e, dy=(1 - e) * geo.em[i] * 0.45)
        qb, qr = out_expo(clamp(p / 0.32)), in_cubic(clamp((p - 0.72) / 0.28))
        lw = max(2.5, size * P["width_em"] * 1.1)
        for L in lines:
            a, b = lerp(L["a0"], L["a1"], qr), lerp(L["a0"], L["a1"], qb)
            _rule_line(out, ctx, L, a, b, L["c"] - size * P["line_em"] if V else L["c"] + size * P["line_em"], lw, ac, 1.0)
    elif style == "strike":
        for i in range(geo.n):
            q = clamp((p - 0.3 - geo.reading(i) * 0.3) / 0.4)
            if q <= 0:
                continue
            if q >= 1:
                out.g[i] = HIDE
                continue
            e = in_cubic(q)
            if V:
                _gs(out, i, sx=1 - e * 0.95, a=1 - e * e)
            else:
                _gs(out, i, sy=1 - e * 0.95, a=1 - e * e)
        ql, qr = out_expo(clamp(p / 0.38)), in_cubic(clamp((p - 0.74) / 0.26))
        lw = max(2.5, size * P["width_em"])
        for L in lines:
            pad = size * 0.1
            a0, a1 = L["a0"] - pad, L["a1"] + pad
            _rule_line(out, ctx, L, lerp(a0, a1, qr), lerp(a0, a1, ql), L["c"] + size * (P["line_em"] - 0.52), lw, ac, 1.0)
    else:   # sink
        for i in range(geo.n):
            q = clamp((p - 0.2 - geo.reading(i) * 0.4) / 0.35)
            if q <= 0:
                continue
            if q >= 1:
                out.g[i] = HIDE
                continue
            e = in_cubic(q)
            d = e * 1.25
            em = geo.em[i]
            g = GS()
            if V:
                g.dx = -geo.w[i] * d
                g.clipx = ((-0.55 + d) * em, 0.7 * em)
            else:
                g.dy = geo.em[i] * d
                g.clipy = (-0.7 * em, (0.55 - d) * em)
            out.g[i] = g
        qb, qr = out_expo(clamp(p / 0.28)), in_cubic(clamp((p - 0.78) / 0.22))
        lw = max(2.5, size * P["width_em"] * 0.72)
        for L in lines:
            a, b = lerp(L["a0"], L["a1"], qr), lerp(L["a0"], L["a1"], qb)
            _rule_line(out, ctx, L, a, b, L["c"] - size * P["line_em"] if V else L["c"] + size * P["line_em"], lw, ac, 1.0)
    return out


@register("enter", "rule_line", _RULE_E)
def rule_line_in(ctx, P):
    return _rule(ctx, P)


@register("exit", "rule_line", _RULE_X)
def rule_line_out(ctx, P):
    return _rule(ctx, P)


# --- glyph_sub：字が、点・小さな番号・ルビの位置の小さな字を経由して現れる／消える ------------------------

_SUB_E = {"sub": ("choice", ["dot", "ruby"], "dot"), "stagger": ("num", 0.2, 0.7, 0.5), "small": ("num", 0.15, 0.6, 0.32)}
_SUB_X = {"sub": ("choice", ["dot", "index"], "dot"), "stagger": ("num", 0.2, 0.7, 0.4), "small": ("num", 0.2, 0.7, 0.42)}


def _sub(ctx, P, phase):
    geo, out, V = ctx.geo, ctx.new(), ctx.geo.vert
    p, sub = ctx.p, P["sub"]
    ac, sb = ctx.accent(), ctx.sub()
    for i in range(geo.n):
        o = geo.reading(i)
        if phase == "enter" and sub == "dot":
            t0 = o * P["stagger"]
            q1, q2 = clamp((p - t0) / 0.18), clamp((p - t0 - 0.2) / 0.3)
            if q1 <= 0:
                out.g[i] = HIDE
            elif q2 <= 0:
                _gs(out, i, ch="・", s=1.25 * out_back(q1, 2.6), color=ac)
            elif q2 < 1:
                _gs(out, i, s=lerp(0.3, 1, out_back(q2, 1.8)), a=clamp(q2 * 3))
        elif phase == "enter":      # ruby
            q = clamp((p - o * 0.45) / 0.55)
            if q <= 0:
                out.g[i] = HIDE
                continue
            if q >= 1:
                continue
            off = geo.w[i] * 0.8 if V else -geo.em[i] * 0.8
            sm = P["small"]
            k = {"dx": off} if V else {"dy": off}
            if q < 0.4:
                _gs(out, i, a=clamp(q / 0.4 * 1.6), s=sm, color=sb, **k)
            else:
                e = out_cubic((q - 0.4) / 0.6)
                kk = {"dx": off * (1 - e)} if V else {"dy": off * (1 - e)}
                _gs(out, i, s=lerp(sm, 1, e), color=sb if e < 0.55 else None, **kk)
        elif sub == "dot":
            q = clamp((p - o * P["stagger"]) / 0.6)
            if q <= 0:
                continue
            if q >= 1:
                out.g[i] = HIDE
            elif q < 0.5:
                _gs(out, i, s=lerp(1, 0.3, in_cubic(q / 0.5)))
            else:
                u = (q - 0.5) / 0.5
                _gs(out, i, ch="・", color=ac, s=1.5 * (1 - in_cubic(u)), a=1 - u * u)
        else:   # index
            q = clamp((p - o * P["stagger"]) / 0.6)
            if q <= 0:
                continue
            if q >= 1:
                out.g[i] = HIDE
            elif q < 0.3:
                _gs(out, i, s=lerp(1, 0.55, in_cubic(q / 0.3)))
            else:
                u = (q - 0.3) / 0.7
                k = {"dx": -geo.w[i] * 0.2 * u} if V else {"dy": -geo.em[i] * 0.2 * u}
                _gs(out, i, ch="%02d" % (geo.rank[i] + 1), s=P["small"], color=sb, a=1 - in_cubic(u), **k)
    return out


@register("enter", "glyph_sub", _SUB_E)
def sub_in(ctx, P):
    return _sub(ctx, P, "enter")


@register("exit", "glyph_sub", _SUB_X)
def sub_out(ctx, P):
    return _sub(ctx, P, "exit")


# --- window：行を窓で切り、窓が開く・閉じる・送られる ----------------------------------------------------

_WIN_E = {"mode": ("choice", ["brackets"], "brackets"), "pad_em": ("num", 0.0, 0.6, 0.12), "open_start": ("num", 0.0, 0.5, 0.08), "open_frac": ("num", 0.2, 0.9, 0.62)}
_WIN_X = {"mode": ("choice", ["brackets", "feed"], "brackets"), "pad_em": ("num", 0.0, 0.6, 0.12), "open_start": ("num", 0.0, 0.5, 0.12), "open_frac": ("num", 0.2, 0.9, 0.7),
          "steps": ("num", 1.0, 6.0, 3.0)}


def _brackets(out, V, cx, cy, half, w, h, size, col, a):
    if a <= 0.01:
        return
    g = size * 0.18
    L = max(size * 0.28, (w if V else h) * 0.3)
    lw = max(2.0, size * 0.055)
    if not V:
        xl, xr, yt, yb = cx - half - g, cx + half + g, cy - h / 2 - g * 0.5, cy + h / 2 + g * 0.5
        out.post.append(("line", [(xl, yt + L), (xl, yt), (xl + L, yt)], col, lw, a))
        out.post.append(("line", [(xr, yb - L), (xr, yb), (xr - L, yb)], col, lw, a))
    else:
        yt, yb, xr, xl = cy - half - g, cy + half + g, cx + w / 2 + g * 0.5, cx - w / 2 - g * 0.5
        out.post.append(("line", [(xr - L, yt), (xr, yt), (xr, yt + L)], col, lw, a))
        out.post.append(("line", [(xl + L, yb), (xl, yb), (xl, yb - L)], col, lw, a))


def _window(ctx, P, phase):
    geo, out, V = ctx.geo, ctx.new(), ctx.geo.vert
    p, size = ctx.p, ctx.size
    bw, bh = geo.x1 - geo.x0, geo.y1 - geo.y0
    pad = size * P["pad_em"]
    if P["mode"] == "brackets":
        if phase == "enter":
            e = in_out_cubic(clamp((p - P["open_start"]) / P["open_frac"]))
            half = ((bh if V else bw) / 2 + pad) * e
            a = clamp(p / 0.08) * (1 - clamp((p - 0.78) / 0.22))
        else:
            e = in_out_cubic(clamp((p - P["open_start"]) / P["open_frac"]))
            half = ((bh if V else bw) / 2 + pad) * (1 - e)
            if e >= 1:
                out.item.a = 0.0
            a = clamp(p / 0.12) * (1 - clamp((p - 0.84) / 0.16))
        if V:
            out.window = ("y", geo.by - half, geo.by + half)
        else:
            out.window = ("x", geo.bx - half, geo.bx + half)
        _brackets(out, V, geo.bx, geo.by, half, bw, bh, size, ctx.accent(), a)
    else:   # feed：行送りで窓の外へ
        k = clamp(p) * P["steps"]
        st = min(P["steps"], math.floor(k))
        f = k - st
        step = min(1.0, (st + out_cubic(clamp(f * 2.6))) / P["steps"])
        dist = (bw if V else bh) + size * 0.3
        if V:
            out.window = ("x", geo.x0 - pad, geo.x1 + pad)
            out.item.dx += dist * step
        else:
            out.window = ("y", geo.y0 - pad, geo.y1 + pad)
            out.item.dy -= dist * step
        if p >= 0.999:
            out.item.a = 0.0
    return out


@register("enter", "window", _WIN_E)
def window_in(ctx, P):
    return _window(ctx, P, "enter")


@register("exit", "window", _WIN_X)
def window_out(ctx, P):
    return _window(ctx, P, "exit")


# --- retype：打ち込む。1字を打ち間違え、消して打ち直す ------------------------------------------------

_RETYPE = {"mistype": ("bool", True), "cursor": ("bool", True), "head_start": ("bool", False)}
_WRONG = "あいうえおかきくけこさしすせそたちつてと"


@register("enter", "retype", _RETYPE)
def retype(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p = ctx.p
    if n <= 1:
        if p < 0.35 and n and not P["head_start"]:
            out.g[0] = HIDE
        return out
    wi = -1
    if n >= 3 and P["mistype"]:
        wi = 1 + hh(ctx.seed, 31) % (n - 1)         # 読む順の位置
    S = n + (2 if wi >= 0 else 0)
    if P["head_start"]:
        # 頭出し：1字目を p=0 のコマから出し、残りの字を残りの長さに均等に打つ（今の版は p=0 で字が 0）
        k = 1 + int(math.floor(clamp(p) * (S - 1 + 0.999)))
    else:
        k = int(math.floor(clamp(p) * (S + 0.999)))
    wrong = False
    if wi < 0 or k <= wi:
        shown = min(n, k)
    elif k == wi + 1:
        shown, wrong = wi + 1, True
    elif k == wi + 2:
        shown = wi
    else:
        shown = min(n, k - 2)
    wch = _WRONG[hh(ctx.seed, 32) % len(_WRONG)]
    ac = ctx.accent()
    for i in range(n):
        r = geo.rank[i]
        if r >= shown:
            out.g[i] = HIDE
        elif wrong and r == wi:
            ch0 = geo.u[i]
            out.g[i] = GS(ch="＊" if wch == ch0 else wch, color=ac)
    if P["cursor"] and p < 1:
        order = geo.order
        i0 = order[0] if shown <= 0 else order[min(shown, n) - 1]
        em = geo.em[i0]
        lw = max(2.0, em * 0.05)
        if not geo.vert:
            x = geo.cx[i0] - em / 2 if shown <= 0 else geo.cx[i0] + em / 2
            out.cursor = (x, geo.cy[i0] - em * 0.5, geo.cy[i0] + em * 0.5, ac)
        else:
            # 縦組み：カーソルは、いま打った字の下（まだ打っていないときは先頭の字の上）に引く横棒
            y = geo.cy[i0] - em / 2 - lw if shown <= 0 else geo.cy[i0] + em / 2
            out.post.append(("rect", geo.cx[i0] - em / 2, y, em, lw, ac, 1.0))
    return out


# --- scheduled：字ごとに乱数で決めた時刻に動く（間の悪い出現・瞬きの間に・引きずり込み・震えて消える） -------

_SCH_E = {"mode": ("choice", ["uneasy", "blink_creep"], "uneasy"), "span": ("num", 0.3, 1.0, 0.86), "jitter_em": ("num", 0.0, 0.6, 0.18),
          "dist_min": ("num", 0.2, 3.0, 0.9), "dist_span": ("num", 0.0, 3.0, 1.1)}
_SCH_X = {"mode": ("choice", ["pulled_down", "shiver"], "pulled_down"), "tremor_em": ("num", 0.0, 0.4, 0.13), "drop_start": ("num", 0.0, 0.8, 0.3)}


def _uneasy_times(seed, N, span):
    gaps, tot = [], 0.0
    for k in range(N):
        r = rr(seed, k, 901)
        g = 0.25 + (2.2 if r < 0.25 else r * 1.1)
        gaps.append(g)
        tot += g
    out, acc = [], 0.0
    for k in range(N):
        out.append(acc / tot * span)
        acc += gaps[k]
    return out


@register("enter", "scheduled", _SCH_E)
def sched_in(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed = ctx.p, ctx.size, ctx.seed
    if P["mode"] == "uneasy":
        times = _uneasy_times(seed, max(n, 1), P["span"])
        ac = ctx.accent()
        for i in range(n):
            t0 = times[min(n - 1, geo.rank[i])]
            q = (p - t0) / 0.1
            if q < 0:
                out.g[i] = HIDE
                continue
            if q >= 1:
                continue
            k = hh(seed, geo.rank[i], 21)
            _gs(out, i, dx=rs(k, 1) * size * P["jitter_em"] * (1 - q), dy=rs(k, 2) * size * 0.1 * (1 - q), rot=rs(k, 3) * 18 * (1 - q),
                color=ac if q < 0.5 else None)
        return out
    B = [0.26, 0.52, 0.78]
    bw = 0.05
    for b in B:
        if b <= p < b + bw:
            out.g = [HIDE] * n
            return out
    stage = sum(1 for b in B if p >= b + bw)
    f = stage / len(B)
    for i in range(n):
        k = hh(seed, int(round(geo.reading(i) * 97)), 11)
        ang = rr(k, 1) * math.tau
        dist = size * (P["dist_min"] + rr(k, 2) * P["dist_span"])
        r = 1 - f
        if r <= 0:
            continue
        _gs(out, i, dx=math.cos(ang) * dist * r, dy=math.sin(ang) * dist * r * 0.6, s=1 - 0.45 * r, rot=rs(k, 3) * 25 * r, a=0.3 + 0.7 * (1 - r))
    return out


@register("exit", "scheduled", _SCH_X)
def sched_out(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed, st = ctx.p, ctx.size, ctx.seed, ctx.step
    if P["mode"] == "pulled_down":
        last = hh(seed, 41) % max(n, 1)
        for i in range(n):
            ix = geo.rank[i]
            t0 = 0.7 if ix == last else rr(seed, ix, 42) * 0.5
            q = (p - t0) / 0.28
            if q < 0:
                tr = clamp(1 + q * 1.5) * (1.6 if ix == last else 0.6)
                if tr > 0:
                    _gs(out, i, dx=rs(seed, ix, st, 43) * size * 0.03 * tr, dy=rs(seed, ix, st, 44) * size * 0.02 * tr, rot=rs(seed, ix, st, 45) * 6 * tr)
                continue
            if q >= 1:
                out.g[i] = HIDE
                continue
            _gs(out, i, dy=q * q * ctx.H * 1.1, sy=1 + q * 1.8, sx=1 - q * 0.3, rot=rs(seed, ix, 46) * 12 * q, a=1 - in_cubic(q))
        return out
    for i in range(n):
        ix = geo.rank[i]
        t0 = P["drop_start"] + rr(seed, ix, 61) * 0.62
        if p >= t0:
            out.g[i] = HIDE
            continue
        a = size * (0.025 + P["tremor_em"] * p)
        _gs(out, i, dx=rs(seed, ix, st, 62) * a, dy=rs(seed, ix, st, 63) * a, rot=rs(seed, ix, st, 64) * 14 * p)
    return out


# --- item_glitch：行まるごとの荒い動き（飛び出し・鏡文字・垂直同期のずれ・明滅して消える・ジャンプカット） ---------

_GL_E = {"mode": ("choice", ["jump_scare", "mirror_snap", "v_hold"], "jump_scare"), "at": ("num", 0.2, 0.9, 0.62), "rolls": ("num", 0.5, 6.0, 2.6),
         "pad_em": ("num", 0.0, 0.6, 0.25), "jitter_em": ("num", 0.0, 0.3, 0.12),
         "snap_back": ("num", 0.0, 4.0, 2.2)}
_GL_X = {"mode": ("choice", ["flicker_die", "jump_cut"], "flicker_die"), "flip_chance": ("num", 0.0, 0.6, 0.22)}


@register("enter", "item_glitch", _GL_E)
def glitch_in(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed, st = ctx.p, ctx.size, ctx.seed, ctx.step
    it = out.item
    if P["mode"] == "jump_scare":
        at = P["at"]
        if p < at:
            q = p / at
            it.s = 0.42 + 0.08 * q
            it.a = (0.1 + 0.12 * q) * (0.3 if rr(seed, st, 3) < 0.15 else 1.0)
            it.dx, it.dy = rs(seed, st, 1) * size * 0.02, rs(seed, st, 2) * size * 0.02
        else:
            q = (p - at) / (1 - at)
            k = 1 - out_expo(q)
            it.s = 1 + 0.95 * k
            it.dx, it.dy = rs(seed, st, 4) * size * P["jitter_em"] * k, rs(seed, st, 5) * size * P["jitter_em"] * k
            it.rot = rs(seed, st, 6) * 7 * k
        return out
    if P["mode"] == "mirror_snap":
        s = -1.0
        if 0.55 <= p < 0.72:
            s = -1.0 if rr(seed, st, 7) < 0.5 else 0.25
        elif p >= 0.72:
            s = lerp(-0.2, 1, out_back((p - 0.72) / 0.28, P["snap_back"]))
        it.a = min(1.0, p / 0.18)
        if p < 0.55:
            it.rot = math.sin(p * 30) * 1.5
        if s != 1.0:
            sx = 0.04 if abs(s) < 0.04 else s
            for i in range(n):
                _gs(out, i, sx=sx, dx=(geo.bx - geo.cx[i]) * (1 - s))
        return out
    # v_hold
    pad = size * P["pad_em"]
    y0, y1 = geo.y0 - pad, geo.y1 + pad
    Hh = y1 - y0
    if Hh <= 1:
        return out
    e = out_cubic(p)
    m = (((1 - e) * P["rolls"] * Hh) % Hh + Hh) % Hh
    out.window = ("y", y0, y1)
    it.dy = m
    out.echo = (0.0, -Hh, 1.0)
    it.dx = rs(seed, st, 1) * size * 0.05 * (1 - e)
    it.a = min(1.0, 0.4 + p * 2)
    bar = mix(ctx.pal["bg"], (0, 0, 0), 0.6)
    if m >= 1 and n > 1:
        yb = y0 + m
        fa = 1 - smooth(0.75, 1, p)
        bx0, bw = geo.x0 - pad * 2, geo.x1 - geo.x0 + pad * 4
        out.post.append(("rect", bx0, yb - Hh * 0.05, bw, Hh * 0.07, bar, 0.85 * fa))
        out.post.append(("rect", bx0, yb + Hh * 0.03, bw, max(1.0, Hh * 0.008), ctx.pal["text"], 0.35 * fa))
    return out


@register("exit", "item_glitch", _GL_X)
def glitch_out(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed, st = ctx.p, ctx.size, ctx.seed, ctx.step
    it = out.item
    if P["mode"] == "flicker_die":
        r = rr(seed, st, 81)
        if p > 0.92 or r > (1 - p) ** 1.3 * 0.95:
            out.g = [HIDE] * n
            return out
        if rr(seed, st, 82) < P["flip_chance"] and p > 0.15:
            ac = ctx.accent()
            for i in range(n):
                _gs(out, i, sx=-1.0, dx=(geo.bx - geo.cx[i]) * 2, color=ac)
            it.dy = rs(seed, st, 83) * size * 0.1
        else:
            it.a = 0.55 + 0.45 * rr(seed, st, 84)
        return out
    side = 1 if hh(seed, 79) & 1 else -1
    k = int(math.floor(clamp(p) * 4))
    if k >= 3:
        it.a = 0.0
        return out
    S = [(1.22, 0.05 * side, -0.02, 0.0), (0.8, -0.07 * side, 0.03, 0.0), (1.5, 0.02 * side, 0.0, 3.0 * side)][k]
    it.s, it.dx, it.dy, it.rot = S[0], S[1] * ctx.W, S[2] * ctx.H, S[3]
    return out


# --- waver：字ごとにゆらぎながら浮かび上がる ----------------------------------------------------------

_WAVER = {"fin_start": ("num", 0.3, 0.95, 0.72), "drift_em": ("num", 0.0, 0.4, 0.12)}


@register("enter", "waver", _WAVER)
def waver(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed = ctx.p, ctx.size, ctx.seed
    fin = smooth(P["fin_start"], 1, p)
    for i in range(n):
        k = hh(seed, geo.rank[i], 31)
        ph = rr(k, 1) * math.tau
        f = 7 + rr(k, 2) * 6
        wav = clamp(p * 1.3) * (0.45 + 0.55 * max(0.0, math.sin(p * f + ph)))
        a = lerp(wav, 1, fin)
        if a >= 0.999:
            continue
        _gs(out, i, a=a, dx=noise1(p * 4 + ph, k) * size * P["drift_em"] * (1 - fin), dy=noise1(p * 3 + ph, k + 1) * size * 0.08 * (1 - fin))
    return out


# --- mask：多角形の窓（爪痕から現れる・闇に呑まれる・滴り落ちる） ----------------------------------------------

_MASK_E = {"bands": ("num", 2.0, 8.0, 4.0), "pad_em": ("num", 0.0, 0.8, 0.3), "slope": ("num", 0.1, 1.0, 0.55)}
_MASK_X = {"mode": ("choice", ["swallow", "drain"], "swallow"), "points": ("num", 8.0, 40.0, 22.0), "drips": ("num", 0.0, 3.0, 2.0)}


@register("enter", "mask", _MASK_E)
def mask_in(ctx, P):
    geo, out = ctx.geo, ctx.new()
    p, seed = ctx.p, ctx.seed
    pad = ctx.size * P["pad_em"]
    x0, x1, y0, y1 = geo.x0 - pad, geo.x1 + pad, geo.y0 - pad, geo.y1 + pad
    W_, Hh = x1 - x0, y1 - y0
    n = int(P["bands"])
    sp = W_ / n
    slope = min(P["slope"] * Hh, sp * 1.4)
    dirn = 1 if hh(seed, 3) & 1 else -1
    if p > 0.97:
        return out
    polys = []

    def off(y):
        return (y - y0) / Hh * slope - slope / 2

    for k in range(-2, n + 2):
        kk = min(max(k, 0), n - 1)
        q = clamp((p - kk * 0.08) / 0.7) * (smooth(0.5, 0.9, p) if (k < 0 or k >= n) else 1.0)
        if q <= 0:
            continue
        e = in_out_cubic(q)
        cx = x0 + (k + 0.5) * sp
        w = sp * 0.08 + sp * 1.1 * e * e
        reach = out_cubic(clamp(q * 3))
        ya = y0 if dirn > 0 else y1
        yb = lerp(ya, y1 if dirn > 0 else y0, reach)
        ym = (ya + yb) / 2

        def j(a, b):
            return rs(seed, k, a, b) * sp * 0.06

        polys.append([(cx - w / 2 + off(ya) + j(1, 1), ya), (cx + w / 2 + off(ya) + j(1, 2), ya), (cx + w / 2 + off(ym) + j(2, 1), ym),
                      (cx + w * 0.15 + off(yb), yb), (cx - w * 0.15 + off(yb), yb), (cx - w / 2 + off(ym) + j(2, 2), ym)])
    out.mask = ("keep", polys)
    return out


@register("exit", "mask", _MASK_X)
def mask_out(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed = ctx.p, ctx.size, ctx.seed
    if P["mode"] == "swallow":
        cx = geo.x0 + (geo.x1 - geo.x0) * (0.15 + 0.7 * rr(seed, 71))
        cy = geo.y0 + (geo.y1 - geo.y0) * (0.3 + 0.4 * rr(seed, 72))
        Rmax = math.hypot(max(cx - geo.x0, geo.x1 - cx), max(cy - geo.y0, geo.y1 - cy)) + size * 0.2
        R = Rmax * in_cubic(clamp(p / 0.75)) * 1.08
        m = int(P["points"])
        pts = []
        for k in range(m):
            a = k / m * math.tau
            r = R * (0.72 + 0.4 * rr(seed, k, 73) + 0.08 * math.sin(p * 9 + k))
            pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
        dark_bg = _is_dark(ctx.pal["bg"])
        dk = mix(ctx.pal["bg"], (0, 0, 0), 0.72 if dark_bg else 0.9)
        if R > 0.5:
            out.mask = ("cut", [pts])
            out.post.append(("poly", pts, dk, 0.85 * (1 - smooth(0.62, 0.95, p))))
        if p > 0.97:
            out.item.a = 0.0
        return out
    # drain：字の中の水位が下がり、下から滴が伸びる
    text = ctx.pal["text"]
    for i in range(n):
        q = in_out_sine(clamp((p - geo.reading(i) * 0.25) / 0.72))
        if q <= 0:
            continue
        if q >= 0.995:
            out.g[i] = HIDE
            continue
        em = geo.em[i]
        out.g[i] = GS(clipy=((-0.7 + q * 1.4) * em, 0.7 * em))
        if q > 0.02:
            k = hh(seed, geo.rank[i], 91)
            nd = 1 + (k % 2) if P["drips"] >= 2 else (1 if P["drips"] >= 1 else 0)
            for d in range(nd):
                x = geo.cx[i] + rs(k, d, 1) * geo.w[i] * 0.3
                yb = geo.cy[i] + geo.h[i] * 0.4
                L = size * (0.3 + 1.4 * rr(k, d, 2)) * out_cubic(q)
                a = 1 - smooth(0.75, 1, q)
                out.post.append(("line", [(x, yb - size * 0.05), (x, yb + L)], text, max(1.0, size * 0.035), a))
                out.post.append(("circle", x, yb + L, size * 0.03, text, a))
    return out


def _is_dark(c):
    from kinetic_motion import _lum
    return _lum(c) < 0.45


# --- turn：字が背を向ける／一字だけ残って振り向く ---------------------------------------------------------

_TURN = {"mode": ("choice", ["away", "look_back"], "away"), "hold_frac": ("num", 0.1, 0.9, 0.55)}


@register("exit", "turn", _TURN)
def turn(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed, st = ctx.p, ctx.size, ctx.seed, ctx.step
    pal = ctx.pal
    if P["mode"] == "away":
        dk = mix(pal["bg"], (0, 0, 0), 0.72 if _is_dark(pal["bg"]) else 0.9)
        for i in range(n):
            q = clamp((p - geo.reading(i) * 0.4) / 0.6)
            if q <= 0:
                continue
            if q >= 1:
                out.g[i] = HIDE
                continue
            sx = math.cos(q * math.pi * 0.95)
            _gs(out, i, sx=0.04 if abs(sx) < 0.04 else sx, color=mix(pal["text"], dk, 0.35 + q * 0.5) if q > 0.5 else None, a=1 - smooth(0.6, 1, q), dy=q * size * 0.08)
        return out
    pick = hh(seed, 51) % max(n, 1)
    for k in range(n):
        j = (pick + k) % n
        u = geo.u[geo.order[j]]
        if KANJI(u) or (u and u[0].isascii() and u[0].isalpha()):
            pick = j
            break
    dirn = 1 if hh(seed, 52) & 1 else -1
    ac = ctx.accent()
    for i in range(n):
        if geo.rank[i] != pick:
            out.g[i] = GS(a=0.4) if p < 0.06 else HIDE
            continue
        if p >= 0.86:
            out.g[i] = HIDE
            continue
        q = in_out_sine(clamp((p - 0.12) / P["hold_frac"]))
        tw = rs(seed, st, 54) * 6 if rr(seed, st, 53) < 0.12 else 0.0
        _gs(out, i, rot=dirn * 24 * q + tw, s=1 + 0.16 * q, dx=rs(seed, st, 55) * size * 0.01 * q, color=ac if q > 0.3 else None)
    return out


# --- word_leave：語ごとの去り方（蹴り出し・一語ずつ消灯・詰めて消える・積んで落とす） --------------------------

_LEAVE = {"mode": ("choice", ["kick", "blink", "close_gap", "stack"], "kick"), "spread": ("num", 0.0, 0.8, 0.4), "tumble": ("num", 0.0, 180.0, 70.0),
          "tower_at": ("num", 0.2, 0.9, 0.62)}


@register("exit", "word_leave", _LEAVE)
def word_leave(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.nw
    p, size, seed, V = ctx.p, ctx.size, ctx.seed, ctx.geo.vert
    mode = P["mode"]
    if mode == "kick":
        sp = P["spread"] if n > 1 else 0.0
        for i in range(geo.n):
            j = geo.word_of[i]
            w = geo.words[j]
            q = stagger(p, j, n, sp)
            if q <= 0:
                continue
            if q >= 1:
                out.g[i] = HIDE
                continue
            up = 1 if j % 2 else -1
            e = in_cubic(q)
            th = up * P["tumble"] * e
            rx, ry = rot_v(geo.cx[i] - w["cx"], geo.cy[i] - w["cy"], th)
            _gs(out, i, dx=w["cx"] + rx - geo.cx[i] + up * size * 0.6 * e, dy=w["cy"] + ry - geo.cy[i] + up * ctx.H * 0.9 * e - up * size * 0.25 * bell(q * 2),
                rot=th, a=1 - in_quad(clamp((q - 0.45) / 0.55)))
        return out
    if mode == "blink":
        rev = (hh(seed, 73) & 1) == 1
        ac = ctx.accent()
        for i in range(geo.n):
            j0 = geo.word_of[i]
            j = n - 1 - j0 if rev else j0
            w = geo.words[j0]
            w0 = j / n if n > 1 else rr(seed, 74) * 0.6
            w1 = (j + 1) / n if n > 1 else w0 + 0.4
            if p >= w1 or p >= 0.999:
                out.g[i] = HIDE
                continue
            if p < w0:
                continue
            q = (p - w0) / (w1 - w0)
            s = 1 + 0.16 * bell(q * 1.4)
            _gs(out, i, s=s, dx=(geo.cx[i] - w["cx"]) * (s - 1), dy=(geo.cy[i] - w["cy"]) * (s - 1), color=ac if q > 0.25 else None, a=0.35 if q > 0.7 else 1.0)
        return out
    if mode == "close_gap":
        order = []
        a, b = 0, n - 1
        while a <= b:
            order.append(a)
            if b != a:
                order.append(b)
            a += 1
            b -= 1
        rank = [0] * n
        for r, j in enumerate(order):
            rank[j] = r
        c = [in_out_cubic(clamp(p * n - rank[j])) for j in range(n)]
        lo = lambda j: geo.words[j]["y0" if V else "x0"]
        hi = lambda j: geo.words[j]["y1" if V else "x1"]
        ctr = [0.0] * n
        for row, js in _word_lines(geo).items():
            m = len(js)
            wid = [hi(j) - lo(j) for j in js]
            gap = [lo(js[q + 1]) - hi(js[q]) if q < m - 1 else 0.0 for q in range(m)]

            def ccg(q):
                return gap[q] * (1 - max(c[js[q]], c[js[q + 1]])) if q < m - 1 else 0.0

            tot = sum(wid[q] * (1 - c[js[q]]) + ccg(q) for q in range(m))
            x = (lo(js[0]) + hi(js[m - 1])) / 2 - tot / 2
            for q in range(m):
                w = wid[q] * (1 - c[js[q]])
                ctr[js[q]] = x + w / 2
                x += w + ccg(q)
        for i in range(geo.n):
            j = geo.word_of[i]
            if c[j] >= 0.999:
                out.g[i] = HIDE
                continue
            s = 1 - c[j]
            wcn = (lo(j) + hi(j)) / 2
            along = geo.cy[i] if V else geo.cx[i]
            cross = geo.cx[i] if V else geo.cy[i]
            cc = geo.words[j]["cx"] if V else geo.words[j]["cy"]
            na = ctr[j] + (along - wcn) * s
            nc = cc + (cross - cc) * s
            if V:
                _gs(out, i, dx=nc - cross, dy=na - along, s=max(0.01, s))
            else:
                _gs(out, i, dx=na - along, dy=nc - cross, s=max(0.01, s))
        return out
    # stack：語が塔に積まれ、塔ごと落ちる
    T = P["tower_at"]
    for i in range(geo.n):
        j = geo.word_of[i]
        w = geo.words[j]
        q = in_out_cubic(clamp((p / T - j / max(1, n) * 0.7) / 0.3))
        h = (w["x1"] - w["x0"]) if V else max(1e-3, w["y1"] - w["y0"])
        tx = geo.bx - (j - (n - 1) / 2) * h * 1.05 if V else geo.bx
        ty = geo.by if V else geo.by - (j - (n - 1) / 2) * h * 1.05
        lh = None if V else (geo.y1 - geo.y0)
        hop = -bell(q) * (lh or h) * 0.8
        dx, dy = (tx - w["cx"]) * q, (ty - w["cy"]) * q + hop
        fall = clamp((p - T) / (1 - T))
        dy += in_quad(fall) * ctx.H * 1.2
        if fall >= 1:
            out.g[i] = HIDE
            continue
        _gs(out, i, dx=dx, dy=dy, rot=fall * (8 if j % 2 else -8), a=1 - smooth(0.8, 1, fall))
    return out


# --- zoom_into：1字へ突入する --------------------------------------------------------------------------

_ZOOMI = {"far": ("num", 2.0, 80.0, 34.0)}


@register("exit", "zoom_into", _ZOOMI)
def zoom_into(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p = ctx.p
    if not n:
        return out
    fi = next((i for i in geo.order if KANJI(geo.u[i])), geo.order[n // 2])
    one = n <= 1
    S = math.exp((p ** 1.7) * math.log(3 if one else P["far"]))
    if one:
        out.item.a = 1 - smooth(0.3, 1, p)
    else:
        e = in_out_cubic(p)
        ax, ay = getattr(ctx, "anchor", (ctx.W / 2, ctx.H / 2))
        out.item.dx = (ctx.W / 2 - (ax + geo.cx[fi])) * e
        out.item.dy = (ctx.H / 2 - (ay + geo.cy[fi])) * e
    fx, fy = geo.cx[fi], geo.cy[fi]
    for i in range(n):
        a = (1 - smooth(0.6, 1, p)) if i == fi else (1 - smooth(0.25, 0.7, p))
        if a <= 0.01:
            out.g[i] = HIDE
            continue
        _gs(out, i, s=S, dx=(geo.cx[i] - fx) * (S - 1), dy=(geo.cy[i] - fy) * (S - 1), a=a)
    return out


# --- fold：行が列に折れる（列が行に折れる） ----------------------------------------------------------------

_FOLD = {"fold_frac": ("num", 0.2, 0.8, 0.5), "fade_start": ("num", 0.1, 0.9, 0.36)}


@register("exit", "fold", _FOLD)
def fold(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, V, size = ctx.p, ctx.geo.vert, ctx.size
    e = in_out_cubic(clamp(p / P["fold_frac"]))
    f = clamp((p - P["fade_start"]) / 0.5)
    for L in geo.lines:
        js = L["js"]
        m = len(js)
        mid = (min((geo.cy if V else geo.cx)[i] for i in js) + max((geo.cy if V else geo.cx)[i] for i in js)) / 2
        for k, i in enumerate(js):
            if f >= 1:
                out.g[i] = HIDE
                continue
            pitch = min(1.02, (ctx.W if V else ctx.H) * 0.82 / max(1.0, m * geo.em[i]))
            off = (k - (m - 1) / 2) * pitch
            if V:
                dx, dy = off * geo.em[i], mid - geo.cy[i]
            else:
                dx, dy = mid - geo.cx[i], off * geo.em[i]
            drift = in_quad(f) * size * 0.25
            _gs(out, i, dx=dx * e - (drift if V else 0.0), dy=dy * e + (0.0 if V else drift), a=1 - in_quad(f))
    return out


# ===========================================================================
# 保持（amt＝量。入りの後に立ち上がり、退場で消える）

# 保持の拍の格子（direction の hold_grid・行の hold_beat）を読む意匠：原理 → 拍を読む mode。look の検査はここを呼ぶ（表は1か所）。
# ここに無い mode は拍を使わない（hold_beat を書いても効かない）ので、書けないことにする
# 位相を読む（格子の拍の頭・何拍目かを使う）＝hold_beat は "1"・"P0"・"P1"。速さだけを読む（拍の長さだけ。位相はカットの頭から数える）＝hold_beat は "1" だけ
BEAT_PHASE_MODES = {"word_motion": ("pulse", "lean"), "line_motion": ("tick",), "glyph_pick": ("key_pulse",)}
BEAT_SPEED_MODES = {"line_motion": ("track",), "glyph_pick": ("read_cursor",)}


def beat_reading(principle, params):
    """保持の意匠（原理と引数）が拍をどう読むか："phase"（位相を読む）／"speed"（速さだけ）／None（読まない）"""
    m = (params or {}).get("mode")
    if m in BEAT_PHASE_MODES.get(principle, ()):
        return "phase"
    if m in BEAT_SPEED_MODES.get(principle, ()):
        return "speed"
    return None


def reads_beat(principle, params):
    """保持の意匠（原理と引数）が拍を読むか（位相でも速さだけでも）"""
    return beat_reading(principle, params) is not None


_HEAD_DESCENT_MAX = 2.0      # 頭の字のインクがベースラインより下へこれ（px）を越えて出る段では、頭の語を傾けない


def _lean_foot(geo, out, A, idx, head_right):
    """beat_lean の斜めの支点を、字の中心でなく段のベースラインにする。motion_image は skew を 0.5度に丸め、字の画像の中心を支点に
    中心より下を右へ tan(skew)×距離 ずらす。同じ丸めの値で、ベースライン上の点が動かないよう dx を打ち消す。
    head_right＝各段の頭の語（最初の空白より前の字の全部）は、上の端が右へ出る向き（skew が負）にだけ傾け、右向きでないコマは 0。
    頭の字のインクがベースラインより _HEAD_DESCENT_MAX を越えて下に出る段では頭の語を傾けない。ほかの語は今の beat_lean と同じ向きと量"""
    if geo.vert:
        raise ValueError("beat_lean_foot は縦組みでは使えません（支点は横組みのベースライン）")
    if any(f is None for f in geo.foot):
        raise ValueError("beat_lean_foot：この行の字にベースラインの情報がありません（横組みの通常の組版の行だけで使えます）")
    for L in geo.lines:
        js = L["js"]
        base = max(geo.cy[i] + geo.foot[i] for i in js)        # 段のベースライン（行の座標）
        head = set()
        static = False
        if head_right:
            hd = geo.head_of(L)          # 段の頭の字（読む順で最初の空白でない字）。頭の語＝そこから最初の空白まで
            if hd is not None:
                for i in js[js.index(hd):]:
                    if geo.u[i].isspace():
                        break
                    head.add(i)
                static = geo.cy[hd] + geo.h[hd] / 2 > base + _HEAD_DESCENT_MAX
        for i in js:
            if geo.u[i].isspace():
                continue
            j = geo.word_of[i]
            sk = A * (1 if (j + idx) % 2 else -1)
            sk = round(sk / 0.5) * 0.5
            if i in head and (static or sk > 0):
                continue
            if sk == 0:
                continue
            _gs(out, i, skew=sk, dx=-math.tan(math.radians(sk)) * (base - geo.cy[i]))
    return out


_WM = {"mode": ("choice", ["pulse", "rock", "ride", "lean", "breath"], "pulse"), "amp": ("num", 0.0, 4.0, 1.0), "per": ("num", 0.2, 2.0, 0.52),
       "hz": ("num", 0.05, 3.0, 0.55), "anchor": ("choice", ["center", "head"], "center"),
       "pivot": ("choice", ["center", "foot"], "center"), "head_right": ("bool", False)}


@register("hold", "word_motion", _WM)
def word_motion(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.nw
    mode, amt, size, V = P["mode"], ctx.amt * P["amp"], ctx.size, ctx.geo.vert
    t = ctx.lt
    if n < 1 or amt <= 0:
        return out
    if mode == "pulse":
        per = P["per"]
        s0 = ctx.beat_since(per)
        cur = ctx.beat_idx(per) % n
        pulse = math.exp(-s0 * 4) * 0.14 * amt * MK
        if pulse < 0.002:
            return out
        w = geo.words[cur]
        for i in w["js"]:
            s = 1 + pulse
            _gs(out, i, s=s, dx=(geo.cx[i] - w["cx"]) * (s - 1), dy=(geo.cy[i] - w["cy"]) * (s - 1))
    elif mode == "rock":
        A = 4 * amt * MK * math.sin(t * math.tau * P["hz"])
        if abs(A) < 0.05:
            return out
        for i in range(geo.n):
            j = geo.word_of[i]
            w = geo.words[j]
            th = A * (-1 if j % 2 else 1) * (0.6 if n == 1 else 1.0)
            rx, ry = rot_v(geo.cx[i] - w["cx"], geo.cy[i] - w["cy"], th)
            _gs(out, i, dx=w["cx"] + rx - geo.cx[i], dy=w["cy"] + ry - geo.cy[i], rot=th)
    elif mode == "ride":
        A = size * 0.07 * amt * MK
        if A < 0.2:
            return out
        for i in range(geo.n):
            j = geo.word_of[i]
            w = geo.words[j]
            ph = t * 3.1 - j * 1.25
            off, th = A * math.sin(ph), math.cos(ph) * 3.5 * amt
            rx, ry = rot_v(geo.cx[i] - w["cx"], geo.cy[i] - w["cy"], th)
            if V:
                _gs(out, i, dx=w["cx"] + rx - geo.cx[i] + off, dy=w["cy"] + ry - geo.cy[i], rot=th)
            else:
                _gs(out, i, dx=w["cx"] + rx - geo.cx[i], dy=w["cy"] + ry - geo.cy[i] + off, rot=th)
    elif mode == "lean":
        per = 0.55
        s0, idx = ctx.beat_since(per), ctx.beat_idx(per)
        A = 18 * amt * MK * math.exp(-s0 * 4.5) * math.cos(s0 * 15)
        if abs(A) < 0.1:
            return out
        if P["pivot"] == "foot":
            return _lean_foot(geo, out, A, idx, P["head_right"])
        for i in range(geo.n):
            j = geo.word_of[i]
            _gs(out, i, skew=A * (1 if (j + idx) % 2 else -1))
    else:   # breath：語のあいだが息をする
        if n < 2:
            return out
        A = size * 0.16 * amt * MK * (0.5 - 0.5 * math.cos(t * math.tau * 0.4))
        if A < 0.2:
            return out
        if P["anchor"] == "head":
            # 段の頭を固定して後ろへだけ広がる。q＝その段で、その字より前にある空白の字の数（段ごとに数え直す。
            # 空白で区切った語が単位＝アポストロフィ・読点は前の語と同じ q で、縮約の語は裂けない）
            for L in geo.lines:
                q = 0
                hd = geo.head_of(L)
                for i in L["js"]:
                    if hd is None or i < hd:
                        continue          # 段の頭より前（先頭の空白）は数えない
                    if (geo.u[i] or "").isspace():
                        q += 1
                        continue
                    if q:
                        _gs(out, i, **({"dy": q * A} if V else {"dx": q * A}))
            return out
        for i in range(geo.n):
            j = geo.word_of[i]
            o = (j - (n - 1) / 2) * A
            _gs(out, i, **({"dy": o} if V else {"dx": o}))
    return out


_LM = {"mode": ("choice", ["tick", "track", "light"], "tick"), "amp": ("num", 0.0, 4.0, 1.0), "per": ("num", 0.2, 2.0, 0.5)}


@register("hold", "line_motion", _LM)
def line_motion(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    mode, amt, size, V = P["mode"], ctx.amt * P["amp"], ctx.size, ctx.geo.vert
    if amt <= 0 or not n:
        return out
    if mode == "tick":
        per = P["per"]
        s0, idx = ctx.beat_since(per), ctx.beat_idx(per)
        d = size * 0.05 * amt * MK
        if d < 0.2:
            return out
        frm = 1 if idx % 2 else -1
        e = out_back(clamp(s0 / 0.09), 2.6)
        x = lerp(-frm, frm, e) * d
        if V:
            out.item.dy += x
        else:
            out.item.dx += x
    elif mode == "track":
        if n < 2:
            return out
        ln = max(0.25, ctx.beat[2]) if ctx.beat is not None else 0.55
        t = ctx.lt / ln
        k = int(math.floor(t))
        f = t - k
        lv = [0, 1, 2, 1]
        v = lerp(lv[k % 4], lv[(k + 1) % 4], out_expo(clamp((f - 0.85) / 0.15)))
        tr = v * 0.05 * amt * min(1.2, 1.0) * size
        for L in geo.lines:
            js = L["js"]
            m = len(js)
            for q, i in enumerate(js):
                o = (q - (m - 1) / 2) * tr
                _gs(out, i, **({"dy": o} if V else {"dx": o}))
    else:   # light：切れかけの灯
        seed, st = ctx.seed, ctx.step
        k = amt * 1.0
        lvl = 0.9 + 0.1 * rr(seed, st, 131)
        if rr(seed, st >> 1, 132) < 0.09 * k:
            lvl = 0.08 if rr(seed, st, 133) < 0.5 else 0.35
        elif rr(seed, st, 134) < 0.05 * k:
            lvl = 0.5
        a = 1 - (1 - lvl) * min(1.0, k)
        out.item.a = a
        if a < 0.6:
            out.item.color = mix(ctx.pal["text"], ctx.pal["bg"], 0.3)
    return out


_GP = {"mode": ("choice", ["key_pulse", "read_cursor", "outline", "twitch", "stare", "lag"], "key_pulse"), "amp": ("num", 0.0, 4.0, 1.0),
       "chance": ("num", 0.0, 1.0, 0.28), "skip_head": ("bool", False)}


@register("hold", "glyph_pick", _GP)
def glyph_pick(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    mode, amt, size, V = P["mode"], ctx.amt * P["amp"], ctx.size, ctx.geo.vert
    seed, st = ctx.seed, ctx.step
    if amt <= 0 or not n:
        return out
    if mode == "key_pulse":
        b = ctx.beat
        pulse = math.exp(-b[0] / max(0.12, b[2] * 0.35)) if b is not None else (0.5 + 0.5 * math.sin(ctx.lt * math.tau * 0.95)) ** 4
        k = 0.1 * amt * pulse
        if k < 0.002:
            return out
        if n == 1:
            if KANJI(geo.u[0]):
                _gs(out, 0, s=1 + k * 0.7)
            return out
        _gs(out, geo.key, s=1 + k)
    elif mode == "read_cursor":
        if amt < 0.3:
            return out
        lift = size * 0.07
        rate = 1 / max(0.2, ctx.beat[2]) if ctx.beat is not None else 4.0
        pos = int(math.floor(ctx.lt * rate)) % (n + 2)
        frac = (ctx.lt * rate) % 1
        up = out_cubic(clamp(frac * 4)) * (1 - in_cubic(clamp((frac - 0.6) / 0.4)))
        if pos < n:
            i = geo.order[pos]
            _gs(out, i, color=ctx.accent(), **({"dx": lift * up} if V else {"dy": -lift * up}))
    elif mode == "outline":
        s2 = st >> 1
        if rr(seed, s2, 41) > P["chance"] * amt * 1.0:
            return out
        pick = hh(seed, s2, 42) % n
        two = hh(seed, s2, 44) % n if (n > 3 and rr(seed, s2, 43) < 0.3) else -1
        for r in (pick, two):
            if r >= 0:
                _gs(out, geo.order[r], outline=True)
    elif mode == "twitch":
        k = amt * 1.0
        if k < 0.02 or rr(seed, st, 101) > 0.07 * k:
            return out
        whole = rr(seed, st, 102) < 0.25
        target = hh(seed, st, 103) % n
        for i in range(n):
            if not whole and geo.rank[i] != target:
                continue
            _gs(out, i, dx=rs(seed, st, 104) * size * 0.22 * k, dy=rs(seed, st, 105) * size * 0.14 * k, rot=rs(seed, st, 106) * 28 * k,
                s=1 + rr(seed, st, 107) * 0.12 * k)
    elif mode == "stare":
        k = amt * 1.0
        per, t = 2.0, ctx.lt - 0.3
        if t <= 0:
            return out
        cyc = int(math.floor(t / per))
        u = (t - cyc * per) / per
        cand = geo.order
        if P["skip_head"]:
            # 各段の最初の字は選ばない（行の頭の字は回らない・大きくならない＝頭の字の足と左の縁が動かない）。候補が無ければ見返さない
            heads = {geo.head_of(L) for L in geo.lines} - {None}
            cand = [i for i in geo.order if i not in heads]
            if not cand:
                return out
        target = hh(seed, cyc, 111) % len(cand)
        q = in_out_sine(u / 0.6) if u < 0.6 else 1.0 if u < 0.85 else 1 - out_expo((u - 0.85) / 0.15)
        dirn = 1 if hh(seed, cyc, 112) & 1 else -1
        i = cand[target]
        _gs(out, i, rot=dirn * 22 * q * k, s=1 + 0.12 * q * k, dy=-geo.em[i] * 0.04 * q * k)
    else:   # lag：一字だけ揺れが遅れる
        k = amt * 1.0
        late = hh(seed, 121) % n

        def sw(tt):
            return (noise1(tt * 0.9, seed) * size * 0.1 * k, noise1(tt * 0.7 + 5, seed + 1) * size * 0.06 * k, noise1(tt * 0.5 + 9, seed + 2) * 4 * k)

        a, b = sw(ctx.lt), sw(ctx.lt - 0.75)
        for i in range(n):
            v = b if geo.rank[i] == late else a
            _gs(out, i, dx=v[0], dy=v[1], rot=v[2])
    return out


# ===========================================================================
# 計画の例として足したもの（入り 2・退場 5）：字を小片に割る入り、吸い込み、行を切り口ごとに割る退場

# --- pieces：字を格子の小片に割る入り（分解→集合・一画ずつ） ----------------------------------------------

_PIECES = {"mode": ("choice", ["assemble", "sweep"], "assemble"), "grid": ("num", 2.0, 10.0, 5.0), "spread_em": ("num", 0.5, 8.0, 3.5),
           "start_frac": ("num", 0.0, 0.8, 0.45), "len_frac": ("num", 0.2, 1.0, 0.62), "stagger": ("num", 0.0, 0.8, 0.6),
           "pop": ("num", 1.0, 2.0, 1.3), "w_diag": ("num", 0.0, 1.0, 0.38)}


@register("enter", "pieces", _PIECES)
def pieces_in(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed = ctx.p, ctx.size, ctx.seed
    g = int(P["grid"])
    for i in range(n):
        ci = geo.rank[i]
        if P["mode"] == "assemble":
            spread = size * P["spread_em"]
            dur_s = ctx.dur

            def fn(cx, cy, pi, pj, ci=ci, spread=spread):
                d = rr(seed, ci, pj * g + pi, 1) * P["start_frac"]
                x = (p - d) / P["len_frac"]
                if x < 0:
                    return None
                e = out_expo(x)
                k = 1 - e
                if k <= 0.0005:
                    return "id"
                ang = rr(seed, ci, pj * g + pi, 2) * math.tau
                dist = spread * (0.35 + 0.65 * rr(seed, ci, pj * g + pi, 3))
                return (math.cos(ang) * dist * k, math.sin(ang) * dist * k, rs(seed, ci, pj * g + pi, 4) * 190 * k,
                        1 + (lerp(0.4, 2.1, rr(seed, ci, pj * g + pi, 5)) - 1) * k, 1 + (lerp(0.4, 2.1, rr(seed, ci, pj * g + pi, 5)) - 1) * k, 1.0)
        else:
            gq = clamp((p - (ci / (n - 1) if n > 1 else 0.0) * (P["stagger"] if n > 1 else 0.0)) / (1 - (P["stagger"] if n > 1 else 0.0)))

            def fn(cx, cy, pi, pj, gq=gq):
                kp = clamp((cy + 0.5) * (1 - P["w_diag"]) + (cx + 0.5) * P["w_diag"])
                u = clamp((gq - kp * 0.72) / 0.28)
                if u <= 0:
                    return None
                if u >= 1:
                    return "id"
                s = lerp(P["pop"], 1, out_back(u, 1.8))
                return (0.0, -(1 - out_cubic(u)) * size * 0.04, 0.0, s, s, clamp(u * 3))

        gs = GS()
        gs.pieces = (g, g, fn)
        out.g[i] = gs
    return out


# --- suck：吸い込む（渦で中心へ／一点へ伸びながら） -------------------------------------------------------

_SUCK = {"mode": ("choice", ["collapse", "vacuum"], "collapse"), "turn": ("num", 0.0, 720.0, 140.0), "turn_in": ("num", 0.0, 720.0, 220.0),
         "shrink": ("num", 0.0, 1.0, 0.94), "stretch": ("num", 0.0, 3.0, 1.8)}


@register("exit", "suck", _SUCK)
def suck(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed, V = ctx.p, ctx.size, ctx.seed, ctx.geo.vert
    if P["mode"] == "collapse":
        dirn = 1 if hh(seed, 2) & 1 else -1
        r = 1 - in_quad(p)
        t = in_quad(p)
        sc = max(0.02, 1 - t * P["shrink"])
        R = max(1.0, math.hypot(geo.x1 - geo.x0, geo.y1 - geo.y0) * 0.5)
        for i in range(n):
            px, py = geo.cx[i] - geo.bx, geo.cy[i] - geo.by
            phi = dirn * t * (P["turn"] + P["turn_in"] * (1 - clamp(math.hypot(px, py) / R)))
            rx, ry = rot_v(px, py, phi)
            _gs(out, i, dx=rx * r - px, dy=ry * r - py, rot=phi, s=sc)
        out.item.a = 1 - smooth(0.8, 1, p)
        return out
    # vacuum：行の端の先の一点へ、近い字から順に、進む向きへ伸びながら吸われる
    rev = bool(hh(seed, 61) & 1)
    acc = ctx.accent()
    tx, ty = (geo.bx, (geo.y0 - size * 0.8) if rev else (geo.y1 + size * 0.8)) if V else (((geo.x0 - size * 0.8) if rev else (geo.x1 + size * 0.8)), geo.by)
    dds = [math.hypot(tx - geo.cx[i], ty - geo.cy[i]) for i in range(n)]
    dm = max([1.0] + dds)
    arrived = 0
    for i in range(n):
        vx, vy, dd = tx - geo.cx[i], ty - geo.cy[i], dds[i]
        k = clamp((dd - size * 0.8) / max(1.0, dm - size * 0.8))
        q = clamp((p - k * 0.5) / 0.5)
        if q >= 0.94:
            arrived += 1
        if q <= 0:
            continue
        if q >= 0.94:
            out.g[i] = HIDE
            continue
        e = min(1.0, in_quad(q / 0.94))
        bend = rs(seed, geo.rank[i], 63) * dd * 0.1 * math.sin(math.pi * e)
        nx, ny = -vy / max(1.0, dd), vx / max(1.0, dd)
        st = min(P["stretch"], 3 * q * q)
        along, across = 1 + st, 1 - 0.3 * st / max(P["stretch"], 1e-6)
        _gs(out, i, dx=vx * e + nx * bend, dy=vy * e + ny * bend, s=1 - 0.8 * e, sx=(1.0 if V else along) * (across if V else 1.0), sy=(along if V else across))
    fr = arrived / max(n, 1)
    pulse = 1 + 0.25 * math.sin(p * 40) * (1 - p)
    R = size * (0.05 + 0.09 * fr) * pulse * (1 - smooth(0.9, 1, p))
    if R > 0.3:
        out.post.append(("circle", tx, ty, R, acc, 1.0))
    ring = clamp((p - 0.86) / 0.14)
    if 0 < ring < 1:
        out.post.append(("ring", tx, ty, size * (0.15 + 0.5 * out_cubic(ring)), acc, max(1.0, size * 0.03 * (1 - ring)), 1 - ring))
    return out


# --- slices：描いた行を切り口ごとの片に割って動かす（溶ける・剥がれる・破り捨てる） ------------------------------

_SLICE = {"mode": ("choice", ["melt", "peel", "tear"], "melt"), "bands_per_em": ("num", 2.0, 12.0, 6.6), "drip": ("num", 0.0, 3.0, 1.3), "stretch": ("num", 0.0, 2.0, 0.8),
          "fold_at": ("num", 0.3, 0.95, 0.74), "turn_deg": ("num", 0.0, 90.0, 40.0), "open_deg": ("num", 0.0, 30.0, 7.0)}


@register("exit", "slices", _SLICE)
def slices(ctx, P):
    geo, out, n = ctx.geo, ctx.new(), ctx.geo.n
    p, size, seed, V = ctx.p, ctx.size, ctx.seed, ctx.geo.vert
    pad = size * 0.35
    if P["mode"] == "melt":
        e = in_quad(p)
        sxs, sys_ = 1 - 0.05 * p, 1 + P["stretch"] * in_quad(p)
        ax, ay = geo.bx, geo.y0                   # 上端を止めて、下へ伸びる
        for i in range(n):
            _gs(out, i, dx=(geo.cx[i] - ax) * (sxs - 1), dy=(geo.cy[i] - ay) * (sys_ - 1), sx=sxs, sy=sys_)
        x0, x1 = geo.x0 - pad, geo.x1 + pad
        w = x1 - x0
        nb = int(max(4, min(16, round(w / (size * (1.0 / P["bands_per_em"]))))))
        bands = []
        for k in range(nb):
            drip = 0.5 + 0.5 * noise1(k * 0.6, seed)
            spike = rr(seed, k, 312) if rr(seed, k, 311) < 0.3 else 0.0
            bands.append({"kind": "band", "x0": x0 + k * w / nb, "x1": x0 + (k + 1) * w / nb + 0.6, "dx": 0.0, "dy": e * size * (0.1 + P["drip"] * drip + 1.1 * spike)})
        out.slices = bands
        out.item.color = mix(ctx.pal["text"], ctx.accent(), smooth(0.3, 0.9, p) * 0.45)
        out.item.a = 1 - smooth(0.55, 1, p)
        return out
    if P["mode"] == "tear":
        b = (geo.x0 - size * 0.3, geo.y0 - size * 0.3, geo.x1 + size * 0.3, geo.y1 + size * 0.3)
        mid = (b[1] + b[3]) / 2 if V else (b[0] + b[2]) / 2
        a0, a1 = (b[0], b[2]) if V else (b[1], b[3])
        K = int(clamp(math.ceil((a1 - a0) / (size * 0.08)), 6, 48))
        jag = []
        for k in range(K + 1):
            t = lerp(a0, a1, k / K)
            off = rs(seed, k, 331) * size * 0.05 + noise1(k * 0.35, seed + 5) * size * 0.16
            jag.append((t, mid + off) if V else (mid + off, t))
        if V:
            polyA = [(b[0], b[1] - size)] + jag + [(b[2], b[1] - size)]
            polyB = [(b[0], b[3] + size)] + jag + [(b[2], b[3] + size)]
        else:
            polyA = [(b[0] - size, b[1])] + jag + [(b[0] - size, b[3])]
            polyB = [(b[2] + size, b[1])] + jag + [(b[2] + size, b[3])]
        piv = jag[-1]
        o = out_cubic(clamp(p / 0.32))
        v = clamp((p - 0.26) / 0.74)
        th = P["open_deg"] * o + P["turn_deg"] * v * v
        fall = ctx.H * 1.1 * v * v
        side = size * 1.6 * v
        a = 1 - smooth(0.82, 1, p)
        sl = []
        for sgn, poly in ((-1, polyA), (1, polyB)):
            if V:
                dx_, dy_ = sgn * side * 0.35 - side * 0.4, fall + sgn * size * 0.3 * v
                rot = -sgn * th
            else:
                dx_, dy_ = sgn * side, fall * (1.0 if sgn < 0 else 0.85)
                rot = sgn * th
            sl.append({"kind": "poly", "pts": poly, "dx": dx_, "dy": dy_, "rot": rot, "pivot": piv, "a": a})
        out.slices = sl
        return out
    # peel：折り目の線が斜めに行を横切り、剥がれた側が裏返って（裏の色で）めくれ、飛んでいく
    v = (hh(seed, 311) >> 5) & 3
    nx, ny = [0.83, -0.83, 0.83, -0.83][v], [0.56, 0.56, -0.56, -0.56][v]
    bx0, by0, bx1, by1 = geo.x0 - size * 0.06, geo.y0 - size * 0.06, geo.x1 + size * 0.06, geo.y1 + size * 0.06
    us = [c[0] * nx + c[1] * ny for c in ((bx0, by0), (bx1, by0), (bx0, by1), (bx1, by1))]
    u0, u1 = min(us), max(us)
    PE = P["fold_at"]
    f = clamp(p / PE)
    fly = clamp((p - PE) / (1 - PE))
    s_ = lerp(u0, u1, 0.1 * f + 0.9 * f * f * (3 - 2 * f))
    back = mix(mix(ctx.pal["text"], ctx.pal["bg"], 0.5), ctx.accent(), 0.18)
    sl = []
    if f < 1:
        sl.append({"kind": "half", "n": (nx, ny), "s": s_, "dx": 0.0, "dy": 0.0, "rot": 0.0, "a": 1.0})
    fa = 1 - in_quad(fly)
    if fa > 0.01:
        lift = size * (0.05 + 0.1 * f)
        flap = {"kind": "half", "n": (nx, ny), "s": s_, "mirror": (nx, ny, s_), "dx": nx * lift, "dy": ny * lift, "rot": 0.0, "a": fa, "tint": (back, 1.0), "keep_after": fly <= 0}
        if fly > 0:
            m = size * 2.2 * fly * fly
            flap["dx"], flap["dy"] = nx * m, ny * m - size * 1.2 * fly
        sl.append(flap)
    out.slices = sl
    out.g = [HIDE] * n if False else out.g
    return out
