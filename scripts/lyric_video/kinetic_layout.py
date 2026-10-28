# -*- coding: utf-8 -*-
"""
kinetic_layout.py
構図の原理7つ（plate / cell / zone / big_char / strew / path / page）と、意匠のカタログ（layouts/<原理>/<意匠>.json）。

  plate     字を載せる面（札・短冊・暖簾・掛け軸・判子など）を敷き、その上に字を組む
  cell      細い罫で格子を引き、1マスに1字を収める（原稿用紙など）
  zone      画面を区画に割り、区画ごとに別の地・模様を持たせる（左右の二分・柱・障子など）
  big_char  1字（または数字）を画面幅いっぱいに置き、残りの字は添える。字形を割る・抜く・輪郭にもできる
  strew     1字ずつ独立に散らす。1字ごとに小さな札を付けられる
  path      字を道（階段・折れ線・波・渦・円・吊り）に沿わせる
  page      役（見出し・リード・柱・ノンブル）ごとに置き場を決めた版面に流す

意匠は JSON で増やす（コードを足さない）。形は _SCHEMA が持つ。足した JSON は読み込み時に検査し、未知の項目・範囲外の値は止める。
direction の行の項目：{"layout": "plate", "plate": "tanzaku"}（原理名と同じ名前の項目に意匠名を書く）。
構図の選び方（kinetic.LAYOUTS＝自動の循環）には足さない。direction で名指ししたときだけ出る（kinetic.LAYOUTS_DIRECTION）。

公開されているアプリの構図を観察して原理を考えた。コードは使っていない（THIRD_PARTY.md）。乱数は kinetic_points._crc（種と番号から決まる）。
描くのは PIL だけ。面・格子・区画は _Cut が「層」として持ち、遅延で作る（同時に持つ数を限る）。
"""

import json
import math
import re
from collections import OrderedDict
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

import kinetic_points
import kinetic_vertical

HERE = Path(__file__).resolve().parent
LAYOUT_DIR = HERE / "layouts"
PRINCIPLES = ("plate", "cell", "zone", "big_char", "strew", "path", "page")
W, H = 1080, 1920
ROLES = ("text", "bg", "accent", "stroke")
SS = 2                                # 面の描画の超サンプリング
LAYER_CACHE_MAX = 6                   # 同時に持つ面の画像の数（大きい面を全カット分持たない）
PLATE_EDGE_MARGIN = 40                # 面そのものが画面の端から離れる下限（字は別に 92px）
TREATS = ("crack", "stencil", "contour")
PATH_KINDS = ("stair", "zigzag", "wave", "spiral", "circle", "hang")
PATTERNS = ("dots", "lines_v", "lines_h", "lattice")

# ---------------------------------------------------------------------------
# 意匠の形（足りない項目は既定値、未知の項目・範囲外は止める）

_PANEL_KEYS = {"shape", "radius", "fill", "fill_alpha", "border", "shadow", "bars", "slits", "hole", "cord", "fold", "tear", "speckle"}
_SCHEMA = {
    "plate": {"inner", "pad_em", "pad_px", "inner_w", "inner_h", "max_w", "full_w", "angle", "ink", "panel", "x_off", "align"},
    "cell": {"flow", "cols_max", "cols_min", "len_max", "len_min", "cell_max", "glyph", "grid", "paper", "ink"},
    "zone": {"zones", "text", "ink"},
    "big_char": {"pick", "scale", "color", "cut", "cut_px", "rest", "ink"},
    "strew": {"rows", "size_max", "jitter", "angle", "scale", "tag", "tag_pad", "tag_fills", "ink"},
    "path": {"kind", "dx", "dy", "amp", "period", "follow", "size_max", "rail", "ink"},
    "page": {"align", "head_scale", "lead_scale", "gap_em", "frame_w", "rules", "folio", "ruler", "numbered", "ink"},
}
_COMMON = {"principle", "name", "label", "note"}
_SHAPES = ("rect", "round", "ema", "tag", "ticket")


class DesignError(ValueError):
    pass


def _fail(where, msg):
    raise DesignError(f"意匠 {where}: {msg}")


def _num(where, key, v, lo, hi):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not lo <= v <= hi:
        _fail(where, f"{key} は {lo}〜{hi} の数値で書いてください（書いたのは {v!r}）")


def _is_color(spec):
    if isinstance(spec, str):
        return spec in ROLES or re.fullmatch(r"#[0-9A-Fa-f]{6}", spec) is not None
    if isinstance(spec, dict) and set(spec) == {"mix"}:
        m = spec["mix"]
        return (isinstance(m, list) and len(m) == 3 and _is_color(m[0]) and _is_color(m[1])
                and isinstance(m[2], (int, float)) and not isinstance(m[2], bool) and 0 <= m[2] <= 1)
    return False


def _check_color(where, key, spec, allow_none=False):
    if spec is None and allow_none:
        return
    if not _is_color(spec):
        _fail(where, f"{key} は {'/'.join(ROLES)} か #RRGGBB か {{\"mix\": [色, 色, 0〜1]}} で書いてください（書いたのは {spec!r}）")


def _check_panel(where, p):
    if not isinstance(p, dict):
        _fail(where, "panel は辞書で書いてください")
    extra = set(p) - _PANEL_KEYS
    if extra:
        _fail(where, f"panel に未知の項目 {sorted(extra)} があります（{sorted(_PANEL_KEYS)}）")
    if p.get("shape", "rect") not in _SHAPES:
        _fail(where, f"panel.shape は {_SHAPES} のどれか")
    _num(where, "panel.radius", p.get("radius", 0), 0, 0.5)
    _num(where, "panel.fill_alpha", p.get("fill_alpha", 255), 0, 255)
    _check_color(where, "panel.fill", p.get("fill", "text"), allow_none=True)
    for k, v in (p.get("border") or {}).items():
        if k not in ("px", "color", "inset", "gap", "px2", "color2"):
            _fail(where, f"panel.border に未知の項目 {k}")
    if p.get("border"):
        _num(where, "panel.border.px", p["border"].get("px", 0), 0, 60)
        _check_color(where, "panel.border.color", p["border"].get("color", "text"))
        _num(where, "panel.border.inset", p["border"].get("inset", 0), 0, 80)
        _num(where, "panel.border.gap", p["border"].get("gap", 0), 0, 60)
        _num(where, "panel.border.px2", p["border"].get("px2", 0), 0, 60)
        _check_color(where, "panel.border.color2", p["border"].get("color2", "accent"))
    if p.get("shadow"):
        for k, v in p["shadow"].items():
            if k not in ("dx", "dy", "alpha", "blur", "color"):
                _fail(where, f"panel.shadow に未知の項目 {k}")
        _num(where, "panel.shadow.dx", p["shadow"].get("dx", 0), -80, 80)
        _num(where, "panel.shadow.dy", p["shadow"].get("dy", 0), -80, 80)
        _num(where, "panel.shadow.alpha", p["shadow"].get("alpha", 90), 0, 255)
        _num(where, "panel.shadow.blur", p["shadow"].get("blur", 0), 0, 40)
    for b in p.get("bars") or []:
        if not isinstance(b, dict) or set(b) - {"edge", "px", "color", "overhang"} or b.get("edge") not in ("top", "bottom", "left", "right"):
            _fail(where, "panel.bars は {edge: top|bottom|left|right, px, color, overhang} の配列で書いてください")
        _num(where, "panel.bars.px", b.get("px", 10), 1, 120)
        _num(where, "panel.bars.overhang", b.get("overhang", 0), 0, 80)
        _check_color(where, "panel.bars.color", b.get("color", "accent"))
    if p.get("slits"):
        s = p["slits"]
        if set(s) - {"count", "len", "px"}:
            _fail(where, "panel.slits は {count, len, px} で書いてください")
        _num(where, "panel.slits.count", s.get("count", 2), 1, 8)
        _num(where, "panel.slits.len", s.get("len", 0.4), 0.05, 0.9)
        _num(where, "panel.slits.px", s.get("px", 6), 1, 40)
    if p.get("hole"):
        if set(p["hole"]) - {"r", "inset"}:
            _fail(where, "panel.hole は {r, inset} で書いてください")
        _num(where, "panel.hole.r", p["hole"].get("r", 12), 2, 60)
        _num(where, "panel.hole.inset", p["hole"].get("inset", 40), 8, 200)
    if p.get("cord"):
        if set(p["cord"]) - {"px", "len", "color"}:
            _fail(where, "panel.cord は {px, len, color} で書いてください")
        _num(where, "panel.cord.px", p["cord"].get("px", 4), 1, 20)
        _num(where, "panel.cord.len", p["cord"].get("len", 60), 4, 200)
        _check_color(where, "panel.cord.color", p["cord"].get("color", "accent"))
    if p.get("fold"):
        _num(where, "panel.fold.size", p["fold"].get("size", 40), 8, 200)
    if p.get("tear"):
        _num(where, "panel.tear.amp", p["tear"].get("amp", 8), 1, 40)
    _num(where, "panel.speckle", p.get("speckle", 0), 0, 0.5)


def _check_grid(where, g):
    if g is None:
        return
    if set(g) - {"px", "color", "lines", "outer_px", "outer_gap", "marks", "mark_color"}:
        _fail(where, f"grid に未知の項目 {sorted(set(g) - {'px', 'color', 'lines', 'outer_px', 'outer_gap', 'marks', 'mark_color'})}")
    _num(where, "grid.px", g.get("px", 2), 1, 16)
    _check_color(where, "grid.color", g.get("color", "accent"))
    if g.get("lines", "all") not in ("all", "rows", "cols", "none"):
        _fail(where, "grid.lines は all/rows/cols/none")
    _num(where, "grid.outer_px", g.get("outer_px", 0), 0, 30)
    _num(where, "grid.outer_gap", g.get("outer_gap", 0), 0, 40)


def validate_design(principle, d, name=None):
    """意匠の JSON の検査。正しければ既定値を補った写しを返す。間違いは DesignError"""
    where = f"{principle}/{name or d.get('name')}"
    if not isinstance(d, dict):
        _fail(where, "辞書で書いてください")
    if d.get("principle") != principle:
        _fail(where, f"principle が '{principle}' ではありません（{d.get('principle')!r}）")
    if name is not None and d.get("name") != name:
        _fail(where, f"name がファイル名と違います（{d.get('name')!r}）")
    extra = set(d) - _SCHEMA[principle] - _COMMON
    if extra:
        _fail(where, f"未知の項目 {sorted(extra)} があります（{sorted(_SCHEMA[principle])}）")
    d = json.loads(json.dumps(d))
    if d.get("ink", "text") not in ("text", "bg", "accent"):
        _fail(where, "ink は text か bg か accent")
    d.setdefault("ink", "text")
    if principle == "plate":
        d.setdefault("inner", "h")
        if d["inner"] not in ("h", "v"):
            _fail(where, "inner は h か v")
        if d["inner"] == "h":
            pad = d.setdefault("pad_em", [0.5, 0.35, 0.5, 0.35])
            if not (isinstance(pad, list) and len(pad) == 4):
                _fail(where, "pad_em は [左, 上, 右, 下]（字の大きさに対する割合）")
            for v in pad:
                _num(where, "pad_em", v, 0, 3)
            d.setdefault("max_w", 900)
            _num(where, "max_w", d["max_w"], 300, W)
        else:
            pad = d.setdefault("pad_px", [60, 70, 60, 70])
            if not (isinstance(pad, list) and len(pad) == 4):
                _fail(where, "pad_px は [左, 上, 右, 下]（px）")
            for v in pad:
                _num(where, "pad_px", v, 0, 300)
            for k, lo, hi, dv in (("inner_w", 80, 900, 330), ("inner_h", 300, 1500, 1100)):
                d.setdefault(k, dv)
                _num(where, k, d[k], lo, hi)
        d.setdefault("full_w", False)
        d.setdefault("angle", 0)
        _num(where, "angle", d["angle"], -12, 12)
        d.setdefault("x_off", 0)
        _num(where, "x_off", d["x_off"], -300, 300)
        d.setdefault("align", "center")
        if d["align"] not in ("center", "left"):
            _fail(where, "align は center か left")
        d.setdefault("panel", {})
        _check_panel(where, d["panel"])
    elif principle == "cell":
        d.setdefault("flow", "h")
        if d["flow"] not in ("h", "v"):
            _fail(where, "flow は h か v")
        for k, lo, hi, dv in (("cols_max", 2, 20, 8), ("cols_min", 1, 20, 4), ("len_max", 2, 20, 9), ("len_min", 1, 20, 4), ("cell_max", 60, 400, 150)):
            d.setdefault(k, dv)
            _num(where, k, d[k], lo, hi)
        d.setdefault("glyph", 0.78)
        _num(where, "glyph", d["glyph"], 0.4, 0.95)
        d.setdefault("grid", {})
        _check_grid(where, d["grid"])
        d.setdefault("paper", None)
        if d["paper"] is not None:
            if set(d["paper"]) - {"fill", "pad", "panel"}:
                _fail(where, "paper は {fill, pad, panel}")
            d["paper"].setdefault("fill", {"mix": ["bg", "text", 0.1]})
            _check_color(where, "paper.fill", d["paper"]["fill"])
            d["paper"].setdefault("pad", 24)
            _num(where, "paper.pad", d["paper"]["pad"], 0, 120)
            if d["paper"].get("panel"):
                _check_panel(where, d["paper"]["panel"])
    elif principle == "zone":
        zs = d.get("zones")
        if not isinstance(zs, list) or not 1 <= len(zs) <= 6:
            _fail(where, "zones は 1〜6 個の配列")
        for i, z in enumerate(zs):
            if set(z) - {"rect", "fill", "pattern", "pattern_color", "pattern_alpha", "pitch", "edge"}:
                _fail(where, f"zones[{i}] に未知の項目 {sorted(set(z) - {'rect', 'fill', 'pattern', 'pattern_color', 'pattern_alpha', 'pitch', 'edge'})}")
            r = z.get("rect")
            if not (isinstance(r, list) and len(r) == 4):
                _fail(where, f"zones[{i}].rect は [x0, y0, x1, y1]（画面に対する割合）")
            for v in r:
                _num(where, f"zones[{i}].rect", v, 0, 1)
            if not (r[0] < r[2] and r[1] < r[3]):
                _fail(where, f"zones[{i}].rect は x0<x1, y0<y1")
            _check_color(where, f"zones[{i}].fill", z.get("fill"), allow_none=True)
            if z.get("pattern") not in (None,) + PATTERNS:
                _fail(where, f"zones[{i}].pattern は {PATTERNS} か null")
            _check_color(where, f"zones[{i}].pattern_color", z.get("pattern_color", "text"))
            _num(where, f"zones[{i}].pattern_alpha", z.get("pattern_alpha", 0.2), 0, 1)
            _num(where, f"zones[{i}].pitch", z.get("pitch", 24), 8, 120)
            if z.get("edge"):
                _num(where, f"zones[{i}].edge.px", z["edge"].get("px", 2), 1, 20)
                _check_color(where, f"zones[{i}].edge.color", z["edge"].get("color", "text"))
        t = d.setdefault("text", {"zone": 0})
        if set(t) - {"zone", "zones", "inner", "pad"}:
            _fail(where, "text は {zone, zones, inner, pad}")
        t.setdefault("inner", "h")
        if t["inner"] not in ("h", "v"):
            _fail(where, "text.inner は h か v")
        t.setdefault("pad", 40)
        _num(where, "text.pad", t["pad"], 0, 300)
        for zi in ([t.get("zone")] if t.get("zone") is not None else []) + list(t.get("zones") or []):
            if not (isinstance(zi, int) and 0 <= zi < len(zs)):
                _fail(where, f"text の区画番号 {zi!r} が zones にありません")
        if t.get("zone") is None and not t.get("zones"):
            t["zone"] = 0
        if t["inner"] == "v" and t.get("zones"):
            _fail(where, "縦組みは1つの区画（text.zone）だけ")
    elif principle == "big_char":
        d.setdefault("pick", "first")
        if d["pick"] not in ("digit", "kanji", "first"):
            _fail(where, "pick は digit/kanji/first")
        d.setdefault("scale", 0.9)
        _num(where, "scale", d["scale"], 0.3, 1.0)
        d.setdefault("color", "accent")
        if d["color"] not in ("accent", "text"):
            _fail(where, "color は accent か text")
        d.setdefault("cut", None)
        if d["cut"] not in (None,) + TREATS:
            _fail(where, f"cut は {TREATS} か null")
        d.setdefault("cut_px", 14)
        _num(where, "cut_px", d["cut_px"], 2, 60)
        d.setdefault("rest", {})
        if set(d["rest"]) - {"size_max", "gap"}:
            _fail(where, "rest は {size_max, gap}")
        d["rest"].setdefault("size_max", 120)
        d["rest"].setdefault("gap", 30)
        _num(where, "rest.size_max", d["rest"]["size_max"], 60, 300)
        _num(where, "rest.gap", d["rest"]["gap"], 0, 200)
    elif principle == "strew":
        d.setdefault("rows", 0)
        _num(where, "rows", d["rows"], 0, 6)
        d.setdefault("size_max", 170)
        _num(where, "size_max", d["size_max"], 60, 400)
        d.setdefault("jitter", 0.12)
        _num(where, "jitter", d["jitter"], 0, 0.4)
        d.setdefault("angle", 8)
        _num(where, "angle", d["angle"], 0, 25)
        d.setdefault("scale", [0.9, 1.15])
        if not (isinstance(d["scale"], list) and len(d["scale"]) == 2 and 0.5 <= d["scale"][0] <= d["scale"][1] <= 1.6):
            _fail(where, "scale は [下, 上]（0.5〜1.6）")
        d.setdefault("tag", None)
        if d["tag"] is not None:
            _check_panel(where, d["tag"])
        d.setdefault("tag_pad", 0.28)
        _num(where, "tag_pad", d["tag_pad"], 0, 1)
        d.setdefault("tag_fills", ["text"])
        if not (isinstance(d["tag_fills"], list) and d["tag_fills"] and all(_is_color(c) for c in d["tag_fills"])):
            _fail(where, "tag_fills は色の配列")
    elif principle == "path":
        if d.get("kind") not in PATH_KINDS:
            _fail(where, f"kind は {PATH_KINDS} のどれか")
        d.setdefault("dx", 0.9)
        d.setdefault("dy", 0.6)
        d.setdefault("amp", 0.5)
        d.setdefault("period", 6)
        for k, lo, hi in (("dx", 0.2, 2.5), ("dy", -2.5, 2.5), ("amp", 0, 2), ("period", 2, 20)):
            _num(where, k, d[k], lo, hi)
        d.setdefault("follow", False)
        d.setdefault("size_max", 150)
        _num(where, "size_max", d["size_max"], 60, 400)
        d.setdefault("rail", None)
        if d["rail"] is not None:
            _num(where, "rail.px", d["rail"].get("px", 2), 1, 12)
            _check_color(where, "rail.color", d["rail"].get("color", "text"))
    elif principle == "page":
        d.setdefault("align", "left")
        if d["align"] not in ("left", "center"):
            _fail(where, "align は left か center")
        d.setdefault("head_scale", 1.0)
        d.setdefault("lead_scale", 0.45)
        d.setdefault("gap_em", 0.3)
        d.setdefault("frame_w", 860)
        _num(where, "head_scale", d["head_scale"], 0.3, 1.5)
        _num(where, "lead_scale", d["lead_scale"], 0.2, 1.0)
        _num(where, "gap_em", d["gap_em"], 0, 2)
        _num(where, "frame_w", d["frame_w"], 400, 896)
        rules = d.setdefault("rules", [])
        for r in rules:
            if set(r) - {"at", "px", "color", "gap", "px2", "inset"} or r.get("at") not in ("top", "between", "bottom", "each_row"):
                _fail(where, "rules は {at: top|between|bottom|each_row, px, color, gap, px2, inset} の配列")
            _num(where, "rules.px", r.get("px", 2), 1, 20)
            _check_color(where, "rules.color", r.get("color", "text"))
        d.setdefault("folio", None)
        if d["folio"] is not None:
            if set(d["folio"]) - {"at", "scale", "color"} or d["folio"].get("at", "bottom_right") not in ("bottom_right", "bottom_left", "top_right"):
                _fail(where, "folio は {at: bottom_right|bottom_left|top_right, scale, color}")
            _num(where, "folio.scale", d["folio"].get("scale", 0.2), 0.08, 0.6)
        d.setdefault("ruler", None)
        if d["ruler"] is not None:
            if set(d["ruler"]) - {"pitch", "major", "color", "px", "w"}:
                _fail(where, "ruler は {pitch, major, color, px, w}")
            _num(where, "ruler.pitch", d["ruler"].get("pitch", 24), 8, 100)
            _num(where, "ruler.major", d["ruler"].get("major", 5), 2, 12)
            _num(where, "ruler.w", d["ruler"].get("w", 60), 20, 200)
        d.setdefault("numbered", False)
    return d


_DESIGN_CACHE = {}


def design_names(principle):
    """原理ごとの意匠の名前（ファイル名。名前の順）。ファイルを開かない"""
    if principle not in PRINCIPLES:
        raise ValueError(f"原理 '{principle}' は {PRINCIPLES} にありません")
    d = LAYOUT_DIR / principle
    return tuple(sorted(p.stem for p in d.glob("*.json"))) if d.is_dir() else ()


def load_design(principle, name):
    """意匠の JSON を読んで検査する（同じ名前は1回だけ読む）。無い名前・形の間違いは DesignError"""
    key = (principle, name)
    hit = _DESIGN_CACHE.get(key)
    if hit is not None:
        return hit
    if principle not in PRINCIPLES:
        raise DesignError(f"原理 '{principle}' は {PRINCIPLES} にありません")
    if not isinstance(name, str) or name not in design_names(principle):
        raise DesignError(f"意匠 '{name}' は {principle} にありません（{', '.join(design_names(principle)) or '1つも無い'}）")
    path = LAYOUT_DIR / principle / f"{name}.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise DesignError(f"意匠 {principle}/{name}: JSON として読めません（{e}）")
    d = validate_design(principle, raw, name)
    _DESIGN_CACHE[key] = d
    return d


def has_layers(principle, design_name):
    """この意匠は面（面・格子・区画などの層、または字に焼いた札）を持つか。持つなら、行の境目の小さな空きで面が消えて戻る瞬きを避けるため、
    退場を swap にし、前の行を延ばす対象になる。**この問いの答えはここだけ**：プランを作るとき（kinetic._has_layers → apply_direction の退場）も、
    描画器が前の行を延ばすとき（kinetic._compute_shown）も、この関数を呼ぶ。arrange が実際に返すもの（arrangement_has_face）と一致することは
    _Cut が組むときに確かめる（食い違う意匠を足したら、止まる）"""
    d = load_design(principle, design_name)
    if principle in ("plate", "cell", "zone", "page"):
        return True
    if principle == "strew":
        return d.get("tag") is not None
    if principle == "path":
        return d.get("rail") is not None
    return False


def design_has_tag(principle, design_name):
    """この意匠は、字に焼いた札を持つか（strew の tag）"""
    return principle == "strew" and load_design(principle, design_name).get("tag") is not None


def arrangement_has_face(arr):
    """arrange が実際に返したものが面を持つか：層（面・格子・区画）か、字に焼いた札（slot の tag）。has_layers の答えと一致しなければならない"""
    return bool(arr["layers"]) or any(s.get("tag") for s in arr["slots"])


def vertical_box(principle, design_name):
    """縦組みの意匠が、段を組むときに使う枠 {"w": 段の並びに使える幅 px, "h": 段の長さの上限 px, "top": 画面の上端から}。縦組みでなければ None。
    プランを作るとき（kinetic.arrange_vertical）が読む"""
    d = load_design(principle, design_name)
    if principle == "plate" and d["inner"] == "v":
        return {"w": d["inner_w"], "h": d["inner_h"], "top": None}
    if principle == "zone" and d["text"]["inner"] == "v":
        z = d["zones"][d["text"]["zone"]]
        x0, y0, x1, y1 = z["rect"]
        pad = d["text"]["pad"]
        return {"w": (x1 - x0) * W - 2 * pad, "h": (y1 - y0) * H - 2 * pad, "top": y0 * H + pad}
    return None


def uses_vertical(principle, design_name):
    """この意匠は縦組みの字形（OpenType の vert）を使うか。使うなら入りは縦組みで使えるものに限る（kinetic_vertical.ENTRANCES）"""
    d = load_design(principle, design_name)
    return ((principle == "plate" and d["inner"] == "v") or (principle == "zone" and d["text"]["inner"] == "v")
            or (principle == "cell" and d["flow"] == "v"))


def catalog_problems():
    """全部の意匠の JSON を読んで検査する。食い違いの文の一覧（空なら一致）"""
    bad = []
    for p in PRINCIPLES:
        if not design_names(p):
            bad.append(f"{p}: 意匠が1つもありません")
        for n in design_names(p):
            try:
                load_design(p, n)
            except DesignError as e:
                bad.append(str(e))
    for p in sorted(x.name for x in LAYOUT_DIR.iterdir() if x.is_dir()):
        if p not in PRINCIPLES:
            bad.append(f"layouts/{p} は原理ではありません")
    return bad


# ---------------------------------------------------------------------------
# 色

def _hex_rgb(s):
    s = s.lstrip("#")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def to_rgb(c):
    if isinstance(c, str):
        return _hex_rgb(c)
    return tuple(int(round(v)) for v in c[:3])


def color(spec, colors):
    """色の指定 → (r, g, b)。colors は {"text","bg","accent","stroke"}（'#RRGGBB' か (r,g,b)）"""
    if spec is None:
        return None
    if isinstance(spec, (tuple, list)):
        return tuple(int(v) for v in spec[:3])
    if isinstance(spec, dict):
        a, b, k = spec["mix"]
        ca, cb = color(a, colors), color(b, colors)
        return tuple(int(round(ca[i] + (cb[i] - ca[i]) * k)) for i in range(3))
    if spec in ROLES:
        return to_rgb(colors[spec])
    return _hex_rgb(spec)


def _lum(c):
    def lin(v):
        v /= 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = c
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a, b):
    la, lb = _lum(to_rgb(a)), _lum(to_rgb(b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _alpha(c, a=255):
    return tuple(c) + (a,)


# ---------------------------------------------------------------------------
# 面（panel）の描画。超サンプリングで縁をなめらかに

def _poly_shape(shape, w, h, inset, radius_px):
    """形ごとの外形（超サンプリング前の座標）。戻り値: ('rect'|'round', box, r) か ('poly', points)"""
    x0, y0, x1, y1 = inset, inset, w - inset, h - inset
    if shape == "rect" or shape == "ticket":
        return ("rect", (x0, y0, x1, y1), 0)
    if shape == "round":
        return ("round", (x0, y0, x1, y1), max(radius_px - inset, 0))
    if shape == "ema":
        peak = (y1 - y0) * 0.2
        return ("poly", [(x0, y0 + peak), ((x0 + x1) / 2, y0), (x1, y0 + peak), (x1, y1), (x0, y1)])
    # tag：上の2つの角を斜めに落とす
    c = min(x1 - x0, y1 - y0) * 0.22
    return ("poly", [(x0 + c, y0), (x1 - c, y0), (x1, y0 + c), (x1, y1), (x0, y1), (x0, y0 + c)])


def _shape_mask(w, h, panel, inset, seed):
    """面の形のマスク（'L'。超サンプリングの大きさ）。slits・hole・tear・ticket の欠けも引く"""
    shape = panel.get("shape", "rect")
    r_px = panel.get("radius", 0) * min(w, h)
    m = Image.new("L", (w * SS, h * SS), 0)
    d = ImageDraw.Draw(m)
    kind = _poly_shape(shape, w, h, inset, r_px)
    if kind[0] == "rect":
        d.rectangle([v * SS for v in kind[1]], fill=255)
    elif kind[0] == "round":
        x0, y0, x1, y1 = kind[1]
        d.rounded_rectangle([x0 * SS, y0 * SS, x1 * SS - 1, y1 * SS - 1], radius=kind[2] * SS, fill=255)
    else:
        d.polygon([(x * SS, y * SS) for x, y in kind[1]], fill=255)
    if shape == "ticket":
        rr = min(w, h) * 0.12
        for cx in (0, w):
            d.ellipse([(cx - rr) * SS, (h / 2 - rr) * SS, (cx + rr) * SS, (h / 2 + rr) * SS], fill=0)
    sl = panel.get("slits")
    if sl:
        n, ln, px = int(sl.get("count", 2)), sl.get("len", 0.4), sl.get("px", 6)
        for i in range(n):
            cx = w * (i + 1) / (n + 1)
            d.rectangle([(cx - px / 2) * SS, (h * (1 - ln)) * SS, (cx + px / 2) * SS, h * SS], fill=0)
    ho = panel.get("hole")
    if ho:
        r = ho.get("r", 12)
        cy = ho.get("inset", 40)
        d.ellipse([(w / 2 - r) * SS, (cy - r) * SS, (w / 2 + r) * SS, (cy + r) * SS], fill=0)
    fo = panel.get("fold")
    if fo:
        s = fo.get("size", 40)
        d.polygon([((w - s) * SS, h * SS), (w * SS, h * SS), (w * SS, (h - s) * SS)], fill=0)
    te = panel.get("tear")
    if te:
        amp = te.get("amp", 8)
        step = max(amp * 1.6, 6)
        x = 0.0
        k = 0
        pts = [(0, h)]
        while x <= w:
            jag = (kinetic_points._crc("tear", seed, k) % 1000) / 1000.0
            pts.append((x, h - jag * amp))
            x += step
            k += 1
        pts += [(w, h - amp), (w, h)]
        d.polygon([(px_ * SS, py_ * SS) for px_, py_ in pts], fill=0)
        d.rectangle([0, (h - 1) * SS, w * SS, h * SS], fill=0)
    return m


def _down(m):
    return m.resize((m.width // SS, m.height // SS), Image.LANCZOS)


def panel_margin(panel):
    """面の画像が本体の外に持つ余白（影・縁の張り出し・紐）"""
    m = 6
    sh = panel.get("shadow")
    if sh:
        m = max(m, int(max(abs(sh.get("dx", 0)), abs(sh.get("dy", 0))) + sh.get("blur", 0) * 2 + 6))
    for b in panel.get("bars") or []:
        m = max(m, int(b.get("overhang", 0)) + 4)
    if panel.get("cord"):
        m = max(m, int(panel["cord"].get("len", 60)) + 8)
    return m


def paint_panel(w, h, panel, colors, seed):
    """面を描く。戻り値 (RGBA 画像, 余白 m)。本体の左上は画像の (m, m)。本体の大きさは w×h"""
    w, h = int(round(w)), int(round(h))
    m = panel_margin(panel)
    img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
    body = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fill = color(panel.get("fill", "text"), colors) if panel.get("fill", "text") is not None else None
    outer = _down(_shape_mask(w, h, panel, 0, seed))
    full = outer
    if fill is not None:
        a = panel.get("fill_alpha", 255)
        body.paste(Image.new("RGBA", (w, h), _alpha(fill, a)), (0, 0), outer.point(lambda v: v * a // 255) if a < 255 else outer)
    fo = panel.get("fold")
    if fo and fill is not None:
        s = fo.get("size", 40)
        fm = Image.new("L", (w * SS, h * SS), 0)
        ImageDraw.Draw(fm).polygon([((w - s) * SS, h * SS), (w * SS, (h - s) * SS), ((w - s) * SS, (h - s) * SS)], fill=255)
        flap = tuple(max(0, v - 28) if _lum(fill) > 0.4 else min(255, v + 40) for v in fill)      # 折れた角：明るい面は少し暗く、暗い面は少し明るく
        body.paste(Image.new("RGBA", (w, h), _alpha(flap)), (0, 0), _down(fm))
    br = panel.get("border")
    if br and br.get("px", 0) > 0:
        ins = br.get("inset", 0)
        o = _down(_shape_mask(w, h, panel, ins, seed))
        i = _down(_shape_mask(w, h, panel, ins + br["px"], seed))
        ring = ImageChops.subtract(o, i)
        body.paste(Image.new("RGBA", (w, h), _alpha(color(br.get("color", "text"), colors))), (0, 0), ring)
        if br.get("px2", 0) > 0:
            gp = br.get("gap", 6)
            o2 = _down(_shape_mask(w, h, panel, ins + br["px"] + gp, seed))
            i2 = _down(_shape_mask(w, h, panel, ins + br["px"] + gp + br["px2"], seed))
            body.paste(Image.new("RGBA", (w, h), _alpha(color(br.get("color2", br.get("color", "text")), colors))), (0, 0), ImageChops.subtract(o2, i2))
    sp = panel.get("speckle", 0)
    if sp:
        rng = np.random.default_rng(kinetic_points._crc("speckle", seed))
        a = np.asarray(body.getchannel("A"), dtype=np.uint8).copy()
        drop = rng.random(a.shape) < sp
        a[drop] = 0
        body.putalpha(Image.fromarray(a))
    img.paste(body, (m, m), body)
    shadow_src = outer
    for b in panel.get("bars") or []:
        bw = b.get("px", 10)
        ov = b.get("overhang", 0)
        col = _alpha(color(b.get("color", "accent"), colors))
        e = b["edge"]
        if e == "top":
            box = (m - ov, m - bw // 2, m + w + ov, m + bw - bw // 2 + bw // 2)
        elif e == "bottom":
            box = (m - ov, m + h - bw // 2, m + w + ov, m + h + bw - bw // 2)
        elif e == "left":
            box = (m - bw // 2, m - ov, m + bw - bw // 2 + bw // 2, m + h + ov)
        else:
            box = (m + w - bw // 2, m - ov, m + w + bw - bw // 2, m + h + ov)
        bm = Image.new("L", (img.width * SS, img.height * SS), 0)
        ImageDraw.Draw(bm).rounded_rectangle([v * SS for v in box], radius=min(bw, 12) * SS / 2, fill=255)
        img.paste(Image.new("RGBA", img.size, col), (0, 0), _down(bm))
    co = panel.get("cord")
    if co:
        cl = co.get("len", 60)
        cp = co.get("px", 4)
        col = _alpha(color(co.get("color", "accent"), colors))
        ho = panel.get("hole")
        x = m + w / 2
        y0 = m + (ho.get("inset", 40) if ho else 0)
        cm = Image.new("L", (img.width * SS, img.height * SS), 0)
        dd = ImageDraw.Draw(cm)
        dd.line([(x * SS, y0 * SS), (x * SS, (m - cl) * SS)], fill=255, width=int(cp * SS))
        dd.ellipse([(x - cp * 1.6) * SS, (m - cl - cp * 1.6) * SS, (x + cp * 1.6) * SS, (m - cl + cp * 1.6) * SS], fill=255)
        img.paste(Image.new("RGBA", img.size, col), (0, 0), _down(cm))
    sh = panel.get("shadow")
    if sh:
        sm = Image.new("L", img.size, 0)
        sm.paste(shadow_src, (m + int(sh.get("dx", 0)), m + int(sh.get("dy", 0))))
        if sh.get("blur", 0):
            sm = sm.filter(ImageFilter.GaussianBlur(sh["blur"]))
        sa = sh.get("alpha", 90)
        sm = sm.point(lambda v: v * sa // 255)
        scol = color(sh.get("color", "stroke"), colors)
        under = Image.new("RGBA", img.size, _alpha(scol))
        under.putalpha(sm)
        # 影は面の本体の下に回す（面の画素が重なる所は面が勝つ）
        img = Image.alpha_composite(under, img)
    return img, m


# ---------------------------------------------------------------------------
# 格子・区画・字形の加工

def paint_grid(cols, rows, cell, g, colors):
    """格子（原稿用紙の罫など）。本体は cols*cell × rows*cell。戻り値 (画像, 余白 m)"""
    px = int(g.get("px", 2))
    col = _alpha(color(g.get("color", "accent"), colors))
    outer = int(g.get("outer_px", 0))
    gap = int(g.get("outer_gap", 0))
    m = (outer + gap) * (2 if g.get("outer_gap") else 1) + 6
    w, h = cols * cell, rows * cell
    img = Image.new("RGBA", (w + 2 * m, h + 2 * m), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    lines = g.get("lines", "all")
    if lines in ("all", "cols"):
        for i in range(cols + 1):
            x = m + i * cell
            d.rectangle([x - px // 2, m, x - px // 2 + px - 1, m + h - 1], fill=col)
    if lines in ("all", "rows"):
        for j in range(rows + 1):
            y = m + j * cell
            d.rectangle([m, y - px // 2, m + w - 1, y - px // 2 + px - 1], fill=col)
    if g.get("marks"):
        mc = _alpha(color(g.get("mark_color", g.get("color", "accent")), colors), 140)
        for i in range(cols):
            for j in range(rows):
                cx, cy = m + i * cell + cell // 2, m + j * cell + cell // 2
                n = max(cell // 8, 4)
                d.line([(cx - n, cy), (cx + n, cy)], fill=mc, width=max(px // 2, 1))
                d.line([(cx, cy - n), (cx, cy + n)], fill=mc, width=max(px // 2, 1))
    if outer:
        o = outer
        d.rectangle([m - o // 2, m - o // 2, m + w + o // 2 - 1, m + h + o // 2 - 1], outline=col, width=o)
        if gap:
            k = gap + o
            d.rectangle([m - k, m - k, m + w + k - 1, m + h + k - 1], outline=col, width=max(o // 2, 1))
    return img, m


def paint_zone(wpx, hpx, z, colors, seed):
    """区画1つ（地の色と模様）。戻り値 (画像, 0)"""
    wpx, hpx = int(round(wpx)), int(round(hpx))
    fill = color(z.get("fill"), colors)
    img = Image.new("RGBA", (wpx, hpx), _alpha(fill) if fill is not None else (0, 0, 0, 0))
    pat = z.get("pattern")
    if pat:
        pc = color(z.get("pattern_color", "text"), colors)
        pa = int(255 * z.get("pattern_alpha", 0.2))
        pitch = max(int(round(wpx / max(round(wpx / int(z.get("pitch", 24))), 1))), 8) if pat in ("lines_v", "lattice") else int(z.get("pitch", 24))
        layer = Image.new("RGBA", (wpx * SS, hpx * SS), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        col = _alpha(pc, pa)
        if pat == "dots":
            # 網点：上から下へ点が大きくなる（濃さの勾配）
            rows_n = hpx // pitch + 1
            for j in range(rows_n):
                r = pitch * (0.08 + 0.34 * j / max(rows_n - 1, 1))
                for i in range(wpx // pitch + 2):
                    cx = (i + (0.5 if j % 2 else 0)) * pitch
                    cy = (j + 0.5) * pitch
                    d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], fill=col)
        elif pat == "lines_v":
            for i in range(wpx // pitch + 1):
                x = i * pitch
                d.rectangle([x * SS, 0, (x + 2) * SS, hpx * SS], fill=col)
        elif pat == "lines_h":
            for j in range(hpx // pitch + 1):
                y = j * pitch
                d.rectangle([0, y * SS, wpx * SS, (y + 2) * SS], fill=col)
        else:   # lattice：障子の桟（太い枠と細い格子）
            for i in range(wpx // pitch + 1):
                x = i * pitch
                d.rectangle([x * SS, 0, (x + 4) * SS, hpx * SS], fill=col)
            for j in range(hpx // (pitch * 2) + 1):
                y = j * pitch * 2
                d.rectangle([0, y * SS, wpx * SS, (y + 4) * SS], fill=col)
        layer = layer.resize((wpx, hpx), Image.LANCZOS)
        img = Image.alpha_composite(img, layer)
    ed = z.get("edge")
    if ed:
        ec = _alpha(color(ed.get("color", "text"), colors))
        ImageDraw.Draw(img).rectangle([0, 0, wpx - 1, hpx - 1], outline=ec, width=int(ed.get("px", 2)))
    return img, 0


def treat_glyph(img, kind, px, seed):
    """大きな字形の加工（字の画像の不透明度だけ変える）。crack＝割れ目（地が見える線）／stencil＝ステンシルの橋／contour＝輪郭だけ（等高線）。
    戻り値は新しい RGBA 画像（元と同じ大きさ）"""
    if kind not in TREATS:
        raise ValueError(f"字形の加工 '{kind}' は {TREATS} にありません")
    img = img.copy()
    w, h = img.size
    a = img.getchannel("A")
    if kind == "crack":
        gap = Image.new("L", (w * SS, h * SS), 0)
        d = ImageDraw.Draw(gap)
        for k in range(2):
            x = w * (0.28 + 0.4 * k) + ((kinetic_points._crc("crack", seed, k, "x") % 1000) / 1000 - 0.5) * w * 0.12
            y = -2.0
            pts = [(x, y)]
            n = 7
            for s in range(n):
                y += h / n
                x += ((kinetic_points._crc("crack", seed, k, s) % 1000) / 1000 - 0.5) * w * 0.22
                pts.append((x, y))
            d.line([(a_ * SS, b_ * SS) for a_, b_ in pts], fill=255, width=int(px * SS), joint="curve")
        gap = gap.resize((w, h), Image.LANCZOS)
        a = ImageChops.multiply(a, ImageChops.invert(gap))
    elif kind == "stencil":
        gap = Image.new("L", (w, h), 0)
        d = ImageDraw.Draw(gap)
        for f in (0.36, 0.66):
            y = int(h * f)
            d.rectangle([0, y, w, y + int(px)], fill=255)
        d.rectangle([int(w * 0.5 - px / 2), 0, int(w * 0.5 + px / 2), h], fill=255)
        a = ImageChops.multiply(a, ImageChops.invert(gap))
    else:
        # 輪郭：外側の縁から内側へ、px の太さの輪を px の隙間を置いて3重に残す（等高線）
        step = max(int(px), 2)
        cur = a
        out = Image.new("L", (w, h), 0)
        for _k in range(3):
            inner = cur.filter(ImageFilter.MinFilter(2 * step + 1))          # 内側へ step 進めた形
            out = ImageChops.lighter(out, ImageChops.subtract(cur, inner))   # この輪（縁から step の太さ）
            cur = inner.filter(ImageFilter.MinFilter(2 * step + 1))          # 隙間を step 置いて、次の輪の外側へ
        a = out
    img.putalpha(a)
    return img


def bake_tag(glyph_img, tag_panel, tag_fill, ink_off, tag_size, colors, seed):
    """字の画像（RGBA）に、小さな札（面）を後ろに焼き込んだ新しい画像を返す。札は tag_size 四方で、画像の中心が札の中心。
    ink_off＝札の中心から見た、字の画像の中心のずれ (dx, dy)（字の枠の中心に札を置き、字のインクは枠の中でずれた位置に載る）。影を含めた画像の大きさは panel_margin で決まる"""
    panel = dict(tag_panel, fill=tag_fill)
    img, m = paint_panel(tag_size, tag_size, panel, colors, seed)
    cx = img.width / 2 + ink_off[0]
    cy = img.height / 2 + ink_off[1]
    out = img.copy()
    out.alpha_composite(glyph_img, (int(round(cx - glyph_img.width / 2)), int(round(cy - glyph_img.height / 2))))
    return out


# ---------------------------------------------------------------------------
# 面の層（遅延で作る）

_LAYER_CACHE = OrderedDict()


def layer_image(layer):
    """層の画像 (RGBA, 余白 m)。作ったものは最近の LAYER_CACHE_MAX 個だけ持つ"""
    k = layer["id"]
    hit = _LAYER_CACHE.get(k)
    if hit is not None:
        _LAYER_CACHE.move_to_end(k)
        return hit
    res = layer["build"]()
    _LAYER_CACHE[k] = res
    while len(_LAYER_CACHE) > LAYER_CACHE_MAX:
        _LAYER_CACHE.popitem(last=False)
    return res


def clear_layer_cache():
    _LAYER_CACHE.clear()


def _layer(lid, build, x0, y0, x1, y1, z="under", **extra):
    d = {"id": lid, "build": build, "x0": float(x0), "y0": float(y0), "x1": float(x1), "y1": float(y1), "z": z}
    d.update(extra)
    return d


# ---------------------------------------------------------------------------
# 組む

class Ctx:
    """_Cut が渡す、組むのに要る情報。字を作る前の計算（字の送りと行の高さ）だけで組めるようにする"""

    def __init__(self, *, cut, rows, colors, text_width, ty, cap, min_px, tracking, leading, adv, metrics, font, strict,
                 vertical=None, side=92, vside=70):
        self.cut = cut
        self.rows = list(rows)
        self.flat = "".join(rows)
        self.colors = colors
        self.text_width = text_width
        self.ty = ty
        self.cap = cap
        self.min_px = min_px
        self.tracking = tracking
        self.leading = leading
        self.adv = adv
        self.metrics = metrics
        self.font = font
        self.strict = strict
        self.vertical = vertical          # {"rows": 段の文字列の並び, "size": 大きさ px}（縦組みの意匠。プランを作るときに決めてある）
        self.side = side
        self.vside = vside
        self.notes = []
        self.face = None
        self.ratio = None
        self.seed = kinetic_points._crc("layout", cut["index"])
        self.lim_w = min(text_width, W - 2 * side) - 8      # 字が左右の余白（side）を割らない幅。字の縁のはみ出しの分を引く


def _too_small(ctx, label, size):
    from look import LookError
    msg = (f"行{ctx.cut['index']}: {label} の字が {size}px になり、下限 {ctx.min_px}px を割ります。"
           f"break_after・max_px・min_px・意匠を見直してください。黙って縮めず止めました")
    if ctx.strict:
        raise LookError(msg)
    ctx.notes.append(msg.replace("黙って縮めず止めました", "【要確認】"))


def _fit(cap, ok, lo=1):
    s = int(cap)
    while s > lo and not ok(s):
        s -= 1
    return s


def _row_adv(ctx, row, size):
    return sum(ctx.adv(ch, size) for ch in row) + ctx.tracking * size * (len(row) - 1)


def _row_width(ctx, row, size):
    """段の幅。送りの合計と、字のインクが実際に張り出す幅（先頭字の左・末尾字の右の張り出し）のうち広いほう。余白の検査はインクで見る"""
    adv = sum(ctx.adv(ch, size) for ch in row) + ctx.tracking * size * (len(row) - 1)
    f = ctx.font(size)
    ink = adv - ctx.adv(row[-1], size) + f.getbbox(row[-1])[2] - f.getbbox(row[0])[0]
    return max(adv, ink)


def _h_block(ctx, rows, size, left, top, block_w, align="center", flat0=0, row0=0):
    """横組みの段を並べた字の置き場（左上 left, top、幅 block_w）。字の位置は「送りの原点（x）と行の上端（y）」"""
    lead = size * ctx.leading
    slots, fi = [], flat0
    for ri, row in enumerate(rows):
        rw = _row_adv(ctx, row, size)
        x = left + ((block_w - rw) / 2 if align == "center" else 0)
        y = top + ri * lead
        for ci, ch in enumerate(row):
            slots.append({"ch": ch, "size": size, "mode": "h", "x": x, "y": y, "flat": fi, "n": 1, "row": row0 + ri, "ci0": ci})
            x += ctx.adv(ch, size) + ctx.tracking * size
            fi += 1
    return slots


def _v_block(ctx, cols, size, cx, top, flat0=0):
    """縦組みの段を並べた字の置き場（段の並びの中心 cx、段の頭の y が top）。字の位置は「マスの中心」"""
    n = len(cols)
    slots, fi = [], flat0
    for ri, row in enumerate(cols):
        xc = cx + ((n - 1) / 2 - ri) * size * kinetic_vertical.COL_PITCH
        for k, (unit, ci0) in enumerate(kinetic_vertical.units_of(row)):
            slots.append({"ch": unit, "size": size, "mode": "v", "x": xc, "y": top + (k + 0.5) * size * kinetic_vertical.PITCH,
                          "flat": fi, "n": len(unit), "row": ri, "ci0": ci0})
            fi += len(unit)
    return slots


def _ink_note(ctx, d, face, label):
    ink = color(d.get("ink", "text"), ctx.colors)
    r = contrast(ink, face)
    ctx.face, ctx.ratio = face, r
    if r < 4.5:
        ctx.notes.append(f"行{ctx.cut['index']}: {label} の面と字の比が {r:.2f}（4.5 未満。要判定）")
    return r


def arrange_plate(ctx, d, name):
    inner, panel = d["inner"], d["panel"]
    edge = PLATE_EDGE_MARGIN
    cut = ctx.cut
    seed = ctx.seed
    cx = W / 2 + d["x_off"]
    if inner == "h":
        pl, pt, pr, pb = d["pad_em"]
        rows = ctx.rows
        max_w = W if d["full_w"] else min(d["max_w"], W - 2 * edge)
        lim = ctx.lim_w

        def ok(s):
            tw = max(_row_width(ctx, r, s) for r in rows)
            if tw > lim + 1e-6:
                return False
            if not d["full_w"] and tw + (pl + pr) * s > max_w:
                return False
            return len(rows) * s * ctx.leading + (pt + pb) * s <= H - 2 * edge

        s = _fit(ctx.cap, ok)
        if s < ctx.min_px:
            _too_small(ctx, f"plate/{name}", s)
        tw = max(_row_width(ctx, r, s) for r in rows)
        pw = W if d["full_w"] else tw + (pl + pr) * s
        ho = panel.get("hole")
        pt = max(pt, (ho["inset"] + ho["r"] + 14) / s) if ho else pt      # 穴は字の上に空ける（字が小さい行でも穴と字が重ならない）
        ph = len(rows) * s * ctx.leading + (pt + pb) * s
        cy = min(max(H * ctx.ty, max(edge, ctx.vside - pt * s) + ph / 2), H - edge - ph / 2)
        left = cx - pw / 2 + pl * s + ((pw - (pl + pr) * s) - tw) / 2
        top = cy - ph / 2 + pt * s
        slots = _h_block(ctx, rows, s, left, top, tw, align="center")
        size = s
    else:
        cols, s = ctx.vertical["rows"], ctx.vertical["size"]
        pl, pt, pr, pb = d["pad_px"]
        iw, ih = d["inner_w"], d["inner_h"]
        pw, ph = iw + pl + pr, ih + pt + pb
        cy = min(max(H * ctx.ty, max(edge, ctx.vside - pt) + ph / 2), H - edge - ph / 2)
        ext = max(kinetic_vertical.row_extent(r) for r in cols)
        top = cy - ph / 2 + pt + (ih - ext * s * kinetic_vertical.PITCH) / 2
        slots = _v_block(ctx, cols, s, cx - pw / 2 + pl + iw / 2 + (pl - pr) * 0, top)
        size = s
    colors = ctx.colors
    layers = [_layer(f"plate:{seed}:{name}:{int(pw)}x{int(ph)}", lambda: paint_panel(pw, ph, panel, colors, seed),
                     cx - pw / 2, cy - ph / 2, cx + pw / 2, cy + ph / 2, "under")]
    face = color(panel.get("fill", "text"), colors) if panel.get("fill", "text") is not None else color("bg", colors)
    _ink_note(ctx, d, face, f"plate/{name}")
    return {"slots": slots, "layers": layers, "angle": d["angle"], "size": size, "ink": d["ink"]}


def arrange_cell(ctx, d, name):
    flat = ctx.flat
    g = d["grid"]
    gr = d["glyph"]
    edge = ctx.side
    colors = ctx.colors
    seed = ctx.seed
    paper = d["paper"]
    pad = paper["pad"] if paper else 0
    usable_w = W - 2 * edge - 2 * pad
    usable_h = H - 2 * ctx.vside - 2 * pad
    if d["flow"] == "h":
        units = [(c, i) for i, c in enumerate(flat)]
        n = len(units)
        rows_n = max(1, math.ceil(n / d["cols_max"]))
        while True:
            cols = max(math.ceil(n / rows_n), min(d["cols_min"], d["cols_max"]))
            cell = min(d["cell_max"], int(usable_w / cols))
            gs = int(cell * gr)
            fits_h = rows_n * cell <= usable_h
            if gs >= ctx.min_px and fits_h:
                break
            if cols <= 2 or rows_n >= n:
                _too_small(ctx, f"cell/{name}", gs)
                break
            # マスが小さすぎる：段（行）を増やして1行のマス数を減らす…ではなく、1行のマス数を減らして行を増やす
            rows_n += 1
            if rows_n * int(usable_w / max(math.ceil(n / rows_n), 1)) > usable_h * 3:
                _too_small(ctx, f"cell/{name}", gs)
                break
        ncols, nrows = cols, math.ceil(n / cols)
        gw, gh = ncols * cell, nrows * cell
        cx0, cy0 = W / 2 - gw / 2, min(max(H * ctx.ty - gh / 2, ctx.vside + pad), H - ctx.vside - pad - gh)
        asc, desc = ctx.metrics(gs)
        slots = []
        for k, (ch, fi) in enumerate(units):
            r_, c_ = divmod(k, ncols)
            ccx, ccy = cx0 + (c_ + 0.5) * cell, cy0 + (r_ + 0.5) * cell
            slots.append({"ch": ch, "size": gs, "mode": "h", "x": ccx - ctx.adv(ch, gs) / 2, "y": ccy - (asc + desc) / 2, "flat": fi,
                          "n": 1, "row": r_, "ci0": c_})
    else:
        units = []
        fi = 0
        for unit, _i in kinetic_vertical.units_of(flat):
            units.append((unit, fi))
            fi += len(unit)
        n = len(units)
        cols_n = max(1, math.ceil(n / d["len_max"]))
        while True:
            L = max(math.ceil(n / cols_n), min(d["len_min"], d["len_max"]))
            cell = min(d["cell_max"], int(usable_h / L), int(usable_w / cols_n))
            gs = int(cell * gr)
            if gs >= ctx.min_px or cols_n >= n or L <= 2:
                if gs < ctx.min_px:
                    _too_small(ctx, f"cell/{name}", gs)
                break
            cols_n += 1
        ncols, nrows = math.ceil(n / L), L
        gw, gh = ncols * cell, nrows * cell
        cx0, cy0 = W / 2 - gw / 2, min(max(H * ctx.ty - gh / 2, ctx.vside + pad), H - ctx.vside - pad - gh)
        slots = []
        for k, (unit, fi) in enumerate(units):
            c_, r_ = divmod(k, L)
            ccx = cx0 + (ncols - 1 - c_ + 0.5) * cell
            ccy = cy0 + (r_ + 0.5) * cell
            slots.append({"ch": unit, "size": gs, "mode": "v", "x": ccx, "y": ccy, "flat": fi, "n": len(unit), "row": c_, "ci0": 0})
    layers = []
    if paper:
        pp = dict(paper.get("panel") or {}, fill=paper["fill"])
        pw, ph = gw + 2 * pad, gh + 2 * pad
        layers.append(_layer(f"cellpaper:{seed}:{name}:{pw}x{ph}", lambda: paint_panel(pw, ph, pp, colors, seed),
                             cx0 - pad, cy0 - pad, cx0 + gw + pad, cy0 + gh + pad, "under"))
        face = color(paper["fill"], colors)
    else:
        face = color("bg", colors)
    if g.get("lines", "all") != "none" or g.get("outer_px"):
        layers.append(_layer(f"cellgrid:{seed}:{name}:{ncols}x{nrows}x{cell}", lambda: paint_grid(ncols, nrows, cell, g, colors),
                             cx0, cy0, cx0 + gw, cy0 + gh, "under"))
    _ink_note(ctx, d, face, f"cell/{name}")
    return {"slots": slots, "layers": layers, "angle": 0, "size": gs, "ink": d["ink"]}


def arrange_zone(ctx, d, name):
    colors = ctx.colors
    seed = ctx.seed
    layers = []
    rects = []
    for i, z in enumerate(d["zones"]):
        x0, y0, x1, y1 = z["rect"]
        rx0, ry0, rx1, ry1 = x0 * W, y0 * H, x1 * W, y1 * H
        rects.append((rx0, ry0, rx1, ry1))
        if z.get("fill") is not None or z.get("pattern") or z.get("edge"):
            layers.append(_layer(f"zone:{seed}:{name}:{i}", (lambda z=z, w=rx1 - rx0, h=ry1 - ry0, i=i: paint_zone(w, h, z, colors, seed + i)),
                                 rx0, ry0, rx1, ry1, "under"))
    t = d["text"]
    pad = t["pad"]
    slots = []
    size = ctx.cap
    face = color("bg", colors)
    if t["inner"] == "v":
        zi = t["zone"]
        rx0, ry0, rx1, ry1 = rects[zi]
        cols, s = ctx.vertical["rows"], ctx.vertical["size"]
        ext = max(kinetic_vertical.row_extent(r) for r in cols)
        top = (ry0 + ry1) / 2 - ext * s * kinetic_vertical.PITCH / 2
        slots = _v_block(ctx, cols, s, (rx0 + rx1) / 2, top)
        size = s
        zf = d["zones"][zi].get("fill")
        face = color(zf, colors) if zf is not None else face
    else:
        targets = t.get("zones") or [t["zone"]]
        rows = ctx.rows
        # 区画に段を割り当てる：読む順に、前の段から順に区画へ（段が区画より多ければ、前の区画に多めに）。区画ごとに、その区画の段を中央に組む
        by_zone = {}
        nz, nr = len(targets), len(rows)
        for ri, r in enumerate(rows):
            zi = targets[min(ri * nz // nr, nz - 1)] if nr >= nz else targets[ri]
            by_zone.setdefault(zi, []).append((ri, r))
        # 大きさは全区画で同じにする（区画の幅に収まる最大のうち最小）
        lim = ctx.lim_w

        def ok(s):
            for zi, items in by_zone.items():
                rx0, ry0, rx1, ry1 = rects[zi]
                for _ri, r in items:
                    if _row_width(ctx, r, s) > min(rx1 - rx0 - 2 * pad, lim) + 1e-6:
                        return False
                if len(items) * s * ctx.leading > ry1 - ry0 - 2 * pad:
                    return False
            return True

        s = _fit(ctx.cap, ok)
        if s < ctx.min_px:
            _too_small(ctx, f"zone/{name}", s)
        size = s
        fi = 0
        starts = []
        for r in rows:
            starts.append(fi)
            fi += len(r)
        for zi, items in by_zone.items():
            rx0, ry0, rx1, ry1 = rects[zi]
            tw = max(_row_width(ctx, r, s) for _ri, r in items)
            top = (ry0 + ry1) / 2 - len(items) * s * ctx.leading / 2
            left = (rx0 + rx1) / 2 - tw / 2
            for k, (ri, r) in enumerate(items):
                slots += _h_block(ctx, [r], s, left, top + k * s * ctx.leading, tw, flat0=starts[ri], row0=ri)
        zf = d["zones"][targets[0]].get("fill")
        face = color(zf, colors) if zf is not None else face
    _ink_note(ctx, d, face, f"zone/{name}")
    return {"slots": slots, "layers": layers, "angle": 0, "size": size, "ink": d["ink"]}


def _pick_big(flat, how):
    """大きく置く字の位置の範囲 (a, b)。数字は連なりの先頭から最大2桁。見つからなければ先頭の1字（注を返す）"""
    note = None
    if how == "digit":
        m = re.search(r"[0-9０-９]{1,2}", flat)
        if m:
            return m.start(), m.end(), None
        note = "数字が無いので先頭の1字を大きくした"
    elif how == "kanji":
        for i, ch in enumerate(flat):
            if "一" <= ch <= "鿿":
                return i, i + 1, None
        note = "漢字が無いので先頭の1字を大きくした"
    return 0, 1, note


def arrange_big_char(ctx, d, name):
    flat = ctx.flat
    a, b, note = _pick_big(flat, d["pick"])
    if note:
        ctx.notes.append(f"行{ctx.cut['index']}: big_char/{name}: {note}")
    big = flat[a:b]
    rest_txt = flat[:a] + flat[b:]
    lim = ctx.lim_w
    scale = d["scale"]
    gap = d["rest"]["gap"]
    rest_cap = d["rest"]["size_max"]
    # 大きい字：幅の scale 倍に、画面の高さの 6 割を超えない
    def big_w(s):
        return sum(ctx.adv(c, s) for c in big)
    def ink_box(s):
        """大きい字のインクの縦の範囲（行の上端から）。字の枠ではなくインクで並べる（添える字が重ならないように）"""
        f = ctx.font(s)
        bb = [f.getbbox(c) for c in big]
        return min(b_[1] for b_ in bb), max(b_[3] for b_ in bb)

    sb = _fit(int(lim * scale / max(len(big), 1) * 1.15), lambda s: big_w(s) <= lim * scale and (ink_box(s)[1] - ink_box(s)[0]) <= H * 0.55)
    ink_t, ink_b = ink_box(sb)
    big_h = ink_b - ink_t
    # 添える字：幅 lim に収まる最大（上限あり）。長ければ2段に割る
    rows = [rest_txt] if rest_txt else []
    ss = 0
    if rows:
        ss = _fit(rest_cap, lambda s: _row_width(ctx, rows[0], s) <= lim)
        if ss < ctx.min_px and len(rows[0]) > 1:
            half = (len(rows[0]) + 1) // 2
            rows = [rows[0][:half], rows[0][half:]]
            ss = _fit(rest_cap, lambda s: max(_row_width(ctx, r, s) for r in rows) <= lim)
        if ss < ctx.min_px:
            _too_small(ctx, f"big_char/{name}", ss)
    rest_h = len(rows) * ss * ctx.leading if rows else 0
    total = big_h + (gap + rest_h if rows else 0)
    top = min(max(H * ctx.ty - total / 2, ctx.vside), H - ctx.vside - total)
    bx = W / 2 - big_w(sb) / 2
    slots = []
    x = bx
    for k, ch in enumerate(big):
        slots.append({"ch": ch, "size": sb, "mode": "h", "x": x, "y": top - ink_t, "flat": a + k, "n": 1, "row": 0, "ci0": k,
                      "treat": d["cut"], "treat_px": d["cut_px"], "color": d["color"]})
        x += ctx.adv(ch, sb)
    if rows:
        ytop = top + big_h + gap
        tw = max(_row_width(ctx, r, ss) for r in rows)
        # 添える字の通し番号は、元の文での位置（大きい字を除いた並びを a の前後に割る）
        fi_before = 0
        sl2 = _h_block(ctx, rows, ss, W / 2 - tw / 2, ytop, tw, row0=1)
        # flat の番号を付け直す：大きい字の前の字は元の番号、後ろの字は b からの番号
        k = 0
        for sl in sl2:
            sl["flat"] = k if k < a else k + (b - a)
            k += 1
        slots += sl2
    return {"slots": slots, "layers": [], "angle": 0, "size": sb, "ink": d["ink"]}


def arrange_strew(ctx, d, name):
    units = [(ch, i) for i, ch in enumerate(ctx.flat)]
    n = len(units)
    seed = ctx.seed
    nrows = d["rows"] or max(1, round(math.sqrt(n / 1.8)))
    nrows = min(nrows, n)
    per = [n // nrows + (1 if r < n % nrows else 0) for r in range(nrows)]
    maxc = max(per)
    tp = d["tag_pad"] if d["tag"] is not None else 0.0
    hi = d["scale"][1]
    lim_w = ctx.lim_w
    lim_h = (H - 2 * ctx.vside) * 0.7

    def ok(s):
        cw = s * hi * (1 + 2 * tp) * 1.06
        ch_ = s * hi * (1 + 2 * tp) * 1.1
        return maxc * cw + 0.25 * cw <= lim_w and nrows * ch_ <= lim_h

    s = _fit(min(ctx.cap, d["size_max"]), ok)
    if s < ctx.min_px:
        _too_small(ctx, f"strew/{name}", s)
    cw = s * hi * (1 + 2 * tp) * 1.06
    chh = s * hi * (1 + 2 * tp) * 1.1
    total_h = nrows * chh
    cy0 = min(max(H * ctx.ty - total_h / 2, ctx.vside), H - ctx.vside - total_h)
    slots, k = [], 0
    fills = d["tag_fills"]
    for r in range(nrows):
        cnt = per[r]
        stagger = (0.25 if r % 2 else -0.25) * cw * (1 if maxc > cnt or nrows > 1 else 0)
        row_w = cnt * cw
        for c in range(cnt):
            ch, fi = units[k]
            u = lambda tag: (kinetic_points._crc("strew", seed, k, tag) % 10000) / 10000.0
            sz = max(int(round(s * (d["scale"][0] + (d["scale"][1] - d["scale"][0]) * u("s")))), 20)
            ccx = W / 2 - row_w / 2 + (c + 0.5) * cw + stagger * 0.5 + (u("x") - 0.5) * 2 * d["jitter"] * s
            ccy = cy0 + (r + 0.5) * chh + (u("y") - 0.5) * 2 * d["jitter"] * s
            ang = (u("a") - 0.5) * 2 * d["angle"]
            # 札（影の余白と傾きを含む）が余白を割らないように
            tm = panel_margin(d["tag"]) if d["tag"] is not None else 0
            rad_ = math.radians(abs(ang))
            half = (sz * (1 + 2 * tp) + 2 * tm) / 2 * (math.cos(rad_) + math.sin(rad_)) + 2
            ccx = min(max(ccx, ctx.side + half), W - ctx.side - half)
            ccy = min(max(ccy, ctx.vside + half), H - ctx.vside - half)
            asc, desc = ctx.metrics(sz)
            slot = {"ch": ch, "size": sz, "mode": "h", "x": ccx - ctx.adv(ch, sz) / 2, "y": ccy - (asc + desc) / 2, "flat": fi, "n": 1,
                    "row": r, "ci0": c, "angle": ang}
            if d["tag"] is not None:
                slot["tag"] = {"panel": d["tag"], "fill": fills[k % len(fills)], "pad": tp, "seed": seed + k}
            slots.append(slot)
            k += 1
    if d["tag"] is not None:
        # 札ごとに、本文色と背景色のうち読みやすいほうを字の色に使う（_Cut）。比は札の色ごとの良いほうの最小
        face = min((color(f, ctx.colors) for f in fills),
                   key=lambda c: max(contrast(ctx.colors["text"], c), contrast(ctx.colors["bg"], c)))
        r = max(contrast(ctx.colors["text"], face), contrast(ctx.colors["bg"], face))
        ctx.face, ctx.ratio = face, r
        if r < 4.5:
            ctx.notes.append(f"行{ctx.cut['index']}: strew/{name} の札と字の比が {r:.2f}（4.5 未満。要判定）")
    else:
        _ink_note(ctx, d, color("bg", ctx.colors), f"strew/{name}")
    return {"slots": slots, "layers": [], "angle": 0, "size": s, "ink": d["ink"]}


def _path_points(kind, n, s, d, seed):
    """字の中心の置き場 [(x, y, 向き（度。画面で反時計回りが正）)]。原点は並びの始まり。s は字の大きさ"""
    pts = []
    dx, dy, amp, per = d["dx"], d["dy"], d["amp"], d["period"]
    th_sp = 0.0
    for i in range(n):
        if kind == "stair":
            pts.append((i * dx * s, i * dy * s, 0.0))
        elif kind == "zigzag":
            pts.append((i * dx * s, (amp if i % 2 else -amp) * s * 0.5, 0.0))
        elif kind == "wave":
            y = amp * s * math.sin(2 * math.pi * i / per)
            slope = amp * s * math.cos(2 * math.pi * i / per) * 2 * math.pi / per / (dx * s)
            pts.append((i * dx * s, y, -math.degrees(math.atan(slope))))
        elif kind == "spiral":
            # 弧の長さが字の送り（dx × 大きさ）になるように角度を進める。1周ごとに外へ dy × 大きさ
            r = s * 1.5 + dy * s * th_sp / (2 * math.pi)
            pts.append((r * math.cos(th_sp - math.pi / 2), r * math.sin(th_sp - math.pi / 2), -math.degrees(th_sp) % 360))
            th_sp += dx * s / r
        elif kind == "circle":
            R = max(n * dx * s / (2 * math.pi), s * 1.3)
            th = 2 * math.pi * i / n - math.pi / 2
            pts.append((R * math.cos(th), R * math.sin(th), -math.degrees(th + math.pi / 2)))
        else:   # hang：吊り下がる高さが字ごとに違う
            u = (kinetic_points._crc("hang", seed, i) % 1000) / 1000.0
            pts.append((i * dx * s, (u * 2 - 1) * amp * s, 0.0))
    return pts


def arrange_path(ctx, d, name):
    units = [(ch, i) for i, ch in enumerate(ctx.flat)]
    n = len(units)
    kind = d["kind"]
    seed = ctx.seed
    lim_w = ctx.lim_w
    lim_h = (H - 2 * ctx.vside) * 0.85

    def extent(s):
        pts = _path_points(kind, n, s, d, seed)
        half = s * 0.62
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half

    def ok(s):
        x0, y0, x1, y1 = extent(s)
        return x1 - x0 <= lim_w and y1 - y0 <= lim_h

    s = _fit(min(ctx.cap, d["size_max"]), ok)
    if s < ctx.min_px:
        _too_small(ctx, f"path/{name}", s)
    pts = _path_points(kind, n, s, d, seed)
    x0, y0, x1, y1 = extent(s)
    ox = W / 2 - (x0 + x1) / 2
    oy = min(max(H * ctx.ty - (y0 + y1) / 2, ctx.vside - y0), H - ctx.vside - y1)
    slots = []
    for (ch, fi), (px, py, ang) in zip(units, pts):
        asc, desc = ctx.metrics(s)
        ccx, ccy = ox + px, oy + py
        slots.append({"ch": ch, "size": s, "mode": "h", "x": ccx - ctx.adv(ch, s) / 2, "y": ccy - (asc + desc) / 2, "flat": fi, "n": 1,
                      "row": 0, "ci0": fi, "angle": ang if d["follow"] else 0.0})
    layers = []
    if d.get("rail"):
        colors = ctx.colors
        rail = d["rail"]
        ry = oy + y0 + s * 0.2
        rc = _alpha(color(rail.get("color", "text"), colors))
        rpx = int(rail.get("px", 2))
        lx0, lx1 = ox + x0, ox + x1

        def build(lx0=lx0, lx1=lx1, ry=ry, ys=[oy + p[1] for p in pts], xs=[ox + p[0] for p in pts]):
            m = 8
            img = Image.new("RGBA", (int(lx1 - lx0) + 2 * m, int(max(ys) - ry) + 2 * m + int(s)), (0, 0, 0, 0))
            dd = ImageDraw.Draw(img)
            dd.rectangle([m, m, m + int(lx1 - lx0), m + rpx - 1], fill=rc)
            for xx, yy in zip(xs, ys):
                dd.line([(m + xx - lx0, m), (m + xx - lx0, m + yy - ry - s * 0.45)], fill=rc, width=max(rpx - 1, 1))
            return img, m

        layers.append(_layer(f"rail:{seed}:{name}:{n}:{int(s)}", build, lx0, ry, lx1, oy + max(p[1] for p in pts) + s * 0.6, "under"))
    ctx.notes += []
    return {"slots": slots, "layers": layers, "angle": 0, "size": s, "ink": d["ink"]}


def arrange_page(ctx, d, name):
    colors = ctx.colors
    seed = ctx.seed
    rows = ctx.rows
    fw = min(d["frame_w"], ctx.lim_w)
    ruler = d.get("ruler")
    ruler_w = ruler.get("w", 60) if ruler else 0
    text_w = fw - ruler_w
    head, lead = rows[0], rows[1:]
    hs_cap = int(ctx.cap * d["head_scale"])

    def ok(s):
        if _row_width(ctx, head, s) > text_w:
            return False
        ls = max(int(s * d["lead_scale"]), 1)
        return all(_row_width(ctx, r, ls) <= text_w for r in lead)

    hs = _fit(hs_cap, ok)
    ls = max(int(round(hs * d["lead_scale"])), ctx.min_px if lead else 1)
    if lead and any(_row_width(ctx, r, ls) > text_w for r in lead):
        ls = _fit(ls, lambda s: all(_row_width(ctx, r, s) <= text_w for r in lead))
    if hs < ctx.min_px:
        _too_small(ctx, f"page/{name}", hs)
    if lead and ls < ctx.min_px:
        _too_small(ctx, f"page/{name}（リード）", ls)
    gap = d["gap_em"] * hs
    head_h = hs * ctx.leading
    lead_h = ls * ctx.leading * len(lead)
    rule_pad = hs * 0.25
    body_h = head_h + (gap + lead_h if lead else 0)
    total = body_h + 2 * rule_pad
    top = min(max(H * ctx.ty - total / 2, ctx.vside), H - ctx.vside - total)
    left = W / 2 - fw / 2
    tx = left + ruler_w
    slots = []
    align = d["align"]
    slots += _h_block(ctx, [head], hs, tx, top + rule_pad, text_w, align=align, flat0=0, row0=0)
    fi = len(head)
    ly = top + rule_pad + head_h + gap
    for k, r in enumerate(lead):
        slots += _h_block(ctx, [r], ls, tx, ly + k * ls * ctx.leading, text_w, align=align, flat0=fi, row0=1 + k)
        fi += len(r)
    layers = []
    rules = d["rules"]
    folio = d["folio"]
    idx = ctx.cut["index"]
    font_fn = ctx.font
    y_between = top + rule_pad + head_h + gap / 2
    rows_y = [top + rule_pad + head_h + gap + (k + 1) * ls * ctx.leading - (ls * ctx.leading - ls) * 0.3 for k in range(len(lead))]
    h_total = total + (hs * d["folio"]["scale"] * 1.6 if folio else 0)

    def build(left=left, top=top, fw=fw, total=total, rules=rules, folio=folio, ruler=ruler, y_between=y_between, rows_y=rows_y, h_total=h_total,
              hs=hs, ls=ls, idx=idx):
        m = 8
        img = Image.new("RGBA", (int(fw) + 2 * m, int(h_total) + 2 * m), (0, 0, 0, 0))
        dd = ImageDraw.Draw(img)
        for r in rules:
            col = _alpha(color(r.get("color", "text"), colors))
            px = int(r.get("px", 2))
            ins = int(r.get("inset", 0))
            at = r["at"]
            ys = []
            if at == "top":
                ys = [0]
            elif at == "between" and lead:
                ys = [y_between - top]
            elif at == "bottom":
                ys = [total - px]
            elif at == "each_row":
                ys = [yy - top for yy in rows_y]
            for y in ys:
                dd.rectangle([m + ins, m + y, m + fw - ins - 1, m + y + px - 1], fill=col)
                if r.get("gap") and r.get("px2"):
                    y2 = y + px + int(r["gap"])
                    dd.rectangle([m + ins, m + y2, m + fw - ins - 1, m + y2 + int(r["px2"]) - 1], fill=col)
        if ruler:
            pc = _alpha(color(ruler.get("color", "text"), colors))
            pitch = int(ruler.get("pitch", 24))
            major = int(ruler.get("major", 5))
            px = int(ruler.get("px", 2))
            n_t = int(total // pitch)
            f = font_fn(max(int(pitch * 0.8), 14))
            for i in range(n_t + 1):
                y = m + i * pitch
                ln = (ruler["w"] * 0.5) if i % major == 0 else ruler["w"] * 0.25
                dd.rectangle([m, y, m + ln, y + px - 1], fill=pc)
                if i % major == 0:
                    dd.text((m + ln + 6, y - 2), str(i // major), font=f, fill=pc)
        if folio:
            fs = max(int(hs * folio["scale"]), 14)
            f = font_fn(fs)
            txt = f"{idx:02d}"
            tw = dd.textlength(txt, font=f)
            fx = {"bottom_right": fw - tw, "bottom_left": 0, "top_right": fw - tw}[folio.get("at", "bottom_right")]
            fy = total + fs * 0.3 if folio.get("at", "bottom_right") != "top_right" else -fs * 1.2
            dd.text((m + fx, m + fy), txt, font=f, fill=_alpha(color(folio.get("color", "text"), colors)))
        return img, m

    layers.append(_layer(f"page:{seed}:{name}:{int(fw)}x{int(h_total)}", build, left, top, left + fw, top + h_total, "under"))
    _ink_note(ctx, d, color("bg", colors), f"page/{name}")
    return {"slots": slots, "layers": layers, "angle": 0, "size": hs, "ink": d["ink"]}


_ARRANGE = {"plate": arrange_plate, "cell": arrange_cell, "zone": arrange_zone, "big_char": arrange_big_char,
            "strew": arrange_strew, "path": arrange_path, "page": arrange_page}


def arrange(principle, design_name, ctx):
    """構図の原理を、意匠の指定で組む。戻り値 {"slots", "layers", "angle", "size", "ink"}（ctx.notes に注が溜まる）"""
    d = load_design(principle, design_name)
    res = _ARRANGE[principle](ctx, d, design_name)
    res["face"], res["ratio"] = ctx.face, ctx.ratio
    return res


if __name__ == "__main__":
    import sys
    probs = catalog_problems()
    print("意匠：" + "、".join(f"{p} {len(design_names(p))}" for p in PRINCIPLES))
    for p in probs:
        print("食い違い：" + p)
    print("一致" if not probs else f"{len(probs)} 件の食い違い")
    sys.exit(1 if probs else 0)
