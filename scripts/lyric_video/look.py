#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
look.py
曲ごとの「見た目」（テーマ）と「演出」（direction）を読み込む。

  テーマ      scripts/lyric_video/looks/<名前>.json （Git に入る。曲を特定しない書体・配色の組だけ）
  演出        _work/<音源ハッシュ>/direction.json   （Git に入らない。行番号で書く。歌詞の本文は持たない）

コードは声の名前（「外」「二人」など）を持たない。声は任意の文字列で、テーマ／演出の側で付ける。

テーマの形（足りない項目は止める。黙って既定値に戻さない）:
  {
    "look": "<名前>",
    "fonts": {"<役>": {"family": "...", "style": "...", "index": 0,
                        "fallback_path": "任意", "tracking": 0.0, "leading": 1.2,
                        "min_px": 72, "max_px": 150, "thicken": {...}, "layer_outline": {...}}},
    "palettes": {"<名前>": {"bg": "#RRGGBB", "text": "#RRGGBB", ...}},   # 名前 "image" は使えない
    "voices": {"<声>": {"role": "<役>", "tail": 0.3}},                     # 任意
    "texture": {...},                                                       # 任意
    "points_color": "text"|"sub"|"accent"                                   # 任意。点の層の色（全部の配色にそのキーが要る。既定 text）
  }
  役の中身: tracking（字間 em）・leading（行送り ×サイズ）・min_px／max_px（下限を割ったら改行を増やす）・
            thicken {below_px, px}（以下の大きさで同色の縁で太らせる）・layer_outline {px}（層が重なるときだけ背景色の縁）
  palettes: bg・text（必須）、stroke・sub・accent（任意）。名前は自由（"image" は使えない）
  voices.<声>: role・palette・tail。default_role／default_palette: direction 無し（--look だけ）のときの既定
  layout.text_width: 文字を収める横幅 px（左右の余白 92px なら 896）。texture: paper（plain / none）・bg_image（false のみ。単色背景）・
    copy（コピーした紙の静止した質感。項目の配列 [{"where": "light" | ["<配色>", ...], "tone": "darken" | "lighten",
    "fog": 数, "toner": 数, "specks": [細かい点の数, 点の数], "seed": [かぶりの種, 粉の種]}]。全部の鍵が必要。
    where "light"＝その時刻の地の色の平均が 128 以上のとき（補間の途中も乗る）／配色の名前＝その配色の地の色と一致したとき）

演出（direction.json）の形:
  {
    "look": "<テーマ名>",            # 任意
    "n_lines": 40,                   # 必須。alignment の行数と違ったら止める
    "voices": {"<声>": {"tail": 0.3}},   # 任意。テーマの voices を上書き
    "lines": {"1": {...}, "5-8": {...}}  # 行番号（1始まり）または範囲。同じ行に複数当たれば後勝ち
  }
  行の項目: voice / tail（秒）/ end（絶対時刻で固定）/ exit（swap・fade・fade:<秒>・fall 等）/ entrance / layout（center・left・right・vertical・diagonal・arc、または構図の原理 plate・cell・zone・big_char・strew・path・page。原理を書いた行は同じ名前の項目に意匠名：{"layout": "plate", "plate": "tanzaku"}。意匠は layouts/<原理>/<意匠>.json）/ treat（字の加工。名前「原理/意匠」の配列で最大2つ：edge 縁・shadow 影・fill 面の塗り・mark 線と面・warp 字ごとの変形。字を指す意匠だけ {"name": "mark/circle", "at": 3}（1始まり。"key" は鍵の字）。意匠は treats/<原理>/<意匠>.json。テーマ付きの曲だけ）/ hold / decor /
            role（書体の役）/ palette（配色の名前）/ accent（none・key_word・fill・outline・glow・rows）/ accent_rows（rows のとき差し色にする段）/ row_roles（段ごとの書体の役。縦組みの行と layout: center の横組みの行）/ row_words（英語の行の段ごとの語の数。合計は行の語の数。break_after・row_lengths と一緒に書けない）/ text_left・text_top（layout: center の横組みの行だけ。全段の行の頭の x（px）・1段目の上端の y（px）。段は下へ増える）/ turn・turn_head（turn: "right" だけ。横組みの行を時計回りに90度倒す＝上から下へ読み、段0 がいちばん右の列。turn_head＝全段の頭（字の送りの原点）の y（px）。x は画面の中央。両方そろえて書く。layout: center・入り cut の行だけ）/ row_reveal（{"<段番号>": "word" または 絶対時刻の秒}。その段の字をその時刻まで描かない。入り cut の行だけ）/ row_lengths（横組みの行だけ。段の字数＝全角スペースを除いた字数。全角スペースは段の中なら 0.5字の空き・切れ目なら無し。半角スペースなど・欧文の行には書けない）/ clear_cap（読み字の周りの点の被覆の上限 0.05〜0.25。既定 0.25）/ align_to_prev（true だけ。この行の先頭字の中心 x を前の行の先頭字の x にそろえる。両方が横組み・1段・center・傾いていない・同じ大きさのときだけ。そろうのは静止位置だけ：入りの動き・slam の寄りの瞬間・前の行が動く場合は対象外）/ max_px / tracking（役の値の行ごとの上書き）
  key_word: {"from_line": N, "rule": "first_bracket"}   N 行目の最初の「」の中の語を実行時に取り出す（歌詞は書かない）
  bg_transitions: [{"from": 配色, "to": 配色, "start"|"after_line", "seconds"|"until_line"}]   背景色を時間で線形に補間する

段3の項目（曲を特定しない形だけ。値は direction に書く）:
  行: impact（impacts の名前。entrance: slam の行）／ land（first_word|start。着地を最初の単語の開始に合わせる）／
      karaoke_land（真偽）／ counter（hide|resume|off、または {count, state, rate, enter, break}）／ solo（真偽）／
      break_after {"<段番号>": <字の位置>}（その字の後で切る。段は 0 始まり）／ min_px（その行だけの下限）
  最上位: latin_row_chars（12〜40 の整数。英語の行の1段の字数の上限。書かなければ 18／グロウルは 16）／
          impacts {名前: {overshoot, land_frames, undershoot, glyph_shake_px, zoom, screen_shake_px}}（全キー必須）
          slam_voice "<声>" または ["<声>", ...]（slam を使える声。slam の行があるとき必須）
          karaoke {unlit_opacity, light_frames, keyword_unlit, min_match, min_cover}
          counter {appear: [...]} ／ interludes [...]
  テーマ: palettes.<名前>.unlit_opacity（任意）／ parts.glow {dilate_px, blur_ratio, max_alpha} ／
          parts.counter {role, px, border_px, dim, ...}
"""

import hashlib
import json
import math
import re
import shutil
import subprocess
from collections import namedtuple
from datetime import datetime
from pathlib import Path

LOOKS_DIR = Path(__file__).resolve().parent / "looks"
DIRECTION_NAME = "direction.json"

# 書体の参照（パスと TTC の番号の組）。既存経路の文字列パスとは別の型にして、既存のキャッシュキーを変えない
FontRef = namedtuple("FontRef", ["path", "index"])

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class LookError(RuntimeError):
    """テーマ・演出の不備。黙って既定値に戻さず、止める"""


# ---------------------------------------------------------------------------
# テーマ

def _theme_path(name_or_path):
    p = Path(str(name_or_path))
    if p.suffix == ".json" or p.parent != Path("."):
        return p
    return LOOKS_DIR / f"{name_or_path}.json"


def _hex_rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def _num(v):
    return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)


def _int(v):
    return not isinstance(v, bool) and isinstance(v, int)


COPY_KEYS = {"where", "tone", "fog", "toner", "specks", "seed"}


def _validate_texture_copy(theme, val, where):
    """texture.copy：コピーした紙の静止した質感。項目の配列。全部書く（黙って既定値に戻さない）。"""
    if not isinstance(val, list) or not val:
        raise LookError(f"{where}: texture.copy は項目の配列で書いてください（空・\"none\" は書かない。使わないなら鍵ごと消す）")
    pals = theme["palettes"]

    def lum(name):
        c = _hex_rgb(pals[name]["bg"])
        return sum(c) / 3
    seen = {}      # 地の色 -> 項目の番号
    light_at = None
    named_light = {}
    for i, it in enumerate(val):
        tag = f"{where}: texture.copy[{i}]"
        if not isinstance(it, dict):
            raise LookError(f"{tag} がオブジェクトではありません")
        miss = COPY_KEYS - set(it)
        extra = set(it) - COPY_KEYS
        if miss:
            raise LookError(f"{tag} に {', '.join(sorted(miss))} がありません（全部書いてください）")
        if extra:
            raise LookError(f"{tag} に未知の鍵 {', '.join(sorted(extra))} があります")
        if it["tone"] not in ("darken", "lighten"):
            raise LookError(f"{tag}.tone は darken か lighten で書いてください")
        w = it["where"]
        if w == "light":
            if it["tone"] != "darken":
                raise LookError(f"{tag}: where が light のとき tone は darken だけです（明るい地用）")
            if light_at is not None:
                raise LookError(f"{tag}: where light が重複しています（texture.copy[{light_at}] と）")
            light_at = i
        elif isinstance(w, list) and w and all(isinstance(n, str) for n in w):
            for n in w:
                if n not in pals:
                    raise LookError(f"{tag}.where の配色 '{n}' が palettes にありません")
                c = tuple(_hex_rgb(pals[n]["bg"]))
                if c in seen:
                    raise LookError(f"{tag}: 配色 '{n}' の地の色が texture.copy[{seen[c]}] と重なります（1つの地に質感は1項目だけ）")
                seen[c] = i
                if lum(n) >= 128:
                    named_light[n] = i
        else:
            raise LookError(f"{tag}.where は \"light\" か、配色の名前の空でない配列で書いてください")
        if not (_num(it["fog"]) and 0 < it["fog"] <= 20):
            raise LookError(f"{tag}.fog は 0 より大きく 20 以下の数値で書いてください")
        if not (_num(it["toner"]) and 0 < it["toner"] <= 255):
            raise LookError(f"{tag}.toner は 0 より大きく 255 以下の数値で書いてください")
        sp = it["specks"]
        if not (isinstance(sp, list) and len(sp) == 2 and all(_int(x) and 0 <= x <= 5000 for x in sp)):
            raise LookError(f"{tag}.specks は [細かい点の数, 点の数]（0〜5000 の整数2つ）で書いてください")
        sd = it["seed"]
        if not (isinstance(sd, list) and len(sd) == 2 and all(_int(x) and x >= 0 for x in sd)):
            raise LookError(f"{tag}.seed は [かぶりの種, 粉の種]（0 以上の整数2つ）で書いてください")
    if light_at is not None and named_light:
        n = next(iter(named_light))
        raise LookError(f"{where}: texture.copy[{named_light[n]}] が名指しした配色 '{n}' は地の平均が 128 以上で、"
                        f"texture.copy[{light_at}] の light と重なります")


def validate_theme(theme, where="テーマ"):
    if not isinstance(theme, dict):
        raise LookError(f"{where}: JSON のオブジェクトではありません")
    for key in ("fonts", "palettes"):
        if not isinstance(theme.get(key), dict) or not theme[key]:
            raise LookError(f"{where}: '{key}' がありません")
    for role, spec in theme["fonts"].items():
        if not isinstance(spec, dict):
            raise LookError(f"{where}: fonts.{role} がオブジェクトではありません")
        for key in ("family", "style", "index"):
            if key not in spec:
                raise LookError(f"{where}: fonts.{role}.{key} がありません")
        if not isinstance(spec["index"], int):
            raise LookError(f"{where}: fonts.{role}.index は整数で書いてください")
    for name, pal in theme["palettes"].items():
        if name == "image":
            raise LookError(f"{where}: 配色の名前に 'image' は使えません（背景画像の指定と衝突します）")
        if not isinstance(pal, dict):
            raise LookError(f"{where}: palettes.{name} がオブジェクトではありません")
        for key in ("bg", "text"):
            if key not in pal:
                raise LookError(f"{where}: palettes.{name}.{key} がありません")
        for key, val in pal.items():
            if key == "unlit_opacity":
                if isinstance(val, bool) or not isinstance(val, (int, float)) or not 0 < val <= 1:
                    raise LookError(f"{where}: palettes.{name}.unlit_opacity は 0 より大きく 1 以下の数値で書いてください")
                continue
            if not (isinstance(val, str) and _HEX.match(val)):
                raise LookError(f"{where}: palettes.{name}.{key} が #RRGGBB ではありません")
    for role, spec in theme["fonts"].items():
        for key in ("tracking", "leading", "min_px", "max_px"):
            if key in spec and (isinstance(spec[key], bool) or not isinstance(spec[key], (int, float))):
                raise LookError(f"{where}: fonts.{role}.{key} は数値で書いてください")
        for key in ("thicken", "layer_outline"):
            sub = spec.get(key)
            if sub is not None and (not isinstance(sub, dict) or not isinstance(sub.get("px"), int)
                                    or (key == "thicken" and not isinstance(sub.get("below_px"), (int, float)))):
                raise LookError(f"{where}: fonts.{role}.{key} は {{px: 整数{', below_px: 数値' if key == 'thicken' else ''}}} で書いてください")
        if "min_px" in spec and "max_px" in spec and spec["min_px"] > spec["max_px"]:
            raise LookError(f"{where}: fonts.{role} の min_px が max_px より大きいです")
    for voice, spec in (theme.get("voices") or {}).items():
        role = (spec or {}).get("role")
        if role is not None and role not in theme["fonts"]:
            raise LookError(f"{where}: voices.{voice}.role '{role}' が fonts にありません")
        pal = (spec or {}).get("palette")
        if pal is not None and pal not in theme["palettes"]:
            raise LookError(f"{where}: voices.{voice}.palette '{pal}' が palettes にありません")
    if theme.get("default_role") is not None and theme["default_role"] not in theme["fonts"]:
        raise LookError(f"{where}: default_role '{theme['default_role']}' が fonts にありません")
    if theme.get("default_palette") is not None and theme["default_palette"] not in theme["palettes"]:
        raise LookError(f"{where}: default_palette '{theme['default_palette']}' が palettes にありません")
    if "points_color" in theme:
        pc = theme["points_color"]
        if not isinstance(pc, str) or pc not in ("text", "sub", "accent"):
            raise LookError(f"{where}: points_color '{pc}' は text・sub・accent のどれかで書いてください")
        miss = [n for n, pal in theme["palettes"].items() if pc not in pal]
        if miss:
            raise LookError(f"{where}: points_color '{pc}' の色が、配色 {', '.join(miss)} にありません（全部の配色に必要）")
    tex = theme.get("texture") or {}
    for key, val in tex.items():
        if key == "paper" and val in ("plain", "none"):
            continue
        if key == "bg_image" and val is False:
            continue
        if key == "copy":
            _validate_texture_copy(theme, val, where)
            continue
        # 版ズレ・粒子とひっかき傷・長い影・模様・背景画像は、この版のテーマでは使えない（黙って無視しない）
        if val in (False, None, [], "none", "off"):
            continue
        raise LookError(f"{where}: texture.{key}={val!r} は未対応です（paper: plain|none、bg_image: false、copy のみ）")
    parts = theme.get("parts") or {}
    if not isinstance(parts, dict) or not set(parts) <= {"glow", "counter"}:
        raise LookError(f"{where}: parts は glow・counter だけ書けます")
    glow = parts.get("glow")
    if glow is not None:
        if not isinstance(glow, dict) or set(glow) != {"dilate_px", "blur_ratio", "max_alpha"}:
            raise LookError(f"{where}: parts.glow は dilate_px・blur_ratio・max_alpha の全部を書いてください")
        if (isinstance(glow["dilate_px"], bool) or not isinstance(glow["dilate_px"], int) or glow["dilate_px"] < 0
                or not isinstance(glow["blur_ratio"], (int, float)) or glow["blur_ratio"] <= 0
                or not isinstance(glow["max_alpha"], (int, float)) or not 0 < glow["max_alpha"] <= 1):
            raise LookError(f"{where}: parts.glow の値が不正です（dilate_px 整数、blur_ratio 正の数、max_alpha 0〜1）")
    counter = parts.get("counter")
    if counter is not None:
        if not isinstance(counter, dict) or counter.get("role") not in theme["fonts"]:
            raise LookError(f"{where}: parts.counter.role が fonts にありません")
        for key in ("px", "border_px", "dim"):
            if key not in counter or isinstance(counter[key], bool) or not isinstance(counter[key], (int, float)):
                raise LookError(f"{where}: parts.counter.{key} は数値で書いてください")
        if not 0 < counter["dim"] <= 1:
            raise LookError(f"{where}: parts.counter.dim は 0 より大きく 1 以下で書いてください")
        extra = set(counter) - {"role", "px", "border_px", "dim", "palette", "slots", "radius", "pad_x", "pad_y", "avoid_px", "min_y"}
        if extra:
            raise LookError(f"{where}: parts.counter に未知の項目 {', '.join(sorted(extra))} があります")
        if "palette" in counter and counter["palette"] not in theme["palettes"]:
            raise LookError(f"{where}: parts.counter.palette '{counter['palette']}' が palettes にありません")
        for key in ("radius", "pad_x", "pad_y", "avoid_px", "min_y"):
            if key in counter and (isinstance(counter[key], bool) or not isinstance(counter[key], (int, float)) or counter[key] < 0):
                raise LookError(f"{where}: parts.counter.{key} は 0 以上の数値で書いてください")
        slots = counter.get("slots")
        if slots is not None:
            if not isinstance(slots, list) or not slots:
                raise LookError(f"{where}: parts.counter.slots は配列で書いてください")
            for sl in slots:
                if (not isinstance(sl, dict) or set(sl) != {"corner", "x", "y"} or sl["corner"] not in ("tl", "tr")
                        or any(isinstance(sl[k], bool) or not isinstance(sl[k], (int, float)) for k in ("x", "y"))):
                    raise LookError(f"{where}: parts.counter.slots の要素は {{corner: tl|tr, x: 余白, y: 上からの位置}} で書いてください"
                                    f"（上側の左右の隅だけ。下側はショートの操作列に隠れる）")
    width = (theme.get("layout") or {}).get("text_width")
    if width is not None and (isinstance(width, bool) or not isinstance(width, (int, float)) or not 300 <= width <= 1080):
        raise LookError(f"{where}: layout.text_width は 300〜1080 の数値で書いてください")
    return theme


def load_theme(name_or_path):
    path = _theme_path(name_or_path)
    if not path.exists():
        raise LookError(f"テーマが見つかりません: {path}")
    theme = json.loads(path.read_text(encoding="utf-8"))
    return validate_theme(theme, where=f"テーマ {path.name}")


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def theme_digest(theme):
    return _digest(theme)


# ---------------------------------------------------------------------------
# 書体の解決

def _fc_match(family, style):
    """fontconfig に問い合わせる。(ファイル, 番号, 見つかった family 一覧, style 一覧) か、無ければ None"""
    exe = shutil.which("fc-match") or ("/opt/homebrew/bin/fc-match" if Path("/opt/homebrew/bin/fc-match").exists() else None)
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "-f", "%{file}\n%{index}\n%{family}\n%{style}", f"{family}:style={style}"],
            capture_output=True, text=True, timeout=20,
        ).stdout.split("\n")
    except (OSError, subprocess.SubprocessError):
        return None
    if len(out) < 4 or not out[0]:
        return None
    try:
        index = int(out[1]) & 0xFFFF   # 上位ビットは可変書体の指定。TTC の番号は下位16bit
    except ValueError:
        return None
    return out[0], index, [s.strip().lower() for s in out[2].split(",")], [s.strip().lower() for s in out[3].split(",")]


def resolve_font(spec):
    """役の指定（family・style・index・fallback_path）から FontRef を返す。
    fontconfig は「無い書体」にも別の書体を返すので、返った family が指定と違えば見つからなかったものとして扱う。
    fontconfig で見つからなければ fallback_path。どちらも無ければ止める（ヒラギノに黙って戻さない）。"""
    family, style = spec["family"], spec["style"]
    got = _fc_match(family, style)
    if got:
        path, fc_index, families, styles = got
        if family.lower() in families and style.lower() in styles and Path(path).exists():
            if fc_index != spec["index"]:
                print(f"      [警告] 書体 {family} {style}: fontconfig の番号は {fc_index}、指定は {spec['index']}。指定を優先します")
            return FontRef(path, spec["index"])
    fb = spec.get("fallback_path")
    if fb and Path(fb).exists():
        print(f"      [警告] 書体 {family} {style} を fontconfig で解決できず、fallback_path を使います")
        return FontRef(fb, spec["index"])
    raise LookError(f"書体 {family} {style} が見つかりません（fontconfig にも fallback_path にもありません）。"
                    f"ヒラギノには戻しません")


def resolve_theme_fonts(theme):
    """テーマの全役を解決する。{役: {family, style, path, index}}"""
    out = {}
    for role, spec in theme["fonts"].items():
        ref = resolve_font(spec)
        out[role] = {"family": spec["family"], "style": spec["style"], "path": ref.path, "index": ref.index}
    return out


# ---------------------------------------------------------------------------
# 曲の演出

def direction_path(cache_dir):
    return Path(cache_dir) / DIRECTION_NAME


# direction の行の項目（許可リスト）。別名は読み込み時に正式名へ直す（動き §2 R2 は余韻を tail_sec と書く）。
import kinetic_parts as _parts   # noqa: E402（名前の表。定数だけで、他のモジュールを読み込まない）

# 名前を持つ仕掛け（reveal・step・rule_in・soak・align_to_prev・keep_rows）は登録表の item 群から引く。残りは値や指定の項目
LINE_ITEM_KEYS = {"voice", "tail", "end", "exit", "entrance", "layout", "hold", "decor", "camera", "bgfx", "scene",
                  "role", "palette", "accent", "max_px", "tracking",
                  "impact", "land", "karaoke_land", "counter", "solo", "break_after", "min_px", "max_col_chars", "ink", "text_y",
                  "carry", "accent_rows", "row_roles", "row_lengths", "clear_cap", "karaoke_cap", "hidden", "bouten", "karaoke_at",
                  "col_lengths", "hold_amp", "hold_hz", "trans", "trans_sec", "trans_seed", "treat",
                  "row_words", "text_left", "text_top", "row_reveal", "turn", "turn_head", "hold_beat"} | set(_parts.names("item")) | set(_parts.PRINCIPLES)   # 構図の原理の意匠名（<原理>: <意匠>。layout: <原理> の行だけ）／treat：字の加工の意匠の名前の配列（原理/意匠。1カット2つまで。kinetic_treat）／trans・trans_sec・trans_seed：その行の頭の境目に掛ける場面のつなぎの名前（登録表の trans 群）と長さ（秒。省略可）と、向き・本数などの引き直し（整数。省略は 0）／soak：歌っている行の染み込み／hold_amp・hold_hz：hold: breathe の振幅と周期。col_lengths：縦組みの列の字数を直接指定（単一の句が12字を超える行は、組み立て前の段が自動の折りで決まるため break_after では指定できない）
# text_left・text_top と一緒に書ける旧来の入り：字の大きさ・傾き・並び（spread は終わりに字間が開いたまま）を動かさないもの。旧来の入りは終わりの姿が組んだ位置と同じだと
# 確かめたものだけ。W6 の入り（登録表の enter の意匠の名前）は別の道：書けるが、入りの最後のコマで各段の頭が戻っているかを書き出しのときに全行で確かめる（kinetic.py _check_head_settle。±1px）
TEXT_POS_ENTRANCES_OK = ("cut", "karaoke", "slide_l", "slide_r", "dash", "mask", "fall", "float", "shake", "neon", "erase")


def _is_w6_enter(name):
    """W6 の入り（登録表の enter の意匠の名前）か。旧来の入り（cut・karaoke・spread など）は False"""
    import kinetic_motion as km_   # 遅延 import（hold の検査と同じ）
    return km_.is_motion("enter", name)
ACCENT_MODES = ("none", "key_word", "fill", "outline", "glow", "rows")   # rows：accent_rows の段だけ差し色（T35 L1）
ITEM_ALIASES = {"tail_sec": "tail"}
VOICE_ITEM_KEYS = {"role", "tail", "palette"}
DIRECTION_TOP_KEYS = {"n_lines", "voices", "lines", "look", "key_word", "bg_transitions",
                      "impacts", "slam_voice", "karaoke", "counter", "interludes", "vertical", "points", "safe_area", "latin_row_chars", "hold_grid", "blank_marks", "light_bands"} | set(_parts.names("layer"))   # stack・page・halftone・backdrops は登録表の layer 群
CARRY_DIRS = ("down", "up")          # carry（行全体を一定の速さで動かす保持）の向き
CARRY_KEYS = {"px_s", "dir"}
STACK_KEYS = {"lines", "dim", "clear_at_line"}   # stack（前の列を残して薄くする）
STACK_OPTIONAL_KEYS = {"right", "gap"}           # right：最初の行の右端の x（px。指定すると列を右端そろえで左へ並べる）、gap：行と行の間（px。right のときだけ）
STACK_END = "end"                                # clear_at_line の値：曲の終わりまで残す（最後の字幕に出す行を含む stack だけ）
PAGE_TOP_KEYS = {"right", "gap", "groups", "copy_clear_cap"} | {n for n in _parts.names("page") if _parts.info("page", n)["where"] == "page"}       # page（送り。次の行の開始で、前の行を右へ1行分送る）
PAGE_GROUP_KEYS = {"lines", "keep", "dims"}      # 必須
PAGE_GROUP_OPTIONAL_KEYS = {"fade", "shift_sec", "out", "readable", "enter_overlap"} | {n for n in _parts.names("page") if not _parts.info("page", n)["where"]}
PAGE_UP_GROUP_KEYS = {"sent_px", "gap_ratio", "sung_end", "tail"}     # axis: "up"（横組みの行を上へ送って残す）の group で必須
PAGE_UP_OPTIONAL_KEYS = {"sent_accent", "enter_overlap"}                                # 任意。sent_accent（既定 true）：false なら送った行を差し色なし（全部の字を本文の色）で組む。enter_overlap：入りの間の写しとの重なりを止めずに数える歌っている行の番号の配列
PAGE_X_ONLY_KEYS = {"right", "gap", "back", "fade", "clear", "pull", "enter", "focus", "trace", "soak", "out"}   # axis: "x"（縦組みの右送り）だけの項目。"up" では書けない
PAGE_AXES = ("x", "up")
PULL_KEYS = {"at_line", "back", "sec"}            # 引き戻し（T40 S3）：at_line を歌い始めて送られた前の行が、送りきってから gap の back 割だけ左へ戻る
SOAK_KEYS = {"from", "sec", "r_max", "opacity"}   # 染み込み（歌っている行の項目 soak）。from＝行の開始からの秒。page の group の soak は from が "stop"（薄れが止まった時刻から）
BACK_KEYS = {"from_group", "at_line", "blur", "opacity"}              # 裏写り（C2。T39 回3）：必須
BACK_OPTIONAL_KEYS = {"until_line", "sec"}                          # until_line：その行の開始から sec 秒で 0 へ。sec：立ち上がり・消えの秒（既定 2.25）
BACK_BLUR_MAX = 12.0                                                # 裏写りのぼけの半径の上限（px）
BACK_OPACITY_MAX = 0.3                                              # 裏写りの不透明度の上限（歌っている行の外は、この値までしか許さない）
SOAK_R_MAX = 30.0                                  # 暈の最終の半径の上限（px）
SOAK_OPACITY_MAX = 0.3                             # 暈の最終の不透明度の上限
HOLD_AMP_MAX = 0.1                                 # breathe の振幅の上限（±の割合）
HOLD_GRID_PERIOD_RANGE = (0.2, 2.0)                # hold_grid.period（秒。保持の拍の格子の周期）
HOLD_BEAT_VALUES = ("1", "P0", "P1")                # hold_beat：毎拍／2拍に1回（t0 の側＝偶数番／反対の側＝奇数番）
HOLD_HZ_RANGE = (0.05, 3.0)                        # breathe の周期の指定（Hz）
PAGE_CLEAR_FROM = ("start", "sung_end")         # clear を行番号の基準で書くときの起点：その行の開始／歌い終わり
PAGE_OUT_MODES = ("fade", "slide")               # keep を越えた行の消え方：fade＝右へ1行分送られながら 0 へ／slide＝薄れずに画面の外へ出きるまで
PAGE_ENTER_MAX_SEC = 0.3                         # 歌っている行の入り（delay＋sec）の上限（設計書 §5-1：入りは 0.3 秒以内）
VERTICAL_KEYS = {"height", "top", "kana_shift"}   # kana_shift: 小書きの仮名を右上へ寄せる量（字の大きさの割合。既定 0＝寄せない）
import kinetic_vertical as _kv   # noqa: E402（定数だけ。kinetic_vertical は look を遅延 import するので循環しない）

VERTICAL_ENTRANCES = _kv.ENTRANCES   # 縦組みの行で使える入り（字ごとに動くもの。描画側 _Cut も同じ定数を見る）
LIGHT_BAD_ENTRANCES = ("neon",)                 # 明るい地で合わない部品（光が見えない）
LIGHT_BAD_DECOR = ("tape",)                     # 字が暗い色で固定
LIGHT_BAD_TEXTURES = ("misregister", "long_shadow")   # 色が要る
MAX_COL_CHARS_RANGE = (2, 16)
LAND_MODES = ("first_word", "start")
LATIN_ROW_CHARS_RANGE = (12, 40)     # latin_row_chars（direction の最上位。英語の行の1段の字数の上限）
REVEAL_DIRS = ("up", "down")         # 入りの切り抜き（reveal）の向き：up＝字の枠の下端から持ち上がる、down＝上端から下りる
REVEAL_SEC = (0.1, 0.6)
STEP_LEVEL_NAMES = ("s", "m", "l")   # 踏み込みの段階（小・中・大。値は kinetic.STEP_LEVELS）
COUNTER_STATES = ("hide", "resume", "off")
COUNTER_KEYS = {"count", "state", "rate", "enter", "break"}
COUNTER_TOP_KEYS = {"appear", "voices"}
APPEAR_KEYS = {"at", "after_line", "until_line", "at_fraction", "count", "rate"}
INTERLUDE_KEYS = {"start", "after_line", "end", "until_line", "until", "kind", "zoom_peak", "zoom_ramp"}
INTERLUDE_KINDS = ("duotone",) + _parts.names("fx", direction=True)   # 増補の画面効果（kinetic_deco の fx 群）は区間の中の完成した 1 枚にかかる。duotone は背景だけ
COUNTER_MIN_CONTRAST = 4.5   # カウンター（副要素）の下限。最悪の背景（背景+10。明るい地は −10）に対して（設計書 §4）
IMPACT_KEYS = ("overshoot", "land_frames", "undershoot", "glyph_shake_px", "zoom", "screen_shake_px")
IMPACT_OPTIONAL_KEYS = ("ease",)    # 任意。縮み方（linear が既定／quad）
IMPACT_EASES = ("linear", "quad")
KARAOKE_KEYS = {"unlit_opacity", "light_frames", "keyword_unlit", "min_match", "min_cover"}
SLAM_MAX_LINES = 8         # slam の行数の上限（動き §9-7 ③）
UNLIT_MIN_CONTRAST = 5.0   # karaoke の未点灯（bg+10 の最悪の背景。明るい地は −10）の下限（書体配色 §11.4）
GLOW_MIN_CONTRAST = 7.0    # glow を重ねた背景に対する文字の下限（書体配色 §11.3）


def _normalize_item(item, allowed, where):
    """項目の名前を許可リストで検査し、別名を正式名に直す。未知のキー・別名と正式名の重複・数値でない値は止める"""
    if not isinstance(item, dict):
        raise LookError(f"direction: {where} はオブジェクトで書いてください")
    out = {}
    for k, v in item.items():
        name = ITEM_ALIASES.get(k, k)
        if name not in allowed:
            raise LookError(f"direction: {where} に未知の項目 '{k}' があります（使える項目: {', '.join(sorted(allowed))}）。"
                            f"黙って既定値に戻さず止めました")
        if name in out:
            raise LookError(f"direction: {where} の項目 '{name}' が別名と重複しています")
        if name in ("tail", "end") and (isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0):
            raise LookError(f"direction: {where} の '{k}' は 0 以上の数値で書いてください")
        if name in ("voice", "exit", "entrance", "layout", "hold", "decor", "camera", "bgfx", "scene", "role", "palette", "accent", "impact") and not isinstance(v, str):
            raise LookError(f"direction: {where} の '{k}' は文字列で書いてください")
        if name == "max_col_chars" and (isinstance(v, bool) or not isinstance(v, int)
                                        or not MAX_COL_CHARS_RANGE[0] <= v <= MAX_COL_CHARS_RANGE[1]):
            raise LookError(f"direction: {where} の max_col_chars は {MAX_COL_CHARS_RANGE[0]}〜{MAX_COL_CHARS_RANGE[1]} の整数で書いてください")
        if name in ("max_px", "tracking", "min_px") and (isinstance(v, bool) or not isinstance(v, (int, float))
                                                         or (name in ("max_px", "min_px") and v <= 0)):
            raise LookError(f"direction: {where} の '{k}' は数値で書いてください")
        if name == "land" and v not in LAND_MODES:
            raise LookError(f"direction: {where} の land '{v}' は {', '.join(LAND_MODES)} のどれかで書いてください")
        if name == "hidden" and v is not True:
            raise LookError(f"direction: {where} の hidden は true だけ書けます（字幕に出さない行。false・数値は書けません。出す行には hidden を書かない）")
        if name == "trans" and not isinstance(v, str):
            raise LookError(f"direction: {where} の trans は文字列（つなぎの名前）で書いてください")
        if name == "trans_sec" and (isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0):
            raise LookError(f"direction: {where} の trans_sec は 0 より大きい数値（秒）で書いてください")
        if name == "trans_seed" and (isinstance(v, bool) or not isinstance(v, int) or not 0 <= v <= 1_000_000):
            raise LookError(f"direction: {where} の trans_seed は 0〜1000000 の整数で書いてください（つなぎの向き・本数などを引き直す。省略は 0）")
        if name in ("karaoke_land", "solo") and not isinstance(v, bool):
            raise LookError(f"direction: {where} の '{k}' は true / false で書いてください")
        if name == "text_y" and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.15 <= v <= 0.85):
            raise LookError(f"direction: {where} の text_y は 0.15〜0.85（画面の高さに対する文字の中心位置）で書いてください")
        if name == "ink":
            import kinetic_points   # 遅延 import（kinetic_points は look を遅延 import する）

            kinetic_points.check_ink(v, where, read=True)
        if name == "break_after":
            _check_break_after(v, where)
        if name == "carry":
            _check_carry_item(v, where)
        if name == "karaoke_cap" and v != "word":
            raise LookError(f"direction: {where} の karaoke_cap は \"word\"（点灯の上限を、声の終わりでなく最後に対応した単語の終わりにする）だけです")
        if name == "step" and v not in STEP_LEVEL_NAMES:
            raise LookError(f"direction: {where} の step（踏み込みの段階）は {', '.join(STEP_LEVEL_NAMES)} のどれかで書いてください")
        if name == "reveal":
            if (not isinstance(v, dict) or set(v) != {"dir", "sec"} or v["dir"] not in REVEAL_DIRS or isinstance(v["sec"], bool)
                    or not isinstance(v["sec"], (int, float)) or not REVEAL_SEC[0] <= v["sec"] <= REVEAL_SEC[1]):
                raise LookError(f"direction: {where} の reveal は {{\"dir\": {'・'.join(REVEAL_DIRS)} のどちらか, \"sec\": {REVEAL_SEC[0]}〜{REVEAL_SEC[1]} 秒}} で書いてください（入りの切り抜き。字ごとの遅れはなし）")
        if name == "karaoke_at" and (not isinstance(v, dict) or not v or any(
                not str(k).isdigit() or isinstance(t, bool) or not isinstance(t, (int, float)) or t < 0 for k, t in v.items())):
            raise LookError(f"direction: {where} の karaoke_at は {{\"<字の位置（0 から）>\": <点灯の秒>}} で書いてください（声の頭を実測して直す字だけ）")
        if name == "keep_rows" and v is not True:
            raise LookError(f"direction: {where} の keep_rows は true だけを書けます（縦組みの列を、歌詞の段のまま使う）")
        if name == "rule_in" and v is not True:
            raise LookError(f"direction: {where} の rule_in は true だけを書けます（reveal の行の下端に線を引き、そこから字が出る。線は字が出きった時に消える）")
        if name == "bouten" and v is not True:
            raise LookError(f"direction: {where} の bouten は true だけを書けます（karaoke の行で、点灯した字の上に点が灯って残る）")
        if name == "align_to_prev" and v is not True:
            raise LookError(f"direction: {where} の align_to_prev は true だけを書けます（前の行の先頭字の x にそろえる。やめるときは項目ごと消す）")
        if name == "clear_cap" and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0.05 <= v <= 0.25):
            raise LookError(f"direction: {where} の clear_cap は 0.05〜0.25 の数値で書いてください（読み字の周りの点の被覆の上限。既定 0.25）")
        if name == "row_lengths":
            if (not isinstance(v, list) or len(v) < 1 or any(isinstance(x, bool) or not isinstance(x, int) or x <= 0 for x in v)):
                raise LookError(f"direction: {where} の row_lengths は、段の字数（正の整数）を1つ以上並べた配列で書いてください（例 [4, 3]。[7] は「切らずに1段」）")
        if name == "row_words":
            if (not isinstance(v, list) or len(v) < 1 or any(isinstance(x, bool) or not isinstance(x, int) or x <= 0 for x in v)):
                raise LookError(f"direction: {where} の row_words は、段ごとの語の数（正の整数）を1つ以上並べた配列で書いてください（例 [3, 2]。[5] は「切らずに1段」）")
        if name == "turn" and v != "right":
            raise LookError(f'direction: {where} の turn は "right"（時計回りに90度。上から下へ読む）だけを書けます')
        if name in ("text_left", "text_top", "turn_head"):
            lim = 1080 if name == "text_left" else 1920
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v < lim:
                raise LookError(f"direction: {where} の {name} は 0 以上 {lim} 未満の数値（px。画面は 1080×1920）で書いてください")
        if name == "row_reveal":
            if (not isinstance(v, dict) or not v or any(not re.fullmatch(r"\d+", str(k_)) for k_ in v)
                    or any(not (x == "word" or (isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) and x >= 0)) for x in v.values())):
                raise LookError(f'direction: {where} の row_reveal は {{"<段番号>": "word" または 秒（0 以上の数値。絶対時刻）}} の形で書いてください')
        if name == "accent_rows":
            if (not isinstance(v, list) or not v or any(isinstance(x, bool) or not isinstance(x, int) or x < 0 for x in v)
                    or len(set(v)) != len(v)):
                raise LookError(f"direction: {where} の accent_rows は、段番号（0 以上の整数。0 始まり）を重ねずに並べた配列で書いてください")
        if name == "row_roles":
            if not isinstance(v, dict) or not v or any(not re.fullmatch(r"\d+", str(k)) or not isinstance(r, str) for k, r in v.items()):
                raise LookError(f'direction: {where} の row_roles は {{"<段番号>": "<役>"}} の形で書いてください')
        if name == "counter":
            _check_counter_item(v, where)
        if name == "treat":
            import kinetic_treat   # 遅延 import（PIL・numpy を使う）

            v = kinetic_treat.normalize_entries(v, where)
        if name == "accent" and v not in ACCENT_MODES:
            raise LookError(f"direction: {where} の accent '{v}' は {', '.join(ACCENT_MODES)} のどれかで書いてください")
        out[name] = v
    return out


def _check_carry_item(v, where):
    """carry：{"px_s": 正の数, "dir": "down"|"up"}。縦組みの行は列ごとに {"<段番号>": {"px_s", "dir"}} も書ける（2つの書き方の併記はしない）"""
    def one(spec, w):
        if not isinstance(spec, dict) or set(spec) != CARRY_KEYS:
            raise LookError(f'direction: {w} は {{"px_s": 1秒あたりのpx, "dir": "down"|"up"}} の形で書いてください')
        if isinstance(spec["px_s"], bool) or not isinstance(spec["px_s"], (int, float)) or spec["px_s"] <= 0:
            raise LookError(f"direction: {w} の px_s は 0 より大きい数値で書いてください")
        if spec["dir"] not in CARRY_DIRS:
            raise LookError(f"direction: {w} の dir '{spec['dir']}' は {', '.join(CARRY_DIRS)} のどれかで書いてください")

    if not isinstance(v, dict) or not v:
        raise LookError(f"direction: {where} の carry はオブジェクトで書いてください")
    if "px_s" in v or "dir" in v:
        one(v, f"{where} の carry")
        return
    for key, spec in v.items():
        if not re.fullmatch(r"\d+", str(key)):
            raise LookError(f"direction: {where} の carry の段番号 '{key}' は 0 以上の整数で書いてください（全体なら px_s・dir を直接書く）")
        one(spec, f"{where} の carry[{key}]")


def _check_break_after(v, where):
    if not isinstance(v, dict) or not v:
        raise LookError(f'direction: {where} の break_after は {{"<段番号>": <字の位置>}} の形で書いてください')
    for key, pos in v.items():
        if not re.fullmatch(r"\d+", str(key)):
            raise LookError(f"direction: {where} の break_after の段番号 '{key}' は 0 以上の整数で書いてください")
        if isinstance(pos, bool) or not isinstance(pos, int) or pos <= 0:
            raise LookError(f"direction: {where} の break_after[{key}] は正の整数（その字の後で切る）で書いてください")


def _check_counter_item(v, where):
    if isinstance(v, str):
        if v not in COUNTER_STATES:
            raise LookError(f"direction: {where} の counter '{v}' は {', '.join(COUNTER_STATES)} か辞書で書いてください")
        return
    if not isinstance(v, dict):
        raise LookError(f"direction: {where} の counter は文字列か辞書で書いてください")
    for key, val in v.items():
        if key not in COUNTER_KEYS:
            raise LookError(f"direction: {where} の counter に未知の項目 '{key}' があります（{', '.join(sorted(COUNTER_KEYS))}）")
        if key == "count" and (isinstance(val, bool) or not isinstance(val, int) or val < 0):
            raise LookError(f"direction: {where} の counter.count は 0 以上の整数で書いてください")
        if key == "state" and val not in ("run", "dim"):
            raise LookError(f"direction: {where} の counter.state は run か dim で書いてください")
        if key == "rate" and val not in ("per_word", "per_word_x2"):
            raise LookError(f"direction: {where} の counter.rate は per_word か per_word_x2 で書いてください")
        if key == "enter" and val != "push":
            raise LookError(f"direction: {where} の counter.enter は push だけです")
        if key == "break":
            if not isinstance(val, dict) or val.get("kind") != "shatter":
                raise LookError(f"direction: {where} の counter.break.kind は shatter だけです（peel は作っていません）")
            for kk in ("crack_f", "fall_f"):
                if isinstance(val.get(kk), bool) or not isinstance(val.get(kk), int) or val[kk] <= 0:
                    raise LookError(f"direction: {where} の counter.break.{kk} は正の整数で書いてください")


def parse_line_keys(keys, n_lines):
    """{"1": x, "5-8": y} を {行番号(1始まり): 項目} に展開する。後に書いたキーが勝つ。項目は検査して別名を直す。"""
    out = {}
    for key, item in keys.items():
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", str(key))
        if not m:
            raise LookError(f"direction: 行のキー '{key}' が読めません（'1' か '5-8' の形）")
        lo = int(m.group(1))
        hi = int(m.group(2) or lo)
        if lo < 1 or hi < lo or hi > n_lines:
            raise LookError(f"direction: 行のキー '{key}' が範囲外です（1〜{n_lines}）")
        item = _normalize_item(item, LINE_ITEM_KEYS, f"行 '{key}'")
        for n in range(lo, hi + 1):
            merged = dict(out.get(n, {}))
            merged.update(item)
            out[n] = merged
    return out


PAGE_UP_POINT_KINDS = ("tsubu",)      # 上へ送る page（axis: "up"）と一緒に使える点の層の種類（S2-D0a）
SAFE_AREA_KEYS = {"left", "right", "top", "bottom", "corner", "enter", "exit"}


def hold_grid_for(grid, beat):
    """hold_grid {period, t0} と行の hold_beat から、その行の保持に渡す格子 {period, t0} を畳む。"1"＝そのまま、"P0"＝2拍に1回（偶数番）、"P1"＝2拍に1回（奇数番）。
    格子の点は毎回 t0 + k×period で計算するので、P1 の t0 は t0 + period（丸めた値を積まない）"""
    per, t0 = float(grid["period"]), float(grid["t0"])
    if beat == "1":
        return {"period": per, "t0": t0}
    return {"period": 2 * per, "t0": t0 + per if beat == "P1" else t0}


def _validate_hold_grid(g):
    if not isinstance(g, dict) or set(g) != {"period", "t0"}:
        raise LookError('direction: hold_grid は {"period": 秒, "t0": 秒} の形で書いてください（2つとも必須）')
    for k, (lo, hi) in (("period", HOLD_GRID_PERIOD_RANGE), ("t0", (0.0, None))):
        v = g[k]
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < lo or (hi is not None and v > hi):
            rng = f"{lo:g}〜{hi:g}" if hi is not None else f"{lo:g} 以上"
            raise LookError(f"direction: hold_grid.{k} は {rng} の有限の数値で書いてください")


def _validate_safe_area(sa):
    """safe_area：読み字（carry・踏み込み・画面の寄りを当てた後の外接矩形）が全フレームで入る枠（px。画面は 1080×1920）。
    {"left", "right"（左右の余白）, "top", "bottom"（枠の上端・下端の y）, "corner": {"y_from", "x_max"}（任意。y が y_from より下では x が x_max まで）, "enter"（任意。入りの間だけ左右・右下の角を画面の内側まで広げる。{"sides", "offscreen"}）, "exit"（任意。"record" だけ。退場の間は枠で止めず、はみ出しを記録する）}。
    値は暫定でコードに持たない（direction に書く）"""
    if not isinstance(sa, dict) or not {"left", "right", "top", "bottom"} <= set(sa) or set(sa) - SAFE_AREA_KEYS:
        raise LookError("direction: safe_area は {\"left\", \"right\", \"top\", \"bottom\"（必須）, \"corner\": {\"y_from\", \"x_max\"}（任意）, \"enter\": {\"sides\", \"offscreen\"}（任意）, \"exit\": \"record\"（任意）} の形で書いてください")
    for k in ("left", "right", "top", "bottom"):
        if isinstance(sa[k], bool) or not isinstance(sa[k], (int, float)) or not math.isfinite(sa[k]) or sa[k] < 0:
            raise LookError(f"direction: safe_area.{k} は 0 以上の有限の数値で書いてください（NaN・inf は不可）")
    if sa["left"] + sa["right"] >= 1080 or sa["top"] >= sa["bottom"] or sa["bottom"] > 1920:
        raise LookError("direction: safe_area の枠が画面（1080×1920）に収まらないか、空です（left＋right＜1080、top＜bottom≦1920）")
    en = sa.get("enter")
    if en is not None:
        # 入りの間（W6 の入りを持つ行の、字が見え始めてから入りの最後のコマの前まで）だけ、左右と右下の角を画面の内側（x 0〜1080）まで許す。上下・読む間・送った行の写しは今の枠のまま。書かない曲は今と同じ
        if not isinstance(en, dict) or set(en) != {"sides", "offscreen"}:
            raise LookError('direction: safe_area.enter は {"sides": "screen", "offscreen": [入りの名前…]} の形で書いてください（2つとも必須）')
        if en["sides"] != "screen":
            raise LookError('direction: safe_area.enter.sides は "screen"（入りの間は左右と右下の角を画面の内側まで許す）だけです')
        off = en["offscreen"]
        if not isinstance(off, list) or len(set(map(str, off))) != len(off) or any(not isinstance(n_, str) or not _is_w6_enter(n_) for n_ in off):
            raise LookError("direction: safe_area.enter.offscreen は、入りの間に画面の外へ出てよい W6 の入り（登録表の enter の意匠の名前）の重ならない配列で書いてください")
    if "exit" in sa and sa["exit"] != "record":
        raise LookError('direction: safe_area.exit は "record"（退場の間は枠で止めず、はみ出しを記録する）だけです')
    c = sa.get("corner")
    if c is not None:
        if not isinstance(c, dict) or set(c) != {"y_from", "x_max"} or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in c.values()):
            raise LookError('direction: safe_area.corner は {"y_from": 数値, "x_max": 数値} の形で書いてください')
        if not sa["top"] < c["y_from"] < sa["bottom"] or not sa["left"] < c["x_max"] <= 1080 - sa["right"]:
            raise LookError("direction: safe_area.corner が枠の外です（top＜y_from＜bottom、left＜x_max≦1080−right）")


def _validate_stack(stack, n_lines, by_line, theme):
    """stack：前の列を残して薄くする。[{"lines": [最初の行, 最後の行], "dim": 0〜1（残した列の不透明度）, "clear_at_line": 全部消す行 か "end"（曲の終わりまで）}]。
    任意：right（最初の行の右端の x。指定すると列を右端そろえで左へ並べる）・gap（行と行の間 px。right のときだけ）。
    積む行はすべて layout: vertical（exit は swap のみ）。区間（最初の行〜消す行の手前）は重ねない。残した列の比は kinetic 側（テーマの配色）で検査する"""
    if not isinstance(stack, list) or not stack:
        raise LookError('direction: stack は [{"lines": [a, b], "dim": 不透明度, "clear_at_line": N か "end"}] の形で書いてください')
    if theme is None:
        raise LookError("direction: stack はテーマを使う曲でだけ使えます（残した列の比をテーマの配色から検査する）")
    spans = []
    hid = hidden_lines(by_line)
    last_shown = max((k for k in range(1, n_lines + 1) if k not in hid), default=0)
    for i, st in enumerate(stack):
        where = f"stack[{i}]"
        if not isinstance(st, dict) or not STACK_KEYS <= set(st) <= STACK_KEYS | STACK_OPTIONAL_KEYS:
            raise LookError(f"direction: {where} は {', '.join(sorted(STACK_KEYS))} をすべて書いたオブジェクトで書いてください"
                            f"（任意：{', '.join(sorted(STACK_OPTIONAL_KEYS))}）")
        ln = st["lines"]
        if (not isinstance(ln, list) or len(ln) != 2 or any(isinstance(x, bool) or not isinstance(x, int) for x in ln)
                or not 1 <= ln[0] < ln[1] <= n_lines):
            raise LookError(f"direction: {where}.lines は [最初の行, 最後の行]（1〜{n_lines} の整数で、最初 < 最後）で書いてください")
        dim = st["dim"]
        if isinstance(dim, bool) or not isinstance(dim, (int, float)) or not 0 < dim < 1:
            raise LookError(f"direction: {where}.dim は 0 より大きく 1 より小さい数値で書いてください")
        n = st["clear_at_line"]
        if n == STACK_END:
            if ln[1] != last_shown:
                raise LookError(f"direction: {where}.clear_at_line が \"{STACK_END}\"（曲の終わりまで残す）のときは、lines の最後が最後の字幕に出す行（行{last_shown}）でなければなりません"
                                f"（書いたのは行{ln[1]}。途中の行までなら、次の行の番号を書いてください）")
            n = n_lines + 1      # 区間の重なりの検査のために、曲の終わり＝最後の行の次
        elif isinstance(n, bool) or not isinstance(n, int) or n != ln[1] + 1 or n > n_lines:
            raise LookError(f"direction: {where}.clear_at_line は、最後の行の次の行（{ln[1] + 1}。{n_lines} 以下）か \"{STACK_END}\"（曲の終わりまで）だけ書けます（間に積まない行を挟むと、重なる・列が早く消える）")
        for key in ("right", "gap"):
            if key in st and (isinstance(st[key], bool) or not isinstance(st[key], (int, float)) or not math.isfinite(st[key]) or st[key] < 0):
                raise LookError(f"direction: {where}.{key} は 0 以上の有限の数値（px）で書いてください")
        if "gap" in st and "right" not in st:
            raise LookError(f"direction: {where}.gap は right（右端そろえ）と一緒に書いてください（効かない値を残さない）")
        if "right" in st and not 0 < st["right"] <= 1080:
            raise LookError(f"direction: {where}.right は画面の中（0〜1080）で書いてください")
        if (n <= n_lines and n in hid) or any(k in hid for k in range(ln[0], ln[1] + 1)):
            raise LookError(f"direction: {where} の lines／clear_at_line に字幕に出さない行（hidden）があります（行の表示の終わりが無いので、残した列の区間が決まりません）")
        for k in range(ln[0], ln[1] + 1):
            it = by_line.get(k, {})
            if it.get("layout") != "vertical":
                raise LookError(f"direction: {where} の行{k} は layout: vertical ではありません（積む行はすべて縦組み）")
            if it.get("exit", "swap") != "swap":
                raise LookError(f"direction: {where} の行{k} の exit は swap だけです（積んだ列は消え方の動きを持たない）")
        spans.append((ln[0], n, where))
    spans.sort()
    for (a0, n0, w0), (a1, _n1, w1) in zip(spans, spans[1:]):
        if a1 < n0:
            raise LookError(f"direction: {w0} と {w1} の区間（最初の行〜消す行の手前）が重なっています")


def _check_soak(soak, where, group=False):
    """染み込み（soak）の指定の検査。歌っている行：{"from": 行の開始からの秒, "sec", "r_max"（px）, "opacity"}。page の group：from は "stop" だけ"""
    if not isinstance(soak, dict) or set(soak) != SOAK_KEYS:
        frm = '"stop"' if group else "秒"
        raise LookError(f'direction: {where} の soak は {{"from": {frm}, "sec": 秒, "r_max": px, "opacity": 0〜{SOAK_OPACITY_MAX}}} の形で書いてください')

    def _num(v):
        return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(v)

    if group:
        if soak["from"] != "stop":
            raise LookError(f'direction: {where} の soak.from は "stop"（薄れが止まった時刻から。fade が無い group は送りが終わった時刻から）だけ書けます')
    elif not _num(soak["from"]) or soak["from"] < 0:
        raise LookError(f"direction: {where} の soak.from は 0 以上の秒数（行の開始から）で書いてください")
    if not _num(soak["sec"]) or not 0 < soak["sec"] <= 60:
        raise LookError(f"direction: {where} の soak.sec は 0 より大きく 60 以下の秒数で書いてください")
    if not _num(soak["r_max"]) or not 0 < soak["r_max"] <= SOAK_R_MAX:
        raise LookError(f"direction: {where} の soak.r_max は 0 より大きく {SOAK_R_MAX:g} 以下（px）で書いてください")
    if not _num(soak["opacity"]) or not 0 < soak["opacity"] <= SOAK_OPACITY_MAX:
        raise LookError(f"direction: {where} の soak.opacity は 0 より大きく {SOAK_OPACITY_MAX} 以下で書いてください")


def _validate_page(page, n_lines, by_line, direction, theme):
    """page（送り。U1）：歌っている行の右端を right にそろえ、次の行の開始で前の行を右へ1行分送り、濃さを落とす。
    {"right": 歌っている行の右端の x（px）, "gap": 行と行の間（px）, "groups": [{"lines": [a, b], "keep": 1|2, "dims": [送られた直後の不透明度…], ...}]}。
    group の lines は「前の行を送って見せる行」の範囲（行 a−1 は a の前の行として見える。a は 2 以上）。範囲に入らない行は前の行を持たない（その行だけ）。
    任意：fade {"to": […], "sec"}（送られた後、sec 秒かけて dims → to）／shift_sec（送りにかける秒。既定 0.35）／out（fade|slide）／
    readable（送られた行を読める濃さに保つ。比 4.5 以上を描画側で検査）／clear {"after_line": group の最後の行, "from": "start"|"sung_end", "sec"}（行番号の基準。その行の開始／歌い終わりから sec 秒かけて送られた行を位置のまま 0 へ。
    秒で書く {"at", "sec"} も残るが、at が group の最後の行の開始〜表示の終わりに入らなければ描画側で止める）／
    enter {"delay", "sec"}（歌っている行の不透明度の立ち上がり。合わせて 0.3 秒以内）／
    focus {"r_max"}（送られた行を薄れの進みに合わせてぼかす。字の大きさの割合）／trace {"amp"}（インクが 0 になる group で、字の形の紙のくぼみ＝明暗の差 amp/255 が薄れの進みに合わせて現れる）。
    back [{"from_group", "at_line", "blur", "opacity", "until_line", "sec"}]（裏写り C2：group の紙面を左右反転・ぼけ・ごく薄く、背景のすぐ上に。T39 回3）。
    stack・カウンター・網点とは一緒に使わない。点の層は、axis が "up"（写しは動かない＝空けを箱1つで守れる）で全部 tsubu のときだけ一緒に使える
    （右へ送る page は送られた行が動くので、点の層の空けが動いた位置を知らない。tate_line・shape は検査していないので止めたまま）。値の意味は動き §2・§9"""
    if theme is None:
        raise LookError("direction: page はテーマを使う曲でだけ使えます（送られた行の比をテーマの配色から検査する）")
    axis = page.get("axis", "x") if isinstance(page, dict) else "x"
    if axis not in PAGE_AXES:
        raise LookError(f"direction: page.axis は {', '.join(PAGE_AXES)} のどちらかで書いてください（x＝縦組みの右送り／up＝横組みの行を上へ送って残す）")
    if not isinstance(page, dict) or set(page) - PAGE_TOP_KEYS or "groups" not in page or (axis == "x" and "right" not in page):
        raise LookError('direction: page は {"right": x, "gap": px（任意）, "groups": [...]}（axis: "up" は {"axis": "up", "groups": [...]}）の形で書いてください')
    ccc = page.get("copy_clear_cap") if isinstance(page, dict) else None
    if isinstance(page, dict) and "copy_clear_cap" in page:
        # 送った行の写しが点の層の空けに掛かるときの被覆の上限（写しの色は曲ごとに変わるので定数にしない）。上限は min(送った行の clear_cap, これ)
        if axis != "up" or isinstance(ccc, bool) or not isinstance(ccc, (int, float)) or not 0.05 <= ccc <= 0.25:
            raise LookError('direction: page.copy_clear_cap は page.axis が "up" のときだけ、0.05〜0.25 の数値で書いてください（送った行の写しの周りの点の被覆の上限）')
    if axis == "up":
        bad_top = sorted(k for k in ("right", "gap", "back") if k in page)
        if bad_top:
            raise LookError(f'direction: page.axis が "up" のとき、page.{bad_top[0]} は書けません（右へ送る向きの項目。上へ送る間は group の gap_ratio で決める）')
    for key in ("right", "gap"):
        if key in page and (isinstance(page[key], bool) or not isinstance(page[key], (int, float)) or not math.isfinite(page[key]) or page[key] < 0):
            raise LookError(f"direction: page.{key} は 0 以上の有限の数値（px）で書いてください")
    if axis == "x" and not 0 < page["right"] <= 1080:
        raise LookError("direction: page.right は画面の中（0〜1080）で書いてください")
    groups = page["groups"]
    if not isinstance(groups, list) or not groups:
        raise LookError("direction: page.groups は空でない配列で書いてください")
    for other in ("points", "counter", "halftone"):
        v_ = direction.get(other)
        if v_ is None:
            continue
        if other == "points" and axis == "up" and isinstance(v_, list) and v_ and all(isinstance(p_, dict) and p_.get("kind") in PAGE_UP_POINT_KINDS for p_ in v_):
            continue          # S2-D0a：上へ送る page の写しは動かない。空けに写しの箱を足す（kinetic._setup_points）。tsubu だけ
        if other == "points" and axis == "up" and isinstance(v_, list) and v_:
            raise LookError(f"direction: page（axis: \"up\"）と一緒に使える点の層は {'・'.join(PAGE_UP_POINT_KINDS)} だけです（points の kind。tate_line・shape は送った行の写しの空けを検査していない）")
        raise LookError(f"direction: page は {other} と一緒に使えません（{other} の空けが、送られた行の動いた位置を知らない）")
    if any(it.get("counter") is not None for it in by_line.values()):
        raise LookError("direction: page は行の counter と一緒に使えません")
    hid = hidden_lines(by_line)
    spans = []
    for gi, g in enumerate(groups):
        where = f"page.groups[{gi}]"
        if not isinstance(g, dict) or not PAGE_GROUP_KEYS <= set(g) <= PAGE_GROUP_KEYS | PAGE_GROUP_OPTIONAL_KEYS:
            raise LookError(f"direction: {where} は {', '.join(sorted(PAGE_GROUP_KEYS))} を書いたオブジェクトで書いてください（任意：{', '.join(sorted(PAGE_GROUP_OPTIONAL_KEYS))}）")
        if axis == "up":
            bad_g = sorted(set(g) & PAGE_X_ONLY_KEYS)
            if bad_g:
                raise LookError(f'direction: {where} の {bad_g[0]} は page.axis が "up" のとき書けません（縦組みの右送りの項目。上へ送る間は動かさずに跳ぶ。消す時刻は sung_end と tail で書く）')
            miss_g = sorted(PAGE_UP_GROUP_KEYS - set(g))
            if miss_g:
                raise LookError(f'direction: {where} は page.axis が "up" なので {", ".join(sorted(PAGE_UP_GROUP_KEYS))} が要ります（足りない: {", ".join(miss_g)}）')
        else:
            bad_g = sorted(set(g) & (PAGE_UP_GROUP_KEYS | PAGE_UP_OPTIONAL_KEYS))
            if bad_g:
                raise LookError(f'direction: {where} の {bad_g[0]} は page.axis が "up" の group だけに書けます')
        ln = g["lines"]
        if (not isinstance(ln, list) or len(ln) != 2 or any(isinstance(x, bool) or not isinstance(x, int) for x in ln)
                or not 2 <= ln[0] <= ln[1] <= n_lines):
            raise LookError(f"direction: {where}.lines は [最初の行, 最後の行]（2〜{n_lines} の整数で、最初 ≦ 最後。最初の行の前の行が送られた行として見える）で書いてください")
        keep = g["keep"]
        if isinstance(keep, bool) or keep not in (1, 2):
            raise LookError(f"direction: {where}.keep は 1 か 2（送られた行を残す数）で書いてください")
        if axis == "up" and keep != 1:
            raise LookError(f'direction: {where}.keep は page.axis が "up" のとき 1 だけです（画面の行は最大2行）')

        def _alphas(v, name, lo_open=True):
            if (not isinstance(v, list) or len(v) != keep
                    or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) or not (0 < x <= 1 if lo_open else 0 <= x <= 1) for x in v)):
                raise LookError(f"direction: {where}.{name} は keep（{keep}）個の不透明度の配列で書いてください（{'0 より大きく' if lo_open else '0 以上'} 1 以下）")

        _alphas(g["dims"], "dims")
        fade = g.get("fade")
        if fade is not None:
            if not isinstance(fade, dict) or set(fade) != {"to", "sec"}:
                raise LookError(f'direction: {where}.fade は {{"to": […], "sec": 秒}} の形で書いてください')
            _alphas(fade["to"], "fade.to", lo_open=False)
            if isinstance(fade["sec"], bool) or not isinstance(fade["sec"], (int, float)) or not 0 < fade["sec"] <= 30:
                raise LookError(f"direction: {where}.fade.sec は 0 より大きく 30 以下の秒数で書いてください")
        ss = g.get("shift_sec", 0.35)
        if isinstance(ss, bool) or not isinstance(ss, (int, float)) or not 0 <= ss <= 5:
            raise LookError(f"direction: {where}.shift_sec は 0〜5 の秒数で書いてください")
        if g.get("out", "fade") not in PAGE_OUT_MODES:
            raise LookError(f"direction: {where}.out は {', '.join(PAGE_OUT_MODES)} のどちらかで書いてください")
        if "readable" in g and not isinstance(g["readable"], bool):
            raise LookError(f"direction: {where}.readable は true か false で書いてください")
        if axis == "up":
            if g.get("shift_sec", 0) != 0:
                raise LookError(f'direction: {where}.shift_sec は page.axis が "up" のとき 0（動かずに跳ぶ）だけです')
            if g.get("readable", True) is not True:
                raise LookError(f'direction: {where}.readable は page.axis が "up" のとき true だけです（送った行の比は描画側で検査する）')
            sp_ = g["sent_px"]
            if isinstance(sp_, bool) or not isinstance(sp_, (int, float)) or not math.isfinite(sp_) or not 12 <= sp_ <= 400 or sp_ != int(sp_):
                raise LookError(f"direction: {where}.sent_px は 12〜400 の整数（送った行の大きさ px）で書いてください")
            gr_ = g["gap_ratio"]
            if isinstance(gr_, bool) or not isinstance(gr_, (int, float)) or not math.isfinite(gr_) or not 0 <= gr_ <= 2:
                raise LookError(f"direction: {where}.gap_ratio は 0〜2 の数値（歌っている行の1段目の大きさに対する、送った塊との間の割合）で書いてください")
            tl_ = g["tail"]
            if isinstance(tl_, bool) or not isinstance(tl_, (int, float)) or not math.isfinite(tl_) or not 0 < tl_ <= 10:
                raise LookError(f"direction: {where}.tail は 0 より大きく 10 以下の秒数（送った行の余韻）で書いてください")
            if "sent_accent" in g and not isinstance(g["sent_accent"], bool):
                raise LookError(f"direction: {where}.sent_accent は true か false で書いてください")
            eo_ = g.get("enter_overlap")
            if eo_ is not None and (not isinstance(eo_, list) or not eo_ or len(set(eo_)) != len(eo_)
                                    or any(isinstance(x, bool) or not isinstance(x, int) or not ln[0] <= x <= ln[1] for x in eo_)):
                raise LookError(f"direction: {where}.enter_overlap は、この group の歌っている行（行{ln[0]}〜{ln[1]}）の行番号の配列で書いてください"
                                f"（重複なし。書いた行の入りの間だけ、送った行の写しとの重なりを止めずに数えて報告する。true や group まるごとの指定はできない）")
            se_ = g["sung_end"]
            want_ = {str(k) for k in range(ln[0] - 1, ln[1])}
            if (not isinstance(se_, dict) or set(map(str, se_)) != want_
                    or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in se_.values())):
                raise LookError(f'direction: {where}.sung_end は、送る行（行{ln[0] - 1}〜{ln[1] - 1}）の歌い終わりの秒を全部書いた {{"<行>": 秒}} で書いてください'
                                f"（足りない・多い・範囲外の行は止める。書いたのは {sorted(map(str, se_)) if isinstance(se_, dict) else se_}）")
        cl = g.get("clear")
        if cl is not None:
            if isinstance(cl, dict) and set(cl) == {"after_line", "from", "sec"}:
                # 行番号の基準（alignment の時刻を直しても付いてくる）。その group の最後の行の、開始（start）か歌い終わり（sung_end）から
                al = cl["after_line"]
                if isinstance(al, bool) or not isinstance(al, int) or al != ln[1]:
                    raise LookError(f"direction: {where}.clear.after_line は、その group の最後の行（{ln[1]}）の行番号で書いてください"
                                    f"（それより前の行を指すと、group の以後の行で送られた行が黙って消える）")
                if cl["from"] not in PAGE_CLEAR_FROM:
                    raise LookError(f"direction: {where}.clear.from は {', '.join(PAGE_CLEAR_FROM)} のどちらかで書いてください")
                if isinstance(cl["sec"], bool) or not isinstance(cl["sec"], (int, float)) or not math.isfinite(cl["sec"]) or cl["sec"] <= 0:
                    raise LookError(f"direction: {where}.clear.sec は 0 より大きい有限の秒数で書いてください")
            elif (not isinstance(cl, dict) or set(cl) != {"at", "sec"} or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in cl.values())
                    or cl["at"] < 0 or cl["sec"] <= 0):
                raise LookError(f'direction: {where}.clear は {{"after_line": 行番号, "from": "start"|"sung_end", "sec": 秒}}（行番号の基準。推奨）か '
                                f'{{"at": 秒（0 以上）, "sec": 秒（0 より大きい）}} の形で書いてください')
        foc, trc = g.get("focus"), g.get("trace")
        if foc is not None or trc is not None:
            # 行の形の画像から描く（T39）。薄れの進み（fade）が要る。跡はインクが 0 になる group だけ。keep 1 だけ（2行前の扱いは未定）
            if fade is None:
                raise LookError(f"direction: {where} の focus・trace は fade（薄れの進み）が要ります")
            if keep != 1:
                raise LookError(f"direction: {where} の focus・trace は keep が 1 の group だけに書けます")
        if foc is not None:
            if (not isinstance(foc, dict) or set(foc) != {"r_max"} or isinstance(foc["r_max"], bool)
                    or not isinstance(foc["r_max"], (int, float)) or not math.isfinite(foc["r_max"]) or not 0 < foc["r_max"] <= 0.25):
                raise LookError(f'direction: {where}.focus は {{"r_max": 字の大きさに対する割合（0 より大きく 0.25 以下）}} の形で書いてください')
        if trc is not None:
            if (not isinstance(trc, dict) or set(trc) != {"amp"} or isinstance(trc["amp"], bool)
                    or not isinstance(trc["amp"], (int, float)) or not math.isfinite(trc["amp"]) or not 0 < trc["amp"] <= 20):
                raise LookError(f'direction: {where}.trace は {{"amp": 紙の明暗の差（/255。0 より大きく 20 以下）}} の形で書いてください')
            if any(x != 0 for x in fade["to"]):
                raise LookError(f"direction: {where} の trace は、インクが 0 になる group（fade.to がすべて 0）だけに書けます（インクが残る行に跡を足さない）")
        if g.get("soak") is not None:
            # 送られた行の染み込み（T39 回2）。インクが残る group だけ（trace はインクが 0 になる group なので一緒に使えない）。keep 1 だけ
            _check_soak(g["soak"], f"{where}", group=True)
            if trc is not None:
                raise LookError(f"direction: {where} の soak は trace と一緒に書けません（trace はインクが 0 になる group、soak はインクが残る行に掛ける）")
            if fade is not None and all(x == 0 for x in fade["to"]):
                raise LookError(f"direction: {where} の soak は、インクが 0 になる group（fade.to がすべて 0）には書けません（染み込ませる字が残らない）")
        pl = g.get("pull")
        if pl is not None:
            # 引き戻し（T40 S3）。at_line＝送りが戻る行（その行を歌い始めると前の行が送られる。group の範囲内）
            if (not isinstance(pl, dict) or set(pl) != PULL_KEYS or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in pl.values())
                    or pl["at_line"] != int(pl["at_line"]) or not ln[0] <= pl["at_line"] <= ln[1] or not 0 < pl["back"] <= 0.8 or not 0.1 <= pl["sec"] <= 5):
                raise LookError(f'direction: {where}.pull は {{"at_line": group の範囲の行, "back": 行と行の空き（gap）に対する戻す割合（0 より大きく 0.8 以下）, "sec": 戻す秒（0.1〜5）}} の形で書いてください')
        en = g.get("enter")
        if en is not None:
            if (not isinstance(en, dict) or set(en) != {"delay", "sec"} or any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in en.values())
                    or en["delay"] < 0 or en["sec"] <= 0 or en["delay"] + en["sec"] > PAGE_ENTER_MAX_SEC + 1e-9):
                raise LookError(f'direction: {where}.enter は {{"delay": 秒, "sec": 秒}}（合わせて {PAGE_ENTER_MAX_SEC} 秒以内。入りは 0.3 秒以内）で書いてください')
        for k in range(ln[0] - 1, ln[1] + 1):
            it = by_line.get(k, {})
            if k in hid:
                raise LookError(f"direction: {where} の行{k} は字幕に出さない行（hidden）です（送りの区間が決まりません）")
            if axis == "up":
                if it.get("layout") not in (None, "center"):
                    raise LookError(f'direction: {where} の行{k} は layout: center（または layout を書かない）の横組みではありません（page.axis が "up" の行は横組みだけ。書いたのは {it.get("layout")}）')
                if it.get("turn") is not None:
                    raise LookError(f"direction: {where} の行{k} は turn（倒した行）です。倒した塊は上へ送れません。倒した行の前後の境目は group を分けてください")
                if it.get("entrance") not in (None, "cut") and not _is_w6_enter(it.get("entrance")):
                    raise LookError(f"direction: {where} の行{k} の入りは cut か W6 の入り（登録表の enter の意匠の名前）だけです（書いたのは {it.get('entrance')}。"
                                    f"送った行は入りの終わった最後の状態を写す＝入りをやり直さない。旧来の入りは終わりの姿が組んだ位置と同じだと確かめていないので書けません）")
                if it.get("scene") is not None:
                    raise LookError(f"direction: {where} の行{k} は scene と一緒に書けません")
                if k < ln[1] and it.get("exit", "swap") != "swap":
                    raise LookError(f"direction: {where} の行{k} の exit は swap だけです（送られる行は消え方の動きを持たない。最後の行{ln[1]}は書けます）")
                continue
            if it.get("layout") != "vertical":
                raise LookError(f"direction: {where} の行{k} は layout: vertical ではありません（page は縦組みの行だけ）")
            if it.get("exit", "swap") != "swap":
                raise LookError(f"direction: {where} の行{k} の exit は swap だけです（送られる行は消え方の動きを持たない）")
        spans.append((ln[0], ln[1], where))
    spans.sort()
    for (a0, b0, w0), (a1, _b1, w1) in zip(spans, spans[1:]):
        if a1 <= b0:
            raise LookError(f"direction: {w0} と {w1} の行の範囲が重なっています")
    if page.get("back") is not None:
        _check_back(page["back"], groups, n_lines, hid)
    stack = direction.get("stack") or []
    for st in stack:
        s_lo = st["lines"][0]
        s_hi = n_lines if st.get("clear_at_line") == STACK_END else st["clear_at_line"] - 1
        for a, b, w in spans:
            if a - 1 <= s_hi and s_lo <= b:
                raise LookError(f"direction: page の {w}（行{a - 1}〜{b}）と stack（行{s_lo}〜{s_hi}）の行が重なっています")


def _check_back(back, groups, n_lines, hid):
    """page.back（裏写り。T39 回3）：[{"from_group": group の番号（0 始まり）, "at_line": 切れ目の行（その group の最後の行より後。この行の開始で現れる）,
    "blur": px, "opacity": 0〜BACK_OPACITY_MAX, "until_line": その行の開始から消え始める（任意。無ければ曲の終わりまで）, "sec": 立ち上がり・消えの秒（任意、既定 2.25）}]。
    group の行の並び（紙面）を、左右反転・ぼけ・ごく薄く、背景のすぐ上に出す。歌っている行のまわりは描画側で不透明度を弱める。同時に 2 枚は出さない"""
    if not isinstance(back, list) or not back:
        raise LookError("direction: page.back は空でない配列で書いてください")
    prev_until = None
    for bi, it in enumerate(back):
        where = f"page.back[{bi}]"
        if not isinstance(it, dict) or not BACK_KEYS <= set(it) <= BACK_KEYS | BACK_OPTIONAL_KEYS:
            raise LookError(f"direction: {where} は {', '.join(sorted(BACK_KEYS))} を書いたオブジェクトで書いてください（任意：{', '.join(sorted(BACK_OPTIONAL_KEYS))}）")
        gi = it["from_group"]
        if isinstance(gi, bool) or not isinstance(gi, int) or not 0 <= gi < len(groups):
            raise LookError(f"direction: {where}.from_group は page.groups の番号（0〜{len(groups) - 1}）で書いてください")
        last = groups[gi]["lines"][1]
        al = it["at_line"]
        if isinstance(al, bool) or not isinstance(al, int) or not last < al <= n_lines:
            raise LookError(f"direction: {where}.at_line は、その group の最後の行（{last}）より後で、{n_lines} 以下の行番号で書いてください")
        if al in hid:
            raise LookError(f"direction: {where}.at_line の行{al}は字幕に出さない行（hidden）です")
        for key, hi in (("blur", BACK_BLUR_MAX), ("opacity", BACK_OPACITY_MAX)):
            v = it[key]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 < v <= hi:
                raise LookError(f"direction: {where}.{key} は 0 より大きく {hi:g} 以下の数値で書いてください")
        sec = it.get("sec", 2.25)
        if isinstance(sec, bool) or not isinstance(sec, (int, float)) or not math.isfinite(sec) or not 0 < sec <= 10:
            raise LookError(f"direction: {where}.sec は 0 より大きく 10 以下の秒数で書いてください")
        ul = it.get("until_line")
        if ul is not None and (isinstance(ul, bool) or not isinstance(ul, int) or not al < ul <= n_lines or ul in hid):
            raise LookError(f"direction: {where}.until_line は at_line（{al}）より後で {n_lines} 以下の、字幕に出す行の番号で書いてください")
        if prev_until is not None and al < prev_until:
            raise LookError(f"direction: {where}.at_line が、前の裏写りの until_line（{prev_until}）より前です（同時に 2 枚は出さない）")
        if ul is None and bi < len(back) - 1:
            raise LookError(f"direction: {where} に until_line がありません（次の裏写りがあるので、いつまで残すか書いてください）")
        prev_until = ul


def hidden_lines(by_line):
    """字幕に出さない行（hidden: true）の行番号の集合（1 始まり）"""
    return frozenset(n for n, it in by_line.items() if it.get("hidden"))


def _validate_hidden(hidden, by_line, n_lines):
    """hidden（U13）：字幕に出さない行。カットはプランに残り、行の開始は at_line／until_line の基準に使える。
    hidden の行に書けるのは hidden だけ（効かない値を残さない）。前の行が字幕に出ない行の align_to_prev・全行 hidden は止める"""
    if not hidden:
        return
    for n in sorted(hidden):
        other = sorted(k for k in by_line[n] if k != "hidden")
        if other:
            raise LookError(f"direction: 行{n} は hidden（字幕に出さない行）なので、ほかの項目（{', '.join(other)}）は書けません（効かない値を残さず止めました）")
        if n + 1 <= n_lines and by_line.get(n + 1, {}).get("align_to_prev"):
            raise LookError(f"direction: 行{n + 1} の align_to_prev は、前の行（行{n}）が hidden（字幕に出さない）ので使えません")
    if len(hidden) >= n_lines:
        raise LookError("direction: 全部の行が hidden です（字幕に出す行が1つもありません）")


def _check_trans_item(n, item, by_line, hidden, theme):
    """行 n の trans（その行の頭の境目に掛ける場面のつなぎ）の検査。名前は登録表の trans 群（direction で名指しできる採用のもの）。
    時刻に関わる条件（前の行の終わりとの差・間奏・カットの長さ）はプランができてから描画器が検査する（kinetic.KineticRenderer._check_trans）"""
    import kinetic_parts

    name = item["trans"]
    ok = kinetic_parts.names("trans", direction=True)
    if name not in ok:
        info = kinetic_parts.info("trans", name)
        if info is not None:
            raise LookError(f"direction: 行{n} の trans '{name}' は作っていません（状態：{info['status']}。{info['note']}）。使える名前：{', '.join(ok)}")
        raise LookError(f"direction: 行{n} の trans '{name}' は未対応です（使える名前：{', '.join(ok)}）")
    if theme is None:
        raise LookError(f"direction: 行{n} の trans はテーマを使う曲でだけ使えます（差し色と地の色をテーマの配色から取る）")
    why_entrance = kinetic_parts.trans_entrance_reason(item.get("entrance"))
    if why_entrance:
        raise LookError(f"direction: 行{n} の trans は、入り {item['entrance']} と一緒に使えません。{why_entrance}")
    shown_prev = n - 1
    while shown_prev >= 1 and shown_prev in hidden:
        shown_prev -= 1
    if shown_prev < 1:
        raise LookError(f"direction: 行{n} の trans は、前の行が無いので使えません（つなぎは前の行との境目に掛かる）")
    if by_line.get(shown_prev, {}).get("exit") is not None:
        raise LookError(f"direction: 行{n} の trans は、前の行{shown_prev} の exit（{by_line[shown_prev]['exit']}）と同じ境目に掛かります。"
                        f"つなぎは前の行の退場と今の行の入りを置き換えるので、監督が書いた退場を黙って消さず止めました（どちらかを外してください）")


def _check_layout_design(n, item, theme):
    """構図の原理（layout: plate など）の行の検査。意匠の名前・意匠の JSON・一緒に使えない項目（面が字と別に動いてずれるもの）"""
    lay = item["layout"]
    names = _parts.design_names(lay)
    dn = item.get(lay)
    if dn is None:
        raise LookError(f"direction: 行{n} は layout: {lay} ですが、意匠の名前（{lay}: <名前>）がありません（使える名前：{', '.join(names) or 'なし'}）")
    if dn not in names:
        raise LookError(f"direction: 行{n} の {lay} '{dn}' は未対応です（使える名前：{', '.join(names) or 'なし'}）")
    import kinetic_layout   # 遅延 import（PIL・numpy を使う）

    try:
        kinetic_layout.load_design(lay, dn)
    except kinetic_layout.DesignError as e:
        raise LookError(f"direction: 行{n}: {e}")
    ent = item.get("entrance", "cut")
    if ent in ("stamp", "scatter"):
        raise LookError(f"direction: 行{n} の layout: {lay} は入り {ent} と一緒に使えません（{ent} は判子の枠・字の乱れを行を組むときに決める。面と重なる）")
    if item.get("hold") == "carry":
        raise LookError(f"direction: 行{n} の layout: {lay} は hold: carry と一緒に使えません（字だけが動いて、面が付いて行かない）")
    if item.get("align_to_prev"):
        raise LookError(f"direction: 行{n} の align_to_prev は layout: center の行だけに書けます（書いたのは {lay}）")
    if kinetic_layout.uses_vertical(lay, dn) and ent not in VERTICAL_ENTRANCES:
        raise LookError(f"direction: 行{n} の {lay} '{dn}' は縦組みの字形を使いますが、入り '{ent}' は縦組みでは使えません"
                        f"（使える入り: {', '.join(VERTICAL_ENTRANCES)}）")


def validate_direction(direction, n_lines, vdefaults, theme=None):
    """direction の中身の検査（書き間違いを黙って既定値に戻さない）。未知の項目・存在しない声は LookError で止める。
    vdefaults は voice_defaults の結果（テーマ・direction の voices の和）"""
    for k in direction:
        if k not in DIRECTION_TOP_KEYS and not str(k).startswith("_"):
            raise LookError(f"direction: 未知の最上位の項目 '{k}' があります（{', '.join(sorted(DIRECTION_TOP_KEYS))}）")
    by_line = parse_line_keys(direction.get("lines", {}), n_lines)
    hidden = hidden_lines(by_line)
    _validate_hidden(hidden, by_line, n_lines)
    for n, item in sorted(by_line.items()):
        v = item.get("voice")
        if v is not None and v not in vdefaults:
            raise LookError(f"direction: 行{n} の声 '{v}' が voices にありません（{', '.join(sorted(vdefaults)) or 'なし'}）")
        look_keys = [k for k in ("role", "palette", "accent", "max_px", "tracking", "min_px", "break_after", "accent_rows", "row_roles", "row_lengths", "clear_cap", "align_to_prev", "text_left", "text_top", "turn", "turn_head") if k in item]
        if look_keys and theme is None:
            raise LookError(f"direction: 行{n} に見た目の項目（{', '.join(look_keys)}）がありますが、テーマが指定されていません"
                            f"（direction の look か --look）")
        if theme is not None:
            if item.get("role") is not None and item["role"] not in theme["fonts"]:
                raise LookError(f"direction: 行{n} の role '{item['role']}' がテーマの fonts にありません")
            if item.get("palette") is not None and item["palette"] not in theme["palettes"]:
                raise LookError(f"direction: 行{n} の palette '{item['palette']}' がテーマの palettes にありません")
            if item.get("accent") == "glow" and "glow" not in (theme.get("parts") or {}):
                raise LookError(f"direction: 行{n} は accent: glow ですが、テーマに parts.glow がありません")
        if (item.get("accent") == "rows") != (item.get("accent_rows") is not None):
            raise LookError(f"direction: 行{n} の accent_rows は accent: rows の行だけに書けます（accent: rows には accent_rows の指定が要ります）")
        if item.get("karaoke_cap") is not None and item.get("entrance") != "karaoke":
            raise LookError(f"direction: 行{n} の karaoke_cap は entrance: karaoke の行だけに書けます")
        if item.get("karaoke_at") is not None and item.get("entrance") != "karaoke":
            raise LookError(f"direction: 行{n} の karaoke_at は entrance: karaoke の行だけに書けます")
        if item.get("align_to_prev"):
            if n == 1:
                raise LookError("direction: 行1 の align_to_prev は、前の行が無いので使えません")
            if item.get("layout") is not None and item["layout"] != "center":
                raise LookError(f"direction: 行{n} の align_to_prev は layout: center の行だけに書けます（書いたのは {item['layout']}）")
        if item.get("row_lengths") is not None:
            if item.get("break_after") is not None:
                raise LookError(f"direction: 行{n} の row_lengths は break_after と一緒に書けません（段の切り方は片方だけ）")
            if item.get("layout") == "vertical":
                raise LookError(f"direction: 行{n} の row_lengths は横組みの行だけに書けます（縦組みの段は break_after と自動の組版で決まる）")
        if item.get("row_words") is not None:
            if item.get("break_after") is not None or item.get("row_lengths") is not None:
                raise LookError(f"direction: 行{n} の row_words は break_after・row_lengths と一緒に書けません（段の切り方は1つだけ）")
            if item.get("layout") == "vertical":
                raise LookError(f"direction: 行{n} の row_words は横組みの行だけに書けます（縦組みの段は break_after と自動の組版で決まる）")
        for tk_ in ("text_left", "text_top"):
            if item.get(tk_) is not None:
                if item.get("layout") not in (None, "center"):
                    raise LookError(f"direction: 行{n} の {tk_} は layout: center（または layout を書かない）の横組みの行だけに書けます（書いたのは {item.get('layout')}）")
                if item.get("align_to_prev"):
                    raise LookError(f"direction: 行{n} の {tk_} は align_to_prev と一緒に書けません（align_to_prev は位置を後から動かす）")
                if item.get("scene") is not None:
                    raise LookError(f"direction: 行{n} の {tk_} は scene と一緒に書けません（scene が置き場を決める）")
                ent_tp = item.get("entrance", "cut")
                if (ent_tp not in TEXT_POS_ENTRANCES_OK and not _is_w6_enter(ent_tp)) or (ent_tp == "karaoke" and item.get("karaoke_land")):
                    raise LookError(f"direction: 行{n} の {tk_} は入り {ent_tp}{'（karaoke_land 付き）' if ent_tp == 'karaoke' else ''} と一緒に書けません"
                                    f"（字の大きさ・傾き・並びを動かす旧来の入りは、行の頭の x・1段目の y が入りの間そろわない。"
                                    f"一緒に書ける旧来の入り: {', '.join(TEXT_POS_ENTRANCES_OK)}。W6 の入り（登録表の enter の意匠の名前）は書けます。"
                                    f"W6 の入りは、入りの最後のコマで行の頭が戻るかを書き出しのときに確かめます（±1px）。どちらかを外してください）")
        if (item.get("turn") is None) != (item.get("turn_head") is None):
            raise LookError(f"direction: 行{n} の turn と turn_head は両方そろえて書いてください（turn＝倒す向き、turn_head＝全段の頭の y）")
        if item.get("turn") is not None:
            if item.get("layout") not in (None, "center"):
                raise LookError(f"direction: 行{n} の turn は layout: center（または layout を書かない）の横組みの行だけに書けます（書いたのは {item.get('layout')}）")
            if item.get("entrance") not in (None, "cut"):
                raise LookError(f"direction: 行{n} の turn は入り cut の行だけに書けます（書いたのは {item.get('entrance')}。倒した行は入りの動きを持たない）")
            for bad_ in ("text_left", "text_top", "text_y", "row_reveal", "treat", "row_roles", "align_to_prev", "scene", "karaoke_at", "bouten"):
                if item.get(bad_) is not None:
                    raise LookError(f"direction: 行{n} の turn は {bad_} と一緒に書けません（倒した行の位置は x＝画面の中央・頭の y＝turn_head で決まる。字の加工・段の書体・段の出し方は倒した行を通らない）。どちらかを外してください")
            if item.get("accent") == "glow":
                raise LookError(f"direction: 行{n} の turn は accent: glow と一緒に書けません（光は倒した行に回らない）。どちらかを外してください")
        if item.get("text_top") is not None and item.get("text_y") is not None:
            raise LookError(f"direction: 行{n} の text_top は text_y と一緒に書けません（1段目の y の決め方は1つだけ。text_y は塊の中心、text_top は1段目の上端）。どちらかを外してください")
        if item.get("row_reveal") is not None:
            lay_rr = item.get("layout")
            if lay_rr == "vertical" or lay_rr in _parts.PRINCIPLES:
                raise LookError(f"direction: 行{n} の row_reveal は横組みの行だけに書けます（書いたのは layout: {lay_rr}。段は後から組み直される）")
            if item.get("entrance") not in (None, "cut"):
                raise LookError(f"direction: 行{n} の row_reveal は入り cut の行だけに書けます（書いたのは {item.get('entrance')}。karaoke・W6 の動きと時刻の規則が重なる）")
            for bad_ in ("scene", "reveal", "break_after", "row_lengths"):
                if item.get(bad_) is not None:
                    raise LookError(f"direction: 行{n} の row_reveal は {bad_} と一緒に書けません（段の番号・出し方が重なる）")
            if item.get("accent") == "glow":
                raise LookError(f"direction: 行{n} の row_reveal は accent: glow と一緒に書けません（光は行ぜんたいの字から1枚で作るので、隠した段の光が先に出る）。どちらかを外してください")
            if item.get("treat") is not None:
                import kinetic_treat   # 遅延 import（PIL・numpy を使う）

                mk_ = kinetic_treat.pick(kinetic_treat.resolve(item["treat"]), "mark")
                if mk_ is not None:
                    raise LookError(f"direction: 行{n} の row_reveal は treat '{mk_['full']}'（mark の原理）と一緒に書けません（線や帯は行・段の矩形に引くので、隠した段にも先に出る）。どちらかを外してください")
        if item.get("row_roles") is not None:
            if item.get("layout") not in ("vertical", "center", None):
                raise LookError(f"direction: 行{n} の row_roles は layout: vertical か layout: center（または layout を書かない）の行だけに書けます（書いたのは {item.get('layout')}）")
            if item.get("scene") is not None:
                raise LookError(f"direction: 行{n} の row_roles は scene と一緒に書けません（scene は語ごとに行列で描く。段の書体を通らない）")
            if theme is not None:
                bad = [r for r in item["row_roles"].values() if r not in theme["fonts"]]
                if bad:
                    raise LookError(f"direction: 行{n} の row_roles の役 '{bad[0]}' がテーマの fonts にありません")
            if item.get("layout") in ("center", None):
                # 横組みの段の書体：光・加工は行の書体で作られ、段の書体と食い違う。描き方は直さず、使えない形にする（縦組みの既存の使い方は対象外）
                if item.get("accent") == "glow":
                    raise LookError(f"direction: 行{n} の row_roles（横組み）は accent: glow と一緒に書けません（光は行の書体で作るので、段の書体と食い違う）。どちらかを外してください")
                if item.get("treat") is not None:
                    raise LookError(f"direction: 行{n} の row_roles（横組み）は treat と一緒に書けません（加工は行の書体で作るので、段の書体と食い違う）。どちらかを外してください")
                if theme is not None:
                    roles_rr = [item.get("role") or (vdefaults.get(item.get("voice")) or {}).get("role") or theme.get("default_role")] + list(item["row_roles"].values())
                    for r_ in roles_rr:
                        spec_ = theme["fonts"].get(r_) or {}
                        for key_ in ("thicken", "layer_outline"):
                            if spec_.get(key_):
                                raise LookError(f"direction: 行{n} の row_roles（横組み）は、役 '{r_}' の {key_}（縁で太らせる・層の縁）と一緒に書けません（縁は行の書体で作るので、段の書体と食い違う）。役を替えるか row_roles を外してください")
        if item.get("trans_sec") is not None and item.get("trans") is None:
            raise LookError(f"direction: 行{n} の trans_sec は trans を書いた行だけに書けます")
        if item.get("trans_seed") is not None and item.get("trans") is None:
            raise LookError(f"direction: 行{n} の trans_seed は trans を書いた行だけに書けます")
        if item.get("trans") is not None:
            _check_trans_item(n, item, by_line, hidden, theme)
        lay_ = item.get("layout")
        for pr_ in _parts.PRINCIPLES:
            if item.get(pr_) is not None and lay_ != pr_:
                raise LookError(f"direction: 行{n} の {pr_}（意匠の名前）は layout: {pr_} の行だけに書けます（書いたのは layout: {lay_}）")
        if lay_ in _parts.PRINCIPLES:
            _check_layout_design(n, item, theme)
        if item.get("treat") is not None:
            import kinetic_treat   # 遅延 import（PIL・numpy を使う）

            kinetic_treat.check_line(n, item, theme)
        if item.get("decor") is not None:
            import kinetic_parts   # 名前の表（登録表）。定数だけで kinetic_fx を読み込まない

            if item["decor"] not in kinetic_parts.names("decor", direction=True):
                raise LookError(f"direction: 行{n} の decor '{item['decor']}' は未対応です（{', '.join(kinetic_parts.names('decor', direction=True))}）")
        if item.get("scene") is not None:
            import kinetic_parts   # 名前の表（登録表）

            if item["scene"] not in kinetic_parts.names("scene", direction=True):
                raise LookError(f"direction: 行{n} の scene（動きつき構図・立体・紙の変形）'{item['scene']}' は未対応です（{', '.join(kinetic_parts.names('scene', direction=True))}）")
            for bad_ in ("treat", "hold", "karaoke_at", "bouten", "ink", "carry", "col_lengths", "max_col_chars", "trans"):
                if item.get(bad_) is not None:
                    raise LookError(f"direction: 行{n} の scene は行の項目 {bad_} と一緒に使えません（scene の行は語ごとに行列で描く。字ごとの描き方・つなぎを通らない）")
            if item.get("layout") not in (None, "center"):
                raise LookError(f"direction: 行{n} の scene は構図 layout と一緒に使えません（書いたのは {item.get('layout')}。scene が置き場を決める）")
            if item.get("entrance") not in (None, "cut"):
                raise LookError(f"direction: 行{n} の scene は入り entrance と一緒に使えません（書いたのは {item.get('entrance')}。scene が出方を決める）")
            if item.get("exit") not in (None, "swap", "fade"):
                raise LookError(f"direction: 行{n} の scene は退場 exit と一緒に使えません（書いたのは {item.get('exit')}。scene が消え方を決める）")
        for key_, grp_, what_ in (("camera", "cam", "カメラ（画面全体）"), ("bgfx", "bg", "背景の絵")):
            if item.get(key_) is not None:
                import kinetic_parts   # 名前の表（登録表）

                if item[key_] not in kinetic_parts.names(grp_, direction=True):
                    raise LookError(f"direction: 行{n} の {key_}（{what_}）'{item[key_]}' は未対応です（{', '.join(kinetic_parts.names(grp_, direction=True))}）")
        if item.get("col_lengths") is not None:
            cl_ = item["col_lengths"]
            if item.get("layout") != "vertical":
                raise LookError(f"direction: 行{n} の col_lengths は layout: vertical の行だけに書けます")
            if not isinstance(cl_, list) or not cl_ or any(isinstance(x, bool) or not isinstance(x, int) or x < 1 for x in cl_):
                raise LookError(f"direction: 行{n} の col_lengths は、1 以上の整数の配列（列ごとの字数）で書いてください")
            if item.get("break_after") is not None or item.get("keep_rows"):
                raise LookError(f"direction: 行{n} の col_lengths は break_after・keep_rows と一緒に書けません（列の切り方は1つだけ）")
        if item.get("max_col_chars") is not None and item.get("layout") != "vertical":
            raise LookError(f"direction: 行{n} の max_col_chars は layout: vertical の行だけに書けます")
        if item.get("layout") == "vertical":
            if item.get("entrance", "cut") not in VERTICAL_ENTRANCES:
                raise LookError(f"direction: 行{n} は縦組みですが、入り '{item.get('entrance')}' は縦組みでは使えません"
                                f"（使える入り: {', '.join(VERTICAL_ENTRANCES)}）。横向きの動き・slam は止めました")
        for hk in ("hold_amp", "hold_hz"):
            if item.get(hk) is not None:
                v_ = item[hk]
                lo, hi = (0.0, HOLD_AMP_MAX) if hk == "hold_amp" else HOLD_HZ_RANGE
                if item.get("hold") != "breathe":
                    raise LookError(f"direction: 行{n} の {hk} は hold: breathe の行だけに書けます")
                if isinstance(v_, bool) or not isinstance(v_, (int, float)) or not math.isfinite(v_) or not lo < v_ <= hi:
                    raise LookError(f"direction: 行{n} の {hk} は {lo:g} より大きく {hi:g} 以下の数値で書いてください")
        if item.get("hold_beat") is not None:
            hb_ = item["hold_beat"]
            if not isinstance(hb_, str) or hb_ not in HOLD_BEAT_VALUES:
                raise LookError(f"direction: 行{n} の hold_beat は {', '.join(HOLD_BEAT_VALUES)} のどれか（文字列）で書いてください")
            if direction.get("hold_grid") is None:
                raise LookError(f"direction: 行{n} の hold_beat は最上位の hold_grid を書いたときだけ書けます")
            import kinetic_motion as km_   # 遅延 import
            import kinetic_motion_p as kmp_

            if not km_.is_motion("hold", item.get("hold")):
                raise LookError(f"direction: 行{n} の hold_beat は W6 の保持（意匠の名前）の行だけに書けます（旧来の heartbeat・breathe などには効かない）")
            d_ = km_.load_design("hold", item["hold"])
            if not kmp_.reads_beat(d_["principle"], d_["params"]):
                raise LookError(f"direction: 行{n} の保持 '{item['hold']}' は拍を読まないので hold_beat は書けません（効かない組み合わせは止める）")
            if kmp_.beat_reading(d_["principle"], d_["params"]) == "speed" and hb_ != "1":
                raise LookError(f"direction: 行{n} の保持 '{item['hold']}' は拍の速さだけを読み、位相を読まないので hold_beat は \"1\" しか書けません（P0・P1 は画が同じになり効かない）")
        if item.get("soak") is not None:
            _check_soak(item["soak"], f"行{n}")
            if theme is None:
                raise LookError(f"direction: 行{n} の soak はテーマを使う曲でだけ使えます（紙の地かを配色から検査する）")
            if item.get("hold") is not None:
                raise LookError(f"direction: 行{n} の soak は hold と一緒に書けません（暈が動かない字の周りで、字だけが動く）")
        if (item.get("hold") == "carry") != (item.get("carry") is not None):
            raise LookError(f"direction: 行{n} の carry は hold: carry の行だけに書けます（hold: carry には carry の指定が要ります）")
        if item.get("hold") == "carry":
            if theme is None:
                raise LookError(f"direction: 行{n} の hold: carry はテーマを使う曲でだけ使えます（動いた後の余白の検査をテーマ使用時の検査と同じ経路で行う。stack と同じ扱い）")
            if item.get("entrance", "cut") in ("mask", "stamp", "slash"):
                raise LookError(f"direction: 行{n} の hold: carry は entrance: {item.get('entrance', 'cut')} と一緒に使えません（切り抜き・枠・斜線が動く前の位置に残る）")
            if "px_s" not in item["carry"] and item.get("layout") != "vertical":
                raise LookError(f"direction: 行{n} の carry を段ごとに書けるのは layout: vertical の行だけです")
        if item.get("ink") is not None and item.get("entrance") == "karaoke":
            raise LookError(f"direction: 行{n} の ink（読み字の質感）は karaoke の行には掛けません（未点灯の濃さの基準が崩れる）")
        if item.get("entrance") == "karaoke":
            if theme is None:
                raise LookError(f"direction: 行{n} の entrance karaoke はテーマを使う曲でだけ使えます（未点灯の色をテーマの配色から決めます）")
            if direction.get("karaoke") is None:
                raise LookError(f"direction: 行{n} は entrance: karaoke ですが、最上位に karaoke の指定がありません")
        if item.get("impact") is not None:
            if item.get("entrance") != "slam":
                raise LookError(f"direction: 行{n} の impact は entrance: slam の行だけに書けます")
            if item["impact"] not in (direction.get("impacts") or {}):
                raise LookError(f"direction: 行{n} の impact '{item['impact']}' が impacts にありません"
                                f"（{', '.join(sorted(direction.get('impacts') or {})) or 'impacts なし'}）")
    _validate_stage3(direction, by_line, theme)
    if "blank_marks" in direction and not isinstance(direction["blank_marks"], bool):
        raise LookError("direction: blank_marks は true か false で書いてください（true＝線・枠・カーソルだけで字の無いコマも空白の検査で空と数える。書かない曲は従来どおり数えない）")
    if "hold_grid" in direction:        # null も検査に通す（黙って効かなくしない）
        _validate_hold_grid(direction["hold_grid"])
        if not any(it_.get("hold_beat") is not None for it_ in by_line.values()):
            raise LookError("direction: hold_grid を書いたのに hold_beat を書いた行がありません（効かない項目は止める）")
    if "latin_row_chars" in direction:
        v_ = direction["latin_row_chars"]
        if isinstance(v_, bool) or not isinstance(v_, int) or not LATIN_ROW_CHARS_RANGE[0] <= v_ <= LATIN_ROW_CHARS_RANGE[1]:
            raise LookError(f"direction: latin_row_chars は {LATIN_ROW_CHARS_RANGE[0]}〜{LATIN_ROW_CHARS_RANGE[1]} の整数で書いてください（英語の行の1段の字数の上限）")
    if "safe_area" in direction:        # null も検査に通す（黙って効かなくしない）
        if theme is None:
            raise LookError("direction: safe_area はテーマを使う曲でだけ使えます（検査はテーマの経路の描画器で行う）")
        _validate_safe_area(direction["safe_area"])
        if isinstance(direction["safe_area"], dict) and "exit" in direction["safe_area"]:
            # S2-D0b：退場の間の記録は、残した列（stack）・右へ送る page（axis: "x"）では、ほかの読み字の箱を数えられない
            pg_ = direction.get("page")
            if direction.get("stack") is not None or (isinstance(pg_, dict) and pg_.get("axis", "x") == "x"):
                raise LookError('direction: safe_area.exit は stack・page（axis: "x"）と一緒に書けません（退場する字が重なる相手の箱を数えられない）')
    if direction.get("stack") is not None:
        _validate_stack(direction["stack"], n_lines, by_line, theme)
    if direction.get("page") is not None:
        _validate_page(direction["page"], n_lines, by_line, direction, theme)
    if direction.get("points") is not None:
        import kinetic_points   # 遅延 import

        kinetic_points.validate_points(direction["points"], n_lines, theme, hidden=hidden)
    if direction.get("halftone") is not None:
        import kinetic_points   # 遅延 import

        if theme is None:
            raise LookError("direction: halftone はテーマ（look）を使う曲でだけ使えます（色をテーマの points_color から取ります）")
        kinetic_points.validate_halftone(direction["halftone"], n_lines)
    vt = direction.get("vertical")
    if vt is not None:
        if not isinstance(vt, dict) or not vt or not set(vt) <= VERTICAL_KEYS:
            raise LookError(f'direction: vertical は {{"height": px, "top": px, "kana_shift": 割合}} の形で書いてください（使える項目: {", ".join(sorted(VERTICAL_KEYS))}）')
        for k, v in vt.items():
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise LookError(f"direction: vertical.{k} は数値で書いてください")
        ks = vt.get("kana_shift", 0)
        if not 0 <= ks <= 0.3:
            raise LookError("direction: vertical.kana_shift は 0〜0.3（字の大きさの割合）で書いてください")
        import kinetic_vertical   # 遅延 import（組版の既定値と同じ1か所を使う）

        top, height = vt.get("top", kinetic_vertical.DEFAULT_TOP), vt.get("height", kinetic_vertical.DEFAULT_H)
        if height < 300 or top < 70 or top + height > 1850:
            raise LookError(f"direction: vertical の範囲（top {top}・height {height}）が画面に収まりません（height 300 以上、top 70 以上、top+height 1850 以下）")
    if theme is not None:
        for voice, spec in vdefaults.items():
            if spec.get("role") is not None and spec["role"] not in theme["fonts"]:
                raise LookError(f"direction: 声 '{voice}' の role '{spec['role']}' がテーマの fonts にありません")
            if spec.get("palette") is not None and spec["palette"] not in theme["palettes"]:
                raise LookError(f"direction: 声 '{voice}' の palette '{spec['palette']}' がテーマの palettes にありません")
    elif any((spec or {}).get("role") or (spec or {}).get("palette") for spec in vdefaults.values()):
        raise LookError("direction: 声に role・palette がありますが、テーマが指定されていません")
    kw = direction.get("key_word")
    if kw is not None:
        if (not isinstance(kw, dict) or not isinstance(kw.get("from_line"), int)
                or not 1 <= kw["from_line"] <= n_lines or kw.get("rule") != "first_bracket"):
            raise LookError('direction: key_word は {"from_line": 行番号, "rule": "first_bracket"} の形で書いてください')
        if kw["from_line"] in hidden:
            raise LookError(f"direction: key_word.from_line の行{kw['from_line']} は hidden（字幕に出さない行）なので、差し色の語の取り出し元にできません")
    if direction.get("backdrops") is not None:
        import kinetic_backdrop   # 遅延 import

        if theme is None:
            raise LookError("direction: backdrops がありますが、テーマが指定されていません")
        kinetic_backdrop.validate(direction["backdrops"], n_lines, LookError)
    if direction.get("light_bands") is not None:
        import kinetic_lightband   # 遅延 import

        if theme is None:
            raise LookError("direction: light_bands がありますが、テーマが指定されていません")
        kinetic_lightband.validate(direction["light_bands"], n_lines, LookError, hidden)
    trs = direction.get("bg_transitions", [])
    if not isinstance(trs, list):
        raise LookError("direction: bg_transitions は配列で書いてください")
    for i, tr in enumerate(trs):
        where = f"bg_transitions[{i}]"
        if not isinstance(tr, dict) or not (set(tr) <= {"from", "to", "start", "after_line", "seconds", "until_line"}):
            raise LookError(f"direction: {where} に未知の項目があります（from・to・start|after_line・seconds|until_line）")
        if theme is None:
            raise LookError(f"direction: {where} がありますが、テーマが指定されていません")
        for key in ("from", "to"):
            if tr.get(key) not in theme["palettes"]:
                raise LookError(f"direction: {where}.{key} '{tr.get(key)}' がテーマの palettes にありません")
        if ("start" in tr) == ("after_line" in tr):
            raise LookError(f"direction: {where} は start（秒）か after_line（行番号）のどちらか1つを書いてください")
        if ("seconds" in tr) == ("until_line" in tr):
            raise LookError(f"direction: {where} は seconds（秒）か until_line（行番号）のどちらか1つを書いてください")
        for key in ("after_line", "until_line"):
            if key in tr and not (isinstance(tr[key], int) and 1 <= tr[key] <= n_lines):
                raise LookError(f"direction: {where}.{key} が行番号（1〜{n_lines}）ではありません")
        if tr.get("after_line") in hidden:
            raise LookError(f"direction: {where}.after_line は字幕に出さない行（hidden）です。行の表示の終わりが無いので意味が決まりません（start か until_line を使うか、字幕に出す行を指してください）")
        for key in ("start", "seconds"):
            if key in tr and (isinstance(tr[key], bool) or not isinstance(tr[key], (int, float)) or tr[key] < 0):
                raise LookError(f"direction: {where}.{key} は 0 以上の数値で書いてください")


def _validate_stage3(direction, by_line, theme):
    """段3の最上位の項目と、slam の使い方の検査（impacts のある曲だけ。無い曲は今までと同じ）"""
    impacts = direction.get("impacts")
    if impacts is not None:
        if not isinstance(impacts, dict) or not impacts:
            raise LookError("direction: impacts は {名前: {...}} の形で書いてください")
        for name, spec in impacts.items():
            if not isinstance(spec, dict) or not set(IMPACT_KEYS) <= set(spec) <= set(IMPACT_KEYS) | set(IMPACT_OPTIONAL_KEYS):
                raise LookError(f"direction: impacts.{name} は {', '.join(IMPACT_KEYS)} の全部（と任意の {', '.join(IMPACT_OPTIONAL_KEYS)}）を書いてください"
                                f"（足りない・余分な項目があります）")
            if spec.get("ease", "linear") not in IMPACT_EASES:
                raise LookError(f"direction: impacts.{name}.ease は {', '.join(IMPACT_EASES)} のどちらかで書いてください")
            for key, val in spec.items():
                if key in IMPACT_OPTIONAL_KEYS:
                    continue
                if isinstance(val, bool) or not isinstance(val, (int, float)) or val < 0:
                    raise LookError(f"direction: impacts.{name}.{key} は 0 以上の数値で書いてください")
            if not isinstance(spec["land_frames"], int) or not 1 <= spec["land_frames"] <= 5:
                raise LookError(f"direction: impacts.{name}.land_frames は 1〜5 の整数で書いてください（入りは 6 フレーム）")
            if not 0 < spec["undershoot"] <= 1 or spec["overshoot"] < 1:
                raise LookError(f"direction: impacts.{name} の overshoot は 1 以上、undershoot は 0 より大きく 1 以下で書いてください")
        slam_rows = [n for n, it in by_line.items() if it.get("entrance") == "slam"]
        if len(slam_rows) > SLAM_MAX_LINES:
            raise LookError(f"direction: slam の行が {len(slam_rows)} 行あります（上限 {SLAM_MAX_LINES}）。叩きが常態化するので止めました")
        sv = direction.get("slam_voice")
        if slam_rows and sv is None:
            raise LookError("direction: slam の行がありますが、slam を使える声（最上位の slam_voice）が書かれていません")
        if sv is not None:
            names = [sv] if isinstance(sv, str) else sv
            if not isinstance(names, list) or not names or not all(isinstance(x, str) for x in names):
                raise LookError("direction: slam_voice は声の名前（文字列）か、その配列で書いてください")
            for n in slam_rows:
                if by_line[n].get("voice") not in names:
                    raise LookError(f"direction: 行{n} は slam ですが、声が slam_voice（{', '.join(names)}）ではありません"
                                    f"（slam は指定した声の行だけ）")
    elif direction.get("slam_voice") is not None:
        raise LookError("direction: slam_voice がありますが、impacts がありません")
    kd = direction.get("karaoke")
    if kd is not None:
        if not isinstance(kd, dict) or not set(kd) <= KARAOKE_KEYS:
            raise LookError(f"direction: karaoke は {', '.join(sorted(KARAOKE_KEYS))} の項目で書いてください")
        for key in ("unlit_opacity", "light_frames", "min_match", "min_cover"):
            if key not in kd:
                raise LookError(f"direction: karaoke.{key} がありません")
        if not (isinstance(kd["unlit_opacity"], (int, float)) and not isinstance(kd["unlit_opacity"], bool)
                and 0 < kd["unlit_opacity"] <= 1):
            raise LookError("direction: karaoke.unlit_opacity は 0 より大きく 1 以下の数値で書いてください")
        if isinstance(kd["light_frames"], bool) or not isinstance(kd["light_frames"], int) or kd["light_frames"] < 1:
            raise LookError("direction: karaoke.light_frames は 1 以上の整数で書いてください")
        for key in ("min_match", "min_cover"):
            if isinstance(kd[key], bool) or not isinstance(kd[key], (int, float)) or not 0 <= kd[key] <= 1:
                raise LookError(f"direction: karaoke.{key} は 0〜1 の数値で書いてください")
        if kd.get("keyword_unlit", "text") != "text":
            raise LookError("direction: karaoke.keyword_unlit は text だけです")
    _validate_counter_top(direction, by_line)
    _validate_interludes(direction, hidden_lines(by_line))


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _validate_counter_top(direction, by_line):
    """最上位の counter（appear・voices）と、行の counter を使うときの前提"""
    cd = direction.get("counter")
    uses_rows = any("counter" in it for it in by_line.values())
    if cd is None:
        if uses_rows:
            raise LookError("direction: 行に counter がありますが、最上位の counter（voices）がありません")
        return
    if not isinstance(cd, dict) or not set(cd) <= COUNTER_TOP_KEYS:
        raise LookError(f"direction: counter は {', '.join(sorted(COUNTER_TOP_KEYS))} の項目を持つ辞書で書いてください")
    vs = cd.get("voices")
    names = [vs] if isinstance(vs, str) else vs
    if not isinstance(names, list) or not names or not all(isinstance(x, str) for x in names):
        raise LookError("direction: counter.voices は声の名前（文字列）か、その配列で書いてください"
                        "（カウンターが出てよい声。それ以外の声の行は消える・出ない）")
    appear = cd.get("appear", [])
    if not isinstance(appear, list):
        raise LookError("direction: counter.appear は配列で書いてください")
    for i, ap in enumerate(appear):
        where = f"counter.appear[{i}]"
        if not isinstance(ap, dict) or not set(ap) <= APPEAR_KEYS:
            raise LookError(f"direction: {where} は {', '.join(sorted(APPEAR_KEYS))} の項目で書いてください")
        if ("at" in ap) == ("after_line" in ap):
            raise LookError(f"direction: {where} は at（秒）か after_line＋until_line（行）のどちらか1つで書いてください")
        if "at" in ap and (not _num(ap["at"]) or ap["at"] < 0):
            raise LookError(f"direction: {where}.at は 0 以上の秒で書いてください")
        if "after_line" in ap:
            if "until_line" not in ap:
                raise LookError(f"direction: {where} は after_line と until_line を両方書いてください")
            n = direction.get("n_lines")
            for key in ("after_line", "until_line"):
                if not (isinstance(ap[key], int) and not isinstance(ap[key], bool) and 1 <= ap[key] <= n):
                    raise LookError(f"direction: {where}.{key} が行番号（1〜{n}）ではありません")
            if ap["after_line"] in hidden_lines(by_line):
                raise LookError(f"direction: {where}.after_line は字幕に出さない行（hidden）です。行の表示の終わりが無いので意味が決まりません（until_line は hidden の行でも使えます）")
            if ap["until_line"] <= ap["after_line"]:
                raise LookError(f"direction: {where} は until_line が after_line より後の行でなければなりません（空の区間）")
        if "at_fraction" in ap and (not _num(ap["at_fraction"]) or not 0 <= ap["at_fraction"] <= 1):
            raise LookError(f"direction: {where}.at_fraction は 0〜1 で書いてください")
        if isinstance(ap.get("count"), bool) or not isinstance(ap.get("count"), int) or ap["count"] < 1:
            raise LookError(f"direction: {where}.count は 1 以上の整数で書いてください")
        if ap.get("rate", "per_onset") != "per_onset":
            raise LookError(f"direction: {where}.rate は per_onset だけです（単語の無い区間は beats のオンセットで増やす）")


def _validate_interludes(direction, hidden=frozenset()):
    il = direction.get("interludes")
    if il is None:
        return
    if not isinstance(il, list):
        raise LookError("direction: interludes は配列で書いてください")
    n = direction.get("n_lines")
    for i, it in enumerate(il):
        where = f"interludes[{i}]"
        if not isinstance(it, dict) or not set(it) <= INTERLUDE_KEYS:
            raise LookError(f"direction: {where} は {', '.join(sorted(INTERLUDE_KEYS))} の項目で書いてください")
        if it.get("kind", "duotone") not in INTERLUDE_KINDS:
            raise LookError(f"direction: {where}.kind は {', '.join(INTERLUDE_KINDS)} だけです")
        if ("start" in it) == ("after_line" in it):
            raise LookError(f"direction: {where} は start（秒）か after_line（行）のどちらか1つを書いてください")
        ends = [k for k in ("end", "until_line", "until") if k in it]
        if len(ends) != 1:
            raise LookError(f"direction: {where} は end（秒）・until_line（行）・until（\"end\"＝曲末）のどれか1つを書いてください")
        for key in ("start", "end"):
            if key in it and (not _num(it[key]) or it[key] < 0):
                raise LookError(f"direction: {where}.{key} は 0 以上の秒で書いてください")
        for key in ("after_line", "until_line"):
            if key in it and not (isinstance(it[key], int) and not isinstance(it[key], bool) and 1 <= it[key] <= n):
                raise LookError(f"direction: {where}.{key} が行番号（1〜{n}）ではありません")
        if it.get("after_line") in hidden:
            raise LookError(f"direction: {where}.after_line は字幕に出さない行（hidden）です。行の表示の終わりが無いので意味が決まりません")
        if "until" in it and it["until"] != "end":
            raise LookError(f'direction: {where}.until は "end"（曲末）だけです')
        if "zoom_peak" in it and (not _num(it["zoom_peak"]) or not 1.0 <= it["zoom_peak"] <= 1.2):
            raise LookError(f"direction: {where}.zoom_peak は 1.0〜1.2 で書いてください（区間の中点で最大になる往復の寄り）")
        zr = it.get("zoom_ramp")
        if zr is not None and (not isinstance(zr, dict) or set(zr) != {"to", "seconds"} or not _num(zr["to"])
                               or not 1.0 <= zr["to"] <= 1.2 or not _num(zr["seconds"]) or zr["seconds"] <= 0):
            raise LookError(f"direction: {where}.zoom_ramp は {{to: 1.0〜1.2, seconds: 正の数}} で書いてください")
        if "zoom_peak" in it and zr is not None:
            raise LookError(f"direction: {where} は zoom_peak か zoom_ramp のどちらか1つにしてください")


# ---------------------------------------------------------------------------
# 色の比（コントラスト）。式はここ1か所（未点灯・glow・カウンター・レポート・検査のすべてがこれを使う）

def _rgb(c):
    if isinstance(c, str):
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(c)


def _rel_lum(c):
    def lin(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = _rgb(c)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(fg, bg):
    """WCAG 2.x のコントラスト比（1〜21）。色は '#RRGGBB' か (r, g, b)"""
    a, b = _rel_lum(fg), _rel_lum(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def over(fg, bg, a):
    """背景 bg の上に、不透明度 a で fg を重ねた色（8 ビットに丸める）"""
    f, b = _rgb(fg), _rgb(bg)
    return tuple(int(round(b[i] + (f[i] - b[i]) * a)) for i in range(3))


def worst_sign(fg, bg):
    """紙の微粒子（各チャンネル ±n）のうち、比が下がる側の向き。文字（fg）のほうへ背景が寄る側。
    文字が背景より明るい（暗い地）なら +1、暗い（明るい地）なら −1。同じ明るさなら +1（今までの値）"""
    return 1 if _rel_lum(fg) >= _rel_lum(bg) else -1


def worst_bg(fg, bg, a=1.0, n=10):
    """最悪の背景の色：紙の微粒子で比が下がる側（worst_sign）に ±n ずらした背景。暗い地では今までと同じ bg+n"""
    return lift(bg, n * worst_sign(fg, bg))


def worst_contrast(fg, bg, a):
    """最悪の背景に対する比の定義：contrast(over(fg, bg, a), worst_bg(fg, bg, a))。
    文字（バッジ）は名目の背景 bg の上で重ね、比べる背景は紙の微粒子で比が下がる側（暗い地は +10、明るい地は −10）にずれた背景"""
    return contrast(over(fg, bg, a), worst_bg(fg, bg, a))


def lift(bg, n=10):
    """紙の微粒子で各チャンネルを n ずらした背景（n が負なら暗くなる側。0〜255 に収める）"""
    return tuple(min(max(c + n, 0), 255) for c in _rgb(bg))


def is_light_palette(pal):
    """明るい地（背景が文字より明るい）の配色の組か"""
    return _rel_lum(pal["bg"]) > _rel_lum(pal["text"])


def load_direction(cache_dir):
    """_work/<hash>/direction.json を読む。無ければ None（＝従来の経路）。"""
    path = direction_path(cache_dir)
    if not path.exists():
        return None
    return load_direction_file(path)


def load_direction_file(path):
    """direction の JSON を読み、形（n_lines・lines）を確かめる。--direction-from が、置く前に検査するために使う。"""
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("n_lines"), int):
        raise LookError(f"direction: {path.name} に整数の n_lines がありません")
    if not isinstance(data.get("lines", {}), dict):
        raise LookError("direction: lines はオブジェクトで書いてください")
    return data


def check_direction(direction, n_alignment):
    """行数の照合。GUI で行を足し引きすると番号がずれて別の行に当たるので、違ったら止める。"""
    if direction["n_lines"] != n_alignment:
        raise LookError(
            f"direction の行数（{direction['n_lines']}）と alignment の行数（{n_alignment}）が違います。"
            f"行番号がずれて別の行に当たるので止めました。direction の n_lines と行番号を直してください")


def direction_digest(direction):
    return _digest(direction)


def register_direction(cache_dir, src_path):
    """--direction-from: direction.json を置く。既にあれば direction.bak-<日時>.json に退避してから置き換える。"""
    cache_dir = Path(cache_dir)
    src = Path(src_path)
    data = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(data.get("n_lines"), int):
        raise LookError("direction: 整数の n_lines がありません")
    dest = direction_path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        bak = cache_dir / f"direction.bak-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        shutil.copy2(dest, bak)
        print(f"      既存の direction.json を退避: {bak.name}")
    dest.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return dest


def role_limits(fonts, role, row_roles=None):
    """行の役の上限・下限 px。段ごとの役（row_roles）がある行は、行の役と段の役のうち厳しい方（上限は小さい方、下限は大きい方）。
    縦組みの組み立て（kinetic.arrange_vertical）と、描画器の役の文脈（kinetic._look_context）がこの1つを呼ぶ。fonts はテーマの fonts"""
    spec = fonts[role]
    cap, lo = spec.get("max_px", 150), spec.get("min_px", 60)
    for rr in (row_roles or {}).values():
        cap = min(cap, fonts[rr].get("max_px", 150))
        lo = max(lo, fonts[rr].get("min_px", 60))
    return cap, lo


def voice_defaults(direction, theme):
    """声ごとの既定（テーマ → direction の順に上書き）。{声: {role?, tail?}}。項目名は検査する（tail_sec は tail に直す）"""
    out = {}
    for label, src in (("テーマ", (theme or {}).get("voices")), ("direction", (direction or {}).get("voices"))):
        for voice, spec in (src or {}).items():
            spec = _normalize_item(spec or {}, VOICE_ITEM_KEYS, f"{label}の声 '{voice}'")
            out[voice] = {**out.get(voice, {}), **spec}
    return out
