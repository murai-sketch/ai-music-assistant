# -*- coding: utf-8 -*-
"""direction の light_bands：光の帯（コピー機の光が紙の上を上から下へ通る）。背景の地（質感ありの地）の明るい側だけを変え、字の下を通る。

書き方（最上位。テーマのある曲だけ）：
  "light_bands": [
    {"exit": <秒>,          # 必須。帯の芯が画面の下の端へ抜ける時刻
     "seconds": <秒>,       # 必須。芯が画面の上端から下端へ抜けるまでの長さ（芯は exit − seconds に上端、exit に下端）
     "swap_line": <行番号>, # 任意。この行の背景（配色）へ、芯が通った所から替わる（芯より上を替わった後の地で塗る）
     "gain": 0.08, "core_px": 7, "tail_px": 240, "tail_level": 0.55}   # 任意（形と明るさ。書かなければ左の値）
  ]
  明るさ：帯の下の画素の線形の明るさに 1 + gain × p を掛ける（R・G・B に同じ倍率。sRGB を線形に戻して掛け、戻す。白は足さない）。
  p：芯（縦 core_px）＝1、芯の上側の尾 tail_px ＝ tail_level × (1 − s)²（s は芯から尾の端までの 0〜1）。
  止めるもの（書き出しの前）：芯が画面を通る間（exit − seconds〜exit。swap_line があれば、地が替わるコマまで）に、字が表示されている行があるとき／
  swap_line の地が替わるコマが芯の抜けた後 1 コマの内でないとき／替わる前の地が一定でないとき。
  書かない曲は、このファイルを通らない（1ビットも変わらない）。"""
import math

import numpy as np
from PIL import Image

KEYS = {"exit", "seconds", "swap_line", "gain", "core_px", "tail_px", "tail_level"}
DEFAULTS = {"gain": 0.08, "core_px": 7, "tail_px": 240, "tail_level": 0.55}


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate(spec, n_lines, LookError, hidden=frozenset()):
    """書き方の検査（時刻と字の有無はここでは見ない。描画器が組み立つときに _bind で見る）"""
    if not isinstance(spec, list) or not spec:
        raise LookError("direction: light_bands は項目の配列（1つ以上）で書いてください")
    prev = None
    for i, it in enumerate(spec):
        w = f"light_bands[{i}]"
        if not isinstance(it, dict) or not {"exit", "seconds"} <= set(it) or not set(it) <= KEYS:
            raise LookError(f"direction: {w} は exit・seconds（必須）と swap_line・gain・core_px・tail_px・tail_level（任意）で書いてください")
        if not _num(it["exit"]) or it["exit"] <= 0:
            raise LookError(f"direction: {w}.exit は正の秒で書いてください")
        if not _num(it["seconds"]) or not 0.2 <= it["seconds"] <= 10:
            raise LookError(f"direction: {w}.seconds は 0.2〜10 秒で書いてください")
        if it["exit"] - it["seconds"] < 0:
            raise LookError(f"direction: {w} は芯が上端に入る時刻（exit − seconds）が負です")
        if prev is not None and it["exit"] - it["seconds"] < prev["exit"]:
            raise LookError(f"direction: {w} は前の項目の芯が抜ける前に始まります（exit の昇順・芯の通る間が重ならないように書いてください）")
        prev = it
        if "swap_line" in it:
            sl = it["swap_line"]
            if isinstance(sl, bool) or not isinstance(sl, int) or not 2 <= sl <= n_lines:
                raise LookError(f"direction: {w}.swap_line は行番号（2〜{n_lines}）で書いてください")
            if sl in hidden:
                raise LookError(f"direction: {w}.swap_line は字幕に出さない行（hidden）です。地が替わる時刻が決まりません")
        for k, lo, hi, lo_open in (("gain", 0.0, 0.1, True), ("core_px", 0, 40, True), ("tail_px", 0, 480, False), ("tail_level", 0.0, 1.0, False)):
            if k in it and (not _num(it[k]) or (it[k] <= lo if lo_open else it[k] < lo) or it[k] > hi):
                raise LookError(f"direction: {w}.{k} は {lo}{'より大きく' if lo_open else '以上'}{hi} 以下の数で書いてください")


def _lin_lut():
    a = np.arange(256, dtype=np.float32) / 255
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4).astype(np.float32)


_LUT = _lin_lut()


def _enc(l):
    l = np.clip(l, 0, 1)
    return np.where(l <= 0.0031308, 12.92 * l, 1.055 * np.power(l, 1 / 2.4) - 0.055) * 255


class LightBands:
    def __init__(self, spec, height):
        self.H = int(height)
        self.items = []
        for it in spec:
            d = dict(DEFAULTS)
            d.update(it)
            d["k_sw"] = None
            self.items.append(d)
        self._new = {}

    def bind(self, r, LookError):
        """組み立ての後（行の見え始め・表示の終わりが決まった後）：字の有無・地の替わるコマを調べ、止めるものは LookError。swap_line の替わるコマを決める"""
        fps = 30
        for i, d in enumerate(self.items):
            w = f"light_bands[{i}]"
            t0 = d["exit"] - d["seconds"]
            k_hi = int(math.floor(d["exit"] * fps + 1e-9))        # 芯が画面の中にいる最後のコマ
            if d.get("swap_line") is not None:
                js = [j for j, c in enumerate(r.plan) if c["index"] == d["swap_line"]]
                if not js:
                    raise LookError(f"direction: {w}.swap_line の行{d['swap_line']} が描かれる行にありません")
                j = js[0]
                k = int(math.ceil(r._switch_starts[j] * fps - 1e-9))
                while r._switch_index(k / fps) < j:
                    k += 1
                while k > 0 and r._switch_index((k - 1) / fps) >= j:
                    k -= 1
                d["k_sw"] = k
                if not 0 <= k - d["exit"] * fps <= 1.0 + 1e-6:
                    raise LookError(f"direction: {w}：行{d['swap_line']} の地が替わるコマ（{k / fps:.3f}秒）が、芯が抜ける時刻（{d['exit']:.3f}秒）の後 1 コマの内にありません"
                                    f"（芯が抜けてから地が替わるまでを空けない）")
                k_hi = max(k_hi, k - 1)
                c0 = tuple(int(round(v)) for v in r.bg_color_at(t0))
                c1 = tuple(int(round(v)) for v in r.bg_color_at((k - 1) / fps))
                c2 = tuple(int(round(v)) for v in r.bg_color_at(k / fps))
                if c2 == c1:
                    raise LookError(f"direction: {w}：行{d['swap_line']} の所で地の色が替わりません（替わる所にだけ swap_line を書けます）")
                kk = int(math.ceil(t0 * fps - 1e-9))
                if any(tuple(int(round(v)) for v in r.bg_color_at(x / fps)) != c0 for x in range(kk, k)) or c0 != c1:
                    raise LookError(f"direction: {w}：替わる前の地が、芯の通る間に一定ではありません（背景の補間の途中には書けません）")
            k_lo = int(math.ceil(t0 * fps - 1e-9))
            for j, c in enumerate(r.plan):
                first = int(math.ceil(r.handoff[j] * fps - 1e-9))        # 行が描かれる最初のコマ
                last = int(math.floor(r.shown_until[j] * fps + 1e-9))     # 表示の終わりのコマ（その時刻まで）
                if first <= k_hi and last >= k_lo:
                    raise LookError(f"direction: {w}：芯が通る間（{k_lo / fps:.3f}〜{k_hi / fps:.3f}秒）に行{c['index']} が表示されています"
                                    f"（描かれるコマ {max(first, k_lo)}〜{min(last, k_hi)}）。光の帯は字の無い間にだけ通せます")

    def _rows(self, d, cy):
        ys = np.arange(self.H, dtype=np.float32)
        core, tail = d["core_px"], d["tail_px"]
        top = cy - core
        cov = np.clip(np.minimum(ys + 1, cy) - np.maximum(ys, top), 0, 1)
        s = (top - (ys + 0.5)) / tail if tail else np.full(self.H, -1.0, np.float32)
        tl = np.where((s >= 0) & (s < 1), d["tail_level"] * (1 - s) ** 2, 0.0)
        return np.maximum(cov, tl).astype(np.float32)

    def apply(self, frame, t, themed_bg):
        """背景の画（PIL）に帯を掛けて返す。帯の無い時刻は frame をそのまま返す（同じ物）。themed_bg(t)＝時刻 t の質感ありの地の画（swap_line 用）"""
        H = self.H
        arr = None
        for d in self.items:
            e = d["exit"]
            cy = H * (t - (e - d["seconds"])) / d["seconds"]
            k_sw = d["k_sw"]
            swapping = k_sw is not None and t < k_sw / 30 - 1e-9
            if cy - d["core_px"] - d["tail_px"] >= H or cy <= 0:
                if not (swapping and 0 < cy):
                    continue
            if swapping and cy > 0:
                if k_sw not in self._new:
                    self._new[k_sw] = np.asarray(themed_bg(k_sw / 30)).copy()
                if arr is None:
                    arr = np.asarray(frame).copy()
                yb = int(min(H, max(0, round(cy - d["core_px"] / 2))))
                arr[:yb] = self._new[k_sw][:yb]
            p = self._rows(d, cy)
            rows = np.nonzero(p > 1e-4)[0]
            if rows.size == 0:
                continue
            if arr is None:
                arr = np.asarray(frame).copy()
            sub = _LUT[arr[rows]] * (1 + d["gain"] * p[rows])[:, None, None]
            arr[rows] = np.clip(np.rint(_enc(sub)), 0, 255).astype(np.uint8)
        if arr is None:
            return frame
        return Image.fromarray(arr)
