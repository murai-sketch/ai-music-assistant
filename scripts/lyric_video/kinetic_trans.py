# -*- coding: utf-8 -*-
"""
kinetic_trans.py
場面のつなぎ（カット間の転換）の描画。前のカットの最後の画 A と、今のカットの画 B を、進み p（0→1）で合成して1枚にする。

呼び口は blend(名前, A, B, p, パラメータ, 文脈)。p<=0 は A、p>=1 は B をそのまま返す（部品の描画を呼ばない）。
A は呼び出し側が転換のあいだ持ち回すので、**A と B を書き換えない**（どの部品も新しい画像を返す）。

PIL でどう作るかで3段に分ける（費用の順）：
  第1段 矩形の貼り替えだけ（crop と paste。整数の平行移動と、矩形のマスクでの合成）
  第2段 マスクを1枚作る（面のマスクを数式で作り、Image.composite）
  第3段 リサンプルが要る（resize／transform を1〜数十回）

部品ごとのパラメータ（向き・帯の本数・マス数・円の中心・回転量・ズーム量）は params() が
kinetic_points._crc(種, 境目の番号, 部品の名前, 項目の番号) から決める。プランには入れない
（だから PLAN_VERSION を上げずに済み、部分書き出しでも全編でも同じ値になる）。
乱数の式は kinetic._hash01・kinetic_fx._hash01 を使わない（2つは式が違う）。

差し色の細線は画面の短辺に対する割合で持つ（px の直書きをしない）。明るさは転換の真ん中で山になる形（_bell）。

考え方の出どころは JIZURA（MIT。THIRD_PARTY.md）。コードを貼らず、Python と PIL に書き直した。
ここにあるのは描画だけ。掛ける条件・長さ・A と B の作り方は kinetic.KineticRenderer 側にある。

点検：python kinetic_trans.py
"""

import math
import os
import sys
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageDraw

import kinetic_points

# 部品の名前（登録表 kinetic_parts の trans 群の採用と一致させる。点検が見る）。段ごとの並び
STAGE1 = ("wipe_edge", "push", "cover", "uncover", "doors", "blinds", "checker", "blocks", "slice_shift",
          "cell_feed", "rule_wipe", "strip_slam")
STAGE2 = ("wipe_diagonal", "wipe_clock", "iris", "ink_blob")
STAGE3 = ("zoom_through", "spin_out", "whip", "tiles_fall", "pixelate", "cube", "corner_swing")
KINDS = STAGE1 + STAGE2 + STAGE3

# 部品ごとの長さ（秒）。**JIZURA の値（0.30〜0.50）を借りた仮の値**で、ERPJ の曲に合うかはデモで決める
DEFAULT_SEC = {
    "wipe_edge": 0.35, "push": 0.35, "cover": 0.35, "uncover": 0.35, "doors": 0.40, "blinds": 0.40, "checker": 0.45,
    "blocks": 0.40, "slice_shift": 0.35, "cell_feed": 0.50, "rule_wipe": 0.45, "strip_slam": 0.45,
    "wipe_diagonal": 0.35, "wipe_clock": 0.45, "iris": 0.40, "ink_blob": 0.50,
    "zoom_through": 0.35, "spin_out": 0.45, "whip": 0.30, "tiles_fall": 0.50, "pixelate": 0.40, "cube": 0.45, "corner_swing": 0.42,
}

# つなぎの長さの範囲（秒）と、今のカットの長さに対する上限の割合。長さ＝clamp(部品の長さ, 下限, min(上限, カットの長さ × 割合))
SEC_MIN, SEC_MAX, CUT_RATIO = 0.12, 0.6, 0.45

# blocks の、替わった所を一瞬走る差し色の濃さ（0〜1）。明るい地に暗い差し色だと、窓の平均の明るさが大きく往復して点滅の規則に触れる（デモで実測）ので弱めにしてある
BLOCK_FLASH = 0.12

# tiles_fall のマスの数（長辺を割る数。画面 1080×1920 ではマス 120〜148px）。**1フレームで落ちる距離（590〜710px）をマスの大きさより小さくするため**
# 6〜9（213〜320px）から 13〜16（マス 120〜148px）に増やした（12 までは境目の取り方で3回/秒を超える境目が出る＝運で通る。13 以上は40境目で0件）。マスが大きいと、落ちる暗い破片が後ろの明るい面を1フレームおきに覆い、360×480 の窓で 4〜6回/秒の点滅になる（実測）。
# デモの「直す前」を作るときだけ (6, 9) に差し替える
TILES_FALL_N = (13, 16)

# シャッター（つなぎの層の共通の切り替え）。名前 → 1フレームの中を何分割して平均するか。**既定は無し。いま on なのは strip_slam だけ。**
# 速く動く断片が 1フレームで自分の大きさより遠くへ動くと、窓の明暗が1フレームおきに往復して点滅になる。1フレームの中の複数の時刻を描いて平均すると、
# 断片が連続して見える。平均は線形（光の量）で取る（sRGB のまま平均すると効きが1段甘い）。分割の下限は 3（2分割は光の量で平均しても 3回/秒で足りない）。
# 費用は分割数ぶんの倍（つなぎの最中のフレームだけ）。zoom_through は暗い地で 2回/秒（警告）なので、ここに {"zoom_through": 3} を足せば掛かる（いまは掛けない）
SHUTTER = {"strip_slam": 3}
SHUTTER_MIN = 3

# strip_slam の控え：シャッターのぶれが短冊の叩きつけを鈍らせると判断したときに、シャッターを外して（SHUTTER から strip_slam を除いて）これを 0.6〜0.95 にする。
# 短冊を「1フレームで動く距離」に応じて暗くする（暗さ＝SLAM_DIM × min(1, 1フレームの距離 / SLAM_DIM_REF_PX)）。0 は使わない（既定）
SLAM_DIM = 0.0
SLAM_DIM_REF_PX = 480

# 画面効果としての明るさの変化が大きいもの（点滅の規則で、前の切り替えから MIN_FLASH_GAP 以上空ける）。wipe_diagonal は画面を横切る差し色の帯を描くので whip と同じ扱い
FLASHY = ("whip", "wipe_diagonal")

# 4方向の名前と、ずらす向きの符号（L・U は負、R・D は正）
_SIGN = {"L": -1, "U": -1, "R": 1, "D": 1}


# ---------------------------------------------------------------------------
# 乱数（種と番号から決まる。時間で変わらない）

class _Rng:
    """kinetic_points._crc(種, 境目の番号, 部品の名前, 項目の番号) から順に引く。引く順を変えると値が変わる"""

    def __init__(self, seed, k, name):
        self.seed, self.k, self.name, self.i = seed, k, name, 0

    def u(self):
        v = kinetic_points._crc("trans", self.seed, self.k, self.name, self.i) / 4294967296.0
        self.i += 1
        return v

    def range(self, a, b):
        return a + (b - a) * self.u()

    def int(self, a, b):
        return min(a + int(self.u() * (b - a + 1)), b)

    def chance(self, p):
        return self.u() < p

    def pick(self, items):
        return items[min(int(self.u() * len(items)), len(items) - 1)]

    def wpick(self, items, weights):
        r = self.u() * sum(weights)
        for it, w in zip(items, weights):
            r -= w
            if r < 0:
                return it
        return items[-1]


def _cell_r(seed, k, name, i, j, extra):
    """マス（i, j）ごとの 0〜1 の乱数（blocks の崩れる順・tiles_fall の飛び方）"""
    return kinetic_points._crc("trans", seed, k, name, "cell", i, j, extra) / 4294967296.0


def params(name, seed, k, size):
    """部品のパラメータ。seed・k（境目の番号）・名前・画面の大きさだけから決まる（描画のたびに引き直さない・時間で変えない）"""
    if name not in KINDS:
        raise ValueError(f"つなぎ '{name}' は作っていません（{', '.join(KINDS)}）")
    W, H = size
    r = _Rng(seed, k, name)
    minD = min(W, H)
    if name == "wipe_edge":
        return {"dir": r.wpick(["L", "R", "U", "D"], [3, 2, 1.4, 0.8])}
    if name == "push":
        return {"dir": r.wpick(["L", "R", "U", "D"], [3, 1.6, 1.4, 0.6])}
    if name == "cover":
        return {"dir": r.wpick(["L", "R", "U", "D"], [2, 2, 1.5, 1])}
    if name == "uncover":
        return {"dir": r.wpick(["L", "R", "U", "D"], [2, 2, 1.6, 1])}
    if name == "doors":
        return {"vert": r.chance(0.3)}
    if name == "blinds":
        return {"n": r.int(7, 12), "vert": r.chance(0.35), "rev": r.chance(0.4)}
    if name == "checker":
        return {"n": r.int(4, 6), "rev": r.chance(0.5)}
    if name == "blocks":
        n, side = r.int(7, 11), r.pick([0, 0, 1, 2])
        cell = minD / n
        cols, rows = math.ceil(W / cell), math.ceil(H / cell)
        tab = [[_cell_r(seed, k, name, i, j, 5) for i in range(cols)] for j in range(rows)]
        return {"n": n, "side": side, "r": tab}
    if name == "slice_shift":
        return {"n": r.int(5, 9), "vert": r.chance(0.25)}
    if name == "cell_feed":
        return {"rows": r.int(4, 6), "tate": r.chance(0.7)}
    if name == "rule_wipe":
        return {"n": r.int(7, 12), "rtl": r.chance(0.25)}
    if name == "strip_slam":
        return {"n": r.int(3, 5), "rev": r.chance(0.5), "up": r.chance(0.25)}
    if name == "wipe_diagonal":
        return {"k": r.range(0.3, 0.55) * (1 if r.chance(0.5) else -1), "rev": r.chance(0.4)}
    if name == "wipe_clock":
        return {"dir": 1 if r.chance(0.7) else -1, "a0": r.pick([-90, -90, 0, 180])}
    if name == "iris":
        return {"x": 0.5 + r.range(-0.12, 0.12), "y": 0.5 + r.range(-0.1, 0.1)}
    if name == "ink_blob":
        return {"x": r.pick([0.5, 0.5, 0.15, 0.85]) + r.range(-0.08, 0.08), "y": r.pick([0.5, 0.25, 0.8]) + r.range(-0.06, 0.06),
                "ph": [r.u() * 6 for _ in range(3)], "drop": [(r.u(), r.u(), r.u()) for _ in range(6)]}
    if name == "zoom_through":
        return {"z": r.range(1.5, 2.2)}
    if name == "spin_out":
        return {"rot": r.range(100, 200) * (1 if r.chance(0.5) else -1)}
    if name == "whip":
        return {"dir": -1 if r.chance(0.65) else 1, "vert": r.chance(0.2)}
    if name == "tiles_fall":
        n = r.int(*TILES_FALL_N)
        cell = max(W, H) / n
        cols, rows = math.ceil(W / cell), math.ceil(H / cell)
        tab = [[tuple(_cell_r(seed, k, name, i, j, e) for e in (3, 4, 5, 6)) for i in range(cols)] for j in range(rows)]
        return {"n": n, "x": r.range(0.3, 0.7), "y": r.range(0.3, 0.6), "cells": tab}
    if name == "pixelate":
        return {"k": r.range(11, 17)}
    if name == "cube":
        return {"dir": 1 if r.chance(0.6) else -1}
    if name == "corner_swing":
        return {"c": r.int(0, 3)}
    raise ValueError(name)


def duration(name, cut_sec, sec=None, budget=None):
    """つなぎの長さ（秒）＝clamp(部品の長さ, 0.12, min(0.6, カットの長さ × 0.45, 読める時間の予算))。sec を渡すと部品の長さの代わりに使う（範囲の外は範囲に収める）。
    budget＝その行の読める時間の予算（秒。kinetic.KineticRenderer が行ごとに出す）。下限 0.12 を割る予算の境目は、呼ぶ側が先に外す（ここでは下限 0.12 で止める）。
    戻り値 (長さ, 範囲に収めたか)"""
    want = DEFAULT_SEC[name] if sec is None else float(sec)
    cap = min(SEC_MAX, cut_sec * CUT_RATIO)
    if budget is not None:
        cap = min(cap, budget)
    hi = max(cap, SEC_MIN)
    val = min(max(want, SEC_MIN), hi)
    return val, abs(val - want) > 1e-9


# ---------------------------------------------------------------------------
# 小さな道具

def _clamp(x, a=0.0, b=1.0):
    return a if x < a else b if x > b else x


def _io_cubic(p):
    p = _clamp(p)
    return 4 * p ** 3 if p < 0.5 else 1 - (-2 * p + 2) ** 3 / 2


def _io_quart(p):
    p = _clamp(p)
    return 8 * p ** 4 if p < 0.5 else 1 - 8 * (1 - p) ** 4


def _io_sine(p):
    return -(math.cos(math.pi * _clamp(p)) - 1) / 2


def _out_cubic(p):
    return 1 - (1 - _clamp(p)) ** 3


def _in_cubic(p):
    return _clamp(p) ** 3


def _smoothstep(a, b, x):
    t = _clamp((x - a) / (b - a))
    return t * t * (3 - 2 * t)


def _bell(p):
    """転換の真ん中で山になる（0→1→0）"""
    return math.sin(math.pi * _clamp(p))


def _lw(size, k):
    """差し色の線の太さ（px）。画面の短辺に対する割合。細くなりすぎない下限 2px"""
    return max(2, round(min(size) * k))


def _darken(im, a):
    """黒へ a だけ寄せる（0〜1）"""
    if a <= 0.002:
        return im
    lut = [int(v * (1 - a) + 0.5) for v in range(256)] * 3
    return im.point(lut)


def _paint(im, color, mask):
    """im のうち mask（L。255 で全部）の所へ color を塗る。im を書き換えて返す"""
    solid = Image.new("RGB", im.size, color)
    out = Image.composite(solid, im, mask)
    im.paste(out)
    return im


def _rect(draw, x0, y0, x1, y1, fill):
    """x1・y1 を含む矩形。空（x1<x0 または y1<y0）は何も描かない"""
    if x1 >= x0 and y1 >= y0:
        draw.rectangle([x0, y0, x1, y1], fill=fill)


def _scaled_mask(mask, a):
    """L のマスクの濃さを a 倍（0〜1）"""
    if a >= 0.999:
        return mask
    lut = [int(v * a + 0.5) for v in range(256)]
    return mask.point(lut)


def _tint_rect(im, box, color, alpha):
    """矩形 box=(x0,y0,x1,y1) に color を alpha で重ねる（im を書き換える）"""
    x0, y0, x1, y1 = (int(round(v)) for v in box)
    W, H = im.size
    x0, y0, x1, y1 = max(x0, 0), max(y0, 0), min(x1, W), min(y1, H)
    if x1 <= x0 or y1 <= y0 or alpha <= 0.003:
        return
    if alpha >= 0.997:
        im.paste(color, (x0, y0, x1, y1))
        return
    reg = im.crop((x0, y0, x1, y1))
    im.paste(Image.blend(reg, Image.new("RGB", reg.size, color), alpha), (x0, y0))


def _shadow(im, vert, edge, sign, width, a):
    """縁 edge から向き sign（+1/-1）へ width px の影（edge で濃さ a、遠ざかるほど薄れる）。vert=False は x 方向。im を書き換える"""
    W, H = im.size
    lo, hi = (edge, edge + width) if sign > 0 else (edge - width, edge)
    lim = H if vert else W
    lo_i, hi_i = max(int(math.floor(lo)), 0), min(int(math.ceil(hi)), lim)
    if hi_i <= lo_i or a <= 0.003:
        return
    pos = np.arange(lo_i, hi_i, dtype=np.float32) + 0.5
    d = (pos - edge) * sign
    k = 1.0 - a * np.clip(1.0 - d / width, 0.0, 1.0)         # 暗くする掛け率
    box = (0, lo_i, W, hi_i) if vert else (lo_i, 0, hi_i, H)
    reg = np.asarray(im.crop(box), dtype=np.float32)
    reg = reg * (k[:, None, None] if vert else k[None, :, None])
    im.paste(Image.fromarray(np.clip(reg + 0.5, 0, 255).astype(np.uint8)), box[:2])


def _bar(im, vert, pos, thick, color, alpha):
    """細い線。vert=True は縦線（x=pos）、False は横線（y=pos）"""
    W, H = im.size
    if vert:
        _tint_rect(im, (pos, 0, pos + thick, H), color, alpha)
    else:
        _tint_rect(im, (0, pos, W, pos + thick), color, alpha)


_GRID = {}


def _grid(size):
    """(x の中心 (1,W), y の中心 (H,1)) の float32。大きさごとに1つだけ持つ"""
    if _GRID.get("size") != size:
        W, H = size
        _GRID.clear()
        _GRID["size"] = size
        _GRID["x"] = (np.arange(W, dtype=np.float32) + 0.5)[None, :]
        _GRID["y"] = (np.arange(H, dtype=np.float32) + 0.5)[:, None]
    return _GRID["x"], _GRID["y"]


_POLAR = {}


def _polar(size, cx, cy):
    """中心 (cx, cy) からの (距離, 角度) の float32。転換のあいだ同じ中心なので、1つだけ持つ"""
    key = (size, round(cx, 3), round(cy, 3))
    if _POLAR.get("key") != key:
        x, y = _grid(size)
        dx, dy = x - np.float32(cx), y - np.float32(cy)
        _POLAR.clear()
        _POLAR["key"] = key
        _POLAR["r"] = np.sqrt(dx * dx + dy * dy)
        _POLAR["th"] = np.arctan2(dy + np.zeros_like(dx), dx + np.zeros_like(dy))
    return _POLAR["r"], _POLAR["th"]


def _cov_to_mask(cov):
    """0〜1 の被覆（float）を L のマスクにする"""
    return Image.fromarray((np.clip(cov, 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8))


# ---------------------------------------------------------------------------
# 第1段：矩形の貼り替えだけ

def _wipe_edge(A, B, p, P, c):
    """直線の境目が通り、境目に差し色の細線"""
    W, H = A.size
    e, lw, ac = _io_cubic(p), _lw(A.size, 0.007), c.accent
    d = P["dir"]
    out = A.copy()
    if d == "R":
        x = int(round(W * e))
        out.paste(B.crop((0, 0, x, H)), (0, 0))
        vert, pos, side = True, x - lw / 2, -1
    elif d == "L":
        x = int(round(W * (1 - e)))
        out.paste(B.crop((x, 0, W, H)), (x, 0))
        vert, pos, side = True, x - lw / 2, 1
    elif d == "D":
        y = int(round(H * e))
        out.paste(B.crop((0, 0, W, y)), (0, 0))
        vert, pos, side = False, y - lw / 2, -1
    else:
        y = int(round(H * (1 - e)))
        out.paste(B.crop((0, y, W, H)), (0, y))
        vert, pos, side = False, y - lw / 2, 1
    a = _bell(p) ** 0.6
    _bar(out, vert, pos, lw, ac, a)
    _bar(out, vert, pos + lw * 3.2 * side, max(1, round(lw * 0.35)), ac, a * 0.5)      # B 側の追い線
    return out


def _push(A, B, p, P, c):
    """2枚が連なって送られる（整数の平行移動）"""
    W, H = A.size
    e = _io_cubic(p)
    h = P["dir"] in ("L", "R")
    sg = _SIGN[P["dir"]]
    Ln = W if h else H
    off = int(round(e * Ln)) * sg
    out = Image.new("RGB", A.size)
    if h:
        out.paste(A, (off, 0))
        out.paste(B, (off - sg * W, 0))
        q = (W + off) if sg < 0 else off
    else:
        out.paste(A, (0, off))
        out.paste(B, (0, off - sg * H))
        q = (H + off) if sg < 0 else off
    lw = _lw(A.size, 0.005)
    _bar(out, h, q - lw / 2, lw, c.accent, _bell(p) ** 0.6)
    return out


def _cover(A, B, p, P, c):
    """新しい面が外から覆いかぶさる（前は少しだけ押され、暗くなる）"""
    W, H = A.size
    e = _io_cubic(p)
    h = P["dir"] in ("L", "R")
    sg = _SIGN[P["dir"]]
    Ln = W if h else H
    bo = int(round((1 - e) * Ln)) * -sg
    ao = int(round(e * Ln * 0.18)) * sg
    out = Image.new("RGB", A.size)
    out.paste(A, (ao, 0) if h else (0, ao))
    out = _darken(out, 0.45 * e)
    if h:
        edge = (W + bo) if sg > 0 else bo
    else:
        edge = (H + bo) if sg > 0 else bo
    _shadow(out, not h, edge, sg, min(A.size) * 0.06, 0.45 * _bell(p))
    out.paste(B, (bo, 0) if h else (0, bo))
    return out


def _uncover(A, B, p, P, c):
    """前の面がどいて、下から新しい面が見える。B は動かさず拡大もしない（貼り替えだけにするため、拡大は意匠として外した）"""
    W, H = A.size
    e = _io_cubic(p)
    h = P["dir"] in ("L", "R")
    sg = _SIGN[P["dir"]]
    Ln = W if h else H
    out = _darken(B, 0.4 * (1 - e))
    ao = int(round(e * Ln)) * sg
    if h:
        edge = ao if sg > 0 else W + ao
    else:
        edge = ao if sg > 0 else H + ao
    out = out.copy() if out is B else out
    _shadow(out, not h, edge, -sg, min(A.size) * 0.07, 0.5 * _bell(p))
    out.paste(A, (ao, 0) if h else (0, ao))
    return out


def _doors(A, B, p, P, c):
    """中心線から観音開きに開く。B は拡大しない（貼り替えだけにするため）"""
    W, H = A.size
    e, lw, ac = _io_cubic(p), _lw(A.size, 0.005), c.accent
    out = _darken(B, 0.35 * (1 - e))
    out = out.copy() if out is B else out
    a = _bell(p) ** 0.5
    if not P["vert"]:
        hw = W // 2
        off = int(round(e * (W - hw + lw * 2)))
        out.paste(A.crop((0, 0, hw, H)), (-off, 0))
        out.paste(A.crop((hw, 0, W, H)), (hw + off, 0))
        _bar(out, True, hw - off - lw, lw, ac, a)
        _bar(out, True, hw + off, lw, ac, a)
    else:
        hh = H // 2
        off = int(round(e * (H - hh + lw * 2)))
        out.paste(A.crop((0, 0, W, hh)), (0, -off))
        out.paste(A.crop((0, hh, W, H)), (0, hh + off))
        _bar(out, False, hh - off - lw, lw, ac, a)
        _bar(out, False, hh + off, lw, ac, a)
    return out


def _blinds(A, B, p, P, c):
    """7〜12本の帯が少しずつ遅れて開く"""
    W, H = A.size
    n, vert = P["n"], P["vert"]
    Ln = W if vert else H
    lw = max(1, _lw(A.size, 0.003))
    mask = Image.new("L", A.size, 0)
    line = Image.new("L", A.size, 0)
    dm, dl = ImageDraw.Draw(mask), ImageDraw.Draw(line)
    for i in range(n):
        k = n - 1 - i if P["rev"] else i
        q = _io_cubic(_clamp(p * 1.55 - k / n * 0.55))
        a0, a1 = round(i * Ln / n), round((i + 1) * Ln / n)
        if q <= 0:
            continue
        ln = (a1 - a0) if q >= 1 else (a1 - a0) * q
        e1 = a0 + int(round(ln))
        if vert:
            _rect(dm, a0, 0, e1 - 1, H - 1, 255)
            if q < 1:
                _rect(dl, e1, 0, e1 + lw - 1, H - 1, int(255 * (1 - q) + 0.5))
        else:
            _rect(dm, 0, a0, W - 1, e1 - 1, 255)
            if q < 1:
                _rect(dl, 0, e1, W - 1, e1 + lw - 1, int(255 * (1 - q) + 0.5))
    out = Image.composite(B, A, mask)
    return _paint(out, c.accent, line)


def _checker(A, B, p, P, c):
    """市松のマスが順に替わる（マスの中で小さく開く）"""
    W, H = A.size
    n = P["n"]
    cell = min(A.size) / n
    cols, rows = math.ceil(W / cell), math.ceil(H / cell)
    mask = Image.new("L", A.size, 0)
    dm = ImageDraw.Draw(mask)
    for j in range(rows):
        for i in range(cols):
            ii = cols - 1 - i if P["rev"] else i
            d = ((i + j) % 2) * 0.32 + 0.18 * (ii + j) / max(1, cols + rows - 2)
            t = _clamp((p - d) / 0.5)
            if t <= 0:
                continue
            x0, x1 = round(i * W / cols), round((i + 1) * W / cols)
            y0, y1 = round(j * H / rows), round((j + 1) * H / rows)
            q = _out_cubic(t)
            if t >= 1 or q > 0.97:
                _rect(dm, x0, y0, x1 - 1, y1 - 1, 255)
                continue
            w, h = (x1 - x0) * q, (y1 - y0) * q
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            _rect(dm, round(cx - w / 2), round(cy - h / 2), round(cx + w / 2) - 1, round(cy + h / 2) - 1, 255)
    return Image.composite(B, A, mask)


def _blocks(A, B, p, P, c):
    """四角いブロックが、種から決まる順で崩れて替わる。替わった所は一瞬、差し色が走る"""
    W, H = A.size
    n, side, tab = P["n"], P["side"], P["r"]
    cell = min(A.size) / n
    cols, rows = math.ceil(W / cell), math.ceil(H / cell)
    mask = Image.new("L", A.size, 0)
    flash = Image.new("L", A.size, 0)
    dm, df = ImageDraw.Draw(mask), ImageDraw.Draw(flash)
    for j in range(rows):
        for i in range(cols):
            base = tab[j][i]
            bias = (i / max(1, cols - 1)) if side == 1 else (j / max(1, rows - 1)) if side == 2 else 0.5
            r = 0.02 + 0.84 * ((0.55 * base + 0.45 * bias) if side else base)
            if p < r:
                continue
            x0, x1 = round(i * W / cols), round((i + 1) * W / cols)
            y0, y1 = round(j * H / rows), round((j + 1) * H / rows)
            _rect(dm, x0, y0, x1 - 1, y1 - 1, 255)
            f = 1 - (p - r) / 0.1
            if f > 0:
                _rect(df, x0, y0, x1 - 1, y1 - 1, int(255 * f * BLOCK_FLASH + 0.5))
    out = Image.composite(B, A, mask)
    return _paint(out, c.accent, flash)


def _slice_shift(A, B, p, P, c):
    """短冊状に切って左右（上下）へずらす。偶数番と奇数番で向きが逆"""
    W, H = A.size
    n, vert = P["n"], P["vert"]
    Ln, M = (W, H) if vert else (H, W)
    lw = max(1, _lw(A.size, 0.003))
    out = Image.new("RGB", A.size)
    for i in range(n):
        a0, a1 = round(i * Ln / n), round((i + 1) * Ln / n)
        sg = 1 if i % 2 else -1
        t = _io_cubic(_clamp((p - (i / max(1, n - 1)) * 0.3) / 0.7))
        o = int(round(t * M)) * sg
        if vert:
            sa, sb = A.crop((a0, 0, a1, H)), B.crop((a0, 0, a1, H))
            out.paste(sa, (a0, o))
            out.paste(sb, (a0, o - sg * H))
        else:
            sa, sb = A.crop((0, a0, W, a1)), B.crop((0, a0, W, a1))
            out.paste(sa, (o, a0))
            out.paste(sb, (o - sg * W, a0))
    line = Image.new("L", A.size, 0)
    dl = ImageDraw.Draw(line)
    v = int(255 * (_bell(p) ** 0.7) * 0.9 + 0.5)
    for i in range(1, n):
        a = round(i * Ln / n) - lw // 2
        if vert:
            _rect(dl, a, 0, a + lw - 1, H - 1, v)
        else:
            _rect(dl, 0, a, W - 1, a + lw - 1, v)
    return _paint(out, c.accent, line)


def _cell_feed(A, B, p, P, c):
    """升目送り。マスを読み順（縦書きなら右の列から下へ）に1マスずつ送る。送り中のマスは差し色の枠"""
    W, H = A.size
    rows = P["rows"]
    cell = H / rows
    cols = math.ceil(W / cell)
    ox = (W - cols * cell) / 2
    N = rows * cols
    lw = max(1.0, min(A.size) * 0.0016)
    k = _io_cubic(_clamp(p / 0.92)) * N
    mask = Image.new("L", A.size, 0)
    dm = ImageDraw.Draw(mask)
    ring = Image.new("L", A.size, 0)
    dr = ImageDraw.Draw(ring)
    for j in range(N):
        if P["tate"]:
            cc, rr = cols - 1 - j // rows, j % rows
        else:
            rr, cc = j // cols, j % cols
        x, y = ox + cc * cell, rr * cell
        box = [round(x), round(y), round(x + cell + 1) - 1, round(y + cell + 1) - 1]
        if j < int(k):
            _rect(dm, *box, 255)
        elif j == int(k):
            _rect(dm, *box, int(255 * (k - j) + 0.5))
            rx0, ry0, rx1, ry1 = round(x + lw * 1.5), round(y + lw * 1.5), round(x + cell - lw * 1.5), round(y + cell - lw * 1.5)
            if rx1 >= rx0 and ry1 >= ry0:
                dr.rectangle([rx0, ry0, rx1, ry1], outline=255, width=max(1, round(lw * 3)))
    out = Image.composite(B, A, mask)
    out = _paint(out, c.accent, ring)
    grid = Image.new("L", A.size, 0)
    dg = ImageDraw.Draw(grid)
    v = int(255 * 0.5 * _bell(p) + 0.5)
    for cc in range(cols + 1):
        x = round(ox + cc * cell) - int(lw // 2)
        _rect(dg, x, 0, x + max(1, round(lw)) - 1, H - 1, v)
    for rr in range(1, rows):
        y = round(rr * cell) - int(lw // 2)
        _rect(dg, 0, y, W - 1, y + max(1, round(lw)) - 1, v)
    return _paint(out, c.accent, grid)


def _rule_wipe(A, B, p, P, c):
    """罫線ワイプ。画面を行に罫して、行ごとに左（右）から1行ずつ送る。先頭に差し色のカーソル"""
    W, H = A.size
    n = P["n"]
    bh = H / n
    st = 0.5 / n
    mask = Image.new("L", A.size, 0)
    dm = ImageDraw.Draw(mask)
    cur = Image.new("L", A.size, 0)
    dc = ImageDraw.Draw(cur)
    for i in range(n):
        q = _io_cubic(_clamp((p - i * st) / (1 - (n - 1) * st)))
        y0, y1 = round(i * bh), round((i + 1) * bh)
        x = int(round(W * q))
        if q > 0 and x > 0:
            if P["rtl"]:
                _rect(dm, W - x, y0, W - 1, y1 - 1, 255)
            else:
                _rect(dm, 0, y0, x - 1, y1 - 1, 255)
        if 0 < q < 1:
            cw = max(3, round(bh * 0.14))
            xc = round(W - W * q - cw) if P["rtl"] else round(W * q)
            _rect(dc, xc, round(y0 + bh * 0.2), xc + cw - 1, round(y0 + bh * 0.8) - 1, 255)
    out = Image.composite(B, A, mask)
    out = _paint(out, c.accent, cur)
    lw = max(1, round(min(A.size) * 0.0015) + 1)
    rule = Image.new("L", A.size, 0)
    dr = ImageDraw.Draw(rule)
    v = int(255 * 0.6 * _bell(p) + 0.5)
    for i in range(1, n):
        y = round(i * bh) - lw // 2
        _rect(dr, 0, y, W - 1, y + lw - 1, v)
    return _paint(out, c.accent, rule)


def _slam_y(q, H, up):
    """短冊 1本の縦の位置（px）。q は 0〜1 の進み。落ちて弾んで着地する。q<=0 は画面の外（まだ落ちていない）"""
    if q <= 0:
        y = -float(H)
    else:
        tl = 0.62
        if q < tl:
            f = q / tl
            y = -H * (1 - f * f)
        else:
            t = (q - tl) / (1 - tl)
            y = -H * 0.06 * abs(math.sin(t * math.pi * 2)) * (1 - t)
    return -y if up else y


def _strip_slam(A, B, p, P, c):
    """短冊スラム。短冊が1本ずつ落ちて弾んで着地する（落ちる前の A は少し暗くなる）。
    SLAM_DIM が 0 でないとき（控え）は、短冊を 1フレームで動く距離に応じて暗くする（c.dp＝1フレームぶんの進みが要る）"""
    W, H = A.size
    n = P["n"]
    out = _darken(A, 0.3 * p)
    out = out.copy() if out is A else out
    dp = getattr(c, "dp", None)
    for i in range(n):
        k = n - 1 - i if P["rev"] else i
        d = k / n * 0.45
        q = _clamp((p - d) / 0.55)
        if q <= 0:
            continue
        y = _slam_y(q, H, P["up"])
        x0, x1 = round(i * W / n), round((i + 1) * W / n)
        yy = int(round(y))
        piece = B.crop((x0, 0, x1, H))
        if SLAM_DIM > 0 and dp:
            speed = abs(y - _slam_y(_clamp((p - dp - d) / 0.55), H, P["up"]))        # 1フレームで動いた距離（px）
            piece = _darken(piece, SLAM_DIM * min(1.0, speed / SLAM_DIM_REF_PX))
        out.paste(piece, (x0, yy))
        if q < 1:
            th = max(3, round(H * 0.008))
            ly = (yy - 3) if P["up"] else (yy + H - 3)
            _tint_rect(out, (x0, ly, x1, ly + th), c.accent, 0.8 * (1 - q))
    return out


# ---------------------------------------------------------------------------
# 第2段：マスクを1枚作る

def _wipe_diagonal(A, B, p, P, c):
    """斜めの帯が通過して入れ替わる。帯の先に差し色の帯が走る"""
    W, H = A.size
    e = _io_cubic(p)
    sl = P["k"] * H
    band = min(A.size) * 0.07 * _bell(p)
    span = W + abs(sl) + band * 2 + 4
    X = -abs(sl) / 2 - band - 2 + span * e                 # 境目（B はこの左）
    x, y = _grid(A.size)
    edge = np.float32(X) + np.float32(sl) * (y / np.float32(H) - np.float32(0.5))        # 行ごとの境目の x
    cov_b = np.clip(edge - x + 0.5, 0.0, 1.0)
    cov1 = np.clip(x - edge + 0.5, 0.0, 1.0) * np.clip(edge + np.float32(band) - x + 0.5, 0.0, 1.0)
    cov2 = (np.clip(x - (edge + np.float32(band * 1.35)) + 0.5, 0.0, 1.0)
            * np.clip(edge + np.float32(band * 1.6) - x + 0.5, 0.0, 1.0)) * 0.85
    if P["rev"]:
        cov_b, cov1, cov2 = cov_b[:, ::-1], cov1[:, ::-1], cov2[:, ::-1]
    out = Image.composite(B, A, _cov_to_mask(cov_b))
    if band > 0.5:
        out = _paint(out, c.accent, _cov_to_mask(cov1))
        out = _paint(out, c.accent2, _cov_to_mask(cov2))
    return out


def _wipe_clock(A, B, p, P, c):
    """中心から角度が回る（扇形）。先端に差し色の線"""
    W, H = A.size
    e = _io_cubic(p)
    cx, cy = W / 2, H / 2
    R = math.hypot(W, H) / 2 + 4
    r, th = _polar(A.size, cx, cy)
    a0 = math.radians(P["a0"])
    delta = np.mod((th - np.float32(a0)) * np.float32(P["dir"]), np.float32(2 * math.pi))
    cov = np.clip((np.float32(e * 2 * math.pi) - delta) * r + 0.5, 0.0, 1.0)
    out = Image.composite(B, A, _cov_to_mask(cov))
    a1 = a0 + e * 2 * math.pi * P["dir"]
    lw = _lw(A.size, 0.006)
    m = Image.new("L", A.size, 0)
    dm = ImageDraw.Draw(m)
    ex, ey = cx + math.cos(a1) * R, cy + math.sin(a1) * R
    dm.line([(cx, cy), (ex, ey)], fill=255, width=lw)
    dm.ellipse([cx - lw * 2.2, cy - lw * 2.2, cx + lw * 2.2, cy + lw * 2.2], fill=255)
    return _paint(out, c.accent, _scaled_mask(m, _bell(p) ** 0.5))


def _iris(A, B, p, P, c):
    """円が開く。縁に差し色の輪が2つ"""
    W, H = A.size
    cx, cy = W * P["x"], H * P["y"]
    e = _io_cubic(p)
    R = math.hypot(max(cx, W - cx), max(cy, H - cy)) + 4
    rad = R * e
    dist, _th = _polar(A.size, cx, cy)
    out = Image.composite(B, A, _cov_to_mask(np.float32(rad) - dist + 0.5))
    lw = _lw(A.size, 0.009)
    a = _bell(p) ** 0.6
    ring1 = np.clip(np.float32(lw / 2) - np.abs(dist - np.float32(rad + lw / 2)) + 0.5, 0.0, 1.0)
    out = _paint(out, c.accent, _scaled_mask(_cov_to_mask(ring1), a))
    w2 = lw * 0.4
    ring2 = np.clip(np.float32(w2 / 2) - np.abs(dist - np.float32(rad * 1.06 + lw * 2.5)) + 0.5, 0.0, 1.0)
    return _paint(out, c.accent2, _scaled_mask(_cov_to_mask(ring2), a * 0.6))


_BLOB_BINS = 2048


def _ink_blob(A, B, p, P, c):
    """墨の染みが点から広がる。うねる輪郭と、先を走る飛沫、縁に差し色のインク"""
    W, H = A.size
    cx, cy = W * P["x"], H * P["y"]
    R = math.hypot(max(cx, W - cx), max(cy, H - cy)) * 1.36
    e = _io_sine(p)
    rad = R * e
    ph = p * 2.4
    ph1, ph2, ph3 = P["ph"]
    ang = (np.arange(_BLOB_BINS, dtype=np.float64) + 0.5) / _BLOB_BINS * 2 * math.pi - math.pi
    wob = (1 + 0.13 * np.sin(ang * 3 + ph1 + ph) + 0.08 * np.sin(ang * 5 + ph2 - ph * 1.3)
           + 0.05 * np.sin(ang * 9 + ph3 + ph * 0.7)).astype(np.float32)
    dist, th = _polar(A.size, cx, cy)
    idx = np.minimum(((th + np.float32(math.pi)) * np.float32(_BLOB_BINS / (2 * math.pi))).astype(np.int32), _BLOB_BINS - 1)
    w = wob[idx]
    rim_a = 1 - _smoothstep(0.75, 0.98, p)
    rim = min(A.size) * 0.035 * (0.4 + e)
    out = A.copy()
    if rim_a > 0.01:
        cov_r = np.clip(np.float32(rad + rim) * w - dist + 0.5, 0.0, 1.0)
        m = _scaled_mask(_cov_to_mask(cov_r), rim_a)
        drops = Image.new("L", A.size, 0)
        dd = ImageDraw.Draw(drops)
        for (ua, ud, ur) in P["drop"]:
            a_ = ua * 2 * math.pi
            d_ = rad * (1.12 + 0.3 * ud) + rim
            rr = min(A.size) * (0.008 + 0.02 * ur) * _clamp(p * 4)
            if rr > 0.4:
                dd.ellipse([cx + math.cos(a_) * d_ - rr, cy + math.sin(a_) * d_ - rr, cx + math.cos(a_) * d_ + rr, cy + math.sin(a_) * d_ + rr],
                           fill=255)
        m = Image.fromarray(np.maximum(np.asarray(m), np.asarray(_scaled_mask(drops, rim_a))))
        out = _paint(out, c.accent, m)
    cov = np.clip(np.float32(rad) * w - dist + 0.5, 0.0, 1.0)
    return Image.composite(B, out, _cov_to_mask(cov))


# ---------------------------------------------------------------------------
# 第3段：リサンプルが要る

def _fit_box(size, s):
    """画面の中心を保ったまま 1/s の範囲を切り出す箱（s>1 の拡大に使う）"""
    W, H = size
    return (W / 2 - W / (2 * s), H / 2 - H / (2 * s), W / 2 + W / (2 * s), H / 2 + H / (2 * s))


def _zoom_to(im, s):
    """画面の中心から s 倍に拡大した画（s>=1。大きさは同じ）"""
    if s <= 1.0005:
        return im
    return im.resize(im.size, Image.BILINEAR, box=_fit_box(im.size, s))


def _zoom_through(A, B, p, P, c):
    """前の面が手前へ抜け、新しい面が奥から来る"""
    W, H = A.size
    sa = 1 + (P["z"] - 1) * p ** 1.4
    aa = 1 - _in_cubic(_clamp(p * 1.12))
    sb = 0.86 + 0.14 * _out_cubic(p)
    out = Image.new("RGB", A.size, c.bg)
    bw, bh = max(2, round(W * sb)), max(2, round(H * sb))
    out.paste(B.resize((bw, bh), Image.BILINEAR), ((W - bw) // 2, (H - bh) // 2))
    if aa > 0.003:
        a_s = _zoom_to(A, sa)
        out = Image.blend(out, a_s, aa)
        if p > 0.08 and aa > 0.15:
            out = Image.blend(out, _zoom_to(A, sa * (1 + 0.08 * p)), aa * 0.35)
    return out


def _affine_about_center(size, angle_deg, s):
    """画面の中心のまわりに angle_deg 回して s 倍にした像を描く AFFINE の係数（出力 → 入力）"""
    W, H = size
    cx, cy = W / 2, H / 2
    th = math.radians(angle_deg)
    cs, sn = math.cos(th), math.sin(th)
    a, b, d, e = cs / s, sn / s, -sn / s, cs / s
    return (a, b, cx - (a * cx + b * cy), d, e, cy - (d * cx + e * cy))


def _spin_out(A, B, p, P, c):
    """前の面が回りながら小さくなって抜ける"""
    W, H = A.size
    e = _in_cubic(p)
    s = 1 - e
    sb = 1.08 - 0.08 * _out_cubic(p)
    base = _darken(_zoom_to(B, sb), 0.4 * (1 - _out_cubic(p)))
    if s < 0.004:
        return base
    base = base.copy() if base is B else base
    coef = _affine_about_center(A.size, P["rot"] * e, s)
    minD = min(A.size)
    ox, oy = minD * 0.02, minD * 0.03
    sh = Image.new("L", A.size, 0)
    ImageDraw.Draw(sh).rectangle([ox, oy, ox + W, oy + H], fill=255)
    sh = sh.transform(A.size, Image.AFFINE, coef, Image.BILINEAR)
    base = _paint(base, (0, 0, 0), _scaled_mask(sh, 0.35))
    lw0 = _lw(A.size, 0.008)
    bw = int(min(max(round(lw0 / s), 1), minD // 4))
    framed = A.copy()
    ImageDraw.Draw(framed).rectangle([0, 0, W - 1, H - 1], outline=c.accent, width=bw)
    src = Image.blend(A, framed, min(1.0, p * 6))
    foot = Image.new("L", A.size, 255).transform(A.size, Image.AFFINE, coef, Image.BILINEAR)
    return Image.composite(src.transform(A.size, Image.AFFINE, coef, Image.BILINEAR), base, foot)


def _whip(A, B, p, P, c):
    """速い横ぶれ（残像のぼけ）で替わる。低い解像度で複数回重ねてから拡大して安くする"""
    W, H = A.size
    e = _io_quart(p)
    vert = P["vert"]
    Ln = H if vert else W
    sg = P["dir"]
    off = e * Ln * sg
    blur = Ln * 0.13 * _bell(p) ** 2

    def put(dst, img, o, k):
        if vert:
            dst.paste(img, (0, int(round(o * k))))
        else:
            dst.paste(img, (int(round(o * k)), 0))

    if blur < 3:
        out = Image.new("RGB", A.size, c.bg)
        put(out, A, off, 1)
        put(out, B, off - Ln * sg, 1)
        return out
    k = 1 / 3
    w, h = max(2, round(W * k)), max(2, round(H * k))
    a_s, b_s = A.resize((w, h), Image.BOX), B.resize((w, h), Image.BOX)
    n = 12
    acc = None
    for i in range(n):
        o = (i / (n - 1) - 0.5) * blur
        s_i = Image.new("RGB", (w, h), c.bg)
        put(s_i, a_s, off + o, k)
        put(s_i, b_s, off - Ln * sg + o, k)
        acc = s_i if acc is None else Image.blend(acc, s_i, 1 / (i + 1))
    return acc.resize(A.size, Image.BILINEAR)


def _tiles_fall(A, B, p, P, c):
    """タイルに割れて落ちて替わる。タイルは1枚ずつ回りながら縮んで落ちる"""
    W, H = A.size
    n = P["n"]
    cell = max(W, H) / n
    cols, rows = math.ceil(W / cell), math.ceil(H / cell)
    base = _darken(B, 0.3 * (1 - _out_cubic(p)))
    base = base.copy() if base is B else base
    cx, cy = W * P["x"], H * P["y"]
    D = math.hypot(W, H)
    still = Image.new("L", A.size, 0)
    ds = ImageDraw.Draw(still)
    moving = []
    for j in range(rows):
        for i in range(cols):
            x0, x1 = round(i * W / cols), round((i + 1) * W / cols)
            y0, y1 = round(j * H / rows), round((j + 1) * H / rows)
            r3, r4, r5, r6 = P["cells"][j][i]
            d = 0.5 * math.hypot((x0 + x1) / 2 - cx, (y0 + y1) / 2 - cy) / D * 1.4 + 0.08 * r3
            t = _clamp((p - min(0.55, d)) / 0.45)
            if t <= 0:
                _rect(ds, x0, y0, x1 - 1, y1 - 1, 255)
            else:
                moving.append((x0, y0, x1, y1, t, r4, r5, r6))
    out = Image.composite(A, base, still)
    lw = max(1, round(min(A.size) * 0.002))
    for (x0, y0, x1, y1, t, r4, r5, r6) in moving:
        a = 1 - _smoothstep(0.7, 1.0, t)
        if a <= 0.003:
            continue
        w_, h_ = x1 - x0, y1 - y0
        dx = (r4 * 2 - 1) * W * 0.12 * t
        dy = (t * t * 1.25 - r6 * 0.08 * t) * H
        rot = (r5 * 2 - 1) * 70 * t
        s = 1 - 0.25 * t
        tile = A.crop((x0, y0, x1, y1))
        edge = Image.new("L", tile.size, 0)
        de = ImageDraw.Draw(edge)
        de.rectangle([0, 0, tile.size[0] - 1, tile.size[1] - 1], outline=int(255 * 0.35 + 0.5), width=lw)
        tile = Image.composite(Image.new("RGB", tile.size, (0, 0, 0)), tile, edge)
        sw, sh = max(1, round(w_ * s)), max(1, round(h_ * s))
        rgba = tile.resize((sw, sh), Image.BILINEAR).convert("RGBA")
        al = Image.new("L", (sw, sh), int(255 * a + 0.5))
        rgba.putalpha(al)
        rgba = rgba.rotate(-rot, resample=Image.BICUBIC, expand=True)
        px = round(x0 + w_ / 2 + dx - rgba.size[0] / 2)
        py = round(y0 + h_ / 2 + dy - rgba.size[1] / 2)
        out.paste(rgba, (px, py), rgba)
    return out


def _pixelate(A, B, p, P, c):
    """モザイクが粗くなって、戻ったら替わっている"""
    W, H = A.size
    maxb = min(A.size) / P["k"]

    def pix(im, t):
        bs = 1 + (maxb - 1) * t
        if bs < 1.6:
            return im
        w, h = max(1, math.ceil(W / bs)), max(1, math.ceil(H / bs))
        small = im.resize((w, h), Image.BILINEAR)
        big = small.resize((max(1, round(w * bs)), max(1, round(h * bs))), Image.NEAREST)
        out = Image.new("RGB", A.size)
        out.paste(big, (0, 0))
        return out

    ta = _in_cubic(_clamp(p / 0.55))
    tb = _in_cubic(_clamp((1 - p) / 0.55))
    x = _smoothstep(0.4, 0.6, p)
    pa = pix(A, ta)
    if x <= 0.003:
        return pa.copy() if pa is A else pa
    return Image.blend(pa, pix(B, tb), x)


_CUBE_N = 28          # 面を割る帯の本数（JIZURA の仕上げ品質の値）


def _cube(A, B, p, P, c):
    """立方体が1面転がる。縦の帯を1本ずつ拡縮して遠近をつける"""
    W, H = A.size
    D, f = 3.4, 2.4
    phi = _io_cubic(p) * math.pi / 2
    cs, sn = math.cos(phi), math.sin(phi)
    dr = P["dir"]
    bg0 = tuple(c.bg_prev[i] + (c.bg[i] - c.bg_prev[i]) * p for i in range(3))
    back = tuple(int(round(v * 0.45)) for v in bg0)
    out = Image.new("RGB", A.size, back)

    def prj(x, z):
        xr = (x * cs - z * sn) * dr
        zr = x * sn + z * cs
        k = f / (D - zr)
        return W / 2 + xr * k * W / 2, k * H / 2

    def face(im, e0, e1, shade):
        N = _CUBE_N
        q0, q1 = prj(*e0), prj(*e1)
        if (q1[0] - q0[0]) * dr <= 0.5:
            return
        prev = q0
        for k in range(1, N + 1):
            u = k / N
            q = prj(e0[0] + (e1[0] - e0[0]) * u, e0[1] + (e1[1] - e0[1]) * u)
            xa, xb = min(prev[0], q[0]), max(prev[0], q[0])
            hh = (prev[1] + q[1]) / 2
            su = (k - 1) / N if dr > 0 else 1 - k / N
            sx0, sx1 = round(su * W), round((su + 1 / N) * W)
            dw, dh = math.ceil(xb) - math.floor(xa) + 1, max(1, round(hh * 2))
            if sx1 > sx0 and dw > 0:
                out.paste(im.crop((sx0, 0, sx1, H)).resize((dw, dh), Image.BILINEAR), (math.floor(xa), round(H / 2 - hh)))
            prev = q
        if shade > 0.005:
            m = Image.new("L", A.size, 0)
            ImageDraw.Draw(m).polygon([(q0[0], H / 2 - q0[1]), (q1[0], H / 2 - q1[1]), (q1[0], H / 2 + q1[1]), (q0[0], H / 2 + q0[1])], fill=255)
            _paint(out, (0, 0, 0), _scaled_mask(m, shade))

    face(A, (-1, 1), (1, 1), 0.55 * (1 - cs))      # A＝正面（辺 (-1,1)→(1,1)）
    face(B, (1, 1), (1, -1), 0.55 * (1 - sn))      # B＝側面（辺 (1,1)→(1,-1)）
    return out


def _pivot_coef(size, px, py, angle_deg):
    """点 (px, py) のまわりに画像を angle_deg 回す AFFINE の係数（出力 → 入力。回す向きは _affine_about_center と同じ）"""
    th = math.radians(angle_deg)
    cs, sn = math.cos(th), math.sin(th)
    a, b, d, e = cs, sn, -sn, cs
    return (a, b, px - (a * px + b * py), d, e, py - (d * px + e * py))


def _corner_swing(A, B, p, P, c):
    """前の面が画面の角を軸に90度振れて抜け、今の面が反対側から同じ角を軸に振れて入る（四分の一回転で次の行へ）。spin_out は中心で回る。
    面が回って空いた所は地の色。縫い目に差し色の細線"""
    W, H = A.size
    cn = P["c"]
    px = W if cn in (1, 2) else 0
    py = 0 if cn >= 2 else H
    sg = 1 if cn in (0, 2) else -1
    e = _io_cubic(p)
    bg0 = tuple(int(round(c.bg_prev[i] + (c.bg[i] - c.bg_prev[i]) * p)) for i in range(3))
    out = Image.new("RGB", A.size, bg0)
    full = Image.new("L", A.size, 255)
    for im, ang, dark in ((B, -90 * sg * (1 - e), 0.35 * (1 - e)), (A, 90 * sg * e, 0.25 * e)):
        coef = _pivot_coef(A.size, px, py, ang)
        src = _darken(im, dark)
        out = Image.composite(src.transform(A.size, Image.AFFINE, coef, Image.BILINEAR), out, full.transform(A.size, Image.AFFINE, coef, Image.BILINEAR))
    lw = _lw(A.size, 0.006)
    a = math.radians(90 * sg * e)
    vy = -1 if py else 1          # 軸から画面の縦の辺が伸びる向き（下の角は上へ、上の角は下へ）
    dx, dy = -math.sin(a) * vy * H, math.cos(a) * vy * H
    col = tuple(int(bg0[i] + (c.accent[i] - bg0[i]) * _bell(p)) for i in range(3))
    ImageDraw.Draw(out).line([(px, py), (px + dx, py + dy)], fill=col, width=lw)
    return out


_FUNCS = {
    "wipe_edge": _wipe_edge, "push": _push, "cover": _cover, "uncover": _uncover, "doors": _doors, "blinds": _blinds,
    "checker": _checker, "blocks": _blocks, "slice_shift": _slice_shift, "cell_feed": _cell_feed, "rule_wipe": _rule_wipe,
    "strip_slam": _strip_slam, "wipe_diagonal": _wipe_diagonal, "wipe_clock": _wipe_clock, "iris": _iris, "ink_blob": _ink_blob,
    "zoom_through": _zoom_through, "spin_out": _spin_out, "whip": _whip, "tiles_fall": _tiles_fall, "pixelate": _pixelate, "cube": _cube, "corner_swing": _corner_swing,
}


class Ctx:
    """描画の文脈。bg＝今のカットの地の色、bg_prev＝前のカットの地の色、accent・accent2＝差し色（どちらの地にも読める色）。色は RGB の整数3つ"""

    def __init__(self, bg, bg_prev, accent, accent2=None):
        self.bg, self.bg_prev, self.accent = tuple(bg), tuple(bg_prev), tuple(accent)
        self.accent2 = tuple(accent2) if accent2 is not None else self.accent
        self.dp = None      # 1フレームぶんの進み（blend が呼ぶたびに入れる。シャッターと strip_slam の控えが使う）


_LIN_LUT = None
_ENC_LUT = None
_ENC_N = 16383


def _lin_tables():
    """sRGB の 0〜255 → 線形（光の量。float32）の表と、線形 0〜1 を 16383 段にしたものから sRGB 0〜255 へ戻す表。同じ値を平均しても元の値に戻る細かさ"""
    global _LIN_LUT, _ENC_LUT
    if _LIN_LUT is None:
        v = np.arange(256, dtype=np.float64) / 255.0
        _LIN_LUT = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4).astype(np.float32)
        x = np.arange(_ENC_N + 1, dtype=np.float64) / _ENC_N
        enc = np.where(x <= 0.0031308, x * 12.92, 1.055 * np.power(x, 1 / 2.4) - 0.055)
        _ENC_LUT = np.clip(np.rint(enc * 255.0), 0, 255).astype(np.uint8)
    return _LIN_LUT, _ENC_LUT


MEAN_THREADS = max(1, min(4, os.cpu_count() or 1))   # 平均を横の帯に分けて並べて計算する数（1 なら分けない）。結果は帯の数に依らない（画素ごとの計算なので）
MEAN_BAND_MIN_H = 480                                # この高さ未満の画は分けない（点検用の小さな画）
_MEAN_POOL = None


def _mean_pool():
    global _MEAN_POOL
    if _MEAN_POOL is None:
        _MEAN_POOL = ThreadPoolExecutor(max_workers=MEAN_THREADS, thread_name_prefix="mean_linear")
    return _MEAN_POOL


def _mean_band(arrs, y0, y1, lin, enc):
    """画の行 y0〜y1 だけを、光の量（線形）で平均して sRGB に戻す（画素ごとの計算。帯に分けても全体で計算しても同じ値）"""
    acc = None
    for u in arrs:
        a = lin[u[y0:y1]]
        acc = a if acc is None else acc + a
    acc *= np.float32(1.0 / len(arrs))
    idx = np.rint(acc * np.float32(_ENC_N)).astype(np.int32)
    return enc[idx]


def _mean_linear(images):
    """RGB の画像の並びを、光の量（線形）で平均する。全部同じ画像（同じ物）ならそれをそのまま返す。
    大きい画は横の帯に分けて並べて計算する（numpy の表引きは GIL を離すので速くなる。1 画素ごとの計算で、足す順も同じ＝帯に分けても出力は 1 ビットも変わらない）"""
    if all(im is images[0] for im in images):
        return images[0]
    lin, enc = _lin_tables()
    arrs = [np.asarray(im) for im in images]
    h = arrs[0].shape[0]
    if MEAN_THREADS <= 1 or h < MEAN_BAND_MIN_H:
        return Image.fromarray(_mean_band(arrs, 0, h, lin, enc))
    cuts = [h * i // MEAN_THREADS for i in range(MEAN_THREADS + 1)]
    parts = list(_mean_pool().map(lambda ab: _mean_band(arrs, ab[0], ab[1], lin, enc), zip(cuts[:-1], cuts[1:])))
    return Image.fromarray(np.concatenate(parts))


def _blend_one(name, A, B, p, prm, ctx):
    if not p > 0:
        return A
    if p >= 1:
        return B
    return _FUNCS[name](A, B, p, prm, ctx)


def blend(name, A, B, p, prm, ctx, dp=None):
    """A（前のカットの最後の画）と B（今のカットの画）を進み p で合成する。p<=0 は A、p>=1 は B をそのまま返す。A・B は書き換えない。
    dp＝1フレームぶんの進み（1 / (fps × つなぎの秒数)）。SHUTTER にある部品は、dp があるとき 1フレームの中の SHUTTER[name] 個の時刻（p から p+dp までを等分した各区間の真ん中。シャッターがフレームの時刻から次のフレームまで開いている形）を
    描いて光の量で平均する（シャッター）。dp が無い（None）ときは p の 1枚だけ描く"""
    if name not in _FUNCS:
        raise ValueError(f"つなぎ '{name}' は作っていません")
    if not p > 0:
        return A
    if p >= 1:
        return B
    ctx.dp = dp
    n = SHUTTER.get(name, 0)
    if n and dp:
        if n < SHUTTER_MIN:
            raise ValueError(f"シャッターの分割は {SHUTTER_MIN} 以上が要ります（{name}: {n}）。2分割では足りません")
        out = _mean_linear([_blend_one(name, A, B, p + dp * ((k + 0.5) / n), prm, ctx) for k in range(n)])
        if out is A or out is B:        # 全部の時刻が A（または B）に落ちた＝平均しても元のまま。転換の途中では A／B をそのまま返さない
            out = out.copy()
    else:
        out = _FUNCS[name](A, B, p, prm, ctx)
    if out.mode != "RGB" or out.size != A.size:
        raise RuntimeError(f"つなぎ {name} の戻りが RGB・{A.size} ではありません（{out.mode}・{out.size}）")
    return out


# ---------------------------------------------------------------------------
# 点検

def selftest(size=(216, 384)):
    """小さな画で全部品を回し、戻りの形・端の守り・A と B を書き換えないこと・同じ入力で同じ出力になることを確かめる。食い違いの文の一覧を返す（空なら一致）"""
    bad = []
    W, H = size
    A = Image.fromarray((np.indices((H, W)).sum(axis=0) % 251).astype(np.uint8)).convert("RGB")
    B = A.transpose(Image.FLIP_LEFT_RIGHT).point([255 - v for v in range(256)] * 3)
    a0, b0 = A.tobytes(), B.tobytes()
    ctx = Ctx((10, 10, 20), (200, 190, 170), (255, 90, 60), (240, 240, 240))
    for name in KINDS:
        prm = params(name, 7, 3, size)
        if params(name, 7, 3, size) != prm:
            bad.append(f"{name}: 同じ (種, 境目の番号) でパラメータが変わります")
        if blend(name, A, B, 0.0, prm, ctx) is not A or blend(name, A, B, 1.0, prm, ctx) is not B:
            bad.append(f"{name}: p<=0 は A、p>=1 は B をそのまま返すはずです")
        for p in (0.1, 0.35, 0.5, 0.75, 0.95):
            try:
                o1 = blend(name, A, B, p, prm, ctx)
                o2 = blend(name, A, B, p, prm, ctx)
            except Exception as e:  # noqa: BLE001
                bad.append(f"{name} p={p}: 例外 {type(e).__name__}: {e}")
                break
            if o1.tobytes() != o2.tobytes():
                bad.append(f"{name} p={p}: 同じ入力で出力が変わります")
            if o1 is A or o1 is B:
                bad.append(f"{name} p={p}: 途中の進みで A／B をそのまま返しています")
        if A.tobytes() != a0 or B.tobytes() != b0:
            bad.append(f"{name}: A または B を書き換えました")
            A, B = Image.frombytes("RGB", size, a0), Image.frombytes("RGB", size, b0)
    for name in KINDS:
        if name not in DEFAULT_SEC:
            bad.append(f"{name}: DEFAULT_SEC にありません")
    # シャッター：名前が部品にある・分割は下限以上・A／B を書き換えない・同じ入力で同じ出力・転換の途中で A／B をそのまま返さない・端は dp があっても A／B のまま
    for name, n in SHUTTER.items():
        if name not in KINDS:
            bad.append(f"シャッター: '{name}' は部品にありません")
            continue
        if n < SHUTTER_MIN:
            bad.append(f"シャッター: {name} の分割 {n} は下限 {SHUTTER_MIN} 未満です")
            continue
        prm = params(name, 7, 3, size)
        dp = 1.0 / (30 * DEFAULT_SEC[name])
        if blend(name, A, B, 0.0, prm, ctx, dp) is not A or blend(name, A, B, 1.0, prm, ctx, dp) is not B:
            bad.append(f"{name}（シャッター）: p<=0 は A、p>=1 は B をそのまま返すはずです")
        for p in (dp * 0.2, 0.1, 0.5, 0.95, 1 - dp * 0.2):
            o1, o2 = blend(name, A, B, p, prm, ctx, dp), blend(name, A, B, p, prm, ctx, dp)
            if o1.tobytes() != o2.tobytes():
                bad.append(f"{name}（シャッター） p={p:.3f}: 同じ入力で出力が変わります")
            if o1 is A or o1 is B:
                bad.append(f"{name}（シャッター） p={p:.3f}: 途中の進みで A／B をそのまま返しています")
        if A.tobytes() != a0 or B.tobytes() != b0:
            bad.append(f"{name}（シャッター）: A または B を書き換えました")
    flat = Image.new("RGB", size, (37, 91, 200))
    if _mean_linear([flat, flat.copy(), flat.copy()]).tobytes() != flat.tobytes():
        bad.append("線形の平均: 同じ画 3枚を平均しても元の画に戻りません")
    return bad


if __name__ == "__main__":
    problems = selftest()
    print(f"つなぎ {len(KINDS)} 本（第1段 {len(STAGE1)}・第2段 {len(STAGE2)}・第3段 {len(STAGE3)}）")
    for q in problems:
        print("食い違い：" + q)
    print("一致" if not problems else f"{len(problems)} 件の食い違い")
    sys.exit(1 if problems else 0)
