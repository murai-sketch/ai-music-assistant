# -*- coding: utf-8 -*-
"""
kinetic_scene_p.py
動きつき構図（scene 群の kind: motion）の原理 14 件。行を語に分け、語の時刻ごとに積む・回す・入れ替える・潜る・流す・落とす・切る・巡る・転がす・組み替える。
SceneEnv（kinetic_scene.py）の text / text_aff で描く。公開されているアプリの部品を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。
"""

import math

import kinetic_deco as kd
from kinetic_deco import bell, clamp, in_cubic, in_out_cubic, in_out_sine, lerp, out_back, out_cubic, out_expo, register
from kinetic_scene import DEG, TAU, aff, flow_units, rot_v, sprg

FLAT = None


def _pick(env, key, options):
    return options[env.h(key) % len(options)]


def _smooth(a, b, x):
    t = clamp((x - a) / (b - a)) if b != a else (1.0 if x >= b else 0.0)
    return t * t * (3 - 2 * t)


# ---------------------------------------------------------------------------
# 1 積み上げ：語が時刻ごとに画面中央へ叩き込まれ、前の語を押し上げて積まれていく

@register("scene", "slam_stack", {})
def slam_stack(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    units = env.units(6 if env.port else 5, 2)
    n = len(units)
    ts = env.onsets(n, 0.42, 0.32)
    al = _pick(env, "align", ["center", "center", "left", "right"])
    frm = _pick(env, "from", ["scale", "scale", "drop", "side"])
    acc_i = env.h("acc") % 6
    tilt = (env.rr(2, 4, "tilt") * (1 if env.r("ts") < 0.5 else -1)) if env.r("tilt?") < 0.35 else 0.0
    rule = env.r("rule") < 0.55
    ms = [env.em(t, track=0.02) for t in units]
    max_w = W * (0.8 if tilt else 0.86)
    Hb = H * (0.66 if env.port else 0.8)
    cap = min(H * 0.34, W * 0.44)
    gap = 0.08

    def lay(k):
        w = max_w
        sizes = []
        for _ in range(5):
            sizes = [min(w / m, cap) for m in ms[:k]]
            lo = min(sizes) * 2.2
            sizes = [min(s, lo) for s in sizes]
            S = sum(sizes) + gap * sizes[0] * (k - 1)
            if S <= Hb:
                break
            w *= Hb / S
        g = gap * sizes[0]
        tot = sum(sizes) + g * (k - 1)
        y = -tot / 2
        ys = []
        for s in sizes:
            ys.append(y + s / 2)
            y += s + g
        sw = max(s * m for s, m in zip(sizes, ms[:k]))
        return sizes, ys, sw

    k = env.cur_idx(ts, lt) + 1
    if k <= 0:
        return
    A = lay(k)
    B = lay(k - 1) if k > 1 else A
    e = out_expo((lt - ts[k - 1]) / 0.34)
    sw = lerp(B[2], A[2], e)
    cx, cy = W / 2, H / 2
    out = env.out()
    accc = env.acc_on()
    for i in range(k):
        fresh = i == k - 1
        size = A[0][i] if fresh else lerp(B[0][i], A[0][i], e)
        y = A[1][i] if fresh else lerp(B[1][i], A[1][i], e)
        x = -sw / 2 if al == "left" else sw / 2 if al == "right" else 0.0
        rot, alpha = 0.0, 1.0
        q = (lt - ts[i]) / 0.24
        if q < 1:
            f = 1 - out_expo(clamp(q))
            if frm == "scale":
                size *= 1 + 1.6 * f
                alpha = clamp(q * 5)
                rot = f * 8 * (1 if i % 2 else -1)
            elif frm == "drop":
                y -= H * 0.7 * (1 - clamp(q)) ** 2
            else:
                x += (1 if i % 2 else -1) * W * 0.9 * f
        land = lt - ts[k - 1] - 0.12
        if not fresh and k > 1 and land > 0 and land < 0.6:
            y += A[0][k - 1] * 0.07 * sprg(land, 9, 26)
        px, py = cx + x, cy + y
        if tilt:
            rx, ry = rot_v(x, y, tilt)
            px, py = cx + rx, cy + ry
            rot += tilt
        r = env.text(units[i], px, py, size, rot=rot, alpha=alpha * out, color=accc if (n > 1 and i == acc_i % n) else env.fg, track=0.02,
                     align="left" if al == "left" else "right" if al == "right" else "c")
        if rule and r and not tilt and i < k - 1:
            lw = max(2, u * 0.003)
            gy = py + size * 0.5 + A[0][0] * gap * 0.5
            w0 = cx - sw / 2
            re = out_expo((lt - ts[i + 1] - 0.05) / 0.35) * out
            if re > 0:
                env.line([(w0, gy), (w0 + sw * re, gy)], env.sub, lw, 0.8)


# ---------------------------------------------------------------------------
# 2 直角ターン：語が90度ずつ曲がる階段状に連なり、カメラが語ごとに回って追う

@register("scene", "quarter_turn", {"overview": ("bool", True)})
def quarter_turn(env, P):
    W, H, lt = env.W, env.H, env.lt
    units = env.units(4, 2)
    n = len(units)
    ts = env.onsets(n, 0.46, 0.5)
    sgn = 1 if env.r("sgn") < 0.5 else -1
    acc_i = env.h("acc") % 4
    joint = env.r("joint") < 0.6
    L = [env.em(t, track=0.03) for t in units]
    last_adv = [env.em((t.strip() or "字")[-1], track=0) for t in units]
    ch = []
    sx0 = sy0 = a = 0.0
    for i in range(n):
        if i > 0:
            pd = rot_v(1, 0, a)
            na = a + 90 * sgn * (1 if i % 2 else -1)
            nd = rot_v(1, 0, na)
            pe = ch[i - 1]
            sx0 = pe["ex"] - pd[0] * last_adv[i - 1] * 0.5 + nd[0] * 0.62
            sy0 = pe["ey"] - pd[1] * last_adv[i - 1] * 0.5 + nd[1] * 0.62
            a = na
        d = rot_v(1, 0, a)
        ch.append({"a": a, "cx": sx0 + d[0] * L[i] / 2, "cy": sy0 + d[1] * L[i] / 2, "ex": sx0 + d[0] * L[i], "ey": sy0 + d[1] * L[i]})

    def zW(i):
        return min(W * 0.76 / L[i], H * 0.3, W * 0.42)

    cams = [{"r": -g["a"], "x": g["cx"], "y": g["cy"], "z": zW(i)} for i, g in enumerate(ch)]
    x0 = y0 = 1e9
    x1 = y1 = -1e9
    for i, g in enumerate(ch):
        hw, hh = L[i] / 2, 0.55
        v = abs(g["a"] % 180) > 45
        w2, h2 = (hh, hw) if v else (hw, hh)
        x0, x1 = min(x0, g["cx"] - w2), max(x1, g["cx"] + w2)
        y0, y1 = min(y0, g["cy"] - h2), max(y1, g["cy"] + h2)
    ov = {"r": 0.0, "x": (x0 + x1) / 2, "y": (y0 + y1) / 2, "z": min(W * 0.84 / (x1 - x0), H * 0.78 / (y1 - y0), H * 0.3)}
    k = env.cur_idx(ts, lt)
    if k < 0:
        return
    out_dur = 0.25
    t_ov = min(ts[-1] + 0.62, max(ts[-1] + 0.3, env.dur - out_dur - 0.55))
    A = cams[max(0, k - 1)]
    B = cams[k]
    e = in_out_cubic((lt - ts[k]) / 0.36) if k > 0 else 1.0
    if P.overview and lt >= t_ov:
        A, B, e = cams[-1], ov, in_out_cubic((lt - t_ov) / 0.5)
    dip = 1 - 0.22 * bell(e) * (0 if A is B else 1)
    cam = {"r": lerp(A["r"], B["r"], e), "x": lerp(A["x"], B["x"], e), "y": lerp(A["y"], B["y"], e),
           "z": math.exp(lerp(math.log(A["z"]), math.log(B["z"]), e)) * dip}
    out = env.out()
    for i in range(k + 1):
        g = ch[i]
        dx, dy = rot_v(g["cx"] - cam["x"], g["cy"] - cam["y"], cam["r"])
        q = clamp((lt - ts[i]) / 0.22)
        pop = 1.0 if i == 0 else lerp(0.3, 1, out_back(q, 2.2))
        env.text(units[i], W / 2 + dx * cam["z"], H / 2 + dy * cam["z"], cam["z"] * pop, rot=g["a"] + cam["r"], track=0.03,
                 color=env.acc_on() if i == acc_i % n else env.fg, alpha=(1.0 if i == 0 else clamp(q * 4)) * out)
        if joint and i > 0:
            pg = ch[i - 1]
            pd = rot_v(1, 0, pg["a"])
            jx, jy = pg["ex"] + pd[0] * 0.35, pg["ey"] + pd[1] * 0.35
            ex, ey = rot_v(jx - cam["x"], jy - cam["y"], cam["r"])
            s = cam["z"] * 0.16 * out_back(clamp(q * 1.3), 2) * out
            if s > 0.5:
                cxx, cyy = W / 2 + ex * cam["z"], H / 2 + ey * cam["z"]
                an = (cam["r"] + 45) * DEG
                pts = [(cxx + (sx * math.cos(an) - sy * math.sin(an)) * s / 2, cyy + (sx * math.sin(an) + sy * math.cos(an)) * s / 2) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
                env.poly(pts, env.acc, 1.0)


# ---------------------------------------------------------------------------
# 3 入れ替わり：画面中央で語が次々に入れ替わり、最後に全部が行の形に整列する

@register("scene", "swap_center", {})
def swap_center(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    units = env.units(6, 2)
    n = len(units)
    ts = env.onsets(n, 0.4, 0.36)
    mode = _pick(env, "mode", ["roll", "punch", "slide", "roll"])
    ticks = env.r("ticks") < 0.7
    acc_alt = env.r("acc") < 0.5
    big = [min(env.fit_size(t, W * 0.8, H * 0.4, track=0.02), H * 0.34, W * 0.6) for t in units]
    F = flow_units(env, units, env.font2, W * 0.84, H * (0.46 if env.port else 0.34), max_size=H * (0.13 if env.port else 0.2), track=0.03)
    t_r = ts[-1] + 0.5
    lim = env.dur - 0.25 - 0.4
    if t_r > lim:
        t_r = max(ts[-1] + 0.18, lim)
    k = env.cur_idx(ts, lt)
    if k < 0:
        return
    cx, cy = W / 2, H / 2
    out = env.out()
    accc = env.acc_on()
    if lt < t_r:
        e = out_expo((lt - ts[k]) / 0.26) if k > 0 else 1.0

        def draw(i, q, old):
            s0 = big[i]
            x, y, size, sy, alpha = cx, cy, s0, 1.0, 1.0
            if mode == "roll":
                d = s0 * 1.05 * (-q if old else (1 - q))
                y += d
                sy = 1 - q if old else q
            elif mode == "punch":
                size = s0 * (lerp(1, 0.45, q) if old else lerp(1.9, 1, q))
                alpha = 1 - q if old else clamp(q * 3)
            else:
                x += (-q if old else 1 - out_back(q, 1.3)) * W * 0.7
                alpha = 1 - q * q if old else 1.0
            if sy < 0.02 or alpha < 0.01:
                return
            env.text(units[i], x, y, size, sy=sy, track=0.02, alpha=alpha * out, color=accc if (acc_alt and i % 2) else env.fg)

        if k > 0 and e < 1:
            draw(k - 1, e, True)
        draw(k, e, False)
        if ticks and n > 1:
            tw, th = u * 0.035, max(3, u * 0.006)
            gx = tw * 1.5
            y = min(H * 0.9, cy + big[k] * 0.5 + u * 0.08)
            for i in range(n):
                x = cx + (i - (n - 1) / 2) * gx - tw / 2
                on = i <= k
                env.fill_rect(x, y, tw, th, accc if on else env.sub, (1 if on else 0.4) * out * clamp(lt / 0.2))
        return
    for i in range(n):
        last = i == n - 1
        q = out_expo((lt - t_r - (0 if last else 0.05 + i * 0.035)) / 0.42)
        p = F["pos"][i]
        size = lerp(big[i], F["size"], q) if last else F["size"] * lerp(0.3, 1, q)
        env.text(units[i], lerp(cx, cx + p["x"], q), lerp(cy, cy + p["y"], q), size, font=(env.font2 if (not last or q > 0.5) else env.font),
                 track=lerp(0.02, 0.03, q) if last else 0.03, alpha=(1.0 if last else clamp(q * 2.5)) * out,
                 color=accc if (acc_alt and i % 2) else env.fg)


# ---------------------------------------------------------------------------
# 4 文字へ潜る：前の語が焦点の字を中心に膨らんで画面を呑み、新しい語が奥から現れる

@register("scene", "zoom_dive", {"caption": ("bool", True)})
def zoom_dive(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    units = env.units(5, 2)
    n = len(units)
    ts = env.onsets(n, 0.5, 0.55)
    k = env.cur_idx(ts, lt)
    if k < 0:
        return
    acc_alt = env.r("acc") < 0.5

    def size(i):
        return min(env.fit_size(units[i], W * 0.78, H * 0.4, track=0.02), H * 0.34, W * 0.6)

    def focus(i):
        t = units[i].strip()
        idx = next((j for j, c in enumerate(t) if "一" <= c <= "鿿"), len(t) // 2)
        pre = env.em(t[:idx], track=0.02) if idx else 0.0
        gw = env.em(t[idx:idx + 1], track=0.02)
        tot = env.em(t, track=0.02)
        return pre + gw / 2 - tot / 2

    cx, cy = W / 2, H / 2
    accc = env.acc_on()
    out = env.out()
    T = 0.42
    if k > 0:
        e = clamp((lt - ts[k]) / T)
        if e < 1:
            i = k - 1
            s0 = size(i)
            fx = focus(i)
            px = lerp(cx + fx * s0, cx, in_out_cubic(e))
            py = cy
            s = math.exp(e ** 1.6 * math.log(36))
            env.text(units[i], px - fx * s0 * s, py, s0 * s, track=0.02, alpha=(1 - _smooth(0.55, 1, e)) * out, color=accc if (acc_alt and i % 2) else env.fg)
    s1 = size(k)
    q = out_expo((lt - ts[k] - T * 0.35) / 0.45) if k > 0 else 1.0
    bbox = None
    if q > 0.001:
        bbox = env.text(units[k], cx, cy, s1 * lerp(0.03, 1, q), track=0.02, alpha=clamp(q * 3) * out, color=accc if (acc_alt and k % 2) else env.fg)
    if P.caption and n > 1 and k == n - 1 and bbox:
        a = out_cubic((lt - ts[k] - 0.55) / 0.35) * out
        if a > 0.01:
            t = env.flat()
            fs = min(clamp(u * 0.034, 14, 40), env.fit_size(t, W * 0.8, H * 0.1, font=env.body, track=0.18))
            yy = min(H * 0.92, bbox[3] + fs * 1.6)
            env.text(t, cx, yy, fs, font=env.body, track=0.18, color=env.sub, alpha=a)
            w = env.measure(t, fs, env.body, 0.18)[0] * a
            env.line([(cx - w / 2, yy - fs * 1.1), (cx + w / 2, yy - fs * 1.1)], env.sub, max(1, u * 0.002), 0.6)


# ---------------------------------------------------------------------------
# 5 流れて整列：字が波の軌跡で流れ込み、行の中ほどで止まって、格子の升目に整列する

@register("scene", "flow_snap", {"grid": ("choice", ["cells", "rules"], "cells")})
def flow_snap(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    t0 = env.flat()
    chars = list(t0)
    n = len(chars)
    lat = any("a" <= c.lower() <= "z" for c in t0)
    amp, lam_k = env.rr(0.1, 0.16, "amp"), env.rr(0.45, 0.7, "lam")
    acc_i = env.h("acc") % 16
    if lat:
        per = 10 if env.port else 18
        rows, cur = [], ""
        for w_ in t0.split(" "):
            if cur and len(cur) + 1 + len(w_) > per:
                rows.append(cur)
                cur = w_
            else:
                cur = (cur + " " + w_).strip()
        rows.append(cur)
        trk, lead = 0.02, 1.25
    else:
        c0 = max(2, min(4 if env.port else 6, int(math.ceil(math.sqrt(n * (0.7 if env.port else 1.6))))))
        cols = int(math.ceil(n / math.ceil(n / c0)))
        rows = ["".join(chars[i:i + cols]) for i in range(0, n, cols)]
        trk, lead = 0.3, 1.3
    ft = "\n".join(rows)
    fsz = min(env.fit_size(ft, W * 0.8, H * (0.5 if env.port else 0.62), track=trk, lead=lead), H * 0.2)
    # 最終の字の位置（箱の中心が画面の中心）
    gl = []
    for li, row in enumerate(rows):
        adv = [env.em(c, track=trk) * fsz + 0 for c in row]
        adv = [a + trk * fsz * 0 for a in adv]
        tot = sum(adv) + trk * fsz * (len(row) - 1) if not lat else sum(adv)
        x = -tot / 2
        for ci, c in enumerate(row):
            w = adv[ci]
            gl.append((c, x + w / 2, (li - (len(rows) - 1) / 2) * fsz * lead, li))
            x += w + (trk * fsz if not lat else 0)
    gl = [g for g in gl if g[0] not in " 　"]
    m = len(gl)
    t_s = clamp(env.dur * 0.42, 0.45, 1.5)
    advs = [env.em(g[0], track=0) * 1.08 + (0.35 if i > 0 and g[3] != gl[i - 1][3] else 0) for i, g in enumerate(gl)]
    tot_a = sum(advs)
    fs = min(H * 0.15, W * 0.95 / max(4, tot_a))
    offs = []
    acc_ = 0.0
    for a in advs:
        offs.append((acc_ + a / 2) * fs)
        acc_ += a
    xs = W / 2 - tot_a * fs / 2
    x0 = W + fs * 0.8
    A = min(H * amp, W * 0.16)
    lam = W * lam_k * (1.7 if env.port else 1)

    def cy0(x, t):
        return H / 2 + A * math.sin(x / lam * TAU + t * 3.2)

    tf = min(lt, t_s)
    out = env.out()
    accc = env.acc_on()
    for i, (ch, gx, gy, _li) in enumerate(gl):
        x = lerp(x0, xs, out_cubic(tf / t_s)) + offs[i]
        y = cy0(x, tf)
        sl = (cy0(x + 2, tf) - cy0(x - 2, tf)) / 4
        fr = math.atan(sl) / DEG
        q = out_expo((lt - t_s - i * 0.018) / 0.3)
        xx, yy = lerp(x, W / 2 + gx, q), lerp(y, H / 2 + gy, q)
        rot = fr * (1 - q)
        size = lerp(fs, fsz, q)
        if xx > W + size and q <= 0:
            continue
        env.text(ch, xx, yy, size, rot=rot, color=accc if (not lat and i == acc_i % max(n, 1)) else env.fg, alpha=out)
    ge = out_expo((lt - t_s - 0.08) / 0.5) * out
    if ge > 0.01:
        lw = max(1, u * 0.0016)
        rh = fsz * lead
        if not lat and P.grid == "cells":
            cell = fsz * (1 + trk)
            ncols = max(len(r) for r in rows)
            gx0 = W / 2 - ncols * cell / 2
            gy0 = H / 2 - len(rows) * rh / 2
            for r in range(len(rows) + 1):
                y = gy0 + r * rh
                env.line([(gx0, y), (gx0 + ncols * cell * ge, y)], env.sub, lw, 0.55)
            for q2 in range(ncols + 1):
                x = gx0 + q2 * cell
                env.line([(x, gy0), (x, gy0 + len(rows) * rh * ge)], env.sub, lw, 0.55)
        else:
            for li, ln in enumerate(rows):
                w = env.measure(ln, fsz, track=trk)[0]
                y = H / 2 + (li - (len(rows) - 1) / 2) * rh + fsz * 0.62
                xx0 = W / 2 - w / 2
                env.line([(xx0, y), (xx0 + w * ge, y)], env.sub, lw * 1.5, 0.7)
    pa = (1 - clamp((lt - t_s) / 0.25)) * clamp(lt / 0.15) * 0.35
    if pa > 0.01:
        pts = []
        x = -20.0
        while x <= W + 20:
            pts.append((x, cy0(x, tf)))
            x += W / 48
        env.line(pts, env.sub, max(1, u * 0.0015), pa)


# ---------------------------------------------------------------------------
# 6 シーソー：語が板の上に落ちるたびに、板が傾いてばねで戻り、全部が乗ると水平になる

@register("scene", "seesaw", {})
def seesaw(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    units = env.units(6, 2)
    n = len(units)
    F = flow_units(env, units, env.font, W * 0.78, H * 0.2, max_lines=1, max_size=H * 0.17, track=0.03, sp=0.22)
    size = F["size"]
    th = max(4, size * 0.1)
    half = F["w"] / 2 + size * 0.6
    px, py = W / 2, H * (0.55 if env.port else 0.6)
    order = list(range(n))
    if env.r("order") < 0.33:
        order.sort(key=lambda i: abs(F["pos"][i]["x"]))
    ts0 = env.onsets(n, 0.45, 0.4)
    fall = 0.24
    tl = [0.0] * n
    for r, i in enumerate(order):
        tl[i] = ts0[r] + fall
    mass = [max(1, len([c for c in t if not c.isspace()])) for t in units]
    M = sum(mass)
    targ = [0.0]
    tq = 0.0
    for r, i in enumerate(order):
        tq += mass[i] * F["pos"][i]["x"]
        targ.append(0.0 if r == n - 1 else clamp(tq / (M * half) * 30, -11, 11))
    th0 = 0.0
    for r in range(n):
        t0 = ts0[r] + fall
        if lt < t0:
            break
        th0 = targ[r + 1] + (targ[r] - targ[r + 1]) * sprg(lt - t0, 3.6, 10)
    ang = th0
    e = out_expo(lt / 0.35)
    out = env.out()
    accc = env.acc_on()
    fh = size * 0.62
    if env.r("fulc") < 0.66:
        env.poly([(px, py + th / 2), (px - fh * 0.62 * e, py + th / 2 + fh * e), (px + fh * 0.62 * e, py + th / 2 + fh * e)], accc, out)
    else:
        env.circle(px, py + th / 2 + fh * 0.45, fh * 0.45 * e, fill=accc, a=out)
    cr, sr = math.cos(ang * DEG), math.sin(ang * DEG)
    pts = [(px + x * cr - y * sr, py + x * sr + y * cr) for x, y in ((-half * e, -th / 2), (half * e, -th / 2), (half * e, th / 2), (-half * e, th / 2))]
    env.poly(pts, env.sub, 0.9 * out)
    acc_i = max(range(n), key=lambda i: mass[i])
    for i in range(n):
        t0 = tl[i] - fall
        if lt < t0:
            continue
        p = F["pos"][i]
        v = -th / 2 - size * 0.54
        x = px + p["x"] * cr - v * sr
        y = py + p["x"] * sr + v * cr
        rot, sy, sx = ang, 1.0, 1.0
        d = lt - tl[i]
        if d < 0:
            k = -d / fall
            y -= H * 0.55 * k * k
            rot = ang * (1 - k)
        else:
            q = math.exp(-d * 11) * 0.22
            sy, sx = 1 - q, 1 + q * 0.6
            x += sr * size * q * 0.5
            y += cr * size * q * 0.5
        env.text(units[i], x, y, size, rot=rot, sx=sx, sy=sy, track=0.03, color=accc if (env.r("acc") < 0.5 and i == acc_i) else env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 7 タイプ→スラム：行全体を打ち込み、要の語だけが巨大に叩きつけられる

@register("scene", "type_slam", {})
def type_slam(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    t0 = env.flat()
    units = env.units(6, 1)
    ki = len(units) - 1
    if env.r("key") < 0.66:
        bv = -1.0
        for i, t in enumerate(units):
            v = len([c for c in t if not c.isspace()]) + (0.5 if any("一" <= c <= "鿿" for c in t) else 0)
            if v > bv:
                bv, ki = v, i
    key = units[ki]
    tf = env.body
    ts_ = min(env.fit_size(t0, W * 0.86, H * 0.08, font=tf, track=0.06), u * 0.065)
    tw, _th = env.measure(t0, ts_, tf, 0.06)
    ks = min(env.fit_size(key, W * 0.84, H * (0.3 if env.port else 0.44), track=0.01), H * 0.34, W * 0.5)
    above = env.r("side") >= 0.66
    ky = H / 2 + (ts_ * 1.2 if above else -ts_ * 1.2)
    ty = ky - ks * 0.62 - ts_ * 1.5 if above else ky + ks * 0.62 + ts_ * 1.5
    nG = len(t0)
    t_type = clamp(nG * 0.045, 0.25, min(1.1, env.dur * 0.4))
    t_s = t_type + 0.14
    x0 = W / 2 - tw / 2
    k = int(clamp(lt / t_type) * nG + 1e-6)
    pre = t0[:k]
    wk = tw + ts_ if k >= nG else (env.measure(pre, ts_, tf, 0.06)[0] + (ts_ * 0.06 if k > 0 else 0))
    imp = lt - t_s - 0.1
    shake = math.exp(-imp * 10) * ts_ * 0.35 if imp > 0 else 0.0
    out = env.out()
    accc = env.acc_on()
    env.text(t0, x0 + env.rs(env.step, 3) * shake, ty + env.rs(env.step, 4) * shake, ts_, font=tf, align="l", track=0.06, color=env.fg,
             clip=(x0 - ts_, x0 + wk) if k < nG else None, alpha=out)
    if k < nG or env.step % 2 == 0:
        if lt < t_s + 0.6:
            env.fill_rect(x0 + wk + ts_ * 0.1, ty - ts_ * 0.5, ts_ * 0.55, ts_, accc, out)
    if lt >= t_s:
        q = clamp((lt - t_s) / 0.16)
        f = 1 - q * q
        land = lt - t_s - 0.16
        sq = math.exp(-land * 12) * 0.12 if land > 0 else 0.0
        env.text(key, W / 2, ky, ks * (1 + 2.4 * f), sx=1 + sq * 0.5, sy=1 - sq, track=0.01, alpha=clamp(q * 4) * out, color=env.fg)
        if env.r("burst") < 0.7 and 0 < land < 0.5:
            a = 1 - land / 0.5
            R0 = ks * 0.9
            lw = max(2, u * 0.004)
            mw, mh = env.measure(key, ks, track=0.01)
            for j in range(10):
                an = (j / 10) * TAU + env.r(j, 5) * 0.4
                r0 = max(mw, mh) * 0.55 + R0 * 0.15 + land * u * 0.25
                r1 = r0 + u * 0.05 * a
                syy = mh / max(mw, mh) + 0.35
                env.line([(W / 2 + math.cos(an) * r0, ky + math.sin(an) * r0 * syy), (W / 2 + math.cos(an) * r1, ky + math.sin(an) * r1 * syy)], accc, lw, a * out)
        idx = t0.find(key.strip())
        if idx >= 0 and land > 0:
            a0 = (env.measure(t0[:idx], ts_, tf, 0.06)[0] + ts_ * 0.06) if idx else 0.0
            kw = env.measure(key.strip(), ts_, tf, 0.06)[0]
            e2 = out_expo(land / 0.3) * out
            env.fill_rect(x0 + a0, ty + ts_ * 0.62, kw * e2, max(2, ts_ * 0.12), accc, 1.0)


# ---------------------------------------------------------------------------
# 8 語のカット割り：語ごとに画角（巨大・縦・小さく・はみ出し・帯・傾き）が切り替わり、最後に行が整う

SHOTS = ["huge", "vert", "small", "crop", "band", "tilt"]


@register("scene", "rhythm_cuts", {})
def rhythm_cuts(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    units = env.units(5, 2)
    n = len(units)
    ts = env.onsets(n, 0.5, 0.46)
    t_f = min(ts[-1] + 0.55, env.dur - 0.25 - 0.45)
    t_f = max(t_f, ts[-1] + 0.28)
    k = env.cur_idx(ts, lt)
    if k < 0:
        return
    out = env.out()
    accc = env.acc_on()
    side = 1 if env.r("side") < 0.5 else -1
    shots = SHOTS[:]
    r_ = env.h("shots")
    shots = [shots[(i + r_) % 6] for i in range(6)]
    if lt < t_f:
        t = units[k]
        shot = shots[k % 6]
        dt = lt - ts[k]
        punch = 1 + 0.1 * math.exp(-dt * 14)
        vt = "".join(t.split())
        x, y, size, rot, color, font, track = W / 2, H / 2, 0.0, 0.0, env.fg, None, 0.02
        vertical = False
        txt = t
        if shot == "huge":
            size = min(env.fit_size(t, W * 0.82, H * 0.6, track=0.02), H * 0.54)
        elif shot == "vert" and not any("a" <= c.lower() <= "z" for c in t):
            txt, vertical = vt, True
            x = W / 2 + side * W * (0.18 if env.port else 0.22)
            size = min(env.fit_size(vt, W * 0.4, H * 0.8, vertical=True, track=0.02), W * (0.34 if env.port else 0.26))
        elif shot in ("small", "vert"):
            font, track = env.font2, 0.12
            size = min(env.fit_size(t, W * 0.4, H * 0.12, font=font, track=0.12), H * 0.1)
            mw, mh = env.measure(t, size, font, 0.12)
            pw, ph = mw / 2 + size * 0.8, mh / 2 + size * 0.6
            L = size * 0.6
            lw = max(2, u * 0.003)
            e = out_expo(dt / 0.2)
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                cx = W / 2 + a * pw * (1.3 - 0.3 * e)
                cy = H / 2 + b * ph * (1.3 - 0.3 * e)
                env.line([(cx - a * L, cy), (cx, cy), (cx, cy - b * L)], accc, lw, out)
        elif shot == "crop":
            size = min(env.fit_size(t, W * 1.02, H * 0.7, track=0.0), H * 0.66)
            track = 0.0
            mw = env.measure(t, size, None, 0.0)[0]
            x, y = W * 0.97 - mw / 2, H / 2 + H * 0.04
        elif shot == "band":
            track = 0.06
            size = min(env.fit_size(t, W * 0.8, H * 0.24, track=0.06), H * 0.22)
            bh = size * 1.55
            e = out_expo(dt / 0.18)
            env.fill_rect(0, H / 2 - bh / 2 * e, W, bh * e, env.ink, out)
            color = env.on_col(env.ink)
        else:
            size = min(env.fit_size(t, W * 0.72, H * 0.4, track=0.02), H * 0.34)
            rot = -8 * side
            color = accc
        env.text(txt, x, y, size * punch, font=font, rot=rot, track=track, color=color, alpha=out, vertical=vertical)
        return
    F = flow_units(env, units, env.font2, W * 0.84, H * (0.42 if env.port else 0.34), max_size=H * 0.16, track=0.04)
    left = env.r("fin") >= 0.66
    ox = W * 0.08 + F["w"] / 2 if left else W / 2
    dt = lt - t_f
    punch = 1 + 0.06 * math.exp(-dt * 14)
    ymax = 0.0
    for i, t in enumerate(units):
        p = F["pos"][i]
        env.text(t, ox + p["x"] * punch, H / 2 + p["y"] * punch, F["size"] * punch, font=env.font2, track=0.04, alpha=out)
        ymax = max(ymax, H / 2 + p["y"] * punch + F["size"] * 0.6)
    e = out_expo(dt / 0.35) * out
    env.fill_rect(W * 0.08 if left else W / 2 - F["w"] / 2, ymax + F["size"] * 0.25, F["w"] * e, max(2, u * 0.004), accc, 1.0)


# ---------------------------------------------------------------------------
# 9 ループ軌道：1字ずつが、直線から宙返りのループを描く軌道を走り抜ける

def _loop_path(W, H, xT, yL, R, side):
    pts = [(-W * 0.9, yL), (xT, yL)]
    N = 72
    for i in range(1, N + 1):
        a = i / N * TAU
        pts.append((xT + math.sin(a) * R, yL - side * (1 - math.cos(a)) * R))
    pts.append((W * 2.2, yL))
    Ls = [0.0]
    for i in range(1, len(pts)):
        Ls.append(Ls[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    return pts, Ls


def _path_at(pts, Ls, s):
    s = clamp(s, 0, Ls[-1] - 0.01)
    lo, hi = 0, len(Ls) - 1
    while hi - lo > 1:
        m = (lo + hi) >> 1
        if Ls[m] <= s:
            lo = m
        else:
            hi = m
    a, b = pts[lo], pts[hi]
    k = (s - Ls[lo]) / max(1e-6, Ls[hi] - Ls[lo])
    return lerp(a[0], b[0], k), lerp(a[1], b[1], k), math.atan2(b[1] - a[1], b[0] - a[0]) / DEG


@register("scene", "path_ride", {})
def path_ride(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    t0 = env.flat()
    chars = list(t0)
    side = 1 if env.r("side") < 0.66 else -1
    rail = _pick(env, "rail", ["dash", "line", "dots"])
    size = min(env.fit_size(t0, W * (0.86 if env.port else 0.72), H * 0.2, track=0.04), H * 0.17)
    adv = [env.em(c, track=0) * size * 1.04 for c in chars]
    Lt = sum(adv)
    offs = []
    acc_ = 0.0
    for a in adv:
        offs.append(acc_ + a / 2)
        acc_ += a
    R = clamp(Lt / TAU * 1.15, size * 1.5, min(H * 0.28, W * 0.3))
    yL = H / 2 + side * R * (0.5 if env.port else 0.6)
    xT = max(W * 0.06 + R * 0.2, W / 2 - Lt / 2 - size * 0.4)
    pts, Ls = _loop_path(W, H, xT, yL, R, side)
    sT = Ls[1]
    sEnd = sT + TAU * R + (W / 2 + Lt / 2 - xT)
    sStart = sT - (xT + W * 0.05)
    T = clamp(env.dur * 0.55, 0.7, 1.8)
    q = clamp(lt / T)
    s_head = lerp(sStart, sEnd, 1 - (1 - q) ** 2.6)
    s_head += in_cubic(env.p_out) * W * 1.3
    out = env.out()
    ra = out_cubic(lt / 0.3) * out * (1 - 0.6 * _smooth(T, T + 0.5, lt))
    if ra > 0.01:
        lw = max(1.2, u * 0.0022)
        vis = [p for p in pts if -W * 0.1 < p[0] < W * 1.1]
        if rail == "dots":
            for i in range(0, len(vis), 3):
                env.circle(vis[i][0], vis[i][1], lw * 1.3, fill=env.sub, a=ra * 0.7)
        elif rail == "dash":
            for i in range(0, len(vis) - 1, 2):
                env.line([vis[i], vis[i + 1]], env.sub, lw, ra * 0.85)
        else:
            env.line(vis, env.sub, lw, ra * 0.85)
    accc = env.acc_on()
    for i, ch in enumerate(chars):
        if ch == " ":
            continue
        sg = s_head - (Lt - offs[i])
        x, y, a = _path_at(pts, Ls, sg)
        if x < -size or x > W + size:
            continue
        env.text(ch, x, y, size, rot=a, color=accc if (env.r("acc") < 0.5 and i == len(chars) - 1) else env.fg, alpha=out)


# ---------------------------------------------------------------------------
# 10 歯車：語が歯車に載って次々に噛み合い、1語ごとに全体が1回転する

@register("scene", "gear_words", {})
def gear_words(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    mx = 4 if port else 5
    ng = len("".join(env.flat().split()))
    units = env.units(mx, min(mx, max(2, int(math.ceil(ng / 4)))))
    n = len(units)
    ts = env.onsets(n, 0.45, 0.42)
    dr = 1 if env.r("dir") < 0.5 else -1
    fill_mode = _pick(env, "fill", ["alt", "alt", "ink", "ring"])

    def brk(t):
        g = [c for c in t if not c.isspace()]
        if len(g) > 3 and not any("a" <= c.lower() <= "z" for c in t):
            h = (len(g) + 1) // 2
            return "".join(g[:h]) + "\n" + "".join(g[h:])
        return t

    txt = [brk(t) for t in units]
    rs0 = []
    for t in txt:
        mw, mh = env.measure(t, 1, track=0.02, lead=1.05)
        rs0.append(math.hypot(mw, mh) / 2 * 1.12 + 0.18)
    med = sorted(rs0)[n // 2]
    rs = [clamp(r, med * 0.75, med * 1.3) for r in rs0]
    tk = [min(1.0, rs[i] / r) for i, r in enumerate(rs0)]
    gap = 0.1
    tot = sum(r * 2 for r in rs) + gap * (n - 1)
    mr = max(rs)
    k = min(H * 0.84 / tot, W * 0.62 / (mr * 2)) if port else min(W * 0.9 / tot, H * 0.6 / (mr * 2), H * 0.22 / 0.7)
    cs = []
    acc_ = -tot / 2
    for i, r in enumerate(rs):
        acc_ += r
        z = (1 if i % 2 else -1) * mr * (0.32 if port else 0.12)
        cs.append((W / 2 + z * k, H / 2 + acc_ * k) if port else (W / 2 + acc_ * k, H / 2 + z * k))
        acc_ += r + gap
    out = env.out()
    accc = env.acc_on()
    for i in range(n):
        if lt < ts[i]:
            continue
        ang = 0.0
        for j in range(i, n):
            if lt >= ts[j]:
                ang += 360 * (1 - in_out_cubic((lt - ts[j]) / 0.62)) * (1.0 if j == i else rs[j] / rs[i] * 0.35)
        ang *= (-1 if i % 2 else 1) * dr
        pop = out_back((lt - ts[i]) / 0.3, 1.8)
        r = rs[i] * k * pop * out
        cx, cy = cs[i]
        fill = env.ink if fill_mode == "ink" else None if fill_mode == "ring" else (env.acc if i % 2 else env.ink)
        rim = fill or accc
        if r > 1:
            nt = max(10, int(round(TAU * rs[i] * 6)))
            th = r * 0.12
            pts = []
            for t in range(nt):
                a0 = (t / nt * 360 + ang) * DEG
                w = TAU / nt
                pts += [(cx + math.cos(a0 - w * 0.25) * r, cy + math.sin(a0 - w * 0.25) * r), (cx + math.cos(a0 - w * 0.15) * (r + th), cy + math.sin(a0 - w * 0.15) * (r + th)),
                        (cx + math.cos(a0 + w * 0.15) * (r + th), cy + math.sin(a0 + w * 0.15) * (r + th)), (cx + math.cos(a0 + w * 0.25) * r, cy + math.sin(a0 + w * 0.25) * r)]
            env.poly(pts, rim, 1.0)
            if fill:
                env.circle(cx, cy, r * 0.96, fill=fill)
            else:
                env.circle(cx, cy, r * 0.93, fill=env.bg)
            env.circle(cx, cy, r * 0.86, outline=env.on_col(fill) if fill else rim, w=max(1, r * 0.02), a=0.35)
        tc = env.on_col(fill) if fill else env.fg
        env.text(txt[i], cx, cy, k * pop * tk[i], rot=ang, lead=1.05, track=0.02, color=tc, alpha=out)


# ---------------------------------------------------------------------------
# 11 正面衝突：行が2つに割れて左右から飛び込み、ぶつかって潰れ、火花が散る

@register("scene", "collide", {})
def collide(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    allu = env.units(8, 2)
    lat = any("a" <= c.lower() <= "z" for t in allu for c in t)
    g_ = lambda s: len([c for c in s if not c.isspace()])
    tot = sum(g_(t) for t in allu)
    best, bd, acc_ = 1, 1e9, 0
    for i in range(1, len(allu)):
        acc_ += g_(allu[i - 1])
        d = abs(acc_ - tot / 2)
        if d < bd:
            bd, best = d, i
    sep = " " if lat else ""
    A, B = sep.join(allu[:best]), sep.join(allu[best:])
    at = env.rr(0.28, 0.36, "at")
    t_c = clamp(env.dur * at * 0.65, 0.25, 0.55)
    d = lt - t_c
    accc = env.acc_on()
    out = env.out()
    which = _pick(env, "acc", ["A", "B", "none"])
    if not port:
        gg = 0.35 if lat else 0.14
        size = min(env.fit_size(A + sep + B, W * 0.86, H * 0.3, track=0.02), H * 0.24)
        wa, wb = env.em(A, track=0.02) * size, env.em(B, track=0.02) * size
        x0 = W / 2 - (wa + wb + gg * size) / 2
        pa, pb, axis = (x0 + wa / 2, H / 2), (x0 + wa + gg * size + wb / 2, H / 2), 0
    else:
        size = min(env.fit_size(A, W * 0.86, H * 0.2, track=0.02), env.fit_size(B, W * 0.86, H * 0.2, track=0.02), W * 0.3)
        pa, pb, axis = (W / 2, H / 2 - size * 0.62), (W / 2, H / 2 + size * 0.62), 1
    ea, eb = env.em(A, track=0.02) * size / 2, env.em(B, track=0.02) * size / 2
    D = (max(pa[1], H - pb[1]) + size * 0.7) if axis else (max(pa[0] + ea, W - pb[0] + eb) + size * 0.2)
    sqA = 1.0
    if d < 0:
        q = clamp(lt / t_c)
        offA = -D * (1 - q ** 1.6)
    else:
        offA = -size * 0.28 * math.exp(-d * 6) * math.sin(d * 15)
        sqA = 1 - 0.22 * math.exp(-d * 14)
    jit = math.exp(-d * 9) * size * 0.05 if d > 0 else 0.0

    def mk(t, p, sgn, col):
        o = offA * sgn
        x = p[0] + (0 if axis else o) + env.rs(env.step, sgn, 1) * jit
        y = p[1] + (o if axis else 0) + env.rs(env.step, sgn, 2) * jit
        env.text(t, x, y, size, track=0.02, color=col, sx=1.0 if axis else sqA, sy=sqA if axis else 1.0, alpha=out)

    mk(A, pa, 1, accc if which == "A" else env.fg)
    mk(B, pb, -1, accc if which == "B" else env.fg)
    lw = max(2, u * 0.0028)
    if d < 0 and lt > 0.02:
        q = clamp(lt / t_c)
        a = 0.7 * q * out
        for j in range(5):
            f = (j - 2) / 2.2 * size * 0.42
            ln = size * (1.2 + env.r(j, 7) * 1.6)
            if not axis:
                xa = pa[0] + offA - ea - size * 0.2
                xb = pb[0] - offA + eb + size * 0.2
                env.line([(xa - ln, pa[1] + f), (xa, pa[1] + f)], env.sub, lw, a)
                env.line([(xb, pb[1] - f), (xb + ln, pb[1] - f)], env.sub, lw, a)
            else:
                ya = pa[1] + offA - size * 0.7
                yb = pb[1] - offA + size * 0.7
                env.line([(pa[0] + f * 1.6, ya - ln), (pa[0] + f * 1.6, ya)], env.sub, lw, a)
                env.line([(pb[0] - f * 1.6, yb), (pb[0] - f * 1.6, yb + ln)], env.sub, lw, a)
    if env.r("spark") < 0.8 and 0 < d < 0.45:
        a = (1 - d / 0.45) * out
        cx = W / 2 if axis else (pa[0] + ea + pb[0] - eb) / 2
        cy = H / 2
        for j in range(12):
            an = (j / 12 + env.r(j, 9) * 0.05) * TAU
            r0 = size * (0.25 + d * 2.2)
            r1 = r0 + size * 0.5 * a
            env.line([(cx + math.cos(an) * r0, cy + math.sin(an) * r0), (cx + math.cos(an) * r1, cy + math.sin(an) * r1)], accc, lw * 1.4, a)


# ---------------------------------------------------------------------------
# 12 箱転がし：語を入れた箱が右から4分の1回転ずつ転がり込み、床に着いて潰れる

@register("scene", "tumble", {})
def tumble(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    units = env.units(5, 2)
    n = len(units)
    lat = any("a" <= c.lower() <= "z" for t in units for c in t)
    F = flow_units(env, units, env.font, W * 0.82, H * (0.4 if env.port else 0.3), max_size=H * 0.2, track=0.02, sp=0.5 if lat else 0.3, lead=1.6)
    size = F["size"]
    pad = size * 0.14
    h = size + pad * 2
    ts = env.onsets(n, 0.42, 0.36)
    T = 0.5
    out = env.out()
    accc = env.acc_on()
    box = _pick(env, "box", ["plate", "frame", "none"])
    acc_i = env.h("acc") % 6
    floor = env.r("floor") < 0.7
    lw = max(2, u * 0.0025)
    for i in range(n):
        p = F["pos"][i]
        w = p["w"] + pad * 2
        base = H / 2 + p["y"] + h / 2
        xF = W / 2 + p["x"] - w / 2
        if floor and (i == 0 or F["pos"][i - 1]["li"] != p["li"]):
            row = [q for q in F["pos"] if q["li"] == p["li"]]
            x0 = W / 2 + row[0]["x"] - row[0]["w"] / 2 - pad * 3
            x1 = W / 2 + row[-1]["x"] + row[-1]["w"] / 2 + pad * 3
            e = out_expo(lt / 0.4) * out
            env.line([(x1 - (x1 - x0) * e, base + lw), (x1, base + lw)], env.sub, lw, 0.8)
        if lt < ts[i]:
            continue
        m = min(3, max(1, int(math.ceil((W - xF) / (2 * (w + h))))))
        steps = 4 * m
        Tm = T * (0.7 + 0.3 * m)
        q = clamp((lt - ts[i]) / Tm) * steps
        j = min(steps - 1, int(math.floor(q)))
        f = 1.0 if q >= steps else q - j
        xL = xF + m * 2 * (w + h)
        for s2 in range(j):
            xL -= w if s2 % 2 else h
        fw, fh = (h, w) if j % 2 else (w, h)
        ph = -90 * in_out_sine(f)
        dx, dy = rot_v(fw / 2, -fh / 2, ph)
        cx, cy = xL + dx, base + dy
        rot = -90 * j + ph
        done = q >= steps
        land = lt - ts[i] - Tm if done else -1
        sq = math.exp(-land * 14) * 0.1 if land >= 0 else 0.0
        col_i = accc if i == acc_i % n else env.ink
        c, s = math.cos(rot * DEG), math.sin(rot * DEG)
        sxx, syy = 1 + sq * 0.5, 1 - sq
        cyy = cy + sq * h * 0.5

        def T_(x, y):
            xx, yy = x * sxx, y * syy
            return (cx + xx * c - yy * s, cyy + xx * s + yy * c)

        corners = [T_(-w / 2, -h / 2), T_(w / 2, -h / 2), T_(w / 2, h / 2), T_(-w / 2, h / 2)]
        if box == "plate":
            env.poly(corners, col_i, out)
        elif box == "frame":
            env.line(corners + [corners[0]], env.fg, lw, out)
        plate = box == "plate"
        env.text(units[i], cx, cyy, size, rot=rot, sx=sxx, sy=syy, track=0.02,
                 color=env.on_col(col_i) if plate else (accc if i == acc_i % n else env.fg), alpha=out)


# ---------------------------------------------------------------------------
# 13 縦から横へ：縦組みの字が、弧を描いて回りながら横組みの位置へ組み替わる（またはその逆）

@register("scene", "reflow", {})
def reflow(env, P):
    W, H, lt = env.W, env.H, env.lt
    t0 = env.flat()
    lat = any("a" <= c.lower() <= "z" for c in t0)
    chars = list(t0)
    n = len(chars)
    port = env.port
    vcols = 1 if n <= (7 if port else 5) else 2 if n <= 12 else 3
    per = int(math.ceil(n / vcols))
    vt = ["".join(chars[i:i + per]) for i in range(0, n, per)]
    per_line = (13 if port else 20) if lat else (7 if port else 14)
    ht = ["".join(chars[i:i + per_line]) for i in range(0, n, per_line)]
    sv = min(env.fit_size("\n".join(vt), W * 0.5, H * 0.8, vertical=True, lead=1.3, track=0.04), W * 0.3)
    sh = min(env.fit_size("\n".join(ht), W * 0.84, H * 0.4, lead=1.25, track=0.04), H * 0.24)
    # 縦組み：列は右から左、列の中は上から下
    LV = []
    for ci, col in enumerate(vt):
        for ri, c in enumerate(col):
            LV.append((c, ((len(vt) - 1) / 2 - ci) * sv * 1.3, (ri - (len(col) - 1) / 2) * sv * 1.04))
    LH = []
    for li, ln in enumerate(ht):
        adv = [env.em(c, track=0.04) * sh + 0 for c in ln]
        tot = sum(adv)
        x = -tot / 2
        for ci, c in enumerate(ln):
            LH.append((c, x + adv[ci] / 2, (li - (len(ht) - 1) / 2) * sh * 1.25))
            x += adv[ci]
    h2v = (not lat) and port and env.r("dir") < 0.5
    Aa, Bb = (LH, LV) if h2v else (LV, LH)
    sA, sB = (sh, sv) if h2v else (sv, sh)
    swirl = 1 if env.r("swirl") < 0.5 else -1
    t_r = clamp(env.dur * env.rr(0.36, 0.46, "at"), 0.5, 1.5)
    m = min(len(Aa), len(Bb))
    out = env.out()
    for i in range(m):
        a, b = Aa[i], Bb[i]
        q = in_out_cubic((lt - t_r - i * min(0.05, 0.5 / m)) / 0.5)
        ax, ay, bx, by = W / 2 + a[1], H / 2 + a[2], W / 2 + b[1], H / 2 + b[2]
        mx, my = (ax + bx) / 2, (ay + by) / 2
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy) or 1.0
        k = swirl * 0.35 * (1 if i % 2 else 0.6)
        cx, cy = mx - dy / L * L * k, my + dx / L * L * k
        x = (1 - q) ** 2 * ax + 2 * (1 - q) * q * cx + q * q * bx
        y = (1 - q) ** 2 * ay + 2 * (1 - q) * q * cy + q * q * by
        env.text(a[0], x, y, lerp(sA, sB, q), rot=swirl * 180 * bell(q) * 0.25, alpha=out)


# ---------------------------------------------------------------------------
# 14 パッド：語がパッドの格子に1つずつ入り、叩かれた瞬間に面が光って減衰する

@register("scene", "pad_grid", {})
def pad_grid(env, P):
    W, H, lt, u = env.W, env.H, env.lt, min(env.W, env.H)
    port = env.port
    ng = len("".join(env.flat().split()))
    units = env.units(6, min(6, max(2, int(math.ceil(ng / 4)))))
    n = len(units)
    cols = (1 if n <= 3 else 2) if port else (n if n <= 3 else 2 if n == 4 else 3)
    rows = int(math.ceil(n / cols))
    gw, gh = W * (0.84 if port else 0.86), H * (0.62 if port else 0.72)
    g = u * 0.02
    cw = (gw - g * (cols - 1)) / cols
    chh = min((gh - g * (rows - 1)) / rows, cw * (0.8 if port else 0.75))
    x0 = W / 2 - gw / 2
    y0 = H / 2 - (chh * rows + g * (rows - 1)) / 2
    ts = env.onsets(n, 0.45, 0.34)
    out = env.out()
    rnd = env.r("round") < 0.5
    flash_c = env.ink if env.r("flash") >= 0.66 else env.acc_on()
    lw = max(2, u * 0.003)
    sizes = [min(env.fit_size(t, cw * 0.8, chh * 0.62, track=0.02), chh * 0.5) for t in units]
    sz = min(sizes) * 1.25
    for i in range(cols * rows):
        r, q = i // cols, i % cols
        x, y = x0 + q * (cw + g), y0 + r * (chh + g)
        e = out_back((lt - i * 0.04) / 0.3, 1.4) * out
        if e <= 0.01:
            continue
        ix, iy = x + cw / 2 * (1 - e), y + chh / 2 * (1 - e)
        env.rrect(ix, iy, cw * e, chh * e, chh * 0.12 if rnd else 0, outline=env.sub, ow=lw)
        if i >= n or lt < ts[i]:
            continue
        fl = math.exp(-(lt - ts[i]) * 6)
        # 拍で1つずつ叩き直す（行の後半。語の時刻が済んだ後）
        if lt > ts[-1] + 0.4 and env.r("beat") < 0.7:
            per = 0.5
            bi = int(lt / per)
            since = lt - bi * per
            if bi % n == i:
                fl = max(fl, 0.55 * math.exp(-since * 7))
        pf = 0.1 + 0.9 * fl
        env.rrect(x + lw, y + lw, cw - lw * 2, chh - lw * 2, chh * 0.12 if rnd else 0, fill=flash_c, a=pf * out)
        tc = env.on_col(flash_c) if pf > 0.5 else env.fg
        env.text(units[i], x + cw / 2, y + chh / 2, min(sizes[i], sz) * (1 + 0.12 * math.exp(-(lt - ts[i]) * 12)), track=0.02, color=tc, alpha=out)
