# -*- coding: utf-8 -*-
"""
kinetic_deco.py
装飾（decor）・背景（bg）・カメラ（cam）・画面効果（fx）の増補。原理は kinetic_deco_p.py のコード、意匠は decos/<群>/<原理>/<意匠>.json。

  群     置き場                     描く先
  decor  decos/decor/<原理>/…       カットの背景の装飾（字の下。direction の行の項目 decor で名指しする）
  bg     decos/bg/<原理>/…          背景の絵そのもの（direction の行の項目 bgfx で名指しする。テーマ付きの曲は単色＋紙の粒＋質感の上、テーマ無しの曲は背景の上に重ねる）
  cam    decos/cam/<原理>/…         画面全体（背景・装飾・字ごと）を動かすカメラ（direction の行の項目 camera で名指しする。今までのカメラは背景の絵だけを動かす）
  fx     decos/fx/<原理>/…          画面全体にかける効果（direction の interludes の kind で名指しする。区間の中だけ。今までの duotone は背景だけにかける）

意匠は JSON で増やす（コードを足さない）。形は原理ごとの schema（kinetic_deco_p.py の register）が持つ。足した JSON は読み込み時に検査し、
未知の項目・範囲外の値は DesignError で止める。自動の割り当て（kinetic_auto）には入れない（excluded() に理由を残す）。

乱数は kinetic_points._crc から決める（フレームの番号を鍵に入れたものは同じフレームで同じ答え）。履歴に依らない：時刻 t の関数で、前のフレームを覚えない。

公開されているアプリの部品を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。
"""

import json
import math
from pathlib import Path

import kinetic_points

HERE = Path(__file__).resolve().parent
DECO_DIR = HERE / "decos"
GROUPS = ("decor", "bg", "cam", "fx", "scene")
VIDEO_SIZE = (1080, 1920)


class DesignError(ValueError):
    pass


def _fail(where, msg):
    raise DesignError(f"装飾などの意匠 {where}: {msg}")


# ---------------------------------------------------------------------------
# 小さな道具（色・イージング・乱数）

def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def lerp(a, b, t):
    return a + (b - a) * t


def out_cubic(x):
    x = clamp(x)
    return 1 - (1 - x) ** 3


def in_cubic(x):
    x = clamp(x)
    return x * x * x


def out_expo(x):
    x = clamp(x)
    return 1.0 if x >= 1 else 1 - 2 ** (-10 * x)


def in_out_sine(x):
    return -(math.cos(math.pi * clamp(x)) - 1) / 2


def in_out_cubic(x):
    x = clamp(x)
    return 4 * x * x * x if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def out_back(x, s=1.9):
    x = clamp(x)
    c = s + 1
    return 1 + c * (x - 1) ** 3 + s * (x - 1) ** 2


def bell(x):
    return math.sin(math.pi * clamp(x))


def mix(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def _lin(v):
    v = v / 255.0
    return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4


def lum(c):
    return 0.2126 * _lin(c[0]) + 0.7152 * _lin(c[1]) + 0.0722 * _lin(c[2])


def contrast(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def wrap(v, m):
    return ((v % m) + m) % m


def hh(*a):
    """乱数の鍵 → 整数（kinetic_points._crc。kinetic._hash01 とは別）"""
    return kinetic_points._crc("deco", *a)


def noise1(x, seed=0):
    """なめらかな 1 次元の値雑音（-1〜1）"""
    i = math.floor(x)
    u = x - i
    u = u * u * (3 - 2 * u)
    a = hh("n", seed, i) / 4294967296.0 * 2 - 1
    b = hh("n", seed, i + 1) / 4294967296.0 * 2 - 1
    return a + (b - a) * u


class Params:
    """意匠の params と、カットから決まる値（seed・right・low・v・n）。params に書いた値が優先"""

    def __init__(self, d):
        self.__dict__.update(d)

    def __getattr__(self, k):
        return None


# ---------------------------------------------------------------------------
# 描く道具（PIL の ImageDraw を、不透明度つきで使う）

class Pen:
    def __init__(self, frame, fonts=None):
        from PIL import ImageDraw
        self.im = frame
        self.d = ImageDraw.Draw(frame, "RGBA")
        self.fonts = fonts

    @staticmethod
    def _c(color, a):
        return (int(color[0]), int(color[1]), int(color[2]), int(round(255 * clamp(a))))

    def line(self, pts, color, w=1.0, a=1.0, cap=False):
        if a <= 0.004 or len(pts) < 2:
            return
        w = max(1, int(round(w)))
        pts = [(float(x), float(y)) for x, y in pts]
        self.d.line(pts, fill=self._c(color, a), width=w, joint="curve" if w > 2 else None)
        if cap and w >= 3:
            r = w / 2.0
            for x, y in (pts[0], pts[-1]):
                self.d.ellipse([x - r, y - r, x + r, y + r], fill=self._c(color, a))

    def poly_partial(self, pts, frac, color, w=1.0, a=1.0):
        """折れ線を、頭から frac（0〜1）の長さまで描く"""
        if frac <= 0 or len(pts) < 2:
            return
        if frac >= 1:
            return self.line(pts, color, w, a)
        segs = [math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]) for i in range(len(pts) - 1)]
        total = sum(segs)
        if total <= 0:
            return
        need = total * frac
        out = [pts[0]]
        acc = 0.0
        for i, s in enumerate(segs):
            if acc + s >= need:
                f = (need - acc) / s if s > 0 else 0
                out.append((lerp(pts[i][0], pts[i + 1][0], f), lerp(pts[i][1], pts[i + 1][1], f)))
                break
            out.append(pts[i + 1])
            acc += s
        self.line(out, color, w, a)

    def poly(self, pts, color, a=1.0):
        if a <= 0.004 or len(pts) < 3:
            return
        self.d.polygon([(float(x), float(y)) for x, y in pts], fill=self._c(color, a))

    def rect(self, x, y, w, h, color, a=1.0):
        if a <= 0.004 or w < 0.5 or h < 0.5:
            return
        self.d.rectangle([x, y, max(x, x + w - 1), max(y, y + h - 1)], fill=self._c(color, a))

    def circle(self, cx, cy, r, fill=None, outline=None, w=1.0, a=1.0):
        if a <= 0.004 or r <= 0:
            return
        self.d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=self._c(fill, a) if fill else None,
                       outline=self._c(outline, a) if outline else None, width=max(1, int(round(w))))

    def arc(self, cx, cy, r, a0, a1, color, w=1.0, a=1.0):
        """円弧（度。0 が右、時計回りが正）"""
        if a <= 0.004 or r <= 0 or a1 - a0 <= 0:
            return
        if a1 - a0 >= 359.9:
            self.d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=self._c(color, a), width=max(1, int(round(w))))
            return
        self.d.arc([cx - r, cy - r, cx + r, cy + r], a0, a1, fill=self._c(color, a), width=max(1, int(round(w))))

    def arc_pts(self, cx, cy, r, a0, a1, n=24):
        return [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)), cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]

    def text(self, s, x, y, font_path, size, color, a=1.0, align="l", track=0.0):
        """1行の文字。y は文字の縦の中心。align は l／c／r"""
        if a <= 0.004 or not s:
            return 0.0
        font = self.fonts.get(font_path, max(6, int(round(size))))
        if track:
            adv = [font.getlength(ch) + track * size for ch in s]
            total = sum(adv) - track * size
        else:
            total = font.getlength(s)
        x0 = x if align == "l" else x - total / 2 if align == "c" else x - total
        fill = self._c(color, a)
        if track:
            xx = x0
            for ch, ad in zip(s, adv):
                self.d.text((xx, y), ch, font=font, fill=fill, anchor="lm")
                xx += ad
        else:
            self.d.text((x0, y), s, font=font, fill=fill, anchor="lm")
        return total

    def text_w(self, s, font_path, size, track=0.0):
        font = self.fonts.get(font_path, max(6, int(round(size))))
        if track:
            return sum(font.getlength(ch) + track * size for ch in s) - track * size
        return font.getlength(s)


# ---------------------------------------------------------------------------
# 描くときの環境

FONT_BODY = "/System/Library/Fonts/ヒラギノ角ゴシック W3.ttc"
FONT_SERIF = "/System/Library/Fonts/ヒラギノ明朝 ProN.ttc"
FONT_MONO = "/System/Library/Fonts/Menlo.ttc"
FONT_HEAVY = "/System/Library/Fonts/ヒラギノ角ゴシック W9.ttc"


class Env:
    """原理の関数に渡す材料。fg＝本文色・acc＝差し色・bg＝背景色（RGB のタプル）。lt＝群の始まりからの秒、dur＝カットの長さ（decor）／区間の長さ（fx）。
    rect＝読み字の外接矩形（画面の座標）。cut＝プランのカット（decor・cam）。pen＝描く道具（decor・bg・fx）"""

    def __init__(self, group, name, frame=None, fonts=None, t=0.0, lt=0.0, dur=1.0, fg=(255, 255, 255), acc=(255, 255, 255), bg=(0, 0, 0),
                 rect=None, cut=None, strength=1.0, seed=0, params=None, size=VIDEO_SIZE):
        self.group, self.name = group, name
        self.W, self.H = size
        self.U = min(self.W, self.H) / 1080.0
        self.frame = frame
        self.pen = Pen(frame, fonts) if frame is not None else None
        self.fonts = fonts
        self.t, self.lt, self.dur = t, lt, dur
        self.fg, self.acc, self.bg = tuple(fg), tuple(acc), tuple(bg)
        self.sub = mix(self.bg, self.fg, 0.6)
        self.dim = mix(self.bg, self.fg, 0.28)
        self.dark = lum(self.bg) < 0.45
        self.cut = cut or {}
        self.strength = strength
        self.seed = int(seed)
        x0, y0, x1, y1 = rect if rect is not None else (self.W * 0.15, self.H * 0.42, self.W * 0.85, self.H * 0.58)
        self.rect = (x0, y0, x1, y1)
        self.bb = type("BB", (), {"x0": x0, "y0": y0, "x1": x1, "y1": y1, "w": x1 - x0, "h": y1 - y0, "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2})()
        self.P = Params(self._derive(params or {}))

    def _derive(self, params):
        d = {"seed": self.seed, "right": self.r("right") < 0.5, "low": self.r("low") < 0.5, "v": hh(self.name, self.seed, "v") % 3,
             "n": hh(self.name, self.seed, "n") % 3, "accent": self.r("accent") < 0.4, "corner": self.r("corner") < 0.3}
        d.update(params)
        return d

    # --- 乱数（鍵は 意匠の名前・カットの種・呼び出しの引数）
    def h(self, *k):
        return hh(self.name, self.seed, *k)

    def r(self, *k):
        return hh(self.name, self.seed, *k) / 4294967296.0

    def rr(self, lo, hi, *k):
        return lo + (hi - lo) * self.r(*k)

    def rs(self, *k):
        return self.r(*k) * 2 - 1

    # --- 出入り（decor・cam）
    @property
    def p_out(self):
        return clamp((self.lt - (self.dur - 0.3)) / 0.3)

    def inout(self, d=0.3):
        return out_cubic(self.lt / d) * (1 - in_cubic(self.p_out))

    def out_e(self):
        return 1 - in_cubic(self.p_out)

    def in_e(self, d=0.4, delay=0.0, ease=out_expo):
        return ease((self.lt - delay) / d)

    def accent(self, min_ratio=1.8):
        return self.acc if contrast(self.acc, self.bg) >= min_ratio else self.fg

    def vis(self, c, min_ratio=1.5):
        return c if contrast(c, self.bg) >= min_ratio else self.fg

    def text_row(self):
        """カットの行の字（空白を除く）"""
        return "".join(str(self.cut.get("text", "")).split())

    # --- 空いている隅（読み字の外接矩形に重ならない角）
    def hit(self, x0, y0, x1, y1, pad=0.0):
        b = self.bb
        return not (x1 < b.x0 - pad or x0 > b.x1 + pad or y1 < b.y0 - pad or y0 > b.y1 + pad)

    def margin(self):
        return round(min(self.W, self.H) * 0.05)

    def corner_spot(self, w, h, P=None):
        P = P or self.P
        m = self.margin()
        sx0 = 1 if P.right else -1
        sy0 = 1 if P.low else -1
        for sx, sy in ((sx0, sy0), (-sx0, sy0), (sx0, -sy0), (-sx0, -sy0)):
            X = self.W - m - w if sx > 0 else m
            Y = self.H - m - h if sy > 0 else m
            if not self.hit(X, Y, X + w, Y + h, 14 * self.U):
                return X, Y, True, sx, sy
        return m, m, False, -1, -1

    def near_spot(self, w, h, gap, P=None):
        """読み字の外接矩形のすぐ外（枠の中）に w×h を置く場所。戻り値 (x, y, cx, cy, 置けたか)"""
        P = P or self.P
        b = self.bb
        m = self.margin() * 0.8
        sx0 = 1 if P.right else -1
        sy0 = 1 if P.low else -1
        order = ((sx0, sy0), (-sx0, sy0), (sx0, -sy0), (-sx0, -sy0)) if P.corner else ((sx0, sy0), (sx0, -sy0), (-sx0, sy0), (-sx0, -sy0))
        tries = []
        for sx, sy in order:
            ax = b.x1 - w if sx > 0 else b.x0
            ox = b.x1 + gap if sx > 0 else b.x0 - gap - w
            ay = b.y1 + gap if sy > 0 else b.y0 - gap - h
            iy = b.y1 - h if sy > 0 else b.y0
            if (P.v or 0) % 2:
                tries += [(ox, iy), (ax, ay), (ox, ay)]
            else:
                tries += [(ax, ay), (ox, iy), (ox, ay)]
        for x, y in tries:
            X = clamp(x, m, max(m, self.W - m - w))
            Y = clamp(y, m, max(m, self.H - m - h))
            if not self.hit(X, Y, X + w, Y + h, gap * 0.4):
                return X, Y, X + w / 2, Y + h / 2, True
        X = clamp(tries[0][0], m, max(m, self.W - m - w))
        Y = clamp(tries[0][1], m, max(m, self.H - m - h))
        return X, Y, X + w / 2, Y + h / 2, False


# ---------------------------------------------------------------------------
# 原理の登録と意匠の検査

PRINCIPLES = {}     # (群, 原理) -> {"fn": 関数, "schema": {項目: 形}}


def register(group, principle, schema=None):
    """原理の関数を登録する。schema の形：{項目: ("num", lo, hi, 既定) | ("choice", [候補], 既定) | ("bool", 既定)}"""
    def deco(fn):
        PRINCIPLES[(group, principle)] = {"fn": fn, "schema": schema or {}}
        return fn
    return deco


def _load_principles():
    import kinetic_deco_p  # noqa: F401
    import kinetic_deco_q  # noqa: F401
    import kinetic_scene_p  # noqa: F401
    import kinetic_scene_q  # noqa: F401


def principle_names(group):
    _load_principles()
    return tuple(sorted(p for (g, p) in PRINCIPLES if g == group))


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
        out[k] = v
    return out


_TOP = {"group", "principle", "name", "label", "note", "source", "params", "fast", "judge", "min_cut", "words", "kind", "overlaps"}


def validate_design(group, principle, d, name=None):
    _load_principles()
    where = f"{group}/{principle}/{name or d.get('name')}"
    if not isinstance(d, dict):
        _fail(where, "オブジェクトで書いてください")
    if (group, principle) not in PRINCIPLES:
        _fail(where, f"原理 '{principle}' は群 {group} にありません（{', '.join(principle_names(group))}）")
    if d.get("principle") != principle:
        _fail(where, f"principle は '{principle}' で書いてください（書いたのは {d.get('principle')!r}）")
    if d.get("group") != group:
        _fail(where, f"group は '{group}' で書いてください（書いたのは {d.get('group')!r}）")
    if name is not None and d.get("name") != name:
        _fail(where, f"name はファイル名と同じ '{name}' で書いてください（書いたのは {d.get('name')!r}）")
    bad = set(d) - _TOP
    if bad:
        _fail(where, f"未知の項目 '{sorted(bad)[0]}' があります（使える項目：{', '.join(sorted(_TOP))}）")
    for k in ("label", "note", "source"):
        if not isinstance(d.get(k), str) or not d[k]:
            _fail(where, f"{k} は空でない文字列で書いてください")
    if "fast" in d and not isinstance(d["fast"], bool):
        _fail(where, "fast は true / false で書いてください（フレームごとに出る・消える・明るさが飛ぶ意匠）")
    if "judge" in d and (not isinstance(d["judge"], str) or not d["judge"]):
        _fail(where, "judge は理由の文字列で書いてください（要判定の意匠だけ）")
    mc = d.get("min_cut", 0.0)
    if isinstance(mc, bool) or not isinstance(mc, (int, float)) or not 0 <= mc <= 5:
        _fail(where, "min_cut は 0〜5 秒で書いてください（この長さより短い行には掛けない）")
    if "words" in d and (isinstance(d["words"], bool) or not isinstance(d["words"], int) or not 2 <= d["words"] <= 8):
        _fail(where, "words は 2〜8 の整数で書いてください（語の数を決めて語に合わせて動くカメラ）")
    if group == "scene":
        if d.get("kind") not in ("motion", "surface"):
            _fail(where, "kind は motion（動きつき構図）か surface（立体・紙の変形）で書いてください")
    elif "kind" in d:
        _fail(where, "kind は scene 群だけに書けます")
    if "overlaps" in d and (not isinstance(d["overlaps"], str) or not d["overlaps"]):
        _fail(where, "overlaps は、既存の部品と見え方が重なる点の文字列で書いてください（落とさず、重なると分かる形で記録する）")
    out = dict(d)
    out["params"] = _check_params(where, PRINCIPLES[(group, principle)]["schema"], d.get("params") or {})
    out.setdefault("fast", False)
    out.setdefault("min_cut", 0.0)
    return out


_DESIGN_CACHE = {}
_INDEX = {}


def _index():
    """群ごとの {意匠名: (原理, パス)}。ファイルを開かず、ディレクトリの並びから作る"""
    if _INDEX:
        return _INDEX
    for g in GROUPS:
        m = {}
        d = DECO_DIR / g
        if d.is_dir():
            for pdir in sorted(x for x in d.iterdir() if x.is_dir()):
                for f in sorted(pdir.glob("*.json")):
                    m[f.stem] = (pdir.name, f)
        _INDEX[g] = m
    return _INDEX


def design_names(group):
    """群ごとの意匠の名前（ファイル名の順。ファイルを開かない）"""
    return tuple(sorted(_index()[group]))


def principle_of(group, name):
    hit = _index()[group].get(name)
    return hit[0] if hit else None


def is_deco(group, name):
    return isinstance(name, str) and name in _index()[group]


def load_design(group, name):
    key = (group, name)
    hit = _DESIGN_CACHE.get(key)
    if hit is not None:
        return hit
    ent = _index()[group].get(name)
    if ent is None:
        raise DesignError(f"装飾などの意匠 {group}/{name} はありません（{', '.join(design_names(group)) or '1つも無い'}）")
    principle, path = ent
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise DesignError(f"装飾などの意匠 {group}/{principle}/{name}: JSON として読めません（{e}）")
    d = validate_design(group, principle, raw, name)
    _DESIGN_CACHE[key] = d
    return d


def reload():
    _DESIGN_CACHE.clear()
    _INDEX.clear()


def min_cut_sec(group, name):
    return float(load_design(group, name).get("min_cut", 0.0))


def catalog_problems():
    """全部の意匠の JSON を読んで検査する。食い違いの文の一覧（空なら一致）"""
    _load_principles()
    bad = []
    for g in GROUPS:
        d = DECO_DIR / g
        if not d.is_dir():
            bad.append(f"decos/{g}: 群の置き場がありません")
            continue
        names = {}
        for pdir in sorted(x for x in d.iterdir() if x.is_dir()):
            if (g, pdir.name) not in PRINCIPLES:
                bad.append(f"decos/{g}/{pdir.name} は {g} 群の原理ではありません")
                continue
            for f in sorted(pdir.glob("*.json")):
                if f.stem in names:
                    bad.append(f"decos/{g}: 意匠の名前 '{f.stem}' が {names[f.stem]} と {pdir.name} の両方にあります（群の中で名前は1つ）")
                names[f.stem] = pdir.name
        for (p_g, p) in PRINCIPLES:
            if p_g == g and not (d / p).is_dir():
                bad.append(f"decos/{g}/{p}: 原理の置き場がありません（意匠が1つもありません）")
    reload()
    for g in GROUPS:
        for n in design_names(g):
            try:
                load_design(g, n)
            except DesignError as e:
                bad.append(str(e))
    return bad


# ---------------------------------------------------------------------------
# 描画の入口（描画器 kinetic.py が呼ぶ）

def draw_decor(name, frame, fonts, cut, tl, dur, color, accent, bg, rect):
    """カットの装飾を frame（PIL RGB）に描く。時刻 tl はカットの始まりから"""
    _load_principles()
    d = load_design("decor", name)
    env = Env("decor", name, frame=frame, fonts=fonts, t=cut["start"] + tl, lt=tl, dur=dur, fg=color, acc=accent, bg=bg, rect=rect, cut=cut,
              seed=int(cut["index"]), params=d["params"])
    PRINCIPLES[("decor", d["principle"])]["fn"](env, env.P)


def draw_bg(name, frame, fonts, t, t0, cut, fg, bg, accent):
    """背景の絵を frame（PIL RGB）に重ねる。t0＝この背景が始まった時刻（カットの開始）。文字の色に近づく側へ動かせる量を抑える（背景は文字から遠ざかる側に自由）"""
    _load_principles()
    import numpy as np
    d = load_design("bg", name)
    src = np.asarray(frame, dtype=np.int16).copy()
    env = Env("bg", name, frame=frame, fonts=fonts, t=t, lt=max(t - t0, 0.0), dur=1.0, fg=fg, acc=accent, bg=bg, cut=cut,
              seed=int(cut.get("index", 0)) if cut else 0, params=d["params"])
    PRINCIPLES[("bg", d["principle"])]["fn"](env, env.P)
    # 文字の読みやすさの守り：文字が背景より明るい（暗い地）なら、明るくする側は元の +LIMIT まで／文字が暗い（明るい地）なら、暗くする側は −LIMIT まで
    out = np.asarray(frame, dtype=np.int16)
    if lum(fg) >= lum(bg):
        res = np.minimum(out, src + BG_NEAR_LIMIT)
    else:
        res = np.maximum(out, src - BG_NEAR_LIMIT)
    if (res != out).any():
        from PIL import Image
        frame.paste(Image.fromarray(np.clip(res, 0, 255).astype(np.uint8)))
    return frame


BG_NEAR_LIMIT = 40     # 背景が文字の色へ近づく側に動ける量の上限（0〜255 の各チャンネル）


def cam_pose(name, cut, lt, dur, size=VIDEO_SIZE, bg=(0, 0, 0), enter_len=None):
    """画面全体のカメラの姿勢（bg＝その時刻の背景色。面が小さくなって空く所を埋める色）。戻り値 dict：s（寄り）x・y（px）rot（度）skx（度）sx・sy（横・縦の伸縮）blur（px）cover（画面の外が見えないように寄りを足すか）"""
    _load_principles()
    d = load_design("cam", name)
    env = Env("cam", name, t=cut["start"] + lt, lt=lt, dur=dur, cut=cut, seed=int(cut["index"]), params=d["params"], size=size, bg=bg)
    env.words_n = d.get("words")
    env.enter_len = enter_len
    pose = PRINCIPLES[("cam", d["principle"])]["fn"](env, env.P) or {}
    out = {"s": 1.0, "x": 0.0, "y": 0.0, "rot": 0.0, "skx": 0.0, "sx": 1.0, "sy": 1.0, "blur": 0.0, "cover": True, "fill": tuple(bg)}
    out.update(pose)
    return out


def pose_inverse(pose, size=VIDEO_SIZE):
    """姿勢の逆変換（出力の座標 → 元の座標）の 3×3 行列。画面の外が見えないように寄りを足す（cover）"""
    import numpy as np
    W, H = size

    def build(s):
        th = math.radians(pose["rot"])
        c, sn = math.cos(th), math.sin(th)
        R = np.array([[c, -sn, 0], [sn, c, 0], [0, 0, 1]])
        Sh = np.array([[1, math.tan(math.radians(pose["skx"])), 0], [0, 1, 0], [0, 0, 1]])
        S = np.array([[s * pose["sx"], 0, 0], [0, s * pose["sy"], 0], [0, 0, 1]])
        T0 = np.array([[1, 0, -W / 2], [0, 1, -H / 2], [0, 0, 1]])
        T1 = np.array([[1, 0, W / 2 + pose["x"]], [0, 1, H / 2 + pose["y"]], [0, 0, 1]])
        return T1 @ R @ Sh @ S @ T0

    s = max(pose["s"], 0.05)
    M = build(s)
    if pose.get("cover", True):
        for _ in range(60):
            Mi = np.linalg.inv(M)
            ok = True
            for x, y in ((0, 0), (W, 0), (W, H), (0, H)):
                px, py, _w = Mi @ np.array([x, y, 1.0])
                if px < -0.5 or px > W + 0.5 or py < -0.5 or py > H + 0.5:
                    ok = False
                    break
            if ok:
                break
            s *= 1.015
            M = build(s)
    return np.linalg.inv(M)


def pose_forward(pose, size=VIDEO_SIZE):
    """姿勢の順変換（元の座標 → 出力の座標）の 3×3 行列。pose_inverse の逆行列（cover の寄りも含む）"""
    import numpy as np
    return np.linalg.inv(pose_inverse(pose, size))


def apply_fx(name, frame, strength, t, t0, fonts, fg, bg, accent):
    """画面効果を frame（PIL RGB。完成した 1 枚）にかけた画を返す。strength＝区間の出入りの強さ（0〜1）、t0＝区間の始まり"""
    _load_principles()
    d = load_design("fx", name)
    env = Env("fx", name, frame=frame, fonts=fonts, t=t, lt=max(t - t0, 0.0), dur=1.0, fg=fg, acc=accent, bg=bg, strength=strength,
              seed=int(round(t0 * 1000)), params=d["params"])
    out = PRINCIPLES[("fx", d["principle"])]["fn"](env, env.P)
    return out if out is not None else frame


def _main():
    probs = catalog_problems()
    print("装飾などの意匠：" + "、".join(f"{g} {len(design_names(g))}" for g in GROUPS))
    for p in probs:
        print("食い違い：" + p)
    print("一致" if not probs else f"{len(probs)} 件の食い違い")
    return 1 if probs else 0


if __name__ == "__main__":
    import sys
    import kinetic_deco as _m      # 原理の登録は import された kinetic_deco に入る（__main__ と別のモジュール）
    sys.exit(_m._main())
