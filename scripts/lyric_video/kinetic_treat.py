# -*- coding: utf-8 -*-
"""
kinetic_treat.py
字の加工の原理5つ（edge / shadow / fill / mark / warp）と、意匠のカタログ（treats/<原理>/<意匠>.json）。

  edge    字の縁を重ねる（本数 1〜3・太さ・ずらし・点線・色）。字のスプライトに焼く
  shadow  字の影を重ねる（段数・向き・ぼけ・色・立体に伸ばす・映り込み）。字ごとに1枚焼いて、字の下に毎フレーム1回貼る
  fill    字の面の中を塗り（縞・斜線・階調・上下二色・交互色）で置き換える。既存の ink（かすれ・網点）のモードを増やす形（kinetic_points.ink_alpha / ink_rgba）
  mark    字・行に添える線と面（罫・帯・囲み・1字の印）。行の頭で一度に出す層（kinetic_layout の層の仕組みを使う）
  warp    行の中で字ごとに静止した変形（斜体・平体・長体・大小・傾き・ベースライン・断ち切り）。字の組み方（大きさ・送り・位置）とスプライトに焼く

意匠は JSON で増やす（コードを足さない）。形は _SCHEMA が持つ。足した JSON は読み込み時に検査し、未知の項目・範囲外の値は DesignError で止める。
direction の行の項目：{"treat": ["edge/double", "mark/underline"]}（名前だけ。値を変えたいときは意匠の JSON を足す）。
位置を指す意匠（scope: at）だけ {"name": "mark/circle", "at": 3}（字の位置。1 始まり）か "at": "key"（鍵の字）。
自動の割り当て（kinetic.LAYOUTS・enabled_techniques・assign_techniques）には1つも足さない。direction で名指ししたときだけ出る。

公開されているアプリの字の加工を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。乱数は kinetic_points._crc（fill/kasure の雑音）。
描くのは PIL と numpy だけ。キャッシュは新しく作らない：edge・fill・warp は _Sprites.base（キー＝元の字のキー＋意匠の署名）、
shadow は _Cut._shadows と _Sprites.xform、mark は kinetic_layout の層のキャッシュ（_LAYER_CACHE）に載せる。
"""

import json
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import kinetic_layout
import kinetic_points

HERE = Path(__file__).resolve().parent
TREAT_DIR = HERE / "treats"
PRINCIPLES = ("edge", "shadow", "fill", "mark", "warp")
ROLES = ("text", "bg", "accent", "stroke", "sub")
SUB_FALLBACK = ("bg", "text", 0.45)        # 配色に sub が無いときの代用
MAX_TREATS = 2                              # 1カットの上限（edge・fill・shadow は合わせて2まで、mark は別に1、warp は1。同じ原理は2つ掛けない）
SS = 3                                      # 面・線の描画の超サンプリング
W, H = 1080, 1920
MIN_SIZE_PX = 60                            # 掛けてよい字の大きさの下限の既定（読み字の下限）
LAYOUT_MARK_OK = ("plate", "cell", "zone", "page")      # mark を掛けられる構図の原理（段の箱が定まる）。ほかは字が散る・道に沿う・1字を大きく置くので、箱が無い
STROKE_OK_PX = 12                           # パターン系の塗り・袋文字などが成り立つ字の線幅の目安（線引きの根拠は未検証）
SCOPES = ("line", "head", "key", "kanji", "kana", "at")
VERTICALS = ("same", "rotate", "swap", "none")
OVER_TEXT = ("never", "by_design", "report")
MARK_TOOLS = ("rule", "band", "enclose", "glyph_mark")
SHADOW_MODES = ("stack", "blur", "extrude", "reflection")
FILL_MODES = ("kasure", "dots") + ("stripes", "hatch", "grad_v", "grad_sweep") + ("split", "alternate")
WARP_PER = ("all", "alt", "wave", "head", "kanji", "kana")


class DesignError(ValueError):
    pass


def _fail(where, msg):
    raise DesignError(f"字の加工の意匠 {where}: {msg}")


# ---------------------------------------------------------------------------
# 意匠の形（足りない項目は既定値、未知の項目・範囲外は止める）

_COMMON = {"principle", "name", "label", "note", "scope", "white_ok", "min_stroke_px", "min_size_px", "cost", "vertical", "judge", "extra_px"}
_SCHEMA = {
    "edge": {"lines", "core"},
    "shadow": {"mode", "steps", "dx", "dy", "step_px", "step_min", "blur", "color", "alpha", "fade", "ink", "gap", "follow_motion"},
    "fill": {"mode", "amount", "pitch", "duty", "deg", "lo", "hi", "width", "at", "split_at", "colors", "period"},
    "mark": {"tool", "sides", "px", "color", "pad", "len", "top", "bottom", "alpha", "under", "shape", "r", "dy", "on", "invert", "invert_text",
             "size_k", "at", "line_px", "over_text", "karaoke_only", "color_light", "fit_window", "v_axis"},
    "warp": {"per", "shear", "sx", "sy", "size_k", "deg", "dy", "amp", "period", "at", "dx", "gap"},
}
_LINE_KEYS = {"px", "color", "dx", "dy", "dash", "inset"}
# warp は「焼いてあり時刻に依らない」変形（kinetic._read_run が最終位置を glyph_state だけで見る前提。統括の決4 の満たし方）。
# 時刻に関わる名前の項目・引数を持たせない（意匠の JSON は validate_design が、関数の引数は warp_static_problems が確かめる）。
# period・amp は「字の数」「大きさの比」で、時間ではない
WARP_TIME_KEYS = {"t", "time", "sec", "seconds", "ms", "speed", "hz", "freq", "frequency", "phase", "fps", "frame", "frames", "dur", "duration",
                  "delay", "ease", "loop", "tl", "animate", "anim", "wiggle_hz"}
WARP_STATIC_PARAMS = {"warp_params": ("d", "flat", "ch", "size"), "warp_params_v": ("d", "flat", "ch", "size"),
                      "warp_extent": ("d", "size", "vertical"), "warp_gsize": ("base", "k")}
WARP_TIME_PARAMS = {"tl", "time", "sec", "seconds", "frame", "fps", "phase", "now", "dur", "duration"}

_SIZE_EXPR = re.compile(r"^(-?)size\*(-?[0-9]*\.?[0-9]+)$")


def is_expr(v):
    return isinstance(v, str) and _SIZE_EXPR.match(v) is not None


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def num(v, size):
    """px の数値、または "size*0.045"（字の大きさに比例）→ px"""
    if isinstance(v, str):
        m = _SIZE_EXPR.match(v)
        k = float(m.group(2)) * (-1.0 if m.group(1) else 1.0)
        return float(size) * k
    return float(v)


def _check_num(where, key, v, lo, hi, expr=True):
    """範囲は数値のとき lo〜hi。"size*k" の形は k を（lo〜hi を 1 字の大きさ 100px とみて）緩く見る"""
    if expr and is_expr(v):
        k = num(v, 1.0)
        if not -4.0 <= k <= 4.0:
            _fail(where, f"{key} の size*k は -4〜4 で書いてください（書いたのは {v!r}）")
        return
    if not _is_num(v) or not lo <= v <= hi:
        _fail(where, f"{key} は {lo}〜{hi} の数値{'か size*k' if expr else ''}で書いてください（書いたのは {v!r}）")


def _is_color(spec):
    if isinstance(spec, str):
        return spec in ROLES or re.fullmatch(r"#[0-9A-Fa-f]{6}", spec) is not None
    if isinstance(spec, dict) and set(spec) == {"mix"}:
        m = spec["mix"]
        return (isinstance(m, list) and len(m) == 3 and _is_color(m[0]) and _is_color(m[1])
                and _is_num(m[2]) and 0 <= m[2] <= 1)
    return False


def _check_color(where, key, spec, allow_none=False):
    if spec is None and allow_none:
        return
    if not _is_color(spec):
        _fail(where, f"{key} は {'/'.join(ROLES)} か #RRGGBB か {{\"mix\": [色, 色, 0〜1]}} で書いてください（書いたのは {spec!r}）")


def _check_extra(where, v):
    if not isinstance(v, list) or len(v) != 4:
        _fail(where, "extra_px は [左, 上, 右, 下] の4つで書いてください")
    for x in v:
        _check_num(where, "extra_px", x, 0, 400)


def _check_edge(where, d):
    lines = d.get("lines")
    if not isinstance(lines, list) or not 1 <= len(lines) <= 3:
        _fail(where, "lines は 1〜3本の配列で書いてください")
    for i, ln in enumerate(lines):
        w2 = f"{where}.lines[{i}]"
        if not isinstance(ln, dict) or set(ln) - _LINE_KEYS or "px" not in ln or "color" not in ln:
            _fail(w2, f"縁の1本は {{px, color, dx, dy, dash, inset}} の形で書いてください（px・color は必須）")
        _check_num(w2, "px", ln["px"], 2, 40)
        if is_expr(ln["px"]) and not 0.01 <= abs(num(ln["px"], 1.0)) <= 0.18:
            _fail(w2, "px の size*k は 0.01〜0.18 で書いてください（太すぎる縁は字を潰す）")
        _check_color(w2, "color", ln["color"])
        for k in ("dx", "dy"):
            if k in ln:
                _check_num(w2, k, ln[k], -40, 40, expr=False)
        if "dash" in ln:
            dsh = ln["dash"]
            if not isinstance(dsh, list) or len(dsh) != 2 or not all(_is_num(x) and 2 <= x <= 40 for x in dsh):
                _fail(w2, "dash は [実, 空]（2〜40 px）で書いてください")
        if "inset" in ln and not isinstance(ln["inset"], bool):
            _fail(w2, "inset は true / false で書いてください")
    _check_color(where, "core", d.get("core"), allow_none=True)


def _check_shadow(where, d):
    if d.get("mode") not in SHADOW_MODES:
        _fail(where, f"mode は {', '.join(SHADOW_MODES)} のどれかで書いてください")
    _check_num(where, "steps", d.get("steps", 1), 1, 60, expr=False)
    for k in ("dx", "dy"):
        _check_num(where, k, d.get(k, 0), -1, 1, expr=False)
    _check_num(where, "step_px", d.get("step_px", 8), 1, 40)
    _check_num(where, "step_min", d.get("step_min", 0), 0, 40, expr=False)
    _check_num(where, "blur", d.get("blur", 0), 0, 24, expr=False)
    _check_color(where, "color", d.get("color", "text"), allow_none=(d.get("mode") == "reflection"))
    _check_num(where, "alpha", d.get("alpha", 1.0), 0.1, 1.0, expr=False)
    if "fade" in d and not isinstance(d["fade"], bool):
        _fail(where, "fade は true / false で書いてください")
    if "follow_motion" in d and not isinstance(d["follow_motion"], bool):
        _fail(where, "follow_motion は true / false で書いてください（書かなければ true＝W6 の動きがある行では影も字と同じ動きで描く。false＝W6 の動きに合わせず字ごとの影で描く）")
    if d.get("mode") == "stack" and d.get("steps", 1) > 1 and not is_expr(d.get("step_px", 8)) and d.get("step_px", 8) < 6:
        _fail(where, "stack の step_px は 6px 以上で書いてください（4px 以下では long と見分けがつかない）")
    if "ink" in d:
        ink = d["ink"]
        if not isinstance(ink, dict) or ink.get("mode") not in ("dots",) or set(ink) - {"mode", "pitch"}:
            _fail(where, "ink は {\"mode\": \"dots\", \"pitch\": 数} の形で書いてください")
        _check_num(where, "ink.pitch", ink.get("pitch", 6), 2, 12, expr=False)
    if "gap" in d:
        _check_num(where, "gap", d["gap"], 0, 80)


def _check_fill(where, d):
    mode = d.get("mode")
    if mode not in FILL_MODES:
        _fail(where, f"mode は {', '.join(FILL_MODES)} のどれかで書いてください")
    allowed = {"mode", "period"}
    if mode == "kasure":
        allowed |= {"amount"}
        _check_num(where, "amount", d.get("amount", 0.2), 0.01, kinetic_points.INK_KASURE_MAX, expr=False)
    elif mode == "dots":
        allowed |= {"pitch"}
        _check_num(where, "pitch", d.get("pitch", 4), kinetic_points.INK_DOTS_PITCH[0], kinetic_points.INK_DOTS_PITCH[1], expr=False)
    elif mode == "stripes":
        allowed |= {"pitch", "duty", "deg"}
        _check_num(where, "pitch", d.get("pitch", 6), 3, 40, expr=False)
        _check_num(where, "duty", d.get("duty", 0.78), 0.1, 0.95, expr=False)
        _check_num(where, "deg", d.get("deg", 90), -180, 180, expr=False)
    elif mode == "hatch":
        allowed |= {"pitch", "duty"}
        _check_num(where, "pitch", d.get("pitch", 14), 4, 60, expr=False)
        _check_num(where, "duty", d.get("duty", 0.58), 0.1, 0.9, expr=False)
    elif mode == "grad_v":
        allowed |= {"lo", "hi"}
        _check_num(where, "lo", d.get("lo", 0.65), 0.1, 1.0, expr=False)
        _check_num(where, "hi", d.get("hi", 1.0), 0.1, 1.0, expr=False)
        if d.get("lo", 0.65) > d.get("hi", 1.0):
            _fail(where, "lo は hi 以下で書いてください")
    elif mode == "grad_sweep":
        allowed |= {"lo", "hi", "width", "at"}
        _check_num(where, "lo", d.get("lo", 0.62), 0.1, 1.0, expr=False)
        _check_num(where, "hi", d.get("hi", 1.0), 0.1, 1.0, expr=False)
        _check_num(where, "width", d.get("width", 0.38), 0.1, 1.0, expr=False)
        _check_num(where, "at", d.get("at", 0.45), 0.0, 1.0, expr=False)
        if d.get("lo", 0.62) > d.get("hi", 1.0):
            _fail(where, "lo は hi 以下で書いてください")
    else:       # split / alternate
        allowed |= {"colors"} | ({"split_at"} if mode == "split" else set())
        cs = d.get("colors")
        if not isinstance(cs, list) or len(cs) != 2:
            _fail(where, "colors は色2つの配列で書いてください")
        for c in cs:
            _check_color(where, "colors", c)
        if mode == "split":
            _check_num(where, "split_at", d.get("split_at", 0.52), 0.1, 0.9, expr=False)
    extra = set(d) - allowed - _COMMON - {"principle", "name"}
    if extra:
        _fail(where, f"{mode} に未知の項目 '{sorted(extra)[0]}' があります（{', '.join(sorted(allowed))}）")
    if "period" in d:
        _check_num(where, "period", d["period"], 1, 60, expr=False)


def _check_mark(where, d):
    tool = d.get("tool")
    if tool not in MARK_TOOLS:
        _fail(where, f"tool は {', '.join(MARK_TOOLS)} のどれかで書いてください")
    if d.get("over_text", "never") not in OVER_TEXT:
        _fail(where, f"over_text は {', '.join(OVER_TEXT)} のどれかで書いてください")
    for ck in ("color", "color_light"):
        if ck in d:
            _check_color(where, ck, d[ck])
    for k in ("px", "pad", "len", "r", "dy", "line_px"):
        if k in d:
            v = d[k]
            if k == "len" and v in ("row", "full"):
                continue
            if k == "pad" and isinstance(v, list):
                if len(v) != 4:
                    _fail(where, "pad は数1つか [左, 上, 右, 下] で書いてください")
                for x in v:
                    _check_num(where, "pad", x, 0, 200)
            else:
                _check_num(where, k, v, -400, 400)
    for k in ("top", "bottom"):
        if k in d:
            _check_num(where, k, d[k], -1.0, 2.0, expr=False)
    if "alpha" in d:
        _check_num(where, "alpha", d["alpha"], 0.1, 1.0, expr=False)
    if "size_k" in d:
        _check_num(where, "size_k", d["size_k"], 0.05, 1.0, expr=False)
    if tool == "rule":
        sides = d.get("sides")
        if not isinstance(sides, list) or not sides or any(s not in ("top", "bottom", "left", "right", "mid") for s in sides):
            _fail(where, "rule の sides は top / bottom / left / right / mid の配列で書いてください")
        if d.get("len", "row") not in ("row", "full") and not is_expr(d.get("len")) and not _is_num(d.get("len")):
            _fail(where, "rule の len は row / full / 数 で書いてください")
        if "at" in d:
            _check_num(where, "at", d["at"], 0.0, 1.0, expr=False)
    elif tool == "band":
        for k in ("top", "bottom"):
            if k not in d:
                _fail(where, f"band には {k} が要ります")
        if "fit_window" in d:
            if not isinstance(d["fit_window"], bool):
                _fail(where, "fit_window は true / false で書いてください")
            if d["fit_window"] and not all(isinstance(d.get(ck), dict) for ck in ("color",) + (("color_light",) if "color_light" in d else ())):
                _fail(where, "fit_window: true の帯の color（と color_light）は {\"mix\": [色, 色, 0〜1]} で書いてください（混色の割合を配色ごとに解く）")
        if "under" in d and not isinstance(d["under"], bool):
            _fail(where, "under は true / false で書いてください")
        if d.get("v_axis", "across") not in ("across", "along"):
            _fail(where, "v_axis（縦組みでの帯の割合の向き）は across（列を横切る向き。右の縁から）/ along（列に沿う向き。頭から）のどちらかで書いてください")
    elif tool == "enclose":
        if d.get("shape") not in ("ellipse", "kagi"):
            _fail(where, "enclose の shape は ellipse / kagi のどちらかで書いてください")
    elif tool == "glyph_mark":
        if d.get("shape") not in ("dot", "disc", "num"):
            _fail(where, "glyph_mark の shape は dot / disc / num のどれかで書いてください")
        if d.get("on", "all") not in ("all", "at", "key"):
            _fail(where, "on は all / at / key のどれかで書いてください")


def _check_warp(where, d):
    if d.get("per") not in WARP_PER:
        _fail(where, f"per は {', '.join(WARP_PER)} のどれかで書いてください")
    for k, lo, hi in (("shear", -0.5, 0.5), ("sx", 0.5, 1.35), ("sy", 0.5, 1.5), ("size_k", 0.3, 2.5), ("deg", -30, 30),
                      ("amp", 0.0, 0.5), ("period", 2.0, 40.0), ("at", 0.1, 0.9)):
        if k in d:
            _check_num(where, k, d[k], lo, hi, expr=False)
    for k in ("dy", "dx", "gap"):
        if k in d:
            _check_num(where, k, d[k], -200, 200)
    if d.get("per") == "wave" and ("amp" not in d or "period" not in d):
        _fail(where, "per: wave には amp と period が要ります")
    if d.get("sx", 1.0) > 1.35:
        _fail(where, "sx は 1.35 以下で書いてください（26字の行でも下限 60px を割らないための上限）")


_CHECKS = {"edge": _check_edge, "shadow": _check_shadow, "fill": _check_fill, "mark": _check_mark, "warp": _check_warp}


def validate_design(principle, d, name=None):
    """意匠の JSON の検査。通れば既定値を足した辞書を返す。"""
    where = f"{principle}/{name or d.get('name')}"
    if not isinstance(d, dict):
        _fail(where, "オブジェクトで書いてください")
    if d.get("principle") != principle:
        _fail(where, f"principle は '{principle}' で書いてください（書いたのは {d.get('principle')!r}）")
    if name is not None and d.get("name") != name:
        _fail(where, f"name はファイル名と同じ '{name}' で書いてください（書いたのは {d.get('name')!r}）")
    for k in ("label", "note"):
        if not isinstance(d.get(k), str) or not d[k]:
            _fail(where, f"{k} は空でない文字列で書いてください")
    if principle == "warp":
        timed = sorted(set(d) & WARP_TIME_KEYS)
        if timed:
            _fail(where, f"時刻で動く項目 '{timed[0]}' は warp に書けません。warp は字の置き場・大きさ・スプライトに焼いた静止した変形で、"
                         f"kinetic._read_run（読める時間の走査）は「焼いてある＝時刻に依らない」を前提にしています。動く変形は glyph_state（入り・保持）の側で作ってください")
    allowed = _COMMON | _SCHEMA[principle]
    bad = set(d) - allowed
    if bad:
        _fail(where, f"未知の項目 '{sorted(bad)[0]}' があります（使える項目：{', '.join(sorted(allowed))}）")
    out = dict(d)
    out.setdefault("scope", "line")
    out.setdefault("white_ok", True)
    out.setdefault("min_stroke_px", 0)
    out.setdefault("min_size_px", MIN_SIZE_PX)
    out.setdefault("vertical", "same" if principle in ("edge", "shadow", "fill") else "none")
    if out["scope"] not in SCOPES:
        _fail(where, f"scope は {', '.join(SCOPES)} のどれかで書いてください")
    if out["white_ok"] not in (True, False, "partial"):
        _fail(where, "white_ok は true / false / \"partial\"（背景が絵の行だけ）で書いてください")
    _check_num(where, "min_stroke_px", out["min_stroke_px"], 0, 60, expr=False)
    _check_num(where, "min_size_px", out["min_size_px"], 20, 400, expr=False)
    if out["vertical"] not in VERTICALS:
        _fail(where, f"vertical は {', '.join(VERTICALS)} のどれかで書いてください")
    if "judge" in out and (not isinstance(out["judge"], str) or not out["judge"]):
        _fail(where, "judge は理由の文字列で書いてください（要判定の意匠だけ）")
    if "extra_px" in out:
        _check_extra(where, out["extra_px"])
    _CHECKS[principle](where, out)
    return out


# ---------------------------------------------------------------------------
# カタログの読み込み

_DESIGN_CACHE = {}


def design_names(principle):
    """原理ごとの意匠の名前（ファイル名の順。ファイルを開かない）"""
    if principle not in PRINCIPLES:
        raise ValueError(f"字の加工の原理 '{principle}' は {PRINCIPLES} にありません")
    d = TREAT_DIR / principle
    return tuple(sorted(p.stem for p in d.glob("*.json"))) if d.is_dir() else ()


def all_names():
    """全意匠の名前（「原理/意匠」。原理の順→意匠の順）"""
    return tuple(f"{p}/{n}" for p in PRINCIPLES for n in design_names(p))


def split_name(full):
    """"edge/double" → ("edge", "double")。形が違えば DesignError"""
    if not isinstance(full, str) or full.count("/") != 1:
        raise DesignError(f"字の加工の名前 {full!r} は「原理/意匠」の形で書いてください（例：edge/double）")
    p, n = full.split("/", 1)
    if p not in PRINCIPLES:
        raise DesignError(f"字の加工の原理 '{p}' は {', '.join(PRINCIPLES)} にありません")
    return p, n


def load_design(principle, name):
    """意匠の JSON を読んで検査する（同じ名前は1回だけ読む）。無い名前・形の間違いは DesignError"""
    key = (principle, name)
    hit = _DESIGN_CACHE.get(key)
    if hit is not None:
        return hit
    if principle not in PRINCIPLES:
        raise DesignError(f"字の加工の原理 '{principle}' は {PRINCIPLES} にありません")
    if not isinstance(name, str) or name not in design_names(principle):
        raise DesignError(f"字の加工の意匠 '{principle}/{name}' はありません（{', '.join(design_names(principle)) or '1つも無い'}）")
    path = TREAT_DIR / principle / f"{name}.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise DesignError(f"字の加工の意匠 {principle}/{name}: JSON として読めません（{e}）")
    d = validate_design(principle, raw, name)
    _DESIGN_CACHE[key] = d
    return d


def warp_static_problems():
    """warp が「時刻に依らない」ままであることの点検（食い違いの文の一覧。空なら一致）。
    時刻で動く warp（たとえば光沢を動かす変形）を足すと、kinetic._read_run が「字が止まっていない」と誤判定する（warp を含む行が読める時間ゼロに見える）。
    足した瞬間に気づくための点検：①変形を決める関数の引数が時刻を持たない（署名を固定）②warp_sprite の引数に時刻の名前が無い
    ③全部の warp の意匠で、warp_params が呼び出しの間（時間をおいて）同じ答えを返す（隠れた時刻・乱数に依らない）"""
    import inspect
    import time

    bad = []
    for fn, params in WARP_STATIC_PARAMS.items():
        got = tuple(inspect.signature(globals()[fn]).parameters)
        if got != params:
            bad.append(f"kinetic_treat.{fn} の引数が {got} です（{params} のはず）。時刻の引数を足すと、warp が時刻に依って動き、kinetic._read_run が誤判定します"
                       f"（_read_run は変形が焼いてあることを前提にしている。時刻で動く変形は glyph_state の側へ）")
    hit = sorted(set(inspect.signature(warp_sprite).parameters) & WARP_TIME_PARAMS)
    if hit:
        bad.append(f"kinetic_treat.warp_sprite の引数 {hit} は時刻に見えます。warp は時刻に依らない変形です（kinetic._read_run の前提）")
    for n in design_names("warp"):
        try:
            d = load_design("warp", n)
        except DesignError:
            continue        # 読めない意匠は下の catalog_problems の本体が報告する
        first = [warp_params(d, f, ch, 104) for f, ch in enumerate("あ漢ア字Aい")]
        time.sleep(0.01)
        again = [warp_params(d, f, ch, 104) for f, ch in enumerate("あ漢ア字Aい")]
        if first != again:
            bad.append(f"warp/{n}: warp_params が呼び出しのたびに違う答えを返します（時刻・乱数に依る？）。warp は時刻に依らない変形です（kinetic._read_run の前提）")
    return bad


def catalog_problems():
    """全部の意匠の JSON を読んで検査する。食い違いの文の一覧（空なら一致）"""
    bad = warp_static_problems()
    for p in PRINCIPLES:
        if not design_names(p):
            bad.append(f"treats/{p}: 意匠が1つもありません")
        for n in design_names(p):
            try:
                load_design(p, n)
            except DesignError as e:
                bad.append(str(e))
    if TREAT_DIR.is_dir():
        for p in sorted(x.name for x in TREAT_DIR.iterdir() if x.is_dir()):
            if p not in PRINCIPLES:
                bad.append(f"treats/{p} は原理ではありません")
    return bad


# ---------------------------------------------------------------------------
# direction の行の項目 treat

def normalize_entries(value, where, src="direction"):
    """行の項目 treat（名前の配列。位置を指す意匠だけ {"name": …, "at": 位置}）を [{"name": "edge/double", "at"?: …}] にそろえる。
    書き間違いは LookError で止める（黙って既定値に戻さない）"""
    from look import LookError

    if isinstance(value, (str, dict)):
        value = [value]
    if not isinstance(value, list) or not value:
        raise LookError(f"{src}: {where} の treat は、名前（原理/意匠）の配列で書いてください（例：[\"edge/double\", \"mark/underline\"]）")
    out = []
    for e in value:
        at = None
        if isinstance(e, str):
            name = e
        elif isinstance(e, dict) and "name" in e and set(e) <= {"name", "at"}:
            name, at = e["name"], e.get("at")
        else:
            raise LookError(f"{src}: {where} の treat の要素は、名前の文字列か {{\"name\": …, \"at\": …}} で書いてください")
        try:
            p, n = split_name(name)
            d = load_design(p, n)
        except DesignError as ex:
            raise LookError(f"{src}: {where} の treat: {ex}")
        if d["scope"] == "at":
            if at is None:
                raise LookError(f"{src}: {where} の treat '{name}' は字を指す意匠です。{{\"name\": \"{name}\", \"at\": 位置（1始まり）か \"key\"}} で書いてください")
            if at != "key" and (isinstance(at, bool) or not isinstance(at, int) or at < 1):
                raise LookError(f"{src}: {where} の treat '{name}' の at は 1 以上の整数か \"key\" で書いてください")
        elif at is not None:
            raise LookError(f"{src}: {where} の treat '{name}' に at は書けません（字を指す意匠は {', '.join(n_ for n_ in all_names() if load_design(*split_name(n_))['scope'] == 'at')}）")
        ent = {"name": name}
        if at is not None:
            ent["at"] = at
        out.append(ent)
    if len(out) > MAX_TREATS:
        raise LookError(f"{src}: {where} の treat は {MAX_TREATS} つまでです（書いたのは {len(out)} つ。読めなくなる）")
    seen = {}
    for ent in out:
        p = ent["name"].split("/", 1)[0]
        if p in seen:
            raise LookError(f"{src}: {where} の treat に同じ原理 {p} が2つあります（{seen[p]} と {ent['name']}）。1つの行に掛けるのは原理ごとに1つです")
        seen[p] = ent["name"]
    return out


def resolve(entries):
    """normalize_entries の結果 → [{"principle", "name", "full", "d", "at"}]（意匠の JSON を読み込んだもの）"""
    out = []
    for ent in entries or []:
        p, n = split_name(ent["name"])
        out.append({"principle": p, "name": n, "full": ent["name"], "d": load_design(p, n), "at": ent.get("at")})
    return out


def pick(resolved, principle):
    for r in resolved:
        if r["principle"] == principle:
            return r
    return None


def check_line(n, item, theme, src="direction", plain=False):
    """行 n の項目 treat と、同じ行の他の項目の組み合わせの検査（止める）。item は正規化済みの行の項目。
    direction の検査（look.validate_direction）とプランの行（check_cut。_Cut が組むとき）の**両方がこの1つを呼ぶ**
    （kinetic_plan.json を手で直す道でも、同じ検査を通す）。src は文の頭に付ける出どころ（direction／プラン）。
    plain＝True は、自動の割り当て（kinetic_auto。プランの treat_auto）が置いた加工を、テーマの無い従来の経路（palette_bg・縁の色から色を決める make_pal の代用）で組むとき。
    theme が無いことだけを許す（ほかの検査は同じ）。direction の道は plain を渡さない＝テーマが無ければ今までどおり止める"""
    from look import LookError

    ents = item["treat"]
    res = resolve(ents)
    if theme is None and not plain:
        raise LookError(f"{src}: 行{n} の treat はテーマを使う曲でだけ使えます（配色の bg・text・sub から色を決め、字の大きさと下限 60px の検査を同じ経路で行う）")
    layout = item.get("layout")
    ent = item.get("entrance", "cut")
    fill, edge, mark, warp, shadow = pick(res, "fill"), pick(res, "edge"), pick(res, "mark"), pick(res, "warp"), pick(res, "shadow")
    on_layout = layout in kinetic_layout.PRINCIPLES
    if on_layout:
        # 構図の原理（面・格子・区画・札・道に字を置く行）に掛けられるのは、字のスプライトに焼く加工（edge・fill・warp の一部）と、字ごとの影（shadow）、
        # 段（行・列）の箱が定まる構図の mark。字の置き場を構図が決めるので、字の送りを変える変形は掛けられない
        design = item.get(layout)
        if mark is not None and mark["name"] != "bouten":
            if layout not in LAYOUT_MARK_OK:
                raise LookError(f"{src}: 行{n} の treat '{mark['full']}' は構図 {', '.join(LAYOUT_MARK_OK)} の行だけに掛けます（書いたのは {layout}。"
                                f"字が散る・道に沿う・1字を大きく置く構図には、段の箱が無く、線や帯の置き場が定まらない）")
        if mark is not None and mark["name"] == "bouten":
            raise LookError(f"{src}: 行{n} の treat 'mark/bouten' は構図の原理（layout: {layout}）の行には掛けません（傍点は karaoke の通常の行の字の上に灯る）")
        if warp is not None:
            why = warp_layout_problem(warp["d"])
            if why:
                raise LookError(f"{src}: 行{n} の treat '{warp['full']}' は構図の原理（layout: {layout}）の行には掛けません（{why}）")
        if shadow is not None and design is not None and kinetic_layout.design_has_tag(layout, design):
            raise LookError(f"{src}: 行{n} の treat '{shadow['full']}' は札つきの意匠（{layout}/{design}）には掛けません（札に影があり、字の影と二重になる）")
    vertical = layout == "vertical"
    for r in res:
        if vertical and r["d"]["vertical"] in ("none", "rotate"):
            raise LookError(f"{src}: 行{n} の treat '{r['full']}' は縦組みの行（layout: vertical）には掛けません（縦組みでの扱い {r['d']['vertical']} は未実装）")
    if mark is not None and not on_layout and layout not in (None, "center", "left", "right", "diagonal", "vertical"):
        raise LookError(f"{src}: 行{n} の treat '{mark['full']}' は layout: center・left・right・diagonal・vertical の行だけに掛けます（書いたのは {layout}。字が道や弧に沿う行では行の矩形が定まらない）")
    if warp is not None and not on_layout and layout not in (None, "center", "left", "right", "diagonal", "vertical"):
        raise LookError(f"{src}: 行{n} の treat '{warp['full']}' は layout: center・left・right・diagonal・vertical の行だけに掛けます（書いたのは {layout}）")
    if fill is not None:
        if ent == "karaoke":
            raise LookError(f"{src}: 行{n} の treat '{fill['full']}'（字の面の塗り）は karaoke の行には掛けません（未点灯の濃さの基準が崩れる）")
        if item.get("ink") is not None:
            raise LookError(f"{src}: 行{n} の treat '{fill['full']}' と ink（読み字の質感）は一緒に書けません（どちらも字の面を置き換える。fill/kasure・fill/dots が ink の別名です）")
        if edge is not None and edge["d"].get("core") == "bg":
            raise LookError(f"{src}: 行{n} の treat '{edge['full']}'（面が地の色の縁）と '{fill['full']}'（面の塗り）は組めません（面が無いので塗る所が無い）")
    if mark is not None:
        if ent in ("stamp", "scatter", "neon"):
            raise LookError(f"{src}: 行{n} の treat '{mark['full']}' は入り {ent} と一緒に使えません（判子の枠・字の乱れ・光が線や面と重なる）")
        if item.get("hold") == "carry" and mark["d"].get("tool") != "glyph_mark":
            raise LookError(f"{src}: 行{n} の treat '{mark['full']}' は hold: carry と一緒に使えません（字だけが動いて、線や面が付いて行かない）")
        if mark["name"] == "bouten":
            if ent != "karaoke":
                raise LookError(f"{src}: 行{n} の treat 'mark/bouten' は entrance: karaoke の行だけに書けます（傍点は点灯に連れて灯る）")
            if item.get("bouten"):
                raise LookError(f"{src}: 行{n} の bouten と treat 'mark/bouten' は同じものです（片方だけ書く）")
    if warp is not None and ent in ("stamp", "scatter"):
        raise LookError(f"{src}: 行{n} の treat '{warp['full']}' は入り {ent} と一緒に使えません（判子の枠・並びの乱しが字の位置と重なる）")
    if warp is not None and warp["name"] == "cut_shift" and ent in ("mask",):
        raise LookError(f"{src}: 行{n} の treat 'warp/cut_shift' は入り mask と一緒に使えません（切り抜きの位置が割れ目とずれる）")
    return res


def item_from_cut(cut, ents):
    """プランの行 → check_line が読む「行の項目」。プランの欄の名前は direction の項目と一部違う（ink→read_ink）"""
    it = {"treat": ents, "layout": cut.get("layout"), "entrance": cut.get("entrance", "cut"), "ink": cut.get("read_ink"),
          "hold": cut.get("hold"), "bouten": cut.get("bouten")}
    if cut.get("layout") in kinetic_layout.PRINCIPLES:
        it[cut["layout"]] = cut.get("layout_design")        # 構図の意匠の名前（direction の行の項目 <原理>: <意匠> と同じ置き場）
    return it


def check_cut(cut, theme):
    """プランに書いてある treat を、direction と同じ検査（個数・原理の重複・at・組み合わせ）に通して、解決した一覧を返す。
    kinetic_plan.json を手で直す運用があるので、direction を通っていない treat もここで止める。theme＝テーマ付きの道なら何か（None でなければよい）"""
    from look import LookError

    ents = normalize_entries(cut["treat"], f"行{cut['index']}", src="プラン")
    if ents != cut["treat"]:
        raise LookError(f"プラン: 行{cut['index']} の treat は [{{\"name\": \"原理/意匠\"}}, …] の形（direction の検査を通した形）で書いてください（書いてあるのは {cut['treat']!r}）")
    return check_line(cut["index"], item_from_cut(cut, ents), theme, src="プラン", plain=bool(cut.get("treat_auto")))


# ---------------------------------------------------------------------------
# 色

def make_pal(text, bg, accent, stroke, sub=None):
    """色の辞書 {"text","bg","accent","stroke","sub"}（'#RRGGBB'）。sub が配色に無いときは SUB_FALLBACK の混色で代用する"""
    pal = {"text": text, "bg": bg, "accent": accent, "stroke": stroke}
    pal["sub"] = sub if sub else _hexs(color(SUB_FALLBACK_SPEC, pal))
    return pal


SUB_FALLBACK_SPEC = {"mix": list(SUB_FALLBACK)}


def _hexs(rgb):
    return "#%02X%02X%02X" % tuple(int(v) for v in rgb)


def color(spec, pal):
    """色の指定 → (r, g, b)。pal は make_pal の辞書"""
    if isinstance(spec, dict):
        a, b, k = spec["mix"]
        ca, cb = color(a, pal), color(b, pal)
        return tuple(int(round(ca[i] + (cb[i] - ca[i]) * k)) for i in range(3))
    if spec in ROLES:
        return kinetic_layout.to_rgb(pal[spec])
    return kinetic_layout._hex_rgb(spec)


def contrast(a, b):
    return kinetic_layout.contrast(a, b)


BAND_MIN_TEXT = 4.5       # 帯の色の窓：字と帯の比の下限
BAND_MIN_BG = 3.0         # 帯の色の窓：帯と地の比の下限


def band_color(d, pal, light):
    """帯（mark の band）の色 (r, g, b)。意匠に書いた混色の割合（color／地が明るい配色は color_light）が窓
    （字と帯 BAND_MIN_TEXT 以上・帯と地 BAND_MIN_BG 以上）の中なら、それをそのまま使う（今までの見た目を変えない）。
    窓の外で、fit_window: true の意匠は、**配色ごとに**窓の中で余裕がいちばん大きい割合に替える（固定の割合だと、窓のある配色でも外すことがある）。
    窓がそもそも無い配色（文字と地の比が小さい）は、書いた割合のまま（要判定。窓の説明は呼ぶ側が出す）。
    戻り値は (色, 窓の中か)"""
    spec = d["color_light"] if (light and "color_light" in d) else d.get("color", "text")
    base = color(spec, pal)
    txt = color(pal["bg"] if d.get("invert_text") else "text", pal)
    bg = color("bg", pal)

    def margin(c):
        return min(contrast(txt, c) / BAND_MIN_TEXT, contrast(c, bg) / BAND_MIN_BG)

    if margin(base) >= 1.0 or not (d.get("fit_window") and isinstance(spec, dict)):
        return tuple(base), margin(base) >= 1.0
    a, b, _k0 = spec["mix"]
    ca, cb = color(a, pal), color(b, pal)
    best, best_m = None, 0.0
    for i in range(0, 1001):
        k = i / 1000.0
        c = tuple(int(round(ca[j] + (cb[j] - ca[j]) * k)) for j in range(3))
        m = margin(c)
        if m >= 1.0 and m > best_m:
            best, best_m = c, m
    if best is None:
        return tuple(base), False
    return best, True


def is_light(rgb):
    return kinetic_layout._lum(tuple(rgb)) > 0.4


# ---------------------------------------------------------------------------
# 距離変換（縁・影の丸みを出す。numpy だけ）

def _edt(mask, R):
    """各画素から最も近い True の画素までの距離（px）。R を超える所は R+1 以上。mask は 2 次元の bool。2回の縦横の走査で正確なユークリッド距離になる（半径 R まで）"""
    inf = float((R + 1) ** 2 * 4)
    f = np.where(mask, 0.0, inf)
    g = f.copy()
    for k in range(1, R + 1):
        s = float(k * k)
        np.minimum(g[k:, :], f[:-k, :] + s, out=g[k:, :])
        np.minimum(g[:-k, :], f[k:, :] + s, out=g[:-k, :])
    d = g.copy()
    for k in range(1, R + 1):
        s = float(k * k)
        np.minimum(d[:, k:], g[:, :-k] + s, out=d[:, k:])
        np.minimum(d[:, :-k], g[:, k:] + s, out=d[:, :-k])
    return np.sqrt(d)


def _shift(a, dx, dy):
    """配列を (dx, dy) だけずらす（はみ出した所は捨て、空いた所は 0）"""
    out = np.zeros_like(a)
    h, w = a.shape
    x0, x1 = max(dx, 0), min(w + dx, w)
    y0, y1 = max(dy, 0), min(h + dy, h)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = a[y0 - dy:y1 - dy, x0 - dx:x1 - dx]
    return out


# ---------------------------------------------------------------------------
# edge（字の縁を重ねる）

def edge_pad(d, size):
    """縁が字の外へ出る量（整数 px。画像の四辺に同じだけ足す）。縁を足しても画像の中心（＝字の位置）が動かない"""
    cum, shifted = 0.0, 0.0
    for ln in d["lines"]:
        p = num(ln["px"], size)
        if ln.get("inset"):
            continue
        if ln.get("dx") or ln.get("dy"):
            shifted = max(shifted, p / 2 + max(abs(ln.get("dx", 0)), abs(ln.get("dy", 0))))
        else:
            cum += p
    return int(math.ceil(max(cum, shifted))) + 2


def _apply_pattern_dash(ring, dash):
    h, w = ring.shape
    yy, xx = np.mgrid[0:h, 0:w]
    a, b = dash
    return ring * (((xx + yy) % (a + b)) < a)


def bake_edge(face, sil, d, pal, size):
    """縁を焼く。face＝字の面（RGBA。fill を掛けた後）、sil＝縁の元になる字の形（L。fill を掛ける前）。
    戻り値 (画像 RGBA, 縁を含む穴のない形 L, pad)。画像は四辺に pad ずつ広がる。縁は字の外側に隣り合って重ねる（lines は外側から内側の順）。
    ずらした縁（dx・dy）は字の輪郭を中心にした帯を動かした写し。inset は内側に引く線"""
    pad = edge_pad(d, size)
    fw, fh = face.size
    W2, H2 = fw + 2 * pad, fh + 2 * pad
    m = np.zeros((H2, W2), dtype=np.float64)
    m[pad:pad + fh, pad:pad + fw] = np.asarray(sil, dtype=np.float64) / 255.0
    B = m >= 0.5
    R = pad + 2
    d_ink = _edt(B, R)                 # 外：字の画素までの距離（字の中は 0）
    d_bg = _edt(~B, R)                 # 内：地の画素までの距離
    sd = np.where(B, -(d_bg - 0.5), d_ink - 0.5)       # 輪郭が 0・外が正
    p_list = [num(ln["px"], size) for ln in d["lines"]]
    # 隣り合う縁の外側の位置（外側の本から内側の本の順に、いちばん内側が字に接する）
    out_lines = [(i, ln) for i, ln in enumerate(d["lines"]) if not ln.get("inset") and not ln.get("dx") and not ln.get("dy")]
    inner_edge = 0.0
    spans = {}
    for i, ln in reversed(out_lines):
        spans[i] = (inner_edge, inner_edge + p_list[i])
        inner_edge += p_list[i]
    layers = []
    union = m.copy()                    # 字の形＋縁の外側（影の元になる、穴のない形）
    for i, ln in enumerate(d["lines"]):
        col = color(ln["color"], pal)
        if ln.get("inset"):
            continue
        if i in spans:
            r0, r1 = spans[i]
            cov = np.clip(r1 - sd + 0.0, 0.0, 1.0) * (1.0 - np.clip(r0 - sd + 0.0, 0.0, 1.0))
            cov = cov * (sd > -0.5)
            cov = cov * (1.0 - m)
        else:
            p = p_list[i]
            cov = np.clip(p / 2.0 + 0.5 - np.abs(sd), 0.0, 1.0)
            cov = _shift(cov, int(ln.get("dx", 0)), int(ln.get("dy", 0)))
        if ln.get("dash"):
            cov = _apply_pattern_dash(cov, ln["dash"])
        layers.append((col, cov))
        union = np.maximum(union, cov)
    canvas = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
    for col, cov in layers:
        layer = Image.new("RGBA", (W2, H2), tuple(col) + (0,))
        layer.putalpha(Image.fromarray(np.clip(cov * 255.0 + 0.5, 0, 255).astype(np.uint8), "L"))
        canvas = Image.alpha_composite(canvas, layer)
    core = d.get("core")
    if core is not None:
        c = color(core, pal)
        facelayer = Image.new("RGBA", (W2, H2), tuple(c) + (0,))
        facelayer.putalpha(Image.fromarray(np.clip(m * 255.0 + 0.5, 0, 255).astype(np.uint8), "L"))
    else:
        facelayer = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        facelayer.paste(face, (pad, pad))
    canvas = Image.alpha_composite(canvas, facelayer)
    for i, ln in enumerate(d["lines"]):
        if not ln.get("inset"):
            continue
        p = p_list[i]
        col = color(ln["color"], pal)
        depth0, depth1 = p, 2 * p                       # 輪郭の内側 p〜2p の帯
        band = np.clip(-sd - depth0 + 0.5, 0.0, 1.0) * (1.0 - np.clip(-sd - depth1 + 0.5, 0.0, 1.0)) * (sd < 0)
        layer = Image.new("RGBA", (W2, H2), tuple(col) + (0,))
        layer.putalpha(Image.fromarray(np.clip(band * 255.0 + 0.5, 0, 255).astype(np.uint8), "L"))
        # 面（字の形）の中にだけ引く：面の不透明度を掛ける
        la = ImageChops.multiply(layer.getchannel("A"), canvas.getchannel("A"))
        layer.putalpha(la)
        canvas = Image.alpha_composite(canvas, layer)
    sil_out = Image.fromarray(np.clip(union * 255.0 + 0.5, 0, 255).astype(np.uint8), "L")
    return canvas, sil_out, pad


# ---------------------------------------------------------------------------
# fill（字の面の塗り）

def fill_ink(d, pal, parity=0):
    """fill の意匠 → ink の辞書（kinetic_points.ink_alpha / ink_rgba に渡す。_Sprites.inked が受ける）。値はタプルにして鍵にできる形"""
    mode = d["mode"]
    ink = {"mode": mode}
    if mode == "kasure":
        ink["amount"] = d.get("amount", 0.2)
    elif mode == "dots":
        ink["pitch"] = d.get("pitch", 4)
    elif mode == "stripes":
        ink.update(pitch=d.get("pitch", 6), duty=d.get("duty", 0.78), deg=d.get("deg", 90))
    elif mode == "hatch":
        ink.update(pitch=d.get("pitch", 14), duty=d.get("duty", 0.58))
    elif mode == "grad_v":
        ink.update(lo=d.get("lo", 0.65), hi=d.get("hi", 1.0))
    elif mode == "grad_sweep":
        ink.update(lo=d.get("lo", 0.62), hi=d.get("hi", 1.0), width=d.get("width", 0.38), at=d.get("at", 0.45))
    elif mode == "split":
        ink.update(split_at=d.get("split_at", 0.52), colors=tuple(tuple(color(c, pal)) for c in d["colors"]))
    else:
        ink["color"] = tuple(color(d["colors"][parity % 2], pal))
    return ink


def fill_period(d):
    """周期のある塗りの1周期（px。移動平均の窓）。周期の無い塗り（階調・二色）は 1"""
    if "period" in d:
        return int(d["period"])
    m = d["mode"]
    if m in ("stripes", "hatch", "dots"):
        return int(d.get("pitch", {"stripes": 6, "hatch": 14, "dots": 4}[m]))
    if m == "kasure":
        return 8
    return 1


# ---------------------------------------------------------------------------
# shadow（字の影）

def shadow_step(d, size):
    return max(num(d.get("step_px", 8), size), float(d.get("step_min", 0)))


def shadow_extent(d, size):
    """影が字の外へ出る量 (左, 上, 右, 下)（px）。extra_px を書いた意匠はそれ"""
    if "extra_px" in d:
        return tuple(num(v, size) for v in d["extra_px"])
    step = shadow_step(d, size)
    n = int(d.get("steps", 1))
    mode = d["mode"]
    dx, dy = float(d.get("dx", 0)), float(d.get("dy", 0))
    L = step * (n if mode in ("stack", "extrude") else 1)
    b = 3.0 * float(d.get("blur", 0)) if mode == "blur" else 0.0
    return (max(-dx, 0) * L + b, max(-dy, 0) * L + b, max(dx, 0) * L + b, max(dy, 0) * L + b)


def shadow_pad(d, size):
    """影の画像の四辺に足す量（整数 px。字の中心が動かないように左右・上下をそれぞれ対称にする）"""
    l, t, r, b = shadow_extent(d, size)
    return int(math.ceil(max(l, r))) + 3, int(math.ceil(max(t, b))) + 3


def bake_shadow(glyph, sil, d, pal, size, key=()):
    """影の画像を焼く（字ごとに1枚。字の下に毎フレーム1回貼る）。glyph＝edge・fill を掛けた後の字（RGBA）、sil＝fill を掛ける前の形（L）。
    戻り値は RGBA。画像の中心が字の中心（四辺に shadow_pad ずつ足す）。向きは字の画像と一緒に傾く（字の局所の座標）"""
    gw, gh = glyph.size
    px, py = shadow_pad(d, size)
    W2, H2 = gw + 2 * px, gh + 2 * py
    mode = d["mode"]
    alpha = float(d.get("alpha", 1.0))
    step = shadow_step(d, size)
    dx, dy = float(d.get("dx", 0)), float(d.get("dy", 0))
    if mode == "reflection":
        flip = glyph.transpose(Image.FLIP_TOP_BOTTOM)
        gap = int(round(num(d.get("step_px", "size*0.08"), size)))
        out = Image.new("RGBA", (W2, H2), (0, 0, 0, 0))
        top = py + gh + gap
        out.paste(flip, (px, top))
        a = np.asarray(out.getchannel("A"), dtype=np.float64) / 255.0
        if d.get("fade", True):
            ramp = np.clip(1.0 - (np.arange(H2) - top) / max(gh, 1), 0.0, 1.0)[:, None]
            a = a * ramp
        out.putalpha(Image.fromarray(np.clip(a * alpha * 255.0 + 0.5, 0, 255).astype(np.uint8), "L"))
        return out
    s = np.zeros((H2, W2), dtype=np.float64)
    s[py:py + gh, px:px + gw] = np.asarray(sil, dtype=np.float64) / 255.0
    n = int(d.get("steps", 1))
    if mode in ("stack", "extrude"):
        acc = np.zeros_like(s)
        for k in range(1, n + 1):
            acc = np.maximum(acc, _shift(s, int(round(dx * step * k)), int(round(dy * step * k))))
        a = acc
    else:
        a = _shift(s, int(round(dx * step)), int(round(dy * step)))
        if mode == "blur" and d.get("blur", 0) > 0:
            img = Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(float(d["blur"])))
            a = np.asarray(img, dtype=np.float64) / 255.0
    if d.get("ink"):
        img = Image.fromarray(np.clip(a * 255.0 + 0.5, 0, 255).astype(np.uint8), "L")
        img = kinetic_points.ink_alpha(img, d["ink"], ("shadow",) + tuple(key) + (W2, H2))
        a = np.asarray(img, dtype=np.float64) / 255.0
    col = color(d.get("color", "text"), pal)
    out = Image.new("RGBA", (W2, H2), tuple(col) + (0,))
    out.putalpha(Image.fromarray(np.clip(a * alpha * 255.0 + 0.5, 0, 255).astype(np.uint8), "L"))
    return out


# ---------------------------------------------------------------------------
# warp（字ごとの静止した変形）

def _is_member(per, flat, ch):
    if per in ("all", "alt", "wave"):
        return True
    if per == "head":
        return flat == 0
    import kinetic_fx
    return kinetic_fx._is_kanji(ch) if per == "kanji" else not kinetic_fx._is_kanji(ch)


def warp_params(d, flat, ch, size):
    """1字の変形 {"k": 大きさの倍率, "sx", "sy", "shear", "deg": 傾き（度。反時計回りが正）, "dy": 下へずらす量 px, "cut": None か (位置, ずれ px, 隙間 px)}。
    size は行の字の大きさ（"size*0.14" の基準）。掛からない字は恒等"""
    out = {"k": 1.0, "sx": 1.0, "sy": 1.0, "shear": 0.0, "deg": 0.0, "dy": 0.0, "cut": None}
    per = d["per"]
    if per == "head":
        if flat == 0:
            out["k"] = float(d.get("size_k", 1.0))
        else:
            out["dy"] = num(d.get("dy", 0), size)
        return out
    if not _is_member(per, flat, ch):
        return out
    sgn = 1.0 if flat % 2 == 0 else -1.0
    if per == "wave":
        out["k"] = 1.0 + float(d["amp"]) * math.sin(2 * math.pi * flat / float(d["period"]))
    else:
        out["k"] = float(d.get("size_k", 1.0))
    out["sx"], out["sy"], out["shear"] = float(d.get("sx", 1.0)), float(d.get("sy", 1.0)), float(d.get("shear", 0.0))
    if per == "alt":
        out["deg"] = sgn * float(d.get("deg", 0.0))
        out["dy"] = -sgn * num(d.get("dy", 0), size)           # 偶数番目が上・奇数番目が下
    else:
        out["deg"] = float(d.get("deg", 0.0))
        out["dy"] = num(d.get("dy", 0), size)
    if d.get("dx") is not None and d.get("at") is not None:
        out["cut"] = (float(d["at"]), num(d["dx"], size), num(d.get("gap", 0), size))
    return out


def warp_params_v(d, flat, ch, size):
    """縦組みの行の1字の変形（warp_params と同じ項目に、"dx"（列を横切る向きのずれ px）と "pitch"（字の送りの倍率＝k × sy）を足したもの）。
    縦組みでは、字を列の流れの向き（下）へはずらさない：alt（段違い）の上下のずれは列を横切る向き（dx）へ、head（頭字）の他の字のずれは無し。
    送り（pitch）は字の大きさの倍率 k と縦の伸縮 sy の積（横組みで送りを sx 倍するのに当たる）。時刻の引数を持たない（warp_params と同じ）"""
    p = dict(warp_params(d, flat, ch, size))
    p["dx"] = p["dy"] if d["per"] == "alt" else 0.0
    p["dy"] = 0.0
    p["pitch"] = p["k"] * p["sy"]
    return p


def warp_layout_problem(d):
    """構図の原理の行に掛けられない warp の理由（掛けられるなら None）。構図が字の置き場（送り・マス・区画）を決めるので、送りを変える変形
    （平体＝横に広げる sx>1、字を大きくする size_k>1・大小の波・頭字）は、隣の字に重なる・マスからはみ出す。字の画の変形（斜体・傾き・段違い・断ち切り・長体・小さくする）だけ掛けられる"""
    sx = float(d.get("sx", 1.0))
    k = 1.0 + float(d["amp"]) if d["per"] == "wave" else float(d.get("size_k", 1.0))
    if sx > 1.0:
        return f"字を横に {sx} 倍に広げる変形は、構図が決めた字の送り・マスからはみ出して隣の字に重なる"
    if k > 1.0:
        return f"字を最大 {k:g} 倍に大きくする変形は、構図が決めた字の送り・マスからはみ出して隣の字に重なる"
    return None


def warp_is_identity(p):
    return (p["k"] == 1.0 and p["sx"] == 1.0 and p["sy"] == 1.0 and p["shear"] == 0.0 and p["deg"] == 0.0 and p["dy"] == 0.0 and p["cut"] is None)


def warp_sprite(img, l, t, adv, p):
    """字のスプライトに、画の変形（平体・長体・斜体・断ち切り）を焼く。戻り値 (画像, l, t, 送り)。傾き（deg）と下へのずらし（dy）は字の置き方で扱う（ここでは焼かない）。
    横は字の枠（送り）の左端を基準に倍にする（l と送りを sx 倍）、縦は字の中心を保つ。斜体・断ち切りは画像の四辺に余白を足して中心を保つ"""
    sx, sy = p["sx"], p["sy"]
    if sx != 1.0 or sy != 1.0:
        w, h = img.size
        nw, nh = max(int(round(w * sx)), 1), max(int(round(h * sy)), 1)
        img = img.resize((nw, nh), Image.LANCZOS)
        if p.get("v"):
            # 縦組み：字の枠（マス。大きさ em）の中心を基準に倍にする（インクの中心の枠の中心からのずれを倍にして、画像の端 l・t に直す）
            em = float(p["em"])
            l = (l + w / 2.0 - em / 2.0) * sx + em / 2.0 - nw / 2.0
            t = (t + h / 2.0 - em / 2.0) * sy + em / 2.0 - nh / 2.0
        else:
            l = l * sx
            t = t + (h - nh) / 2.0
        adv = adv * sx
    if p["shear"]:
        w, h = img.size
        s = p["shear"]
        pad = int(math.ceil(abs(s) * h / 2.0)) + 1
        out = Image.new("RGBA", (w + 2 * pad, h), (0, 0, 0, 0))
        # x_dst = x_src + s * (y_src - h/2)（y は下向き。s が負だと上が右へ寄る＝右へ傾く）。PIL は dst から src を引くので x_src = x_dst - s*(y - h/2) - s*0
        out = img.transform((w + 2 * pad, h), Image.AFFINE, (1, -s, -pad + s * h / 2.0, 0, 1, 0), resample=Image.BICUBIC)
        img, l = out, l - pad
    if p["cut"]:
        at, shift, gap = p["cut"]
        w, h = img.size
        pad = int(math.ceil(shift)) + 1
        y_cut = int(round(h * at))
        up = Image.new("RGBA", (w + 2 * pad, h), (0, 0, 0, 0))
        up.paste(img.crop((0, 0, w, y_cut)), (pad + int(round(shift)), 0))
        dn = Image.new("RGBA", (w + 2 * pad, h), (0, 0, 0, 0))
        dn.paste(img.crop((0, y_cut, w, h)), (pad - int(round(shift)), y_cut))
        out = Image.alpha_composite(up, dn)
        if gap > 0:
            a = np.asarray(out.getchannel("A")).copy()
            g0, g1 = int(round(y_cut - gap / 2.0)), int(round(y_cut + gap / 2.0))
            a[max(g0, 0):max(g1, 0), :] = 0
            out.putalpha(Image.fromarray(a, "L"))
        img, l = out, l - pad
    return img, l, t, adv


def warp_extent(d, size, vertical=False):
    """warp が字の外へ出す量 (左, 上, 右, 下)（幅の増減は warp_chars の幅で見る）。
    vertical＝縦組みの行：字の流れの向き（下）の増減は送り（warp_params_v の pitch）で見るので、ここは列を横切る向きの量（斜体・傾き・段違い・平体の広がり）と傾きの上下"""
    if vertical:
        x = y = 0.0
        if d.get("shear"):
            x = abs(d["shear"]) * size * 0.5 + 1
        if d.get("deg"):
            x = max(x, math.sin(math.radians(abs(d["deg"]))) * size * 0.5)
            y = max(y, math.sin(math.radians(abs(d["deg"]))) * size * 0.5)
        if d["per"] == "alt" and d.get("dy") is not None:
            x = max(x, abs(num(d["dy"], size)))
        if d.get("sx", 1.0) > 1.0:
            x = max(x, (float(d["sx"]) - 1.0) * size * 0.5)
        k = 1.0 + float(d["amp"]) if d["per"] == "wave" else float(d.get("size_k", 1.0))
        if k > 1.0:
            x = max(x, (k - 1.0) * size * 0.5)          # 大きくした字は列を横切る向きへ張り出す
        if d.get("dx") is not None:
            x = max(x, abs(num(d["dx"], size)))
        return (x, y, x, y)
    x = y = 0.0
    if d.get("shear"):
        x = abs(d["shear"]) * size * 0.5 + 1
    if d.get("deg"):
        x = max(x, math.sin(math.radians(abs(d["deg"]))) * size * 0.5)
        y = max(y, math.sin(math.radians(abs(d["deg"]))) * size * 0.5)
    if d["per"] == "alt" and d.get("dy") is not None:
        y = max(y, abs(num(d["dy"], size)))
    if d["per"] == "wave":
        y = max(y, float(d["amp"]) * size * 0.5)
    if d["per"] == "head":
        y = max(y, (float(d.get("size_k", 1.0)) - 1.0) * size)
        y = max(y, abs(num(d.get("dy", 0), size)))
    if d.get("dx") is not None:
        x = max(x, abs(num(d["dx"], size)))
    return (x, y, x, y)


# ---------------------------------------------------------------------------
# mark（字・行に添える線と面）。道具は4つ：rule（罫）・band（帯）・enclose（囲み）・glyph_mark（1字の印）。
# 層として組む（kinetic_layout._layer と同じ形：id・build・x0〜y1（行の座標＝アンカーからの相対）・z）。出入りは構図の面と同じ（行の頭から全部が出て、退場は字と同じ掛け率）

class MarkCtx:
    """mark の位置を決める材料。座標は行の座標（アンカーからの相対。字の cx・cy と同じ）。
    glyphs：[{"flat","ch","cx","cy","w","h"}]（静止した位置の字の画像の枠）、rows：行（段）ごとの字の並び。size：行の字の大きさ"""

    def __init__(self, cut_index, glyphs, rows, size, pal, anchor, font, key_flats, at_flats, em_of_row=None, vertical=False):
        self.cut_index = cut_index
        self.vertical = vertical          # 縦組みの行：row は列。row_box は列の箱（x が列を横切る向き、y が列に沿う向き）
        self.glyphs = glyphs
        self.rows = rows
        self.size = float(size)
        self.pal = pal
        self.anchor = anchor
        self.font = font
        self.key_flats = key_flats
        self.at_flats = at_flats

    def row_box(self, r):
        gs = [g for g in self.glyphs if g["row"] == r]
        if not gs:
            return None
        if self.vertical:
            # 列の箱：列に沿う向き（y）は字のインクの範囲、列を横切る向き（x）はインクと字の枠（マス）の広いほう（横組みの行の箱の x と y を入れ替えた作り）
            iy0, iy1 = min(g["cy"] - g["h"] / 2 for g in gs), max(g["cy"] + g["h"] / 2 for g in gs)
            ix0, ix1 = min(g["cx"] - g["w"] / 2 for g in gs), max(g["cx"] + g["w"] / 2 for g in gs)
            cxm = sum(g["cx"] for g in gs) / len(gs)
            em0, em1 = cxm - self.size / 2.0, cxm + self.size / 2.0
            return {"x0": min(ix0, em0), "x1": max(ix1, em1), "ink_x0": ix0, "ink_x1": ix1, "em_x0": em0, "em_x1": em1, "y0": iy0, "y1": iy1}
        x0, x1 = min(g["cx"] - g["w"] / 2 for g in gs), max(g["cx"] + g["w"] / 2 for g in gs)
        iy0, iy1 = min(g["cy"] - g["h"] / 2 for g in gs), max(g["cy"] + g["h"] / 2 for g in gs)
        cyc = sum(g["cy"] for g in gs) / len(gs)
        em0, em1 = cyc - self.size / 2.0, cyc + self.size / 2.0
        return {"x0": x0, "x1": x1, "ink_y0": iy0, "ink_y1": iy1, "em_y0": em0, "em_y1": em1, "y0": min(iy0, em0), "y1": max(iy1, em1)}

    def block_box(self):
        bs = [b for b in (self.row_box(r) for r in range(self.rows)) if b]
        return {"x0": min(b["x0"] for b in bs), "x1": max(b["x1"] for b in bs), "y0": min(b["y0"] for b in bs), "y1": max(b["y1"] for b in bs)}


class _Sheet:
    """行の座標の箱 (x0,y0)-(x1,y1) に、余白 m をつけた透明な画像。SS 倍で描いて縮める"""

    def __init__(self, x0, y0, x1, y1, m, rgb):
        self.ox, self.oy = x0 - m, y0 - m
        self.w, self.h = int(math.ceil(x1 - x0)) + 2 * m, int(math.ceil(y1 - y0)) + 2 * m
        self.m = m
        self.rgb = tuple(rgb)
        self.img = Image.new("RGBA", (self.w * SS, self.h * SS), self.rgb + (0,))
        self.d = ImageDraw.Draw(self.img)

    def P(self, x, y):
        return ((x - self.ox) * SS, (y - self.oy) * SS)

    def rect(self, x0, y0, x1, y1, alpha, rgb=None):
        a, b = self.P(x0, y0), self.P(x1, y1)
        self.d.rectangle([a[0], a[1], b[0] - 1, b[1] - 1], fill=tuple(rgb or self.rgb) + (int(round(255 * alpha)),))

    def ring(self, cx, cy, rx, ry, px, alpha):
        a, b = self.P(cx - rx, cy - ry), self.P(cx + rx, cy + ry)
        self.d.ellipse([a[0], a[1], b[0], b[1]], outline=self.rgb + (int(round(255 * alpha)),), width=max(int(round(px * SS)), 1))

    def disc(self, cx, cy, r, alpha):
        a, b = self.P(cx - r, cy - r), self.P(cx + r, cy + r)
        self.d.ellipse([a[0], a[1], b[0], b[1]], fill=self.rgb + (int(round(255 * alpha)),))

    def text(self, x, y, s, font_for, size_px, alpha):
        """字を描く。size_px は仕上がりの px（rect・ring・disc の座標と同じ単位）。font_for(px) は書体を引く関数。
        超サンプリングの倍率 SS を掛けるのはここだけ（呼ぶ側は仕上がりの大きさだけを渡す）"""
        p = self.P(x, y)
        font = font_for(max(int(round(size_px * SS)), 1))
        self.d.text(p, s, font=font, fill=self.rgb + (int(round(255 * alpha)),), anchor="mm")

    def done(self):
        return self.img.resize((self.w, self.h), Image.LANCZOS), self.m


def _digest(*parts):
    import hashlib
    return hashlib.md5(repr(parts).encode("utf-8")).hexdigest()[:12]


def _pad4(pad, size):
    if isinstance(pad, list):
        return [num(p, size) for p in pad]
    p = num(pad, size) if pad is not None else 0.0
    return [p, p, p, p]


_MODEL_PAL = {"text": "#FFFFFF", "bg": "#000000", "accent": "#FF0000", "stroke": "#000000", "sub": "#808080"}
_EXTENT_CACHE = {}


def _no_font(_px):
    raise RuntimeError("mark_extent は書体を引きません（層の箱だけを使う）")


def mark_extent(d, size, vertical=False):
    """mark が字の外へ出る量 (左, 上, 右, 下)。行の幅・高さの見積もりに足す。字の枠（size 四方）の外へ出る分。
    **層を置く関数（mark_layers）と同じ幾何から出す**（見積もりと実際を別計算にしない）：size 四方の字1つの行を模型にして
    mark_layers を呼び、層の箱が字の枠からはみ出す量を取る。層の画像は作らない（build は呼ばない）。
    画面の幅いっぱいの罫（len: full）は、左右の量に数えない（行の幅の見積もりに画面の幅を足さない）"""
    if "extra_px" in d:
        return tuple(num(v, size) for v in d["extra_px"])
    if d["tool"] == "glyph_mark" and d["shape"] == "dot":
        return (0.0, 0.0, 0.0, 0.0)          # 傍点は層ではなく描画器が描く（既存の傍点と同じ扱い）
    ck = (json.dumps(d, sort_keys=True), round(float(size), 3), bool(vertical))
    hit = _EXTENT_CACHE.get(ck)
    if hit is not None:
        return hit
    size = float(size)
    h = size / 2.0
    mc = MarkCtx(0, [{"flat": 0, "ch": "あ", "cx": 0.0, "cy": 0.0, "w": size, "h": size, "row": 0}], 1, size, _MODEL_PAL, (0.0, 0.0), _no_font,
                 {0}, {0}, vertical=vertical)
    out = [0.0, 0.0, 0.0, 0.0]
    for L in mark_layers(d, "extent", mc):
        if not L.get("full"):
            out[0] = max(out[0], -h - L["x0"])
            out[2] = max(out[2], L["x1"] - h)
        out[1] = max(out[1], -h - L["y0"])
        out[3] = max(out[3], L["y1"] - h)
    res = tuple(max(0.0, v) for v in out)
    if len(_EXTENT_CACHE) > 2000:
        _EXTENT_CACHE.clear()
    _EXTENT_CACHE[ck] = res
    return res


def mark_layers(d, name, mc):
    """mark の意匠 → 層の並び。層は {"id","build","x0","y0","x1","y1","z"}。bouten は layers を持たない（描画器の傍点が描く）"""
    tool = d["tool"]
    size = mc.size
    pal = mc.pal
    col = color(d.get("color", "text"), pal)
    alpha = float(d.get("alpha", 1.0))
    layers = []

    def add(key, x0, y0, x1, y1, m, drawer, rgb, z, full=False):
        sig = _digest(mc.cut_index, name, key, round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1), tuple(rgb), alpha)

        def build():
            sh = _Sheet(x0, y0, x1, y1, m, rgb)
            drawer(sh)
            return sh.done()

        layers.append({"id": f"treat:{sig}", "build": build, "x0": float(x0), "y0": float(y0), "x1": float(x1), "y1": float(y1), "z": z, "full": full})

    if tool == "rule":
        sides = d["sides"]
        px = max(num(d.get("px", 2), size), 1.0)
        pad = _pad4(d.get("pad", 0), size)
        blockwise = ("left" in sides or "right" in sides) or ("top" in sides and "bottom" in sides)
        ln = d.get("len", "row")
        full = ln == "full"
        regions = [mc.block_box()] if blockwise else [mc.row_box(r) for r in range(mc.rows)]
        for bi, b in enumerate([b for b in regions if b]):
            if mc.vertical and not blockwise:
                # 縦組みの行の列ごとの線（下線は列の右、取り消し線は列の中心を、列に沿って引く。日本語の縦組みの傍線は右側）。
                # 罫の top / bottom / mid は横組みの行の上 / 下 / 中、縦組みでは列の左 / 右 / 中心にあたる。箱（四方）と天地の罫（rules_tb）は行ごとではなく版面なので、向きによらず同じ
                if full:
                    y0, y1 = -mc.anchor[1], H - mc.anchor[1]
                elif ln == "row":
                    y0, y1 = b["y0"], b["y1"]
                else:
                    half = num(ln, size) / 2.0
                    y0, y1 = (b["y0"] + b["y1"]) / 2 - half, (b["y0"] + b["y1"]) / 2 + half
                segs = []
                right_x, left_x = b["x1"] + pad[2], b["x0"] - pad[0] - px
                if "bottom" in sides:
                    segs.append((right_x, y0, right_x + px, y1))
                if "top" in sides:
                    segs.append((left_x, y0, left_x + px, y1))
                if "mid" in sides:
                    xx = (b["em_x0"] + b["em_x1"]) / 2.0
                    segs.append((xx - px / 2, y0, xx + px / 2, y1))
                lx0, ly0 = min(s_[0] for s_ in segs), min(s_[1] for s_ in segs)
                lx1, ly1 = max(s_[2] for s_ in segs), max(s_[3] for s_ in segs)

                def drawer(sh, segs=segs):
                    for s_ in segs:
                        sh.rect(s_[0], s_[1], s_[2], s_[3], alpha)

                add((bi, tuple(sides), "v"), lx0, ly0, lx1, ly1, 2, drawer, col, "over", full=False)
                continue
            if full:
                x0, x1 = -mc.anchor[0], W - mc.anchor[0]
            elif ln == "row":
                x0, x1 = b["x0"] - (pad[0] if blockwise else 0), b["x1"] + (pad[2] if blockwise else 0)
            else:
                half = num(ln, size) / 2.0
                x0, x1 = (b["x0"] + b["x1"]) / 2 - half, (b["x0"] + b["x1"]) / 2 + half
            segs = []                                  # (x0, y0, x1, y1)
            top_y, bot_y = b["y0"] - pad[1] - px, b["y1"] + pad[3]
            if "bottom" in sides:
                segs.append((x0, bot_y, x1, bot_y + px))
            if "top" in sides:
                segs.append((x0, top_y, x1, top_y + px))
            if "mid" in sides:
                yy = b["em_y0"] + float(d.get("at", 0.55)) * size if "em_y0" in b else (b["y0"] + b["y1"]) / 2
                segs.append((x0, yy - px / 2, x1, yy + px / 2))
            if "left" in sides:
                segs.append((x0, top_y, x0 + px, bot_y + px))
            if "right" in sides:
                segs.append((x1 - px, top_y, x1, bot_y + px))
            lx0, ly0 = min(s[0] for s in segs), min(s[1] for s in segs)
            lx1, ly1 = max(s[2] for s in segs), max(s[3] for s in segs)

            def drawer(sh, segs=segs):
                for s in segs:
                    sh.rect(s[0], s[1], s[2], s[3], alpha)

            add((bi, tuple(sides)), lx0, ly0, lx1, ly1, 2, drawer, col, "over", full=full)
    elif tool == "band":
        pad = _pad4(d.get("pad", 0), size)
        top, bottom = float(d["top"]), float(d["bottom"])
        z = "under" if d.get("under", True) else "over"
        lpx = num(d.get("line_px", 0), size) if d.get("line_px") is not None else 0.0
        for r in range(mc.rows):
            b = mc.row_box(r)
            if not b:
                continue
            if mc.vertical:
                # 縦組みの列の帯：v_axis が across（既定）なら列を横切る向きの帯（字の枠の右の縁から top〜bottom の割合）を列の長さいっぱいに、
                # along なら列に沿う向きの帯（列の頭から top〜bottom の割合。bottom が 1 を超えた分は字の大きさの倍率で列の尻の先へ）を列の幅いっぱいに
                if d.get("v_axis", "across") == "along":
                    length = b["y1"] - b["y0"]
                    y0, y1 = b["y0"] + top * length, b["y1"] + (bottom - 1.0) * size
                    x0, x1 = b["x0"] - pad[0], b["x1"] + pad[2]
                else:
                    x0, x1 = b["em_x1"] - bottom * size, b["em_x1"] - top * size
                    y0, y1 = b["y0"] - pad[1], b["y1"] + pad[3]
            else:
                y0, y1 = b["em_y0"] + top * size, b["em_y0"] + bottom * size
                x0, x1 = b["x0"] - pad[0], b["x1"] + pad[2]

            def drawer(sh, x0=x0, y0=y0, x1=x1, y1=y1):
                sh.rect(x0, y0, x1, y1, alpha)
                if lpx > 0:
                    sh.rect(x0, y0, x1, y0 + lpx, 1.0)

            add((r, top, bottom) + (("v",) if mc.vertical else ()), x0, y0, x1, y1, 2, drawer, col, z)
    elif tool == "enclose":
        px = max(num(d.get("px", 3), size), 1.0)
        pad = num(d.get("pad", 0), size)
        if d["shape"] == "ellipse":
            for flat in mc.at_flats:
                g = next((g for g in mc.glyphs if g["flat"] == flat), None)
                if g is None:
                    continue
                rx = ry = size / 2.0 + pad
                cx, cy = g["cx"], g["cy"]

                def drawer(sh, cx=cx, cy=cy, rx=rx, ry=ry):
                    sh.ring(cx, cy, rx, ry, px, alpha)

                e = rx + px
                add(("o", flat), cx - e, cy - e, cx + e, cy + e, 2, drawer, col, "over")
        else:
            b = mc.block_box()
            ln = max(num(d.get("len", "size*0.5"), size), px * 2)
            x0, y0, x1, y1 = b["x0"] - pad, b["y0"] - pad, b["x1"] + pad, b["y1"] + pad
            if mc.vertical:
                # 縦組みの行頭は版面の右上、行末は左下（読む向きの始めと終わり）：右上の┐と左下の└
                segs = [(x1 - ln, y0, x1, y0 + px), (x1 - px, y0, x1, y0 + ln), (x0, y1 - px, x0 + ln, y1), (x0, y1 - ln, x0 + px, y1)]
            else:
                segs = [(x0, y0, x0 + ln, y0 + px), (x0, y0, x0 + px, y0 + ln), (x1 - ln, y1 - px, x1, y1), (x1 - px, y1 - ln, x1, y1)]

            def drawer(sh, segs=segs):
                for s in segs:
                    sh.rect(s[0], s[1], s[2], s[3], alpha)

            add(("kagi",) + (("v",) if mc.vertical else ()), x0, y0, x1, y1, 2, drawer, col, "over")
    else:       # glyph_mark
        shape = d["shape"]
        on = d.get("on", "all")
        flats = [g["flat"] for g in mc.glyphs] if on == "all" else (mc.key_flats if on == "key" else mc.at_flats)
        if shape == "disc":
            r = num(d.get("r", "size*0.62"), size)
            for flat in flats:
                g = next((g for g in mc.glyphs if g["flat"] == flat), None)
                if g is None:
                    continue
                cx, cy = g["cx"], g["cy"]

                def drawer(sh, cx=cx, cy=cy):
                    sh.disc(cx, cy, r, alpha)

                add(("disc", flat), cx - r, cy - r, cx + r, cy + r, 2, drawer, col, "under")
        elif shape == "num":
            fs = max(int(round(float(d.get("size_k", 0.22)) * size)), 8)
            dy = num(d.get("dy", "size*-0.70"), size) if "dy" in d else -0.7 * size
            # 数字の y は字の枠（em）の中心を基準にする（字のインクの中心だと、字ごとに上下へばらつく）
            em_cy = {}
            for r_ in range(mc.rows):
                b_ = mc.row_box(r_)
                if b_ and not mc.vertical:
                    em_cy[r_] = (b_["em_y0"] + b_["em_y1"]) / 2.0
            if mc.vertical:
                # 縦組み：字の枠の右上に（横組みの「上」が列の右、「右」が列の上にあたる）。x は列の中心から右へ 0.62 字、y は字の中心から上へ 0.28 字
                items = [(g["flat"], g["cx"] + 0.62 * size, g["cy"] - 0.28 * size) for g in mc.glyphs if on == "all" or g["flat"] in flats]
            else:
                items = [(g["flat"], g["cx"] + 0.28 * size, em_cy[g["row"]] + dy) for g in mc.glyphs if on == "all" or g["flat"] in flats]
            if items:
                x0, x1 = min(i[1] for i in items) - fs, max(i[1] for i in items) + fs
                y0, y1 = min(i[2] for i in items) - fs, max(i[2] for i in items) + fs

                def drawer(sh, items=items):
                    for flat, x, y in items:
                        sh.text(x, y, str(flat + 1), mc.font, fs, alpha)

                add(("num", len(items)), x0, y0, x1, y1, 2, drawer, col, "over")
    return layers


def mark_invert_flats(d, glyph_flats, at_flats):
    """字の色を地の色にする字（reverse＝全部、spot＝at の字）。なければ空"""
    if d.get("invert_text"):
        return set(glyph_flats)
    if d.get("invert"):
        return set(at_flats)
    return set()


# ---------------------------------------------------------------------------
# 検査と測定

def stroke_px_of(font, size):
    """その書体・大きさの字の線幅の目安（px）。「一」の太さ（中央の列で不透明な画素の数）。パターン系の塗り・袋文字などが成り立つかの目安（STROKE_OK_PX）"""
    f = font
    l, t, r, b = f.getbbox("一")
    w, h = max(r - l, 1), max(b - t, 1)
    im = Image.new("L", (w, h), 0)
    ImageDraw.Draw(im).text((-l, -t), "一", font=f, fill=255)
    a = np.asarray(im)
    col = a[:, w // 2]
    return float((col > 127).sum())


def _box_mean(a, k):
    k = max(int(k), 1)
    if k % 2 == 0:
        k += 1
    im = Image.fromarray(np.clip(a * 255.0, 0, 255).astype(np.uint8), "L")
    return np.asarray(im.filter(ImageFilter.BoxBlur(k // 2)), dtype=np.float64) / 255.0


def fill_contrast(sprite, sil, bg_rgb, fg_rgb, worst_shift, period):
    """fill を掛けた字の比（測り方：字の内側の合成色と、最悪の地との比）。字の内側（元の不透明度 > 0.95）だけで、
    画素ごとの最小の比と、周期のある塗りは1周期の移動平均（字の内側で正規化）の最小と5%点の比を返す。戻り値 (画素ごとの最小, 周期平均の最小, 周期平均の5%点)。
    周期の無い塗り（階調・二色）の後ろ2つは None。
    地は比が下がる側へずらす（暗い地 +10・白地 −10）。数字は材料で、止める門ではない"""
    a_sil = np.asarray(sil, dtype=np.float64) / 255.0
    inside = a_sil > 0.95
    if not inside.any():
        return None, None, None
    a = np.asarray(sprite.getchannel("A"), dtype=np.float64) / 255.0
    rgb = np.asarray(sprite.convert("RGB"), dtype=np.float64)
    wbg = np.array([min(max(c + worst_shift, 0), 255) for c in bg_rgb], dtype=np.float64)
    bg0 = np.array(bg_rgb, dtype=np.float64)

    def worst(alpha_map):
        comp = rgb * alpha_map[..., None] + bg0 * (1 - alpha_map[..., None])     # 合成は本来の地の上、比べる地は比が下がる側へずらした地
        # 画素ごとに輝度を出す
        def lin(v):
            v = v / 255.0
            return np.where(v <= 0.03928, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
        L = 0.2126 * lin(comp[..., 0]) + 0.7152 * lin(comp[..., 1]) + 0.0722 * lin(comp[..., 2])
        lw_ = kinetic_layout._lum(tuple(wbg))
        hi, lo = np.maximum(L, lw_), np.minimum(L, lw_)
        return (hi + 0.05) / (lo + 0.05)

    r_px = worst(a)[inside]
    px_min = float(r_px.min())
    p5 = avg_min = None
    if period > 1:
        num_ = _box_mean(a * inside, period)
        den = _box_mean(inside.astype(np.float64), period)
        avg = np.where(den > 1e-6, num_ / np.maximum(den, 1e-6), 1.0)
        r_avg = worst(avg)[inside]
        p5 = float(np.percentile(r_avg, 5))
        avg_min = float(r_avg.min())
    return px_min, avg_min, p5


# ---------------------------------------------------------------------------
# 行への掛かり方（どの字に掛かるか・字の外へ出る量）

def scope_on(d, at, flat, ch, key_flats):
    """意匠 d が字（行の中の 0 始まりの位置 flat）に掛かるか。at＝行で書いた位置（1始まり・"key"・None）"""
    sc = d["scope"]
    if sc == "line":
        return True
    if sc == "head":
        return flat == 0
    if sc == "key":
        return flat in key_flats
    if sc == "at":
        return (flat in key_flats) if at == "key" else (at is not None and flat == int(at) - 1)
    import kinetic_fx
    return kinetic_fx._is_kanji(ch) if sc == "kanji" else not kinetic_fx._is_kanji(ch)


def warp_gsize(base, k):
    """warp で変わる字の大きさ（整数 px）。幅の見積もり（kinetic._Cut._fit_look_rows）と字を組む所の両方がこの1つを呼ぶ"""
    return max(int(round(base * k)), 1)


def extent(treats, size, vertical=False):
    """行の字の大きさ size のとき、加工が字の枠の外へ出す量 (左, 上, 右, 下)（px）。edge は画像に足す量、shadow・mark・warp は字の外に描く量。
    行の幅・高さの見積もりに足す（幅は左右の大きいほうを両側に）。何も掛けない行は (0, 0, 0, 0)"""
    out = [0.0, 0.0, 0.0, 0.0]
    for r in treats:
        d, p = r["d"], r["principle"]
        if p == "edge":
            e = float(edge_pad(d, size))
            v = (e, e, e, e)
        elif p == "shadow":
            v = shadow_extent(d, size)
        elif p == "mark":
            v = mark_extent(d, size, vertical)
        elif p == "warp":
            v = warp_extent(d, size, vertical)
        else:
            v = (0.0, 0.0, 0.0, 0.0)
        out = [max(a, b) for a, b in zip(out, v)]
    return tuple(out)
