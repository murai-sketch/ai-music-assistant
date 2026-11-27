# -*- coding: utf-8 -*-
"""
kinetic_motion.py
入り（enter）・保持（hold）・退場（exit）の増補（W6）。原理は kinetic_motion_p.py のコード、意匠は motions/<群>/<原理>/<意匠>.json。

  群    原理（このファイルの PRINCIPLES に登録）
  enter word_land・word_cycle・train・push_steps・key_focus・glyph_zoom・rule_line・glyph_sub・window・retype・scheduled・item_glitch・waver・mask
  exit  push_steps・train・key_focus・rule_line・glyph_sub・window・word_leave・zoom_into・scheduled・turn・mask・item_glitch・fold
  hold  word_motion・line_motion・glyph_pick

意匠は JSON で増やす（コードを足さない）。形は原理ごとの _SCHEMA（kinetic_motion_p.py の register）が持つ。足した JSON は読み込み時に検査し、
未知の項目・範囲外の値は DesignError で止める。direction の行の項目 entrance・hold・exit に意匠の名前（例：word_slam）を書く。
自動の割り当て（kinetic_auto）に入れるものは登録表（kinetic_parts）の tags が決める。

動きの結果は「字ごとの状態（GS）」と「行まるごとの状態（Out の item 項目・描く線や形・窓）」で返す。時刻に依らない関数ではなく、時刻 t の関数
（乱数は kinetic_points._crc から決める。フレームの番号 step を鍵に入れて、同じフレームは同じ答え）。
描画は kinetic._Cut（glyph_state が位置・大きさ・傾き・不透明度を、draw が横伸縮・斜め・色・字の差し替え・窓・線を担当）。

公開されているアプリの動きの部品を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。
"""

import bisect
import json
import math
from pathlib import Path

import kinetic_points

HERE = Path(__file__).resolve().parent
MOTION_DIR = HERE / "motions"
PHASES = ("enter", "hold", "exit")
FPS = 30


class DesignError(ValueError):
    pass


def _fail(where, msg):
    raise DesignError(f"動きの意匠 {where}: {msg}")


# ---------------------------------------------------------------------------
# 小さな道具（イージング・乱数）

def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def lerp(a, b, t):
    return a + (b - a) * t


def smooth(a, b, x):
    t = clamp((x - a) / (b - a)) if b != a else (1.0 if x >= b else 0.0)
    return t * t * (3 - 2 * t)


def out_expo(x):
    x = clamp(x)
    return 1.0 if x >= 1 else 1 - 2 ** (-10 * x)


def out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def in_cubic(x):
    x = clamp(x)
    return x * x * x


def in_quad(x):
    x = clamp(x)
    return x * x


def in_out_cubic(x):
    x = clamp(x)
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def in_out_sine(x):
    x = clamp(x)
    return -(math.cos(math.pi * x) - 1) / 2


def out_back(x, s=1.9):
    x = clamp(x)
    c = s + 1
    return 1 + c * (x - 1) ** 3 + s * (x - 1) ** 2


def out_elastic(x):
    x = clamp(x)
    if x == 0 or x == 1:
        return x
    return 2 ** (-10 * x) * math.sin((x * 10 - 0.75) * (math.tau / 3)) + 1


def bounce_e(x):
    n1, d1 = 7.5625, 2.75
    if x < 1 / d1:
        return n1 * x * x
    if x < 2 / d1:
        x -= 1.5 / d1
        return n1 * x * x + 0.75
    if x < 2.5 / d1:
        x -= 2.25 / d1
        return n1 * x * x + 0.9375
    x -= 2.625 / d1
    return n1 * x * x + 0.984375


def bell(x):
    return math.sin(math.pi * clamp(x))


def kick(t, k=9.0, f=26.0):
    """0 から出て減衰しながら揺れる（t は秒）"""
    return 0.0 if t <= 0 else math.exp(-k * t) * math.sin(f * t)


def stagger(p, k, n, spread):
    """n 個の k 番目の局所の進み。spread は時間のうち、ずらしに使う割合"""
    return clamp((p - (k / (n - 1) if n > 1 else 0.0) * spread) / (1 - spread))


def hh(*a):
    """乱数の鍵 → 整数（kinetic_points._crc。kinetic._hash01 とは別）"""
    return kinetic_points._crc("motion", *a)


def rr(*a):
    return hh(*a) / 4294967296.0


def rs(*a):
    return rr(*a) * 2 - 1


def noise1(x, seed=0):
    """なめらかな 1 次元の値雑音（-1〜1）"""
    i = math.floor(x)
    u = x - i
    u = u * u * (3 - 2 * u)
    return lerp(rs(seed, i), rs(seed, i + 1), u)


def rot_v(x, y, deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return x * c - y * s, x * s + y * c


# ---------------------------------------------------------------------------
# 字ごとの状態と結果

class GS:
    """1字の状態。字の中心の位置のずれ（dx, dy。行の座標＝アンカーからの相対 px）・その場で拡縮する倍率（s, sx, sy）・傾き（rot 度。時計回りが正）・
    斜め（skew 度）・不透明度の倍率（a）・色の置き換え（color）・字の差し替え（ch）・白抜き（outline）・窓（clipx・clipy＝字の中心からの px の範囲。字の外へ出る分は描かない）"""
    __slots__ = ("hide", "dx", "dy", "s", "sx", "sy", "rot", "skew", "a", "color", "ch", "outline", "clipx", "clipy", "pieces")

    def __init__(self, **k):
        self.hide = False
        self.dx = self.dy = 0.0
        self.s = self.sx = self.sy = 1.0
        self.rot = self.skew = 0.0
        self.a = 1.0
        self.color = None
        self.ch = None
        self.outline = False
        self.clipx = self.clipy = None
        self.pieces = None      # (列数, 行数, 関数)：字を格子の小片に割り、小片ごとに動かす。関数 f(cx, cy, i, j) → None（描かない）／"id"（そのまま）／(dx, dy, rot, sx, sy, a)。cx・cy は字の中での小片の中心（-0.5〜0.5）
        for key, v in k.items():
            setattr(self, key, v)

    def identity(self):
        return (not self.hide and not self.dx and not self.dy and self.s == 1.0 and self.sx == 1.0 and self.sy == 1.0 and not self.rot
                and not self.skew and self.a == 1.0 and self.color is None and self.ch is None and not self.outline
                and self.clipx is None and self.clipy is None and self.pieces is None)


HIDE = GS(hide=True)


class Item:
    """行まるごとの状態：位置のずれ（dx, dy）・不透明度の倍率（a）・拡縮（s。アンカーを中心に）・傾き（rot 度）・色の置き換え（color）"""
    __slots__ = ("dx", "dy", "a", "s", "rot", "color")

    def __init__(self):
        self.dx = self.dy = 0.0
        self.a = 1.0
        self.s = 1.0
        self.rot = 0.0
        self.color = None


class Out:
    """原理の関数の戻り値。g＝字ごとの GS（None は恒等）、item＝行まるごと、post＝字の上に描く線や形、mask＝窓（多角形で切り抜く／切り取る）、echo＝行の複写"""

    def __init__(self, n):
        self.g = [None] * n
        self.item = Item()
        self.post = []        # ("line", [(x, y)…], rgb, 太さ px, 不透明度) / ("rect", x, y, w, h, rgb, a) / ("circle", x, y, r, rgb, a) / ("poly", [(x, y)…], rgb, a)
        self.mask = None      # ("keep", [多角形…]) 多角形の内側だけ描く／("cut", [多角形…]) 多角形の内側を描かない（行の座標）
        self.window = None    # ("x" か "y", 下限, 上限)：行の座標（アンカーからの相対。動かない）の窓。窓の外は描かない
        self.slices = None    # 描いた行を、切り口ごとの片に割って、片ごとに動かす（破り捨て・剥がし・溶ける）。片の形は下の dict（kinetic_motion_rt.draw_motion が読む）
        self.echo = None      # (dx, dy, a)：行の複写を1つ重ねる
        self.cursor = None    # (x, y0, y1, rgb)：打ち込みのカーソル（行の座標）
        self.p = 0.0          # この群の進み（run が入れる。空のフレームを許すかの判定が使う）

    def at_rest(self):
        it = self.item
        return (all(s is None or s.identity() for s in self.g) and not it.dx and not it.dy and it.a == 1.0 and it.s == 1.0 and not it.rot
                and it.color is None and not self.post and self.mask is None and self.window is None and self.slices is None and self.echo is None and self.cursor is None)


# ---------------------------------------------------------------------------
# 行の形（字の並び・語・行・鍵の字）

KANJI = lambda ch: bool(ch) and ("一" <= ch[0] <= "鿿" or ch[0] in "々〆ヵヶ")
PUNCT = set("、。，．・！？!?…‥」』）〉》】〕］｝「『（〈《【〔［｛〜～ー—―:;：；")
SMALL = set("ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ")


def _cls(ch):
    if "぀" <= ch <= "ゟ":
        return "h"
    if "゠" <= ch <= "ヿ":
        return "k"
    if "一" <= ch <= "鿿" or ch in "々〆":
        return "j"
    if ch.isalnum() and ch.isascii():
        return "a"
    return "o"


class Geo:
    """字の並びの幾何。glyphs は _Cut の glyphs（cx・cy・img・row・order・u）。座標は行の座標（アンカーからの相対。傾き base_angle をかける前）。
    vert＝縦組み（読む向きが下）。語は、行ごとに字種の変わり目・約物・空白で切る（単語の時刻は持たない）"""

    def __init__(self, glyphs, size, vert=False):
        self.size = float(size)
        self.vert = bool(vert)
        n = len(glyphs)
        self.n = n
        self.cx = [float(g["cx"]) for g in glyphs]
        self.cy = [float(g["cy"]) for g in glyphs]
        self.w = [float(g["img"].width) for g in glyphs]
        self.h = [float(g["img"].height) for g in glyphs]
        self.u = [g.get("u") or "" for g in glyphs]
        self.foot = [g.get("foot_dy") for g in glyphs]       # 字の画像の中心から書体のベースラインまでの縦の距離（横組みの字だけ。無ければ None）
        self.row = [int(g["row"]) for g in glyphs]
        self.em = [float(g.get("gsize") or size) for g in glyphs]
        # 読む順（行ごと・行の中は字の並びの順。縦組みは列が右から左、列の中は上から下）
        order = sorted(range(n), key=lambda i: (self.row[i], i))
        self.order = order
        self.rank = [0] * n
        for k, i in enumerate(order):
            self.rank[i] = k
        # 行（段・列）
        self.lines = []
        by_row = {}
        for i in order:
            by_row.setdefault(self.row[i], []).append(i)
        for r in sorted(by_row):
            js = by_row[r]
            a = [self._along(i) for i in js]
            cx = [self.cx[i] for i in js]
            cy = [self.cy[i] for i in js]
            half = [self.em[i] / 2 for i in js]
            a0 = min(self._along(i) - self.em[i] / 2 for i in js)
            a1 = max(self._along(i) + self.em[i] / 2 for i in js)
            c = sum(self._cross(i) for i in js) / len(js)
            self.lines.append({"row": r, "js": js, "a0": a0, "a1": a1, "c": c})
        # 語
        self.words = []
        self.word_of = [0] * n
        self.in_word = [0] * n
        for L in self.lines:
            cur = []
            prev = None
            for i in L["js"]:
                ch = self.u[i]
                brk = False
                if prev is not None:
                    pc, cc = self.u[prev], ch
                    if _cls(pc[-1:] or "o") != _cls(cc[:1] or "o") or pc[-1:] in PUNCT or cc[:1] in PUNCT and cc[:1] not in SMALL:
                        brk = True
                    if cc[:1] in SMALL or cc[:1] in "ー" or cc[:1] in "、。":
                        brk = False if _cls(pc[-1:] or "o") in "hk" else brk
                if brk and cur:
                    self._close_word(cur, L)
                    cur = []
                cur.append(i)
                prev = i
            if cur:
                self._close_word(cur, L)
        self.nw = len(self.words)
        # 全体の箱
        if n:
            self.x0 = min(self.cx[i] - self.em[i] / 2 for i in range(n))
            self.x1 = max(self.cx[i] + self.em[i] / 2 for i in range(n))
            self.y0 = min(self.cy[i] - self.em[i] / 2 for i in range(n))
            self.y1 = max(self.cy[i] + self.em[i] / 2 for i in range(n))
        else:
            self.x0 = self.x1 = self.y0 = self.y1 = 0.0
        self.bx, self.by = (self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2
        self.key = self._key_glyph()

    def head_of(self, L):
        """段（self.lines の1要素）の頭の字：読む順で最初の空白でない字の番号（空白だけの段は None）。段の頭の定めはここ1つ（G4・G5b・G5c・C1・S2-K3 が読む）"""
        return next((i for i in L["js"] if not (self.u[i] or "").isspace()), None)

    def _along(self, i):
        return self.cy[i] if self.vert else self.cx[i]

    def _cross(self, i):
        return self.cx[i] if self.vert else self.cy[i]

    def _close_word(self, js, L):
        wi = len(self.words)
        for k, i in enumerate(js):
            self.word_of[i] = wi
            self.in_word[i] = k
        x0 = min(self.cx[i] - self.em[i] / 2 for i in js)
        x1 = max(self.cx[i] + self.em[i] / 2 for i in js)
        y0 = min(self.cy[i] - self.em[i] / 2 for i in js)
        y1 = max(self.cy[i] + self.em[i] / 2 for i in js)
        self.words.append({"js": list(js), "x0": x0, "x1": x1, "y0": y0, "y1": y1, "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2, "row": L["row"], "n": len(js)})

    def _key_glyph(self):
        """鍵の字：最長の漢字の連なりの先頭、無ければ英数字の最長の語の先頭、無ければ約物・小書きでない最初の字"""
        n = self.n
        if not n:
            return 0
        best, bl, i = -1, 0, 0
        seq = self.order
        k = 0
        while k < len(seq):
            if not KANJI(self.u[seq[k]]):
                k += 1
                continue
            j = k
            while j < len(seq) and KANJI(self.u[seq[j]]):
                j += 1
            if j - k > bl:
                bl, best = j - k, seq[k]
            k = j
        if best >= 0:
            return best
        for i in seq:
            if self.u[i] and self.u[i][0].isascii() and self.u[i][0].isalnum():
                return i
        for i in seq:
            if self.u[i] and self.u[i][0] not in PUNCT and self.u[i][0] not in SMALL:
                return i
        return seq[0]

    def reading(self, i):
        """読む順 0〜1"""
        return self.rank[i] / (self.n - 1) if self.n > 1 else 0.0

    def line_of(self, i):
        for L in self.lines:
            if self.row[i] == L["row"]:
                return L
        return self.lines[0]

    def vec(self, along, cross):
        """読む向きの量と、それを横切る向きの量 → (dx, dy)"""
        return (cross, along) if self.vert else (along, cross)


class Ctx:
    """原理の関数に渡す材料。p＝その群の進み（0〜1）、t＝その群の始まりからの秒、amt＝保持の量（0〜1）、step＝カットの始まりからのフレーム番号"""

    def __init__(self, geo, phase, p, t, amt, step, lt, seed, beat, pal, dur_cut, dur_phase, screen=(1080, 1920), cut_n=None, mi=0):
        self.geo = geo
        self.phase = phase
        self.p = p
        self.t = t
        self.amt = amt
        self.step = step
        self.lt = lt
        self.seed = seed
        self.beat = beat            # (since 秒, 番号, 長さ 秒) か None
        self.pal = pal              # {"text","bg","accent","sub"} の RGB
        self.dur_cut = dur_cut
        self.dur = dur_phase
        self.W, self.H = screen
        self.size = geo.size
        self.n = geo.n
        self.cut_n = cut_n or geo.n

    def new(self):
        return Out(self.geo.n)

    def beat_since(self, per):
        if self.beat is not None and self.beat[2] > 0.15:
            return self.beat[0]
        return ((self.lt % per) + per) % per

    def beat_idx(self, per):
        if self.beat is not None and self.beat[2] > 0.15:
            return self.beat[1]
        return int(math.floor(self.lt / per))

    def accent(self):
        return self.pal["accent"] if _contrast(self.pal["accent"], self.pal["bg"]) >= 1.8 else self.pal["text"]

    def sub(self):
        return self.pal["sub"] if _contrast(self.pal["sub"], self.pal["bg"]) >= 1.5 else self.pal["text"]


def _lum(c):
    def f(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def _contrast(a, b):
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


# ---------------------------------------------------------------------------
# 原理の登録と意匠の検査

PRINCIPLES = {}     # (群, 原理) -> {"fn": 関数, "schema": {項目: 形}}


def register(phase, principle, schema):
    """原理の関数を登録する。schema の形：{項目: ("num", lo, hi, 既定) | ("choice", [候補], 既定) | ("bool", 既定) | ("nums", 個数, lo, hi, 既定)}"""
    def deco(fn):
        PRINCIPLES[(phase, principle)] = {"fn": fn, "schema": schema}
        return fn
    return deco


def principle_names(phase):
    import kinetic_motion_p  # noqa: F401  原理の登録（循環 import を避けて遅延）
    return tuple(sorted(p for (ph, p) in PRINCIPLES if ph == phase))


def _load_principles():
    import kinetic_motion_p  # noqa: F401


def _check_params(where, schema, params):
    out = {}
    for k in params:
        if k not in schema:
            _fail(where, f"未知の項目 'params.{k}' があります（使える項目：{', '.join(sorted(schema)) or 'なし'}）")
    for k, spec in schema.items():
        v = params.get(k, spec[-1])
        kind = spec[0]
        if kind == "num":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not spec[1] <= v <= spec[2]:
                _fail(where, f"params.{k} は {spec[1]}〜{spec[2]} の数で書いてください（書いたのは {v!r}）")
        elif kind == "choice":
            if v not in spec[1]:
                _fail(where, f"params.{k} は {', '.join(map(str, spec[1]))} のどれかで書いてください（書いたのは {v!r}）")
        elif kind == "bool":
            if not isinstance(v, bool):
                _fail(where, f"params.{k} は true / false で書いてください（書いたのは {v!r}）")
        elif kind == "nums":
            if (not isinstance(v, list) or len(v) != spec[1] or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not spec[2] <= x <= spec[3] for x in v)):
                _fail(where, f"params.{k} は {spec[2]}〜{spec[3]} の数を {spec[1]} 個並べた配列で書いてください（書いたのは {v!r}）")
        out[k] = v
    return out


_DUR_KEYS = {"k", "min", "max", "per_glyph", "base"}
_TOP = {"principle", "name", "label", "note", "phase", "dur", "min_cut", "params", "judge", "fast", "vertical", "tags", "blank"}
BLANKS = ("none", "tail", "any")


def validate_design(phase, principle, d, name=None):
    _load_principles()
    where = f"{phase}/{principle}/{name or d.get('name')}"
    if not isinstance(d, dict):
        _fail(where, "オブジェクトで書いてください")
    if (phase, principle) not in PRINCIPLES:
        _fail(where, f"原理 '{principle}' は群 {phase} にありません（{', '.join(principle_names(phase))}）")
    if d.get("principle") != principle:
        _fail(where, f"principle は '{principle}' で書いてください（書いたのは {d.get('principle')!r}）")
    if d.get("phase") != phase:
        _fail(where, f"phase は '{phase}' で書いてください（書いたのは {d.get('phase')!r}）")
    if name is not None and d.get("name") != name:
        _fail(where, f"name はファイル名と同じ '{name}' で書いてください（書いたのは {d.get('name')!r}）")
    bad = set(d) - _TOP
    if bad:
        _fail(where, f"未知の項目 '{sorted(bad)[0]}' があります（使える項目：{', '.join(sorted(_TOP))}）")
    for k in ("label", "note"):
        if not isinstance(d.get(k), str) or not d[k]:
            _fail(where, f"{k} は空でない文字列で書いてください")
    dur = d.get("dur")
    if phase != "hold":
        if not isinstance(dur, dict) or set(dur) - _DUR_KEYS or "min" not in dur or "max" not in dur:
            _fail(where, "dur は {\"k\": カットの長さの割合, \"min\": 秒, \"max\": 秒}（字数に比例するときは per_glyph・base を足す）で書いてください")
        for k, v in dur.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v <= 5:
                _fail(where, f"dur.{k} は 0〜5 の数で書いてください（書いたのは {v!r}）")
        if dur["min"] > dur["max"] or dur["min"] < 0.1:
            _fail(where, "dur の min は 0.1 秒以上で max 以下にしてください")
    elif dur is not None:
        _fail(where, "保持（hold）には dur を書きません（量は入りの後に立ち上がり、退場で消える）")
    mc = d.get("min_cut", 0.0)
    if isinstance(mc, bool) or not isinstance(mc, (int, float)) or not 0 <= mc <= 5:
        _fail(where, "min_cut は 0〜5 秒で書いてください（この長さより短い行には掛けない）")
    if "judge" in d and (not isinstance(d["judge"], str) or not d["judge"]):
        _fail(where, "judge は理由の文字列で書いてください（要判定の意匠だけ）")
    if "fast" in d and not isinstance(d["fast"], bool):
        _fail(where, "fast は true / false で書いてください（フレームごとに出る・消える・明るさが飛ぶ意匠）")
    if d.get("blank", "none") not in BLANKS:
        _fail(where, "blank は none（行が空になるフレームを出さない）/ tail（退場の終わりの p が 0.7 以上の間は空でよい）/ any（その群のあいだ空でもよい）のどれかで書いてください")
    if d.get("vertical", "same") not in ("same", "none"):
        _fail(where, "vertical は same（縦組みの行にも掛ける）/ none（掛けない）のどれかで書いてください")
    out = dict(d)
    out["params"] = _check_params(where, PRINCIPLES[(phase, principle)]["schema"], d.get("params") or {})
    out.setdefault("min_cut", 0.0)
    out.setdefault("fast", False)
    out.setdefault("vertical", "same")
    out.setdefault("blank", "tail" if phase == "exit" else "none")        # 文字が1つも描かれないフレームを許す範囲（kinetic._check_no_blank_frames が Runtime.blank_ok で見る）
    return out


_DESIGN_CACHE = {}
_INDEX = {}


def _index():
    """群ごとの {意匠名: (原理, パス)}。ファイルを開かず、ディレクトリの並びから作る"""
    if _INDEX:
        return _INDEX
    for ph in PHASES:
        m = {}
        d = MOTION_DIR / ph
        if d.is_dir():
            for pdir in sorted(x for x in d.iterdir() if x.is_dir()):
                for f in sorted(pdir.glob("*.json")):
                    m[f.stem] = (pdir.name, f)
        _INDEX[ph] = m
    return _INDEX


def design_names(phase):
    """群ごとの意匠の名前（ファイル名の順。ファイルを開かない）。同じ名前が原理をまたいで重なることは catalog_problems が止める"""
    return tuple(sorted(_index()[phase]))


def principle_of(phase, name):
    hit = _index()[phase].get(name)
    return hit[0] if hit else None


def is_motion(phase, name):
    return isinstance(name, str) and name in _index()[phase]


def load_design(phase, name):
    key = (phase, name)
    hit = _DESIGN_CACHE.get(key)
    if hit is not None:
        return hit
    ent = _index()[phase].get(name)
    if ent is None:
        raise DesignError(f"動きの意匠 {phase}/{name} はありません（{', '.join(design_names(phase)) or '1つも無い'}）")
    principle, path = ent
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise DesignError(f"動きの意匠 {phase}/{principle}/{name}: JSON として読めません（{e}）")
    d = validate_design(phase, principle, raw, name)
    _DESIGN_CACHE[key] = d
    return d


def reload():
    _DESIGN_CACHE.clear()
    _INDEX.clear()


def phase_len(phase, name, dur_cut, n_glyphs=1):
    """入り・退場にかける長さ（秒）。意匠の dur：カットの長さ × k を min〜max で止める（字数に比例するときは base + per_glyph × 字数、その上限は min(max, カットの長さ × k)）"""
    if phase == "hold":
        return 0.0
    dd = load_design(phase, name)["dur"]
    if "per_glyph" in dd:
        v = dd.get("base", 0.0) + dd["per_glyph"] * max(n_glyphs, 1)
        return clamp(v, dd["min"], min(dd["max"], dur_cut * dd.get("k", 0.55)))
    return clamp(dur_cut * dd.get("k", 0.4), dd["min"], dd["max"])


def phase_frames(phase, name, dur_cut, n_glyphs=1):
    return phase_len(phase, name, dur_cut, n_glyphs) * FPS


def min_cut_sec(phase, name):
    return float(load_design(phase, name).get("min_cut", 0.0))


def run(phase, name, ctx):
    """意匠を走らせて Out を返す"""
    d = load_design(phase, name)
    fn = PRINCIPLES[(phase, d["principle"])]["fn"]
    out = fn(ctx, dict(d["params"]))
    if out is None:
        out = ctx.new()
    out.p = ctx.p
    return out


def catalog_problems():
    """全部の意匠の JSON を読んで検査する。食い違いの文の一覧（空なら一致）"""
    _load_principles()
    bad = []
    seen = {}
    for ph in PHASES:
        d = MOTION_DIR / ph
        if not d.is_dir():
            bad.append(f"motions/{ph}: 群の置き場がありません")
            continue
        names = {}
        for pdir in sorted(x for x in d.iterdir() if x.is_dir()):
            if (ph, pdir.name) not in PRINCIPLES:
                bad.append(f"motions/{ph}/{pdir.name} は {ph} 群の原理ではありません")
                continue
            for f in sorted(pdir.glob("*.json")):
                if f.stem in names:
                    bad.append(f"motions/{ph}: 意匠の名前 '{f.stem}' が {names[f.stem]} と {pdir.name} の両方にあります（群の中で名前は1つ）")
                names[f.stem] = pdir.name
        for (p_ph, p) in PRINCIPLES:
            if p_ph == ph and not (d / p).is_dir():
                bad.append(f"motions/{ph}/{p}: 原理の置き場がありません（意匠が1つもありません）")
    reload()
    for ph in PHASES:
        for n in design_names(ph):
            try:
                load_design(ph, n)
            except DesignError as e:
                bad.append(str(e))
    return bad


def _main():
    import sys
    probs = catalog_problems()
    print("動きの意匠：" + "、".join(f"{ph} {len(design_names(ph))}" for ph in PHASES))
    for p in probs:
        print("食い違い：" + p)
    print("一致" if not probs else f"{len(probs)} 件の食い違い")
    return 1 if probs else 0


if __name__ == "__main__":
    import sys
    import kinetic_motion as _m      # 原理の登録は import された kinetic_motion に入る（__main__ と別のモジュール）
    sys.exit(_m._main())
