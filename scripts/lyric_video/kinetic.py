#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kinetic.py
キネティックタイポグラフィ方式の歌詞動画レンダラー。

render.py（字幕を中央下にポップインさせる方式）とは別に、
「文字そのものが動いて意味を伝える」映像を作る。取り入れている原則:

  - 1カット1メッセージ。歌詞1行＝1カットで、前の行は残さない
  - 言葉の意味と動きを一致させる（MEANING_RULES）
      例: 刃・切る→斬る / 広がる・散る→字間が開く / 隠れる・消える→消しゴム /
          落ちる→落下 / 回る・変わる→回転 / 逃げる・速い→残像つきスライド
  - 文字の大きさに階層を付け、構図（中央/左/右/縦書き/斜め/分割）を毎回変える
  - 全編を最大テンションにしない。強弱は曲ノートの構成タグから決める
      囁き→静かな動き・明朝・暗い背景 / Hook・Chorus→叩きつけ・背景色の切り替え
  - 背景に同じ言葉を巨大・薄く（不透明度7%前後）敷く
  - 叩きつけ系の着地をビートに合わせる
  - 間奏（歌詞のない区間）: 背景画像にビート連動のエフェクト（RGBずらし /
    グリッチ / 二色刷り / 走査線）をかける。明るさを激しく変える点滅は使わない
  - カメラ: 背景が変わらない一続きのカット（ショット）ごとに、背景画像を
    パン/ティルト/寄り/引き/傾きで動かす。Hookの着地では画面全体を
    パンチイン＋揺れ。背景の動きを文字より大きくして奥行きを出す
  - 点滅の安全: 白フラッシュは1〜2フレーム、0.5秒以内に連発しない。
    背景色の切り替えも0.5秒以上の間隔を空ける

描画は moviepy のクリップ合成ではなく、PILで1フレームずつ描く
（1文字単位の変形を数百クリップで合成すると遅すぎるため）。

カットごとの設計（構図・動き・背景）は plan として JSON に書き出す。
_work/<hash>/kinetic_plan.json を手で書き換えれば、その内容で描画される。
"""

import bisect
import copy
import hashlib
import json
import math
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

import kinetic_auto
import kinetic_bg
import kinetic_deco
import kinetic_fx
import kinetic_layout
import kinetic_parts
import kinetic_points
import kinetic_trans
import kinetic_treat
import kinetic_motion
import kinetic_motion_rt
import kinetic_scene
import kinetic_vertical

VIDEO_SIZE = (1080, 1920)
WORK_DIR_BG = Path(__file__).resolve().parent / "_work"   # backdrops の画像は WORK_DIR_BG/backgrounds/ から読む
FPS = 30
_SCAN_MEMO = {}   # 点の層の走査の結果（同じ入力・同じ範囲なら再利用。T35 R0-12）
IMPACT_P_EPS = 1e-3   # slam（衝撃の段階をもつカット）の p ＝ 0 の判定の許容（フレーム。land の丸め 1e-6 秒 ≒ 3e-5 フレームより十分大きい）

FONT_HEAVY = "/System/Library/Fonts/ヒラギノ角ゴシック W9.ttc"
FONT_QUIET = "/System/Library/Fonts/ヒラギノ明朝 ProN.ttc"

# (背景, 文字, 縁取り, アクセント)。文字と背景のコントラストを確保する組み合わせ
DEFAULT_PALETTE = [
    ("#0B0B0F", "#FFFFFF", "#0B0B0F", "#FF3B70"),
    ("#C1121F", "#FFFFFF", "#0B0B0F", "#0B0B0F"),
    ("#F2E8D5", "#111111", "#F2E8D5", "#C1121F"),
    ("#FF5FA2", "#111111", "#FF5FA2", "#FFFFFF"),
]

# 子ども向けの曲（淡い色。文字は濃い色で読みやすく）
KIDS_PALETTE = [
    ("#FFF4D6", "#3A2A5A", "#FFF4D6", "#FF6FA8"),
    ("#BDE7FF", "#2B3A67", "#BDE7FF", "#FF8A00"),
    ("#FFD1E8", "#5A2A4A", "#FFD1E8", "#7A5CFF"),
    ("#FFE66D", "#3A2A5A", "#FFE66D", "#00A6A6"),
]
FONT_KIDS = "/System/Library/Fonts/ヒラギノ丸ゴ ProN W4.ttc"


def palette_for(plan):
    return KIDS_PALETTE if any(c.get("profile_kids") for c in plan) else DEFAULT_PALETTE


# 言葉 → 動き。先に書いたものが優先。動きの名前は「群:名前」（erase は退場の動き＝exit 群。fall は入り＝enter 群。同じ名前が群をまたぐので群を付けて持つ）。
# プランの motion・entrance の欄に置くのは名前だけ（_pick_meaning・build_plan が bare で外す）
_Q = kinetic_parts.q
MEANING_RULES = [
    (("刃", "斬", "切", "刑", "裂"), _Q("enter", "slash")),
    (("消", "隠", "忘", "失"), _Q("exit", "erase")),
    (("落", "堕", "沈", "崩"), _Q("enter", "fall")),
    (("晒", "広", "拡", "散"), _Q("enter", "spread")),
    (("集", "詰", "閉", "寄"), _Q("enter", "converge")),
    (("回", "巡", "変", "転"), _Q("enter", "rotate")),
    (("逃", "速", "早", "走", "追"), _Q("enter", "dash")),
    (("燃", "炎", "怒", "叫"), _Q("enter", "shake")),
    (("大", "巨", "増", "膨"), _Q("enter", "grow")),
    (("息", "浮", "軽", "舞"), _Q("enter", "float")),
    # 仮名の擬音・動詞（一般的な語）
    (("きら", "ぴか", "かがや", "ひか"), _Q("enter", "grow")),
    (("ころ", "ぐる", "くる", "まわ"), _Q("enter", "rotate")),
    (("ぴょん", "じゃんぷ", "ジャンプ", "はね", "とぶ"), _Q("enter", "bounce")),
    (("だっしゅ", "ダッシュ", "はし", "にげ"), _Q("enter", "dash")),
]

VERSE_MOTIONS = [_Q("enter", n) for n in ("slide_l", "stagger", "mask", "slide_r", "rotate", "stagger", "spread", "mask")]
QUIET_MOTIONS = [_Q("enter", n) for n in ("mask", "float")]
HOOK_MOTIONS = [_Q("enter", n) for n in ("slam", "grow", "slam", "converge")]
LAYOUTS = ["center", "left", "right", "vertical", "diagonal", "arc"]
# direction で名指ししたときだけ出る構図。LAYOUTS（自動の循環）には足さない（足すと direction の無い全曲の構図がずれる）。原理と意匠は kinetic_layout
LAYOUTS_DIRECTION = LAYOUTS + list(kinetic_layout.PRINCIPLES)
CAMERA_MOVES = ["pan_l", "push_in", "tilt_up", "pan_r", "pull_out", "dutch", "tilt_down"]

# 入り（フレーム数）。記事の目安: 叩きつけ4〜8f / スライド5〜10f / マスク6〜12f
ENTRANCE_FRAMES = {
    "slam": 6, "slash": 6, "shake": 6, "stagger": 4, "slide_l": 7, "slide_r": 7,
    "dash": 6, "mask": 9, "spread": 12, "converge": 10, "rotate": 8, "fall": 8,
    "grow": 10, "float": 14, "erase": 9,
    "stamp": 6, "scatter": 5, "pop": 6, "neon": 6, "bounce": 12,
    "cut": 0,   # 動かない入り。開始の瞬間に全文が出る（開始より前は出ない）
    "karaoke": 4.5,   # 全文が 0.15 秒で未点灯の濃さまで出る。以後は字ごとの時刻で点灯（direction の曲だけ）
}
# W6 の入り（kinetic_motion）の名目の長さ（フレーム。カットの長さ 3 秒・6 字のとき）。実際の長さはカットの長さと字数で決まる（_entrance_frames_of）。
# この表に入れるのは、登録表（kinetic_parts）の入りの名前と食い違わないため（verify）
for _n in kinetic_motion.design_names("enter"):
    ENTRANCE_FRAMES[_n] = round(kinetic_motion.phase_frames("enter", _n, 3.0, 6), 2)


def _entrance_frames_of(name, dur, n_glyphs=6):
    """入りにかける長さ（フレーム）。入りの長さの唯一の定義（glyph_state・保持の始まり・静止画の最初の時刻が使う）。W6 の入りはカットの長さ dur（秒）と字数で決まる"""
    if kinetic_motion.is_motion("enter", name):
        return kinetic_motion.phase_frames("enter", name, dur, n_glyphs)
    return ENTRANCE_FRAMES.get(name, 6)


# 踏み込み（direction の行の step: s／m／l。karaoke の行だけ）。入りの頭で字が dive px 上にあり、3 フレームで定位置を over px 越えて下がり、3 フレームで戻る。
# 画面の寄り zoom は着地の 0.1 秒後から 0.12 秒で戻し、縦の揺れ shake px は 0.15 秒で消す。push は流れの線と粒を下へ押す量（px。0.4 秒で戻す。kinetic_points.push_offset）。
# 拡大の衝撃（slam）は使わない。step の無い行は何も変わらない
STEP_LEVELS = {"s": {"dive": 24, "over": 4, "zoom": 0.02, "shake": 0, "push": 8},
               "m": {"dive": 36, "over": 6, "zoom": 0.035, "shake": 2, "push": 16},
               "l": {"dive": 48, "over": 8, "zoom": 0.05, "shake": 4, "push": 24}}
STEP_ZOOM_DELAY, STEP_ZOOM_SEC, STEP_SHAKE_SEC, STEP_GHOST_SEC = 0.1, 0.12, 0.15, 0.3
# 線から字へ（rule_in）：行の下端の少し下に、字の外接矩形の幅の細い水平線を RULE_FRAMES で左から引き、字の入り（reveal）はその分だけ遅れて始まる。線は字が出きった時に消える
RULE_FRAMES, RULE_PX, RULE_GAP = 2, 2, 8
STEP_GHOST_ALPHA = (0.30, 0.15)     # 残像（足跡）。入りの高い位置（dive）と半分の高さに置き去りにして STEP_GHOST_SEC で消す


def step_dy(level, p):
    """踏み込みの字の縦のずれ（px。下が正）。p＝着地からのフレーム数（負なら入りの高い位置のまま）"""
    v = STEP_LEVELS[level]
    if p < 0:
        return -float(v["dive"])
    if p < 3:
        return -v["dive"] + (v["dive"] + v["over"]) * p / 3
    if p < 6:
        return v["over"] * (1 - (p - 3) / 3)
    return 0.0


EXIT_FRAMES = 3
# 間のある退場（fall / drift）の長さ。カットの3割、0.14〜0.55秒（JIZURA の目安）
EXIT_RATIO, EXIT_MIN_SEC, EXIT_MAX_SEC = 0.3, 0.14, 0.55
# 保持（行が止まっている間の小さな動き）。入りの直後に 0.25 秒かけて立ち上がる
HOLD_MOTIONS = ("breathe", "wave", "jitter")
HOLD_RAMP_SEC = 0.25
SOAK_STAGES = 40        # 染み込み（soak）の暈を丸める段の数（T39 回2。補間しない。段の継ぎ目の大きさは K2-2 で測る）
# carry（行全体を一定の速さで動かす保持。direction で hold: carry と carry を書いた行だけ。T35 C1）。HOLD_MOTIONS には入れない
# （HOLD_MOTIONS の保持は入りの後 0.25 秒で立ち上がり退場で消える小さな動きで、移動しない。carry は行の頭から一定の速さで動き続ける）
CARRY = "carry"
# carry で動いた後の読み字の上下の余白の下限（px）。計画 T35 §7 の値（左右の余白 SIDE_MARGIN と同じ 92px）。slam 等の上下の検査（VERTICAL_MARGIN＝70）より
# 厳しい安全側の値。92 を採った理由は計画の指定で、画面の上下の UI の帯に入らない根拠の実測は無い（要検証）。変えるときは計画と合わせる
CARRY_MARGIN = 92


def carry_spec(cut, row):
    """行 cut の、段 row（縦組みの列。横組みは段の番号を使わない）の carry の指定 (px_s, 向き符号)。無ければ None。
    向き符号：down＝+1（画面の下へ）、up＝-1"""
    if cut.get("hold") != CARRY or not cut.get("carry"):
        return None
    spec = cut["carry"]
    if "px_s" not in spec:
        spec = spec.get(str(row))
        if spec is None:
            return None
    return float(spec["px_s"]), (1 if spec["dir"] == "down" else -1)


def carry_extent(cut):
    """carry で動く範囲（上へ・下へ、px）。行の表示の長さ（end − start）の間、速さ × 長さだけ動く。縦組みで列ごとに向きが違うときは、
    列ごとの最大を取った保守的な値（空けの矩形・余白の検査用）"""
    if cut.get("hold") != CARRY or not cut.get("carry"):
        return 0.0, 0.0
    dur = max(cut["end"] - cut["start"], 0.0)
    spec = cut["carry"]
    specs = [spec] if "px_s" in spec else list(spec.values())
    up = max([s_["px_s"] * dur for s_ in specs if s_["dir"] == "up"] + [0.0])
    down = max([s_["px_s"] * dur for s_ in specs if s_["dir"] == "down"] + [0.0])
    return float(up), float(down)
MIN_FLASH_GAP = 2.0
# 場面のつなぎ（direction の行の項目 trans）を掛ける条件。前の行の終わりと次の行の開始の差がこれ未満の境目で、掛ける行の長さがこれより長いときだけ
TRANS_GAP_SEC = 0.06
TRANS_MIN_CUT_SEC = 0.5
TRANS_SEED = 0       # つなぎのパラメータの種（kinetic_points._crc に渡す。境目の番号は行番号）
TRANS_READ_MIN_SEC = 1.0     # つなぎのあと、歌い終わりまでに読める区間の下限
TRANS_FLICKER_CHECK = True   # 書き出しの前に、つなぎ1回ごとの明暗の往復を検査する（check_trans_flicker）。測定用の道具（デモ・測定）だけが False にする（本番の CLI・GUI・direction からは外せない）
TRANS_FLICKER_THREADS = max(1, min(4, os.cpu_count() or 1))   # 事前検査で、窓の平均の計算（縮小・線形化）を並べて行うスレッドの数。結果は変わらない（純粋な計算を、順序を保ったまま並べるだけ）
BG_SWITCH_DELTA = 0.30   # 背景の全面切替と数える、隣り合う行の背景色の明るさ Y（0〜1）の差の下限（大きな変化＝|ΔY| ≥ 0.30）
POST_FLICKER_CHECK = True    # 書き出しのあと、書き出した動画に点滅の検査（measure_flicker.py --strict-g12 と同じ評価）を掛けて結果を出す（render_kinetic の最後）。書き出しは止めない。測る道具の中だけが False にできる
AUTO_TRANS_RESEEDS = 4       # 自動のつなぎ（trans_auto）の点滅の事前検査で不合格になったとき、向き・本数を引き直す回数（種 1〜この数）。直らなければそのつなぎは掛けない
TRANS_FLICKER_PRE_SEC = 0.4  # 検査で、つなぎの前後に足す静止の秒数（A を前に、B を後ろに。点滅の検査器の測定台と同じ）
MIN_BG_SWITCH_GAP = 0.5
GAP_FOR_REST = 1.2  # これ以上の無歌詞区間は「間」として背景を画像に戻す

INTERLUDE_EFFECTS = ["rgb_split", "glitch", "duotone", "scan", "kaleido"]
INTERLUDE_FADE = 0.35  # 間奏の出入りでエフェクトを強める/弱める秒数
INTERLUDE_MIN = 2.5    # これより短い歌詞の切れ目は間奏として扱わない
# 間奏は小節ごとに背景の絵・カメラ・エフェクトを替える（2026-09-25「歌がない時間が長いと退屈、
# 1小節ずつでも替えたほうがよい」）。1小節がこれより短い速い曲は2小節ずつにする
INTERLUDE_BAR_MIN_SEC = 1.8
INTERLUDE_CAMERAS = ["push_in", "pan_l", "tilt_up", "pull_out", "pan_r", "dutch", "tilt_down"]
# 小節ごとに回すエフェクト（万華鏡は画面が黒い菱形に割れて見えるので外す）
INTERLUDE_BAR_EFFECTS = ["rgb_split", "glitch", "duotone", "scan"]
INTERLUDE_BAR_BRIGHTEN = 1.7  # 背景は文字のために暗く保持しているので、歌の無い間は明るく戻す

# 文字を収める横幅。画面の端はプラットフォームのUI（TikTok の右の操作ボタン、
# 下のユーザー名やキャプション、YouTube ショートの操作列）に隠れる可能性があるので、
# 1080px の画面に対して左右に余白を残す。
SIDE_MARGIN = 92          # テーマを使う曲の左右の余白の下限（px。direction のある曲の検査）
TEXT_WIDTH = 860          # center / diagonal（左右それぞれ約110px の余白）
TEXT_WIDTH_NARROW = 790   # 左右に寄せたレイアウト（寄せた側がより端に近づくため）
# 構図のずらし（描画と、テーマの幅の見積もり _fit_look_rows が同じ値を使う。ここ1か所）
ANCHOR_X = {"left": 0.47, "right": 0.53}   # 文字の中心の画面幅に対する位置（中央からのずれ）
ANCHOR_DY = 0.05                           # left は上へ、right は下へ（画面の高さに対する割合）
ROW_SHIFT_BASE, ROW_SHIFT_STEP = 60, 40    # 段 ri の行頭の位置: left は −BASE＋ri×STEP、right は ＋BASE−ri×STEP
DIAGONAL_DEG = 8                           # diagonal の傾き（度。左上がり）
VERTICAL_MARGIN = 70                       # 文字の外接矩形の上下の余白の下限（px）
TURN_DEG = 90.0                            # turn: "right"（行を倒す）の base_angle（時計回りが正。位置の回転の式 glyph_center と同じ向き）
WORD_WINDOW_LEAD = 0.3                     # 行の単語の区間は [開始 − この秒数, 次の行の開始)（歌い終わり・点灯・着地が共通で使う）

VERTICAL_MAP = {"ー": "｜", "「": "﹁", "」": "﹂", "『": "﹃", "』": "﹄", "（": "︵", "）": "︶", "…": "︙"}


# ---------------------------------------------------------------------------
# 設計（plan）

# グロウル・スクリーム・ブレイクダウン。甘い歌の部分とはっきり別の声なので、サビと同じ「強」にし、
# 揺れて入る（build_plan）。構成タグ名で判定する
GROWL_TAGS = ("growl", "scream", "breakdown", "shout")


def is_growl(section):
    s = (section or "").lower()
    return any(t in s for t in GROWL_TAGS)


def section_intensity(section):
    s = section or ""
    if "囁" in s:
        return 1
    if is_growl(s):
        return 3
    if "Pre" in s:
        return 2
    if "Hook" in s or "Chorus" in s:
        return 3
    return 2


def _clean_len(text):
    return len(text.replace("　", "").replace(" ", ""))


def _pick_meaning(text):
    """言葉に合う動きの名前（群を外した名前。プランに置く値）。無ければ None"""
    for keys, motion in MEANING_RULES:
        if any(k in text for k in keys):
            return kinetic_parts.bare(motion)
    return None


NO_HEAD = set("んーっゃゅょぁぃぅぇぉンッャュョァィゥェォ☆★！？!?、。」』）…〜♪")
PARTICLE_ENDS = ("じゃ", "は", "が", "を", "に", "で", "も", "の", "と", "へ", "て", "ね", "よ", "から", "まで")


def _script(ch):
    o = ord(ch)
    if 0x3040 <= o <= 0x309F:
        return "hira"
    if 0x30A0 <= o <= 0x30FF:
        return "kata" if ch != "ー" else "long"
    if kinetic_fx._is_kanji(ch):
        return "kanji"
    return "other"


HEAD_SETTLE_PX = 1.0       # C1：W6 の入りの最後のコマで、各段の頭のインクの左端（ベースラインの高さ）と1段目のベースラインが、次のコマ（入りの結果が外れた姿）から離れてよい最大（px）。監督の定め。direction には書かせない


def _safe_area_over(sa, x0, y0, x1, y1):
    """安全域（direction の safe_area）からのはみ出しの一覧（文の断片。空なら入っている）。読み字（歌っている行・送った行の写し）の外接矩形 (x0, y0, x1, y1) を
    左・右・上・下・右下の角の5つの条件で見る。KineticRenderer._check_safe_area が、歌っている行と送った行の写しの両方でこの1つを呼ぶ"""
    W = VIDEO_SIZE[0]
    L, R, T, B = float(sa["left"]), float(sa["right"]), float(sa["top"]), float(sa["bottom"])
    corner = sa.get("corner")
    over = []
    if x0 < L - 1e-6:
        over.append(f"左へ {L - x0:.1f}px")
    if W - x1 < R - 1e-6:
        over.append(f"右へ {x1 - (W - R):.1f}px")
    if y0 < T - 1e-6:
        over.append(f"上へ {T - y0:.1f}px")
    if y1 > B + 1e-6:
        over.append(f"下へ {y1 - B:.1f}px")
    if corner and y1 > corner["y_from"] + 1e-6 and x1 > corner["x_max"] + 1e-6:
        over.append(f"右下の角へ（y＞{corner['y_from']} では x≦{corner['x_max']}。右へ {x1 - corner['x_max']:.1f}px、下端 {y1:.1f}px＝角の上端から {y1 - corner['y_from']:.1f}px）")
    return over


def _over_px(over):
    """_safe_area_over の文の断片から、はみ出しの量（px）を辺ごとに取り出す。{左・右・上・下・右下の角: px}（S2-D0b の記録）"""
    out = {}
    for s_ in over:
        m = re.match(r"(左|右|上|下)へ ([0-9.]+)px", s_)
        if m:
            out[m.group(1)] = float(m.group(2))
        elif s_.startswith("右下の角"):
            m = re.search(r"右へ ([0-9.]+)px", s_)
            if m:
                out["右下の角"] = float(m.group(1))
    return out


def turned_rect(anchor, bounds, base_angle):
    """行の局所の外接矩形 bounds（x0, y0, x1, y1。アンカーが原点）を、実際の向きの base_angle（時計回りが正。glyph_center と同じ式）で回し、
    アンカーを足した画面の座標の矩形を返す。_screen_rect は両向きの角を取る控えめな式（diagonal・stamp の既存の出力のため変えない）。
    倒した行（turn）の余白の検査はこちらを使う"""
    x0, y0, x1, y1 = bounds
    rad = math.radians(base_angle)
    c, s_ = math.cos(rad), math.sin(rad)
    xs, ys = [], []
    for px in (x0, x1):
        for py in (y0, y1):
            xs.append(anchor[0] + px * c - py * s_)
            ys.append(anchor[1] + px * s_ + py * c)
    return min(xs), min(ys), max(xs), max(ys)


def _chunk(token, limit=8):
    """長い段を、言葉の切れ目らしい位置で limit 文字以下に折る。"""
    if len(token) <= limit:
        return [token]
    best, best_score = None, -1e9
    for i in range(2, len(token) - 1):
        left, right = token[:i], token[i:]
        if right[0] in NO_HEAD:
            continue
        score = -abs(len(left) - len(right)) * 0.8
        if min(len(left), len(right)) <= 2:
            # 「おふろあが／りで」のような、片方だけ極端に短い割り方を避ける
            score -= 3
        if left[-1] in "ゃゅょャュョ":
            # 拗音の途中で言葉が終わったように見える
            score -= 2.5
        # 助詞で終わるなら切れ目らしい。ただし1文字の助詞は語の途中にも頻出するので弱く
        # （「のらね｜こさわって」のような割り方を防ぐ）
        hit = next((pw for pw in PARTICLE_ENDS if left.endswith(pw)), None)
        if hit:
            score += 2.5 if len(hit) >= 2 else 1.0
        if right[0] in "のにをがはでともへ":
            # 段の頭が助詞だと、前の段から千切れて見える（「はじめて／のねつで」）
            score -= 2.0
        k = len(left) - 1
        while k > 0 and left[k] == "ー":
            k -= 1
        a, b = _script(left[k]), _script(right[0])
        if a != b and "other" not in (a, b):
            score += 2.5
        if left[-1] in "！？!?」』" or right[0] in "「『":
            score += 3
        if len(left) >= 4 and left[-2:] == left[-4:-2]:
            score += 2.5
        if score > best_score:
            best, best_score = i, score
    if best is None:
        best = (len(token) + 1) // 2
    return _chunk(token[:best], limit) + _chunk(token[best:], limit)


LATIN_ROW_CHARS = 18  # 英語の1段の上限（文字数）。これを超える句を割る。1段が長いと文字が小さくなる
LATIN_GROWL_ROW_CHARS = 16
# 段の終わりに来ると、言葉が途中で千切れて見える語（冠詞・前置詞・所有格など）
LATIN_WEAK_ENDS = {"a", "an", "the", "to", "of", "in", "at", "on", "as", "my", "your", "our",
                   "and", "but", "or", "if", "when", "where", "i", "you", "we", "me", "that", "what"}


def _latin_word(w):
    return "".join(c for c in w.lower() if c.isalpha())


def _split_latin_phrase(words, limit=LATIN_ROW_CHARS):
    """読点を含まない1句を、LATIN_ROW_CHARS 以下になるまで語の切れ目で二つに割っていく。
    割る位置は、長い方の段が短く、前の段が冠詞・前置詞で終わらず、1語だけの段ができない所。"""
    joined = " ".join(words)
    if len(words) <= 1 or len(joined) <= limit:
        return [joined]
    best, best_score = 1, None
    for i in range(1, len(words)):
        left, right = " ".join(words[:i]), " ".join(words[i:])
        score = max(len(left), len(right))
        if _latin_word(words[i - 1]) in LATIN_WEAK_ENDS:
            score += 8
        if i == 1 or i == len(words) - 1:
            score += 6  # 1語だけの段は千切れて見える
        if best_score is None or score < best_score:
            best, best_score = i, score
    return _split_latin_phrase(words[:best], limit) + _split_latin_phrase(words[best:], limit)


def _split_latin_rows(text, limit=LATIN_ROW_CHARS):
    """英語の行を段に折る。空白ごとに1語1段にすると「Walk / down / to / the …」と
    細切れになって読めないので、まず読点（,）・ダッシュの後で句に分け、
    長い句だけを語の切れ目で割る。"""
    words = text.split()
    phrases, cur = [], []
    for w in words:
        if w in ("—", "–"):
            if cur:
                cur.append(w)
                phrases.append(cur)
                cur = []
            continue
        cur.append(w)
        if w[-1] in ",;:!?—–":
            phrases.append(cur)
            cur = []
    if cur:
        phrases.append(cur)
    rows = []
    for ph in phrases:
        rows.extend(_split_latin_phrase(ph, limit))
    return rows or [text]


def _split_rows(text, short=False, latin=False, growl=False):
    """全角/半角スペースで区切られた行は、区切りごとに段を分ける。
    区切りがなく12文字を超える行は、言葉の切れ目らしい位置で折る。
    short=True（子ども向け）は、7文字を超える段も折る。1段が短いほど文字が大きくなる。
    latin=True（英語詞）は、読点と語の切れ目で折る。"""
    if latin:
        # グロウルは短い段で大きく叩きつける
        return _split_latin_rows(text, LATIN_GROWL_ROW_CHARS if growl else LATIN_ROW_CHARS)
    if short:
        rows = []
        for r in _split_rows(text):
            rows.extend(_chunk(r, 7))
        return rows
    tokens = [t for t in text.replace("　", " ").split(" ") if t]
    if len(tokens) >= 2 and _clean_len(text) > 6:
        return tokens
    joined = "".join(tokens) or text
    if len(joined) > 12:
        return _chunk(joined, 12)
    return [joined]


SUNG_CHAIN_GAP_SEC = 1.5   # 単語どうしがこれ以上空いたら、そこで「歌い終わり」とみなす（間奏の誤認識を拾わない）


def sung_ends_from_words(alignment, word_segments, chain_gap=SUNG_CHAIN_GAP_SEC):
    """各行の歌い終わり（秒）を、whisperの単語終了時刻から求める。
    alignment の end は「次の行の start」で埋められていて歌い終わりではないため使えない。
    行の [start-0.3, 次の行のstart) に始まる単語を時刻順に辿り、直前の単語との間が chain_gap を
    超えたところで打ち切る。単語が1つも見つからない行は None（呼び出し側で上限方式に戻す）。"""
    words = sorted((w for seg in word_segments for w in seg.get("words", [])),
                   key=lambda w: w["start"])
    result = []
    for i, item in enumerate(alignment):
        lo = float(item["start"]) - WORD_WINDOW_LEAD
        hi = float(alignment[i + 1]["start"]) if i + 1 < len(alignment) else float("inf")
        last = None
        for w in words:
            if w["start"] < lo:
                continue
            if w["start"] >= hi:
                break
            if last is not None and w["start"] - last > chain_gap:
                break
            last = max(last or 0.0, float(w["end"]))
        result.append(last)
    return result


SUNG_MISMATCH_SEC = 1.0   # 単語の終わり W と音量の終わり D がこれ以上食い違う行は、一覧に印を付ける
VOCAL_WINDOW_SEC, VOCAL_HOP_SEC, VOCAL_RATIO = 0.05, 0.01, 0.04
VOCAL_GAP_SEC = 1.0       # D の探索は、W 以降で最初にこの秒数以上の無音（最大の ratio 未満）が続く手前で打ち切る


def vocal_ends(alignment, vocals_path, cache_dir=None, window=VOCAL_WINDOW_SEC, hop=VOCAL_HOP_SEC,
               ratio=VOCAL_RATIO, w_ends=None, gap=VOCAL_GAP_SEC):
    """各行の歌い終わり D（秒）を、分離音声の音量から求める。
    窓 window 秒・刻み hop 秒の RMS が、曲全体の RMS の最大値 × ratio を超えた最後の刻みの終わり。
    探す区間は [行の開始, 次の行の開始)（最後の行は曲の終わりまで）。ただし w_ends（行ごとの単語の終わり W）があれば、
    W 以降で最初に gap 秒以上の無音が続く手前で探索を打ち切る（間奏・アウトロの歌詞外の声を拾わない）。
    W が None の行は、行の開始から数える。区間内に1つも無ければ None。
    結果は cache_dir/vocal_ends.json にキャッシュする（分離音声のサイズと更新時刻・窓・刻み・閾値・gap・W・行の開始の並びがキー）。"""
    vocals_path = Path(vocals_path)
    starts = [round(float(a["start"]), 3) for a in alignment]
    ws = [None if (w_ends is None or i >= len(w_ends) or w_ends[i] is None) else round(float(w_ends[i]), 3)
          for i in range(len(starts))]
    st = vocals_path.stat()
    key = {"size": st.st_size, "mtime_ns": st.st_mtime_ns, "window": window, "hop": hop,
           "ratio": ratio, "gap": gap, "starts": starts, "w": ws}
    cache_path = Path(cache_dir) / "vocal_ends.json" if cache_dir else None
    if cache_path and cache_path.exists():
        try:
            saved = json.loads(cache_path.read_text(encoding="utf-8"))
            if saved.get("key") == key:
                return saved["ends"]
        except (ValueError, KeyError):
            pass
    import librosa

    y, sr = librosa.load(str(vocals_path), sr=None, mono=True)
    hop_n = max(int(round(sr * hop)), 1)
    rms = librosa.feature.rms(y=y, frame_length=max(int(round(sr * window)), 2), hop_length=hop_n)[0]
    thr = float(rms.max()) * ratio
    step = hop_n / sr
    gap_n = max(int(math.ceil(gap / step)), 1)
    ends = []
    for i, s in enumerate(starts):
        hi = starts[i + 1] if i + 1 < len(starts) else float("inf")
        lo_k = max(int(math.floor(s / step)), 0)
        hi_k = len(rms) - 1 if hi == float("inf") else min(int(math.ceil(hi / step)) - 1, len(rms) - 1)
        if ws[i] is not None:
            # W 以降で、gap 秒以上 thr 以下が続く最初の位置の手前までに絞る
            run_start, run = None, 0
            for k in range(min(max(int(math.floor(ws[i] / step)), lo_k), hi_k + 1), hi_k + 1):
                if rms[k] > thr:
                    run_start, run = None, 0
                else:
                    if run_start is None:
                        run_start = k
                    run += 1
                    if run >= gap_n:
                        hi_k = run_start - 1
                        break
        last = None
        for k in range(hi_k, lo_k - 1, -1):
            if rms[k] > thr:
                last = k
                break
        ends.append(None if last is None else round((last + 1) * step, 3))
    if cache_path:
        cache_path.write_text(json.dumps({"key": key, "threshold": thr, "ends": ends}, ensure_ascii=False) + "\n",
                              encoding="utf-8")
    return ends


def combine_sung_ends(w_ends, d_ends):
    """W（単語）と D（音量）の配列を、build_plan に渡す [{"w":..,"d":..}] にする（D が無ければ W だけ）"""
    n = len(w_ends)
    d_ends = d_ends or [None] * n
    return [{"w": w, "d": d_ends[i] if i < len(d_ends) else None} for i, w in enumerate(w_ends)]


def _sung_end_of(entry):
    """sung_ends の1要素から (E, W, D)。float / None（従来の形）も受ける。E = max(W, D)。"""
    if isinstance(entry, dict):
        w, d = entry.get("w"), entry.get("d")
    else:
        w, d = entry, None
    vals = [v for v in (w, d) if v is not None]
    return (max(vals) if vals else None), w, d


def _exit_frames_of(name, dur):
    """退場にかける長さ（フレーム）。退場の長さの唯一の定義（描画の _Cut._exit_frames と、余韻に収まるかの判定が使う）。
    fall / drift はカットの長さ dur（秒）に応じて伸縮する"""
    if name == "swap":
        return 0
    if kinetic_motion.is_motion("exit", name):
        return kinetic_motion.phase_frames("exit", name, dur)
    sec = _exit_fade_sec(name)
    if sec is not None:
        return sec * FPS
    if name in ("fall", "drift"):
        return max(min(dur * EXIT_RATIO, EXIT_MAX_SEC), EXIT_MIN_SEC) * FPS
    return {"fly": 7, "split": 8, "shatter": 10}.get(name, EXIT_FRAMES)


def _exit_len_sec(cut):
    """退場の長さ（秒）"""
    return _exit_frames_of(cut.get("exit"), cut["end"] - cut["start"]) / FPS


def resolve_span(plan, spec, duration=None, where="区間", shown=None):
    """direction の区間指定（背景の補間・間奏・カウンターの出現・素材・点の層）を (開始, 終了) の秒に直す。時刻の解決はここだけ。
    開始：start（秒）／after_line（その行の表示の終わり）。start_at: "exit_start" を足すと after_line の行の退場の頭
    　　　（表示の終わり − 退場の長さ）。（bg_transitions の "from"（配色の名前）とは別の名前にしてある）
    終了：seconds（開始から）／end（秒）／until_line（その行の開始）／until: "end"（曲の長さ。duration が要る）。
    点の層の書き方：lines: [a, b]（行 a の開始〜行 b の終わり）／section: 名前（その区分の最初の行〜最後の行。飛び飛びなら止める）。
    shown（行ごとの表示の終わり。plan と同じ並び）を渡すと、lines・section の終わりは 行の終わりでなく表示の終わり（次の行の見え始めまで延ばした分を含む）。
    空の区間かどうかは呼び出し側が決める（ここでは止めない）"""
    from look import LookError

    if "lines" in spec or "section" in spec:
        if "lines" in spec:
            a, b = spec["lines"]
            idx = list(range(a - 1, b))
        else:
            idx = [j for j, c in enumerate(plan) if c.get("section") == spec["section"]]
            if not idx:
                raise LookError(f"{where}: 区分 '{spec['section']}' の行がありません")
            if idx != list(range(idx[0], idx[-1] + 1)):
                raise LookError(f"{where}: 区分 '{spec['section']}' は飛び飛びです（行 {', '.join(str(plan[j]['index']) for j in idx)}）。"
                                f"lines で範囲を指定してください")
        ends = [max(float(plan[j]["end"]), float(shown[j])) if shown is not None else float(plan[j]["end"]) for j in idx]
        return float(plan[idx[0]]["start"]), max(ends)
    if "start" in spec:
        t0 = float(spec["start"])
    else:
        cut = plan[spec["after_line"] - 1]
        t0 = float(cut["end"])
        if spec.get("start_at") == "exit_start":
            t0 -= _exit_len_sec(cut)
    if "seconds" in spec:
        t1 = t0 + float(spec["seconds"])
    elif "end" in spec:
        t1 = float(spec["end"])
    elif "until_line" in spec:
        t1 = float(plan[spec["until_line"] - 1]["start"])
    elif spec.get("until") == "end":
        if not duration:
            raise LookError(f"{where}の until: end には曲の長さが要ります（書き出し・静止画の呼び出しに duration を渡してください）")
        t1 = float(duration)
    else:
        raise LookError("区間の終わり（seconds・end・until_line・until）がありません")
    return t0, t1


def frame_overlap(a0, a1, b0, b1):
    """半開の2区間 [a0, a1) と [b0, b1)（秒）が、30fps の格子のフレーム（時刻 k/30）のうち何枚で同時に出るか。
    格子の2つのフレームの間に収まる重なり（1フレーム未満）は 0。検査の「同じ時間に出る」はこの数で決める
    （区間の端は延ばした分で格子に乗り、行の開始は格子に乗らない。秒の差で比べると、画面に出ない重なりで止まる）"""
    lo = max(math.ceil(a0 * FPS - 1e-9), math.ceil(b0 * FPS - 1e-9))
    hi = min(math.ceil(a1 * FPS - 1e-9), math.ceil(b1 * FPS - 1e-9))
    return max(hi - lo, 0)


def span_at(span, value):
    """区間の中の時刻。区間の頭からの秒、または "end"・"end-<秒>"（区間の終わりから戻る）"""
    t0, t1 = span
    if isinstance(value, str):
        if value == "end":
            return t1
        if value.startswith("end-"):
            return t1 - float(value[4:])
        raise ValueError(f"区間の時刻の書き方が不正です: {value!r}")
    return t0 + float(value)


def _fit_exit_to_tail(cut):
    """退場の長さ ≦ 余韻（歌い終わりから消えるまでの空き）。判定はここだけ。
    収まらない退場（swap と既定の fade 以外）は、既定の短い退場 fade に落とす（長い退場は歌い終わる前に崩れ始める）。
    既定の fade（3フレーム）も余韻より長いときは落とし先が無いので、そのまま（余韻を 0.1 秒未満にした指定の側の問題）"""
    if cut.get("sung_end") is None or cut.get("exit") in (None, "swap", "fade"):
        return
    if _exit_len_sec(cut) > cut["end"] - cut["sung_end"] + 1e-9:
        cut["exit"] = "fade"


def build_plan(alignment, sections, beats, style, meta=None, backgrounds=None, sung_ends=None,
               tails=None, fixed_ends=None, duration=None, hiddens=None, auto_parts=False):
    """alignment（[{line,start,end}]）と、行ごとの構成タグ名から、
    カットごとの設計を作る。meta（曲ノートの title/genre/tags/bpm）があれば、
    曲の性格に合わせて参考作品由来の技法（kinetic_fx）を割り当てる。

    sung_end のとき: sung_ends は 行ごとの歌い終わり（float / None、または {"w","d"}）。E = max(W, D)。
    tails は行ごとの余韻（秒、None なら style の tail_sec）、fixed_ends は行ごとの絶対時刻の終わり（None なら E＋余韻）。
    duration は曲の長さ（最後の行の上限。無ければ alignment の end）。
    hiddens は行ごとの hidden（U13。真偽の配列、None なら全行が字幕に出る）。hidden の行は字幕に出さない：カットは残し（行番号・開始の時刻は
    そのまま）、end は開始と同じ。前の行の「次の開始」は次に字幕に出す行の開始（無ければ曲の長さ。渡されなければ alignment の最後の行の end）。
    hidden の行は prev_gap・ショット・背景の切り替えの数えに入れない。
    auto_parts（W4）：True のとき、構図の意匠・字の加工の意匠・場面のつなぎも自動で置く（kinetic_auto）。テーマなし・direction なしの曲だけ（prepare_plan が決める）。
    False（既定）は置かない＝今までの build_plan と同じ（direction を後から当てる道・測る道具・デモは、この既定のまま）。
    後ろがすべて hidden の行で、end が「プランの曲の長さ」（duration があればその長さ、無ければ alignment の最後の行の end）に届いたものには
    印 until_song_end を付ける。値は届いた時刻（次の開始、数値）。描画器（KineticRenderer）が、曲の長さが渡されたときだけ end をそこまで延ばす。"""
    max_hold = style.get("max_hold_sec", 2.8)
    hold_mode = style.get("hold_mode", "cap")
    tail_sec = style.get("tail_sec", 0.6)
    profile = kinetic_fx.song_profile(alignment, sections, beats, meta)
    if profile.get("kids") and hold_mode == "cap":
        # 子ども向けの曲は1行を4〜5秒かけてゆっくり歌う。既定の頭打ち（約3秒）だと
        # 歌い終わる前に文字が消えて「歌詞が抜けている」ように見えるので、長く残す。
        # 次の行が始まればどのみちそこで消える。
        max_hold = max(max_hold, 5.5)
    counts = {}
    for item in alignment:
        counts[item["line"]] = counts.get(item["line"], 0) + 1

    plan = []
    shot = -1
    prev_bg = object()
    prev_end = -99.0
    prev_layout = None
    verse_i = 0
    hook_i = 0
    palette_i = 0
    bg_mode = "image"
    last_bg_switch = -99.0
    for i, item in enumerate(alignment):
        hidden = bool(hiddens and i < len(hiddens) and hiddens[i])
        text = item["line"]
        section = sections[i] if i < len(sections) else ""
        level = section_intensity(section)
        if counts[text] >= 2 and level == 2 and _clean_len(text) <= 6:
            level = 3
        start = float(item["start"])
        # 次の開始＝次に字幕に出す行の開始。無ければ曲の長さ（hidden を使わない曲では「最後の行」のときだけ。従来と同じ）
        nv = next((k for k in range(i + 1, len(alignment)) if not (hiddens and k < len(hiddens) and hiddens[k])), None)
        next_start = float(alignment[nv]["start"]) if nv is not None else float(alignment[-1]["end"])
        if hold_mode == "sung_end" and nv is None and duration is not None and duration > next_start:
            next_start = float(duration)   # 最後の行は曲の終わりまで残せる（alignment の end で切らない）
        show_end = min(next_start, start + max_hold)
        sung_e = sung_w = sung_d = None
        if hold_mode == "sung_end":
            # 歌い終わり E ＋ 余韻まで残す（E = max(W, D)）。余韻は 行の指定 → style の tail_sec の順。
            # 歌っている間は文字が完全に見える。歌い終わりが取れない行は上限方式に戻す。
            se = sung_ends[i] if sung_ends and i < len(sung_ends) else None
            sung_e, sung_w, sung_d = _sung_end_of(se)
            tail = tails[i] if tails and i < len(tails) and tails[i] is not None else tail_sec
            if sung_e is not None:
                show_end = min(next_start, max(sung_e, start) + tail)
            show_end = max(show_end, min(start + 0.3, next_start))
            if fixed_ends and i < len(fixed_ends) and fixed_ends[i] is not None:
                show_end = max(min(next_start, float(fixed_ends[i])), min(start + 0.3, next_start))
        if hidden:
            show_end = start          # 字幕に出さない行は 0 秒（開始の時刻だけがプランに残る）
        latin = profile.get("latin", False)
        growl = is_growl(section)
        rows = _split_rows(text, short=profile.get("kids", False), latin=latin, growl=growl)
        n = _clean_len(text)
        if level == 3 and len(rows) == 1 and 4 <= n <= 8 and not latin:
            rows = [rows[0][:-2], rows[0][-2:]]

        meaning = _pick_meaning(text)
        if growl:
            motion = "shake"
        elif level == 1:
            motion = "erase" if meaning == "erase" else kinetic_parts.bare(QUIET_MOTIONS[i % len(QUIET_MOTIONS)])
        elif level == 3:
            motion = meaning if meaning in ("slash", "shake", "spread", "fall", "erase") else kinetic_parts.bare(HOOK_MOTIONS[hook_i % len(HOOK_MOTIONS)])
            hook_i += 1
        else:
            motion = meaning or kinetic_parts.bare(VERSE_MOTIONS[verse_i % len(VERSE_MOTIONS)])
            verse_i += 1
        if motion == "erase":
            entrance = "mask"
        else:
            entrance = motion

        if level == 3 or len(rows) >= 2:
            layout = "center"
        else:
            choices = [l for l in LAYOUTS if l != prev_layout]
            if n > 7 or latin:
                # 英語を縦に積むと読めない
                choices = [l for l in choices if l != "vertical"]
            if level == 1:
                choices = [l for l in choices if l in ("center", "vertical", "left")] or ["center"]
            layout = choices[(i * 7) % len(choices)]
        prev_layout = layout

        if level == 3:
            tier = 1
        elif level == 1:
            tier = 2
        else:
            tier = 1 if n <= (14 if latin else 8) or profile.get("kids") else 2

        # 背景: Hookは毎行切り替え、Verseは4行ごと、囁きは暗色固定、長い間の後は画像に戻す
        shown_prev = [k for k in range(i) if not (hiddens and k < len(hiddens) and hiddens[k])]    # 字幕に出す前の行（prev_gap は直前の字幕に出す行から測る）
        prev_gap = start - (float(alignment[shown_prev[-1]]["start"]) + max_hold) if shown_prev else 99
        if hold_mode == "sung_end" and shown_prev:
            prev_gap = start - plan[shown_prev[-1]]["end"]
        want = bg_mode
        if level == 1:
            want = 0
        elif level == 3:
            palette_i = (palette_i + 1) % len(DEFAULT_PALETTE)
            want = palette_i
        elif prev_gap > GAP_FOR_REST:
            want = "image"
        elif verse_i % 4 == 0:
            want = "image" if bg_mode != "image" else (palette_i + 2) % len(DEFAULT_PALETTE)
        if hidden:
            want = bg_mode                     # 字幕に出さない行は背景を切り替えない
        if want != bg_mode and start - last_bg_switch >= MIN_BG_SWITCH_GAP:
            bg_mode = want
            last_bg_switch = start

        land = start + 0.1
        if beats and entrance in ("slam", "slash", "shake", "stagger", "fall"):
            k = bisect.bisect_left(beats, land)
            near = [b for b in beats[max(k - 1, 0):k + 1] if abs(b - land) <= 0.12]
            if near:
                land = min(near, key=lambda b: abs(b - land))

        if hidden:
            if shot < 0:                       # 先頭が hidden のとき：ショットの数えに入れない（番号は -1 のまま）。カメラは仮の値
                camera = CAMERA_MOVES[0]
        else:
            if bg_mode != prev_bg or level == 3 or start - prev_end > GAP_FOR_REST:
                shot += 1
                if level == 3:
                    camera = "punch"
                elif level == 1:
                    camera = "drift"
                else:
                    camera = CAMERA_MOVES[shot % len(CAMERA_MOVES)]
            prev_bg = bg_mode
            prev_end = show_end

        plan.append({
            "index": i + 1,
            "text_y": 0.42 if profile.get("kids") else 0.5,
            "shot": shot,
            "camera": camera,
            "text": text,
            "section": section,
            "level": level,
            "rows": rows,
            "latin": latin,
            "growl": growl,
            "start": round(start, 3),
            "end": round(show_end, 3),
            "land": round(land, 3),
            "motion": motion,
            "entrance": entrance,
            "layout": layout,
            "tier": tier,
            "bg": bg_mode,
            "flash": level == 3 and entrance in ("slam", "slash")
                     and (i == 0 or plan[-1]["level"] != 3) and not hidden,
        })
        if hidden:
            plan[-1]["hidden"] = True          # 字幕に出さない行（U13）。hidden でない行にはこのキーを足さない（既存のプランを変えない）
        elif nv is None and i < len(alignment) - 1 and show_end >= next_start - 0.0015:
            # 後ろがすべて hidden で、表示の終わりが「プランの曲の長さ」に届いた行の印（U13a）。値は届いた時刻（次の開始。数値）。
            # 「プランの曲の長さ」＝ duration が渡されていればその長さ、duration=None なら全行の最後の行の alignment の end（U14）。
            # 描画器は end がこの値から許容内のときだけ、渡された曲の長さまで表示の終わりを延ばす。条件外はキーを書かない
            plan[-1]["until_song_end"] = round(next_start, 3)
        if hold_mode == "sung_end":
            plan[-1]["sung_end"] = None if sung_e is None else round(sung_e, 3)
            plan[-1]["sung_w"] = None if sung_w is None else round(sung_w, 3)
            plan[-1]["sung_d"] = None if sung_d is None else round(sung_d, 3)

    kinetic_fx.assign_techniques(plan, profile, auto_parts=auto_parts, duration=duration, beats=beats, style=style)
    kinetic_bg.assign_backgrounds(plan, profile)
    kinetic_bg.drop_idle_cameras(plan)     # 背景が絵でないショットのうち、カメラが画に何も効かないものは still（W0 レビュー B8。条件は kinetic_bg の説明）
    kinetic_bg.assign_bg_images(plan, backgrounds)
    for cut in plan:
        if cut.get("growl") and not profile.get("kids"):
            # グロウルは技法の割り当て（判子・散らし等）より「揺れて入る」を優先し、
            # 和風の曲なら版ズレで荒らす。甘い歌の部分と一目で別の声だとわかるように
            cut["motion"] = cut["entrance"] = "shake"
            if profile["wa"] and cut.get("texture") in (None, "grain"):
                cut["texture"] = "misregister"
        cut["profile_wa"] = profile["wa"]
        cut["profile_kids"] = profile.get("kids", False)
        if cut["profile_kids"]:
            cut["flash"] = False

    last_flash = -99.0
    for cut in plan:
        if cut["flash"]:
            if cut["land"] - last_flash < MIN_FLASH_GAP:
                cut["flash"] = False
            else:
                last_flash = cut["land"]
    if hold_mode == "sung_end":
        # 退場の長さ ≦ 余韻（判定は _fit_exit_to_tail の1か所）。cap モード（既存の曲）は何もしない
        for cut in plan:
            if not cut.get("hidden"):
                _fit_exit_to_tail(cut)
    return plan


def _fmt(v):
    return "" if v is None else f"{v:.2f}"


def plan_to_markdown(plan, header=None):
    """カット一覧。歌い終わりまで残す方式（sung_end）のプランには W・D・E と食い違い印の列を、
    direction のあるプランには声・余韻の列を足す。既定のプランの出力は変えない。"""
    sung = any("sung_end" in c for c in plan)
    voiced = any("voice" in c for c in plan)
    looked = any("font_role" in c for c in plan)
    staged = any(k in c for c in plan for k in ("impact", "char_times", "karaoke_all_lit", "break_after", "marks", "counter", "solo", "vertical_typeset", "carry", "stack_group", "page_group", "row_lengths", "col_lengths", "hidden", "treat", "row_words", "row_roles", "row_reveal", "text_left", "text_top", "turn", "hold_grid"))
    head = "| # | 時間 | 強さ | 構図 | 動き | 背景 | カメラ | 装飾 | 質感 | 保持 | 退場 | フラッシュ | 背景処理 | 下敷き | 切替 |"
    rule = "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
    if voiced:
        head += " 声 | 余韻 |"
        rule += "---|---|"
    if looked:
        head += " 役 | 差し色 |"
        rule += "---|---|"
    if staged:
        head += " 段3 |"
        rule += "---|"
    if sung:
        head += " W | D | E | 印 |"
        rule += "---|---|---|---|"
    out = list(header or []) + [head, rule]
    for c in plan:
        bg = c["bg"] if isinstance(c["bg"], str) else f"色{c['bg']}"
        row = (
            f"| {c['index']} | {c['start']:.2f}–{c['end']:.2f} | {c['level']} | {c['layout']}{'/' + c['layout_design'] if c.get('layout_design') else ''} | "
            f"{c['motion']} | {bg} | {c.get('camera', '')} | {c.get('decor') or ''} | "
            f"{c.get('texture') or ''} | {c.get('hold') or ''} | {c.get('exit') or ''} | {'●' if c['flash'] else ''} | "
            f"{c.get('bgfx') or ''} | {c.get('under') or ''} | {c.get('wipe') or ''} |"
        )
        if voiced:
            row += f" {c.get('voice') or ''} | {_fmt(c.get('tail'))} |"
        if looked:
            acc = c.get("accent_mode") or ""
            if acc == "rows":
                acc = "rows 段" + ",".join(str(x) for x in c.get("accent_rows") or [])
            row += f" {c.get('font_role') or ''} | {acc} |"
        if staged:
            bits = []
            if c.get("impact"):
                bits.append(f"衝撃 {c['impact']} 着地 {c['land']:.2f}")
            if c.get("karaoke_all_lit"):
                bits.append("全文点灯")
            elif c.get("char_times"):
                bits.append(f"点灯 対応{c.get('karaoke_cover', 0):.0%}")
            if c.get("break_after"):
                bits.append("改行 " + ",".join(f"{k}:{v}" for k, v in sorted(c["break_after"].items())))
            if c.get("counter") is not None:
                sp = c["counter"]
                if isinstance(sp, str):
                    bits.append(f"カウンター {sp}")
                else:
                    bits.append("カウンター " + ",".join(
                        f"{k}={'割れ' if k == 'break' else v}" for k, v in sp.items()))
            if c.get("solo"):
                bits.append("solo")
            if c.get("hidden"):
                bits.append("字幕なし（hidden。開始の時刻だけを基準に残す）")
            if c.get("vertical_typeset"):
                bits.append(f"縦組み(vert) {len(c['rows'])}段 {c.get('vertical_size')}px")
                if c.get("row_roles"):
                    bits.append("段の役 " + ",".join(f"段{k}:{v}" for k, v in sorted(c["row_roles"].items(), key=lambda kv: int(kv[0]))))
            if c.get("align_to_prev"):
                bits.append("前の行の先頭字にそろえる")
            if c.get("treat"):
                bits.append("字の加工 " + "・".join(e["name"] + (f"@{e['at']}" if "at" in e else "") for e in c["treat"]))
            if c.get("row_lengths"):
                bits.append("段の字数 " + ",".join(str(x) for x in c["row_lengths"]))
            if c.get("row_words"):
                bits.append("段の語数 " + ",".join(str(x) for x in c["row_words"]))
            if c.get("row_roles") and not c.get("vertical_typeset"):
                bits.append("段の役 " + ",".join(f"段{k}:{v}" for k, v in sorted(c["row_roles"].items(), key=lambda kv: int(kv[0]))))
            if c.get("text_left") is not None or c.get("text_top") is not None:
                bits.append("位置 " + " ".join(f"{k}={c[k]:g}px" for k in ("text_left", "text_top") if c.get(k) is not None))
            if c.get("hold_grid"):
                hg_ = c["hold_grid"]
                bits.append(f"保持の拍の格子 {c.get('hold_beat_label', '')} 周期{hg_['period']:g}秒 t0={hg_['t0']:g}秒")
            if c.get("turn"):
                bits.append(f"倒す {c['turn']} 頭y={c['turn_head']:g}px")
            if c.get("row_reveal"):
                bits.append("段の出 " + ",".join(f"段{k}:{v:.2f}秒" for k, v in sorted(c["row_reveal"].items(), key=lambda kv: int(kv[0]))))
            if c.get("col_lengths"):
                bits.append("列の字数 " + ",".join(str(x) for x in c["col_lengths"]))
            if c.get("carry"):
                cs = c["carry"]
                bits.append("carry " + (f"{cs['px_s']:g}px/秒 {cs['dir']}" if "px_s" in cs else
                                        ",".join(f"段{k}:{v['px_s']:g}px/秒 {v['dir']}" for k, v in sorted(cs.items()))))
            if c.get("page_group") is not None:
                if c.get("vertical_typeset"):
                    bits.append(f"送り(群{c['page_group']}・前の行を右へ送る・x {c.get('stack_dx', 0):+.1f}px)")
                else:
                    bits.append(f"送り(群{c['page_group']}・前の行を上へ送る)")
            elif c.get("stack_dx") is not None and c.get("stack_group") is None and c.get("vertical_typeset"):
                bits.append(f"右端そろえ(x {c['stack_dx']:+.1f}px)")
            if c.get("stack_group") is not None:
                bits.append(f"列積み(dim {c['stack_dim']:g}・"
                        + ("曲の終わりまで残す" if c['stack_clear_line'] == "end" else f"行{c['stack_clear_line']}の開始で全部消す")
                        + f"・x {c.get('stack_dx', 0):+.1f}px)")
            bits.extend(c.get("marks") or [])
            row += " " + "；".join(bits) + " |"
        if sung:
            w, d = c.get("sung_w"), c.get("sung_d")
            mark = "W≠D" if (w is not None and d is not None and abs(w - d) >= SUNG_MISMATCH_SEC) else ""
            row += f" {_fmt(w)} | {_fmt(d)} | {_fmt(c.get('sung_end'))} | {mark} |"
        out.append(row)
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# 描画の部品

def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _luma(color):
    r, g, b = _hex(color)[:3]
    return (0.299 * r + 0.587 * g + 0.114 * b) / 255


def _darken(color, k):
    r, g, b = _hex(color)[:3]
    return "#%02X%02X%02X" % (int(r * k), int(g * k), int(b * k))


def _readable(color, bg, fallback, gap=0.45):
    """背景と明度が近すぎる文字色を、読める色にする。
    パステルの背景にパステルの差し色を置くと、輪郭は見えても文字が沈む。
    まず色味を保ったまま暗くし、それでも足りなければ本文色に逃がす。"""
    if bg is None:
        return color
    bg_l = _luma(bg)
    if abs(_luma(color) - bg_l) >= gap:
        return color
    for k in (0.8, 0.65, 0.5, 0.4):
        darker = _darken(color, k)
        if abs(_luma(darker) - bg_l) >= gap:
            return darker
    return fallback if abs(_luma(fallback) - bg_l) >= gap else color


def smooth_step(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def _ease_out(p):
    p = min(max(p, 0.0), 1.0)
    return 1 - (1 - p) ** 3


def _lerp(a, b, p):
    return a + (b - a) * p


def _exit_fade_sec(name):
    """exit が "fade:<秒>" なら、その秒数。それ以外は None（"fade" 単体は既定の退場。"fade:" に続く数が読めないときも None）"""
    if isinstance(name, str) and name.startswith("fade:"):
        try:
            sec = float(name.split(":", 1)[1])
        except ValueError:
            return None    # "fade:" や "fade:abc"：数が読めない。呼ぶ側（apply_direction）が行番号つきの RuntimeError にする
        return max(sec, 1.0 / FPS)
    return None


class _Fonts:
    def __init__(self):
        self._cache = {}

    def get(self, path, size):
        # 文字列のパスは従来どおり（キーも読み方も変えない）。look.FontRef は TTC の番号を渡す
        key = (path, size)
        if key not in self._cache:
            if isinstance(path, tuple):
                self._cache[key] = ImageFont.truetype(path[0], size, index=path[1])
            else:
                self._cache[key] = ImageFont.truetype(path, size)
        return self._cache[key]


class _Sprites:
    """1文字の画像と、その変形版（拡大率・角度・不透明度・切り抜き）のキャッシュ。"""

    def __init__(self, fonts):
        self.fonts = fonts
        self.base = {}
        self.xform = {}
        self.echoes = {}

    def glyph(self, ch, font_path, size, fill, stroke, stroke_w):
        key = (ch, font_path, size, fill, stroke, stroke_w)
        g = self.base.get(key)
        if g is None:
            font = self.fonts.get(font_path, size)
            l, t, r, b = font.getbbox(ch, stroke_width=stroke_w)
            w, h = max(r - l, 1), max(b - t, 1)
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(img).text(
                (-l, -t), ch, font=font, fill=_hex(fill) + (255,),
                stroke_width=stroke_w, stroke_fill=_hex(stroke) + (255,),
            )
            g = (img, l, t, font.getlength(ch))
            self.base[key] = g
        return g

    def glyph_v(self, unit, font_path, size, fill, stroke, stroke_w, kana_shift=0.0):
        """縦組み用の1マス（direction で layout: vertical を指定した行だけ）。返り値は glyph と同じ形 (画像, l, t, 送り) だが、
        l・t は字の枠（size × size のマス）の左上からのインクの位置（負もありうる）。ttb の getbbox は字のインクでなく枠を返すので、
        枠の大きさの画面に描いてからインクで切り抜き、枠の中の位置を控える。字形は OpenType の vert（raqm）。
        unit: 1字、または縦中横の2字。—（U+2014）は vert で替わらないので横に描いて90°回す。
        kana_shift: 小書きの仮名を右上へ寄せる量（字の大きさの割合。既定 0）"""
        key = ("v", unit, font_path, size, fill, stroke, stroke_w, kana_shift)
        g = self.base.get(key)
        if g is not None:
            return g
        kinetic_vertical.need_raqm()
        font = self.fonts.get(font_path, size)
        fillc, strokec = _hex(fill) + (255,), _hex(stroke) + (255,)
        cw = size * 3
        canvas = Image.new("RGBA", (cw, 5 * size + size // 2), (0, 0, 0, 0))
        d = ImageDraw.Draw(canvas)
        ox = oy = None     # インクを置く枠の中の位置（None なら縦に描いた画の位置から求める）
        if len(unit) == 2:
            # 縦中横：横に描いて、枠の幅に合わせて横だけ縮める。枠の中央に置く
            d.text((size, size), unit, font=font, fill=fillc, stroke_width=stroke_w, stroke_fill=strokec)
            bb = canvas.getchannel("A").getbbox()
            im = canvas.crop(bb) if bb else Image.new("RGBA", (1, 1), (0, 0, 0, 0))
            if im.width > size:
                im = im.resize((size, im.height), Image.LANCZOS)
            ox, oy = (size - im.width) / 2, (size - im.height) / 2
        elif unit == "\u2014":
            d.text((size, size), unit, font=font, fill=fillc, stroke_width=stroke_w, stroke_fill=strokec)
            bb = canvas.getchannel("A").getbbox()
            im = canvas.crop(bb).rotate(-90, expand=True) if bb else Image.new("RGBA", (1, 1), (0, 0, 0, 0))
            ox, oy = (size - im.width) / 2, (size - im.height) / 2
        else:
            # PIL の ttb は、列に含まれる字の横の箱を合わせた範囲の中心を軸にする。1字だけで描くと、字形が右へ寄った約物（、。っ）が
            # 中央に戻り、基準字と組むと「基準字ごと」列が左へずれる。そこで 基準字（国）・全角空白・描く字 の列を描き、
            # 基準字だけで描いたときの位置との差 dx（＝列のずれ）を測って引く（基準字の位置で合わせる）。
            # 基準字と字は全角空白の1マスで離れるので、字の縁が基準字に重ならず、引き算も切り取りも要らない（縁は枠の外へ出てよい）。
            ref = kinetic_vertical.REF_CHAR
            sep = kinetic_vertical.SEP_CHAR
            split = int(size * 2.5)                      # 基準字（〜2.5マス）と字（3マス〜）の境の行
            rk = ("vref", font_path, size, stroke_w)
            rb = self.base.get(rk)
            if rb is None:
                refcv = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
                ImageDraw.Draw(refcv).text((cw / 2, size), ref, font=font, fill=fillc, stroke_width=stroke_w, stroke_fill=strokec,
                                           direction="ttb", features=["vert"], anchor="mt")
                spcv = Image.new("L", canvas.size, 0)
                ImageDraw.Draw(spcv).text((cw / 2, size), sep, font=font, fill=255, direction="ttb", features=["vert"], anchor="mt")
                if spcv.getbbox() or not refcv.getchannel("A").getbbox():
                    from look import LookError
                    raise LookError(f"縦組み: この書体には全角空白（U+3000）か基準字「{ref}」の字形がありません。字の位置を測れないので止めました")
                rb = self.base[rk] = refcv.getchannel("A").getbbox()[0]
            d.text((cw / 2, size), ref + sep + unit, font=font, fill=fillc, stroke_width=stroke_w, stroke_fill=strokec,
                   direction="ttb", features=["vert"], anchor="mt")
            alpha = canvas.getchannel("A")
            top = alpha.crop((0, 0, cw, split)).getbbox()
            dx = (top[0] - rb) if top else 0            # 列が基準字だけのときより右へずれた量
            low = canvas.crop((0, split, cw, canvas.height))
            bb = low.getchannel("A").getbbox()
            if bb:
                im = low.crop(bb)
                ox, oy = bb[0] - dx - (cw / 2 - size / 2), split + bb[1] - 3 * size
                if unit in kinetic_vertical.SMALL_KANA and kana_shift:
                    ox += kana_shift * size
                    oy -= kana_shift * size
            else:
                im = Image.new("RGBA", (1, 1), (0, 0, 0, 0))
                ox = oy = size / 2
        g = (im, ox, oy, size * kinetic_vertical.PITCH)
        self.base[key] = g
        return g

    def inked(self, g, key, ink, salt=None):
        """読み字に質感（かすれ）を掛けた1字。g は glyph・glyph_v の返り値（画像, l, t, 送り）、key はその字のキー。
        字の画像の不透明度（縁を含む）のインクを抜く。雑音は (字・画像の大きさ) で固定（色・時間は含まない）。
        既存の glyph のキーは変えない（ink の指定が無い行はここを通らない）。戻り値は (g, key) と同じ形。
        treat の fill（kinetic_treat）は ink のモードを増やす形：縞・斜線・階調は不透明度だけ（ink_alpha）、上下二色・交互の色は色も替える（ink_rgba）。
        salt：g が元の字のスプライトから加工されている（平体・斜体など）ときの署名。キャッシュの鍵に入れる。
        direction の ink（mode と amount だけ）は今までの鍵のまま"""
        simple = set(ink) <= {"mode", "amount"} and salt is None
        ikey = ("ink", key, ink["mode"], ink.get("amount")) if simple else ("ink", key, tuple(sorted(ink.items())), salt)
        hit = self.base.get(ikey)
        if hit is None:
            img = g[0]
            nk = (str(key[1] if key[0] == "v" else key[0]), img.size[0], img.size[1], 0)
            if ink["mode"] in kinetic_points.FILL_RGBA_MODES:
                im2 = kinetic_points.ink_rgba(img, ink, nk)
            else:
                a = kinetic_points.ink_alpha(img.getchannel("A"), ink, nk)
                im2 = img.copy()
                im2.putalpha(a)
            hit = (im2, g[1], g[2], g[3])
            self.base[ikey] = hit
        return hit, ikey

    def treated(self, g, key, sig, build):
        """字の加工（edge・fill・warp）を焼いた1字。キャッシュは base（元の字のキー＋意匠の署名）。build(g) は ((画像, l, t, 送り), 形) を返す
        （形＝影の元になる穴のない字の形。L）。戻り値 (g, 新しいキー, 形)"""
        tkey = ("treat", sig, key)
        hit = self.base.get(tkey)
        if hit is None:
            hit = build(g)
            self.base[tkey] = hit
        return hit[0], tkey, hit[1]

    def outlined(self, ch, font_path, size, fill, outline):
        """太い外側の縁取り＋文字色の細い縁取り（細い書体を太く見せる）。"""
        key = ("outlined", ch, font_path, size, fill, outline)
        g = self.base.get(key)
        if g is None:
            font = self.fonts.get(font_path, size)
            sw_out = max(size // 9, 6)
            sw_in = max(size // 28, 2)
            l, t, r, b = font.getbbox(ch, stroke_width=sw_out)
            w, h = max(r - l, 1), max(b - t, 1)
            img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.text((-l, -t), ch, font=font, fill=_hex(outline) + (255,),
                   stroke_width=sw_out, stroke_fill=_hex(outline) + (255,))
            d.text((-l, -t), ch, font=font, fill=_hex(fill) + (255,),
                   stroke_width=sw_in, stroke_fill=_hex(fill) + (255,))
            g = (img, l, t, font.getlength(ch))
            self.base[key] = g
        return g

    def neon(self, ch, font_path, size, color):
        key = ("neon", ch, font_path, size, color)
        g = self.base.get(key)
        if g is None:
            font = self.fonts.get(font_path, size)
            sw = max(size // 28, 3)
            pad = size // 6
            l, t, r, b = font.getbbox(ch, stroke_width=sw)
            w, h = r - l + pad * 2, b - t + pad * 2
            outline = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(outline).text(
                (pad - l, pad - t), ch, font=font, fill=(0, 0, 0, 0),
                stroke_width=sw, stroke_fill=_hex(color) + (255,),
            )
            glow = outline.filter(ImageFilter.GaussianBlur(max(size // 16, 4)))
            glow.putalpha(glow.getchannel("A").point(lambda v: min(int(v * 2.2), 255)))
            core = Image.new("RGBA", (w, h), (0, 0, 0, 0))
            ImageDraw.Draw(core).text(
                (pad - l, pad - t), ch, font=font, fill=(0, 0, 0, 0),
                stroke_width=max(sw // 3, 1), stroke_fill=(255, 255, 255, 255),
            )
            img = Image.alpha_composite(Image.alpha_composite(glow, outline), core)
            g = (img, l - pad, t - pad, font.getlength(ch))
            self.base[key] = g
        return g

    def echo(self, text, color):
        key = (text, color)
        im = self.echoes.get(key)
        if im is None:
            size = int(min(1500 / max(len(text), 1), 900))
            font = self.fonts.get(FONT_HEAVY, size)
            l, t, r, b = font.getbbox(text)
            im = Image.new("RGBA", (max(r - l, 1), max(b - t, 1)), (0, 0, 0, 0))
            ImageDraw.Draw(im).text((-l, -t), text, font=font, fill=color + (255,))
            im.putalpha(im.getchannel("A").point(lambda v: int(v * 0.08)))
            self.echoes[key] = im
        return im

    def transformed(self, key, img, scale, angle, alpha, crop_top, crop_right, alpha_step=10):
        """alpha_step: 不透明度の刻み（既定 10 ＝ 0.1 刻み）。karaoke だけ 20（0.05 刻み）。
        0.65 は 0.1 刻みだと 0.6 に丸められる（round(6.5) == 6）ので、細かい刻みを渡す"""
        sq = round(scale / 0.02) * 0.02
        aq = round(angle)
        alq = round(alpha * alpha_step) / alpha_step
        ctq = round(crop_top * 20) / 20
        crq = round(crop_right * 20) / 20
        k = (key, sq, aq, alq, ctq, crq)
        out = self.xform.get(k)
        if out is not None:
            return out
        if len(self.xform) > 6000:
            self.xform.clear()
        im = img
        if ctq > 0 or crq > 0:
            w, h = im.size
            box = (0, int(h * ctq), max(int(w * (1 - crq)), 0), h)
            if box[2] <= 0 or box[1] >= h:
                self.xform[k] = None
                return None
            cropped = Image.new("RGBA", im.size, (0, 0, 0, 0))
            cropped.paste(im.crop(box), (box[0], box[1]))
            im = cropped
        if abs(sq - 1.0) > 1e-6:
            w, h = im.size
            nw, nh = max(int(w * sq), 1), max(int(h * sq), 1)
            im = im.resize((nw, nh), Image.BILINEAR)
        if aq:
            im = im.rotate(aq, resample=Image.BILINEAR, expand=True)
        if alq < 1.0:
            a = im.getchannel("A").point(lambda v: int(v * alq))
            im = im.copy()
            im.putalpha(a)
        self.xform[k] = im
        return im


def shatter_pieces(im, q, seed):
    """1枚の画像を4片に割り、片ごとに違う向きへ飛ばして落とす。q は 0〜1 の進み。
    戻り値: [(片の画像, 片の左上の x, 片の左上の y, x のずれ, y のずれ)]。貼る位置は int(基準 x + x0 + ox)（足す順を変えない）。
    seed は 乱数の種（文字の退場では 字の順×4＋カット番号。片 k は seed + k）。文字の退場とカウンターの割れの両方が使う"""
    w_, h_ = im.size
    mx, my = w_ // 2, h_ // 2
    out = []
    for k, (x0, y0, x1, y1, sx, sy) in enumerate((
            (0, 0, mx, my, -1, -1), (mx, 0, w_, my, 1, -1),
            (0, my, mx, h_, -1, 1), (mx, my, w_, h_, 1, 1))):
        if x1 <= x0 or y1 <= y0:
            continue
        piece = im.crop((x0, y0, x1, y1))
        j = kinetic_fx._hash01(seed + k)
        ox = sx * (30 + 150 * j) * q * q
        oy = sy * (20 + 90 * (1 - j)) * q * q + 150 * q * q * q
        out.append((piece, x0, y0, ox, oy))
    return out


def plain_cut_colors(c, palette, kids, style):
    """従来の経路（テーマなし）のカットの色。戻り値 (colors=(本文色, 縁の色, 差し色), palette_bg)。背景が画像のカットは palette_bg=None。
    描画器の組み立てと、自動の割り当てが置いた意匠を試しに組む所（kinetic_auto）が、同じこの関数を呼ぶ（色の決め方を2か所に持たない）"""
    if c["bg"] == "image":
        if kids:
            colors = ("#3A2A5A", "#FFFFFF", "#FF4F9A")
        else:
            colors = ("#FFFFFF", "#0B0B0F", style.get("caption_color", "#FF3B70"))
        return colors, None
    bg, text, stroke, accent = palette[c["bg"]]
    return (text, stroke, accent), bg


def trial_cut(plan, j, ctx):
    """自動の割り当て（kinetic_auto）が plan[j] に置いた構図の意匠・字の加工の意匠が、描画器と同じ _Cut の組み立てで組めるかを試す。
    通れば None、止まれば理由の文。plan は書き換えない（行の写しで組む）。色は plain_cut_colors（描画器の従来の経路と同じ関数）。
    ctx＝{"beats", "style", "kids", "wa"}。プランの profile_kids・profile_wa は build_plan が後から入れるので、ここで補う"""
    c = dict(plan[j], profile_kids=bool(ctx.get("kids")), profile_wa=bool(ctx.get("wa")))
    palette = KIDS_PALETTE if ctx.get("kids") else DEFAULT_PALETTE
    colors, palette_bg = plain_cut_colors(c, palette, bool(ctx.get("kids")), ctx.get("style") or {})
    try:
        _Cut(c, _shared_sprites(), colors, palette_bg, ctx.get("beats"))
    except Exception as e:      # 組めない（LookError・RuntimeError・DesignError ほか）。意匠の側の理由で引き直すので、種類は問わない
        return f"{type(e).__name__}: {e}"
    return None


class _Cut:
    """1カット分の文字配置（基準サイズ・回転なしの状態）を持つ。"""

    def __init__(self, cut, sprites, colors, palette_bg, beats=None, look=None):
        """look: テーマの役を当てるカットだけ渡す（_look_context の結果）。None なら従来どおり"""
        self.cut = cut
        self.look_notes = []
        self.mot = None                    # W6 の動き（kinetic_motion）を持つカットだけ、組んだ後に Runtime を置く
        self.palette_bg = palette_bg       # W6 の動きの色の語彙（kinetic_motion_rt.Runtime.pal）が読む
        self._look_sub = (look or {}).get("sub")
        if look is not None:
            look = dict(look, tracking=float(cut.get("tracking", look["tracking"])))   # 行ごとの字間の上書き
        self._shared = sprites
        self.colors = colors
        self.beats = beats or []
        text_color, stroke_color, accent = colors
        level = cut["level"]
        rows = cut["rows"]
        vertical = cut["layout"] == "vertical"
        new_layout = cut["layout"] in kinetic_layout.PRINCIPLES      # 構図の原理（kinetic_layout）。字の置き場と面を原理が決める
        self.layout_info = None                                      # 構図の原理の行：意匠・面の色・字と面の比・注（look_report）
        self.layers = []                                              # 面・格子・区画（new_layout の行だけ。遅延で作る）
        self.has_face = False                                         # arrange が実際に面（層か札）を返したか（_has_layers との一致の確認用。判定そのものは _has_layers）
        vt = (vertical or new_layout) and bool(cut.get("vertical_typeset"))   # direction で指定した縦組み（新しい組版。従来の縦組みは vt=False のまま）
        if vt and (cut.get("profile_kids") or cut.get("entrance") == "neon"):
            raise RuntimeError(f"行{cut['index']}: 縦組み（vert）は子ども向けの書体・neon の入りには使えません")
        if vt and cut.get("entrance", "cut") not in kinetic_vertical.ENTRANCES:
            raise RuntimeError(f"行{cut['index']}: 縦組み（vert）では入り '{cut.get('entrance')}' は使えません"
                               f"（使える入り: {', '.join(kinetic_vertical.ENTRANCES)}）")
        text_left, text_top = cut.get("text_left"), cut.get("text_top")     # 全段の行の頭の x・1段目の上端の y（px。layout: center の横組みの行だけ）
        if (text_left is not None or text_top is not None) and (look is None or vt or cut["layout"] != "center"):
            from look import LookError
            raise LookError(f"行{cut['index']}: text_left・text_top はテーマを使う曲の layout: center の横組みの行だけに使えます（この行の構図は {cut['layout']}）。"
                            f"direction の行に layout: center を書いてください（書かないと構図が自動で選ばれる）")
        turn = cut.get("turn")
        if turn:
            from look import LookError
            if look is None or vt or cut["layout"] != "center" or cut.get("entrance", "cut") != "cut" or turn != "right" or cut.get("turn_head") is None:
                raise LookError(f"行{cut['index']}: turn（行を倒す）はテーマを使う曲の layout: center・入り cut の横組みの行で、turn: \"right\" と turn_head を書いたときだけ使えます"
                                f"（この行の構図は {cut['layout']}、入りは {cut.get('entrance')}）。direction の行に layout: center を書いてください")
            if text_left is not None or text_top is not None or cut.get("row_roles") or cut.get("row_reveal") or cut.get("treat") or cut.get("accent_mode") == "glow":
                raise LookError(f"行{cut['index']}: turn は text_left・text_top・row_roles・row_reveal・treat・accent: glow と一緒に使えません（text_y は direction の検査が止める。プランの text_y は既定値 0.5 が入るので見ない）")
        if cut.get("row_roles") and not vt and (look is None or cut["layout"] != "center"):
            from look import LookError
            raise LookError(f"行{cut['index']}: 横組みの row_roles はテーマを使う曲の layout: center の行だけに使えます（この行の構図は {cut['layout']}）。"
                            f"direction の行に layout: center を書いてください")
        if cut.get("row_reveal") and (vt or new_layout or cut["layout"] == "vertical" or cut.get("entrance") != "cut" or kinetic_motion_rt.uses_motion(cut)):
            from look import LookError
            raise LookError(f"行{cut['index']}: row_reveal は入り cut の横組みの行だけに使えます（karaoke・W6 の動き・縦組み・構図の原理とは一緒に書けない）")
        kana_shift = float(cut.get("vertical_kana_shift", 0.0))
        font_path = FONT_QUIET if level == 1 else FONT_HEAVY
        if cut.get("profile_kids"):
            font_path = FONT_KIDS
        if look is not None:
            font_path = look["font"]   # look.FontRef（パスと TTC の番号）
        if cut.get("profile_kids"):
            accent = _readable(accent, palette_bg, text_color)
            colors = (text_color, stroke_color, accent)
        emphasis = bool(cut.get("emphasis"))
        neon = cut.get("entrance") == "neon"
        # 字の加工（treat。direction で名指しした行だけ。kinetic_treat）。無い行は何も変わらない
        # プランの treat も direction と同じ検査（個数・原理の重複・at・組み合わせ）に通す（kinetic_plan.json を手で直す道があるため）
        self.treats = kinetic_treat.check_cut(cut, look) if cut.get("treat") else []
        self.t_edge, self.t_shadow, self.t_fill, self.t_mark, self.t_warp = (kinetic_treat.pick(self.treats, pr_) for pr_ in kinetic_treat.PRINCIPLES)
        self.treat_layers = []            # mark の層（字の下 under／字の上 over。kinetic_layout の層の仕組み）
        self.treat_ext = (0.0, 0.0, 0.0, 0.0)     # shadow・mark・warp が字の外へ出す量（左, 上, 右, 下）。縁（edge）は画像に焼くので _bounds に入る
        self.treat_info = None
        self.bouten_spec = None
        self.t_invert = set()
        self._sils = {}
        self._key_flats = set()
        self.tpal = None
        if self.treats:
            if cut.get("profile_kids") or neon:
                raise RuntimeError(f"行{cut['index']}: 字の加工（treat）は子ども向けの書体・neon の入りには掛けません")
            self.tpal = kinetic_treat.make_pal(text_color, palette_bg if palette_bg is not None else stroke_color, accent, stroke_color,
                                               (look or {}).get("sub"))
            if self.t_mark is not None and self.t_mark["name"] == "bouten":
                self.bouten_spec = self.t_mark["d"]
            if self.t_warp is not None and look is None:
                raise RuntimeError(f"行{cut['index']}: 字の変形（warp）はテーマ付きの道（役の書体で幅を決める）だけに掛けます")
            if ((self.t_warp is not None or (self.t_mark is not None and self.t_mark["name"] != "bouten"))
                    and cut["layout"] not in ("center", "left", "right", "diagonal") and not vt and not new_layout):
                from look import LookError
                raise LookError(f"行{cut['index']}: 字の加工 {', '.join(r_['full'] for r_ in self.treats if r_['principle'] in ('warp', 'mark'))} は"
                                   f" 構図 center・left・right・diagonal・vertical（direction で指定した縦組み）の行だけに掛けます（この行は {cut['layout']}。direction で layout を書いてください）")
        self.overlay = None
        # karaoke（歌い進みの点灯）。未点灯の濃さは配色の組の指定が先、無ければ direction の karaoke
        self.karaoke = cut.get("entrance") == "karaoke" and look is not None
        kcfg = cut.get("karaoke") or {}
        self.unlit = float((look or {}).get("unlit_opacity") or kcfg.get("unlit_opacity", 0.65))
        # 入替の行（前の行の表示が次の行の開始まで続く行）は、0.15 秒かけず 0 フレームで未点灯の濃さで出す（動き §10-8 ①）
        self.hard_in = bool((look or {}).get("hard_in"))
        self.light_frames = int(kcfg.get("light_frames", 3))
        self.glow = None
        # 長い影（texture == long_shadow）用。文字の形をアクセント色の暗い版で塗った画像を1字ずつ持つ
        self._shadows = {}
        self.shadow_color = _darken(accent, 0.55)

        latin = bool(cut.get("latin"))

        def weight(row):
            if latin:
                # 欧文は1字が全角の約6割の幅。文字数のままだと小さくなりすぎる（幅は後で実寸で詰める）
                return max(len(row) * 0.6, 1)
            if not emphasis:
                return max(len(row), 1)
            return max(sum(1.0 if kinetic_fx._is_kanji(ch) else 0.66 for ch in row), 1)

        def row_size(row):
            n = weight(row)
            if vertical:
                return max(min(int(1500 / n), 320 if cut["tier"] == 1 else 220), 60)
            budget = TEXT_WIDTH if cut["layout"] in ("center", "diagonal") else TEXT_WIDTH_NARROW
            kids = bool(cut.get("profile_kids"))
            if cut["tier"] == 1:
                cap = 480 if n <= 2 else 400 if n <= 4 else 300
            else:
                cap = 300 if kids else 210
            if len(rows) >= 2:
                if level == 1:
                    cap = min(cap, 300 if kids else 210)
                elif kids:
                    # 子ども向けは行数が増えても大きく。幅は実寸で詰めるので溢れない
                    cap = 400 if n <= 2 else 360 if n <= 4 else 320
                else:
                    cap = 400 if n == 1 else 340 if n <= 2 else 300 if n <= 3 else 260
            return max(min(int(budget / n), cap), 60)

        if new_layout and not vt:
            sizes = [60] * len(rows)      # 大きさは構図が決める（kinetic_layout.arrange）。ここは仮の値
        elif vt:
            # 縦組み（vert）：段の切り方と大きさはプランを作るときに決めてある（kinetic_vertical.arrange）。全段を同じ大きさに
            sizes = [int(cut["vertical_size"])] * len(rows)
        elif look is not None:
            # 役の書体：字間・行送り・上限下限 px。下限を割ったら改行を増やして組み直す（縮小で収めない）。
            # 全段を同じ大きさにする（段ごとの大きさの差は使わない）
            plan_rows = len(rows)
            rows, size_each, self.look_notes = self._fit_look_rows(rows, look, cut, sprites)
            if (cut.get("accent_mode") == "rows" or cut.get("row_lengths") or cut.get("row_words") or cut.get("row_roles")
                    or cut.get("row_reveal")) and len(rows) != plan_rows and look.get("strict"):
                from look import LookError
                raise LookError(f"行{cut['index']}: accent: rows／row_lengths／row_words／row_roles／row_reveal の行の段が、描くときに {plan_rows} 段から {len(rows)} 段に増えました"
                                f"（幅・下限 px のため）。段が指定とずれるので止めました。max_px・min_px・字数を見直してください")
            sizes = [size_each] * len(rows)
        elif vertical or cut.get("profile_kids"):
            # 段ごとに大きさが変わると、2文字の段だけ巨大になって落ち着かない
            sizes = [min(row_size(r) for r in rows)] * len(rows)
        else:
            sizes = [row_size(r) for r in rows]
            # 実際に描いたときの横幅で詰める。文字数からの見積もりだけだと、
            # 書体ごとの字送りや強調の縮小でずれて、端のUIに重なることがある。
            safe_w = TEXT_WIDTH if cut["layout"] in ("center", "diagonal") else TEXT_WIDTH_NARROW

            def row_width(row, s):
                return sum(
                    sprites.fonts.get(
                        font_path,
                        int(s * 0.66) if emphasis and not kinetic_fx._is_kanji(ch) else s,
                    ).getlength(ch)
                    for ch in row
                )

            # 縁取り（白フチ）は字送りの外側に出るので、その分を見込む
            for ri, row in enumerate(rows):
                while sizes[ri] > 60 and row_width(row, sizes[ri]) * 1.09 > safe_w:
                    sizes[ri] = max(int(sizes[ri] * 0.94), 60)
        if cut.get("size_scale"):
            # カット設計で手動指定した文字の縮尺（既定は無し＝変えない）
            sizes = [max(int(z * float(cut["size_scale"])), 40) for z in sizes]
        size = max(sizes)
        self.size = size

        # 行の中で一番長い漢字の連なり（強調する語）
        emph_idx = set()
        if emphasis:
            flat = "".join(rows)
            best, cur = (0, 0), None
            for k, ch in enumerate(flat + " "):
                if kinetic_fx._is_kanji(ch):
                    cur = k if cur is None else cur
                elif cur is not None:
                    if k - cur > best[1] - best[0]:
                        best = (cur, k)
                    cur = None
            emph_idx = set(range(*best))
        mis_colors = [accent, "#F2C200"] if cut.get("texture") == "misregister" else []

        kids_style = bool(cut.get("profile_kids"))

        self.read_ink = cut.get("read_ink")    # 読み字の質感（direction の行の ink。kasure だけ）
        if self.read_ink:
            if self.karaoke:
                raise RuntimeError(f"行{cut['index']}: 読み字の ink は karaoke の行には掛けません（未点灯の濃さの基準が崩れる）")
            if kids_style or neon:
                raise RuntimeError(f"行{cut['index']}: 読み字の ink は子ども向けの書体・neon の入りには掛けません")

        def make_glyph(draw_ch, fpath, gsize, fill, stroke, sw, vert=None, flat=None, wp=None):
            g_, k_ = base_glyph(draw_ch, fpath, gsize, fill, stroke, sw, vert)
            if flat is None or not self.treats:
                return g_, k_
            return self._treat_sprite(sprites, g_, k_, draw_ch, gsize, flat, wp)

        def base_glyph(draw_ch, fpath, gsize, fill, stroke, sw, vert=None):
            use_v = vt if vert is None else vert      # 構図の原理は、1字ごとに縦組みの字形かを決める（既定は行の縦組みと同じ）
            if self.read_ink:
                if gsize < kinetic_points.READ_INK_MIN_PX:
                    raise RuntimeError(f"行{cut['index']}: 読み字の ink は字 {kinetic_points.READ_INK_MIN_PX}px 以上だけです（この行は {gsize}px）。"
                                       f"小さい字にかすれを掛けると読めない")
                if use_v:
                    g0, k0 = (sprites.glyph_v(draw_ch, fpath, gsize, fill, stroke, sw, kana_shift),
                              ("v", draw_ch, fpath, gsize, fill, stroke, sw, kana_shift))
                else:
                    g0, k0 = sprites.glyph(draw_ch, fpath, gsize, fill, stroke, sw), (draw_ch, fpath, gsize, fill, stroke, sw)
                return sprites.inked(g0, k0, self.read_ink)
            if kids_style:
                return sprites.outlined(draw_ch, fpath, gsize, fill, "#FFFFFF"), ("outlined", draw_ch, fpath, gsize, fill)
            if neon:
                return sprites.neon(draw_ch, fpath, gsize, accent if fill == accent else "#FF5FA2"), ("neon", draw_ch, fpath, gsize, fill)
            if use_v:
                return (sprites.glyph_v(draw_ch, fpath, gsize, fill, stroke, sw, kana_shift),
                        ("v", draw_ch, fpath, gsize, fill, stroke, sw, kana_shift))
            return sprites.glyph(draw_ch, fpath, gsize, fill, stroke, sw), (draw_ch, fpath, gsize, fill, stroke, sw)

        # 段ごとに、最後の段（またはHookの末尾2文字）をアクセント色にする
        cut_accent_idx = set(cut.get("accent_idx") or [])
        if self.treats:
            self._setup_treat_flats(cut, rows, cut_accent_idx)
        glyphs = []
        turn_row_ws = []
        order = 0
        flat_i = 0
        row_hs = [sz * (look["leading"] if look is not None else 1.1) for sz in sizes]
        total_h = sum(row_hs)
        self.block_h = total_h              # 塊の高さ（段の数 × 大きさ × 行送り）。page.axis: "up" が、歌っている行の1段目の上端（アンカーの y − 塊の高さ/2）を読む
        y_cursor = -total_h / 2
        vt_wp = None
        vt_cell0 = None
        if vt and self.t_warp is not None:
            # 縦組みの字の変形（warp）：字ごとの大きさ・伸縮・送りの倍率（warp_params_v）。送りは字の高さの倍率 k × sy で、列の中の字の位置は送りの積み上げで決める
            # （変形の無い行は、この枝を通らず、今までの式 (ci+0.5)*size*PITCH のまま）
            vt_wp, vt_cell0, vt_ext = [], [], []
            fi_ = 0
            for ri_, row_ in enumerate(rows):
                us_ = kinetic_vertical.units_of(row_)
                ps_ = [kinetic_treat.warp_params_v(self.t_warp["d"], fi_ + ci0_, u_, sizes[ri_]) for u_, ci0_ in us_]
                hang_ = len(row_) > 1 and row_[-1] in kinetic_vertical.HANG
                cells_ = [sizes[ri_] * kinetic_vertical.PITCH * p_["pitch"] for p_ in ps_]
                starts_, acc_ = [], 0.0
                for c_ in cells_:
                    starts_.append(acc_)
                    acc_ += c_
                vt_wp.append(ps_)
                vt_cell0.append((starts_, cells_))
                vt_ext.append(acc_ - (0.5 * cells_[-1] if hang_ else 0.0))        # ぶら下げた末尾の約物は 0.5 マスと数える（kinetic_vertical.col_extent と同じ）
                fi_ += len(row_)
        if vt:
            if vt_wp is None:
                vt_top = -max(kinetic_vertical.row_extent(r) for r in rows) * sizes[0] * kinetic_vertical.PITCH / 2   # 段の頭をそろえる
            else:
                vt_top = -max(vt_ext) / 2
        for ri, row in enumerate(() if new_layout else rows):
            rsize = sizes[ri]
            rg_ = cut.get("row_gaps")
            row_gap_idx = set(rg_[ri]) if (rg_ and ri < len(rg_) and not vertical) else set()
            stroke_w = max(rsize // 24, 3) if palette_bg is None else max(rsize // 40, 2)
            row_h = rsize * 1.12
            accent_row = len(rows) >= 2 and ri == len(rows) - 1
            row_font = ((look or {}).get("row_fonts") or {}).get(ri, font_path)     # 段の書体（段の役があれば。幅の見積もりも描くのも同じ書体）
            if vt:
                pass
            elif vertical:
                x0 = -(len(rows) - 1) * row_h / 2 + (len(rows) - 1 - ri) * row_h - rsize / 2
                y = -len(row) * rsize * 1.02 / 2
            else:
                def csize(ch):
                    if emphasis and not kinetic_fx._is_kanji(ch):
                        return int(rsize * 0.66)
                    return rsize
                if self.t_warp is not None:
                    # 字の変形（warp）：字ごとの大きさ・横幅の倍率。幅の見積もり（_fit_look_rows）と同じ関数（kinetic_treat.warp_params・warp_gsize）で決める
                    wrow = [kinetic_treat.warp_params(self.t_warp["d"], flat_i + k_, ch_, rsize) for k_, ch_ in enumerate(row)]
                    row_w = sum(sprites.fonts.get(row_font, kinetic_treat.warp_gsize(rsize, w_["k"])).getlength(ch) * w_["sx"]
                                for ch, w_ in zip(row, wrow))
                else:
                    wrow = None
                    row_w = sum(sprites.fonts.get(row_font, csize(ch)).getlength(ch) for ch in row)
                if look is not None:
                    row_w += look["tracking"] * rsize * (len(row) - 1)
                row_w += 0.5 * rsize * len(row_gap_idx)      # 段の中の全角スペース（0.5字。row_lengths。T35 U11）
                # 弧に沿わせるときの半径。段が長いほど緩い弧にして、端が落ちすぎないようにする
                arc_r = max(row_w * 1.5, 700.0) if cut["layout"] == "arc" else 0.0
                if cut["layout"] == "left":
                    x = -row_w / 2 - ROW_SHIFT_BASE + ri * ROW_SHIFT_STEP
                elif cut["layout"] == "right":
                    x = -row_w / 2 + ROW_SHIFT_BASE - ri * ROW_SHIFT_STEP
                else:
                    x = -row_w / 2
                if text_left is not None:
                    x = text_left - VIDEO_SIZE[0] / 2     # 全段の行の頭（字の送りの原点）をそろえる。アンカーの x は画面の中央
                if turn:
                    x = 0.0                               # 倒す行：全段の頭（字の送りの原点）を同じ局所の x にそろえる。塊の中心へのずらしは段の幅が出そろった後（下）
                    turn_row_ws.append(row_w)
                y0 = y_cursor
                y_cursor += row_hs[ri]
            cells = kinetic_vertical.units_of(row) if vt else [(c_, i_) for i_, c_ in enumerate(row)]
            for ci, (ch, ci0) in enumerate(cells):
                unit_first = flat_i
                if row_gap_idx and ci0 in row_gap_idx:
                    x += 0.5 * rsize          # 段の中の全角スペース分の空き（0.5字）
                if look is not None:
                    # テーマの差し色の付け方（accent_mode）。段の最後・末尾2文字を差し色にする既存の規則は使わない
                    mode = cut.get("accent_mode", "none")
                    is_accent = mode == "fill" or (mode in ("key_word", "rows") and any((flat_i + d) in cut_accent_idx for d in range(len(ch))))
                elif emphasis:
                    is_accent = flat_i in emph_idx
                else:
                    if latin:
                        # 欧文は末尾2文字ではなく最後の1語を差し色に
                        is_accent = accent_row or (level == 3 and len(rows) == 1 and " " in row and ci0 > row.rfind(" "))
                    else:
                        is_accent = accent_row or (level == 3 and len(rows) == 1 and len(row) >= 4 and ci0 >= len(row) - 2)
                flat_i += len(ch)
                fill = accent if is_accent else text_color
                stroke = stroke_color
                if is_accent and palette_bg is not None and _hex(accent) == _hex(stroke_color):
                    stroke = text_color
                draw_ch = ch if vt else VERTICAL_MAP.get(ch, ch) if vertical else ch
                wp = wrow[ci0] if (self.t_warp is not None and not (vt or vertical)) else None
                if vt_wp is not None:
                    wp = dict(vt_wp[ri][ci], v=True)
                    gsize = kinetic_treat.warp_gsize(rsize, wp["k"])
                    wp["em"] = gsize
                else:
                    gsize = rsize if vertical else (kinetic_treat.warp_gsize(rsize, wp["k"]) if wp is not None else csize(ch))
                gsw = max(gsize // 24, 3) if palette_bg is None else max(gsize // 40, 2)
                if look is not None:
                    stroke, gsw = self._look_stroke(look, cut, gsize, fill, accent, palette_bg)
                tflat = unit_first if self.treats else None
                if tflat is not None:
                    if tflat in self.t_invert:
                        fill = self.tpal["bg"]       # 反転する字（mark/reverse・mark/spot）：地の色で描く
                        if look is not None:
                            stroke, gsw = self._look_stroke(look, cut, gsize, fill, accent, palette_bg)
                    if self.t_edge is not None and self._treat_on(self.t_edge, tflat, ch):
                        stroke, gsw = fill, 0         # edge を名指しした字：縁は edge が決める（_look_stroke の自動は掛けない）
                fpath = row_font
                g, key = make_glyph(draw_ch, fpath, gsize, fill, stroke, gsw, flat=tflat, wp=wp)
                alt = None
                if self.karaoke and is_accent:
                    # 差し色の字は、未点灯のあいだ本文色で描くので、本文色のスプライトも持つ（点灯の 3 フレームで入れ替える）
                    st2, gsw2 = self._look_stroke(look, cut, gsize, text_color, accent, palette_bg)
                    if tflat is not None and self.t_edge is not None and self._treat_on(self.t_edge, tflat, ch):
                        st2, gsw2 = text_color, 0
                    alt_g, alt_key = make_glyph(draw_ch, fpath, gsize, text_color, st2, gsw2, flat=tflat, wp=wp)
                    alt = (alt_key, alt_g[0])
                img, l, t, adv = g
                w, h = img.size
                foot_dy = None       # 字の画像の中心から、その字の書体のベースラインまでの縦の距離（横組みの字だけ。斜めの支点を足にする保持が読む）
                if vt and vt_wp is not None:
                    # 変形のある縦組みの行：マス（送りの積み上げ）の中心から、枠（大きさ gsize）の中のインクの位置の分だけずらした画像の中心
                    starts_, cells_ = vt_cell0[ri]
                    cx = ((len(rows) - 1) / 2 - ri) * rsize * kinetic_vertical.COL_PITCH + (l + w / 2 - gsize / 2) + wp["dx"]
                    cy = vt_top + starts_[ci] + cells_[ci] / 2 + (t + h / 2 - gsize / 2)
                    angle = wp["deg"]
                elif vt:
                    # 字の枠（マス）で揃える。マスの中心から、枠の中のインクの位置（l・t）の分だけずらした画像の中心
                    cx = ((len(rows) - 1) / 2 - ri) * rsize * kinetic_vertical.COL_PITCH + (l + w / 2 - rsize / 2)
                    cy = vt_top + (ci + 0.5) * rsize * kinetic_vertical.PITCH + (t + h / 2 - rsize / 2)
                    angle = 0
                elif vertical:
                    cx = x0 + rsize / 2
                    cy = y + rsize * 1.02 * ci + rsize / 2
                    angle = 0
                else:
                    drop = (rsize - gsize) * 0.78
                    if wp is not None and self.t_warp["name"] != "emphasis":
                        drop = 0.0                    # 変形の意匠は字の枠の上端をそろえる（見本と同じ）。emphasis だけは既存の仮名の落とし方
                    cx = x + l + w / 2
                    cy = y0 + t + h / 2 + drop + (wp["dy"] if wp is not None else 0.0)
                    if wp is None and not arc_r:
                        foot_dy = sprites.fonts.get(fpath, gsize).getmetrics()[0] - (t + h / 2)       # cy が drop を含むので、ここでは足さない
                    x += adv + (look["tracking"] * gsize if look is not None else 0)
                    angle = wp["deg"] if wp is not None else 0
                    if arc_r:
                        # 行の中心からの距離を角度に読み替え、円周上へ。文字も接線の向きに傾ける
                        # （cx は行の中心が 0。ここに row_w/2 を足すと行ごと片側へ寄る）
                        theta = cx / arc_r
                        cx = arc_r * math.sin(theta)
                        cy = cy - arc_r * (1 - math.cos(theta)) * (1 if ri % 2 == 0 else -1)
                        angle = -math.degrees(theta) * (1 if ri % 2 == 0 else -1)
                mis = []
                for mc in ([] if vt else mis_colors):
                    mg = sprites.glyph(draw_ch, font_path, gsize, mc, mc, gsw)
                    mis.append(((draw_ch, font_path, gsize, mc, mc, gsw), mg[0]))
                glyphs.append({
                    "key": key, "img": img, "cx": cx, "cy": cy, "order": order, "row": ri,
                    "angle": angle, "mis": mis, "u": ch, "sub": (fpath, gsize, fill, stroke, gsw, bool(vt or vertical)),
                })
                if foot_dy is not None:
                    glyphs[-1]["foot_dy"] = foot_dy
                if self.treats:
                    glyphs[-1]["flat"] = unit_first
                    glyphs[-1]["ch"] = ch
                    glyphs[-1]["sil"] = self._sils.get(key)
                    glyphs[-1]["gsize"] = gsize
                if vt:
                    glyphs[-1]["ct"] = unit_first + len(ch) - 1   # karaoke の点灯は、縦中横の2字のうち遅いほうの時刻
                if alt is not None:
                    glyphs[-1]["alt"] = alt
                if look is not None and cut.get("accent_mode") == "glow":
                    glyphs[-1]["glow_src"] = (draw_ch, gsize)
                order += 1
        turn_w = max(turn_row_ws) if turn else None
        if turn:
            # 倒す行：頭（原点）が局所の x＝−塊の幅/2 に来るようにずらし（回した後の頭の y＝アンカーの y − 塊の幅/2 ＝ turn_head）、
            # 字の画像は横組みの同じ字を時計回りに 90° 回したものにする。位置の回転（glyph_center・draw。時計回りが正）と字の画像の回転
            # （sprites.transformed → PIL の rotate。反時計回りが正）は符号が逆なので、字の角度に −2×base_angle を足して、合計を −base_angle にそろえる（構図の原理の傾きと同じ扱い）
            for g_ in glyphs:
                g_["cx"] -= turn_w / 2
                g_["angle"] += -2 * TURN_DEG
        arr = None
        if new_layout:
            glyphs, arr = self._arrange_layout(cut, rows, look, vt, sprites, make_glyph, font_path, colors, palette_bg, level, latin,
                                               cut_accent_idx, neon, kids_style)
            order = len(glyphs)
        if cut["layout"] == "grid":
            glyphs = self._grid_glyphs(sprites, "".join(rows), font_path, text_color, stroke_color, accent, palette_bg)
        if cut.get("entrance") == "scatter":
            for g in glyphs:
                o = g["order"] + cut["index"] * 7
                g["cx"] += (kinetic_fx._hash01(o) - 0.5) * self.size * 0.5
                g["cy"] += (kinetic_fx._hash01(o + 11) - 0.5) * self.size * 0.8
                g["angle"] += (kinetic_fx._hash01(o + 23) - 0.5) * 36
                g["gscale"] = 0.75 + 0.5 * kinetic_fx._hash01(o + 31)
        self.glyphs = glyphs
        self.count = max(order, 1)
        self.n_rows = len(rows)
        if look is not None and cut.get("accent_mode") == "glow" and glyphs and not new_layout:
            self._build_glow(look, font_path, accent)       # 構図の原理の行は、行の大きさ（self.size）が決まったあとに作る（下）
        if cut.get("entrance") == "stamp":
            self.overlay = self._stamp_overlay(accent)
        self.under = None
        if cut.get("under") and self.glyphs:
            x0, y0, x1, y1 = self._bounds()
            if cut["under"] == "brush":
                wa = cut.get("profile_wa")
                light_text = sum(_hex(text_color)) > 380
                color = ("#111111" if not light_text else "#C1121F") if wa else accent
                if _hex(color) == _hex(text_color):
                    color = "#111111" if light_text else "#FFFFFF"
                self.under = kinetic_bg.brush_stroke(x1 - x0 + 180, (y1 - y0) * 1.35 + 40, color, cut["index"])
            else:
                pad = 48
                card_color = _hex(palette_bg) if palette_bg else (12, 12, 15)
                card = Image.new("RGBA", (int(x1 - x0 + pad * 2), int(y1 - y0 + pad * 2)), card_color + (238,))
                ImageDraw.Draw(card).rectangle([0, 0, card.width - 1, card.height - 1],
                                               outline=_hex(accent) + (255,), width=8)
                self.under = card

        # text_y は画面の高さに対する文字の中心位置（0.5 が中央）。
        # kinetic_plan.json で1カットずつ直せる
        ty = float(cut.get("text_y", 0.5))
        if new_layout:
            self.anchor = arr["anchor"]
        elif cut["layout"] == "left":
            self.anchor = (VIDEO_SIZE[0] * ANCHOR_X["left"], VIDEO_SIZE[1] * (ty - ANCHOR_DY))
        elif cut["layout"] == "right":
            self.anchor = (VIDEO_SIZE[0] * ANCHOR_X["right"], VIDEO_SIZE[1] * (ty + ANCHOR_DY))
        elif vt:
            self.anchor = (VIDEO_SIZE[0] / 2 + float(cut.get("stack_dx", 0.0)), float(cut.get("vertical_top", kinetic_vertical.DEFAULT_TOP))
                           + float(cut.get("vertical_h", kinetic_vertical.DEFAULT_H)) / 2)
        elif cut["layout"] == "vertical":
            self.anchor = (VIDEO_SIZE[0] * (0.68 if cut["index"] % 2 else 0.32), VIDEO_SIZE[1] * (ty - 0.04))
        else:
            self.anchor = (VIDEO_SIZE[0] / 2, VIDEO_SIZE[1] * ty)
            if text_top is not None:
                self.anchor = (VIDEO_SIZE[0] / 2, float(text_top) + total_h / 2)     # 1段目の上端＝text_top（段は下へ増える。塊の高さは段の数で変わる）
            if turn:
                self.anchor = (VIDEO_SIZE[0] / 2, float(cut["turn_head"]) + turn_w / 2)    # 倒す行：x＝画面の中央（塊の厚みの中心）、頭の y＝turn_head
        anchor_y_before = self.anchor[1]
        if self.glyphs and not turn:
            # 画面の上下からはみ出さないよう、文字の中心位置を戻す
            _x0, y0, _x1, y1 = self._bounds()
            if self.treats:
                # 影・mark・変形が字の外へ出る分も上下の余白に入れる（edge は画像に焼いてあるので _bounds に入っている）
                self.treat_ext = kinetic_treat.extent([r_ for r_ in self.treats if r_["principle"] != "edge"], self.size, vertical=vt)
                y0, y1 = y0 - self.treat_ext[1], y1 + self.treat_ext[3]
            ax, ay = self.anchor
            margin = VERTICAL_MARGIN
            if ay + y0 < margin:
                ay = margin - y0
            if ay + y1 > VIDEO_SIZE[1] - margin:
                ay = VIDEO_SIZE[1] - margin - y1
            self.anchor = (ax, ay)
        if text_top is not None and abs(self.anchor[1] - anchor_y_before) > 1e-6:
            from look import LookError
            raise LookError(f"行{cut['index']}: text_top＝{text_top:g}px で組むと塊が上下の余白（{VERTICAL_MARGIN}px）にかかり、{self.anchor[1] - anchor_y_before:+.1f}px 動きます"
                            f"（1段目の位置が固定でなくなる）。止めました。text_top・段の数・大きさを見直してください")
        self.base_angle = -DIAGONAL_DEG if cut["layout"] == "diagonal" else 0
        if turn:
            self.base_angle = TURN_DEG
            # 倒す行は上下の余白の寄せを通さない（黙って動かさない）。回した外接矩形（実際の向き）が余白に入らなければ止める
            rx0, ry0, rx1, ry1 = turned_rect(self.anchor, self._bounds(), self.base_angle)
            if rx0 < SIDE_MARGIN - 1e-6 or rx1 > VIDEO_SIZE[0] - SIDE_MARGIN + 1e-6 or ry0 < VERTICAL_MARGIN - 1e-6 or ry1 > VIDEO_SIZE[1] - VERTICAL_MARGIN + 1e-6:
                from look import LookError
                raise LookError(f"行{cut['index']}: 倒した行の外接矩形（x {rx0:.1f}〜{rx1:.1f}・y {ry0:.1f}〜{ry1:.1f}）が余白（左右 {SIDE_MARGIN}px・上下 {VERTICAL_MARGIN}px）に入りません。"
                                f"黙って動かさず止めました。turn_head・段の数・大きさを見直してください")
        if cut.get("entrance") == "stamp":
            self.base_angle = -4 if cut["index"] % 2 else 3
        if cut["layout"] == "grid":
            self.base_angle = -6 if cut["index"] % 2 else 5
        if new_layout:
            self.base_angle = -float(arr["angle"])
            self.size = arr["size"]
            if look is not None and cut.get("accent_mode") == "glow" and self.glyphs:
                self._build_glow(look, font_path, accent)   # 光の半径は行の大きさで決まる（self.size が arrange の答えになった後でなければ、仮の値で作ってしまう）

        # 背景に敷く巨大な文字
        echo_text = max(rows, key=len)
        echo_color = _hex(text_color) if palette_bg is not None else (255, 255, 255)
        self.echo = sprites.echo(echo_text, echo_color)
        if self.treats:
            self._finish_treat(cut, sprites, font_path, palette_bg)
        if kinetic_motion_rt.uses_motion(cut):
            # W6 の動き（kinetic_motion）：行の他の項目との組み合わせを検査し、動きの走らせ役を置く
            kinetic_motion_rt.check_cut(cut, bool(vt or getattr(self, "_slots_vertical", False)), self.karaoke)
            self.mot = kinetic_motion_rt.Runtime(self)

    # --- 字の加工（treat。kinetic_treat） ---

    def _setup_treat_flats(self, cut, rows, key_flats):
        """字の位置（0 始まり）の集合：鍵の字・mark の at が指す字・地の色に反転する字。at が字数を超えるときは止める"""
        n_chars = sum(len(r) for r in rows)
        self._key_flats = set(key_flats)
        at_flats = set()
        for r in self.treats:
            if r["at"] == "key":
                at_flats |= self._key_flats
            elif r["at"] is not None:
                if r["at"] > n_chars:
                    from look import LookError
                    raise LookError(f"行{cut['index']}: treat '{r['full']}' の at {r['at']} が字数（{n_chars}）を超えています")
                at_flats.add(r["at"] - 1)
        self._at_flats = at_flats
        if self.t_mark is not None:
            self.t_invert = kinetic_treat.mark_invert_flats(self.t_mark["d"], range(n_chars), at_flats)

    def _treat_on(self, ent, flat, ch):
        return kinetic_treat.scope_on(ent["d"], ent["at"], flat, ch, self._key_flats)

    def _treat_sprite(self, sprites, g, key, ch, gsize, flat, wp):
        """字のスプライトに warp の画の変形・fill・edge を焼く（この順。キャッシュは _Sprites.base）。何も掛からない字は元のまま。戻り値 (g, 新しいキー)。
        fill は ink のモードを増やす形で _Sprites.inked が掛け、edge は fill を掛ける前の形（sil）の外に縁を重ねる"""
        tp = self.tpal
        we, fi, ed = self.t_warp, self.t_fill, self.t_edge
        warp_px = we is not None and wp is not None and (wp["sx"] != 1.0 or wp["sy"] != 1.0 or wp["shear"] != 0.0 or wp["cut"] is not None)
        fill_on = fi is not None and self._treat_on(fi, flat, ch)
        edge_on = ed is not None and self._treat_on(ed, flat, ch)
        if fill_on and gsize < fi["d"]["min_size_px"]:
            from look import LookError
            raise LookError(f"行{self.cut['index']}: treat '{fi['full']}' は字 {fi['d']['min_size_px']}px 以上だけです（この行は {gsize}px）。小さい字に掛けると読めない")
        if not (warp_px or fill_on or edge_on):
            return g, key
        wsig = (wp["sx"], wp["sy"], wp["shear"], wp["cut"]) + ((wp["em"],) if wp.get("v") else ()) if warp_px else None
        ink = kinetic_treat.fill_ink(fi["d"], tp, flat % 2) if fill_on else None
        sig = (wsig, None if ink is None else tuple(sorted(ink.items())), ed["full"] if edge_on else None,
               tuple(sorted(tp.items())) if (edge_on or fill_on) else None, gsize)

        def build(g0):
            gg = g0
            if warp_px:
                gg = kinetic_treat.warp_sprite(gg[0], gg[1], gg[2], gg[3], wp)
            sil = gg[0].getchannel("A")
            if fill_on:
                gg, _ik = sprites.inked(gg, key, ink, salt=wsig)
            if edge_on:
                img, sil, pad = kinetic_treat.bake_edge(gg[0], sil, ed["d"], tp, gsize)
                gg = (img, gg[1] - pad, gg[2] - pad, gg[3])
            return gg, sil

        g2, tkey, sil = sprites.treated(g, key, sig, build)
        self._sils[tkey] = sil
        return g2, tkey

    def _finish_treat(self, cut, sprites, font_path, palette_bg):
        """字の置き場が決まった後の仕上げ：mark の層を組み、字に被らない意匠は被りを検査し（止める）、要判定の材料（treat_info）を集める"""
        notes = []
        tp = self.tpal
        info = {"names": [r["full"] for r in self.treats], "notes": notes, "overlap": {}, "stroke_px": None, "judge": []}
        for r in self.treats:
            if r["d"].get("judge"):
                info["judge"].append((r["full"], r["d"]["judge"]))
        bgc = kinetic_treat.color("bg", tp)
        light = kinetic_treat.is_light(bgc)
        if self.glyphs:
            first = self.glyphs[0]
            fnt = sprites.fonts.get(font_path, int(first.get("gsize", self.size)))
            info["stroke_px"] = kinetic_treat.stroke_px_of(fnt, int(first.get("gsize", self.size)))
            for r in self.treats:
                need = r["d"]["min_stroke_px"]
                if need and info["stroke_px"] < need:
                    notes.append(f"{r['full']}: 字の線幅の目安 {info['stroke_px']:.0f}px が {need}px 未満（要判定。書体を選ぶ意匠）")
        for r in self.treats:
            if r["d"]["white_ok"] == "partial" and palette_bg is not None:
                notes.append(f"{r['full']}: 地が単色の行では縁が見えない（背景が絵の行だけで意味がある。要判定）")
        if self.t_mark is not None and self.t_mark["d"].get("tool") == "band":
            d = self.t_mark["d"]
            band, _in_window = kinetic_treat.band_color(d, tp, light)       # 帯の色は配色ごとに窓の中へ（意匠の割合が窓の中ならそのまま）
            txt = kinetic_treat.color(tp["bg"] if d.get("invert_text") else "text", tp)
            info["band"] = (kinetic_treat.contrast(txt, band), kinetic_treat.contrast(band, bgc))
            if d.get("under", True):
                if info["band"][0] < kinetic_treat.BAND_MIN_TEXT or info["band"][1] < kinetic_treat.BAND_MIN_BG:
                    notes.append(f"{self.t_mark['full']}: 帯と字の比 {info['band'][0]:.2f}・帯と地の比 {info['band'][1]:.2f}（窓 {kinetic_treat.BAND_MIN_TEXT} / {kinetic_treat.BAND_MIN_BG} に届かない。要判定。控えは mark/reverse）")
        self.treat_info = info
        if self.t_mark is not None and self.t_mark["name"] != "bouten":
            d = self.t_mark["d"]
            mc = kinetic_treat.MarkCtx(
                cut["index"], [{"flat": g["flat"], "ch": g["ch"], "cx": g["cx"], "cy": g["cy"], "w": g["img"].width, "h": g["img"].height, "row": g["row"]}
                               for g in self.glyphs], self.n_rows, self.size, tp, self.anchor, lambda sz: sprites.fonts.get(font_path, sz),
                self._key_flats, self._at_flats, vertical=(bool(self.cut.get("vertical_typeset")) and self.cut["layout"] == "vertical") or bool(getattr(self, "_slots_vertical", False)))
            mark_d = dict(d)
            if d.get("tool") == "band":
                mark_d["color"] = "#%02X%02X%02X" % tuple(band)       # 上で解いた帯の色（window の中なら意匠の色と同じ）
            elif light and "color_light" in d:
                mark_d["color"] = d["color_light"]
            layers = kinetic_treat.mark_layers(mark_d, self.t_mark["name"], mc)
            if self.layout_info is not None and self.layout_info.get("face") is not None:
                # 構図の面（札・短冊・格子など）の上に置く線・帯：線の色が面の色に近いと見えない（要判定。止めない）
                mcol = tuple(band) if d.get("tool") == "band" else kinetic_treat.color(mark_d.get("color", "text"), tp)
                rf = kinetic_treat.contrast(mcol, tuple(self.layout_info["face"]))
                if rf < 3.0:
                    notes.append(f"{self.t_mark['full']}: 線・帯の色と構図の面の色の比 {rf:.2f}（3.0 未満。面の上で見えにくい。要判定）")
            for L in layers:
                L["cx"], L["cy"] = (L["x0"] + L["x1"]) / 2, (L["y0"] + L["y1"]) / 2
                L["w"], L["h"] = L["x1"] - L["x0"], L["y1"] - L["y0"]
            self.treat_layers = layers
            if d.get("over_text", "never") == "never":
                n = self._treat_overlap([L for L in layers if L["z"] == "over"])
                info["overlap"][self.t_mark["full"]] = n
                if n:
                    from look import LookError
                    raise LookError(f"行{cut['index']}: treat '{self.t_mark['full']}' の線・面が読み字に {n} 画素被ります（字の外接矩形の外に出す規則）。"
                                    f"pad を見直すか、別の意匠にしてください")
            elif d.get("over_text") == "report":
                info["overlap"][self.t_mark["full"]] = self._treat_overlap([L for L in layers if L["z"] == "over"])
                if info["overlap"][self.t_mark["full"]]:
                    notes.append(f"{self.t_mark['full']}: 線・面が読み字に {info['overlap'][self.t_mark['full']]} 画素被る（要判定）")

    def _treat_overlap(self, layers):
        """over の層（字の上に描く線・面）が、静止した位置の字の画素に重なる数（不透明度 0.3 超どうしの画素）"""
        if not layers or not self.glyphs:
            return 0
        n = 0
        x0 = int(math.floor(min(min(L["cx"] - L["w"] / 2 for L in layers), min(g["cx"] - g["img"].width / 2 for g in self.glyphs)))) - 8
        y0 = int(math.floor(min(min(L["cy"] - L["h"] / 2 for L in layers), min(g["cy"] - g["img"].height / 2 for g in self.glyphs)))) - 8
        x1 = int(math.ceil(max(max(L["cx"] + L["w"] / 2 for L in layers), max(g["cx"] + g["img"].width / 2 for g in self.glyphs)))) + 8
        y1 = int(math.ceil(max(max(L["cy"] + L["h"] / 2 for L in layers), max(g["cy"] + g["img"].height / 2 for g in self.glyphs)))) + 8
        W_, H_ = x1 - x0, y1 - y0
        txt = np.zeros((H_, W_), dtype=bool)
        for g in self.glyphs:
            a = np.asarray(g["img"].getchannel("A")) > 76
            gx, gy = int(round(g["cx"] - g["img"].width / 2)) - x0, int(round(g["cy"] - g["img"].height / 2)) - y0
            txt[gy:gy + a.shape[0], gx:gx + a.shape[1]] |= a
        for L in layers:
            img, _m = kinetic_layout.layer_image(L)
            a = np.asarray(img.getchannel("A")) > 76
            lx, ly = int(round(L["cx"] - img.width / 2)) - x0, int(round(L["cy"] - img.height / 2)) - y0
            sub = txt[max(ly, 0):ly + a.shape[0], max(lx, 0):lx + a.shape[1]]
            a2 = a[max(-ly, 0):max(-ly, 0) + sub.shape[0], max(-lx, 0):max(-lx, 0) + sub.shape[1]]
            n += int((sub & a2).sum())
        return n

    def _treat_shadow_img(self, g):
        ent = self.t_shadow
        k = ("t", ent["full"], g["key"])
        im = self._shadows.get(k)
        if im is None:
            sil = g.get("sil") or g["img"].getchannel("A")
            im = kinetic_treat.bake_shadow(g["img"], sil, ent["d"], self.tpal, g.get("gsize", self.size), key=(g.get("ch", ""), self.cut["index"]))
            self._shadows[k] = im
        return im

    def _treat_shadow_key(self, g):
        """影の「変形した画」（_Sprites.transformed。プロセスで共有）の鍵：画を決める入力を全部入れる。意匠・字の鍵に加えて、影の色（配色で変わる。
        字の鍵は本文色と縁の色しか持たず、配色が違っても一致することがある）と、ink（かすれ）の乱数の種になる行番号"""
        ent = self.t_shadow
        spec = ent["d"].get("color", "text")
        col = None if spec is None else tuple(kinetic_treat.color(spec, self.tpal))      # reflection は色を持たない（字の画像から作る。字の鍵が色を持つ）
        return ("tshadow", ent["full"], g["key"], col, self.cut["index"] if ent["d"].get("ink") else None)

    def _draw_treat_shadow(self, frame, tl, dur, sprites, dim):
        """字の影（treat の shadow）：全部の字の影を先に描いてから字本体を上に描く（隣の字に影がかぶらない）。字ごとに焼いた画像を字と同じ変形で1回貼る"""
        cut = self.cut
        ent = self.t_shadow
        if self.mot is not None:
            if cut["entrance"] != "mask":
                kinetic_motion_rt.draw_shadow(self, frame, tl, dur, sprites, dim)      # W6 の行：影も字と同じ横伸縮・斜め・窓で
            return
        for g in self.glyphs:
            dx, dy, scale, angle, alpha, crop_top, crop_right = self.glyph_state(g, tl, dur)
            alpha *= dim
            if alpha <= 0.02 or cut["entrance"] == "mask":
                continue
            if self.karaoke:
                alpha *= max(self.karaoke_parts(g, tl))
                if alpha <= 0.02:
                    continue
            im = sprites.transformed(self._treat_shadow_key(g), self._treat_shadow_img(g), scale, self.base_angle + angle + g["angle"],
                                     alpha, crop_top, crop_right)
            if im is None:
                continue
            gcx, gcy = self.glyph_center(g, scale, dx, dy)
            frame.paste(im, (int(gcx - im.size[0] / 2), int(gcy - im.size[1] / 2)), im)

    def _arrange_layout(self, cut, rows, look, vt, sprites, make_glyph, font_path, colors, palette_bg, level, latin, cut_accent_idx, neon, kids_style):
        """構図の原理（kinetic_layout）の行。字の置き場と面を原理が決め、ここで字の画像を作って glyphs にする。
        戻り値 (glyphs, arr)。arr["anchor"] は字と面を合わせた外接矩形の中心（画面の座標）。字の cx・cy と面の位置は anchor からの相対"""
        text_color, stroke_color, accent = colors
        bg_role = palette_bg if palette_bg is not None else stroke_color
        pal = {"text": text_color, "bg": bg_role, "accent": accent, "stroke": stroke_color}
        design = cut.get("layout_design")
        if not design:
            raise RuntimeError(f"行{cut['index']}: 構図 {cut['layout']} には意匠の名前（layout_design）が要ります")
        if cut.get("entrance") in ("stamp", "scatter"):
            raise RuntimeError(f"行{cut['index']}: 構図 {cut['layout']} は入り {cut['entrance']} と一緒に使えません（判子の枠・並びの乱しが面と重なる）")
        fonts = sprites.fonts

        def adv(ch, size):
            return fonts.get(font_path, size).getlength(ch)

        def metrics(size):
            return fonts.get(font_path, size).getmetrics()

        def font(size):
            return fonts.get(font_path, size)

        cap = int(cut.get("max_px") or (look or {}).get("max_px") or 220)
        min_px = int(cut.get("min_px") or (look or {}).get("min_px") or 60)
        # 字の加工（treat）が字の外へ出す量（edge は字の画像、shadow・mark は字の外）を、字を置ける幅・高さから引く（大きさが決まる前なので、上限の大きさ cap で見積もる。保守的）
        tx_ = ty_ = 0.0
        if self.treats:
            e_ = kinetic_treat.extent(self.treats, cap, vertical=vt)
            tx_, ty_ = float(math.ceil(max(e_[0], e_[2]))), float(math.ceil(max(e_[1], e_[3])))
        ctx = kinetic_layout.Ctx(
            cut=cut, rows=rows, colors=pal, text_width=(look or {}).get("text_width", TEXT_WIDTH) - 2 * tx_, ty=float(cut.get("text_y", 0.5)),
            cap=cap, min_px=min_px, tracking=float((look or {}).get("tracking", 0.0)), leading=float(look["leading"]) if look is not None else 1.12,
            adv=adv, metrics=metrics, font=font, strict=bool((look or {}).get("strict")),
            vertical=({"rows": rows, "size": int(cut["vertical_size"])} if vt else None), side=SIDE_MARGIN + tx_, vside=VERTICAL_MARGIN + ty_)
        try:
            arr = kinetic_layout.arrange(cut["layout"], design, ctx)
        except kinetic_layout.DesignError as e:
            raise RuntimeError(f"行{cut['index']}: {e}")
        self.look_notes.extend(ctx.notes)
        ink_role = arr["ink"]
        seed = ctx.seed

        def accent_of(sl):
            if look is not None:
                mode = cut.get("accent_mode", "none")
                return mode == "fill" or (mode in ("key_word", "rows") and any((sl["flat"] + d_) in cut_accent_idx for d_ in range(sl["n"])))
            row = rows[sl["row"]] if sl["row"] < len(rows) else ""
            accent_row = len(rows) >= 2 and sl["row"] == len(rows) - 1
            return accent_row or (level == 3 and len(rows) == 1 and len(row) >= 4 and sl["ci0"] >= len(row) - 2)

        def best_ink(face):
            return max((text_color, bg_role), key=lambda c: kinetic_layout.contrast(c, face))

        glyphs = []
        pal_key_tag = tuple(sorted((k_, str(v_)) for k_, v_ in pal.items()))      # 札の画像の鍵に入れる配色（面の層の鍵 pal_key と同じ作り）
        if self.t_mark is not None and self.t_mark["name"] != "bouten":
            # mark は段の箱（行・列）に置く：字の大きさが全部同じで、全部が横組みか全部が縦組みの構図だけ
            if len({int(q["size"]) for q in arr["slots"]}) > 1:
                from look import LookError
                raise LookError(f"行{cut['index']}: treat '{self.t_mark['full']}' は、字の大きさが揃わない構図（{cut['layout']}/{design}）には掛けません（線や帯の位置を字の大きさ1つで決める）")
            if len({q["mode"] for q in arr["slots"]}) > 1:
                from look import LookError
                raise LookError(f"行{cut['index']}: treat '{self.t_mark['full']}' は、横組みと縦組みが混ざる構図（{cut['layout']}/{design}）には掛けません")
        self._slots_vertical = bool(arr["slots"]) and all(q["mode"] == "v" for q in arr["slots"])
        for order, sl in enumerate(sorted(arr["slots"], key=lambda q: q["flat"])):
            gsize = int(sl["size"])
            tag = sl.get("tag")
            tflat = sl["flat"] if self.treats else None
            wp, gsz = None, gsize
            if self.t_warp is not None and sl["mode"] == "h":
                wp = kinetic_treat.warp_params(self.t_warp["d"], sl["flat"], sl["ch"], gsize)
            elif self.t_warp is not None:
                wp = dict(kinetic_treat.warp_params_v(self.t_warp["d"], sl["flat"], sl["ch"], gsize), v=True)
            if wp is not None:
                gsz = kinetic_treat.warp_gsize(gsize, wp["k"])
                if sl["mode"] == "v":
                    wp["em"] = gsz
            forced = False
            if sl.get("color"):
                fill = accent if sl["color"] == "accent" else text_color
                is_acc = False
            elif tag:
                face = kinetic_layout.color(tag["fill"], pal)
                fill, is_acc = best_ink(face), False
            elif ink_role != "text":
                fill, is_acc = pal[ink_role], False
            else:
                is_acc = accent_of(sl)
                fill = accent if is_acc else text_color
            flat_ink = bool(tag) or ink_role != "text" or bool(sl.get("color"))     # 面の上に直に載る字：縁取りは付けない

            def stroke_of(fill_, gz=gsz):
                if look is not None and not flat_ink:
                    st_, sw_ = self._look_stroke(look, cut, gz, fill_, accent, palette_bg)
                elif flat_ink:
                    st_, sw_ = fill_, 0
                else:
                    st_, sw_ = stroke_color, (max(gz // 24, 3) if palette_bg is None else max(gz // 40, 2))
                if is_acc and palette_bg is not None and _hex(accent) == _hex(st_):
                    st_ = text_color
                return st_, sw_

            stroke, gsw = stroke_of(fill)
            if tflat is not None:
                # 字の加工（treat）：地の色に反転する字（mark/reverse・spot）／縁を名指しした字（縁は edge が決める）。通常の経路（_Cut.__init__ の字を組むループ）と同じ
                if tflat in self.t_invert:
                    fill = self.tpal["bg"]
                    stroke, gsw = stroke_of(fill)
                if self.t_edge is not None and self._treat_on(self.t_edge, tflat, sl["ch"]):
                    stroke, gsw = fill, 0
            vflag = sl["mode"] == "v"
            ch = sl["ch"]
            g, key = make_glyph(ch, font_path, gsz, fill, stroke, gsw, vert=vflag, flat=tflat, wp=wp)
            sil_ = self._sils.get(key) if (tflat is not None and not tag and not sl.get("treat")) else None
            alt = None
            if self.karaoke and is_acc:
                st2, gsw2 = self._look_stroke(look, cut, gsz, text_color, accent, palette_bg)
                if tflat is not None and self.t_edge is not None and self._treat_on(self.t_edge, tflat, ch):
                    st2, gsw2 = text_color, 0
                alt_g, alt_key = make_glyph(ch, font_path, gsz, text_color, st2, gsw2, vert=vflag, flat=tflat, wp=wp)
                alt = (alt_key, alt_g[0])
            img, l, t, adv_ = g
            w, h = img.size
            wdeg = 0.0
            if sl["mode"] == "h":
                a_, d_ = metrics(gsize)
                ecx, ecy = sl["x"] + adv(ch, gsize) / 2, sl["y"] + (a_ + d_) / 2          # 字の枠（送りと行の高さ）の中心
                if wp is None:
                    cx, cy = sl["x"] + l + w / 2, sl["y"] + t + h / 2
                else:
                    # 変形（warp）した字：枠（送りと行の高さ）の中心を保って置く（小さくした・縮めた字がマスの中で寄らない）。傾き・段違いは字の置き場で扱う
                    a2_, d2_ = metrics(gsz)
                    cx, cy = ecx - adv_ / 2 + l + w / 2, ecy - (a2_ + d2_) / 2 + t + h / 2 + wp["dy"]
                    wdeg = wp["deg"]
            else:
                ecx, ecy = sl["x"], sl["y"]
                if wp is None:
                    cx, cy = sl["x"] + (l + w / 2 - gsize / 2), sl["y"] + (t + h / 2 - gsize / 2)
                else:
                    cx, cy = sl["x"] + (l + w / 2 - gsz / 2) + wp["dx"], sl["y"] + (t + h / 2 - gsz / 2)
                    wdeg = wp["deg"]
            if sl.get("treat"):
                img = kinetic_layout.treat_glyph(img, sl["treat"], sl.get("treat_px", 12), seed + sl["flat"])
                key = ("treat", sl["treat"], sl.get("treat_px", 12), seed + sl["flat"], key)
                if alt is not None:
                    alt = (("treat", sl["treat"], sl.get("treat_px", 12), seed + sl["flat"], alt[0]),
                           kinetic_layout.treat_glyph(alt[1], sl["treat"], sl.get("treat_px", 12), seed + sl["flat"]))
            if tag:
                size_t = int(round(gsize * (1 + 2 * tag["pad"])))
                off = (cx - ecx, cy - ecy)
                # 鍵に札の色（配色で解いた後の色）と配色を入れる。役の名前（"accent" など）だけだと、配色を替えて続けて描いたとき前の色の札が出る
                tag_rgb = kinetic_layout.color(tag["fill"], pal)
                tkey = ("tag", design, str(tag["fill"]), tuple(tag_rgb), pal_key_tag, size_t, tag["seed"])
                img = kinetic_layout.bake_tag(img, tag["panel"], tag_rgb, off, size_t, pal, tag["seed"])
                key = (tkey, key)
                if alt is not None:
                    alt = ((tkey, alt[0]), kinetic_layout.bake_tag(alt[1], tag["panel"], tag_rgb, off, size_t, pal, tag["seed"]))
                cx, cy = ecx, ecy
            gl = {"key": key, "img": img, "cx": cx, "cy": cy, "order": order, "row": sl["row"], "angle": sl.get("angle", 0.0) + wdeg, "mis": [],
                  "u": ch, "sub": (font_path, gsz, fill, stroke, gsw, vflag)}
            if tflat is not None:
                gl["flat"], gl["ch"], gl["gsize"], gl["sil"] = tflat, ch, gsz, sil_
            if look is not None and cut.get("accent_mode") == "glow":
                gl["glow_src"] = (ch, gsize)       # 光（_build_glow）の元。通常の経路（_Cut.__init__ の字を組むループ）と同じ
            if vt or vflag:
                gl["ct"] = sl["flat"] + sl["n"] - 1       # karaoke の点灯は、縦中横の2字のうち遅いほうの時刻
            if alt is not None:
                gl["alt"] = alt
            glyphs.append(gl)
        # 字と面を合わせた外接矩形の中心を anchor に（拡大・縮小が全体の中心を軸にする）。字と面の位置は anchor からの相対にする
        xs0 = [g_["cx"] - g_["img"].width / 2 for g_ in glyphs] + [L["x0"] for L in arr["layers"]]
        xs1 = [g_["cx"] + g_["img"].width / 2 for g_ in glyphs] + [L["x1"] for L in arr["layers"]]
        ys0 = [g_["cy"] - g_["img"].height / 2 for g_ in glyphs] + [L["y0"] for L in arr["layers"]]
        ys1 = [g_["cy"] + g_["img"].height / 2 for g_ in glyphs] + [L["y1"] for L in arr["layers"]]
        ax, ay = (min(xs0) + max(xs1)) / 2, (min(ys0) + max(ys1)) / 2
        for g_ in glyphs:
            g_["cx"] -= ax
            g_["cy"] -= ay
        pal_key = tuple(sorted((k_, str(v_)) for k_, v_ in pal.items()))
        for L in arr["layers"]:
            L["id"] = (L["id"], pal_key)        # 面の画像の置き場の鍵に配色を入れる（GUI のように、曲・配色を替えて同じ番号の行を作り直しても、前の色の面を使わない）
            L["cx"], L["cy"] = (L["x0"] + L["x1"]) / 2 - ax, (L["y0"] + L["y1"]) / 2 - ay
            L["w"], L["h"] = L["x1"] - L["x0"], L["y1"] - L["y0"]
        # 傾き：arr["angle"] は見た目で反時計回りが正（PIL の rotate と同じ）。字の位置の回転（base_angle。時計回りが正の式）は逆の符号、
        # 字の画像は base_angle＋字の角度なので、字の角度に 2α を足して合計を α にそろえる（面は -base_angle ＝ α で回す）。傾きの無い行は何も足さない
        alpha = float(arr["angle"])
        if alpha:
            for g_ in glyphs:
                g_["angle"] += 2 * alpha
        self.layers = arr["layers"]
        self.has_face = kinetic_layout.arrangement_has_face(arr)
        # 「面を持つか」の答えは1か所（kinetic_layout.has_layers）。arrange が実際に返したものと食い違う意匠は、ここで止める
        if self.has_face != kinetic_layout.has_layers(cut["layout"], design):
            raise RuntimeError(f"行{cut['index']}: 意匠 {cut['layout']}/{design} は、面を持つかの答えが食い違います"
                               f"（kinetic_layout.has_layers={kinetic_layout.has_layers(cut['layout'], design)}、arrange が返したもの={self.has_face}）。"
                               f"has_layers を直してください")
        self.layout_info = {"design": f"{cut['layout']}/{design}", "face": arr["face"], "ratio": arr["ratio"], "ink": ink_role,
                            "notes": list(ctx.notes)}
        arr["anchor"] = (ax, ay)
        return glyphs, arr

    @staticmethod
    def _look_stroke(look, cut, gsize, fill, accent, palette_bg):
        """役の縁の指定から (縁の色, 縁の太さ px) を決める。
        accent: outline（差し色の縁 3px）／層が重なるとき（cut["layered"]）は背景色の縁（layer_outline）／
        thicken（below_px 以下の大きさで、文字と同じ色の縁で太らせる）／なし"""
        if cut.get("accent_mode") == "outline":
            return accent, 3
        lo = look.get("layer_outline")
        if lo and cut.get("layered"):
            return palette_bg, int(lo["px"])
        th = look.get("thicken")
        if th and gsize <= th["below_px"]:
            return fill, int(th["px"])
        return fill, 0

    @staticmethod
    def _look_stroke_extra(look, cut):
        """縁が字送りの外へ出る分（行の幅の見積もりに足す。片側 px）"""
        extra = 0
        if cut.get("accent_mode") == "outline":
            extra = 3
        if look.get("layer_outline") and cut.get("layered"):
            extra = max(extra, int(look["layer_outline"]["px"]))
        if look.get("thicken"):
            extra = max(extra, int(look["thicken"]["px"]))
        return extra

    def _fit_look_rows(self, rows, look, cut, sprites):
        """役の書体で、段ごとの大きさを揃えて決める。戻り値: (段, 大きさ px, 注記の一覧)。
        大きさ = min(上限 px, 全段が幅に収まる最大)。下限 px（行の min_px が先、無ければ役の min_px）を割るときは、
        長い段を _chunk で折って段を増やし、下限以上で収まる最初の割り方を採る（break_after は plan 時に当て済み）。
        それでも割るなら、direction のある曲（look["strict"]）は止める。無い曲（--look だけ）は今までどおり注記して描く。
        幅：left / right の構図は、段ごとのずらしと中心のずれの分だけ使える幅が狭い（余白 92px を割らない）。
        diagonal は回転後の外接矩形の幅で確かめる。center は今までどおり"""
        from look import LookError

        fonts = sprites.fonts
        font = look["font"]
        track = look["tracking"]
        budget = look["text_width"] - 2 * self._look_stroke_extra(look, cut)
        cap = int(cut.get("max_px") or look["max_px"])
        min_px = int(cut.get("min_px") or look["min_px"])
        if self.t_warp is not None:
            # 変形の後も字の下限を割らない：いちばん小さくなる字（k 倍）が読み字の下限（意匠の min_size_px。既定 60px。仕様 §2-5 の検査⑤）に
            # 届く行の大きさを求め、役の下限（行の大きさにかかる）と比べて大きいほうを下限にする。
            # 役の下限を k で割って持ち上げない（役の下限は行の大きさに、読み字の下限は小さくなった字に掛かる。既存の emphasis もそうだった）
            ks = [kinetic_treat.warp_params(self.t_warp["d"], f_, ch_, 100)["k"] for f_, ch_ in enumerate("".join(rows))]
            if ks and min(ks) < 1.0:
                min_px = max(min_px, int(math.ceil(self.t_warp["d"]["min_size_px"] / min(ks))))
        layout = cut["layout"]
        strict = bool(look.get("strict"))
        SIDE = SIDE_MARGIN
        # slam の行は、寄り・画面の揺れ・字の揺れの分を先に引いた幅・高さで組む（演出 §9-12）。
        # 幅の上限 ＝ (896 − 2×画面の揺れ) ÷ (1＋寄り) − 2×字の揺れ
        # 高さの上限 ＝ (1780 − 2×画面の揺れ) ÷ (1＋寄り) − 2×字の揺れ
        # 画面の揺れは寄りの外、字の揺れは寄りの内側で引く。寄りは段階の値のまま（頭打ちしない）
        iv = cut.get("impact_vals")
        z_nom = float(iv["zoom"]) if iv else 0.0
        shake = float(iv["screen_shake_px"]) if iv else 0.0
        gshake = float(iv.get("glyph_shake_px", 0)) if iv else 0.0
        usable_w = VIDEO_SIZE[0] - 2 * SIDE
        usable_h = VIDEO_SIZE[1] - 140
        if iv:
            usable_w = (usable_w - 2 * shake) / (1.0 + z_nom) - 2 * gshake
            usable_h = (usable_h - 2 * shake) / (1.0 + z_nom) - 2 * gshake
            budget = min(budget, usable_w)

        row_gaps = cut.get("row_gaps")
        # 字の加工（treat）：変形（warp）は字ごとの大きさ・横幅の倍率を幅に入れる（字を組む所と同じ kinetic_treat.warp_params・warp_gsize）。
        # 縁・影・mark が字の外へ出る分は、左右の大きいほうを両側に足す（行の幅）。上下は高さの検査に足す。加工の無い行は 0（今までと同じ）
        warp_d = self.t_warp["d"] if self.t_warp is not None else None
        flat0 = {"rows": [0]}

        def treat_x(s):
            return max(kinetic_treat.extent(self.treats, s)[0::2]) if self.treats else 0.0

        def treat_y(s):
            return sum(kinetic_treat.extent(self.treats, s)[1::2]) if self.treats else 0.0

        def rfont(ri):
            return (look.get("row_fonts") or {}).get(ri, font) if ri is not None else font     # 段の書体（段の役があれば）。幅は段の書体で測る

        def width(row, s, ri=None):
            f = fonts.get(rfont(ri), s)
            extra = 0.5 * s * len(row_gaps[ri]) if (row_gaps and ri is not None and ri < len(row_gaps)) else 0.0   # 段の中の全角スペース（0.5字。T35 U11）
            if warp_d is not None:
                f0 = flat0["rows"][ri] if ri is not None else 0
                tot = 0.0
                for k_, ch in enumerate(row):
                    p_ = kinetic_treat.warp_params(warp_d, f0 + k_, ch, s)
                    tot += fonts.get(rfont(ri), kinetic_treat.warp_gsize(s, p_["k"])).getlength(ch) * p_["sx"]
                return tot + track * s * (len(row) - 1) + extra + 2 * treat_x(s)
            return sum(f.getlength(ch) for ch in row) + track * s * (len(row) - 1) + extra + (2 * treat_x(s) if self.treats else 0.0)

        text_left = cut.get("text_left")

        turn_head = cut.get("turn_head") if cut.get("turn") else None

        def row_budget(ri):
            if turn_head is not None:
                # 倒す行：段の長さの上限 ＝ 画面の下の余白までの残り（頭の y から。右の縁取りの分を引く）。設計の下端は安全域の検査（全フレーム）が止める
                return VIDEO_SIZE[1] - VERTICAL_MARGIN - turn_head - self._look_stroke_extra(look, cut)
            if text_left is not None:
                # 行の頭を text_left にそろえる：使える幅 ＝ 画面の右端の余白までの残り（右の縁取りの分を引く）。center の幅の上限も超えない
                return min(budget, VIDEO_SIZE[0] - SIDE - text_left - self._look_stroke_extra(look, cut))
            if layout not in ("left", "right"):
                return budget
            # 段 ri の中心の画面中央からのずれ（描画と同じ定数。left は x = -w/2 - BASE + ri*STEP、right は逆）
            off = (VIDEO_SIZE[0] * ANCHOR_X[layout] - VIDEO_SIZE[0] / 2) \
                + (-ROW_SHIFT_BASE + ri * ROW_SHIFT_STEP if layout == "left" else ROW_SHIFT_BASE - ri * ROW_SHIFT_STEP)
            return min(budget, usable_w - 2 * abs(off))

        def fit_row(row, ri):
            bud = row_budget(ri)
            lo, hi = 1, cap
            while lo < hi:
                mid = (lo + hi + 1) // 2
                if width(row, mid, ri) <= bud:
                    lo = mid
                else:
                    hi = mid - 1
            return lo

        def fit(rs):
            flat0["rows"] = [sum(len(r_) for r_ in rs[:i_]) for i_ in range(len(rs))]
            size = min(fit_row(r, i) for i, r in enumerate(rs))
            if turn_head is not None:
                # 倒す行：段を積んだ厚み（段の数 × 大きさ × 行送り）が画面の横の使える幅（テーマの text_width）に収まる大きさまで
                size = min(size, int(look["text_width"] / (len(rs) * look["leading"])))
            if layout == "diagonal":
                # 回転（-8°）後の外接矩形の幅が収まるまで下げる
                rad = math.radians(DIAGONAL_DEG)
                while size > 1:
                    w_max = max(width(r, size, i_) for i_, r in enumerate(rs))
                    h_all = len(rs) * size * look["leading"]
                    if w_max * math.cos(rad) + h_all * math.sin(rad) <= usable_w:
                        break
                    size -= 1
            return size

        notes = []
        size = fit(rows)
        if size < min_px and strict and cut.get("latin"):
            # 英語の行は、下限を割っても _chunk（字数で割る）で段を増やさない：語の途中で切れ、同じ行の組の段の切り方も黙って崩れる
            raise LookError(f"行{cut['index']}: 英語の行が、役 {cut.get('font_role')} の下限 {min_px}px を割ります（必要 {min_px}px、今 {size}px。{len(rows)}段）。"
                            f"語の途中では切らず止めました。latin_row_chars・row_words・min_px を見直してください")
        if size < min_px:
            max_len = max(len(r) for r in rows)
            best = None
            for limit in range(max_len - 1, 1, -1):
                cand = []
                for r in rows:
                    cand.extend(_chunk(r, limit) if len(r) > limit else [r])
                if len(cand) == len(rows):
                    continue
                s_c = fit(cand)
                if len(cand) * s_c * look["leading"] + treat_y(s_c) > usable_h:
                    break   # これ以上段を増やすと画面の高さに収まらない
                if best is None or s_c > best[1]:
                    best = (cand, s_c)
                if s_c >= min_px:
                    best = (cand, s_c)
                    break
            if best is not None and best[1] >= min_px:
                notes.append(f"行{cut['index']}: 下限 {min_px}px を割るので段を {len(rows)}→{len(best[0])} に増やした（{best[1]}px）"
                             f"【break_after に書き写す】")
                rows, size = best[0], best[1]
            elif strict:
                raise LookError(f"行{cut['index']}: 役 {cut.get('font_role')} の下限 {min_px}px を割ります"
                                f"（必要 {min_px}px、今 {size}px。段を増やしても収まりません）。"
                                f"break_after・max_px・min_px を見直してください。黙って縮めず止めました")
            else:
                notes.append(f"行{cut['index']}: 段を増やしても下限 {min_px}px を割る（{size}px で描く）【要確認】")
        if strict and len(rows) * size * look["leading"] + treat_y(size) > usable_h:
            raise LookError(f"行{cut['index']}: {len(rows)}段 × {size}px で、画面の高さ（上下の余白 70px と、寄り・揺れの分を除く）に収まりません。"
                            f"break_after・row_lengths を見直してください")
        return rows, size, notes

    def _build_glow(self, look, font_path, accent):
        """accent: glow の行。文字の形を dilate_px 太らせ、ガウスぼかし（半径＝字の大きさ × blur_ratio）をかけ、
        最大値が max_alpha になるよう正規化して、差し色で塗った画像を1枚作る（カットごとに1回。毎フレーム作らない）。
        文字の塗りは本文色のまま、縁なし。光は文字の後ろに描く（_draw_glow）"""
        spec = look.get("glow")
        if spec is None:
            raise RuntimeError(f"行{self.cut['index']}: accent: glow の行がありますが、テーマに parts.glow がありません")
        dil = int(spec["dilate_px"])
        blur = max(self.size * float(spec["blur_ratio"]), 1.0)
        x0, y0, x1, y1 = self._bounds()
        pad = int(dil + 3 * blur + 4)
        W, H = int(math.ceil(x1 - x0)) + 2 * pad, int(math.ceil(y1 - y0)) + 2 * pad
        mask = Image.new("L", (W, H), 0)
        for g in self.glyphs:
            ch, gsize = g["glow_src"]
            # 太らせは PIL の縁（円形）で行う。縁つきの画像は字より両側へ dil だけ広がるので、中心を合わせて置く
            gi = self._shared.glyph(ch, font_path, gsize, "#FFFFFF", "#FFFFFF", dil)[0]
            px = int(round(g["cx"] - x0 + pad - gi.width / 2))
            py = int(round(g["cy"] - y0 + pad - gi.height / 2))
            mask.paste(255, (px, py), gi.getchannel("A"))
        arr = np.asarray(mask.filter(ImageFilter.GaussianBlur(blur)), dtype=np.float32)
        peak = float(arr.max())
        a = np.rint(arr / peak * float(spec["max_alpha"]) * 255.0).astype(np.uint8) if peak > 0 else np.zeros_like(arr, dtype=np.uint8)
        col = _hex(accent)
        im = Image.new("RGBA", (W, H), col + (0,))
        im.putalpha(Image.fromarray(a))
        self.glow = im
        self.glow_center = ((x0 + x1) / 2, (y0 + y1) / 2)

    def karaoke_parts(self, g, tl):
        """karaoke の1字の不透明度 (本文色のスプライト, 差し色のスプライト)。退場の掛け率は含まない。
        入り：全文が 0.15 秒で未点灯の濃さまで（入替の行は 0 フレームで未点灯の濃さ）。点灯：その字の時刻から light_frames で未点灯 → 1.0。
        差し色の字は、未点灯のあいだ本文色のスプライト（未点灯の濃さ）、点灯の間に本文色を薄くしながら差し色を濃くする。
        char_times が無い行（対応が足りず、全文点灯に落とした行）は、入りから点灯済み"""
        if tl < 0:
            return 0.0, 0.0
        cut = self.cut
        f_in = 1.0 if self.hard_in else min(tl * FPS / ENTRANCE_FRAMES["karaoke"], 1.0)
        ct = cut.get("char_times")
        if ct is None:
            q = 1.0
        else:
            q = min(max((cut["start"] + tl - ct[g.get("ct", g["order"])]) * FPS / self.light_frames, 0.0), 1.0)
        u = self.unlit
        if "alt" in g:
            return f_in * u * (1.0 - q), f_in * q
        return f_in * (u + (1.0 - u) * q), 0.0

    def glyph_center(self, g, scale, dx, dy):
        """1字の中心（アンカーを足した画面の座標。カメラの前）。draw が字を置く位置と同じ式（行の傾き base_angle で回す）"""
        ax, ay = self.anchor
        rad = math.radians(self.base_angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        gx, gy = g["cx"] * scale, g["cy"] * scale
        rx, ry = gx * cos_a - gy * sin_a, gx * sin_a + gy * cos_a
        return ax + rx + dx, ay + ry + dy

    def glyph_opacity(self, g, tl, dur):
        """1字の不透明度（入り・退場の掛け率 × karaoke の点灯。draw が重ねる不透明度と同じ。draw は 0.02 以下を描かない）"""
        alpha = self.glyph_state(g, tl, dur)[4]
        if alpha > 0.02 and self.karaoke:
            alpha *= max(self.karaoke_parts(g, tl))
        return alpha

    def glyph_box(self, g, tl, dur, with_motion=False):
        """1字の外接矩形（アンカーを足した画面の座標。カメラの前）と不透明度。回転は外接の幅・高さに直す。描かない字は None。
        with_motion＝True は、検査（安全域・写しとの重なり）だけが使う：W6 の横伸縮（sx・sy）・斜め（skew。0.5度に丸めて描くのと同じ）・小片（pieces の散り）を箱に入れ、
        窓（window。行の座標の範囲）で切られる分は除く。値は描く側と同じ Runtime.extras から取る（式を写さない）。描く位置に使う呼び出し（rule_in_box・_entry_rect）は False のまま"""
        dx, dy, scale, angle, alpha, _ct, _cr = self.glyph_state(g, tl, dur)
        if alpha <= 0.02:
            return None
        cx, cy = self.glyph_center(g, scale, dx, dy)
        w, h = g["img"].width * scale, g["img"].height * scale
        tr = math.radians(self.base_angle + angle + g["angle"])
        if with_motion and self.mot is not None:
            gi = self._glyph_index(g)
            outs = self.mot.outs(tl, dur)
            ex = self.mot.extras(gi, outs)
            if ex is not None:
                pb = self._piece_box(g, ex, cx, cy, scale, tr, alpha) if ex["pieces"] is not None else None
                if pb is not False and pb is not None:
                    box = pb
                else:
                    w, h = w * abs(ex["sx"]), h * abs(ex["sy"])
                    if ex["skew"]:
                        w += abs(math.tan(math.radians(round(ex["skew"] / 0.5) * 0.5))) * h      # 斜めの分の幅（支点は字の画像の中心。motion_image と同じ）
                    box = None
                if pb is False:
                    return None
            else:
                box = None
            if box is None:
                bw = abs(w * math.cos(tr)) + abs(h * math.sin(tr))
                bh = abs(w * math.sin(tr)) + abs(h * math.cos(tr))
                box = (cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2)
            ax, ay = self.anchor
            for _ph, _nm, out in outs:
                if out.window is not None:
                    axis, lo, hi = out.window
                    if axis == "x":
                        box = (max(box[0], ax + lo), box[1], min(box[2], ax + hi), box[3])
                    else:
                        box = (box[0], max(box[1], ay + lo), box[2], min(box[3], ay + hi))
                    if box[2] <= box[0] or box[3] <= box[1]:
                        return None
            return box
        bw = abs(w * math.cos(tr)) + abs(h * math.sin(tr))
        bh = abs(w * math.sin(tr)) + abs(h * math.cos(tr))
        return cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2

    def _glyph_index(self, g):
        """字 g の glyphs の中の番号（描く側の rt.extras の gi と同じ）"""
        m = getattr(self, "_gi_map", None)
        if m is None:
            m = self._gi_map = {id(x): i for i, x in enumerate(self.glyphs)}
        return m[id(g)]

    def _piece_cells(self, g, ex, gcx, gcy, scale, alpha):
        """小片に割った字の、小片ごとの置き場（描く側 _piece_parts と同じ位置の式）。[(r, geom)]：r は小片の動き（None＝描かない、"id"＝そのまま、タプル）、
        geom＝(x0, x1, y0, y1, px_, py_, sx_, sy_, rot)（小片の画像の範囲、画面の中心、横縦の倍率、小片の回転〔度〕）。描く小片でなければ geom は None。_piece_box（箱）が使う"""
        nx, ny, fn = ex["pieces"]
        w, h = g["img"].size
        rad = math.radians(self.base_angle)
        ca, sa = math.cos(rad), math.sin(rad)
        sx, sy = ex["sx"], ex["sy"]
        res = []
        for pj in range(ny):
            for pi in range(nx):
                r = fn((pi + 0.5) / nx - 0.5, (pj + 0.5) / ny - 0.5, pi, pj)
                if r is None:
                    res.append((None, None))
                    continue
                if r == "id":
                    dx = dy = rot = 0.0
                    psx = psy = pa = 1.0
                else:
                    dx, dy, rot, psx, psy, pa = r
                x0, x1 = int(round(pi * w / nx)), int(round((pi + 1) * w / nx))
                y0, y1 = int(round(pj * h / ny)), int(round((pj + 1) * h / ny))
                if x1 <= x0 or y1 <= y0 or alpha * pa <= 0.02:
                    res.append((r, None))
                    continue
                lx, ly = (x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - h / 2
                px_ = gcx + (lx * scale * sx) * ca - (ly * scale * sy) * sa + dx * ca - dy * sa
                py_ = gcy + (lx * scale * sx) * sa + (ly * scale * sy) * ca + dx * sa + dy * ca
                res.append((r, (x0, x1, y0, y1, px_, py_, sx * psx, sy * psy, rot)))
        return res

    def _piece_box(self, g, ex, gcx, gcy, scale, tr, alpha):
        """小片に割った字の外接（描く側 _piece_parts と同じ位置の式）。None＝全部の小片が「そのまま」（字を丸ごと描く＝丸ごとの箱を使う）、False＝描く小片が無い"""
        w, h = g["img"].size
        xs0 = ys0 = float("inf")
        xs1 = ys1 = float("-inf")
        all_id = True
        for r, geom in self._piece_cells(g, ex, gcx, gcy, scale, alpha):
            if r is None or r != "id":
                all_id = False
            if geom is None:
                continue
            x0, x1, y0, y1, px_, py_, psx_, psy_, rot = geom
            pw, ph_ = (x1 - x0) * scale * psx_, (y1 - y0) * scale * psy_
            t_ = tr - math.radians(rot)
            bw = abs(pw * math.cos(t_)) + abs(ph_ * math.sin(t_))
            bh = abs(pw * math.sin(t_)) + abs(ph_ * math.cos(t_))
            xs0, ys0 = min(xs0, px_ - bw / 2), min(ys0, py_ - bh / 2)
            xs1, ys1 = max(xs1, px_ + bw / 2), max(ys1, py_ + bh / 2)
        if all_id:
            return None
        if xs1 < xs0:
            return False
        return xs0, ys0, xs1, ys1

    def overlay_boxes(self, tl, dur):
        """入りの線・長方形・円・多角形・カーソル（W6 の Out.post・cursor。_draw_overlay が描くもの）の外接（画面の座標。カメラの前）。検査だけが使う。見えない（不透明度 0.01 以下・カーソルの消えている間）ものは入れない"""
        if self.mot is None:
            return []
        ax, ay = self.anchor
        rad = math.radians(self.base_angle)
        ca, sa = math.cos(rad), math.sin(rad)
        prims = []
        for _ph, _nm, out in self.mot.outs(tl, dur):
            prims += out.post
            if out.cursor is not None:
                x, y0, y1, col = out.cursor
                prims.append(("rect", x, y0, max(2.0, self.size * 0.05), y1 - y0, col, 1.0 if (int(tl * FPS) // 8) % 2 == 0 else 0.0))
        res = []

        def S(x, y):
            return ax + x * ca - y * sa, ay + x * sa + y * ca

        for pr in prims:
            k = pr[0]
            pad = 0.0
            if k == "line":
                pts, a, pad = [S(x, y) for x, y in pr[1]], pr[4], pr[3] / 2.0
            elif k == "poly":
                pts, a = [S(x, y) for x, y in pr[1]], pr[3]
            elif k == "rect":
                _, x, y, w_, h_, _col, a = pr
                pts = [S(x, y), S(x + w_, y), S(x + w_, y + h_), S(x, y + h_)]
            elif k in ("circle", "ring"):
                _, x, y, r_ = pr[:4]
                a = pr[-1]
                pad = r_ + (pr[5] / 2.0 if k == "ring" else 0.0)
                pts = [S(x, y)]
            else:
                continue
            if a <= 0.01 or not pts:
                continue
            res.append((min(p[0] for p in pts) - pad, min(p[1] for p in pts) - pad, max(p[0] for p in pts) + pad, max(p[1] for p in pts) + pad))
        return res

    def lit_count(self, tl):
        """点灯済みの字数と全字数（静止画のラベル用）"""
        ct = self.cut.get("char_times")
        n = len(self.glyphs)
        if ct is None:
            return n, n
        t = self.cut["start"] + tl
        return sum(1 for x in ct if (t - x) * FPS >= self.light_frames), n

    def _bounds(self):
        xs0 = [g["cx"] - g["img"].width / 2 for g in self.glyphs]
        xs1 = [g["cx"] + g["img"].width / 2 for g in self.glyphs]
        ys0 = [g["cy"] - g["img"].height / 2 for g in self.glyphs]
        ys1 = [g["cy"] + g["img"].height / 2 for g in self.glyphs]
        return min(xs0), min(ys0), max(xs1), max(ys1)

    def _grid_glyphs(self, sprites, text, font_path, text_color, stroke_color, accent, palette_bg):
        """4文字を2×2の格子に置く。格子の線は overlay として描く。"""
        cell = 420
        gsize = 300
        sw = max(gsize // 24, 3) if palette_bg is None else max(gsize // 40, 2)
        glyphs = []
        for k, ch in enumerate(text[:4]):
            fill = accent if k >= 2 else text_color
            img, l, t, adv = sprites.glyph(ch, font_path, gsize, fill, stroke_color, sw)
            cx = (k % 2 - 0.5) * cell
            cy = (k // 2 - 0.5) * cell
            glyphs.append({"key": (ch, font_path, gsize, fill, stroke_color, sw), "img": img,
                           "cx": cx, "cy": cy, "order": k, "row": k // 2, "angle": 0, "mis": [], "u": ch, "sub": (font_path, gsize, fill, stroke_color, sw, False)})
        size = cell * 2 + 40
        ov = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        col = _hex(accent) + (255,)
        d.rectangle([20, 20, size - 20, size - 20], outline=col, width=12)
        d.line([(size / 2, 20), (size / 2, size - 20)], fill=col, width=12)
        d.line([(20, size / 2), (size - 20, size / 2)], fill=col, width=12)
        self.overlay = ov
        self.size = gsize
        return glyphs

    def _stamp_overlay(self, accent):
        """判子の枠と、墨の飛び散り。"""
        x0, y0, x1, y1 = self._bounds()
        pad = 50
        w, h = int(x1 - x0 + pad * 2 + 160), int(y1 - y0 + pad * 2 + 160)
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        col = _hex(accent) + (255,)
        d.rectangle([80, 80, w - 80, h - 80], outline=col, width=max(int(self.size / 22), 8))
        for k in range(26):
            r1 = kinetic_fx._hash01(self.cut["index"] * 13 + k)
            r2 = kinetic_fx._hash01(self.cut["index"] * 29 + k)
            r3 = kinetic_fx._hash01(self.cut["index"] * 41 + k)
            side = k % 4
            if side == 0:
                cx, cy = r1 * w, r2 * 90
            elif side == 1:
                cx, cy = r1 * w, h - r2 * 90
            elif side == 2:
                cx, cy = r2 * 90, r1 * h
            else:
                cx, cy = w - r2 * 90, r1 * h
            rad = 4 + r3 * 22
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=col)
        # 版の欠け（枠の一部をかすれさせる）
        a = np.asarray(ov.getchannel("A"), dtype=np.int16)
        rng = np.random.default_rng(self.cut["index"])
        a = np.where(rng.random(a.shape) < 0.18, 0, a).astype(np.uint8)
        ov.putalpha(Image.fromarray(a))
        return ov

    def _beat_pulse(self, t):
        if not self.beats:
            return 0.0
        k = bisect.bisect_right(self.beats, t) - 1
        if k < 0:
            return 0.0
        return math.exp(-(t - self.beats[k]) / 0.15)

    def glyph_state(self, g, tl, dur, hold=True):
        """時刻tl（カット開始からの秒）での1文字の変形を返す:
        (dx, dy, scale, angle, alpha, crop_top, crop_right)
        hold＝False は意図した保持の動き（heartbeat・breathe・wave・jitter）を足さない。「止まっている」の判定（_read_run）が、保持の動きを除いた位置を見るために使う
        （carry の一定の移動を carry_dy で引くのと同じ扱い）。描画は既定（True）のまま"""
        cut = self.cut
        motion = cut["entrance"]
        f = tl * FPS
        E = _entrance_frames_of(motion, dur, len(self.glyphs))
        dx = dy = 0.0
        scale = 1.0
        angle = 0.0
        alpha = 1.0
        crop_top = 0.0
        crop_right = 0.0
        o = g["order"]

        if motion in ("slam", "slash", "shake"):
            # 衝撃の段階（direction の impacts）を持つカットだけ値を差し替える。無いカットは今までの値（1.8・0.92・3f・5px）
            iv = cut.get("impact_vals") if motion == "slam" else None
            LF = iv["land_frames"] if iv else 3
            lead = (cut["land"] - cut["start"]) * FPS - LF
            p = f - lead
            if p < (-IMPACT_P_EPS if iv else 0.0):   # 段階をもつカットの p＝0 は格子の上（land の丸めの誤差で最初のフレームを落とさない）
                alpha = 0.0
            elif p < LF:
                if iv:
                    # 衝撃の段階をもつカット：入りの1フレーム目から不透明度 1.0（動き §10-3）。縮み方は ease（既定 linear）
                    if iv.get("ease") == "quad":
                        scale = iv["undershoot"] + (iv["overshoot"] - iv["undershoot"]) * (1.0 - p / LF) ** 2
                    else:
                        scale = _lerp(iv["overshoot"], iv["undershoot"], p / LF)
                else:
                    scale = _lerp(1.8, 0.92, p / LF)
                    alpha = min(p / 2, 1.0)
            elif p < E:
                scale = _lerp(iv["undershoot"] if iv else 0.92, 1.0, (p - LF) / (E - LF))
            if motion == "slash":
                angle = -6
            if motion == "shake" or (LF <= p < LF + 4):
                amp = 7 if motion == "shake" else (iv["glyph_shake_px"] if iv else 5) * (1 - (p - LF) / 4)
                dx += amp * math.sin(tl * 71 + o)
                dy += amp * math.cos(tl * 53 + o)
        elif motion == "stagger":
            p = f - o * 2
            if p < 0:
                alpha = 0.0
            else:
                q = _ease_out(p / E)
                scale = _lerp(1.5, 1.0, q)
                dy = _lerp(-50, 0, q)
                alpha = min(p / 2, 1.0)
        elif motion in ("slide_l", "slide_r", "dash"):
            direction = -1 if motion != "slide_r" else 1
            if motion == "dash":
                direction = -1 if cut["index"] % 2 else 1
            q = _ease_out((f - g["row"] * 2) / E)
            dx = direction * _lerp(760, 0, q)
            alpha = 1.0 if q > 0 else 0.0
        elif motion == "mask":
            # 持ち上げと切り抜きは draw() 側で行う
            alpha = 1.0 if f - o > 0 else 0.0
        elif motion == "spread":
            q = _ease_out(f / E)
            dx = g["cx"] * _lerp(-0.45, 0.12, q)
            alpha = min(f / 3, 1.0)
        elif motion == "converge":
            q = _ease_out(f / E)
            rnd = math.sin(o * 12.9898) * 43758.5453
            rx = (rnd - math.floor(rnd)) * 2 - 1
            rnd2 = math.sin(o * 78.233) * 12345.678
            ry = (rnd2 - math.floor(rnd2)) * 2 - 1
            dx = rx * 520 * (1 - q)
            dy = ry * 700 * (1 - q)
            angle = rx * 70 * (1 - q)
            alpha = min(f / 3, 1.0)
        elif motion == "rotate":
            q = _ease_out(f / E)
            angle = _lerp(-90, 0, q)
            scale = _lerp(0.6, 1.0, q)
            alpha = min(f / 2, 1.0)
        elif motion == "fall":
            lead = (cut["land"] - cut["start"]) * FPS - E
            p = f - lead - o * 1
            if p < 0:
                alpha = 0.0
            else:
                q = min(p / E, 1.0)
                dy = -1100 * (1 - q) ** 2
                if 1.0 <= p / E < 1.5:
                    dy += 18 * math.sin((p / E - 1) * 2 * math.pi)
        elif motion == "grow":
            p = f / E
            if p < 0.7:
                scale = _lerp(0.3, 1.15, p / 0.7)
            elif p < 1:
                scale = _lerp(1.15, 1.0, (p - 0.7) / 0.3)
            alpha = min(f / 2, 1.0)
        elif motion == "float":
            q = _ease_out(f / E)
            dy = _lerp(70, 0, q) + 6 * math.sin(tl * 3 + o * 0.5)
            alpha = q
        elif motion == "bounce":
            p = f - o * 1.5
            if p < 0:
                alpha = 0.0
            else:
                q = min(p / E, 1.0)
                # 上から落ちて2回弾む
                dy = -420 * abs(math.cos(q * math.pi * 1.5)) * (1 - q) ** 1.5
                scale = 1.0 + 0.08 * math.sin(q * math.pi * 3) * (1 - q)
                alpha = min(p / 2, 1.0)
        elif motion == "stamp":
            lead = (cut["land"] - cut["start"]) * FPS - 3
            p = f - lead
            if p < 0:
                alpha = 0.0
            elif p < 3:
                scale = _lerp(2.4, 0.9, p / 3)
                alpha = min(p / 1.5, 1.0)
            elif p < E:
                scale = _lerp(0.9, 1.0, (p - 3) / (E - 3))
            if 3 <= p < 6:
                dy += 10 * (1 - (p - 3) / 3)
        elif motion == "scatter":
            p = f - o * 3
            if p < 0:
                alpha = 0.0
            else:
                q = _ease_out(p / E)
                scale = _lerp(1.7, 1.0, q)
                alpha = min(p / 2, 1.0)
        elif motion == "pop":
            p = f - 2 - o * 3
            if p < 0:
                alpha = 0.0
            else:
                q = min(p / E, 1.0)
                scale = _lerp(0.2, 1.12, q / 0.7) if q < 0.7 else _lerp(1.12, 1.0, (q - 0.7) / 0.3)
                alpha = min(p / 2, 1.0)
        elif motion == "neon":
            p = f - o * 2
            if p < 0:
                alpha = 0.0
            else:
                crop_right = 1 - _ease_out(p / E)
                flicker = (0.35, 1.0, 0.5, 1.0)
                alpha = flicker[int(p)] if p < len(flicker) else 1.0
        elif motion == "cut":
            # 開始の 0.2 秒前から draw が呼ばれるので、開始前は出さない（分岐が無いと全文が先に出る）
            alpha = 0.0 if tl < 0 else 1.0
        elif motion == "karaoke":
            # 不透明度は karaoke_parts（未点灯・点灯の段階）が決める。ここは退場の掛け率の土台（開始前だけ 0）
            alpha = 0.0 if tl < 0 else 1.0
            ct = cut.get("char_times")
            if cut.get("karaoke_land") and ct:
                p = (cut["start"] + tl - cut.get("karaoke_land_at", ct[0])) * FPS
                if 0 <= p < 3:
                    scale = _lerp(1.06, 1.0, p / 3)
            if cut.get("step"):
                dy += step_dy(cut["step"], (cut["start"] + tl - cut["step_at"]) * FPS)

        if hold and cut.get("hold") == "heartbeat" and f > E:
            scale *= 1 + 0.08 * self._beat_pulse(cut["start"] + tl)
        if hold and cut.get("hold") in HOLD_MOTIONS and f > E:
            hdx, hdy, hscale, hangle = self._hold_state(cut["hold"], g, tl, dur, f - E)
            dx += hdx
            dy += hdy
            scale *= hscale
            angle += hangle
        if cut.get("hold") == CARRY:
            dy += self.carry_dy(g, tl, dur)
        scale *= g.get("gscale", 1.0)

        # 退場
        remain = (dur - tl) * FPS
        exit_name = cut.get("exit")
        exit_sec = _exit_fade_sec(exit_name)
        if exit_name == "swap":
            pass   # 退場なし。次の行の入りと同じフレームで差し替わる
        elif exit_sec is not None:
            n = exit_sec * FPS
            if remain < n:
                alpha *= max(remain, 0) / n
        elif cut.get("exit") == "fly" and remain < 7:
            q = 1 - max(remain, 0) / 7
            scale *= 1 + 3.0 * q * q
            alpha *= 1 - q * q
        elif cut.get("exit") == "split" and remain < 8:
            pass
        elif cut.get("exit") == "shatter" and remain < 10:
            q = 1 - max(remain, 0) / 10
            alpha *= 1 - q * q
        elif kinetic_motion.is_motion("exit", exit_name):
            pass     # W6 の退場：下の Runtime.combine が畳む
        elif cut.get("exit") in ("fall", "drift"):
            edx, edy, escale, eangle, ealpha = self._exit_state(cut["exit"], g, tl, dur)
            dx += edx
            dy += edy
            scale *= escale
            angle += eangle
            alpha *= ealpha
        elif cut["motion"] == "erase" and remain < 8:
            crop_right = 1 - max(remain, 0) / 8
        elif remain < EXIT_FRAMES:
            q = max(remain, 0) / EXIT_FRAMES
            alpha *= q
            scale *= _lerp(0.9, 1.0, q)
        rr_ = cut.get("row_reveal")
        if rr_:
            t_rev = rr_.get(str(g["row"]))
            if t_rev is not None and cut["start"] + tl < t_rev - 1e-6:
                alpha = 0.0      # 段の一部を後から出す（row_reveal）：その時刻までは描かない。描画・不透明度・外接矩形・安全域・字の無いコマの検査が全部ここを通る
        if self.mot is not None:
            # W6 の動き（入り・保持・退場）を足す。hold＝False（止まっているかの判定）は保持の動きを足さない
            return self.mot.combine(g["order"], g, (dx, dy, scale, angle, alpha, crop_top, crop_right), tl, dur, hold)
        return dx, dy, scale, angle, alpha, crop_top, crop_right

    def carry_dy(self, g, tl, dur):
        """carry の移動量（px。下が正）。行の開始（tl＝0）から一定の速さ × 経過時間。表示の長さ（dur）で止める（延ばした間は止めた状態）。
        carry の無い行・指定の無い列は 0.0（足しても出力は変わらない）"""
        sp = carry_spec(self.cut, g["row"])
        if sp is None:
            return 0.0
        # 整数 px に丸めてから足す（小数のまま字ごとに int() で切り捨てると、同じ列の字が別々のフレームで1px ずつ動く。T35 C1 レビュー 中-1）
        return float(math.floor(sp[1] * sp[0] * min(max(tl, 0.0), dur) + 0.5))

    def _plain_exit_alpha(self, remain):
        """下敷き・重ね物の、既定の退場の不透明度。swap（退場なし）と fade:<秒> は glyph_state と同じ扱い"""
        name = self.cut.get("exit")
        if name == "swap":
            return 1.0
        sec = _exit_fade_sec(name)
        if sec is not None:
            return min(max(remain, 0) / (sec * FPS), 1.0)
        if remain < EXIT_FRAMES:
            return max(remain, 0) / EXIT_FRAMES
        return 1.0

    def _exit_frames(self, dur):
        """退場にかける長さ（フレーム）。定義は _exit_frames_of（判定側と同じ値）"""
        return _exit_frames_of(self.cut.get("exit"), dur)

    def _noise(self, g, *keys):
        """この文字・このカットで決まる -1〜1 の乱数（フレームごとに変えたいときは keys に刻みを入れる）"""
        n = self.cut["index"] * 7919 + g["order"] * 131
        for k in keys:
            n = n * 31 + int(k)
        return kinetic_fx._hash01(n) * 2 - 1

    def _hold_state(self, hold, g, tl, dur, since):
        """保持: 行が止まっている間の小さな動き。(dx, dy, scale, angle)。
        量は入りの直後に立ち上がり、退場に入ると消える。控えめが原則"""
        remain = (dur - tl) * FPS
        amt = min(since / (HOLD_RAMP_SEC * FPS), 1.0) * min(max(remain, 0) / max(self._exit_frames(dur), 1), 1.0)
        if amt <= 0:
            return 0.0, 0.0, 1.0, 0.0
        size = g["img"].size[1]
        o = g["order"]
        if hold == "breathe":
            # 呼吸: 行全体が 0.9Hz でわずかに膨らみ縮む（しっとりした行）
            # 振幅と周期は direction の hold_amp・hold_hz（T39 回2）。書かない行は今までの ±3.5%・0.9Hz
            return 0.0, 0.0, 1 + self.cut.get("hold_amp", 0.035) * math.sin(tl * math.tau * self.cut.get("hold_hz", 0.9)) * amt, 0.0
        if hold == "wave":
            # ウェーブ: 1字ずつ位相をずらして上下し、少し傾く（弾む曲・子ども向け）
            ph = tl * 7 + o * 0.75
            return 0.0, math.sin(ph) * size * 0.07 * amt, 1.0, math.cos(ph) * 5 * amt
        if hold == "jitter":
            # ジッター: 12Hz の刻みで 1 字ずつ小さく震える（速い曲）
            step = int(tl * 12)
            a = size * 0.025 * amt
            return (self._noise(g, step, 1) * a, self._noise(g, step, 2) * a,
                    1.0, self._noise(g, step, 3) * 4 * amt)
        return 0.0, 0.0, 1.0, 0.0

    def _exit_state(self, exit_name, g, tl, dur):
        """間のある退場。(dx, dy, scale, angle, alpha)。
        fall: 直前に震えてから 1 字ずつ重力で落ちる。drift: 1 字ずつ縮みながら舞い上がって消える"""
        out_f = self._exit_frames(dur)
        te = out_f - (dur - tl) * FPS  # 退場に入ってからのフレーム数（負なら手前）
        size = g["img"].size[1]
        u1, u2, u3 = ((self._noise(g, k) + 1) / 2 for k in (1, 2, 3))
        if exit_name == "fall":
            if te < 0:
                if te > -0.25 * FPS:
                    return self._noise(g, int(tl * 12)) * size * 0.03, 0.0, 1.0, 0.0, 1.0
                return 0.0, 0.0, 1.0, 0.0, 1.0
            x = max(te - u1 * out_f * 0.4, 0.0) / max(out_f * 0.6, 1.0)
            return ((u2 * 2 - 1) * VIDEO_SIZE[0] * 0.05 * x, VIDEO_SIZE[1] * 1.3 * x * x,
                    1.0, (u3 * 2 - 1) * 70 * x, 1.0)
        x = min(max((te - u1 * out_f * 0.3) / max(out_f * 0.7, 1.0), 0.0), 1.0)
        e = x * x
        ang = u2 * math.tau
        dist = size * 1.6 * (0.3 + 0.7 * u3)
        return (math.cos(ang) * dist * e, math.sin(ang) * dist * e - size * 0.3 * e,
                1 - 0.35 * e, 0.0, 1 - e * e)

    def _exit_fade(self, tl, dur):
        """下敷き・重ね物を fall / drift に合わせて消すための不透明度（1 = そのまま）。W6 の退場は、退場の進み p に合わせて薄れる"""
        if kinetic_motion.is_motion("exit", self.cut.get("exit")):
            out_f = self._exit_frames(dur)
            te = out_f - (dur - tl) * FPS
            return 1.0 if te <= 0 else 1.0 - smooth_step(te / max(out_f, 1.0))
        if self.cut.get("exit") not in ("fall", "drift"):
            return 1.0
        out_f = self._exit_frames(dur)
        te = out_f - (dur - tl) * FPS
        return 1.0 if te <= 0 else max(1 - te / max(out_f * 0.6, 1.0), 0.0)

    def _shadow_img(self, g):
        im = self._shadows.get(g["key"])
        if im is None:
            im = Image.new("RGBA", g["img"].size, _hex(self.shadow_color) + (255,))
            im.putalpha(g["img"].getchannel("A"))
            self._shadows[g["key"]] = im
        return im

    def _draw_long_shadow(self, frame, tl, dur, sprites, cos_a, sin_a, total_angle_of):
        """長い影: 全部の文字の影を右下へ段状に伸ばしてから、文字本体を上に描く。
        影を先に全字分描くので、隣の文字の上に影がかぶらない"""
        cut = self.cut
        ax, ay = self.anchor
        for g in self.glyphs:
            dx, dy, scale, angle, alpha, crop_top, crop_right = self.glyph_state(g, tl, dur)
            if alpha <= 0.05 or cut["entrance"] == "mask":
                continue
            size = g["img"].size[1]
            step = max(size * 0.045, 4) * scale
            key = ("shadow",) + tuple(g["key"]) if isinstance(g["key"], tuple) else ("shadow", g["key"])
            im = sprites.transformed(key, self._shadow_img(g), scale, total_angle_of(g, angle), alpha * 0.9,
                                     crop_top, crop_right)
            if im is None:
                continue
            gx = g["cx"] * scale
            gy = g["cy"] * scale
            rx = gx * cos_a - gy * sin_a
            ry = gx * sin_a + gy * cos_a
            px = ax + rx + dx - im.size[0] / 2
            py = ay + ry + dy - im.size[1] / 2
            for k in range(6, 0, -1):
                frame.paste(im, (int(px + step * k), int(py + step * k)), im)

    def rule_in_box(self):
        """線から字へ（rule_in）の線の位置：字が出きった後の、読み字の外接矩形（x0, x1）と、線の上端の y。字が無ければ None"""
        dur = self.cut["end"] - self.cut["start"]
        tl = min(RULE_FRAMES / FPS + self.cut["reveal"]["sec"] + 0.1, dur)
        boxes = [b for b in (self.glyph_box(g, tl, dur) for g in self.glyphs) if b is not None]
        if not boxes:
            return None
        return min(b[0] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes) + RULE_GAP

    def _draw_rule_in(self, frame, tl, dur, k, dim):
        box = self.rule_in_box()
        if box is None:
            return
        x0, x1, y0 = box
        xe = int(round(x0 + (x1 - x0) * k)) - 1
        if xe < int(round(x0)):
            return
        d = ImageDraw.Draw(frame)
        d.rectangle([int(round(x0)), int(round(y0)), xe, int(round(y0)) + RULE_PX - 1],
                    fill=_hex(self.colors[0]))

    def draw(self, frame, t, sprites, cam=(1.0, 0.0, 0.0, 0.0), dim=1.0, dx=0.0, alpha_step=20):
        """dim：残した列（stack。T35 C2）として描くときの不透明度の掛け率（0〜1）。1.0 は今までと同じ（掛けない・刻みも変えない）
        dx：行全体を右へずらす量（px。page の送り。U1）。0 は今までと同じ。alpha_step：dim が 1 でないときの不透明度の刻み（既定 20 ＝ 0.05 刻み。
        page の薄れは 100 ＝ 0.01 刻みで、段が見えないようにする）"""
        if dx:
            a0 = self.anchor
            self.anchor = (a0[0] + dx, a0[1])
            try:
                return self.draw(frame, t, sprites, cam, dim, 0.0, alpha_step)
            finally:
                self.anchor = a0
        cut = self.cut
        tl = t - cut["start"]
        dur = cut["end"] - cut["start"]
        if tl < -0.2 or tl > dur:
            return
        koma = cut.get("koma") or 0
        if koma:
            # コマ打ち: 文字の時間だけを 1/koma 秒の刻みに落とす（背景とカメラは滑らかなまま）
            tl = math.floor(tl * koma + 1e-6) / koma
        # 背景の巨大文字: ゆっくり流れ、背景カメラと逆向きに大きく動く（単色背景でもカメラが感じられる）
        _zoom, px, py, _angle = cam
        show_echo = (cut.get("decor") not in ("wall", "tunnel", "kanji", "rings")
                     and not cut.get("profile_kids") and cut.get("echo", True))
        ex = int(VIDEO_SIZE[0] / 2 - self.echo.size[0] / 2
                 + (40 - 80 * tl / max(dur, 0.1)) * (1 if cut["index"] % 2 else -1) - px * 260)
        ey = int(VIDEO_SIZE[1] * (0.22 if cut["index"] % 2 else 0.78) - self.echo.size[1] / 2 - py * 360)
        if show_echo:
            frame.paste(self.echo, (ex, ey), self.echo)

        ax, ay = self.anchor
        if self.under is not None:
            self._draw_under(frame, tl, dur)
        if self.layers:
            self._draw_layers(frame, tl, dur)
        if self.treat_layers:
            self._draw_layers(frame, tl, dur, [L for L in self.treat_layers if L["z"] == "under"], "tlayer_u")
        base_angle = self.base_angle
        rad = math.radians(base_angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        motion = cut["entrance"]
        E = ENTRANCE_FRAMES.get(motion, 6)
        f = tl * FPS

        if motion == "dash" and 0 < f < E + 2:
            ghosts = [(0.35, 3), (0.18, 6)]
        else:
            ghosts = []

        if cut.get("texture") == "long_shadow":
            self._draw_long_shadow(frame, tl, dur, sprites, cos_a, sin_a,
                                   lambda g, angle: base_angle + angle + g["angle"])
        if self.t_shadow is not None:
            self._draw_treat_shadow(frame, tl, dur, sprites, dim)

        if self.glow is not None and self.glyphs:
            # 文字の後ろの光。入りと同時に出て行の間は保持（明滅なし）。退場は文字と同じ掛け率
            ga = self.glyph_state(self.glyphs[0], tl, dur)[4] * dim
            if ga > 0.02:
                gim = sprites.transformed(("glow", cut["index"]), self.glow, 1.0, 0, ga, 0.0, 0.0)
                if gim is not None:
                    gcx, gcy = self.glow_center
                    frame.paste(gim, (int(ax + gcx - gim.size[0] / 2), int(ay + gcy - gim.size[1] / 2)), gim)

        if cut.get("step") and self.karaoke:
            # 足跡の残像（step）：入りの高い位置（dive）と半分の高さに薄い像を置き去りにして STEP_GHOST_SEC で消す（字は動かない）。本物の字より先に描く
            gt = cut["start"] + tl - cut["step_at"]
            if 0 <= gt < STEP_GHOST_SEC:
                dive = STEP_LEVELS[cut["step"]]["dive"]
                fade = 1.0 - gt / STEP_GHOST_SEC
                for g in self.glyphs:
                    _dx, _dy, gscale, gangle, galpha, _ct, _cr = self.glyph_state(g, tl, dur)
                    if galpha <= 0.02:
                        continue
                    gm, ga_ = self.karaoke_parts(g, tl)
                    ghost_a = max(gm, ga_) * galpha * dim
                    gtot = base_angle + gangle + g["angle"]
                    for ga, gdy in ((STEP_GHOST_ALPHA[0], -dive), (STEP_GHOST_ALPHA[1], -dive * 0.5)):
                        a_ = ghost_a * ga * fade
                        if a_ <= 0.02:
                            continue
                        gcx, gcy = self.glyph_center(g, gscale, 0.0, gdy)
                        key, img_ = (g["alt"][0], g["alt"][1]) if "alt" in g else (g["key"], g["img"])
                        im = sprites.transformed(key, img_, gscale, gtot, a_, 0.0, 0.0, alpha_step=20)
                        if im is not None:
                            frame.paste(im, (int(gcx - im.size[0] / 2), int(gcy - im.size[1] / 2)), im)

        reveal_q = 1.0
        if cut.get("reveal"):
            rsec_ = cut["reveal"]["sec"]
            rdelay_ = RULE_FRAMES / FPS if cut.get("rule_in") else 0.0   # 線から字へ：線を引き終えてから字が出る
            if tl - rdelay_ < rsec_:
                reveal_q = _ease_out(max(tl - rdelay_, 0.0) / rsec_)
            if cut.get("rule_in") and 0 <= tl < rdelay_ + rsec_:
                self._draw_rule_in(frame, tl, dur, min(tl * FPS / RULE_FRAMES, 1.0), dim)
        if self.mot is not None:
            # W6 の動きを持つカット：字は kinetic_motion_rt が描く（横伸縮・斜め・色・字の差し替え・窓などは通常の描き方に無い）
            kinetic_motion_rt.draw_motion(self, frame, tl, dur, sprites, dim, alpha_step)
        for g in (() if self.mot is not None else self.glyphs):
            dx, dy, scale, angle, alpha, crop_top, crop_right = self.glyph_state(g, tl, dur)
            if dim != 1.0:
                alpha *= dim
            if alpha <= 0.02:
                continue
            if self.karaoke:
                a_main, a_acc = self.karaoke_parts(g, tl)
                total_angle = base_angle + angle + g["angle"]
                kcx, kcy = self.glyph_center(g, scale, dx, dy)
                layers = [(g["alt"][0], g["alt"][1], a_main), (g["key"], g["img"], a_acc)] if "alt" in g \
                    else [(g["key"], g["img"], a_main)]
                for lkey, limg, la in layers:
                    if la * alpha <= 0.02:
                        continue
                    im = sprites.transformed(lkey, limg, scale, total_angle, la * alpha, crop_top, crop_right, alpha_step=alpha_step)
                    if im is None:
                        continue
                    full_h = im.size[1]
                    py_ = int(kcy - full_h / 2)
                    if reveal_q < 1.0:
                        # 入りの切り抜き（reveal）：字の枠の下端（up）／上端（down）から出る。字ごとの遅れなし
                        shown_ = int(full_h * reveal_q)
                        if shown_ <= 0:
                            continue
                        if cut["reveal"]["dir"] == "up":
                            im = im.crop((0, 0, im.size[0], shown_))
                            py_ += full_h - shown_
                        else:
                            im = im.crop((0, full_h - shown_, im.size[0], full_h))
                    frame.paste(im, (int(kcx - im.size[0] / 2), py_), im)
                continue
            reveal_clip = None
            if motion == "mask":
                p = f - g["order"]
                q = _ease_out(p / E) if p > 0 else 0.0
                if q <= 0:
                    continue
                reveal_clip = q
            elif reveal_q < 1.0:
                if reveal_q <= 0:
                    continue
                reveal_clip = reveal_q
            gx = g["cx"] * scale
            gy = g["cy"] * scale
            rx = gx * cos_a - gy * sin_a
            ry = gx * sin_a + gy * cos_a
            total_angle = base_angle + angle + g["angle"]
            for ghost_alpha, back in [(1.0, 0)] + ghosts:
                if back:
                    gdx, gdy, _, _, _, _, _ = self.glyph_state(g, max(tl - back / FPS, 0), dur)
                    a = alpha * ghost_alpha
                else:
                    gdx, gdy = dx, dy
                    a = alpha
                if reveal_clip is not None:
                    # 下から持ち上がり、元の枠の下端で切れて見える
                    h = g["img"].size[1]
                    im = sprites.transformed(g["key"], g["img"], scale, total_angle, a, 0.0, crop_right)
                    if im is None:
                        continue
                    shown = int(im.size[1] * reveal_clip)
                    if shown <= 0:
                        continue
                    down_ = motion != "mask" and cut.get("reveal", {}).get("dir") == "down"
                    if down_:
                        im = im.crop((0, im.size[1] - shown, im.size[0], im.size[1]))     # 下向き：上端から下りる
                    else:
                        im = im.crop((0, 0, im.size[0], shown))
                    px = ax + rx + gdx - im.size[0] / 2
                    top = ay + ry - (h * scale) / 2
                    py = top if down_ else top + (h * scale) - shown
                    frame.paste(im, (int(px), int(py)), im)
                    continue
                gcx, gcy = self.glyph_center(g, scale, gdx, gdy)
                for (mkey, mimg), (ox, oy) in zip(g.get("mis", []), ((9, 6), (-7, -5))):
                    mim = sprites.transformed(mkey, mimg, scale, total_angle, a * 0.9, crop_top, crop_right)
                    if mim is not None:
                        frame.paste(mim, (int(gcx - mim.size[0] / 2 + ox),
                                          int(gcy - mim.size[1] / 2 + oy)), mim)
                if dim != 1.0:
                    im = sprites.transformed(g["key"], g["img"], scale, total_angle, a, crop_top, crop_right, alpha_step=alpha_step)   # 既定 0.05 刻み（0.55 を 0.6 に丸めない）
                else:
                    im = sprites.transformed(g["key"], g["img"], scale, total_angle, a, crop_top, crop_right)
                if im is None:
                    continue
                px = gcx - im.size[0] / 2
                py = gcy - im.size[1] / 2
                remain = (dur - tl) * FPS
                if cut.get("exit") == "split" and remain < 8:
                    q = 1 - max(remain, 0) / 8
                    half = im.size[1] // 2
                    top, bottom = im.crop((0, 0, im.size[0], half)), im.crop((0, half, im.size[0], im.size[1]))
                    frame.paste(top, (int(px - 70 * q), int(py - 50 * q)), top)
                    frame.paste(bottom, (int(px + 70 * q), int(py + half + 50 * q)), bottom)
                    continue
                if cut.get("exit") == "shatter" and remain < 10:
                    # 1字を4片に割り、片ごとに違う向きへ飛ばして落とす
                    q = 1 - max(remain, 0) / 10
                    for piece, x0, y0, ox, oy in shatter_pieces(im, q, g["order"] * 4 + cut["index"]):
                        frame.paste(piece, (int(px + x0 + ox), int(py + y0 + oy)), piece)
                    continue
                frame.paste(im, (int(px), int(py)), im)

        if self.treat_layers:
            self._draw_layers(frame, tl, dur, [L for L in self.treat_layers if L["z"] == "over"], "tlayer_o")
        if (cut.get("bouten") or self.bouten_spec is not None) and self.karaoke:
            self._draw_bouten(frame, tl, dur, dim)

        if self.overlay is not None:
            self._draw_overlay(frame, tl, dur)
        self._draw_slash(frame, tl)
        if cut.get("exit") == "split":
            remain = (dur - tl) * FPS
            if 5 < remain < 8:
                d = ImageDraw.Draw(frame)
                d.line([(-50, ay + 60), (VIDEO_SIZE[0] + 50, ay - 60)], fill=(255, 255, 255), width=8)

    def _draw_layers(self, frame, tl, dur, layers=None, tag="layer"):
        """構図の原理の面・格子・区画（字の下）。出入りは下敷き（card）と同じ：行の頭から全部が出て、退場は文字と同じ掛け率で消える。
        layers・tag：字の加工（treat の mark）の層を同じ仕組みで描くときに渡す（字の下 under と字の上 over。既定は self.layers）"""
        cut = self.cut
        layers = self.layers if layers is None else layers
        f = tl * FPS
        remain = (dur - tl) * FPS
        if f < 0:
            return
        a = self._plain_exit_alpha(remain)
        if cut.get("exit") == "fly" and remain < 7:
            a *= (max(remain, 0) / 7)
        a *= self._exit_fade(tl, dur)
        if a <= 0.02:
            return
        ax, ay = self.anchor
        rad = math.radians(self.base_angle)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        for k, L in enumerate(layers):
            img, m = kinetic_layout.layer_image(L)
            rx = L["cx"] * cos_a - L["cy"] * sin_a
            ry = L["cx"] * sin_a + L["cy"] * cos_a
            im = img
            if self.base_angle or a < 0.999:
                if img.width * img.height <= 700 * 700:
                    # 鍵は層の身元（L["id"]。構図の面は配色込み、mark の層は色・箱込み）。行番号と順番だけだと、同じ行・同じ番号の別の面（別の意匠・配色）が入れ替わる
                    im = self._shared.transformed((tag, L["id"], img.size), img, 1.0, -self.base_angle, a, 0.0, 0.0)
                else:
                    if self.base_angle:
                        im = im.rotate(round(-self.base_angle), resample=Image.BILINEAR, expand=True)
                    if a < 0.999:
                        al = im.getchannel("A").point(lambda v: int(v * a))
                        im = im.copy()
                        im.putalpha(al)
            if im is None:
                continue
            frame.paste(im, (int(ax + rx - im.size[0] / 2), int(ay + ry - im.size[1] / 2)), im)

    def _draw_bouten(self, frame, tl, dur, dim):
        """傍点（bouten）：字が点灯した瞬間に、その字の上へ小さな点（字の約 0.15 倍・本文と同じ色）が灯り、行の終わりまで残る。
        点灯する字（karaoke の char_times）だけ。bouten の無い行は通らない"""
        ct = self.cut.get("char_times")
        if ct is None:
            return
        cut = self.cut
        color = _hex(self.colors[0])
        rad = 0.075 * self.size
        up = 0.66 * self.size
        if self.bouten_spec is not None:
            # treat の mark/bouten（意匠の値：既定は既存の傍点と同じ 半径 size*0.075・字の中心の上 size*0.66）
            rad = kinetic_treat.num(self.bouten_spec["r"], self.size)
            up = -kinetic_treat.num(self.bouten_spec["dy"], self.size)
            color = kinetic_treat.color(self.bouten_spec.get("color", "text"), self.tpal)
        for g in self.glyphs:
            dx, dy, scale, angle, alpha, _ctop, _cr = self.glyph_state(g, tl, dur)
            alpha *= dim
            if alpha <= 0.02:
                continue
            age = cut["start"] + tl - ct[g.get("ct", g["order"])]
            if age < 0:
                continue
            pop = 1.0 + 0.8 * (1.0 - (3 - 2 * (age / 0.15)) * (age / 0.15) ** 2) if age < 0.15 else 1.0     # 灯る瞬間だけ少し大きい
            r = rad * scale * pop
            cx_, cy_ = self.glyph_center(g, scale, dx, dy - up * scale)
            S = 4
            side = int(r * 2 + 4)
            m = Image.new("L", (side * S, side * S), 0)
            ImageDraw.Draw(m).ellipse([(side / 2 - r) * S, (side / 2 - r) * S, (side / 2 + r) * S, (side / 2 + r) * S], fill=int(255 * min(alpha, 1.0)))
            m = m.resize((side, side), Image.LANCZOS)
            frame.paste(color, (int(cx_ - side / 2), int(cy_ - side / 2)), m)

    def _draw_under(self, frame, tl, dur):
        cut = self.cut
        f = tl * FPS
        remain = (dur - tl) * FPS
        if f < 0:
            return
        im = self.under
        if cut["under"] == "brush":
            reveal = min(f / 7, 1.0)
            if reveal <= 0:
                return
            im = im.crop((0, 0, max(int(im.width * _ease_out(reveal)), 1), im.height))
            angle = -2
        else:
            angle = self.base_angle
        a = self._plain_exit_alpha(remain)
        if cut.get("exit") == "fly" and remain < 7:
            a *= (max(remain, 0) / 7)
        a *= self._exit_fade(tl, dur)
        key = ("under", cut["index"], im.size)
        im = self._shared.transformed(key, im, 1.0, angle, a, 0.0, 0.0)
        if im is None:
            return
        ax, ay = self.anchor
        x0, y0, x1, y1 = self._bounds()
        full_w = self.under.width
        cx = ax + (x0 + x1) / 2
        cy = ay + (y0 + y1) / 2
        left = cx - full_w / 2
        frame.paste(im, (int(left), int(cy - im.height / 2)), im)

    def _draw_overlay(self, frame, tl, dur):
        cut = self.cut
        f = tl * FPS
        remain = (dur - tl) * FPS
        if cut["layout"] == "grid":
            a = min(f / 4, 1.0)
            scale = 1.0
        else:
            p = f - ((cut["land"] - cut["start"]) * FPS - 3)
            if p < 3:
                return
            a = 1.0
            scale = 1.0 if p >= ENTRANCE_FRAMES["stamp"] else _lerp(0.9, 1.0, (p - 3) / 3)
        a *= self._plain_exit_alpha(remain)
        if cut.get("exit") == "fly" and remain < 7:
            q = 1 - max(remain, 0) / 7
            scale *= 1 + 3.0 * q * q
            a *= 1 - q * q
        a *= self._exit_fade(tl, dur)
        if a <= 0.02:
            return
        key = ("overlay", cut["index"], id(self.overlay))
        im = self._shared.transformed(key, self.overlay, scale, self.base_angle, a, 0.0, 0.0)
        if im is None:
            return
        ax, ay = self.anchor
        x0, y0, x1, y1 = self._bounds()
        cx = ax + (x0 + x1) / 2 * scale if cut["layout"] != "grid" else ax
        cy = ay + (y0 + y1) / 2 * scale if cut["layout"] != "grid" else ay
        frame.paste(im, (int(cx - im.size[0] / 2), int(cy - im.size[1] / 2)), im)

    def _draw_slash(self, frame, tl):
        cut = self.cut
        ax, ay = self.anchor
        if cut["entrance"] == "slash":
            p = (tl - (cut["land"] - cut["start"])) * FPS
            if 0 <= p <= 6:
                d = ImageDraw.Draw(frame)
                q = p / 6
                x0 = -200 + q * 1480
                d.line([(x0 - 700, ay + 420), (x0, ay - 420)], fill=(255, 255, 255), width=10)


# ---------------------------------------------------------------------------
# 背景

_SPRITES = None
_DECOR = None
_COVERS = {}


def _shared_sprites():
    """文字画像のキャッシュはレンダラーを作り直しても使い回す（GUIのプレビュー用）。"""
    global _SPRITES
    if _SPRITES is None:
        _SPRITES = _Sprites(_Fonts())
    return _SPRITES


def _shared_decor():
    global _DECOR
    if _DECOR is None:
        _DECOR = kinetic_fx.Decor(_shared_sprites().fonts)
    return _DECOR


VIDEO_EXTS = (".mp4", ".mov", ".webm", ".m4v")


def _make_cover(img, brightness=0.55):
    W, H = VIDEO_SIZE
    s = max(W / img.width, H / img.height)
    img = img.resize((int(img.width * s) + 1, int(img.height * s) + 1), Image.LANCZOS)
    return ImageEnhance.Brightness(img).enhance(brightness)


class _ImageSource:
    def __init__(self, path, brightness=0.55):
        path = Path(path)
        key = (str(path), path.stat().st_mtime, brightness)
        cover = _COVERS.get(key)
        if cover is None:
            cover = _make_cover(Image.open(path).convert("RGB"), brightness)
            if len(_COVERS) > 16:
                _COVERS.clear()
            _COVERS[key] = cover
        self.cover = cover

    def cover_at(self, t):
        return self.cover


class _VideoSource:
    """動画の背景。曲の時刻に合わせて繰り返し再生する。"""

    def __init__(self, path, brightness=0.6):
        from moviepy import VideoFileClip

        self.clip = VideoFileClip(str(path), audio=False)
        self.duration = max(self.clip.duration, 0.1)
        self._last = (None, None)
        self.brightness = brightness

    def cover_at(self, t):
        fi = int((t % self.duration) * FPS)
        if self._last[0] == fi:
            return self._last[1]
        arr = self.clip.get_frame(min(fi / FPS, self.duration - 0.001))
        img = Image.fromarray(arr)
        W, H = VIDEO_SIZE
        s = max(W / img.width, H / img.height) * 1.12
        img = img.resize((int(img.width * s) + 1, int(img.height * s) + 1), Image.BILINEAR)
        cover = ImageEnhance.Brightness(img).enhance(self.brightness)
        self._last = (fi, cover)
        return cover


def _thin_beats(beats, min_gap):
    """min_gap 秒より近い拍を間引く。背景の弾みを落ち着かせるために使う。"""
    out = []
    for b in beats or []:
        if not out or b - out[-1] >= min_gap:
            out.append(b)
    return out


class _Background:
    """背景画像は画面を覆う大きさ（縦長画面に横長画像なら横に余りが出る）で
    保持し、カメラの窓（寄り・パン位置・傾き）で切り出す。
    複数の背景（画像・動画）を持ち、カットごとに bg_image で選ぶ。"""

    def __init__(self, image_path, beats, style, brightness=0.55, calm=False):
        self.main = str(image_path)
        self._sources = {}
        self.brightness = brightness
        self.cover = self._source(self.main).cover_at(0)
        self.beats = beats or []
        self.pulse_scale = style.get("pulse_scale", 1.08)
        self.pulse_decay = style.get("pulse_decay_sec", 0.14)
        if calm:
            # 背景が拍のたびに弾むと、文字を追う目が休まらない。子ども向けの曲は
            # 拍が細かい（1秒に2つ前後）ので、弾みを弱めたうえで間引き、
            # 「ときどき息をする」程度にする。
            self.pulse_scale = 1.0 + (self.pulse_scale - 1.0) * 0.28
            self.pulse_decay *= 0.7
            self.beats = _thin_beats(self.beats, 0.75)
        self._solid = {}
        self.wa = False
        self.palette = DEFAULT_PALETTE
        # 単色の代わりに色で刷り直す絵（KineticRenderer が背景素材から入れる。空なら従来の単色）
        self.tint_pool = []

    def _source(self, path):
        path = str(path or self.main)
        src = self._sources.get(path)
        if src is None:
            if not Path(path).exists():
                path = self.main
                src = self._sources.get(path)
                if src is not None:
                    return src
            if Path(path).suffix.lower() in VIDEO_EXTS:
                src = _VideoSource(path, self.brightness + 0.05)
            else:
                src = _ImageSource(path, self.brightness)
            self._sources[path] = src
        return src

    def pulse(self, t):
        if not self.beats:
            return 1.0
        idx = bisect.bisect_right(self.beats, t) - 1
        if idx < 0:
            return 1.0
        dt = t - self.beats[idx]
        if dt > self.pulse_decay * 4:
            return 1.0
        return 1.0 + (self.pulse_scale - 1.0) * math.exp(-dt / self.pulse_decay)

    def image_at(self, t, cam, path=None):
        W, H = VIDEO_SIZE
        cover = self._source(path).cover_at(t)
        zoom, px, py, angle = cam
        zoom *= self.pulse(t)
        th = math.radians(angle)
        # 傾けても画面外（黒）が見えない最小の寄り
        zoom = max(zoom, math.cos(th) + (W / H) * abs(math.sin(th)) + 0.01, 1.0)
        CW, CH = cover.size
        room_x = max((CW - W / zoom) / 2, 0)
        room_y = max((CH - H / zoom) / 2, 0)
        cx = CW / 2 + px * room_x
        cy = CH / 2 + py * room_y
        cos_t, sin_t = math.cos(th), math.sin(th)
        a, b = cos_t / zoom, -sin_t / zoom
        d, e = sin_t / zoom, cos_t / zoom
        c = cx - a * W / 2 - b * H / 2
        f = cy - d * W / 2 - e * H / 2
        return cover.transform(VIDEO_SIZE, Image.AFFINE, (a, b, c, d, e, f), resample=Image.BILINEAR)

    def solid(self, color):
        im = self._solid.get(color)
        if im is None:
            im = kinetic_bg.apply_paper(Image.new("RGB", VIDEO_SIZE, _hex(color)), self.wa)
            self._solid[color] = im
        return im

    def tinted(self, color, t, cam, path):
        """背景の絵を、パレットの色の濃淡だけで刷り直す（単色のベタ塗りの代わり）。
        明るさの幅を色の 0.7〜1.1 倍に抑え、パレットで決めた文字色との対比を保つ。"""
        im = self.image_at(t, cam, path)
        base = np.array(_hex(color), dtype=np.float32)
        if base.mean() < 60:
            # 黒に近い色は掛け算では絵が消えるので、暗くした絵をそのまま重ねる（文字は白）
            tone = base[None, None, :] + np.asarray(im, dtype=np.float32) * 0.45
        else:
            lum = np.asarray(im.convert("L"), dtype=np.float32) / 255.0
            tone = base[None, None, :] * (0.7 + 0.4 * lum[:, :, None])
        out = Image.fromarray(np.clip(tone, 0, 255).astype(np.uint8))
        return kinetic_bg.apply_paper(out, self.wa)

    def frame(self, mode, t, cam, cut=None, image=None):
        """cut（その時点のカット設計）の bgfx / bg_image があれば背景に反映する。"""
        im = self._frame_base(mode, t, cam, cut, image)
        bgfx = (cut.get("bgfx") or "") if cut else ""
        if bgfx.startswith("deco:") and not image:
            # 増補の背景の絵（kinetic_deco。direction の行の項目 bgfx）。単色の行は行の色、絵の行は暗い地とみなして重ねる
            if mode == "image":
                bg_c, fg_c, ac_c = (16, 16, 20), (255, 255, 255), _hex(self.palette[cut["index"] % len(self.palette)][3])
            else:
                _bg, _tx, _st, _ac = self.palette[mode]
                bg_c, fg_c, ac_c = _hex(_bg), _hex(_tx), _hex(_ac)
            im = kinetic_deco.draw_bg(bgfx[5:], im, _shared_sprites().fonts, t, cut["start"], cut, fg_c, bg_c, ac_c)
        return im

    def _frame_base(self, mode, t, cam, cut=None, image=None):
        bgfx = cut.get("bgfx") if cut else None
        if mode == "image":
            im = self.image_at(t, cam, image or (cut.get("bg_image") if cut else None))
            if bgfx == "duotone":
                accent = self.palette[cut["index"] % len(self.palette)][0]
                im = kinetic_bg.apply_bgfx(im, bgfx, t, "#0C0C0F", accent, self.beat_amt(t), cut["index"])
            return im
        color = self.palette[mode][0]
        # 背景素材がある曲は、単色のベタ塗りをやめて絵を色で刷り直す（2026-09-25「ベタ塗りはチープ」）
        tint_src = None
        if self.tint_pool:
            tint_src = (cut.get("bg_image") if cut else None) or \
                self.tint_pool[(cut.get("shot", 0) if cut else 0) % len(self.tint_pool)]
        if bgfx and bgfx.startswith("pattern:"):
            base = self.tinted(color, t, cam, tint_src) if tint_src else Image.new("RGB", VIDEO_SIZE, _hex(color))
            im = kinetic_bg.apply_bgfx(base, bgfx, t, color,
                                       self.palette[mode][3], self.beat_amt(t), cut.get("shot", 0))
            return kinetic_bg.apply_paper(im, self.wa)
        if tint_src:
            return self.tinted(color, t, cam, tint_src)
        return self.solid(color).copy()

    def beat_amt(self, t):
        idx = bisect.bisect_right(self.beats, t) - 1
        if idx < 0:
            return 0.0
        return math.exp(-(t - self.beats[idx]) / 0.12)


def find_interludes(plan, duration=None):
    """歌詞のない区間（INTERLUDE_MIN秒以上）を [(開始, 終了, エフェクト名)] で返す。
    イントロ（最初の行まで）とアウトロ（最後の行の後）も含む。"""
    spans = []
    if plan and plan[0]["start"] > INTERLUDE_MIN:
        spans.append((0.0, plan[0]["start"]))
    for a, b in zip(plan, plan[1:]):
        if b["start"] - a["end"] > INTERLUDE_MIN:
            spans.append((a["end"], b["start"]))
    if plan and duration and duration - plan[-1]["end"] > INTERLUDE_MIN:
        spans.append((plan[-1]["end"], duration))
    return [(s, e, INTERLUDE_EFFECTS[k % len(INTERLUDE_EFFECTS)]) for k, (s, e) in enumerate(spans)]


def _hash01(n):
    x = math.sin(n * 12.9898) * 43758.5453
    return x - math.floor(x)


def apply_interlude_effect(frame, name, strength, t, beat_idx, beat_amt, palette, scanlines=True):
    """frame(PIL RGB) に間奏エフェクトをかける。strength 0..1、beat_amt はビート直後ほど1。
    scanlines=False は duotone の走査線（横縞）を付けない（テーマの経路で使う）。既定は今までどおり"""
    if strength <= 0.01:
        return frame
    if name == "kaleido_soft":
        return kinetic_bg.kaleidoscope(frame, t, strength)
    if name == "sparkle":
        return kinetic_bg.sparkle(frame, t, strength, beat_amt, palette)
    if name == "kaleido":
        frame = kinetic_bg.kaleidoscope(frame, t, strength)
        name = "rgb_split"
        strength *= 0.5
    arr = np.asarray(frame).astype(np.int16)
    H, W, _ = arr.shape
    out = arr
    if name in ("rgb_split", "glitch"):
        shift = int((12 + 30 * beat_amt) * strength)
        if shift:
            out = arr.copy()
            out[:, :, 0] = np.roll(arr[:, :, 0], shift, axis=1)
            out[:, :, 2] = np.roll(arr[:, :, 2], -shift, axis=1)
    if name == "glitch":
        out = out.copy() if out is arr else out
        amt = max(beat_amt, 0.35)
        for k in range(int(4 + 6 * strength)):
            r = _hash01(beat_idx * 31 + k)
            y0 = int(r * (H - 40))
            h = int(20 + _hash01(beat_idx * 17 + k) * 160)
            dx = int((_hash01(beat_idx * 7 + k) - 0.5) * 320 * strength * amt)
            out[y0:y0 + h] = np.roll(out[y0:y0 + h], dx, axis=1)
    if name == "duotone":
        lum = (arr[:, :, 0] * 0.299 + arr[:, :, 1] * 0.587 + arr[:, :, 2] * 0.114) / 255.0
        lum = np.clip(lum * (1.25 + 0.25 * beat_amt), 0, 1)[:, :, None]
        dark = np.array(_hex(palette[0]), dtype=np.float32)
        light = np.array(_hex(palette[1]), dtype=np.float32)
        tone = dark + (light - dark) * lum
        out = (arr * (1 - strength) + tone * strength).astype(np.int16)
    if name == "scan" or (name == "duotone" and scanlines):
        out = out.copy() if out is arr else out
        offset = int(t * 60) % 6
        out[offset::6] = (out[offset::6] * (1 - 0.5 * strength)).astype(np.int16)
        out[offset + 1::6] = (out[offset + 1::6] * (1 - 0.3 * strength)).astype(np.int16)
    if name == "scan":
        # VHS風: 暗い帯がゆっくり流れ、帯の中は横にずれる
        band_y = int((t * 260) % (H + 300)) - 300
        y0, y1 = max(band_y, 0), min(band_y + 300, H)
        if y1 > y0:
            out[y0:y1] = (np.roll(out[y0:y1], int(18 * strength), axis=1) * (1 - 0.35 * strength)).astype(np.int16)
        g_shift = int((4 + 14 * beat_amt) * strength)
        if g_shift:
            out[:, :, 1] = np.roll(out[:, :, 1], g_shift, axis=0)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8))


def _smooth(u):
    u = min(max(u, 0.0), 1.0)
    return u * u * (3 - 2 * u)


def camera_move(name, u, since_land, index):
    """背景カメラ: (寄り, 横位置-1..1, 縦位置-1..1, 傾き度)"""
    if kinetic_deco.is_deco("cam", name):
        return (1.05, 0.0, 0.0, 0.0)      # 増補のカメラは画面全体を動かす（_foreground の最後）。背景の絵の窓は still と同じ
    s = _smooth(u)
    side = 1 if index % 2 else -1
    if name == "push_in":
        return (_lerp(1.05, 1.3, s), 0.0, 0.0, 0.0)
    if name == "pull_out":
        return (_lerp(1.3, 1.05, s), 0.0, 0.0, 0.0)
    if name == "pan_l":
        return (1.12, _lerp(0.85, -0.85, s), 0.0, 0.0)
    if name == "pan_r":
        return (1.12, _lerp(-0.85, 0.85, s), 0.0, 0.0)
    if name == "tilt_up":
        return (1.22, 0.3 * side, _lerp(0.8, -0.8, s), 0.0)
    if name == "tilt_down":
        return (1.22, -0.3 * side, _lerp(-0.8, 0.8, s), 0.0)
    if name == "dutch":
        return (1.15, _lerp(0.4, -0.4, s) * side, 0.0, _lerp(-2.5, 2.5, s) * side)
    if name == "still":
        return (1.05, 0.0, 0.0, 0.0)
    if name == "punch":
        base = _lerp(1.18, 1.26, s)
        if since_land >= 0:
            base += 0.25 * math.exp(-since_land / 0.12)
        return (base, 0.55 * side, 0.0, 1.5 * side)
    # drift
    return (_lerp(1.05, 1.12, s), _lerp(-0.3, 0.3, s) * side, 0.0, 0.0)


# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------

def _on_canvas(im, size, x, y):
    """画像 im を、size の透明な RGBA 画面の (x, y) に置いた画（画面の外へはみ出す分は切る）"""
    c = Image.new("RGBA", size, (0, 0, 0, 0))
    c.paste(im, (x, y))
    return c


def trans_blocker(plan, j, interludes, interlude_spans=(), prev_item=None, cur_item=None):
    """行 j（plan の位置）の頭の境目につなぎを掛けられない理由（文）。掛けられるなら None。**掛ける条件はここ1か所**
    （描画器の検査・自動の割り当て kinetic_auto・測る道具が、この関数を呼ぶ）。条件は全部満たすこと：
    前の行があり／前の行の終わりと今の開始の差が TRANS_GAP_SEC 未満／間奏の中ではなく／今の行が TRANS_MIN_CUT_SEC より長く／
    前の行を direction で exit 名指ししていない（名指しした退場を黙って消さない）／着地の白（flash）と同じ境目ではない／
    入りがつなぎで置き換えられるもの（trans_entrance_reason）／同じ行の続きを繋ぐ既存の送り（page・stack・align_to_prev・keep_rows）の境目ではない（J7）。
    interludes＝find_interludes の戻り [(開始, 終了, 効果)]、interlude_spans＝テーマ付きの曲の direction の間奏（[{"t0","t1"}]。無ければ空）、
    prev_item・cur_item＝direction の行の項目（無ければ None＝名指しなし）"""
    prev_item, cur_item = prev_item or {}, cur_item or {}
    c = plan[j]
    if j == 0:
        return "前の行が無いので、掛けられません"
    prev = plan[j - 1]
    gap = abs(prev["end"] - c["start"])
    if gap >= TRANS_GAP_SEC:
        return f"前の行{prev['index']}の終わり {prev['end']:.2f} 秒と、この行の開始 {c['start']:.2f} 秒の差が {gap:.3f} 秒です（{TRANS_GAP_SEC} 秒未満の境目だけに掛けられます）"
    t = c["start"]
    if any(sp["t0"] - 1e-6 <= t <= sp["t1"] + 1e-6 for sp in interlude_spans) or any(a - 1e-6 <= t <= b + 1e-6 for a, b, _n in interludes):
        return f"境目（{t:.2f} 秒）が間奏・アウトロの区間の中です"
    dur = c["end"] - c["start"]
    if not dur > TRANS_MIN_CUT_SEC:
        return f"この行の長さが {dur:.2f} 秒です（{TRANS_MIN_CUT_SEC} 秒より長い行だけに掛けられます）"
    named = prev_item.get("exit")
    if named is not None:
        return (f"前の行{prev['index']}が exit（{named}）を名指ししています。つなぎは前の行の退場と今の行の入りを置き換えるので、"
                f"監督が書いた退場を黙って消さず止めました（どちらかを外してください）")
    if c.get("flash"):
        return "着地の白（flash）と同じ境目には置きません（明るさの変化が二重になる）"
    why_entrance = kinetic_parts.trans_entrance_reason(c.get("entrance"))
    if why_entrance:
        return f"この行の入りが {c['entrance']} です。{why_entrance}"
    why_send = same_line_send(prev, c, cur_item)
    if why_send:
        return why_send
    return None


def same_line_send(prev, cur, cur_item=None):
    """prev→cur の境目が「同じ行の続き」を既存の送りで繋ぐ境目なら、その理由（文）。違えば None（J7：つなぎは別の行の境目に置く）。
    既存の送り＝page（前の行を右へ送る。cur が page の group の行）／stack（前の列を残す。prev と cur が同じ group）／align_to_prev（cur が前の行の先頭字に x をそろえる）／
    keep_rows（direction の行の項目。cur が縦組みの列を歌詞の段のまま使う）。どれも「前の行をいまのフレームに出す」仕掛けなので、つなぎの A と二重になる。
    送りは direction でだけ付く（自動の曲には無い）。止めるのは組み合わせだけで、部品は落とさない"""
    cur_item = cur_item or {}
    if cur.get("page_group") is not None:
        return (f"この行は page（送り）の群{cur['page_group']}に入っています。同じ行の続きは送りで繋ぎ、つなぎは別の行の境目に置きます"
                f"（送りもつなぎも前の行をいまのフレームに出すので二重になる）")
    if cur.get("stack_group") is not None and cur.get("stack_group") == prev.get("stack_group"):
        return (f"この境目は stack（残した列）の群{cur['stack_group']}の中です。同じ行の続きは残した列で繋ぎ、つなぎは別の行の境目に置きます")
    if cur.get("align_to_prev") or cur_item.get("align_to_prev"):
        return "この行は align_to_prev（前の行の先頭字に x をそろえる）です。同じ行の続きは送りで繋ぎ、つなぎは別の行の境目に置きます"
    if cur_item.get("keep_rows"):
        return "この行は keep_rows（縦組みの列を歌詞の段のまま使う）です。同じ行の続きは送りで繋ぎ、つなぎは別の行の境目に置きます"
    return None


class KineticRenderer:
    def _extend_last_cut(self, plan, duration):
        """hidden の行がある曲で、字幕に出す最後のカットの表示の終わりを、描画器に渡された曲の長さまで延ばす（U14）。
        延ばす条件は全部：印 until_song_end が数値／duration が渡されている／end ≥ 印 − 0.003／duration > end（hidden の行があることは呼び出し側で確認済み）。
        新しい dict を作り、self.plan_all と（返す）字幕に出す行の両方で同じものに差し替える。渡されたリストと dict は書き換えない。
        印が数値でない（古い形 true）・end が手で縮められている場合は、延ばさず注記を残す。プランの JSON の end は変えない"""
        if not plan or duration is None:
            return plan
        last = plan[-1]
        mark = last.get("until_song_end")
        if mark is None:
            return plan
        note = None
        if isinstance(mark, bool) or not isinstance(mark, (int, float)):
            note = "印 until_song_end が古い形（数値でない）なので、最後の行の表示の終わりを延ばしません。--replan で作り直してください"
        elif last["end"] < mark - 0.003:
            note = "印の付いた行の end が手で縮められているので、表示の終わりを延ばしません（退場は保存済みの値のまま）"
        elif not float(duration) > last["end"]:
            return plan
        if note is not None:
            if self.themed:
                self.look_notes.append(note)
            else:
                print(f"      [WARN] {note}")
            return plan
        new = dict(last, end=round(float(duration), 3))
        self.plan_all = [new if c is last else c for c in self.plan_all]
        self.song_end_extended = (last["index"], last["end"], new["end"])
        if self.themed:
            self.look_notes.append(f"最後の行（行{last['index']}）の表示の終わりを {last['end']} から {new['end']} へ延ばした（曲の長さまで）")
        return plan[:-1] + [new]

    def __init__(self, image_path, plan, beats, style, duration=None, backgrounds=None, look=None, scan_range=None):
        """look: prepare_plan が返す runtime。テーマ（名前付きの配色・書体の役）を使う曲だけ渡す。
        渡さない（または theme が None）なら、従来の経路（添字のパレット・背景画像）のまま。
        scan_range: 点の層の全フレームの走査（_scan_points）をかける秒の範囲 (from, to)。None ＝ 全区間（従来。全編の書き出し・direction の登録）。
        描くフレームだけ走査すればよい経路（部分書き出し・GUI のプレビュー）が渡す。to < from なら走査しない（T35 R0-12）"""
        self._scan_range = scan_range
        self._style = style
        # 字幕に出さない行（hidden。U13）：カットはプラン（plan_all）に残し、描画器は字幕に出す行だけで組む。
        # 行番号で引く所（区間の解決・stack・カウンターの出現）は plan_all、行番号→字幕に出す行の位置は pos_of_line（この2つだけで引く）。
        # 以後この関数の中の plan は字幕に出す行だけ。hidden が無い曲は plan_all is plan で、通る分岐が無い
        self.plan_all = plan
        self.song_end_extended = None       # 最後の行を曲の長さまで延ばしたら (行番号, 元の end, 新しい end)（U14）
        self.look_notes = []
        for c_ in plan:
            if c_.get("exit_fell"):
                f_ = c_["exit_fell"]
                self.look_notes.append(f"行{c_['index']}：direction の退場 {f_['from']}（{f_['len']:.2f}秒）が、歌い終わりから表示の終わりまでの余韻 {f_['tail']:.2f}秒に収まらず fade に落ちました（止めずに記録。"
                                       f"残すには表示の終わりを延ばすか、退場を短くする）")
        self.theme = (look or {}).get("theme")
        self.themed = self.theme is not None
        self._scene_fonts = {}           # scene の行の書体（行の位置 → 書体）
        self._deco_bg_on = False         # 増補の背景の絵（bgfx: deco:）を持つ行がある（テーマ付きの曲）
        self._deco_fx_spans = False      # 増補の画面効果（interludes の kind）を持つ区間がある（テーマ付きの曲）
        if any(c.get("hidden") for c in plan):
            plan = [c for c in plan if not c.get("hidden")]
            plan = self._extend_last_cut(plan, duration)   # 差し替えは starts・shot_span・find_interludes・_Cut の生成より前
        self.plan = plan
        self._has_deco_cam = any(kinetic_deco.is_deco("cam", c.get("camera")) for c in plan)     # 増補のカメラを持つ行がある（検査の箱に姿勢を入れる。S2-K1）
        self.pos_of_line = {c["index"]: j for j, c in enumerate(plan)}
        if self.themed and not all(c.get("font_role") for c in plan):
            raise RuntimeError("テーマを使うのに、役（font_role）の無いカットがあります。kinetic_plan.json を作り直してください（--replan）")
        self._theme_solid = {}
        self.starts = [c["start"] for c in plan]
        # ショットごとの開始・終了（次のショットの開始まで動き続ける）
        self.shot_span = {}
        for j, c in enumerate(plan):
            sh = c.get("shot", j)
            lo, _hi = self.shot_span.get(sh, (c["start"], c["end"]))
            self.shot_span[sh] = (lo, c["end"])
        shots = sorted(self.shot_span)
        for a, b in zip(shots, shots[1:]):
            self.shot_span[a] = (self.shot_span[a][0], self.shot_span[b][0])
        if shots:
            lo, hi = self.shot_span[shots[-1]]
            self.shot_span[shots[-1]] = (lo, hi + 4.0)
        kids = any(c.get("profile_kids") for c in plan)
        self.bg = _Background(image_path, beats, style,
                              brightness=0.92 if kids else 0.55, calm=kids)
        self.bg.wa = any(c.get("profile_wa") for c in plan)
        self.kids = any(c.get("profile_kids") for c in plan)
        self.palette = palette_for(plan)
        self.bg.palette = self.palette
        self.sprites = _shared_sprites()
        self.duration = duration
        self._look_duration = (look or {}).get("duration")
        self.interludes = find_interludes(plan, duration)
        self.interlude_starts = [s for s, _e, _n in self.interludes]
        self.interlude_images = kinetic_bg.interlude_images(backgrounds, len(self.interludes))
        # 間奏で小節ごとに替える絵。間奏用を先頭に、静かな場面用（囁き・Bridge）以外の全素材
        items = [i for i in (backgrounds or []) if Path(i["file"]).suffix.lower() not in VIDEO_EXTS]
        order = {"interlude": 0, "hook": 1, "growl": 2, "verse": 3, "any": 4}
        self.bar_pool = [i["file"] for i in sorted(items, key=lambda i: order.get(i.get("use"), 9))
                         if i.get("use") in order]
        if not self.kids:
            self.bg.tint_pool = [i["file"] for i in items if i.get("use") in ("verse", "hook", "any", "interlude")]
        bpm = next((c.get("bpm") for c in plan if c.get("bpm")), None) or 120.0
        bar = 4 * 60.0 / float(bpm)
        while bar < INTERLUDE_BAR_MIN_SEC:
            bar *= 2
        self.bar_sec = bar
        self.cuts = []
        if self.themed:
            self._setup_theme(look, plan, self.plan_all)
        for c in plan:
            if self.themed:
                pal = self.theme["palettes"][c["bg"]]
                bg = pal["bg"]
                text = pal["text"]
                colors = (text, pal.get("stroke", bg), pal.get("accent", text))
                cut_obj = _Cut(c, self.sprites, colors, bg, beats, look=self._look_context(c))
                self.look_notes.extend(cut_obj.look_notes)
                self.cuts.append(cut_obj)
                continue
            colors, palette_bg = plain_cut_colors(c, self.palette, self.kids, style)
            self.cuts.append(_Cut(c, self.sprites, colors, palette_bg, beats))
        if self.themed:
            self._apply_align_to_prev()
        self._trans_prepare()       # 場面のつなぎ（direction で名指しした行だけ。無い曲は何もしない）
        self.decor = _shared_decor()
        self.impact_zoom = {}
        self.impact_cap = {}
        self.impact_notes = []
        self._resolve_impact_zoom()
        self.entry_log = {}
        if getattr(self, "_strict", False):
            self._check_entry_margins()
        self._compute_shown()
        self._trans_windows()
        self._note_align_vanished()
        if getattr(self, "_strict", False):
            self._check_no_blank_frames()
        self._stack_prev = {}       # 行 j（0 始まり）を描くとき、一緒に薄く残す前の列 [(行, 不透明度)]。stack の無い曲は空
        self._page_of = {}          # page（送り。U1）：行 j（0 始まり）→ その行の group。page の無い曲は空（何も通らない）
        self._page_list = {}        # 行 j → 一緒に描く送られた行 [(行 p, 何行前か r)]
        self.enter_overlap_events = []      # S2-X5：入りの間の写しとの重なり（enter_overlap の行だけ）。[{line, word, frames_below_4_5, frames_overlapping, min_ratio, first_t, last_t}]
        self._up_of = {}            # page.axis: "up"：行 j（0 始まり）→ 送った行の写し [{p, cut, until, ...}]。axis: "x" の曲は空
        self._page_w = []
        self._page_fx = False       # focus・trace を書いた group がある（T39）
        self._backs = []            # 裏写り（page.back。T39 回3）。無い曲は空
        self._back_cache = {}       # 裏写りの層・歌っている行のまわりの弱め（切れ目ごとに 1 回。行の形の画像の掃除では捨てない）
        self._fx_cache = {}         # 行の形の画像・ぼけの段・跡の場・染み込みの段（行が描かれなくなったら捨てる。_fx_evict）
        self._soak_sung = {}        # 歌っている行の染み込み（T39 回2）：行 j（0 始まり）→ 指定
        self._pulls = {}            # 引き戻し（T40 S3）：送られた行 p（0 始まり）→ {t0, px, sec}
        if self.themed:
            self._check_carry()
            self._setup_stack()
            self._setup_page()
            self._setup_soak()
            self._check_head_settle()
            self._check_head_read()
            self._check_safe_area()
            self._check_up_overlap()
            self._check_rule_in()
            if self._light_bands is not None:
                from look import LookError as _LE_lb

                self._light_bands.bind(self, _LE_lb)       # 芯の通る間に字が無いこと・地の替わるコマ（止める）
            if getattr(self, "_strict", False):
                self._check_no_blank_frames(ink=True)       # S2-E3：窓・切り・mask で隠れた分（写し・送った行・stack ができた後）
        self.counter = None
        self.counter_skipped = 0
        self._cut_rects = {}
        if self.themed:
            self._setup_counter(look, beats)
            self._check_stage3_late()
        self.halftone = []          # 網点（direction の halftone）。無い曲は空のまま
        if self.themed and self._dir.get("halftone"):
            shown_all = [self._shown_end(c) for c in self.plan_all]
            dur_ = self.duration or look.get("duration")
            from look import LookError as LookError_
            for k, it in enumerate(self._dir["halftone"]):
                t0_, t1_ = resolve_span(self.plan_all, it["span"], dur_, where=f"halftone[{k}]", shown=shown_all)
                if t1_ <= t0_ + 2 * float(it.get("fade", 1.0)):
                    raise LookError_(f"direction: halftone[{k}] の区間が短すぎます（{t0_:.2f}〜{t1_:.2f}秒。出入り {it.get('fade', 1.0)} 秒×2 より長く）")
                self.halftone.append({"t0": t0_, "t1": t1_, "fade": float(it.get("fade", 1.0)), "layers": it["layers"], "heat": it.get("heat")})
        self.points = []            # 点の層（direction の points）。無い曲は空のまま（描画・検査・レポートに何も足さない）
        self.points_max = 0
        self._points_scan = None
        self._point_rects_cache = None
        if self.themed and self._dir.get("points"):
            self._setup_points(look, beats)
            self._check_points()
        self._resolve_auto_trans()
        for note in self.look_notes + self.impact_notes:
            print(f"      [書体] {note}")

    def _apply_align_to_prev(self):
        """direction の align_to_prev：この行の先頭字の中心 x を、1つ前の行の先頭字の中心 x にそろえる（行全体の平行移動だけ。
        大きさ・字間・y は変えない）。アンカーの x を動かすので、描画・外接・点の層の空け・安全域の検査は同じアンカーを読んで一緒に動く。
        カットを組んだ直後に当てる（後続の検査・点の層は動いた後の位置で働く）。条件は解決後の構図に対して確かめ、外れたら止める：
        この行と前の行がどちらも横組み・1段・center・入りが scatter でなく・同じ大きさ。書体だけが違うときは止めず注記する。
        そろうのは静止位置だけ。入りの動き・slam の寄りの瞬間・前の行が動く場合（carry・踏み込みの沈みなど）は対象外。
        傾いた行（stamp 等で base_angle が 0 でない）は、この行・前の行とも止める。y・字間・書体が違うときは止めず注記を出す。
        前の行がこの行の開始より前に消えるときは、注記を出す（_compute_shown の後で足す）。"""
        from look import LookError

        for j, (c, o) in enumerate(zip(self.plan, self.cuts)):
            if not c.get("align_to_prev"):
                continue
            n = c["index"]
            if j == 0:
                raise LookError(f"direction: 行{n} の align_to_prev は、前の行が無いので使えません")
            pc, po = self.plan[j - 1], self.cuts[j - 1]
            for tag, cc, oo in (("この行", c, o), ("前の行", pc, po)):
                why = None
                if cc.get("layout") != "center":
                    why = f"構図が {cc.get('layout')} です（center の行だけ）"
                elif cc.get("vertical_typeset") or len(cc["rows"]) != 1 or oo.n_rows != 1:
                    why = "1段の横組みではありません"
                elif cc.get("entrance") == "scatter":
                    why = "入りが scatter です"
                elif abs(oo.base_angle) > 1e-9:
                    why = f"行が傾いています（base_angle {oo.base_angle}°。入りが stamp 等）"
                elif not oo.glyphs:
                    why = "字がありません"
                if why:
                    raise LookError(f"direction: 行{n} の align_to_prev は使えません（{tag}は{why}）")
            if abs(o.size - po.size) > 1e-6:
                raise LookError(f"direction: 行{n} の align_to_prev は使えません（字の大きさが前の行と違います：{o.size} と {po.size}。平行移動だけでは重ならない）")
            dx = (po.anchor[0] + po.glyphs[0]["cx"]) - (o.anchor[0] + o.glyphs[0]["cx"])
            o.anchor = (o.anchor[0] + dx, o.anchor[1])
            o.align_dx = dx
            note = f"行{n}：前の行の先頭字にそろえて x {dx:+.1f}px"
            if c.get("font_role") != pc.get("font_role"):
                note += "（書体が違うので先頭字以外は一致しない）"
            # 先頭字以外の静止位置・y の比較（字間・書体・text_y の違いを拾う。止めない）
            pairs = list(zip(po.glyphs, o.glyphs))[1:]
            mx = max((abs(o.glyph_center(g, 1, 0, 0)[0] - po.glyph_center(pg, 1, 0, 0)[0]) for pg, g in pairs), default=0.0)
            my = max((abs(o.glyph_center(g, 1, 0, 0)[1] - po.glyph_center(pg, 1, 0, 0)[1]) for pg, g in zip(po.glyphs, o.glyphs)), default=0.0)
            if mx > 0.5 and "先頭字以外は一致しない" not in note:
                note += f"（先頭字以外は一致しない：x 最大 {mx:.1f}px。字間・書体の違い）"
            if my > 0.5:
                note += f"（y は {my:.1f}px 違う。y はそろえない）"
            self.look_notes.append(note)

    @staticmethod
    def _align_hint(o):
        """止まる文に足す：その行が align_to_prev で x を動かした行なら原因として示す（L-3）"""
        dx = getattr(o, "align_dx", None)
        return "" if dx is None else f"（この行は align_to_prev で x を {dx:+.1f}px 動かした行です。そろえが原因の可能性があります）"

    def _note_align_vanished(self):
        """_compute_shown の後：align_to_prev の行で、前の行がこの行の開始までに消えているなら注記（止めない）"""
        for j, c in enumerate(self.plan):
            if j and c.get("align_to_prev") and self.shown_until[j - 1] < c["start"] - 1e-6:
                self.look_notes.append(f"行{c['index']}：前の行はこの行の開始までに消えています（そろえは入れ替わりでは見えない。前の行の表示を開始まで残すには前の行の tail 等）")

    def _enter_len(self, j):
        """行 j の W6 の入りの長さ（秒。_enter_last_frame と同じ mot.lens の値）。W6 の入りが無い行は None（入りの間だけ動くカメラの意匠が止める）"""
        mot = getattr(self.cuts[j], "mot", None)
        if mot is None or not mot.names[0]:
            return None
        c = self.plan[j]
        li = mot.lens(c["end"] - c["start"])[0]
        return li if li > 0 else None

    def _enter_last_frame(self, j):
        """行 j（0 始まり）の W6 の入りの結果がまだ当たっている最後の 30fps のコマの番号（W6 の入りが無い行は None）。
        Runtime.outs が「p = tl / 入りの長さ < 1」のときだけ入りを結果に入れるので、そのコマの時刻を Runtime.outs そのものに問い合わせて決める（長さの計算を写さない）。
        次のコマからは入りの結果が外れる。C1（_check_head_settle）と安全域の入りの間／読む間の境目（_check_safe_area）が、この関数だけを読む。
        このコマは「読む間」に入れる（入りの間＝このコマの前まで）"""
        o = self.cuts[j]
        mot = o.mot
        if mot is None or not mot.names[0]:
            return None
        c = self.plan[j]
        dur = c["end"] - c["start"]
        li = mot.lens(dur)[0]
        if li <= 0:
            return None
        has_enter = lambda k_: any(ph == "enter" for ph, _n, _o in mot.outs(k_ / FPS - c["start"], dur))
        k = int(math.ceil((c["start"] + li) * FPS - 1e-9)) - 1
        while k > 0 and not has_enter(k):
            k -= 1
        while has_enter(k + 1):
            k += 1
        return k if has_enter(k) else None

    def _screen_matrix(self, t, active, fill=None):
        """画面全体のカメラの 3×3 行列（出力の座標 → 元の座標。frame_at が transform に渡すものと同じ）と、増補のカメラの姿勢 pose（無ければ None）。
        旧来のカメラ（camera_at の寄り・揺れ。寄りが 1.0005 以下で揺れが無ければ恒等）と、増補のカメラ（_deco_pose）を1つにまとめる。
        描く側（frame_at）と検査（_screen_map・_screen_point・_check_safe_area・_entry_rect）の式はここ1つ。fill は姿勢の背景色（検査は色を使わない）"""
        W, H = VIDEO_SIZE
        _bg, g_zoom, sx, sy = self.camera_at(t)
        Z = np.eye(3)
        if g_zoom > 1.0005 or sx or sy:
            z = self._screen_zoom(g_zoom, sx, sy)
            a = 1 / z
            Z = np.array([[a, 0, W / 2 - a * W / 2 - sx / z], [0, a, H / 2 - a * H / 2 - sy / z], [0, 0, 1.0]])
        pose = self._deco_pose(t, active, fill=fill) if (self._has_deco_cam or fill is None) else None
        if pose is None:
            return Z, None
        return Z @ kinetic_deco.pose_inverse(pose), pose

    def _screen_map(self, t, pts):
        """検査用：画面の点（カメラの前）の並びを、画面全体のカメラ（_screen_matrix の逆行列）で写した点の並び"""
        M, _pose = self._screen_matrix(t, self._active(t), fill=(0, 0, 0))     # 検査は色を使わない（背景色の計算は __init__ の途中で呼べない）
        Mi = np.linalg.inv(M)
        return [(Mi[0, 0] * x + Mi[0, 1] * y + Mi[0, 2], Mi[1, 0] * x + Mi[1, 1] * y + Mi[1, 2]) for x, y in pts]

    def _screen_box(self, t, box):
        """検査用：画面の箱（x0,y0,x1,y1。カメラの前）を、画面全体のカメラで写した外接"""
        p = self._screen_map(t, [(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])])
        return (min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p))

    def _head_ink(self, o, g):
        """字の画像の中の、ベースラインの高さでのインクの左端：(列, その行の中心の、画像の中心からの縦の距離)。列は α が 50% 以上の最初の列（画素の左の境界）。
        ベースラインの1行上で見て、無ければ上へ字の大きさの 0.1 以内で最初にインクのある行。それも無ければ（引用符のようにベースラインの近くに無い字）画像全体の最初のインク列で、行は画像の中心（要確認：監督へ）"""
        cache = self.__dict__.setdefault("_head_ink_cache", {})
        key = id(g)
        if key in cache:
            return cache[key]
        a = np.asarray(g["img"].getchannel("A"))
        h, w = a.shape
        yb = min(max(int(round(h / 2 + g["foot_dy"])) - 1, 0), h - 1)
        em = float(g.get("gsize") or o.size)
        res = None
        for y in range(yb, max(yb - int(round(em * 0.1)), 0) - 1, -1):
            cols = np.nonzero(a[y] >= 128)[0]
            if len(cols):
                res = (int(cols[0]), y + 0.5 - h / 2)
                break
        if res is None:
            cols = np.nonzero((a >= 128).any(axis=0))[0]
            res = (int(cols[0]) if len(cols) else 0, 0.0)
        cache[key] = res
        return res

    def _head_screen(self, j, g, loc, t):
        """検査用：行 j の字 g の画像の中の点 loc（画像の中心からの (x, y)・画像の px・y は下向き）が、時刻 t に画面のどこへ描かれるか（旧来のカメラと増補のカメラの前）。
        描く側と同じ関数 kinetic_motion_rt.glyph_parts で字の画像を作り（保持は入れない＝hold=False・保持の outs も外す。窓・小片・差し替えもその中で当たる）、
        描いた画像の整数の貼る位置と大きさを支点に点を移す（kinetic_motion_rt.part_point。丸め・縮めた後の大きさの比・斜め・回転は motion_image と同じ関数）。式の写しは持たない。
        描かれない（不透明度 0.02 以下・点を含む小片が無い・窓で切られる・点の画素が描かれていない・字が差し替わっている）ときは文字列で理由を返す"""
        c, o = self.plan[j], self.cuts[j]
        dur = c["end"] - c["start"]
        tl = self._cut_time(j, t) - c["start"]
        outs = [x for x in o.mot.outs(tl, dur) if x[0] != "hold"]
        parts, why = kinetic_motion_rt.glyph_parts(o, o._shared, g, o._glyph_index(g), outs, tl, dur, hold=False)
        if why:
            return why
        if any(pt.sub for pt in parts):
            return "字が別の字に差し替わっています"
        w, h = g["img"].size
        lx, ly = float(loc[0]), float(loc[1])
        col, row = lx + w / 2, ly + h / 2
        part = None
        for pt in parts:
            if pt.rect is None or (pt.rect[0] <= col < pt.rect[1] and pt.rect[2] <= row < pt.rect[3]):
                part = pt
                break
        if part is None:
            return "点を含む小片が描かれていません"
        # 点のすぐそばのインクの画素（元の画像で、点の列・点の行〔点が行の境目なら、その上の行〕から右へ2つまで、無ければ同じ列で最も近い行）が、描いた画像で描かれているか
        # （窓 clipx・clipy・ct・cr・多角形の窓の外は描かれない）。点がインクの上に無い字（ベースラインの近くにインクの無い字）でも誤って「隠れている」にしない
        a = np.asarray(g["img"].getchannel("A"))
        r0, c0 = min(max(int(math.floor(row - 1e-9)), 0), h - 1), min(max(int(round(col)), 0), w - 1)
        cand = [(r0, min(c0 + d, w - 1)) for d in range(3)] + [(min(max(r0 + s_ * d, 0), h - 1), c0) for d in range(1, h) for s_ in (1, -1)]
        hit = next(((rr, cc) for rr, cc in cand if a[rr, cc] >= 128), None)
        if hit is not None and not kinetic_motion_rt.part_point(part, hit[1] + 0.5 - w / 2, hit[0] + 0.5 - h / 2)[2]:
            return "点が窓・切りで隠れて描かれていません"
        X, Y, _drawn = kinetic_motion_rt.part_point(part, lx, ly)
        return (X, Y)

    def _screen_point(self, t, p):
        """画面の点（カメラの前）に、画面全体のカメラ（_screen_matrix。旧来のカメラと増補のカメラ）を当てる"""
        return self._screen_map(t, [p])[0]

    def _check_head_settle(self):
        """検査（止める）C1：text_left・text_top を持ち W6 の入りを持つ行で、入りの最後のコマ（_enter_last_frame）に、各段の頭の字（読む順で最初の空白でない字）の
        「ベースラインの高さのインクの左端 x」と、1段目の頭の字のベースライン y が、次のコマ（入りの結果が外れた姿。保持は入れない）から HEAD_SETTLE_PX を越えて離れていないこと。
        次のコマへ跳ばない＝行の頭が入りの終わりで戻っている。カメラの姿勢も各コマの時刻で含める（安全域の検査と同じ道）。結果は self.head_settle_log[行] = (入りの名前, 最後のコマの時刻, 最大の x のずれ, y のずれ)"""
        from look import LookError

        self.head_settle_log = {}
        if not self._strict:
            return
        for j, (c, o) in enumerate(zip(self.plan, self.cuts)):
            if (c.get("text_left") is None and c.get("text_top") is None) or not o.glyphs or c.get("scene"):
                continue
            k = self._enter_last_frame(j)
            if k is None:
                continue
            name = o.mot.names[0]
            t0, t1 = k / FPS, (k + 1) / FPS
            geo = o.mot.geo()
            wx = wy = 0.0
            for r, line in enumerate(geo.lines):
                gi = geo.head_of(line)
                if gi is None:
                    continue
                g = o.glyphs[gi]
                if g.get("foot_dy") is None:
                    raise LookError(f"行{c['index']}：W6 の入り {name} の頭の戻りを測れません（字にベースラインの情報がありません。横組みの通常の組版の行だけで使えます）")
                col, ry = self._head_ink(o, g)
                w, h = g["img"].size
                locs = [("x", (col - w / 2, ry))] + ([("y", (col - w / 2, g["foot_dy"]))] if r == 0 else [])
                for kind, loc in locs:
                    a = self._head_screen(j, g, loc, t0)
                    b = self._head_screen(j, g, loc, t1)
                    for tag, v in (("入りの最後のコマ", a), ("次のコマ", b)):
                        if isinstance(v, str):
                            raise LookError(f"行{c['index']}・段{r + 1}：W6 の入り {name} の頭の戻りを測れません（{tag}で{v}）。"
                                            f"頭の字が入りの最後のコマで描かれていない入りは、行の頭の固定と一緒に書けません")
                    pa, pb = self._screen_point(t0, a), self._screen_point(t1, b)
                    d = float(pa[0] - pb[0] if kind == "x" else pa[1] - pb[1])
                    if kind == "x":
                        wx = max(wx, abs(d))
                    else:
                        wy = max(wy, abs(d))
                    if abs(d) > HEAD_SETTLE_PX + 1e-6:
                        raise LookError(f"行{c['index']}・段{r + 1}：W6 の入り {name} は、入りの最後のコマ（{t0:.3f}秒）で行の頭が戻っていません"
                                        f"（{'ベースラインの高さのインクの左端 x' if kind == 'x' else '1段目のベースライン y'} が、次のコマから {d:+.1f}px。許すのは ±{HEAD_SETTLE_PX:g}px）。"
                                        f"行の頭の固定は読む間（入りの最後のコマから）だけに掛けます。入りを選び直すか、入りの値（行き過ぎ）を小さくした意匠にしてください")
            self.head_settle_log[c["index"]] = (name, t0, wx, wy)
        if self.head_settle_log:
            self.look_notes.append("入りの最後のコマの頭のずれ（C1。x＝各段の頭のインク左端〈ベースラインの高さ〉・y＝1段目のベースライン、最大）："
                                   + "、".join(f"行{n} {nm} x {dx_:.2f}px y {dy_:.2f}px" for n, (nm, _t, dx_, dy_) in sorted(self.head_settle_log.items())))

    def _check_head_read(self):
        """検査（止める）S2-K3：C1 と同じ範囲の行（text_left・text_top を持ち W6 の入りを持つ）で、読む間（入りの最後のコマ〜退場の始まり。退場が無ければ表示の終わり）の全コマに、
        カメラ込みの行の頭（C1 と同じ点：各段の頭の字のベースラインの高さのインクの左端 x、1段目のベースライン y）が、同じコマのカメラ無しの位置から HEAD_SETTLE_PX を越えて離れていないこと。
        頭の字が描かれていないコマは測れないので飛ばす。字の無い区間（後奏など）は行が描かれないので対象外。結果は self.head_read_log[行] = (入りの名前, 最大の x のずれ, 最大の y のずれ)"""
        from look import LookError

        self.head_read_log = {}
        if not self._strict:
            return
        for j, (c, o) in enumerate(zip(self.plan, self.cuts)):
            if (c.get("text_left") is None and c.get("text_top") is None) or not o.glyphs or c.get("scene"):
                continue
            k_in = self._enter_last_frame(j)
            if k_in is None:
                continue
            name = o.mot.names[0]
            dur = c["end"] - c["start"]
            geo = o.mot.geo()
            pts = []
            for r, line in enumerate(geo.lines):
                gi = geo.head_of(line)
                if gi is None:
                    continue
                g = o.glyphs[gi]
                if g.get("foot_dy") is None:
                    continue          # C1（_check_head_settle）が先に止めている
                col, ry = self._head_ink(o, g)
                w, h = g["img"].size
                pts.append((r, g, [("x", (col - w / 2, ry))] + ([("y", (col - w / 2, g["foot_dy"]))] if r == 0 else [])))
            wx = wy = 0.0
            k1 = int(math.ceil(self.shown_until[j] * FPS - 1e-9))
            for k in range(k_in, k1 + 1):
                t = k / FPS
                if j not in self._active(t):
                    break
                tl = self._cut_time(j, t) - c["start"]
                if k > k_in and any(ph == "exit" for ph, _n, _o in o.mot.outs(tl, dur)):
                    break          # 退場の始まり
                for r, g, locs in pts:
                    for kind, loc in locs:
                        a = self._head_screen(j, g, loc, t)
                        if isinstance(a, str):
                            continue
                        pb = self._screen_point(t, a)
                        d = float(pb[0] - a[0] if kind == "x" else pb[1] - a[1])
                        if kind == "x":
                            wx = max(wx, abs(d))
                        else:
                            wy = max(wy, abs(d))
                        if abs(d) > HEAD_SETTLE_PX + 1e-6:
                            raise LookError(f"行{c['index']}・段{r + 1}：読む間（{k_in / FPS:.3f}秒〜）の{t:.3f}秒に、カメラを含めた行の頭が、カメラ無しの位置から離れています"
                                            f"（{'ベースラインの高さのインクの左端 x' if kind == 'x' else '1段目のベースライン y'} が {d:+.1f}px。許すのは ±{HEAD_SETTLE_PX:g}px。W6 の入り {name}）。"
                                            f"読む間は行の頭を画面の上で固定します。読む間に寄り続けるカメラ・残る寄りは使えません（入りの後に恒等へ戻る settle 版にしてください）")
            self.head_read_log[c["index"]] = (name, wx, wy)
        if self.head_read_log:
            self.look_notes.append("読む間のカメラ込みの頭のずれ（S2-K3。最大）："
                                   + "、".join(f"行{n} {nm} x {dx_:.2f}px y {dy_:.2f}px" for n, (nm, dx_, dy_) in sorted(self.head_read_log.items())))

    @staticmethod
    def _sa_enter_box(sa, wide):
        """入りの間の枠：上下は sa のまま、左右は wide（0＝画面の内側まで、-1e9＝画面の外も可）、右下の角は見ない"""
        e = {k_: v_ for k_, v_ in sa.items() if k_ not in ("enter", "corner")}
        e["left"] = e["right"] = wide
        return e

    def _exit_pairs(self, j, k):
        """S2-D0b 門②：コマ k に、行 j の退場する字の箱（字ごと。glyph_box with_motion）がほかの読み字の箱に重なる組 {(字の番号, (種類, 行番号)): …}。
        ほかの読み字＝_active のほかの行（scene は除く）と、行 j の上へ送る写し（handoff ≦ t ＜ 消す時刻）。箱はカメラの前の座標（どれも同じ）"""
        t = k / FPS
        c, o = self.plan[j], self.cuts[j]
        dur = c["end"] - c["start"]
        tl = self._cut_time(j, t) - c["start"]
        others = []
        for i in self._active(t):
            if i == j or self.plan[i].get("scene") or not self.cuts[i].glyphs:
                continue
            ci, oi = self.plan[i], self.cuts[i]
            tli, di = self._cut_time(i, t) - ci["start"], ci["end"] - ci["start"]
            bs = [b_ for b_ in (oi.glyph_box(g, tli, di, with_motion=True) for g in oi.glyphs) if b_ is not None]
            bs += oi.overlay_boxes(tli, di)
            if bs:
                others.append((("行", ci["index"]), (min(b_[0] for b_ in bs), min(b_[1] for b_ in bs), max(b_[2] for b_ in bs), max(b_[3] for b_ in bs))))
        for rec in self._up_of.get(j, ()):
            if self.handoff[j] - 1e-9 <= t < rec["until"]:
                bx = self._up_copy_box(j, rec, zoom=False)
                if bx is not None:
                    others.append((("写し・行", self.plan[rec["p"]]["index"]), bx))
        out = {}
        for gi, g in enumerate(o.glyphs):
            b = o.glyph_box(g, tl, dur, with_motion=True)
            if b is None:
                continue
            for key, ob in others:
                if b[0] < ob[2] - 1e-6 and ob[0] < b[2] - 1e-6 and b[1] < ob[3] - 1e-6 and ob[1] < b[3] - 1e-6:
                    out[(gi, key)] = 1
        return out

    def _check_safe_area(self):
        """検査（止める）：direction の safe_area（暫定の枠。値は direction に書く）に、全フレーム（30fps）で、読み字の外接矩形（carry の移動・
        踏み込みの沈み・字ごとの入りの動き・画面の寄り（カメラ）を当てた後の位置）が入ること。入りの最初の2フレーム（字が見え始めてから2枚）は除く。
        描かずに、字の矩形（_Cut.glyph_box。draw と同じ置き方）の計算で行う。描くフレームだけ（scan_range）。T35 U8-c"""
        from look import LookError

        self.exit_safe_events = []      # S2-D0b：safe_area.exit: "record" の行の、退場の間の安全域の外（止めずに記録）。[{line, exit, exit_head_t, sung_end, frames, first_t, last_t, max_over}]
        sa = self._dir.get("safe_area")
        if not sa or not self._strict:
            return
        W, H = VIDEO_SIZE
        en_spec = sa.get("enter")
        ex_spec = sa.get("exit")
        exit_acc = {}
        for j, (c, o) in enumerate(zip(self.plan, self.cuts)):
            if not o.glyphs or c.get("scene"):
                continue          # scene の行は語ごとに行列で描く（自分の置き場）。読み字の安全域は、デモ・測定が描いた外接矩形で見る（_Cut の字の置き方を通らない）
            k0 = int(math.ceil((c["start"] - 0.2) * FPS - 1e-9))
            k1 = int(math.ceil(self.shown_until[j] * FPS - 1e-9))
            if self._scan_range is not None:
                a, b = self._scan_range
                k0, k1 = max(k0, int(math.floor(a * FPS)) - 1), min(k1, int(math.ceil(b * FPS)) + 1)
            seen = 0
            ex_len = None           # S2-D0b：退場の長さ（秒）。safe_area.exit を書いた曲の、swap・退場なし以外の行だけ
            ex_base = None          # 退場の頭の1コマ前に既に重なっていた組（数えない）
            k_ex_head = None          # 退場の頭のコマ（式から出す。走査の最初のコマではない：走査が退場の途中から始まっても、頭の1コマ前は頭の1コマ前）
            if ex_spec and c.get("exit") not in (None, "swap"):
                ex_len = _exit_len_sec(c)          # c は _fit_exit_to_tail の後の行（fade に落ちた行は fade の長さ）。描画の _exit_state と同じ定義
                k_ex_head = int(math.ceil((c["end"] - ex_len) * FPS - 1e-9))
                if c.get("sung_end") is None:
                    raise LookError(f"行{c['index']}：退場の間の安全域を記録だけにする（safe_area.exit）には、歌い終わり（sung_end）が要ります。止めました")
                if c["end"] - ex_len < c["sung_end"] - 1e-9:
                    raise LookError(f"行{c['index']}：退場の頭（{c['end'] - ex_len:.2f}秒＝終わり {c['end']:.2f} − 退場 {ex_len:.2f}）が歌い終わり（{c['sung_end']:.2f}秒）より前です（退場 {c['exit']}）。"
                                    f"退場を短くするか、余韻を延ばしてください。止めました")
            k_enter = self._enter_last_frame(j) if en_spec else None      # 入りの最後のコマ（読む間に入れる）。direction に safe_area.enter があり W6 の入りを持つ行だけ
            sa_enter = None
            if k_enter is not None:
                # 入りの間：上下は今の枠、左右と右下の角は画面の内側（0〜1080）まで。offscreen の入りは左右・右下の角を見ない（画面の外も許す）
                sa_enter = self._sa_enter_box(sa, wide=-1e9 if o.mot.names[0] in en_spec["offscreen"] else 0.0)
            for k in range(k0, k1 + 1):
                t = k / FPS
                if j not in self._active(t):
                    continue
                tc = self._cut_time(j, t)
                dur = c["end"] - c["start"]
                boxes = [b_ for b_ in (o.glyph_box(g, tc - c["start"], dur, with_motion=True) for g in o.glyphs) if b_ is not None]
                if not boxes:
                    continue
                seen += 1
                if seen <= 2:
                    continue          # 入りの最初の2フレーム
                boxes += o.overlay_boxes(tc - c["start"], dur)      # W6 の入りの線・形・カーソル（G5a）
                x0, y0, x1, y1 = self._screen_box(t, (min(b_[0] for b_ in boxes), min(b_[1] for b_ in boxes),
                                                      max(b_[2] for b_ in boxes), max(b_[3] for b_ in boxes)))      # 画面全体のカメラ（寄り・揺れ・増補の姿勢。S2-E5）
                in_enter = k_enter is not None and k < k_enter
                over = _safe_area_over(sa_enter if in_enter else sa, x0, y0, x1, y1)
                in_exit = ex_len is not None and tc - c["start"] >= dur - ex_len - 1e-9
                if over and in_exit:
                    # S2-D0b：退場の間は枠で止めず記録する。門②：退場する字の箱が、ほかの読み字（歌っている行以外の描いている行・歌っている行の上へ送る写し）の箱に入ったら止める。
                    # 退場の頭の1コマ前に既に重なっていた組は数えない
                    if ex_base is None:
                        ex_base = set(self._exit_pairs(j, k_ex_head - 1))
                    hit = sorted(set(self._exit_pairs(j, k)) - ex_base, key=str)
                    if hit:
                        raise LookError(f"行{c['index']}・{t:.2f}秒：退場（{c['exit']}）する字が、ほかの読み字の箱に入りました（{hit[0][1][0]}{hit[0][1][1]}・字{hit[0][0]}）。"
                                        f"退場の間の安全域は記録だけにしていますが、ほかの読み字に重なる退場は止めます。退場を替えるか、重なる相手を外してください")
                    ev = exit_acc.setdefault(j, {"line": c["index"], "exit": c["exit"], "exit_head_t": round(c["end"] - ex_len, 3), "sung_end": c["sung_end"],
                                                 "frames": 0, "first_t": round(t, 3), "last_t": round(t, 3), "max_over": {}})
                    ev["frames"] += 1
                    ev["last_t"] = round(t, 3)
                    for lab_, px_ in _over_px(over).items():
                        ev["max_over"][lab_] = max(ev["max_over"].get(lab_, 0.0), px_)
                    continue
                if over:
                    phase = (f"（入りの間。入りの最後のコマは {k_enter / FPS:.3f}秒・{o.mot.names[0]}）" if in_enter else
                             (f"（読む間。入りの最後のコマ {k_enter / FPS:.3f}秒から）" if k_enter is not None else ""))
                    raise LookError(f"行{c['index']}・{t:.2f}秒：読み字が安全域（safe_area）からはみ出します（{'、'.join(over)}）{phase}。"
                                    f"text_y・大きさ・carry・構図を見直してください。黙って縮めず止めました{self._align_hint(o)}")
        for j, ev in sorted(exit_acc.items()):
            ev["max_over"] = {k_: round(v_, 1) for k_, v_ in ev["max_over"].items()}
            self.exit_safe_events.append(ev)
        if self.exit_safe_events:
            self.look_notes.append("退場の間の安全域の外（safe_area.exit: record。止めずに記録）：" + "、".join(
                f"行{e['line']} {e['exit']} {e['frames']}コマ・最大 " + " ".join(f"{k_}へ {v_}px" for k_, v_ in e["max_over"].items()) for e in self.exit_safe_events))
        for j, recs in sorted(self._up_of.items()):
            # 送った行の写し（page.axis: "up"）：描く区間（歌っている行の入りのコマ〜消す時刻）の全フレームで、写しの外接矩形（動かない）を同じ式で検査する
            k_enter_j = self._enter_last_frame(j) if en_spec else None      # S2-K2：歌っている行 j の入りの最後のコマ（歌っている行と同じ境目。時刻を別に持たない）
            for rec in recs:
                oc, cp = rec["cut"], self.plan[rec["p"]]
                dur_p = cp["end"] - cp["start"]
                boxes = [b_ for b_ in (oc.glyph_box(g, self._last_state_t(rec["p"]) - cp["start"], dur_p, with_motion=True) for g in oc.glyphs) if b_ is not None]
                if not boxes:
                    continue
                boxes += oc.overlay_boxes(self._last_state_t(rec["p"]) - cp["start"], dur_p)
                k0 = int(math.ceil(self.handoff[j] * FPS - 1e-9))
                k1 = int(math.ceil(rec["until"] * FPS - 1e-9)) - 1
                if self._scan_range is not None:
                    a, b = self._scan_range
                    k0, k1 = max(k0, int(math.floor(a * FPS)) - 1), min(k1, int(math.ceil(b * FPS)) + 1)
                for k in range(k0, k1 + 1):
                    t = k / FPS
                    if en_spec:
                        # S2-K2：safe_area.enter を書いた曲だけ。カメラを掛ける前の箱（写しの置き場）は全区間・今の枠
                        bx0, bx1 = min(b_[0] for b_ in boxes), max(b_[2] for b_ in boxes)
                        by0, by1 = min(b_[1] for b_ in boxes), max(b_[3] for b_ in boxes)
                        over = _safe_area_over(sa, bx0, by0, bx1, by1)
                        if over:
                            raise LookError(f"行{self.plan[rec['p']]['index']}の送った行（歌っているのは行{self.plan[j]['index']}・{t:.2f}秒）：カメラを掛ける前の写しの箱が安全域（safe_area）からはみ出します（{'、'.join(over)}）。"
                                            f"黙って縮めず止めました。この境目で group を分けて（送らずに）ください")
                    x0, y0, x1, y1 = self._screen_box(t, (min(b_[0] for b_ in boxes), min(b_[1] for b_ in boxes),
                                                          max(b_[2] for b_ in boxes), max(b_[3] for b_ in boxes)))      # 画面全体のカメラ（寄り・揺れ・増補の姿勢。S2-E5）
                    sa_c = sa
                    if k_enter_j is not None and k < k_enter_j:
                        sa_c = self._sa_enter_box(sa, wide=0.0)      # S2-K2：カメラを掛けた後の箱は、歌っている行の入りの間だけ左右・右下の角を画面の内側まで（上下 0・画面の外は不可＝offscreen の例外は当てない）
                    over = _safe_area_over(sa_c, x0, y0, x1, y1)
                    if over:
                        raise LookError(f"行{self.plan[rec['p']]['index']}の送った行（歌っているのは行{self.plan[j]['index']}・{t:.2f}秒）：安全域（safe_area）からはみ出します（{'、'.join(over)}）。"
                                        f"黙って縮めず止めました。この境目で group を分けて（送らずに）ください")

    def _check_up_overlap(self):
        """検査（止める）：上へ送った行の写し（page.axis: "up"）の下端が、歌っている行の字の上端に重ならないこと。最後の状態の1時刻ではなく、写しを描く区間
        （歌っている行の入りのコマ〜消す時刻）の全フレームで見る。歌っている行の箱は保持・横伸縮・斜め・小片・線を含む（G5a）。写しは動かない（G3）"""
        from look import LookError

        if not self._up_of:
            return
        counts = {}          # (行番号, 語の番号) → {"frames": 数, "min_ratio": 最小, "first": 最初の時刻, "last": 最後の時刻, "n_overlap": 重なったコマ数}
        self.enter_overlap_events = []
        for j, recs in sorted(self._up_of.items()):
            cj, oj = self.plan[j], self.cuts[j]
            dur_j = cj["end"] - cj["start"]
            for rec in recs:
                oc, cp = rec["cut"], self.plan[rec["p"]]
                dur_p = cp["end"] - cp["start"]
                bc = [b_ for b_ in (oc.glyph_box(g, self._last_state_t(rec["p"]) - cp["start"], dur_p, with_motion=True) for g in oc.glyphs) if b_ is not None]
                if not bc:
                    continue
                bottom = max(b_[3] for b_ in bc)
                k0 = int(math.ceil(self.handoff[j] * FPS - 1e-9))
                k1 = int(math.ceil(rec["until"] * FPS - 1e-9)) - 1
                if self._scan_range is not None:
                    a, b = self._scan_range
                    k0, k1 = max(k0, int(math.floor(a * FPS)) - 1), min(k1, int(math.ceil(b * FPS)) + 1)
                # enter_overlap に書いた行：入りの間（入りの最後のコマの前）だけ止めずに、重なった写しの字の比を語ごとに数える（S2-X5）。読む間・書かない行は止める
                k_enter = self._enter_last_frame(j) if rec.get("enter_overlap") else None
                for k in range(k0, k1 + 1):
                    t = k / FPS
                    tl = self._cut_time(j, t) - cj["start"]
                    bj = [b_ for b_ in (oj.glyph_box(g, tl, dur_j, with_motion=True) for g in oj.glyphs) if b_ is not None]
                    if not bj:
                        continue
                    bj += oj.overlay_boxes(tl, dur_j)
                    top = min(b_[1] for b_ in bj)
                    if bottom > top + 1e-6 and k_enter is not None and k < k_enter:
                        self._count_enter_overlap(j, rec, k, tl, dur_j, counts)
                        continue
                    if bottom > top + 1e-6:
                        raise LookError(f"行{cj['index']}・{t:.2f}秒：送った行（行{cp['index']}）の写しの下端 {bottom:.1f}px が、歌っている行の上端 {top:.1f}px に重なります"
                                        f"（入り・保持の動きの分を含めて見ています。gap_ratio を上げるか、この境目で group を分けてください）")
        for (line, wi), v in sorted(counts.items()):
            self.enter_overlap_events.append({"line": line, "word": wi, "frames_below_4_5": v["below"], "frames_overlapping": v["n"],
                                              "min_ratio": round(v["min"], 2), "first_t": round(v["first"], 3), "last_t": round(v["last"], 3)})
        if self.enter_overlap_events:
            tot = {}
            for e in self.enter_overlap_events:
                tot[e["line"]] = tot.get(e["line"], 0) + e["frames_below_4_5"]
            self.look_notes.append("入りの間の、送った行の写しとの重なり（enter_overlap に書いた行だけ止めずに数える。読み字の比 4.5 を割ったコマ数、行ごとの合計）："
                                   + "・".join(f"行{ln}＝{n}コマ" for ln, n in sorted(tot.items())) + "（語ごとの内訳は enter_overlap_events）")

    def _glyph_words(self, o):
        """行 o の字の「語」の番号（空白の字で切る。段をまたがない）。{id(字): 番号}"""
        m, wi, prev_row, in_word = {}, 0, None, False
        for g in o.glyphs:
            if g.get("row") != prev_row and in_word:
                wi += 1
                in_word = False
            prev_row = g.get("row")
            if (g.get("u") or "").isspace():
                if in_word:
                    wi += 1
                    in_word = False
            else:
                m[id(g)] = wi
                in_word = True
        return m

    def _count_enter_overlap(self, j, rec, k, tl, dur_j, counts):
        """S2-X5：コマ k で、歌っている行 j の字（描く順は写しの上）が送った行の写しの字の外接に重なる語ごとに、重なった写しの字の比を出して数える。
        比＝重なった画素のうち写しのインク側と紙側の比：歌っている行の字（不透明度 a、glyph_state）を、写し（不透明度 dim）の上から描く（コードの描く順どおり）。
        式は look.contrast・over・worst_bg（worst_contrast と同じ最悪の地）。不透明度は glyph_state から取る（式を写さない）"""
        import look as look_mod

        oj, oc, cj = self.cuts[j], rec["cut"], self.plan[j]
        words = getattr(oj, "_s2x5_words", None)
        if words is None:
            words = oj._s2x5_words = self._glyph_words(oj)
        cp = self.plan[rec["p"]]
        dur_p = cp["end"] - cp["start"]
        tcp = self._last_state_t(rec["p"]) - cp["start"]
        copy_boxes = [b_ for b_ in (oc.glyph_box(g, tcp, dur_p, with_motion=True) for g in oc.glyphs) if b_ is not None]
        pal_j = self.theme["palettes"][cj["bg"]]
        fg_copy = oc.colors[0]
        fg_sing = oj.colors[0]
        paper = look_mod.worst_bg(fg_copy, pal_j["bg"], rec["dim"])
        worst = {}
        for g in oj.glyphs:
            wi = words.get(id(g))
            if wi is None:
                continue
            b = oj.glyph_box(g, tl, dur_j, with_motion=True)
            if b is None:
                continue
            a = oj.glyph_state(g, tl, dur_j)[4]
            if not any(b[0] < c[2] and c[0] < b[2] and b[1] < c[3] and c[1] < b[3] for c in copy_boxes):
                continue
            ink = look_mod.over(fg_sing, look_mod.over(fg_copy, pal_j["bg"], rec["dim"]), a)
            pap = look_mod.over(fg_sing, paper, a)
            r = look_mod.contrast(ink, pap)
            worst[wi] = min(worst.get(wi, 99.0), r)
        t = k / FPS
        for wi, r in worst.items():
            v = counts.setdefault((cj["index"], wi), {"below": 0, "n": 0, "min": 99.0, "first": t, "last": t})
            v["n"] += 1
            v["below"] += 1 if r < look_mod.COUNTER_MIN_CONTRAST else 0
            v["min"] = min(v["min"], r)
            v["last"] = t

    def _check_rule_in(self):
        """検査（止める）：rule_in の線（字の外接矩形の下端 + RULE_GAP から RULE_PX）が safe_area の下端に収まること。余白が足りない行には付けられない"""
        from look import LookError

        sa = self._dir.get("safe_area")
        for c, o in zip(self.plan, self.cuts):
            if not c.get("rule_in"):
                continue
            box = o.rule_in_box()
            if box is None:
                raise LookError(f"direction: 行{c['index']} の rule_in は、描く字のある行だけに書けます")
            if sa and box[2] + RULE_PX > float(sa["bottom"]) + 1e-6:
                raise LookError(f"direction: 行{c['index']} の rule_in の線の下端 {box[2] + RULE_PX:.1f}px が安全域の下端 {sa['bottom']} を超えます（余白が足りない行には付けられません）")

    def _check_carry(self):
        """検査（止める）：carry で動いた後の読み字が、上下の余白（CARRY_MARGIN＝92px）に収まる（動く範囲は carry_extent。縦組みで列ごとに
        向きが違うときは列ごとの最大を全体に足した保守的な値）。段ごとの指定の段番号が段の数を超えない。T35 C1"""
        from look import LookError

        H = VIDEO_SIZE[1]
        for c, o in zip(self.plan, self.cuts):
            if c.get("hold") != CARRY or not o.glyphs:
                continue
            if c.get("accent_mode") == "glow":
                raise LookError(f"direction: 行{c['index']} の hold: carry は accent: glow と一緒に使えません（光の位置が動かない。未対応）")
            if c.get("layout") == "grid":      # layout を書かない4字・1段の行は自動で grid になる（枠が固定位置で、字だけ動く）
                raise LookError(f"direction: 行{c['index']} の hold: carry は自動の構図 grid（4字・1段の行）と一緒に使えません"
                                f"（枠が字に付いて行かない。layout: center などを書いてください）")
            if c.get("entrance") in ("stamp", "slash"):
                raise LookError(f"direction: 行{c['index']} の hold: carry は entrance: {c['entrance']} と一緒に使えません（枠・斜線が字に付いて行かない。未対応）")
            spec = c["carry"]
            if "px_s" not in spec:
                bad = [k for k in spec if int(k) >= len(c["rows"])]
                if bad:
                    raise LookError(f"direction: 行{c['index']} の carry の段番号 {', '.join(bad)} が、段の数（{len(c['rows'])}）以上です")
            if self._dir.get("safe_area"):
                continue          # safe_area がある曲は、carry の上下の余白の検査を _check_safe_area（全フレーム）に置き換える（T35 U8-c）
            _X0, Y0, _X1, Y1 = self._screen_rect(o)
            up, down = carry_extent(c)
            if Y0 - up < CARRY_MARGIN - 1e-6 or Y1 + down > H - CARRY_MARGIN + 1e-6:
                raise LookError(f"行{c['index']}: carry で動いた後の読み字が上下の余白 {CARRY_MARGIN}px に収まりません"
                                f"（上端 {Y0 - up:.1f}px・下端の余白 {H - Y1 - down:.1f}px。動く範囲は上へ {up:.1f}px・下へ {down:.1f}px）。"
                                f"速さ・表示の長さ・構図を見直してください。黙って止めずに止めました")

    def _setup_stack(self):
        """stack（前の列を残して薄くする。T35 C2）の検査と、描くときの対応表 self._stack_prev。検査（止める）：
        ①積んだ全部の列が左右の余白（SIDE_MARGIN）に収まる（黙って縮めない）②残した列（不透明度 dim）の比が、最悪の背景で 4.5 以上
        （副要素。COUNTER_MIN_CONTRAST）。残す列は行 j の表示の間、その行の前の積んだ行を、最後の状態のまま dim で描く（clear_at_line の行が
        描かれる最初のフレームから、残した列は描かない＝0 フレームで全部消える）"""
        import look as look_mod
        from look import LookError

        groups = {}
        for j, c in enumerate(self.plan):
            if c.get("stack_group") is not None:
                groups.setdefault(c["stack_group"], []).append(j)
        W = VIDEO_SIZE[0]
        for gi, members in sorted(groups.items()):
            c0 = self.plan[members[0]]
            dim, clear = c0["stack_dim"], c0["stack_clear_line"]
            rects = [self._screen_rect(self.cuts[j]) for j in members if self.cuts[j].glyphs]
            x0, x1 = min(r[0] for r in rects), max(r[2] for r in rects)
            if x0 < SIDE_MARGIN - 1e-6 or x1 > W - SIDE_MARGIN + 1e-6:
                raise LookError(f"stack[{gi}]：積んだ全部の列の外接矩形が左右の余白 {SIDE_MARGIN}px に収まりません"
                                f"（左 {x0:.1f}px・右の余白 {W - x1:.1f}px。幅 {x1 - x0:.1f}px、使える幅 {W - 2 * SIDE_MARGIN}px）。"
                                f"字の大きさ（max_px）・列の数を見直してください。黙って縮めず止めました")
            for j in members:
                pal = self.theme["palettes"][self.plan[j]["bg"]]
                ratio = look_mod.worst_contrast(pal["text"], pal["bg"], round(dim * 20) / 20)   # 描くときの刻み（0.05）に揃える
                if ratio < look_mod.COUNTER_MIN_CONTRAST:
                    raise LookError(f"stack[{gi}]：行{self.plan[j]['index']} の残した列（不透明度 {dim}）の比が、最悪の背景で {ratio:.2f} になり、"
                                    f"{look_mod.COUNTER_MIN_CONTRAST} を割ります。dim を上げてください")
            if clear == "end":
                # 曲の終わりまで残す（U2）。最後の字幕に出す行が積む行の最後で、その表示が曲の長さまで続いていること（途中で消えると残した列だけが浮く）
                song_end = self._song_end()
                if song_end is None:
                    raise LookError(f"stack[{gi}]：clear_at_line が \"end\" ですが、曲の長さが分かりません（描画器の duration か look の duration が要ります）")
                last = self.plan[members[-1]]
                # 許容は1フレーム：プランの曲の長さ（ffprobe）と書き出しの音声の長さ（moviepy）の差（数十ミリ秒）は、最後の行が最後のコマまで出続ける
                # ことで吸収される（_active は最後の行を返す。T39 M-1）。延ばさない（行の end を黙って書き換えない）
                if members[-1] != len(self.plan) - 1 or last["end"] < song_end - 1.0 / FPS:
                    raise LookError(f"stack[{gi}]：clear_at_line が \"end\" の行{last['index']}の表示が、曲の終わり（{song_end:.2f}秒）まで続きません（終わり {last['end']:.2f}秒）。"
                                    f"行に tail（行の長さより大きい値）か end を書いてください")
                stop = len(self.plan)
            else:
                if clear not in self.pos_of_line:
                    raise LookError(f"stack[{gi}]：clear_at_line の行{clear}は字幕に出さない行（hidden）です")
                stop = self.pos_of_line[clear]
            for j in range(members[0] + 1, stop):          # 積む行の2行目から、clear_at_line の行の手前（"end" なら最後の行）まで（位置は字幕に出す行の並び）
                self._stack_prev[j] = [(p, dim) for p in members if p < j]

    # --- page（送り。U1） ---

    def _setup_page(self):
        """page の検査と、描くときの対応表（self._page_of・self._page_list・self._page_w）。
        送られた行は「前の行を最後の状態のまま」描く（stack と同じ経路）が、位置は時間で右へずれ、濃さは時間で変わる。
        検査（止める）：readable の group は、送られた行の濃さ（dims・fade.to）が最悪の背景に対して 4.5 以上（COUNTER_MIN_CONTRAST）"""
        import look as look_mod
        from look import LookError

        page = self._dir.get("page")
        if not page:
            return
        if page.get("axis", "x") == "up":
            self._setup_page_up(page)
            return
        self._page_x = float(page["right"])
        self._page_gap = float(page.get("gap", 0.0))
        self._page_w = [col_block_width(c) if c.get("vertical_typeset") else 0.0 for c in self.plan]
        for gi, g in enumerate(page["groups"]):
            a, b = g["lines"]
            fade = g.get("fade")
            gg = {"gi": gi, "keep": int(g["keep"]), "dims": [float(x) for x in g["dims"]],
                  "to": None if fade is None else [float(x) for x in fade["to"]],
                  "fade_sec": None if fade is None else float(fade["sec"]),
                  "shift": float(g.get("shift_sec", 0.35)), "out": g.get("out", "fade"), "readable": bool(g.get("readable", False)),
                  "clear": g.get("clear"), "enter": g.get("enter"), "base": self.pos_of_line[a - 1], "lines": (a, b),
                  "focus": g.get("focus"), "trace": g.get("trace"), "soak": g.get("soak")}
            if gg["focus"] or gg["trace"] or gg["soak"]:
                for k in range(a - 1, b):
                    o = self.cuts[self.pos_of_line[k]]
                    if o.karaoke or o.under is not None or o.overlay is not None or o.glow is not None:
                        raise LookError(f"page.groups[{gi}]：行{k}は karaoke／下敷き／overlay／glow を持つので、focus・trace・soak（行の形の画像から描く）は使えません"
                                        f"（描き方が違うので黙って落とさず止めました）")
                    if gg["soak"] and not look_mod.is_light_palette(self.theme["palettes"][self.plan[self.pos_of_line[k]]["bg"]]):
                        raise LookError(f"page.groups[{gi}]：行{k}の地が暗い配色なので、soak（染み込み）は使えません（暗い地では暈が光に見える＝紙の地でだけ成り立つ）")
                self._page_fx = True
            cl = gg["clear"]
            if cl is not None:
                # clear を秒（絶対）に直す。行番号の基準（after_line）はその行の開始／歌い終わりから。どちらの書き方でも、秒が group の最後の行の
                # 開始〜表示の終わりに入らなければ止める（外れると、group の以後の行で送られた行が黙って消える／消えない。T38 M-2）
                last_c = self.plan[self.pos_of_line[b]]
                if "after_line" in cl:
                    base_t = last_c["start"] if cl["from"] == "start" else last_c.get("sung_end")
                    if base_t is None:
                        raise LookError(f"page.groups[{gi}]：clear.from が sung_end ですが、行{b}の歌い終わりが取れていません")
                    cl = {"at": float(base_t), "sec": float(cl["sec"])}
                    gg["clear"] = cl
                if not last_c["start"] - 1e-6 <= cl["at"] <= last_c["end"] + 1e-6:
                    raise LookError(f"page.groups[{gi}]：clear の開始 {cl['at']:.2f}秒が、group の最後の行{b}の開始〜表示の終わり"
                                    f"（{last_c['start']:.2f}〜{last_c['end']:.2f}秒）に入りません。alignment の時刻を直したときは、"
                                    f"clear を {{\"after_line\": {b}, \"from\": \"sung_end\", \"sec\": …}} の形（行番号の基準）で書いてください")
            pl = g.get("pull")
            if pl is not None:
                # 引き戻し（T40 S3）。at_line を歌い始めると前の行が右へ送られる（shift_sec）。送りきった時刻から sec 秒かけて、行と行の空き（gap）の back 割だけ左へ戻る。
                # 戻りは smoothstep（行き過ぎ無し）。戻った分は、その行が画面から出るまで保つ（次の送りで跳ばない）
                pos_at = self.pos_of_line[pl["at_line"]]
                self._pulls[pos_at - 1] = {"t0": self.plan[pos_at]["start"] + gg["shift"], "px": float(pl["back"]) * self._page_gap, "sec": float(pl["sec"])}
            for k in range(a, b + 1):
                self._page_of[self.pos_of_line[k]] = gg
        for bi, it in enumerate(page.get("back") or ()):
            # 裏写り（C2）。紙面＝group の行（a−1〜b）。最後の行 b を歌い終えた紙面の並び（_page_offset）を、at_line の開始で裏に出す
            a, b = page["groups"][it["from_group"]]["lines"]
            pos_b = self.pos_of_line[b]
            papers = [(self.pos_of_line[k], self._page_offset(pos_b, pos_b - self.pos_of_line[k])) for k in range(a - 1, b + 1)]
            t_in = self.plan[self.pos_of_line[it["at_line"]]]["start"]
            if t_in < self.plan[pos_b]["start"]:
                raise LookError(f"page.back[{bi}]：at_line の行{it['at_line']}の開始が、紙面の最後の行{b}の開始より前です")
            ul = it.get("until_line")
            self._backs.append({"papers": papers, "last": pos_b, "t_in": t_in, "sec": float(it.get("sec", 2.25)),
                                "t_out": None if ul is None else self.plan[self.pos_of_line[ul]]["start"],
                                "blur": float(it["blur"]), "opacity": float(it["opacity"])})
        memo = {}

        def build(j):
            if j in memo:
                return memo[j]
            g = self._page_of.get(j)
            out = []
            if g is not None:
                for r in range(1, g["keep"] + 1):
                    p = j - r
                    if p < g["base"]:
                        break
                    if r >= 2 and p not in dict(build(j - 1)):
                        break          # その行は前の行の間に見えていなかった（範囲の端）
                    out.append((p, r))
            memo[j] = out
            return out

        for j in range(len(self.plan)):
            self._page_list[j] = build(j)
        for j, g in sorted(self._page_of.items()):
            if not g["readable"]:
                continue
            for p, r in self._page_list[j]:
                pal = self.theme["palettes"][self.plan[p]["bg"]]
                alphas = [g["dims"][r - 1]] + ([g["to"][r - 1]] if g["to"] else [])
                ratio = look_mod.worst_contrast(pal["text"], pal["bg"], min(alphas))
                if ratio < look_mod.COUNTER_MIN_CONTRAST:
                    raise LookError(f"page.groups[{g['gi']}]：行{self.plan[j]['index']}で送られた行{self.plan[p]['index']}（{r}行前、不透明度 {min(alphas):g}）の比が、"
                                    f"最悪の背景で {ratio:.2f} になり、{look_mod.COUNTER_MIN_CONTRAST} を割ります（readable）。dims／fade.to を上げてください")

    def _setup_page_up(self, page):
        """page.axis: "up"（骨格B：横組みの行を上へ送って残す）の検査と、送った行の写し（self._up_of）。
        送った行は、縮めて貼らず、送った大きさ（sent_px）で組み直した写し（もう1つの _Cut。同じ text_left・row_words・段の書体・_fit_look_rows を通る）で描く。
        写しの塊の下端は、歌っている行の1段目の上端から gap（歌っている行の1段目の px × gap_ratio）だけ上。消す時刻＝max(送った行の歌い終わり E, 次の行の開始) ＋ tail。
        検査（止める）：開始 < 消す時刻 ≦ 歌っている行の表示の終わり／写しの色と地の比（本文色・差し色 × dims を、送った行の地と歌っている行の地の両方で 4.5 以上）／
        写しの字の外接が歌っている行の字の外接と重ならない。安全域は _check_safe_area（全フレーム）"""
        import look as look_mod
        from look import LookError

        for gi, g in enumerate(page["groups"]):
            a, b = g["lines"]
            sent_px, gap_ratio, tail = int(g["sent_px"]), float(g["gap_ratio"]), float(g["tail"])
            dim = float(g["dims"][0])
            sent_accent = bool(g.get("sent_accent", True))
            ends = {int(k_): float(v_) for k_, v_ in g["sung_end"].items()}
            for k in range(a, b + 1):
                j, pp = self.pos_of_line[k], self.pos_of_line[k - 1]
                cj, cp, oj, op = self.plan[j], self.plan[pp], self.cuts[j], self.cuts[pp]
                where = f"page.groups[{gi}]：行{k - 1}を送る境目（歌っているのは行{k}）"
                if not oj.glyphs or not op.glyphs:
                    raise LookError(f"{where}：字の無い行は送れません")
                until = max(ends[k - 1], cj["start"]) + tail
                if not (cj["start"] < until <= self.shown_until[j] + 1e-6):
                    raise LookError(f"{where}：送った行を消す時刻 {until:.2f}秒（＝max(歌い終わり {ends[k - 1]:.2f}, 開始 {cj['start']:.2f}) ＋ 余韻 {tail:g}）が、"
                                    f"歌っている行の開始〜表示の終わり（{cj['start']:.2f}〜{self.shown_until[j]:.2f}秒）に入りません（送った行が歌っている行より長生きする）")
                pal_j, pal_p = self.theme["palettes"][cj["bg"]], self.theme["palettes"][cp["bg"]]
                # 比（最悪の背景。送った行の地と歌っている行の地の両方）。今の readable の検査（_setup_page）は送った行の配色の本文の色しか見ないので、差し色と地の替わりをここで見る
                fgs = [("本文の色", pal_p["text"])]
                if sent_accent and cp.get("accent_mode", "none") != "none" and pal_p.get("accent"):
                    fgs.append(("差し色", pal_p["accent"]))
                for nm_, fg_ in fgs:
                    for bgn_, bg_ in (("送った行の地", pal_p["bg"]), ("歌っている行の地", pal_j["bg"])):
                        ratio = look_mod.worst_contrast(fg_, bg_, dim)
                        if ratio < look_mod.COUNTER_MIN_CONTRAST:
                            raise LookError(f"{where}：送った行の{nm_}（不透明度 {dim:g}）と{bgn_}の比が、最悪の背景で {ratio:.2f} になり、{look_mod.COUNTER_MIN_CONTRAST} を割ります。"
                                            f"dims を上げるか、sent_accent を false にしてください")
                leading = float(self.theme["fonts"][cp["font_role"]].get("leading", 1.2))
                h_c = op.n_rows * sent_px * leading
                top_j = oj.anchor[1] - oj.block_h / 2           # 歌っている行の1段目の上端（text_top・text_baseline・text_y のどれで書いた行でも同じ値）
                gap = gap_ratio * oj.size
                top_c = top_j - gap - h_c
                cd = dict(cp, max_px=sent_px, min_px=sent_px, text_top=top_c)
                cd.pop("text_baseline", None)
                # 送った行は動かさずに残す（U7）：写しから保持（名前・振れ幅・周波数・拍の格子）を外し、保持の姿勢で凍らせない（G3）。保持を書かない行は変わらない
                cd["hold"] = None
                for hk_ in ("hold_amp", "hold_hz", "hold_grid"):
                    cd.pop(hk_, None)
                if not sent_accent:
                    cd["accent_mode"] = "none"
                    cd.pop("accent_rows", None)
                    cd.pop("accent_idx", None)
                colors = (pal_p["text"], pal_j.get("stroke", pal_j["bg"]), pal_p.get("accent", pal_p["text"]))
                oc = _Cut(cd, self.sprites, colors, pal_j["bg"], op.beats, look=self._look_context(cp))
                if oc.size != sent_px or oc.n_rows != op.n_rows or abs(oc.anchor[1] - oc.block_h / 2 - top_c) > 1e-6:
                    raise LookError(f"{where}：送った行の写しが指定どおりに組めません（大きさ {oc.size}px・{oc.n_rows}段。指定 {sent_px}px・{op.n_rows}段）")
                dur_p, dur_j = cp["end"] - cp["start"], cj["end"] - cj["start"]
                # 写しは入りをやり直さない（C2・X1-1）：W6 の入りが写しの描く時刻（最後の状態）より前に終わっていること
                if getattr(oc, "mot", None) is not None:
                    li_ = oc.mot.lens(dur_p)[0]
                    t_last_ = self._last_state_t(pp) - cp["start"]
                    if li_ >= t_last_ - 1e-9:
                        raise LookError(f"{where}：送った行の写しが入りの途中の姿になります（入りの長さ {li_:.3f}秒 ≧ 写しを描く時刻 {t_last_:.3f}秒。"
                                        f"入りを縮めるか、送った行の表示を伸ばしてください）")
                bc = [b_ for b_ in (oc.glyph_box(g_, self._last_state_t(pp) - cp["start"], dur_p) for g_ in oc.glyphs) if b_ is not None]
                bj = [b_ for b_ in (oj.glyph_box(g_, self._last_state_t(j) - cj["start"], dur_j) for g_ in oj.glyphs) if b_ is not None]
                if bc and bj and max(b_[3] for b_ in bc) > min(b_[1] for b_ in bj) + 1e-6:
                    raise LookError(f"{where}：送った行の写しの下端 {max(b_[3] for b_ in bc):.1f}px が、歌っている行の上端 {min(b_[1] for b_ in bj):.1f}px に重なります"
                                    f"（gap_ratio を上げるか、この境目で group を分けてください）")
                self._up_of.setdefault(j, []).append({"p": pp, "cut": oc, "until": until, "dim": dim, "line": k, "text_top": top_c, "gap": gap, "end": ends[k - 1],
                                                 "enter_overlap": k in (g.get("enter_overlap") or ()), "sent_accent": sent_accent})

    # --- 裏写り（C2。T39 回3）：切れ目で、前の紙の字が左右反転・ぼけ・ごく薄く、背景のすぐ上（点の層・読み字より下）に透ける ---

    BACK_GUARD_RATIO = 0.25      # 歌っている行の外接矩形＋字の 0.5 倍の範囲では、裏写りの不透明度をこの掛け率に弱める（動き §11。読みの邪魔にしない）

    def _back_layer(self, k):
        """裏写り k の層：(alpha float32 0〜1（反転・ぼけ済み、不透明度は掛けていない）, x0, y0)。紙面の行を _page_offset の並びで貼り合わせた
        1 枚を、画面の中心（x＝540）で左右反転し、ぼかす。切れ目ごとに 1 回だけ作る"""
        key = ("layer", k)
        hit = self._back_cache.get(key)
        if hit is None:
            bk = self._backs[k]
            W, H = VIDEO_SIZE
            canvas = Image.new("L", (W, H), 0)
            for pos, dx in bk["papers"]:
                base, x0, y0 = self._line_base(pos, 4)
                tmp = Image.new("L", (W, H), 0)
                tmp.paste(base.getchannel("A"), (x0 + int(round(dx)), y0))
                canvas = ImageChops.lighter(canvas, tmp)
            canvas = ImageOps.mirror(canvas).filter(ImageFilter.GaussianBlur(bk["blur"]))
            arr = np.asarray(canvas, dtype=np.float32) / 255.0
            ys, xs = np.where(arr > 0.002)
            if len(xs) == 0:
                hit = (np.zeros((1, 1), np.float32), 0, 0)
            else:
                x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
                hit = (np.ascontiguousarray(arr[y0:y1, x0:x1]), x0, y0)
            self._back_cache[key] = hit
        return hit

    def _back_guard(self, k, active):
        """裏写り k の層の範囲で、歌っているカット（active）の外接矩形＋字の 0.5 倍を BACK_GUARD_RATIO に弱める掛け率（float32、層と同じ大きさ）。
        縁は字の 0.25 倍の半径でぼかす（段差を出さない）。歌っているカットの組ごとに 1 回"""
        key = ("guard", k, tuple(active))
        hit = self._back_cache.get(key)
        if hit is None:
            lay, x0, y0 = self._back_layer(k)
            W, H = VIDEO_SIZE
            m = Image.new("L", (W, H), 0)
            d = ImageDraw.Draw(m)
            size = 0.0
            for j in active:
                X0, Y0, X1, Y1 = self._screen_rect(self.cuts[j])
                s_ = float(self.plan[j].get("vertical_size") or 0) or 86.0
                size = max(size, s_)
                d.rectangle([X0 - 0.5 * s_, Y0 - 0.5 * s_, X1 + 0.5 * s_, Y1 + 0.5 * s_], fill=255)
            if size:
                m = m.filter(ImageFilter.GaussianBlur(0.25 * size))
            g = np.asarray(m, dtype=np.float32)[y0:y0 + lay.shape[0], x0:x0 + lay.shape[1]] / 255.0
            hit = 1.0 - (1.0 - self.BACK_GUARD_RATIO) * g
            self._back_cache[key] = hit
        return hit

    def _back_weight(self, k, t):
        """裏写り k の立ち上がり・消えの重み（0〜1）。at_line の開始から sec 秒で 0→1、until_line の開始から sec 秒で 1→0（線形）"""
        bk = self._backs[k]
        if t < bk["t_in"]:
            return 0.0
        w = min((t - bk["t_in"]) / bk["sec"], 1.0)
        if bk["t_out"] is not None:
            w = min(w, max(1.0 - (t - bk["t_out"]) / bk["sec"], 0.0))
        return w

    def _draw_back(self, frame, t, active):
        """裏写りを背景のすぐ上に描く（本文色を、層の形×不透明度×重み×歌っている行のまわりの弱めで混ぜる）"""
        for k, bk in enumerate(self._backs):
            w = self._back_weight(k, t)
            if w <= 0.0:
                continue
            lay, x0, y0 = self._back_layer(k)
            if lay.shape[0] <= 1:
                continue
            a = lay * (bk["opacity"] * w) * self._back_guard(k, active)
            reg = np.asarray(frame.crop((x0, y0, x0 + lay.shape[1], y0 + lay.shape[0])), dtype=np.float32)
            ink = np.array(_hex(self.cuts[bk["last"]].colors[0]), dtype=np.float32)
            out = np.clip(np.rint(reg + (ink - reg) * a[..., None]), 0, 255).astype(np.uint8)
            frame.paste(Image.fromarray(out), (x0, y0))

    def _page_offset(self, j, r):
        """行 j を歌っているとき、r 行前の行の右端の、歌っている行の右端からの距離（px）。r＝0 は 0"""
        if r == 0:
            return 0.0
        return r * self._page_gap + sum(self._page_w[j - k] for k in range(1, r + 1))

    @staticmethod
    def _page_progress(g, tau):
        """送られた行の薄れの進み q（0〜1）。送り（shift 秒）の間と fade が無い group は 0、送りが終わってから fade.sec 秒で 1 へ。
        濃さ（_page_alpha）・focus のぼけの半径・trace の跡の量は、すべてこの 1 つの進みから読む（同じ計算を書き直さない。T39）"""
        if g["to"] is None or (g["shift"] > 0 and tau < g["shift"]):
            return 0.0
        return min((tau - g["shift"]) / g["fade_sec"], 1.0)

    def _page_alpha(self, j, r, tau):
        """行 j を歌い始めて tau 秒後の、r 行前（r≥1）の行の不透明度。送り（shift 秒）の間は、前の状態 → dims、
        そのあと fade があれば dims → to を fade.sec 秒で。clear があれば、at 秒から sec 秒で 0 へ（位置はそのまま）"""
        g = self._page_of[j]
        T = g["shift"]
        if r == 1:
            a0 = 1.0
        else:
            a0 = self._page_alpha(j - 1, r - 1, self.plan[j]["start"] - self.plan[j - 1]["start"])
        d = g["dims"][r - 1]
        if T > 0 and tau < T:
            a = a0 + (d - a0) * (tau / T)
        else:
            a = d
            if g["to"] is not None:
                a = d + (g["to"][r - 1] - d) * self._page_progress(g, tau)
        cl = g["clear"]
        if cl is not None:
            t_abs = self.plan[j]["start"] + tau
            if t_abs >= cl["at"]:
                a *= max(0.0, 1.0 - (t_abs - cl["at"]) / cl["sec"])
        return a

    def _page_state(self, j, t):
        """行 j を歌っている時刻 t に、一緒に描く送られた行 [(行 p, 右へのずれ px, 不透明度)]。page の group に入らない行は空。
        送りは三次の減速（1−(1−u)^3）。送られる行は全部同じ量（前の行の幅＋gap）だけ動く。keep を越えた行は、out が fade なら送られながら 0 へ、
        slide なら薄れずに画面の外へ出きるまで。tau＝歌い始めてからの秒"""
        g = self._page_of.get(j)
        if g is None or j == 0:
            return []
        tau = max(t - self.plan[j]["start"], 0.0)
        T = g["shift"]
        u = 1.0 if (T <= 0 or tau >= T) else 1.0 - (1.0 - tau / T) ** 3
        D = self._page_gap + self._page_w[j - 1]
        cur = dict(self._page_list[j])
        out = []
        for p, r0 in [(j - 1, 0)] + list(self._page_list.get(j - 1, ())):
            dx0 = self._page_offset(j - 1, r0)
            if p in cur:
                out.append((p, dx0 + D * u - self._pull_px(p, t), self._page_alpha(j, cur[p], tau)))
            elif T > 0 and tau < T:
                a0 = self._page_alpha(j - 1, r0, self.plan[j]["start"] - self.plan[j - 1]["start"])
                if g["out"] == "fade":
                    a, dx = a0 * (1.0 - tau / T), dx0 + D * u - self._pull_px(p, t)
                else:
                    dx_end = max(dx0 + D, 1080.0 + self._page_w[p] - self._page_x + 2.0)
                    a, dx = a0, dx0 + (dx_end - dx0) * u - self._pull_px(p, t) * (1.0 - u)     # 画面の外へ出きるまでに、戻した分を無くす
                if a > 0.004:
                    out.append((p, dx, a))
        return out

    def _pull_px(self, p, t):
        """引き戻し（page.groups[].pull）。送られた行 p が時刻 t に左へ戻している量（px）。指定が無い行は 0"""
        pl = self._pulls.get(p)
        if pl is None:
            return 0.0
        u = min(max((t - pl["t0"]) / pl["sec"], 0.0), 1.0)
        return pl["px"] * u * u * (3.0 - 2.0 * u)

    def _page_enter(self, j, t):
        """行 j の歌っている行の不透明度の立ち上がり（group の enter。無ければ 1）"""
        g = self._page_of.get(j)
        en = g and g["enter"]
        if not en:
            return 1.0
        tau = t - self.plan[j]["start"]
        return min(max((tau - en["delay"]) / en["sec"], 0.0), 1.0)

    # --- 送られた行の focus（ぼけ）・trace（圧痕）。行の形の画像（V1）から作る（T39） ---

    def _last_state_t(self, p):
        """行 p の「最後の状態」の時刻（表示の終わりの 1 フレーム前）。残した列・送られた行・行の形の画像が、同じ時刻の字の状態を使う"""
        cp = self.plan[p]
        return cp["start"] + max(cp["end"] - cp["start"] - 1.0 / FPS, 0.0)

    def _fx_evict(self, j):
        """行 j を描くとき、j・j−1・j−2 以外の行の画像を捨てる（行ごとに捨てる。上限で全消しにしない。j は歌っている行の染み込み用）"""
        if self._fx_cache:
            for k in [k for k in self._fx_cache if k[1] not in (j, j - 1, j - 2)]:
                del self._fx_cache[k]

    def _sent_fx(self, j, p, t):
        """行 j を歌っている時刻 t に、送られた行 p に掛ける focus・trace。無ければ None。
        戻り値 (ぼけを使う, ぼけの半径 px, 跡の量, pad)。進み q は _page_progress の 1 つ。p が j−1 なら group(j) の指定で進み中、
        それより前の行（退場中）は group(j−1) の指定の最後の値のまま（跡は out が fade なら送りの 0.35 秒で、インクと同じ掛け率で消える）"""
        g = self._page_of.get(j)
        tau = t - self.plan[j]["start"]
        mult = 1.0
        kept = p != j - 1 and any(pp == p for pp, _r in self._page_list[j])      # keep 2：残された 2 行前（退場中ではない）。染み込みは送られた時刻から続く
        if p == j - 1:
            src, q = g, self._page_progress(g, tau)
        else:
            src = self._page_of.get(j - 1)
            if src is None:
                return None
            q = self._page_progress(src, self.plan[j]["start"] - self.plan[j - 1]["start"])
            if g["out"] == "fade" and g["shift"] > 0 and not kept:
                mult = max(1.0 - tau / g["shift"], 0.0)
        foc, trc, soak = src["focus"], src["trace"], src["soak"]
        if not foc and not trc and not soak:
            return None
        size = float(self.plan[p].get("vertical_size") or 0)
        r_px = round(foc["r_max"] * size * q * 10) / 10 if foc else 0.0
        amp = round(trc["amp"] * q * mult * 4) / 4 if trc else 0.0
        pad = int(3 * foc["r_max"] * size) + 6 if foc else 8
        sk = None
        if soak:
            # 染み込み。薄れが止まった時刻（送りの後 fade.sec 秒。fade が無い group は送りが終わった時刻）から soak.sec 秒で 0→1（戻らない）。
            # 退場中の行は、前の group の最後の値のまま（out が fade なら、インクと同じ掛け率で消える）
            if p == j - 1:
                tau_ = tau
            elif kept:
                tau_ = t - self.plan[p + 1]["start"]
            else:
                tau_ = self.plan[j]["start"] - self.plan[j - 1]["start"]
            stop = src["shift"] + (src["fade_sec"] or 0.0)
            u = min(max((tau_ - stop) / soak["sec"], 0.0), 1.0)
            sk = (round(u * SOAK_STAGES), soak, mult)
        return (bool(foc), r_px, amp, pad, sk)

    def _line_base(self, p, pad, steady=False):
        """行 p の最後の状態の字を 1 枚の RGBA にした画像と、その左上の画面の座標 (img, x0, y0)。描いた字そのものから作る
        （draw と同じ sprites.transformed・glyph_center。縦組みの約物も一致）。縁に pad を付ける。アンカーは dx＝0 のまま"""
        key = ("base", p, pad, steady)
        hit = self._fx_cache.get(key)
        if hit is not None:
            return hit
        o = self.cuts[p]
        cut = o.cut
        dur = cut["end"] - cut["start"]
        # steady＝歌っている行（動かない間の姿。最後の行は終わりで退場の動きに入るので、最後の状態ではなく表示の真ん中の姿を使う）
        tl = dur * 0.5 if steady else self._last_state_t(p) - cut["start"]
        items = []
        for g in o.glyphs:
            dx, dy, scale, angle, alpha, ct, cr = o.glyph_state(g, tl, dur)
            if alpha <= 0.02:
                continue
            im = self.sprites.transformed(g["key"], g["img"], scale, o.base_angle + angle + g["angle"], alpha, ct, cr)
            if im is None:
                continue
            gcx, gcy = o.glyph_center(g, scale, dx, dy)
            items.append((im, int(gcx - im.size[0] / 2), int(gcy - im.size[1] / 2)))
        if not items:
            hit = (Image.new("RGBA", (1, 1), (0, 0, 0, 0)), 0, 0)
        else:
            x0 = min(x for _im, x, _y in items) - pad
            y0 = min(y for _im, _x, y in items) - pad
            x1 = max(x + im.size[0] for im, x, _y in items) + pad
            y1 = max(y + im.size[1] for im, _x, y in items) + pad
            base = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            for im, x, y in items:
                base = Image.alpha_composite(base, _on_canvas(im, base.size, x - x0, y - y0))
            hit = (base, x0, y0)
        self._fx_cache[key] = hit
        return hit

    def _line_blur(self, p, pad, r):
        """行 p の画像をぼけの半径 r（px。0.1 刻みに丸め済み）でぼかした RGBA（premultiplied でぼかす）。r＝0 は元の画像"""
        base, x0, y0 = self._line_base(p, pad)
        if r <= 0:
            return base, x0, y0
        key = ("blur", p, pad, r)
        hit = self._fx_cache.get(key)
        if hit is None:
            hit = (base.convert("RGBa").filter(ImageFilter.GaussianBlur(r)).convert("RGBA"), x0, y0)
            self._fx_cache[key] = hit
        return hit

    def _line_relief(self, p):
        """行 p の浮き彫りの場（float32、h×w、値は ±1 以内、光は左上から）。字の形を半径 1.0 でぼかし、左上と右下へ 1px ずつずらした差
        （mv-motion の look.py の式。先行測定 §2-1 と同じ）。行ごとに 1 回"""
        key = ("relief", p)
        hit = self._fx_cache.get(key)
        if hit is None:
            base, x0, y0 = self._line_base(p, 8)
            b = np.asarray(base.getchannel("A").filter(ImageFilter.GaussianBlur(1.0))).astype(np.float32) / 255.0
            rel = np.roll(np.roll(b, -1, 0), -1, 1) - np.roll(np.roll(b, 1, 0), 1, 1)
            hit = (rel, x0, y0)
            self._fx_cache[key] = hit
        return hit

    def _draw_sent_fx(self, frame, p, dx, pa, fx, bg_cam):
        """送られた行 p を、行の形の画像から描く。先に跡（trace。紙の明暗の足し引き、色なし）、その上にインク（ぼけを使う group はぼかした画像、
        使わない group は今までの 1 字ずつの描き方）。dx は右へのずれ（int に丸める）"""
        use_focus, r_px, amp, pad, sk = fx
        W, H = VIDEO_SIZE
        xi = int(round(dx))
        if sk is not None and sk[0] > 0:
            # 染み込み（暈）。字の後ろ（インクの下）、跡の上。紙の色を、本文色へごく薄く寄せる
            self._draw_soak(frame, p, xi, sk[0], sk[1], sk[2])
        if amp >= 0.25:
            rel, x0, y0 = self._line_relief(p)
            bx0, by0 = max(x0 + xi, 0), max(y0, 0)
            bx1, by1 = min(x0 + xi + rel.shape[1], W), min(y0 + rel.shape[0], H)
            if bx1 > bx0 and by1 > by0:
                reg = np.asarray(frame.crop((bx0, by0, bx1, by1))).astype(np.float32)
                add = rel[by0 - y0:by1 - y0, bx0 - x0 - xi:bx1 - x0 - xi] * amp
                out = np.clip(np.rint(reg + add[..., None]), 0, 255).astype(np.uint8)
                frame.paste(Image.fromarray(out), (bx0, by0))
        if use_focus:
            a = round(pa * 100) / 100
            if a > 0.02:
                img, x0, y0 = self._line_blur(p, pad, r_px)
                if a < 1.0:
                    img = img.copy()
                    img.putalpha(img.getchannel("A").point(lambda v: int(v * a)))
                frame.paste(img, (x0 + xi, y0), img)
        else:
            self.cuts[p].draw(frame, self._last_state_t(p), self.sprites, bg_cam, dim=pa, dx=dx, alpha_step=100)

    # --- 染み込み（soak。T39 回2）：字の周りに、紙に吸われたインクの暈が時間とともに広がり、戻らない。紙の地（明るい地）でだけ ---

    def _setup_soak(self):
        """歌っている行の soak（行の項目）の検査。止める：暗い地（暈が光に見える）／karaoke・下敷き・overlay・glow の行（描き方が違う）／
        page・stack で送られる行（送られると暈が消えて跳ぶ。送られる行の染み込みは page.groups[].soak で書く）"""
        from look import LookError

        import look as look_mod
        members = set()
        for g in (self._dir.get("page") or {}).get("groups", ()):
            a, b = g["lines"]
            members |= {self.pos_of_line[k] for k in range(a - 1, b + 1)}
        for i_, c in enumerate(self.plan):
            if c.get("stack_group") is not None:
                members.add(i_)
        for j, c in enumerate(self.plan):
            sk = c.get("soak")
            if not sk:
                continue
            o = self.cuts[j]
            if not look_mod.is_light_palette(self.theme["palettes"][c["bg"]]):
                raise LookError(f"行{c['index']}：地が暗い配色なので、soak（染み込み）は使えません（暗い地では暈が光に見える＝「明るく開かない」に当たる。紙の地でだけ成り立つ）")
            if o.karaoke or o.under is not None or o.overlay is not None or o.glow is not None:
                raise LookError(f"行{c['index']}：karaoke／下敷き／overlay／glow を持つ行には soak を書けません（行の形の画像から描くので、描き方が違う）")
            if j in members:
                raise LookError(f"行{c['index']}：soak を書いた行が page／stack の送られる行に入っています。送られると暈が消えて跳ぶので止めました"
                                f"（送られた行の染み込みは page.groups[].soak で書きます）")
            self._soak_sung[j] = sk

    def _soak_stage(self, p, k, spec, steady=False):
        """行 p の染み込みの k 段目（1〜SOAK_STAGES）の暈。L 画像と左上の画面の座標 (img, x0, y0)。字の形を 2px 太らせ（MaxFilter 5）、
        半径 r_max×k/段数 でぼかし、最大が opacity×k/段数 になるよう正規化する（glow と同じ正規化。不透明度も段とともに 0 から立ち上げる＝
        最初の段で輪郭が急に太らない）。段は最初に必要になった時に 1 回だけ作ってキャッシュする（補間しない）。色は貼るときに付ける"""
        key = ("soak", p, k, spec["r_max"], spec["opacity"], steady)
        hit = self._fx_cache.get(key)
        if hit is None:
            pad = int(3 * spec["r_max"]) + 8
            base, x0, y0 = self._line_base(p, pad, steady)
            q = k / SOAK_STAGES
            a = base.getchannel("A").filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(max(spec["r_max"] * q, 0.3)))
            arr = np.asarray(a, dtype=np.float32)
            peak = float(arr.max())
            out = np.rint(arr / peak * spec["opacity"] * q * 255.0).astype(np.uint8) if peak > 0 else np.zeros_like(arr, dtype=np.uint8)
            hit = (Image.fromarray(out), x0, y0)
            self._fx_cache[key] = hit
        return hit

    def _draw_soak(self, frame, p, xi, k, spec, mult=1.0, steady=False):
        """行 p の染み込みの暈を、段 k で描く（xi＝右へのずれ px。mult＝退場中の掛け率）。色は行の本文色"""
        img, x0, y0 = self._soak_stage(p, k, spec, steady)
        if mult < 1.0:
            img = img.point(lambda v: int(v * mult))
        frame.paste(_hex(self.cuts[p].colors[0]), (x0 + xi, y0), img)

    def _draw_soak_sung(self, frame, j, t):
        """歌っている行 j の染み込み。行の開始から from 秒たってから sec 秒かけて 0→1（戻らない）。字（読み字）の後ろに描く"""
        sk = self._soak_sung.get(j)
        if not sk:
            return
        self._fx_evict(j)
        u = min(max((t - self.plan[j]["start"] - sk["from"]) / sk["sec"], 0.0), 1.0)
        k = round(u * SOAK_STAGES)
        if k > 0:
            self._draw_soak(frame, j, 0, k, sk, steady=True)

    def _screen_rect(self, o, with_layers=False):
        """カットの文字の外接矩形（アンカーを足した画面の座標）。回転（diagonal 等）は両向きの角を取って広いほうを採る。
        with_layers＝True は、構図の原理の面・格子・区画も含める（点の層・カウンターが避ける範囲。余白の検査は字だけで見るので既定は含めない）"""
        x0, y0, x1, y1 = o._bounds()
        for L in ((list(o.layers) + list(o.treat_layers)) if with_layers else ()):
            x0, y0 = min(x0, L["cx"] - L["w"] / 2), min(y0, L["cy"] - L["h"] / 2)
            x1, y1 = max(x1, L["cx"] + L["w"] / 2), max(y1, L["cy"] + L["h"] / 2)
        ax, ay = o.anchor
        if not o.base_angle:
            return ax + x0, ay + y0, ax + x1, ay + y1
        rad = math.radians(abs(o.base_angle))
        c, s_ = math.cos(rad), math.sin(rad)
        xs, ys = [], []
        for sg in (1, -1):
            for px in (x0, x1):
                for py in (y0, y1):
                    xs.append(ax + px * c - sg * py * s_)
                    ys.append(ay + sg * px * s_ + py * c)
        return min(xs), min(ys), max(xs), max(ys)

    def _resolve_impact_zoom(self):
        """余白の検査（direction のある曲）と、slam（impact のあるカット）の寄りの上限の検査。
        上限 z ＝ min(448 ÷ max(540−x0, x1−540), 890 ÷ max(960−y0, y1−960)) − 1
        （448 ＝ 540 − 左右の余白 92、890 ＝ 960 − 上下の余白 70。座標は着地後の外接矩形に anchor を足した画面の座標）。
        画面の揺れは分子から、字の揺れは分母（寄りの内側）から引く（(448 − 画面の揺れ) ÷ (… ＋ 字の揺れ)）。slam の行は組む時点で寄りと揺れの分を残してあるので、
        上限は段階の値以上になる。寄りは段階の値のまま使う（頭打ち・引き下げはしない）。
        上限が段階の値を下回ったら、組み方の誤りとして止める。結果は self.impact_zoom[カット番号]"""
        from look import LookError

        W, H = VIDEO_SIZE
        strict = bool(getattr(self, "_strict", False))
        zoom = {}
        for c, o in zip(self.plan, self.cuts):
            if not o.glyphs:
                continue
            X0, Y0, X1, Y1 = self._screen_rect(o)
            iv = c.get("impact_vals")
            z = float(iv["zoom"]) if iv else 0.0
            sh = float(iv["screen_shake_px"]) if iv else 0.0
            gs = float(iv.get("glyph_shake_px", 0)) if iv else 0.0
            if strict:
                # 左右の余白 92px（着地後の静止時）。寄りと揺れを含めた最大の瞬間は、下の slam の検査で見る
                m = min(X0, W - X1)
                if m < SIDE_MARGIN - 1e-6:
                    raise LookError(f"行{c['index']}: 文字の外接矩形の左右の余白が {m:.2f}px で、{SIDE_MARGIN}px を割ります"
                                    f"（左 {X0:.2f}px・右 {W - X1:.2f}px）。構図・max_px・break_after を見直してください。黙って縮めず止めました{self._align_hint(o)}")
            if not iv:
                continue
            hx = max(W / 2 - X0, X1 - W / 2)
            hy = max(H / 2 - Y0, Y1 - H / 2)
            cap = min((W / 2 - SIDE_MARGIN - sh) / max(hx + gs, 1.0), (H / 2 - VERTICAL_MARGIN - sh) / max(hy + gs, 1.0)) - 1.0
            if cap < z - 1e-9:
                raise LookError(f"行{c['index']}: 衝撃 {c['impact']} の寄り {z} に対し、外接矩形から出る寄りの上限が {cap:.4f} です"
                                f"（左右の余白 {SIDE_MARGIN}px・上下 70px・画面の揺れ {sh:g}px・字の揺れ {gs:g}px を守る）。slam の行は寄りと揺れの分を残して"
                                f"組むはずなので、組み方の誤りです。寄りを 0 に丸めず止めました")
            zoom[c["index"]] = z
            self.impact_cap[c["index"]] = cap
        self.impact_zoom = zoom

    def _entry_frames(self, c):
        """slam（impact のあるカット）の入りで、描かれるフレーム（30fps の格子で p ≧ 0 になった最初から、入りの終わり p ＜ E まで）。
        [(番号（描かれた最初が 1）, 時刻, p)]。行の開始は格子に乗らないので、p は 0 から始まるとは限らない"""
        iv = c["impact_vals"]
        LF = iv["land_frames"]
        E = ENTRANCE_FRAMES.get("slam", 6)
        lead = (c["land"] - c["start"]) * FPS - LF
        out = []
        n = int(math.ceil((c["start"] - 0.2) * FPS - 1e-9))
        while True:
            t = n / FPS
            p = (t - c["start"]) * FPS - lead
            if p >= E:
                break
            if p >= -IMPACT_P_EPS:
                out.append((len(out) + 1, t, max(p, 0.0)))
            n += 1
        return out

    def _entry_rect(self, o, c, t):
        """入りのフレームの、字ごとの拡大・字の揺れ・画面全体の寄り・画面の揺れを入れた外接矩形（画面の座標）。
        字の矩形は _Cut.glyph_box（draw と同じ置き方）、画面全体の寄り・揺れは _screen_zoom と _foreground の変換と同じ式"""
        W, H = VIDEO_SIZE
        tl = t - c["start"]
        dur = c["end"] - c["start"]
        boxes = [b for b in (o.glyph_box(g, tl, dur) for g in o.glyphs) if b is not None]
        if not boxes:
            return None
        x0, x1 = min(b[0] for b in boxes), max(b[2] for b in boxes)
        y0, y1 = min(b[1] for b in boxes), max(b[3] for b in boxes)
        return self._screen_box(t, (x0, y0, x1, y1))     # draw 後の画面全体のカメラ（frame_at の transform と同じ行列。S2-E5）

    def still_frame(self, t, safe_overlay=False):
        """静止画用のフレーム。safe_overlay＝True なら安全域（direction の safe_area）の枠を細い線で重ねる（静止画だけ。mp4 には描かない）"""
        fr = self.frame_at(t)
        if safe_overlay:
            from look import LookError

            sa = self._dir.get("safe_area") if self.themed else None
            if not sa:
                raise LookError("--safe-overlay には、direction の safe_area が要ります")
            fr = fr.copy()
            d = ImageDraw.Draw(fr)
            W, H = VIDEO_SIZE
            L, R, T, B = sa["left"], sa["right"], sa["top"], sa["bottom"]
            col = (255, 60, 60)
            c = sa.get("corner")
            pts = [(L, T), (W - R, T), (W - R, c["y_from"]), (c["x_max"], c["y_from"]), (c["x_max"], B), (L, B), (L, T)] if c else \
                  [(L, T), (W - R, T), (W - R, B), (L, B), (L, T)]
            d.line(pts, fill=col, width=3)
        return fr

    @staticmethod
    def _screen_zoom(g_zoom, sx, sy):
        """画面全体の実際の寄りの倍率。揺れで端が見えないよう、揺れの分を寄りに足す（_foreground と _entry_rect の共通の式）"""
        return max(g_zoom, 1.0 + 2 * max(abs(sx), abs(sy)) / VIDEO_SIZE[0])

    def _check_entry_margins(self):
        """検査（止める）：叩く行の入りで、描かれる3フレーム目以降の外接矩形が左右 92px・上下 70px を割らない。
        入りの最初の2フレームは除く（動き §10-3・裁定10）。着地以後の静止・寄りは _resolve_impact_zoom が見ている。
        結果は self.entry_log[行] = [(フレーム番号, 時刻, p, 左右の余白, 上下の余白)]（look_report 用）"""
        from look import LookError

        W, H = VIDEO_SIZE
        for c, o in zip(self.plan, self.cuts):
            if not c.get("impact_vals") or not o.glyphs:
                continue
            log = []
            for k, t, p in self._entry_frames(c):
                r = self._entry_rect(o, c, t)
                if r is None:
                    continue
                mx, my = min(r[0], W - r[2]), min(r[1], H - r[3])
                log.append((k, round(t, 4), round(p, 3), round(mx, 2), round(my, 2)))
                if k >= 3 and (mx < SIDE_MARGIN - 1e-6 or my < VERTICAL_MARGIN - 1e-6):
                    raise LookError(f"行{c['index']}: 入りの{k}フレーム目（{t:.3f}秒、p={p:.2f}）の外接矩形の余白が"
                                    f"左右 {mx:.1f}px・上下 {my:.1f}px で、左右 {SIDE_MARGIN}px・上下 {VERTICAL_MARGIN}px を割ります"
                                    f"（入りの最初の2フレームは除く）。max_px・衝撃の段階（overshoot・ease・land_frames）を見直してください{self._align_hint(o)}")
            self.entry_log[c["index"]] = log

    # --- 表示区間（見え始め・表示の終わり）。direction のある曲だけ。無い曲は従来どおり（見え始め＝開始、表示の終わり＝end） ---

    def _cut_opacity(self, j, t):
        """カット j を時刻 t に描いたときの、文字の不透明度の最大（描かない・文字が無い＝0。decor だけのカットは 1）。
        字ごとの値は _Cut.glyph_opacity（draw が重ねる不透明度と同じ）"""
        o, c = self.cuts[j], self.plan[j]
        if not o.glyphs:
            return 1.0
        tl = t - c["start"]
        dur = c["end"] - c["start"]
        if tl < -0.2 or tl > dur:
            return 0.0
        vals = [o.glyph_opacity(g, tl, dur) for g in o.glyphs]
        return max([v for v in vals if v > 0.02] + [0.0])

    def _compute_shown(self):
        """見え始め（不透明度の最大が 0.5 以上になる最初の 30fps のフレーム）と、表示の終わり。
        入れ替わり（前の行の終わり ≧ 次の行の開始）の境目では、前の行を次の行の見え始めまで延ばす（延ばした間は、
        前の行が最後に描かれた状態のまま止める）。self.seen_at／shown_until／handoff（次の行へ替わる時刻）／frozen_t（止める時刻）"""
        n = len(self.plan)
        self.seen_at = [c["start"] for c in self.plan]
        self.shown_until = [c["end"] for c in self.plan]
        self.handoff = [c["start"] for c in self.plan]
        self.frozen_t = {}
        self.extended = {}
        self._shown_by_row = {}
        self._switch_starts = list(self.starts)
        if not getattr(self, "_strict", False):
            return
        for j, c in enumerate(self.plan):
            k0 = int(math.ceil(c["start"] * FPS - 1e-9))
            for k in range(k0, k0 + 90):
                if self._cut_opacity(j, k / FPS) >= 0.5:
                    self.seen_at[j] = k / FPS
                    break
        for j in range(n - 1):
            c, nx = self.plan[j], self.plan[j + 1]
            # つなぎを置いた境目は、前の行の終わりが次の行の開始より TRANS_GAP_SEC 未満だけ早くても（空きがあっても）入れ替わりと同じに延ばす。
            # 延ばさないと、前の行が空きのあいだ消え、つなぎの始まりで A として1フレーム戻る（瞬き）
            gap_trans = bool(nx.get("trans")) and 0 < nx["start"] - c["end"] < TRANS_GAP_SEC
            # 面・格子・区画（構図の原理）を持つ行も同じ：小さな空きのあいだ面だけが消えて戻ると、画面の広い面が瞬きになる（退場は apply_direction が swap にしてある）
            # 「面を持つか」の答えは _has_layers（kinetic_layout.has_layers）の1か所。apply_direction が退場を swap にする条件と同じ関数
            gap_face = (_has_layers(c) or _has_layers(nx)) and 0 < nx["start"] - c["end"] < TRANS_GAP_SEC
            if c["end"] >= nx["start"] - 1e-6 or gap_trans or gap_face:
                self.handoff[j + 1] = self.seen_at[j + 1]
                self.shown_until[j] = self.seen_at[j + 1]
                self.frozen_t[j] = min(c["end"], nx["start"])
                # 延ばしたフレーム数（境目ごと。前の行が余分に描かれる 30fps の格子のフレームの数。格子のフレームを含まないほどの延びは 0）
                self.extended[j] = (int(math.ceil(self.seen_at[j + 1] * FPS - 1e-9)) - int(math.ceil(nx["start"] * FPS - 1e-9)))
        self._shown_by_row = {c["index"]: self.shown_until[j] for j, c in enumerate(self.plan)}
        run = float("-inf")
        for j, h in enumerate(self.handoff):
            run = max(run, h)
            self._switch_starts[j] = run

    def _switch_index(self, t):
        """時刻 t の背景・本文色の元になる行（番号は 0 始まり）。切り替えのフレーム（handoff ＝ 次の行が実際に描かれる最初のフレーム）で
        次の行へ替わる。direction の無い曲は handoff ＝ 開始なので、従来の「開始で替わる」と同じ（動き §10-8 ①）"""
        return max(bisect.bisect_right(self._switch_starts, t) - 1, 0)

    def _check_no_blank_frames(self, ink=False):
        """検査（止める）：どれかのカットの [開始, 表示の終わり) に入る 30fps のフレームで、描かれる文字の不透明度の最大が 0.02 未満のものが
        あれば止める。除くのは、隙間（前の行の表示の終わり ＜ 次の行の開始）の後の最初の1フレームだけ。設計の空白（隙間・間奏・アウトロ）は
        表示区間の外なので除かれる。結果は self.blank_frames（[(時刻, 前の行, 次の行)]。除いたものは含めない）

        ink=True（S2-E3。写し・送った行・stack の層ができた後に呼ぶ2回目）：不透明度は 0.02 以上だが、W6 の窓・切り・window・mask で
        字の画素が1つも残らず（_cut_ink_opacity）、ほかに写し・送った行・stack の字も無いコマを、同じ門で止める。1回目で止まったコマは見ない"""
        from look import LookError

        if not ink:
            self.blank_frames = []
            self.blank_motion_frames = []
        bad = []
        end = max(c["end"] for c in self.plan)
        firsts = {}
        for j, c in enumerate(self.plan):
            if j == 0 or self.plan[j - 1]["end"] < c["start"] - 1e-6:
                firsts[int(math.ceil(c["start"] * FPS - 1e-9))] = j     # 隙間の後の最初の1フレーム
        for k in range(int(end * FPS) + 1):
            t = k / FPS
            idx = bisect.bisect_right(self.starts, t) - 1
            if idx < 0:
                continue
            inside = any(self.plan[j]["start"] <= t < self.shown_until[j] or (j == idx and self.plan[j]["start"] <= t < self.plan[j]["end"])
                         for j in (idx - 1, idx) if j >= 0)
            if not inside:
                continue
            act = self._active(t)
            mx = max([self._cut_opacity(j, self._cut_time(j, t)) for j in act] + [0.0])
            if ink:
                if mx < 0.02:
                    continue                                    # 1回目の検査が見たコマ
                mx = max([self._cut_ink_opacity(j, self._cut_time(j, t)) for j in act] + [0.0])
                if mx >= 0.02 or self._other_ink(act, t):
                    continue
            if mx < 0.02 and firsts.get(k) is None and any(
                    self.cuts[j].mot is not None and self.cuts[j].mot.blank_ok(self._cut_time(j, t) - self.plan[j]["start"], self.plan[j]["end"] - self.plan[j]["start"], marks_blank=bool(self._dir.get("blank_marks")))
                    for j in act):
                self.blank_motion_frames.append(t)       # W6 の動きが意図して空にしたフレーム（除く。look_report に数を出す）
                continue
            if mx < 0.02 and firsts.get(k) is None:
                prev = self.plan[idx - 1]["index"] if idx > 0 else None
                bad.append((t, prev, self.plan[idx]["index"]))
        self.blank_frames = (self.blank_frames + bad) if ink else bad
        if bad:
            lines = [f"{t:.3f}秒（前の行 {a}・次の行 {b}）" for t, a, b in bad[:8]]
            raise LookError(f"文字が1つも描かれないフレームが {len(bad)} 個あります（表示区間の中。隙間の後の最初の1フレームは除く）。止めました：\n  "
                            + "\n  ".join(lines)
                            + ("\n  （字は不透明ですが、窓・切り・mask で隠れて画素が残らないコマです）" if ink else ""))

    def _other_ink(self, act, t):
        """行 act の字のほかに、そのコマで描かれる字があるか：送った行の写し（page.axis: up）・送られた行（page）・残した列（stack）。描く側（draw）と同じ表を見る"""
        for j in act:
            if self._stack_prev.get(j):
                return True
            for rec in self._up_of.get(j, ()):
                if self.handoff[j] - 1e-9 <= t < rec["until"]:
                    return True
            if self._page_of and any(a > 0.004 for _p, _dx, a in self._page_state(j, t)):
                return True
        return False

    def _cut_ink_opacity(self, j, t):
        """空白の検査（_check_no_blank_frames）だけが使う。_cut_opacity と同じ値だが、W6 の動きを持つカットは、窓（window）・切り（clipx・clipy）・
        多角形の窓（mask）で字の画素が1つも残らないコマを 0 とする（描く側と同じ glyph_parts・_masked_layer を通る＝kinetic_motion_rt.ink_drawn）。
        見え始め（seen_at）の判定は _cut_opacity のまま（変えると全曲の切り替えのコマが動く）"""
        v = self._cut_opacity(j, t)
        o, c = self.cuts[j], self.plan[j]
        if v < 0.02 or o.mot is None or not o.glyphs:
            return v
        tl, dur = t - c["start"], c["end"] - c["start"]
        gis = [gi for gi, g in enumerate(o.glyphs) if o.glyph_opacity(g, tl, dur) > 0.02]
        return v if kinetic_motion_rt.ink_drawn(o, o._shared, tl, dur, gis) else 0.0

    def _cut_time(self, j, t):
        """カット j を描く時刻。延ばした間（次の行の見え始めまで）は、最後に描かれた状態で止める"""
        ft = self.frozen_t.get(j)
        return t if ft is None else min(t, ft)

    # --- カウンター（外の層）と、段3後半の検査 ---

    def _setup_counter(self, look, beats):
        """direction に counter があるときだけ、カウンターの時間軸を作る（プランの counter・単語の開始・beats・テーマの部品だけから決まる）"""
        import look as look_mod
        from look import LookError

        if not self._dir.get("counter"):
            return
        cfg = (self.theme.get("parts") or {}).get("counter")
        if cfg is None or "palette" not in cfg or not cfg.get("slots"):
            raise LookError("direction に counter がありますが、テーマの parts.counter に palette・slots がありません")
        switch = {c["index"]: self.handoff[j] for j, c in enumerate(self.plan)}   # 切り替えのフレーム（割れの始まり）
        self.counter = kinetic_fx.Counter(self.plan, self._dir["counter"], beats, cfg, switch=switch, plan_all=self.plan_all)
        ref = self._fonts.get(cfg["role"])
        if ref is None:
            raise LookError(f"parts.counter.role '{cfg['role']}' の書体が解決されていません")
        font = self.sprites.fonts.get(look_mod.FontRef(ref["path"], ref["index"]), int(cfg["px"]))
        self.counter.attach_font(font, self.theme["palettes"][cfg["palette"]]["accent"])
        self._counter_margin = float(cfg.get("avoid_px", 24))
        self._compute_cut_rects()

    def _compute_cut_rects(self):
        """文字の外接矩形（着地後の大きさ × (1 ＋ 寄り)）。**余白なし**だけを持つ（clip＝割れの片を描かない範囲）。
        カウンターは自分の余白（avoid_px）を足して置き場を判定する（_counter_rects）。点の層（読み字の周りの空け）は余白なしをそのまま読む。
        同じ辞書を余白違いで上書きしない（点の層を足すとカウンターの余白が 0 になった。T35 R0-2）"""
        W, H = VIDEO_SIZE
        for j, (c, o) in enumerate(zip(self.plan, self.cuts)):
            if not o.glyphs:
                continue
            X0, Y0, X1, Y1 = self._screen_rect(o, with_layers=True)
            up, down = carry_extent(c)     # carry で動く範囲を含める（含めないと、動いた先で点が読み字に重なる。T35 C1）
            Y0, Y1 = Y0 - up, Y1 + down
            z = 1.0 + self.impact_zoom.get(c["index"], 0.0)
            clip = (W / 2 + (X0 - W / 2) * z, H / 2 + (Y0 - H / 2) * z, W / 2 + (X1 - W / 2) * z, H / 2 + (Y1 - H / 2) * z)
            self._cut_rects[j] = clip

    def _glyph_pixels(self, j):
        """行 j の読み字が落ち着いた位置での、字の画素（画面の座標。(M, 2)）。shape の glyph（字の形に粒が集まる）の行き先。
        字の中心・大きさ・向きは draw と同じ式（glyph_state・glyph_center）、画素は字の画像の不透明な所（アルファ 128 超）"""
        o, c = self.cuts[j], self.plan[j]
        dur = c["end"] - c["start"]
        tl = min(1.0, dur * 0.5)
        out = []
        for g in o.glyphs:
            dx, dy, scale, angle, alpha, _ct, _cr = o.glyph_state(g, tl, dur)
            cx, cy = o.glyph_center(g, scale, dx, dy)
            a = np.asarray(g["img"].getchannel("A") if "A" in g["img"].getbands() else g["img"].convert("L"))
            ys, xs = np.nonzero(a > 128)
            if len(xs) == 0:
                continue
            h_, w_ = a.shape
            u = (xs - w_ / 2.0) * scale
            v = (ys - h_ / 2.0) * scale
            tr = math.radians(o.base_angle + angle + g["angle"])
            out.append(np.stack([cx + u * math.cos(tr) - v * math.sin(tr), cy + u * math.sin(tr) + v * math.cos(tr)], axis=1))
        return np.concatenate(out) if out else np.zeros((0, 2))

    def _stack_end(self, j):
        """残した列（stack）を保つ区間の終わり（clear_at_line の行の開始）。積んだ行でなければ None"""
        c = self.plan[j]
        if c.get("stack_group") is None:
            return None
        if c["stack_clear_line"] == "end":
            return self._song_end()          # 曲の終わりまで（U2）
        return self.plan_all[c["stack_clear_line"] - 1]["start"]       # 行番号で引く（全行）

    def _song_end(self):
        """曲の長さ（秒）。描画器の duration → look の duration の順。無ければ None"""
        d = self.duration or self._look_duration
        return None if d is None else float(d)

    def _counter_rects(self, t):
        """t に出ている文字の外接矩形（余白込み・余白なし）。slam の入りの拡大中は含めない（読ませる時間ではない）"""
        avoid, clip = [], []
        m = self._counter_margin
        for j, b in self._cut_rects.items():
            c = self.plan[j]
            if c["start"] <= t <= max(c["end"], self.shown_until[j], self._stack_end(j) or 0.0):   # 延ばした間（次の行の見え始めまで）の前の行も含める
                avoid.append((b[0] - m, b[1] - m, b[2] + m, b[3] + m))
                clip.append(b)
        return avoid, clip

    # --- 点の層（direction の points。読み字の下に敷く） ---

    def _up_copy_box(self, j, rec, zoom=True):
        """送った行の写し（self._up_of[j] の rec）の箱（画面の座標。カメラの前）：最後の状態の glyph_box（with_motion）＋overlay_boxes の外接を、
        歌っている行 j の寄り（impact_zoom。_compute_cut_rects が行の箱に当てるのと同じ式）で画面の中心から拡大。字が無ければ None（S2-D0a。点の層の空けに足す）"""
        W, H = VIDEO_SIZE
        oc, cp = rec["cut"], self.plan[rec["p"]]
        dur_p = cp["end"] - cp["start"]
        t_ = self._last_state_t(rec["p"]) - cp["start"]
        boxes = [b_ for b_ in (oc.glyph_box(g, t_, dur_p, with_motion=True) for g in oc.glyphs) if b_ is not None]
        if not boxes:
            return None
        boxes += oc.overlay_boxes(t_, dur_p)
        z = 1.0 + self.impact_zoom.get(self.plan[j]["index"], 0.0) if zoom else 1.0      # zoom=False：カメラの前の座標（S2-D0b の門②。退場する字の箱と同じ座標で比べる）
        x0, y0, x1, y1 = min(b_[0] for b_ in boxes), min(b_[1] for b_ in boxes), max(b_[2] for b_ in boxes), max(b_[3] for b_ in boxes)
        return (W / 2 + (x0 - W / 2) * z, H / 2 + (y0 - H / 2) * z, W / 2 + (x1 - W / 2) * z, H / 2 + (y1 - H / 2) * z)

    def _setup_points(self, look, beats):
        """direction の points から PointLayer を作る。区間は resolve_span（表示の終わり込み）、字は実行時にプランの行から取る
        （direction・コードに歌詞を書かない）。読み字の周りの空けは _compute_cut_rects の外接矩形から"""
        import look as look_mod
        from look import LookError

        self._compute_cut_rects()
        shown = [self._shown_end(c) for c in self.plan]                 # 字幕に出す行の並び
        shown_all = [self._shown_end(c) for c in self.plan_all]         # 全行の並び（hidden の行は表示の終わり＝開始）。resolve_span が plan と同じ添字で読む
        duration = self.duration or look.get("duration")
        self.point_sprites = kinetic_points.PointSprites(self.sprites.fonts)
        n_alpha = len(self.plan_all)
        for i, sp in enumerate(self._dir["points"]):
            where = f"points[{i}]"
            span = sp["span"]
            t0, t1 = resolve_span(self.plan_all, span, duration, where=where, shown=shown_all)
            if t1 <= t0:
                raise LookError(f"direction: {where} の区間が空です（{t0:.2f}〜{t1:.2f}秒）")
            rows = [j for j, c in enumerate(self.plan) if frame_overlap(c["start"], shown[j], t0, t1) > 0]
            src = sp.get("source", "line")
            flats = ["".join(c["rows"]) for c in self.plan]
            if isinstance(src, dict):
                k = src["key"]
                if k["line"] > n_alpha:
                    raise LookError(f"direction: {where}.source.key.line が行数（{n_alpha}）を超えています")
                text = kinetic_points.source_chars("".join(self.plan_all[k["line"] - 1]["rows"])[k["from"]:k["from"] + k["len"]])   # 行番号で引く（hidden の行は検証で止まる）
                variants = [(0.0, text)]
            elif src == "section":
                name = span.get("section") or (self.plan[rows[0]].get("section") if rows else None)
                text = "".join(kinetic_points.source_chars(flats[j]) for j, c in enumerate(self.plan) if c.get("section") == name)
                variants = [(0.0, text)]
            else:
                if not rows:
                    before = [j for j, c in enumerate(self.plan) if c["start"] <= t0]
                    rows_src = [before[-1]] if before else [0]
                else:
                    rows_src = rows
                variants = [(self.plan[j]["start"], kinetic_points.source_chars(flats[j])) for j in rows_src]
                variants = [(a, tx) if tx else (a, "・") for a, tx in variants]
                if any(tx == "・" for _a, tx in variants):
                    raise LookError(f"direction: {where}（source: line）の行に、点に使える字（文字・数字）がありません")
            if not variants[0][1]:
                raise LookError(f"direction: {where} の source から点に使う字が取れません（空白・約物だけ）")
            rects = []
            for j in range(len(self.plan)):
                if j not in self._cut_rects or self.plan[j]["start"] > t1 + 1.0 or shown[j] < t0 - 1.0:
                    continue
                te = max(self.plan[j]["end"], shown[j])
                if self._stack_end(j) is not None:      # 残した列（stack）は clear_at_line の行の開始まで空けを保つ
                    te = max(te, self._stack_end(j))
                rects.append({"ts": self.plan[j]["start"], "te": te, "line": self.plan[j]["index"],
                              "box": self._cut_rects[j], "h": float(self.cuts[j].size),
                              "cap": float(self.plan[j].get("clear_cap", kinetic_points.CLEAR_OPACITY))})
                sh_ = sp.get("shape") or {}
                if sh_.get("glyph") and sh_.get("around") == self.plan[j]["index"]:
                    rects[-1]["glyph_px"] = self._glyph_pixels(j)     # 字の形に集まる粒の行き先（読み字の画素）
            # S2-D0a：上へ送る page の写し（動かない）の箱を空けに足す。区間（t0−1.0〜t1+1.0）に掛からない写しは足さない。_up_of が空（page の無い曲・axis: "x"）なら何も足さない
            for j_, recs_ in sorted(self._up_of.items()):
                for rec_ in recs_:
                    ts_, te_ = self.handoff[j_], rec_["until"]
                    if ts_ > t1 + 1.0 or te_ < t0 - 1.0:
                        continue
                    box_ = self._up_copy_box(j_, rec_)
                    if box_ is None:
                        continue
                    rects.append({"ts": ts_, "te": te_, "line": self.plan[rec_["p"]]["index"], "box": box_, "h": float(rec_["cut"].size),
                                  "cap": min(float(self.plan[rec_["p"]].get("clear_cap", kinetic_points.CLEAR_OPACITY)),
                                             float((self._dir.get("page") or {}).get("copy_clear_cap", kinetic_points.CLEAR_OPACITY))),
                                  "copy": True, "p_pos": rec_["p"], "j_pos": j_})
            anchor = None
            if rows and rows[0] in self._cut_rects:
                b = self._cut_rects[rows[0]]
                anchor = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            elif not rows and sp.get("kind") == "shape" and sp.get("from") == "line":
                # 区間に重なる行が無いとき、出発点は直前の行（区間の頭より前に始まった最後の行。source: line の字を取る選び方と同じ）の読み字の中心（T35 R10）
                prev_rows = [j for j, c in enumerate(self.plan) if c["start"] <= t0 and j in self._cut_rects]
                if prev_rows:
                    b = self._cut_rects[prev_rows[-1]]
                    anchor = ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
            # track の at_line・at_time を、区間の頭からの秒に直す（ここ1か所。直した後の秒で check_track を掛ける。T35 U3）
            sp, _resolved = kinetic_points.resolve_track(sp, sp["kind"], [c["start"] for c in self.plan_all], t0, where)
            layer = kinetic_points.PointLayer(sp, i, t0, t1, variants, rects, beats=beats, anchor=anchor)
            if sp["kind"] in ("tsubu", "tate_line"):
                # 踏み込み（step）の着地で、流れの線と粒を一拍だけ下へ押す。step の行が無ければ空（何も変わらない）
                layer.push_events = [(c["step_at"] + STEP_ZOOM_DELAY, float(STEP_LEVELS[c["step"]]["push"])) for c in self.plan if c.get("step")]
            role = sp.get("role") or ("tsubu" if "tsubu" in self.theme["fonts"] else self.theme.get("default_role"))
            ref = self._fonts.get(role)
            if ref is None:
                raise LookError(f"direction: {where} の書体の役 '{role}' が解決されていません")
            fspec = self.theme["fonts"][role]
            if (fspec.get("family"), fspec.get("style")) in kinetic_points.LIGHT_BAD_FONTS and any(
                    look_mod.is_light_palette(self.theme["palettes"][self.plan[j]["bg"]]) for j in rows):
                raise LookError(f"direction: {where}：白地（明るい地）の粒・線・形に使えない書体です（{fspec.get('family')} {fspec.get('style')}。"
                                f"字が黒い塊になる。書体配色カタログ §6）")
            self.points.append({"layer": layer, "font_ref": look_mod.FontRef(ref["path"], ref["index"]), "role": role,
                                "rows": rows, "t0": t0, "t1": t1})

    def _check_points(self):
        """点の層の検査（止める）：①読み字の大きさ（60px 以上・点の最大の字の 1.5 倍以上）と、各行に読み字があること ②1フレームの字数の上限
        ③solo の行・間奏の区間との重なり ④読み字の比（空けの範囲に点を重ねた最悪の背景で 4.5 以上） ⑤全フレームの走査（_scan_points）：
        空けの範囲の被覆（重なりを含めた画素。頭打ちの後の値なので、コードが正しければ上限を超えない＝自己確認であって独立の測定ではない。
        独立の測定は書き出したフレームの画素からの逆算）、字数の上限（実際に描く字数）"""
        import look as look_mod
        from look import LookError

        P = kinetic_points
        self._points_contrast = {}
        for pt in self.points:
            L = pt["layer"]
            for j in pt["rows"]:
                c, o = self.plan[j], self.cuts[j]
                if not o.glyphs:
                    raise LookError(f"points[{L.index}]：行{c['index']} に読み字がありません（点の層だけで行を表さない）")
                if o.size < P.READ_MIN_PX:
                    raise LookError(f"points[{L.index}]：行{c['index']} の読み字が {o.size}px で、{P.READ_MIN_PX}px を割ります")
                if o.size < P.READ_RATIO * L.size_max - 1e-9:
                    raise LookError(f"points[{L.index}]：行{c['index']} の読み字（{o.size}px）が、点の層の最大の字（{L.size_max}px）の "
                                    f"{P.READ_RATIO} 倍（{P.READ_RATIO * L.size_max:.0f}px）に足りません。点を小さくするか、読み字を大きくしてください")
                pal = self.theme["palettes"][c["bg"]]
                bg = look_mod.worst_bg(pal["text"], pal["bg"])
                cap = float(c.get("clear_cap", P.CLEAR_OPACITY))
                # 点（テーマの points_color の色）が読み字の周りの被覆 cap で重なった最悪の地（紙の微粒子 ＋10 込み）に対する、読み字の色すべての比の最悪：
                # 本文色・karaoke の行の未点灯の色（本文色を未点灯の濃さで名目の地に重ねた色。字の真下には点が無く、すぐ隣の地にだけ点が cap まで重なる最悪。worst_contrast と同じ流儀）・差し色のある行の差し色（T35 U7）
                base = look_mod.over(pal[self.theme.get("points_color", "text")], bg, cap)
                kinds = [("本文色", pal["text"])]
                if self.cuts[j].karaoke:
                    kinds.append(("未点灯の色", look_mod.over(pal["text"], pal["bg"], self.cuts[j].unlit)))
                if c.get("accent_mode") in ("fill", "key_word", "rows") and pal.get("accent"):
                    kinds.append(("差し色", pal["accent"]))
                rs = [(look_mod.contrast(col, base), name) for name, col in kinds]
                ratio, worst_name = min(rs)
                self._points_contrast[(L.index, c["index"])] = ratio
                if ratio < 4.5:
                    raise LookError(f"points[{L.index}]：行{c['index']} の読み字の比（{worst_name}）が、空けの範囲に点（被覆の上限 {cap}）を重ねた最悪の背景で "
                                    f"{ratio:.2f} になり、4.5 を割ります（clear_cap を下げる・点の色を暗くする・色を見直す）")
            self._check_points_copies(L)
            if L.nominal_max() > P.MAX_CHARS:
                raise LookError(f"points[{L.index}]：1フレームの字数が {L.nominal_max()} で、上限 {P.MAX_CHARS} を超えます（自動で減らさない）")
            w0, w1 = L.t0, L.t1
            for c in self.plan:
                if c.get("solo") and frame_overlap(c["start"] - 0.2, self._shown_end(c), w0, w1):
                    raise LookError(f"points[{L.index}]（{w0:.2f}〜{w1:.2f}秒）が、solo の行{c['index']} の表示中と重なります。止めました")
            for sp_ in self.interlude_spans:
                if frame_overlap(sp_["t0"], sp_["t1"], w0, w1):
                    raise LookError(f"points[{L.index}]（{w0:.2f}〜{w1:.2f}秒）が、間奏・アウトロの効果の区間（{sp_['t0']:.2f}〜{sp_['t1']:.2f}秒）と重なります。止めました")
        # 字数の合計（同じ時刻に出る点の層を足す）
        if len(self.points) > 1:
            lo = min(p_["t0"] for p_ in self.points)
            hi = max(p_["t1"] for p_ in self.points)
            for k in range(int(math.ceil(lo * FPS - 1e-9)), int(hi * FPS) + 1):
                tot = sum(p_["layer"].nominal(k / FPS) for p_ in self.points)
                if tot > P.MAX_CHARS:
                    raise LookError(f"{k / FPS:.2f}秒：点の層の字数の合計が {tot} で、上限 {P.MAX_CHARS} を超えます（同じ時刻に出る点の層を足した数。自動で減らさない）")
        self._scan_points()

    def _check_points_copies(self, L):
        """S2-D0a：点の層の空けに足した、上へ送る page の写し（rect の "copy"）の検査（止める）。①写しの大きさが点の最大の字の 1.5 倍以上
        （60px の下限は記録だけ。mv-type の答え待ち）②写しの字の色（本文色・差し色）に、点を cap で重ねた地を、送った行の地・歌っている行の地の両方で比 4.5 以上"""
        import look as look_mod
        from look import LookError

        P = kinetic_points
        copies = [r for r in L.rects if r.get("copy")]
        if not copies:
            return
        seen, worst, small = set(), None, []
        for r in copies:
            p_, j_ = r["p_pos"], r["j_pos"]
            rec = next(x for x in self._up_of[j_] if x["p"] == p_)
            cp, cj = self.plan[p_], self.plan[j_]
            sent_px = rec["cut"].size
            if sent_px < P.READ_RATIO * L.size_max - 1e-9:
                raise LookError(f"points[{L.index}]：行{cp['index']}の送った行の写し（歌っているのは行{cj['index']}）が {sent_px}px で、点の層の最大の字（{L.size_max}px）の "
                                f"{P.READ_RATIO} 倍（{P.READ_RATIO * L.size_max:.0f}px）に足りません。点を小さくするか、sent_px を大きくしてください")
            if sent_px < P.READ_MIN_PX and cp["index"] not in small:
                small.append(cp["index"])
            if (L.index, p_) in seen:
                continue
            seen.add((L.index, p_))
            pal_p, pal_j = self.theme["palettes"][cp["bg"]], self.theme["palettes"][cj["bg"]]
            fgs = [("本文色", pal_p["text"])]
            if rec["sent_accent"] and cp.get("accent_mode", "none") != "none" and pal_p.get("accent"):
                fgs.append(("差し色", pal_p["accent"]))
            for gname, gpal in (("送った行の地", pal_p), ("歌っている行の地", pal_j)):
                base = look_mod.over(gpal[self.theme.get("points_color", "text")], gpal["bg"], r["cap"])
                for nm_, fg_ in fgs:
                    ratio = look_mod.worst_contrast(fg_, base, rec["dim"])
                    key = (L.index, "写し", cp["index"])
                    self._points_contrast[key] = min(self._points_contrast.get(key, 99.0), ratio)
                    if worst is None or ratio < worst[0]:
                        worst = (ratio, cp["index"])
                    if ratio < 4.5:
                        raise LookError(f"points[{L.index}]：行{cp['index']}の送った行の写し（歌っているのは行{cj['index']}）の{nm_}の比が、{gname}に点（被覆の上限 {r['cap']}）を重ねた最悪の背景で "
                                        f"{ratio:.2f} になり、4.5 を割ります（clear_cap を下げる・dims を上げる・sent_accent を false にする）")
        self.look_notes.append(f"points[{L.index}]：送った行の写し {len(seen)}件を空けに足した（比の最小 {worst[0]:.2f}＝行{worst[1]}）。"
                               f"写しの大きさが {P.READ_MIN_PX}px 未満の行（記録だけ・止めない）：" + ("、".join(f"行{n}" for n in small) if small else "なし"))

    def _scan_points(self):
        """全フレーム（30fps）の走査（止める）：読み字の空けの範囲（広げた矩形の中）の点の被覆（重なりを含めた画素）が 0.25＋1/255 を超えない／
        1フレームに描く字数の上限。被覆は頭打ち（composite_cov）を掛けた後の値を測るので、コードが正しければ上限を超えず、止まる経路は
        ほぼ働かない（コードの自己確認）。測定ではない。独立の測定は、書き出したフレームの画素から被覆を逆算する（点の層なし・ありの差）。
        結果（最大字数・平均字数・頭打ちの後の被覆の最大）は look_report に出す"""
        from look import LookError

        P = kinetic_points
        stats = {p_["layer"].index: {"max": 0, "sum": 0, "n": 0, "clear_max": 0.0} for p_ in self.points}
        lo = min(p_["t0"] for p_ in self.points)
        hi = max(p_["t1"] for p_ in self.points)
        rects = self._point_rects()
        items = [(p_["layer"], p_["font_ref"]) for p_ in self.points]
        k0, k1 = int(math.ceil(lo * FPS - 1e-9)), int(hi * FPS)
        if self._scan_range is not None:        # 描くフレームだけ走査する（前後 1 フレームの余裕。範囲の外は走査しない）
            a, b = self._scan_range
            k0 = max(k0, int(math.floor(a * FPS)) - 1)
            k1 = min(k1, int(math.ceil(b * FPS)) + 1)
        memo_key = self._scan_memo_key(k0, k1)
        if memo_key in _SCAN_MEMO:               # 同じ入力を同じ範囲で走査済み（direction の登録の検査で作った描画器の直後に作る本番の描画器）
            self._points_scan = copy.deepcopy(_SCAN_MEMO[memo_key])
            return
        for k in range(k0, k1 + 1):
            t = k / FPS
            total = big = 0
            live = []
            pre = {}
            for pt in self.points:
                L = pt["layer"]
                if t < L.t0 - 1e-9 or t > L.t1 + 1e-9:
                    continue
                d = L.points_at(t)
                pre[L.index] = d          # 被覆の測定（render_points）に渡して、同じ時刻の points_at を二重に計算しない
                n = len(d["x"])
                total += n
                big += int((d["size"] > P.BIG_PX).sum())
                st = stats[L.index]
                st["max"] = max(st["max"], n)
                st["sum"] += n
                st["n"] += 1
                live.append(st)
            if live and total and any(r["ts"] - P.CLEAR_RAMP <= t <= r["te"] + P.CLEAR_RAMP for r in rects):
                # 空けの範囲の被覆を、重なりを含めた画素で測る（字ごとの不透明度ではなく）
                _n, _b, m = P.render_points(None, t, None, items, self.point_sprites, rects, pre=pre)
                for st in live:
                    st["clear_max"] = max(st["clear_max"], m)
                lim = max([r["cap"] for r in rects if r["ts"] - P.CLEAR_RAMP <= t <= r["te"] + P.CLEAR_RAMP] + [0.0])   # その時刻に効いている空けの上限の最大（行の clear_cap）
                if m > lim + 1.0 / 255 + 1e-9:
                    raise LookError(f"{t:.2f}秒、読み字の空けの範囲の点の被覆が {m:.3f} です（上限 {P.CLEAR_OPACITY}）。止めました")
            if total > P.MAX_CHARS or big > P.MAX_BIG_CHARS:
                raise LookError(f"{t:.2f}秒：点の層の字数が {total}（60px を超える字 {big}）で、上限（{P.MAX_CHARS}字・60px 超は {P.MAX_BIG_CHARS}字）を超えます。止めました")
        self._points_scan = stats
        if len(_SCAN_MEMO) >= 8:
            _SCAN_MEMO.clear()
        _SCAN_MEMO[memo_key] = copy.deepcopy(stats)

    def _scan_memo_key(self, k0, k1):
        """走査の結果を覚えておく鍵：走査が読む入力（各層の指定・区間・字・読み字の矩形・出発点・拍・書体）と走査するフレームの範囲。
        プラン・direction・テーマからこれらが決まるので、同じ入力なら走査の結果（最大字数・平均字数・被覆の最大）は同じ（止まる場合は覚えない）"""
        parts = []
        for pt in self.points:
            L = pt["layer"]
            parts.append([L.spec, L.index, L.t0, L.t1, [(a, "".join(c.tolist())) for a, c in L.variants], L.rects,
                          list(L.anchor), L.beats, str(pt["font_ref"]), L.seed])
        raw = json.dumps([parts, k0, k1, kinetic_points.__file__], ensure_ascii=False, sort_keys=True, default=str)
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()

    def _point_rects(self):
        """全層の読み字の矩形（空けの範囲）。層をまたいで足す（色が同じなので被覆は1枚に集める）"""
        if getattr(self, "_point_rects_cache", None) is None:
            seen, out = set(), []
            for pt in self.points:
                for r in pt["layer"].rects:
                    key = (r["ts"], r["te"], r["box"], r["h"], r["cap"])
                    if key not in seen:
                        seen.add(key)
                        out.append(r)
            self._point_rects_cache = out
        return self._point_rects_cache

    def _draw_points(self, frame, t):
        """点の層を貼る（decor の後・カウンターと読み字の前）。色は その時刻の、テーマの points_color の色（既定 text＝本文色）。空けの範囲の字は被覆に集めて画素ごとに頭打ちし、
        色を1回だけ貼る（kinetic_points.render_points）。貼った字数の上限は式の誤りの検出（通常は走査で止まっている）"""
        color = tuple(int(round(v)) for v in self.palette_color_at(t, self.theme.get("points_color", "text")))
        items = [(pt["layer"], pt["font_ref"]) for pt in self.points]
        total, big, _m = kinetic_points.render_points(frame, t, color, items, self.point_sprites, self._point_rects())
        if total > self.points_max:
            self.points_max = total
        if total > kinetic_points.MAX_CHARS or big > kinetic_points.MAX_BIG_CHARS:
            raise RuntimeError(f"{t:.2f}秒：点の層の字数が上限を超えました（{total}字、60px 超 {big}字）")

    def _read_run(self, j, t_from=None, to_shown=False):
        """行 j の読み字が「全字が最終位置・不透明度 1（karaoke は未点灯の濃さ以上）」で連続して見える最長の区間（秒, 開始, 終わり）。
        30fps の全フレームを走査（入りの途中・退場の途中は含まない）。**読める時間の判定はこの1つの関数が正**（つなぎの検査・予算・look_report の2つの表が全部これを呼ぶ）。
        範囲：開始は t_from（既定は行の開始。つなぎのある行は転換が終わってから）、終わりは歌い終わり（sung_end があるとき。無ければ表示の終わり）と表示の終わりの早いほう。
        to_shown＝True は余韻を含む表示の終わりまで（参考の値。合否に使わない）。
        「止まっている」の判定は、意図した保持の動き（heartbeat・breathe・wave・jitter。glyph_state の hold）と carry の一定の移動を除いた位置を見る。
        treat の warp（字ごとの静止した変形）は字の置き場・大きさ・スプライト・g["angle"] に焼いてあり glyph_state の (dx, dy, scale, angle) に入らないので、
        「最終位置」は変形後の位置で、warp の行も warp の無い行と同じ値になる（kinetic_treat。全 9 意匠で確かめてある）。
        **この等価は「warp は時刻に依らない」という前提に立っている**。時刻で動く warp を足すと誤判定に戻るので、kinetic_treat.warp_static_problems
        （意匠の JSON の時間の項目・関数の引数・答えの不変を点検。python kinetic_parts.py が走らせる）が足した時点で止める"""
        o, c = self.cuts[j], self.plan[j]
        dur = c["end"] - c["start"]
        thr = (o.unlit - 0.02) if o.karaoke else 0.98
        lim = self.shown_until[j]
        if not to_shown and c.get("sung_end") is not None:
            lim = min(lim, c["sung_end"])
        best, cur_n, cur_s = (0.0, None, None), 0, None
        if t_from is None:
            t_from = max(c["start"], self._trans_end.get(j, c["start"]))     # つなぎのある行は、転換が終わってから数える
        k0 = int(math.ceil(t_from * FPS - 1e-9))
        k1 = int(math.ceil(lim * FPS - 1e-9))
        for k in range(k0, k1 + 1):
            t = k / FPS
            ok = False
            if t < lim - 1e-9 or k == k1:
                tl = self._cut_time(j, t) - c["start"]
                if 0 <= tl <= dur and o.glyphs:
                    ok = True
                    for g in o.glyphs:
                        dx, dy, sc, ang, _a, _ct, _cr = o.glyph_state(g, tl, dur, hold=False)
                        dy -= o.carry_dy(g, tl, dur)      # carry の一定の移動は「止まっている」の判定から除く（carry の無い行は 0.0）
                        if (abs(dx) > 1.0 or abs(dy) > 1.0 or abs(sc - 1.0) > 0.02 or abs(ang) > 1.0
                                or o.glyph_opacity(g, tl, dur) < thr
                                or (o.mot is not None and not o.mot.at_rest(g["order"], tl, dur))):
                            ok = False
                            break
            if ok:
                if cur_n == 0:
                    cur_s = t
                cur_n += 1
                if cur_n / FPS > best[0]:
                    best = (cur_n / FPS, cur_s, t)
            else:
                cur_n = 0
        return best

    def points_report_lines(self):
        """look_report に足す節（点の層があるときだけ）"""
        P = kinetic_points
        stats = self._points_scan or {}
        scan_note = []
        if self._scan_range is not None:
            a, b = self._scan_range
            if b >= a:
                scan_note = ["", f"（走査の範囲：{a:.2f}〜{b:.2f} 秒のフレームだけ。部分書き出し・プレビューの描画器。全編の値ではない）"]
            else:
                scan_note = ["", "（走査なし：プレビューの描画器。この表の字数・被覆は空）"]
        out = scan_note + ["", "## 点の層", "",
               "字は実行時に行から取る（歌詞は書かない）。空けの中の被覆（頭打ち後）は、頭打ちを掛けた後の値の全フレーム走査の最大（重なりを含めた画素。全層を合わせた値。上限は行の clear_cap（既定 0.25）＋1/255）。**測定ではなく、頭打ちのコードの自己確認。この列を合格の根拠にしない（独立の測定は書き出したフレームの画素からの逆算）。**"
               "点滅の検査（§6）は書き出した mp4 に measure_flicker.py を掛ける（この表には入らない）。", "",
               f"点の色（テーマの points_color）：{self.theme.get('points_color', 'text')}（既定 text＝本文色）。", "",
               "| 点 | 種類 | 区間 | 内容 | 役 | opacity | dir | count_fade | 最大字数 | 平均字数 | 被覆（頭打ち後・自己確認） | 最大の字 | ink |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for pt in self.points:
            L = pt["layer"]
            st = stats.get(L.index, {})
            avg = (st["sum"] / st["n"]) if st.get("n") else 0.0
            out.append(f"| {L.index} | {L.kind} | {L.t0:.2f}–{L.t1:.2f} | {L.describe()} | {pt['role']} | {L.op_lo:g}〜{L.op_hi:g} | {L.spec.get('dir', '') if L.kind == 'tate_line' else ''} | {L.spec.get('count_fade', '') if L.kind == 'tate_line' else ''} | {st.get('max', 0)} | {avg:.0f} | "
                       f"{st.get('clear_max', 0.0):.2f} | {L.size_max}px | {(L.ink or {}).get('mode', '')} |")
        tracks = [(pt["layer"].index, pt["layer"]) for pt in self.points if hasattr(pt["layer"], "tr_t")]
        if tracks:
            out += ["", "字数・本数の変化（track。秒に直した後。区間の頭からの秒 → 字数・本数）：", "", "| 点 | 区間の頭（秒） | track |", "|---|---|---|"]
            for idx, L in tracks:
                out.append(f"| {idx} | {L.t0:.2f} | " + "、".join(f"{t:.2f}→{c:g}" for t, c in zip(L.tr_t, L.tr_c)) + " |")
        out += ["", "| 点 | 行 | 読み字 | 読める時間（秒。歌い終わりまで） | 区間 | 余韻を含む（参考・合否に使わない） | 読み字の比（空けに点を重ねた最悪） |", "|---|---|---|---|---|---|---|"]
        short = []
        for pt in self.points:
            L = pt["layer"]
            for j in pt["rows"]:
                c = self.plan[j]
                sec, a, b = self._read_run(j)
                span = f"{a:.2f}–{b:.2f}" if a is not None else "—"
                flag = "（1.0 秒未満）" if sec < 1.0 else ""
                if sec < 1.0:
                    short.append((c["index"], sec))
                out.append(f"| {L.index} | {c['index']} | {self.cuts[j].size}px | {sec:.2f}{flag} | {span} | {self._read_run(j, to_shown=True)[0]:.2f} | "
                           f"{self._points_contrast.get((L.index, c['index']), 0):.2f} |")
        out += ["", "読める時間が 1.0 秒未満の行：" + (", ".join(f"行{n}（{s_:.2f}秒）" for n, s_ in short) if short else "なし")]
        return out

    def color_intervals(self):
        """黄緑（カウンターの色）と琥珀（鍵語の色）が出る区間（半開）。どちらも [(開始, 終了, 理由, 行)]。
        黄緑 ＝ カウンターの不透明度が 0 でない区間・割れの片が残る区間・glow／fill の行の表示区間。
        琥珀 ＝ 鍵語を含む行の表示区間（点灯前の未点灯の間も含めて、行の開始から終わりまで）"""
        green, amber = [], []
        part = (self.theme.get("parts") or {}).get("counter")
        if not part or "palette" not in part:
            return green, amber
        gcol = self.theme["palettes"][part["palette"]].get("accent")
        if self.counter is not None:
            green.extend((a, b, "カウンター", None) for a, b in self.counter.intervals())
        for c in self.plan:
            pal = self.theme["palettes"][c["bg"]]
            if c.get("accent_mode") in ("glow", "fill") and pal.get("accent") == gcol:
                green.append((c["start"], self._shown_end(c), c["accent_mode"], c["index"]))
            if c.get("accent_idx"):
                amber.append((c["start"], self._shown_end(c), "段の差し色" if c.get("accent_mode") == "rows" else "鍵語", c["index"]))
        return green, amber

    def _shown_end(self, c):
        """カットの表示の終わり（次の行の見え始めまで延ばした分を含む。end 以上）"""
        return max(c["end"], self._shown_by_row.get(c["index"], c["end"]))

    def counter_contrast(self):
        """カウンターの比（最悪の背景：背景+10。明るい地は −10。間奏の duotone をかけた後の色で）。{行: (最小の比, そのときの不透明度)}
        消えていく途中・割れの落下は装飾として除く（読ませる対象ではない）"""
        import look as look_mod

        out = {}
        if self.counter is None:
            return out
        part = self.theme["parts"]["counter"]
        accent = self.theme["palettes"][part["palette"]]["accent"]
        end = max(c["end"] for c in self.plan)
        for k in range(int(end * FPS) + 1):
            t = k / FPS
            if self.counter.hide_factor(t) < 1.0:
                continue
            for st in self.counter.states(t):
                if st["phase"] == "fall":
                    continue
                r = look_mod.contrast(look_mod.over(accent, self.effective_bg(t, 0), st["alpha"]),
                                      self.effective_bg(t, 10 * look_mod.worst_sign(accent, self.effective_bg(t, 0))))
                row = self.plan[max(bisect.bisect_right(self.starts, t) - 1, 0)]["index"]
                if row not in out or r < out[row][0]:
                    out[row] = (r, st["alpha"])
        return out

    def extended_contrast(self):
        """延ばす間（次の行の開始から切り替えのフレームまで）の、前の行の文字と、そのときの背景（bg+10。明るい地は −10。切り替えの前なので前の行の
        配色のまま）のコントラスト比。{前の行の番号: (最小の比, 延ばしたフレーム数)}。延ばしたフレームが無い行は入らない（動き §10-8 ①）"""
        import look as look_mod

        out = {}
        for j, c in enumerate(self.plan[:-1]):
            if j not in self.frozen_t:
                continue
            nx = self.plan[j + 1]
            k0 = int(math.ceil(nx["start"] * FPS - 1e-9))
            k1 = int(math.ceil(self.seen_at[j + 1] * FPS - 1e-9))
            cols = [self.cuts[j].colors[0]]
            if c.get("accent_mode") in ("fill", "key_word", "rows"):
                cols.append(self.cuts[j].colors[2])
            ratios = [look_mod.contrast(col, self.effective_bg(k / FPS, 10 * look_mod.worst_sign(col, self.effective_bg(k / FPS, 0))))
                      for k in range(k0, k1) for col in cols]
            if ratios:
                out[c["index"]] = (min(ratios), k1 - k0)
        return out

    def _check_stage3_late(self):
        """direction のある曲の、段3後半の検査（止める）。①鍵語の行の表示中にカウンターが見えている ②割れの落ち切りが次の鍵語の行の開始より後
        ③外の声でない行にカウンターが見えている（割れの行は割れの終わりまで許す）④黄緑と琥珀が同じ時間に出る ⑤カウンターの比が 4.5 を割る
        ⑥solo の行の表示中に、カウンター・間奏・背景の補間・画面の寄り／揺れがある"""
        if not self._strict:
            return
        from look import COUNTER_MIN_CONTRAST, LookError

        green, amber = self.color_intervals()
        bad = []
        for a0, a1, _w, n in amber:
            for g0, g1, why, gn in green:
                nf = frame_overlap(a0, a1, g0, g1)   # 30fps の格子で両方が出るフレームの数（1フレーム未満の重なりは許す）
                if nf:
                    who = "カウンター" if why == "カウンター" else f"行{gn} の {why}"
                    bad.append(f"鍵語の行{n}（{a0:.2f}〜{a1:.2f}秒）と{who}（{g0:.2f}〜{g1:.2f}秒）が {nf} フレーム重なります")
        if bad:
            raise LookError("黄緑と琥珀が同じ時間に出ます（琥珀の行の間は外の層を出さない）。止めました：\n  " + "\n  ".join(bad[:8]))
        if self.counter is not None:
            for brow, (tb, t_end) in self.counter.break_rows.items():
                for a0, _a1, _w, n in amber:
                    if a0 > tb and t_end > a0 + 1e-9:
                        raise LookError(f"行{brow} の割れの落ち切り（{t_end:.2f}秒）が、次の鍵語の行{n}の開始（{a0:.2f}秒）より後です。止めました")
            cd = self._dir["counter"]
            vs = cd["voices"]
            outer = [vs] if isinstance(vs, str) else list(vs)
            ivs = self.counter.intervals()
            for c in self.plan:
                if c.get("voice") in outer:
                    continue
                brk = self.counter.break_rows.get(c["index"])
                for g0, g1 in ivs:
                    ov0, ov1 = max(g0, c["start"]), min(g1, self._shown_end(c))
                    if frame_overlap(c["start"], self._shown_end(c), g0, g1) and not (brk is not None and ov1 <= brk[1] + 1e-6):
                        raise LookError(f"行{c['index']}（声 {c.get('voice')}）の表示中（{ov0:.2f}〜{ov1:.2f}秒）にカウンターが出ています。"
                                        f"外の層は外の声の行にだけ出す（二人の声の行は hide・off）。止めました")
            lows = [(r, row) for row, (r, _a) in self.counter_contrast().items() if r < COUNTER_MIN_CONTRAST]
            if lows:
                r, row = min(lows)
                raise LookError(f"行{row}：カウンターの比が最悪の背景で {r:.2f} で、{COUNTER_MIN_CONTRAST} を割ります（parts.counter.dim を見直す）。止めました")
        for c in self.plan:
            if not c.get("solo"):
                continue
            w0, w1 = c["start"] - 0.2, self._shown_end(c)
            what = None
            if self.counter is not None and any(frame_overlap(w0, w1, g0, g1) for g0, g1 in self.counter.intervals()):
                what = "カウンターが出ています"
            elif any(frame_overlap(w0, w1, sp["t0"], sp["t1"]) for sp in self.interlude_spans):
                what = "間奏・アウトロの効果の区間と重なります"
            elif any(frame_overlap(w0, w1, tr[0], tr[1]) for tr in self._transitions):
                what = "背景の補間の区間と重なります"
            else:
                for k in range(int(w0 * FPS), int(w1 * FPS) + 2):
                    _bg, z, sx, sy = self.camera_at(k / FPS)
                    if abs(z - 1.0) > 1e-9 or sx or sy:
                        what = f"画面の寄り・揺れが 0 ではありません（{k / FPS:.2f}秒）"
                        break
            if what:
                raise LookError(f"行{c['index']} は solo（唯一の主役）ですが、表示中（{w0:.2f}〜{w1:.2f}秒）に{what}。止めました")

    # --- 検査の出力（look_report.md・動きの静止画） ---

    def counter_row_table(self):
        """行ごとのカウンターの状態。[{行, 声, 開始−0.3, 開始−0.15, 開始（不透明度）, 個数, 値, 状態}]"""
        rows = []
        if self.counter is None:
            return rows
        cn = self.counter
        for c in self.plan:
            t0 = c["start"]
            st = cn.states(t0)
            if c["index"] in cn.break_rows:
                kind = "割れ"
            elif cn.hide_factor(t0) == 0.0:
                kind = "消えている"
            elif isinstance(c.get("counter"), str):
                kind = c["counter"]
            else:
                kind = "出ている" if st else "なし"
            rows.append({"row": c["index"], "voice": c.get("voice"), "a_m30": cn.opacity_at(t0 - 0.3),
                         "a_m15": cn.opacity_at(t0 - 0.15), "a_0": cn.opacity_at(t0),
                         "a_end": cn.opacity_at(max(c["end"] - 1e-6, t0)), "n": len(st),
                         "values": [s_["value"] for s_ in st], "kind": kind})
        return rows

    def look_report_text(self, theme_name=None):
        """各行の 役／配色／背景色／文字色／主文字の比（点灯）／未点灯の比（bg+10）／glow の比／カウンターの比／寄りの上限／黄緑と琥珀の出る区間／延ばす間の前の行の文字比（M2 の検査）。
        比はすべて look.contrast（式は1か所）。歌詞は書かない"""
        import look as look_mod

        green, amber = self.color_intervals()
        ccon = self.counter_contrast()
        econ = self.extended_contrast()
        part = (self.theme.get("parts") or {}).get("counter") or {}
        out = [f"# look_report（テーマ {theme_name or self.theme.get('look')}）", "",
               "比は WCAG 2.x（look.contrast）。最悪の背景 ＝ 背景色の各チャンネル +10（紙の微粒子）。歌詞は書かない。", "",
               "| 行 | 役 | 配色 | 背景色 | 文字色 | 主文字の比（点灯） | 未点灯の比（bg+10） | glow の比 | カウンターの比（最小） | 寄り 段階/上限 | 黄緑の出る区間 | 琥珀の出る区間 | 同時 | 延ばす間の文字比（最小・フレーム数） |",
               "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        if any(look_mod.is_light_palette(self.theme["palettes"][c["bg"]]) for c in self.plan):
            # 明るい地の組があるときだけ注記（暗い地だけの曲の出力は変えない）
            out[4:4] = ["**明るい地の組（背景が文字より明るい）では、最悪の背景は各チャンネル −10 側**（見出しの「+10」は暗い地の向き）。"
                        "値は向きに合わせて計算してある。", ""]
        for c in self.plan:
            pal = self.theme["palettes"][c["bg"]]
            main = look_mod.worst_contrast(pal["text"], pal["bg"], 1.0)
            unlit = ""
            if c.get("entrance") == "karaoke":
                u = pal.get("unlit_opacity", (c.get("karaoke") or {}).get("unlit_opacity", 0.65))
                unlit = f"{look_mod.worst_contrast(pal['text'], pal['bg'], u):.2f}（{u}）"
            gl = ""
            if c.get("accent_mode") == "glow":
                ga = self.theme["parts"]["glow"]["max_alpha"]
                gl = f"{look_mod.contrast(pal['text'], look_mod.over(pal.get('accent', pal['text']), pal['bg'], ga)):.2f}"
            cc = ""
            if c["index"] in ccon:
                cc = f"{ccon[c['index']][0]:.2f}（{ccon[c['index']][1]:.2f}）"
            zoom = ""
            if c.get("impact"):
                zoom = f"{c['impact']} {self.impact_zoom.get(c['index'], 0):.3f}/{self.impact_cap.get(c['index'], 0):.3f}"
            w0, w1 = c["start"], self._shown_end(c)
            gs = [f"{why}{max(g0, w0):.2f}–{min(g1, w1):.2f}" for g0, g1, why, gn in green
                  if min(g1, w1) - max(g0, w0) > 1e-6]
            am = f"{'段の差し色' if c.get('accent_mode') == 'rows' else '鍵語'} {w0:.2f}–{w1:.2f}" if c.get("accent_idx") else ""
            clash = ""
            if am:
                clash = "重なる" if any(frame_overlap(w0, w1, g0, g1) for g0, g1, _y, _n in green) else "なし"
            ec = f"{econ[c['index']][0]:.2f}（{econ[c['index']][1]}f）" if c["index"] in econ else ""
            out.append(f"| {c['index']} | {c['font_role']} | {c['bg']} | {pal['bg']} | {pal['text']} | {main:.2f} | {unlit} | {gl} | {cc} | {zoom} | "
                       f"{'; '.join(gs)} | {am} | {clash} | {ec} |")
        if self.counter is not None:
            cn = self.counter
            out += ["", f"## カウンター（dim {part.get('dim')}、色 {self.theme['palettes'][part['palette']].get('accent')}）", "",
                    "| 行 | 声 | 状態 | 不透明度 開始−0.3 | 開始−0.15 | 開始 | 終わり | 個数 | 値（開始時点） |",
                    "|---|---|---|---|---|---|---|---|---|"]
            for r in self.counter_row_table():
                out.append(f"| {r['row']} | {r['voice']} | {r['kind']} | {r['a_m30']:.2f} | {r['a_m15']:.2f} | {r['a_0']:.2f} | {r['a_end']:.2f} | "
                           f"{r['n']} | {','.join(str(v) for v in r['values'])} |")
            out += ["", "割れ：" + (", ".join(f"行{n} {a:.2f}→{b:.2f}" for n, (a, b) in sorted(cn.break_rows.items())) or "なし"),
                    "間奏の出現：" + (", ".join(f"{t:.2f}" for t in cn.appear_at) or "なし")]
        if self.interlude_spans:
            out += ["", "## 間奏・アウトロの効果", "", "| 区間 | 種類 | 寄り |", "|---|---|---|"]
            for sp in self.interlude_spans:
                z = (f"往復 1.00→{sp['zoom_peak']}→1.00" if sp["zoom_peak"] else
                     f"1.00→{sp['zoom_ramp']['to']}（{sp['zoom_ramp']['seconds']}秒）" if sp["zoom_ramp"] else "なし")
                out.append(f"| {sp['t0']:.2f}–{sp['t1']:.2f} | {sp['kind']}（走査線なし） | {z} |")
        out += ["", "## 黄緑と琥珀の同時表示", "",
                f"琥珀の区間 {len(amber)} 行 × 黄緑の区間 {len(green)} 件を照合。重なり：" +
                ("なし" if not any(frame_overlap(a0, a1, g0, g1) for a0, a1, _w, _n in amber for g0, g1, _y, _m in green) else "あり（止める）")]
        out += self.short_shown_lines()
        if self._trans_recs or self._trans_dropped:
            out += self.trans_report_lines()
        if self.points:
            out += self.points_report_lines()
        if any(o.layout_info for o in self.cuts):
            out += self.layout_report_lines()
        if any(o.treat_info for o in self.cuts):
            out += self.treat_report_lines()
        return "\n".join(out) + "\n"

    def treat_report_lines(self):
        """字の加工（treat）を使った行の表：意匠・字の線幅の目安・塗りの比（画素ごとの最小／周期のある塗りは1周期の移動平均の5%点）・帯の比・読み字への被り・要判定。
        **数字は材料で、止める門ではない**（合否は使ったときにユーザーが決める）。止めるのは direction に書いた指定が成り立たないとき（個数・組み合わせ・字に被る線・下限割れ）だけ"""
        import look as look_mod

        out = ["", "## 字の加工（treat）", "",
               "比は look.contrast と同じ式（WCAG 2.x）。塗り（fill）は字の内側（元の不透明度 0.95 超）で測り、最悪の背景（暗い地は +10・明るい地は −10）に対する、"
               "**画素ごとの最小**と、**周期のある塗りは1周期の移動平均の最小と5%点**を出す。どちらも 4.5 未満なら「要判定」と出すが、**止めない**。", "",
               "| 行 | 加工 | 線幅の目安 | 塗りの比（画素最小／周期平均の最小／周期平均の5%点） | 帯と字／帯と地 | 字に被る画素 | 要判定 |", "|---|---|---|---|---|---|---|"]
        for c, o in zip(self.plan, self.cuts):
            ti = o.treat_info
            if not ti:
                continue
            pal = self.theme["palettes"][c["bg"]]
            fillc = ""
            notes = list(ti["notes"])           # 報告を何度作っても、注が増えない
            if o.t_fill is not None and o.glyphs:
                g = next((g_ for g_ in o.glyphs if g_.get("flat") is not None and o._treat_on(o.t_fill, g_["flat"], g_.get("ch", ""))), None)
                if g is not None:
                    bg_rgb = _hex(pal["bg"])
                    sign = look_mod.worst_sign(pal["text"], pal["bg"])
                    sil = g.get("sil") or g["img"].getchannel("A")
                    # fill を掛ける前の面（字の内側）で測る：形は sil、掛けた後の画像は g["img"]
                    pxmin, avmin, p5 = kinetic_treat.fill_contrast(g["img"], sil, bg_rgb, _hex(pal["text"]), 10 * sign, kinetic_treat.fill_period(o.t_fill["d"]))
                    if pxmin is not None:
                        fillc = f"{pxmin:.2f}" + (f"／{avmin:.2f}／{p5:.2f}" if p5 is not None else "")
                        if pxmin < 4.5 and (p5 is None or p5 < 4.5):
                            notes.append(f"{o.t_fill['full']}: 塗りの最悪の比が 4.5 未満（画素最小 {pxmin:.2f}" + (f"・周期平均の5%点 {p5:.2f}" if p5 is not None else "") + "）")
                        elif pxmin < 4.5:
                            notes.append(f"{o.t_fill['full']}: 画素ごとの最小は 4.5 未満（{pxmin:.2f}）だが、周期平均の5%点は {p5:.2f}")
            band = f"{ti['band'][0]:.2f}／{ti['band'][1]:.2f}" if ti.get("band") else ""
            sw = f"{ti['stroke_px']:.0f}px" if ti.get("stroke_px") is not None else ""
            ov = "、".join(f"{k} {v}" for k, v in ti["overlap"].items())
            judge = "；".join(notes + [f"{k}：{v}" for k, v in ti["judge"]])
            out.append(f"| {c['index']} | {'・'.join(ti['names'])} | {sw} | {fillc} | {band} | {ov} | {judge} |")
        return out

    def layout_report_lines(self):
        """構図の原理を使った行の表：意匠・字の色の指定・面の色・字と面の比（4.5 未満は要判定）。比は面の上に載る字で測る（上の表の主文字の比は地の上の字）。
        数字は材料で、部品を落とす門ではない"""
        out = ["", "## 構図の原理（面の上の字）", "",
               "字と面の比は look.contrast と同じ式（WCAG 2.x。面の色は名目の色）。4.5 未満は「要判定」。注に出た行は、判定の材料として残す（描くのは止めない）。", "",
               "| 行 | 意匠 | 字の色 | 面の色 | 比 | 要判定 |", "|---|---|---|---|---|---|"]
        for c, o in zip(self.plan, self.cuts):
            li = o.layout_info
            if not li:
                continue
            face = "#%02X%02X%02X" % tuple(li["face"]) if li["face"] is not None else ""
            ratio = f"{li['ratio']:.2f}" if li["ratio"] is not None else ""
            out.append(f"| {c['index']} | {li['design']} | {li['ink']} | {face} | {ratio} | {'要判定' if li['ratio'] is not None and li['ratio'] < 4.5 else ''} |")
        return out

    def write_look_report(self, cache_dir, part=False):
        """direction のある曲の look_report.md を cache_dir（_work/<hash>/）に書く。Git の外。
        part＝True（部分書き出し。走査が描く区間だけの値）は look_report.part.md に書き、全編の look_report.md を上書きしない"""
        path = Path(cache_dir) / ("look_report.part.md" if part else "look_report.md")
        path.write_text(self.look_report_text(), encoding="utf-8")
        return path

    def parts_used(self, direction=None, rng=None):
        """使った部品の記録 {"range": null か [開始, 終了], "parts": {群 → 部品 → {n, unit, first_t, source, …}}}。
        プランと direction だけから決まる（描かない・フレームに依存しない。rng は何を書き出したかの印で、中身は変わらない）。
        数えるのは画に効く使われ方（exit が None の既定の退場・erase など）。direction を使う曲の source は direction／direction_default。
        テーマ付きの曲の間奏は direction の interludes（自動の find_interludes は描かれない）。曲名・歌詞は入れない"""
        items = None
        has_dir = bool(direction)
        if has_dir:
            items = {i + 1: it for i, it in enumerate(_direction_items(direction, len(self.plan_all)))}
        layers = [("layer", "halftone", h["t0"]) for h in self.halftone]
        layers += [("page", "back", bk["t_in"]) for bk in self._backs]
        if getattr(self, "_backdrops", None) is not None:   # テーマ付きの曲だけが持つ
            layers += [("layer", "backdrops", min(k[0] for k in rec["level"])) for rec in self._backdrops.items]
        if self.themed:
            inter = [(sp["t0"], sp["t1"], sp["kind"]) for sp in self.interlude_spans]
            wipes = ()
        else:
            inter = self.interludes
            wipes = [c["index"] for k, c in enumerate(self.plan) if self._prev_bg_mode(k) != c["bg"]]
        def exit_start(c):
            # 退場が画に出始める時刻（行の終わり − 退場の長さ。erase は 8 フレーム）
            erase = c.get("motion") == "erase" and (c.get("exit") in (None, "fade"))
            return c["end"] - (8.0 / FPS if erase else _exit_len_sec(c))

        def hold_start(c):
            # 保持が始まる時刻（入りが終わった後。立ち上がりは HOLD_RAMP_SEC かけて）
            return c["start"] + _entrance_frames_of(c.get("entrance"), c["end"] - c["start"], len("".join(c["rows"]))) / FPS

        # つなぎのある境目は、前の行の退場と今の行の入りが置き換わって描かれる（_trans_prepare）。数えるのは描かれる振る舞い
        plan_eff = list(self.plan)
        trans_used, no_exit = [], set()
        for r in self._trans_recs:
            j = r["j"]
            over_prev, over_cur = kinetic_parts.trans_replacement(plan_eff[j - 1], plan_eff[j])      # 描画器（_trans_prepare）と同じ関数
            rep = kinetic_parts.trans_replaced(self.plan[j - 1], over_prev)       # 置き換えられて画に出なくなった前の行の退場（元のプランの行で判定）
            if rep:
                no_exit.add(self.plan[j - 1]["index"])        # 「使った」と数えない。つなぎの replaced に残す
            trans_used.append((r["name"], r["t0"], rep))
            plan_eff[j - 1] = dict(plan_eff[j - 1], **over_prev)
            plan_eff[j] = dict(plan_eff[j], **over_cur)
        parts = kinetic_parts.collect_used(
            plan_eff, items=items, interludes=inter, points=[(pt["layer"].kind, pt["t0"]) for pt in self.points],
            has_direction=has_dir, interludes_named=self.themed, wipes=wipes, layers=layers,
            page_groups=((direction or {}).get("page") or {}).get("groups"),
            trans=trans_used, hold_start=hold_start, exit_start=exit_start, no_exit=no_exit)
        return {"range": None if rng is None else [round(float(rng[0]), 3), round(float(rng[1]), 3)], "parts": parts}

    def write_parts_used(self, cache_dir, direction=None, rng=None):
        """parts_used.json を cache_dir（_work/<hash>/）に書く。Git の外。全編は parts_used.json（range は null）、
        部分書き出しは parts_used.part.json（range に区間）。全編の記録を部分区間の書き出しで上書きしない（look_report と同じ流儀）。
        キャッシュではなく毎回作り直す記録なので、捨て方の流儀は増えない"""
        path = Path(cache_dir) / ("parts_used.json" if rng is None else "parts_used.part.json")
        path.write_text(json.dumps(self.parts_used(direction, rng), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        return path

    def motion_entries(self):
        """動きの静止画（別シート）の行。[(ラベル, 行番号, 種類, [時刻...])]
        slam＝着地 −2f・着地・+2f・+6f／karaoke＝点灯済み 0%・約50%・100%／カウンターの hide＝開始 −0.3・−0.15・開始（resume は開始の前後）／
        割れ＝割れ始め・ひびの最後・落下の中ほど・落ち切り／間奏・アウトロ＝区間を6等分"""
        ent = []
        for j, c in enumerate(self.plan):
            o = self.cuts[j]
            t0, t1 = c["start"], c["end"]
            if c.get("impact"):
                L = c["land"]
                ent.append((f"叩き {c['impact']}", c["index"], "slam", [L - 2 / FPS, L, L + 2 / FPS, L + 6 / FPS]))
            if o.karaoke:
                ct = c.get("char_times")
                n = len(o.glyphs)
                lf = o.light_frames / FPS
                if ct:
                    half = ct[max(math.ceil(n / 2) - 1, 0)] + lf
                    full = min(ct[-1] + lf, t1 - 1e-3)
                    ent.append(("点灯", c["index"], "karaoke", [t0 + 0.15, min(half, t1 - 1e-3), full]))
                else:
                    ent.append(("点灯（全文点灯に落とした行）", c["index"], "karaoke", [t0 + 0.15, (t0 + t1) / 2, t1 - 0.2]))
            sp = c.get("counter")
            if self.counter is not None and isinstance(sp, str) and sp == "hide":
                ent.append(("カウンター hide", c["index"], "hide", [t0 - 0.3, t0 - 0.15, t0]))
            if self.counter is not None and isinstance(sp, str) and sp == "resume":
                ent.append(("カウンター resume", c["index"], "resume", [t0 - 1 / FPS, t0, t0 + 0.1]))
            br = self.counter.break_rows.get(c["index"]) if self.counter is not None else None
            if br:
                b = next(b for b in self.counter.badges if b["break"] and abs(b["break"][0] - br[0]) < 1e-9)
                _tb, cf, ff = b["break"]
                ent.append(("カウンター割れ", c["index"], "break",
                            [br[0], br[0] + cf / FPS, br[0] + (cf + ff / 2) / FPS, br[0] + (cf + ff - 1) / FPS]))
        for r in self._trans_recs:
            ent.append((f"つなぎ {r['name']}", self.plan[r["j"]]["index"], "trans", [r["t0"] + r["sec"] * q for q in (0.0, 0.25, 0.5, 0.75)]))
        for k, sp in enumerate(self.interlude_spans):
            a, b = sp["t0"], sp["t1"]
            ent.append((f"間奏・アウトロ {k + 1}", 0, "interlude", [a + (b - a) * (i + 0.5) / 6 for i in range(6)]))
        return ent

    # --- テーマ（名前付きの配色・書体の役・背景色の時間軸） ---

    def _setup_theme(self, look, plan, plan_all=None):
        """plan＝字幕に出す行（入替の判定。隣は字幕に出す行）、plan_all＝全行（resolve_span。行番号で引く）"""
        plan_all = plan if plan_all is None else plan_all
        theme = self.theme
        self._fonts = look.get("fonts") or {}
        self._paper = (theme.get("texture") or {}).get("paper", "plain") != "none"
        self._text_width = (theme.get("layout") or {}).get("text_width", TEXT_WIDTH)
        # コピーした紙の質感（texture.copy。書かない曲は None で、背景の道を1行も変えない）
        self._copy_tex = None
        for it in ((theme.get("texture") or {}).get("copy") or []):
            self._copy_tex = self._copy_tex or []
            w = it["where"]
            self._copy_tex.append({"light": w == "light",
                                   "bgs": set() if w == "light" else {tuple(_hex(theme["palettes"][n]["bg"])) for n in w},
                                   "args": (it["fog"], it["toner"], tuple(it["specks"]), tuple(it["seed"]), it["tone"])})
        self._strict = bool(look.get("direction"))   # direction のある曲は、下限割れ・高さ超過で止める
        # 入替の行の karaoke は 0 フレームで出す（direction のある曲だけ。入替 ＝ 前の行の終わり ≧ 開始。_compute_shown と同じ規則）
        self._hard_in = {c["index"] for j, c in enumerate(plan)
                         if self._strict and j > 0 and c.get("entrance") == "karaoke" and plan[j - 1]["end"] >= c["start"] - 1e-6}
        self._dir = look.get("direction_data") or {}
        self._transitions = []
        for tr in (self._dir.get("bg_transitions") or []):
            t0, t1 = resolve_span(plan_all, tr)
            self._transitions.append((t0, max(t1, t0 + 1e-6), _hex(theme["palettes"][tr["from"]]["bg"]),
                                      _hex(theme["palettes"][tr["to"]]["bg"]),
                                      _hex(theme["palettes"][tr["from"]]["text"]), _hex(theme["palettes"][tr["to"]]["text"]),
                                      tr["from"], tr["to"]))
        self._transitions.sort(key=lambda x: x[0])
        self._tr_starts = [x[0] for x in self._transitions]
        # 背景の質感・下の帯の滲み（direction の backdrops。無い曲は None で、何も通らない）
        self._backdrops = None
        if self._dir.get("backdrops"):
            import kinetic_backdrop
            from look import LookError as _LE

            self._backdrops = kinetic_backdrop.Backdrops(
                self._dir["backdrops"],
                lambda kind, n: float(plan_all[n - 1]["start" if kind == "start" else "end"]),
                WORK_DIR_BG, _LE)
        # 光の帯（direction の light_bands。無い曲は None で、何も通らない。字の有無・地の替わるコマの検査は _check_light_bands）
        self._light_bands = None
        if self._dir.get("light_bands"):
            import kinetic_lightband

            self._light_bands = kinetic_lightband.LightBands(self._dir["light_bands"], VIDEO_SIZE[1])
        # 間奏・アウトロの効果（direction の interludes。指定した区間だけ。他の空きには出ない）
        self.interlude_spans = []
        song_len = self.duration or look.get("duration")
        for it in (self._dir.get("interludes") or []):
            from look import LookError

            to_end = it.get("until") == "end"
            t0, t1 = resolve_span(plan_all, it, song_len, where="interludes")
            if t1 <= t0:
                raise LookError(f"interludes: 区間が空です（{t0:.2f}〜{t1:.2f}秒）")
            self.interlude_spans.append({"t0": t0, "t1": t1, "kind": it.get("kind", "duotone"), "to_end": to_end,
                                         "zoom_peak": it.get("zoom_peak"), "zoom_ramp": it.get("zoom_ramp")})
        self._deco_fx_spans = any(kinetic_deco.is_deco("fx", sp["kind"]) for sp in self.interlude_spans)
        self._deco_bg_on = any((c.get("bgfx") or "").startswith("deco:") for c in plan)

    def _look_context(self, c):
        import look as look_mod

        spec = self.theme["fonts"][c["font_role"]]
        ref = self._fonts.get(c["font_role"])
        if ref is None:
            raise RuntimeError(f"役 '{c['font_role']}' の書体が解決されていません")
        row_fonts = {}
        for k, role in (c.get("row_roles") or {}).items():     # 段ごとの書体（縦組み T35 L2・横組み）
            rr = self._fonts.get(role)
            if rr is None:
                raise RuntimeError(f"段の役 '{role}' の書体が解決されていません")
            row_fonts[int(k)] = look_mod.FontRef(rr["path"], rr["index"])
        max_px, min_px = look_mod.role_limits(self.theme["fonts"], c["font_role"], c.get("row_roles"))   # 段ごとの役がある行は厳しい方（arrange_vertical と同じ関数）
        return {"font": look_mod.FontRef(ref["path"], ref["index"]), "row_fonts": row_fonts,
                "tracking": float(spec.get("tracking", 0.0)), "leading": float(spec.get("leading", 1.2)),
                "min_px": min_px, "max_px": max_px,
                "thicken": spec.get("thicken"), "layer_outline": spec.get("layer_outline"),
                "text_width": self._text_width, "strict": self._strict,
                "glow": (self.theme.get("parts") or {}).get("glow"),
                "unlit_opacity": self.theme["palettes"][c["bg"]].get("unlit_opacity"),
                "sub": self.theme["palettes"][c["bg"]].get("sub"),      # 字の加工（treat）の色の語彙 sub。配色に無ければ None（kinetic_treat が混色で代用）
                "hard_in": c["index"] in self._hard_in}

    def bg_color_at(self, t):
        """テーマの背景色（時刻 → 色）。各カットの切り替えのフレーム（次の行が実際に描かれる最初のフレーム。延ばす間は前の行の
        配色のまま。direction の無い曲は開始）で、そのカットの配色の背景色へ硬く切り替える。
        bg_transitions の区間は、2色の間を線形に補間する（区間が終わったら、次のカットが始まるまで終点の色のまま）。
        背景画像には戻さない（カットの空き・間奏・アウトロも単色）。"""
        k = self._switch_index(t)
        cut = self.plan[k]
        color = _hex(self.theme["palettes"][cut["bg"]]["bg"])
        j = bisect.bisect_right(self._tr_starts, t) - 1
        if j >= 0:
            t0, t1, ca, cb = self._transitions[j][:4]
            if cut["start"] <= t0:   # この区間より前に始まったカットの間だけ。次のカットの開始で硬く切り替わる
                u = min(max((t - t0) / (t1 - t0), 0.0), 1.0)
                color = tuple(a + (b - a) * u for a, b in zip(ca, cb))
        return color

    def text_color_at(self, t):
        """その時刻の本文色（点の層の色は palette_color_at＝テーマの points_color）。背景色の補間と同じ進み具合で、補間の区間は 2 つの配色の本文色の間を線形に補間する"""
        k = self._switch_index(t)
        cut = self.plan[k]
        color = _hex(self.theme["palettes"][cut["bg"]]["text"])
        j = bisect.bisect_right(self._tr_starts, t) - 1
        if j >= 0:
            t0, t1 = self._transitions[j][:2]
            ta, tb = self._transitions[j][4:6]
            if cut["start"] <= t0:
                u = min(max((t - t0) / (t1 - t0), 0.0), 1.0)
                color = tuple(a + (b - a) * u for a, b in zip(ta, tb))
        return color

    def palette_color_at(self, t, key):
        """その時刻の、配色の中のキー（text・sub・accent）の色。text_color_at と同じ進み（背景の補間の区間は 2 つの配色のそのキーの色の間を線形に補間）。
        点の層の色（テーマの points_color）に使う。key が text のときは text_color_at と同じ値"""
        if key == "text":
            return self.text_color_at(t)
        k = self._switch_index(t)
        cut = self.plan[k]
        pals = self.theme["palettes"]
        color = _hex(pals[cut["bg"]][key])
        j = bisect.bisect_right(self._tr_starts, t) - 1
        if j >= 0:
            t0, t1 = self._transitions[j][:2]
            fa, fb = self._transitions[j][6:8]
            ta, tb = _hex(pals[fa][key]), _hex(pals[fb][key])
            if cut["start"] <= t0:
                u = min(max((t - t0) / (t1 - t0), 0.0), 1.0)
                color = tuple(a + (b - a) * u for a, b in zip(ta, tb))
        return color

    # --- 間奏・アウトロ（テーマの経路。direction の interludes で指定した区間だけ） ---

    def _interlude_at(self, t):
        """(区間, 強さ 0〜1)。区間の外は (None, 0)。強さは INTERLUDE_FADE で出入り（曲末まで続く区間は出だしだけ）"""
        for sp in self.interlude_spans:
            if sp["t0"] <= t <= sp["t1"]:
                st = min((t - sp["t0"]) / INTERLUDE_FADE, 1.0)
                if not sp["to_end"]:
                    st = min(st, (sp["t1"] - t) / INTERLUDE_FADE)
                return sp, max(st, 0.0)
        return None, 0.0

    def interlude_zoom(self, t):
        """画面全体の寄りの倍率。往復（zoom_peak：区間の中点で最大、前半・後半とも smoothstep）か、
        一方向（zoom_ramp：開始から seconds かけて to まで。以後は保つ）"""
        f = 1.0
        for sp in self.interlude_spans:
            if not sp["t0"] <= t <= sp["t1"]:
                continue
            if sp["zoom_peak"] is not None:
                u = (t - sp["t0"]) / (sp["t1"] - sp["t0"])
                f *= 1.0 + (float(sp["zoom_peak"]) - 1.0) * _smooth(2 * u if u < 0.5 else 2 - 2 * u)
            elif sp["zoom_ramp"] is not None:
                zr = sp["zoom_ramp"]
                f *= 1.0 + (float(zr["to"]) - 1.0) * _smooth((t - sp["t0"]) / float(zr["seconds"]))
        return f

    def _duotone_colors(self, t):
        """duotone の2色。暗い側 ＝ その時刻の背景色、明るい側 ＝ その時刻の本文色（背景の補間と同じ進み具合）"""
        def to_hex(c):
            return "#%02X%02X%02X" % tuple(int(round(v)) for v in c)

        return to_hex(self.bg_color_at(t)), to_hex(self.text_color_at(t))

    def _themed_interlude(self, frame, t):
        sp, st = self._interlude_at(t)
        if sp is None or st <= 0.01 or kinetic_deco.is_deco("fx", sp["kind"]):
            return frame          # 増補の画面効果は背景ではなく完成した 1 枚にかける（_deco_fx）
        # 拍の弾み（beat_amt）は使わない。走査線なし（グリッチを使わない）
        return apply_interlude_effect(frame, sp["kind"], st, t, 0, 0.0, self._duotone_colors(t), scanlines=False)

    def effective_bg(self, t, lift=0):
        """間奏の duotone をかけた後の、背景の1画素の色（lift ＝ 紙の微粒子でずれた分。比が下がる側へ ±10。暗い地は +10、明るい地は −10）。効果の外では背景色（＋lift）そのまま"""
        px = np.array([min(max(int(round(v)) + lift, 0), 255) for v in self.bg_color_at(t)], dtype=np.float32)
        sp, st = self._interlude_at(t)
        if sp is None or st <= 0.01 or kinetic_deco.is_deco("fx", sp["kind"]):
            return tuple(int(v) for v in px)
        dark = np.array(_hex(self._duotone_colors(t)[0]), dtype=np.float32)
        light = np.array(_hex(self._duotone_colors(t)[1]), dtype=np.float32)
        lum = float(np.clip((px[0] * 0.299 + px[1] * 0.587 + px[2] * 0.114) / 255.0 * 1.25, 0, 1))
        tone = dark + (light - dark) * lum
        out = px * (1 - st) + tone * st
        return tuple(int(v) for v in np.clip(out, 0, 255))

    def _themed_background(self, t):
        """単色（＋紙の微粒子だけ）。補間中の色はキャッシュしない（色の数だけ 6MB の画像が溜まるため）"""
        color = tuple(int(round(v)) for v in self.bg_color_at(t))
        im = self._theme_solid.get(color)
        if im is not None:
            return self._copy_overlay(t, im.copy(), color)
        arr = np.empty((VIDEO_SIZE[1], VIDEO_SIZE[0], 3), dtype=np.int16)
        arr[:, :] = color
        if self._paper:
            arr += kinetic_bg.paper_texture(False)
        out = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        if len(self._theme_solid) < 12 and any(color == _hex(p["bg"]) for p in self.theme["palettes"].values()):
            self._theme_solid[color] = out   # 配色そのものの色だけキャッシュする
        out = out.copy() if color in self._theme_solid else out
        return self._copy_overlay(t, out, color)

    def _copy_overlay(self, t, im, color):
        """texture.copy：地の画（質感なし）にコピーの質感を足す。キャッシュには入れない（毎回足す）。copy を書かない曲はそのまま返す"""
        if not self._copy_tex:
            return im
        for it in self._copy_tex:
            if (sum(color) / 3 >= 128) if it["light"] else (color in it["bgs"]):
                arr = np.asarray(im).astype(np.float32) + self._copy_delta_at(t, it)
                return Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8))
        return im

    def _copy_delta_at(self, t, item):
        """時刻 t に足す質感（H, W, 1）。今は時刻によらず固定の画。紙の層だけを動かす口（呼び先で差し替える）"""
        return kinetic_bg.copy_texture(*item["args"][:2], item["args"][2], item["args"][3], item["args"][4])

    def _active(self, t):
        """時刻 t に描くカット（番号）。1カット1メッセージ：次のカットが見え始める（handoff）まで前のカットを描き、次は描かない。
        direction の無い曲は shown_until ＝ 終わり・handoff ＝ 開始（_compute_shown の既定）で、従来の「次の開始で替わる」と同じ"""
        k = bisect.bisect_right(self.starts, t + 0.2) - 1
        found = []
        for j in (k - 1, k):
            if 0 <= j < len(self.plan):
                c = self.plan[j]
                if c["start"] - 0.2 <= t and (t <= c["end"] or t < self.shown_until[j]):
                    found.append(j)
        if len(found) == 2:
            found = found[1:] if t >= self.handoff[found[1]] else found[:1]
        return found

    def _prev_bg_mode(self, k):
        """カット k の頭で、背景が何から替わるか（間が空いていれば画像）。ワイプが画に出るのは、これが自分の背景と違う行"""
        if k > 0 and self.plan[k]["start"] - self.plan[k - 1]["end"] <= GAP_FOR_REST:
            return self.plan[k - 1]["bg"]
        return "image"

    def _bg_mode_at(self, t):
        k = bisect.bisect_right(self.starts, t) - 1
        if k < 0:
            return "image", None, 1.0
        c = self.plan[k]
        mode = c["bg"]
        next_start = self.plan[k + 1]["start"] if k + 1 < len(self.plan) else float("inf")
        if t > c["end"] and next_start - c["end"] > INTERLUDE_MIN:
            return "image", None, 1.0
        prev = self._prev_bg_mode(k)
        p = (t - c["start"]) * FPS / 5
        if prev != mode and p < 1:
            return mode, prev, max(p, 0.0)
        return mode, None, 1.0

    def camera_at(self, t):
        """(背景カメラ, 画面全体の寄り, 画面全体の揺れx, 揺れy)"""
        k = bisect.bisect_right(self.starts, t) - 1
        if k < 0:
            first = self.starts[0] if self.starts else 1.0
            return camera_move("drift", t / max(first, 0.1), -1, 0), 1.0, 0.0, 0.0
        c = self.plan[k]
        sh = c.get("shot", k)
        lo, hi = self.shot_span.get(sh, (c["start"], c["end"]))
        u = (t - lo) / max(hi - lo, 0.1)
        since_land = t - c["land"]
        bg_cam = camera_move(c.get("camera", "drift"), u, since_land, sh)

        span_c = max((self.plan[k + 1]["start"] if k + 1 < len(self.plan) else c["end"]) - c["start"], 0.1)
        uc = min(max((t - c["start"]) / span_c, 0.0), 1.0)
        # 単色背景では背景カメラが見えないので、画面全体の寄りを強める
        g_zoom = 1.0 + c.get("creep", 0.02 if c["bg"] == "image" else 0.06) * uc
        sx = sy = 0.0
        iv = c.get("impact_vals")
        if iv:
            # 衝撃の段階をもつカット（slam）は、level に関係なく着地で寄りと揺れが効く（寄りは外接矩形で頭打ち済み）
            if since_land >= 0:
                g_zoom += self.impact_zoom.get(c["index"], float(iv["zoom"])) * math.exp(-since_land / 0.12)
                amp = float(iv["screen_shake_px"]) * math.exp(-since_land / 0.08)
                sx = amp * math.sin(t * 90)
                sy = amp * math.cos(t * 77)
        elif c["level"] == 3 and since_land >= 0:
            g_zoom += c.get("land_zoom", 0.07) * math.exp(-since_land / 0.12)
            amp = c.get("shake", 4 if self.kids else 14) * math.exp(-since_land / 0.08)
            sx = amp * math.sin(t * 90)
            sy = amp * math.cos(t * 77)
            g_zoom += c.get("beat_zoom", 0.012) * (self.bg.pulse(t) - 1.0) / max(self.bg.pulse_scale - 1.0, 1e-3)
        elif c["level"] == 1:
            g_zoom = 1.0 + c.get("creep", 0.015) * uc
        if c.get("step"):
            # 踏み込み（step）：着地の 0.1 秒後から寄りが 0.12 秒で戻り、縦の揺れが 0.15 秒で消える。step の無い行は通らない
            v = STEP_LEVELS[c["step"]]
            tl_ = t - c["step_at"] - STEP_ZOOM_DELAY
            if 0 <= tl_ < STEP_ZOOM_SEC:
                g_zoom += v["zoom"] * (1 - tl_ / STEP_ZOOM_SEC)
            if v["shake"] and 0 <= tl_ < STEP_SHAKE_SEC:
                sy += v["shake"] * (1 - tl_ / STEP_SHAKE_SEC) * math.sin(tl_ * 2 * math.pi * 20)
        if self.themed and self.interlude_spans:
            g_zoom *= self.interlude_zoom(t)   # 間奏・アウトロの寄り引き（指定した区間だけ 1.0 以外）
        return bg_cam, g_zoom, sx, sy

    def frame_at(self, t):
        if self._trans_recs:
            rec = self._trans_at(t)
            if rec is not None:
                return self._frame_trans(rec, t)
            self._trans_release()
        return self._frame_core(t)

    def _frame_core(self, t, no_flash=False):
        """つなぎを掛けない 1 枚（背景・装飾・点の層・字・上に重ねる層）。no_flash＝True は着地の白（flash）を描かない（つなぎの A 用）"""
        bg_cam, g_zoom, sx, sy = self.camera_at(t)
        if self.themed:
            bgf = self._themed_background(t)
            if self._backdrops is not None:
                bgf = self._backdrops.apply(bgf, t)
            if self._light_bands is not None:
                bgf = self._light_bands.apply(bgf, t, self._themed_background)
            bgf = self._deco_background(bgf, t)
            frame = self._themed_interlude(bgf, t)
        else:
            frame = self._plain_background(t, bg_cam)
        frame = self._foreground(frame, t, bg_cam, g_zoom, sx, sy, no_flash)
        return self._deco_fx(frame, t)

    def _deco_background(self, frame, t):
        """テーマ付きの曲の背景（単色＋紙の粒＋質感）に、増補の背景の絵（kinetic_deco。行の項目 bgfx）を重ねる。bgfx の無い曲は何も通らない"""
        if not self._deco_bg_on:
            return frame
        k = bisect.bisect_right(self.starts, t) - 1
        if k < 0:
            return frame
        c = self.plan[k]
        bgfx = c.get("bgfx") or ""
        if not bgfx.startswith("deco:") or not (t <= c["end"] or k in self._active(t)):
            return frame
        k0 = k
        while k0 > 0 and (self.plan[k0 - 1].get("bgfx") or "") == bgfx and abs(self.plan[k0 - 1]["end"] - self.plan[k0]["start"]) < 0.06:
            k0 -= 1
        pal = self.theme["palettes"][c["bg"]]
        return kinetic_deco.draw_bg(bgfx[5:], frame, self.sprites.fonts, t, self.plan[k0]["start"], c, _hex(pal["text"]),
                                    tuple(int(round(v)) for v in self.bg_color_at(t)), _hex(pal.get("accent", pal["text"])))

    def _deco_fx(self, frame, t):
        """direction の interludes の kind に増補の画面効果（kinetic_deco の fx 群）を書いた区間の中だけ、完成した 1 枚にかける。書いていない曲は何も通らない"""
        if not self._deco_fx_spans:
            return frame
        sp, st = self._interlude_at(t)
        if sp is None or st <= 0.01 or not kinetic_deco.is_deco("fx", sp["kind"]):
            return frame
        return kinetic_deco.apply_fx(sp["kind"], frame, st, t, sp["t0"], self.sprites.fonts, tuple(int(round(v)) for v in self.text_color_at(t)),
                                     tuple(int(round(v)) for v in self.bg_color_at(t)), _hex(self.theme["palettes"][self.plan[max(0, self._switch_index(t))]["bg"]].get("accent", "#FFFFFF")))

    # --- 場面のつなぎ（カット間の転換。direction の行の項目 trans） ---

    def _trans_blocker(self, j, items):
        """行 j（self.plan の位置）の頭の境目につなぎを掛けられない理由。掛けられるなら None。条件は trans_blocker（モジュールの関数。1か所）"""
        def item_of(cut):
            return items[cut["index"] - 1] if cut is not None and 0 < cut["index"] <= len(items) else {}

        return trans_blocker(self.plan, j, self.interludes, getattr(self, "interlude_spans", ()),
                             prev_item=item_of(self.plan[j - 1] if j > 0 else None), cur_item=item_of(self.plan[j]))

    def _trans_ctx(self, j):
        """つなぎの文脈（今の地の色・前の地の色・差し色）。差し色は既存の配色（accent、無ければ本文色）から、どちらの地にも読める色を選ぶ"""
        import look as look_mod

        c, p = self.plan[j], self.plan[j - 1]
        if not self.themed:
            return self._trans_ctx_plain(c, p, look_mod)
        pal, ppal = self.theme["palettes"][c["bg"]], self.theme["palettes"][p["bg"]]

        def readable(col):
            return look_mod.contrast(col, pal["bg"]) >= 1.8 and look_mod.contrast(col, ppal["bg"]) >= 1.4

        first = [x for x in (pal.get("accent"), pal["text"]) if x]
        second = [x for x in (pal["text"], pal.get("accent")) if x]
        acc = next((x for x in first if readable(x)), pal["text"])
        acc2 = next((x for x in second if readable(x)), pal["text"])
        return kinetic_trans.Ctx(_hex(pal["bg"])[:3], _hex(ppal["bg"])[:3], _hex(acc)[:3], _hex(acc2)[:3])

    def _trans_ctx_plain(self, c, p, look_mod):
        """テーマの無い曲（従来の経路）のつなぎの文脈。地の色は、パレットの行ならパレットの地、背景が画像の行は画像の暗さの代表（パレット0の地。画像の平均は取らない）。
        差し色は、既存のカットの色（差し色 → 本文色）から、どちらの地にも読める色を選ぶ（テーマ付きの _trans_ctx と同じ選び方）"""
        def face(cut):
            colors, palette_bg = plain_cut_colors(cut, self.palette, self.kids, self._style)
            bg = palette_bg if palette_bg is not None else self.palette[0][0]
            return bg, colors[0], colors[2]

        bg, text, acc_ = face(c)
        pbg, ptext, pacc = face(p)

        def readable(col):
            return look_mod.contrast(col, bg) >= 1.8 and look_mod.contrast(col, pbg) >= 1.4

        first = [x for x in (acc_, text) if x]
        second = [x for x in (text, acc_) if x]
        acc = next((x for x in first if readable(x)), text)
        acc2 = next((x for x in second if readable(x)), text)
        return kinetic_trans.Ctx(_hex(bg)[:3], _hex(pbg)[:3], _hex(acc)[:3], _hex(acc2)[:3])

    def _trans_prepare(self):
        """場面のつなぎの検査と準備（プランの trans を持つ行だけ。無い曲は空のまま何も通らない）。検査は止める：名前が登録表にある・掛ける条件（_trans_blocker）。
        つなぎは前の行の退場と今の行の入りを置き換える（前の行の退場は swap、今の行の入りは cut）。置き換えは描画器の持つ _Cut の cut だけで、プランは書き換えない。
        パラメータ（向き・本数・中心・回転量ほか）はここで kinetic_points._crc(種, 行番号, 名前, 項目) から決める（プランには入れない）"""
        self._trans_recs = []
        self._trans_t0s = []
        self._trans_end = {}
        self._trans_notes = []
        self._trans_dropped = []          # 読める時間の予算で掛けなかった境目の注（_trans_windows が書く）
        self._trans_skipped = 0           # 描く直前の再確認で外れて、つなぎを掛けずに描いたフレームの数
        self._trans_skipped_rows = set()   # そのときの行番号（書き出しの最後に trans_skipped_lines が報告する）
        sel = [(j, c) for j, c in enumerate(self.plan) if c.get("trans")]
        if not sel:
            return
        from look import LookError

        if not self.themed and not all(c.get("trans_auto") for _j, c in sel):
            raise LookError(f"direction: 行{next(c for _j, c in sel if not c.get('trans_auto'))['index']} の trans はテーマを使う曲でだけ使えます")
        ok = kinetic_parts.names("trans", direction=True)
        items = _direction_items(self._dir, len(self.plan_all)) if getattr(self, "_dir", None) else []
        keep = []
        for j, c in sel:
            name = c["trans"]
            if c.get("trans_auto"):
                # 自動の割り当てが置いたつなぎ（kinetic_auto）。ユーザーが直せる direction が無いので、掛けられなくなっていたら止めずに外して注を残す
                why = None if name in kinetic_trans.KINDS else f"つなぎ '{name}' は作っていません"
                why = why or self._trans_blocker(j, items)
                if why:
                    self._trans_dropped.append(f"行{c['index']}：自動のつなぎ '{name}' は掛けませんでした。{why}")
                    continue
            else:
                if name not in ok:
                    raise LookError(f"direction: 行{c['index']} の trans '{name}' は未対応です（使える名前：{', '.join(ok)}）")
                why = self._trans_blocker(j, items)
                if why:
                    raise LookError(f"direction: 行{c['index']} の trans '{name}' を掛けられません。{why}")
            keep.append((j, c))
        sel = keep
        if not sel:
            return
        self._cuts_orig = [o.cut for o in self.cuts]       # 置き換える前の cut（予算で外した境目の置き換えを戻すため）
        for j, c in sel:
            dur = c["end"] - c["start"]
            sec, clipped = kinetic_trans.duration(c["trans"], dur, c.get("trans_sec"))
            if clipped:
                self._trans_notes.append(f"行{c['index']}：trans の長さ {c.get('trans_sec', kinetic_trans.DEFAULT_SEC[c['trans']])} 秒は範囲の外なので {sec:.3f} 秒に収めた"
                                         f"（{kinetic_trans.SEC_MIN}〜min({kinetic_trans.SEC_MAX}, 行の長さ × {kinetic_trans.CUT_RATIO})）")
            self._trans_recs.append({"j": j, "name": c["trans"], "sec": sec, "sec0": sec, "clipped": clipped, "t0": c["start"], "t1": c["start"] + sec,
                                     "params": kinetic_trans.params(c["trans"], TRANS_SEED + int(c.get("trans_seed", 0)), c["index"], VIDEO_SIZE),
                                     "ctx": self._trans_ctx(j), "auto": bool(c.get("trans_auto"))})
            over_prev, over_cur = kinetic_parts.trans_replacement(self.plan[j - 1], c)
            if over_cur and c.get("entrance") not in (None, "cut"):
                self._trans_notes.append(f"行{c['index']}：入り {c['entrance']} はつなぎに置き換えられる（入りの動きは出ない。行の最後まで続く入りも含めて）")
        self._trans_apply()

    def _trans_apply(self):
        """置き換えを（元の cut から）やり直して当てる。何を替えるかは kinetic_parts.trans_replacement が1か所で決める（台帳 parts_used も同じ関数）。
        _Cut の cut を新しい dict に差し替える（plan の dict は変えない）。予算で外した境目があるときは、外したあとの _trans_recs でもう一度呼ぶ"""
        for o, c0 in zip(self.cuts, self._cuts_orig):
            o.cut = c0
        for r in self._trans_recs:
            j = r["j"]
            over_prev, over_cur = kinetic_parts.trans_replacement(self.plan[j - 1], self.plan[j])
            self.cuts[j - 1].cut = dict(self.cuts[j - 1].cut, **over_prev)
            self.cuts[j].cut = dict(self.cuts[j].cut, **over_cur)

    def _trans_budget(self, j):
        """行 j のつなぎの長さの予算（秒）＝（つなぎの転換を除いた、その行の読める区間の終わり。歌い終わりで切る）−（読める時間の下限）−（今の行が最初に描かれる時刻 handoff）。
        読める区間は _read_run（走査）で、置き換えを当てた状態の cut を、handoff から数える。入りの長さを特別扱いしない（つなぎが入りを置き換える）。
        30fps の 1 コマぶん（下限は「n コマ ÷ FPS」で数えるため）を引いて、つなぎが終わった次のコマから下限ぶん読めるようにする。読める区間が無ければ −∞"""
        sec, a, b = self._read_run(j, t_from=self.handoff[j])
        if a is None:
            return -math.inf
        return b - (TRANS_READ_MIN_SEC - 1.0 / FPS) - self.handoff[j]

    def _trans_windows(self):
        """つなぎの時間（今の行が実際に描かれる最初のフレーム handoff から、長さの分）を決める。
        ①長さ＝min(部品の長さ, 行の長さ×割合, 読める時間の予算)。**下限を割るときは止めず、縮めて注を出す。予算が部品の長さの下限を下回る境目だけ、掛けずに注を出す**
        （外したときは置き換えを戻して、表示の時刻をやり直す）②whip・wipe_diagonal（明るさの変化が大きい）・背景の全面切替・着地の白は、前の切り替えから MIN_FLASH_GAP 以上空ける（止める）。
        点の層の走査の範囲は、つなぎの最大の長さ ＋1 フレームだけ手前に広げる（A の時刻が走査の範囲の外に落ちないように）"""
        if not self._trans_recs:
            return
        from look import LookError

        while True:
            drop = []
            self._trans_end = {}
            for r in self._trans_recs:
                j = r["j"]
                c = self.plan[j]
                r["t0"] = self.handoff[j]
                bud = self._trans_budget(j)
                r["budget"] = bud
                if bud < kinetic_trans.SEC_MIN - 1e-9:
                    drop.append(r)
                    continue
                r["sec"], r["clipped"] = kinetic_trans.duration(r["name"], c["end"] - c["start"], c.get("trans_sec"), budget=bud)
                r["t1"] = r["t0"] + r["sec"]
                r["by_budget"] = r["sec"] < r["sec0"] - 1e-9
            if not drop:
                break
            for r in drop:
                idx = self.plan[r["j"]]["index"]
                self._trans_recs.remove(r)
                self._trans_notes[:] = [n for n in self._trans_notes if not n.startswith(f"行{idx}：")]
                bud = r["budget"]
                self._trans_dropped.append(
                    f"行{idx}：trans '{r['name']}' は掛けませんでした。読める時間の予算が {max(bud, 0.0):.2f} 秒で、つなぎの長さの下限 {kinetic_trans.SEC_MIN} 秒を下回ります"
                    f"（この行は歌い終わりまでに、つなぎのあと {TRANS_READ_MIN_SEC} 秒読める区間を残せない）")
            # 外した境目の置き換えを戻し、見え始め・表示の終わりをやり直す（次の周で、残りの境目の予算を測り直す）
            self._trans_apply()
            self.entry_log = {}
            if getattr(self, "_strict", False):
                self._check_entry_margins()
            self._compute_shown()
            if not self._trans_recs:
                return
        for r in self._trans_recs:
            idx = self.plan[r["j"]]["index"]
            self._trans_end[r["j"]] = r["t1"]
            if r["by_budget"]:
                self._trans_notes.append(f"行{idx}：trans '{r['name']}' の長さを読める時間の予算（{r['budget']:.3f} 秒）に収めて {r['sec']:.3f} 秒に縮めた")
        for r in self._trans_recs:
            sec, a, b = self._read_run(r["j"])      # 検査・報告は同じ関数（走査）。範囲は歌い終わりまで
            r["read"] = sec
            r["read_tail"] = self._read_run(r["j"], to_shown=True)[0]
            if sec < TRANS_READ_MIN_SEC - 1e-9:
                self._trans_notes.append(f"行{self.plan[r['j']]['index']}：trans '{r['name']}' のあと、歌い終わりまでに読める区間が {sec:.2f} 秒で下限 {TRANS_READ_MIN_SEC} 秒を割っています"
                                         f"（予算で縮めたあとの走査の値。要確認）")
        self._trans_recs.sort(key=lambda r: r["t0"])
        self._trans_t0s = [r["t0"] for r in self._trans_recs]
        self._check_switch_gaps()
        if self._scan_range is not None and self._scan_range[1] >= self._scan_range[0]:
            a, b = self._scan_range
            self._scan_range = (max(a - kinetic_trans.SEC_MAX - 1.0 / FPS, 0.0), b)

    def _bg_switch_times(self):
        """背景の全面切替（隣り合う行の背景色が硬く替わり、明るさ Y の差が BG_SWITCH_DELTA 以上のもの）の [(時刻, 行番号)]。補間（bg_transitions）の間は含めない。
        時刻は次の行が実際に描かれる最初のフレーム（handoff）"""
        import look as look_mod

        out = []
        for j in range(1, len(self.plan)):
            a, b = self.plan[j - 1], self.plan[j]
            ya, yb = (look_mod._rel_lum(self.theme["palettes"][x["bg"]]["bg"]) for x in (a, b))
            if abs(yb - ya) < BG_SWITCH_DELTA:
                continue
            t = self.handoff[j]
            if any(t0 - 1e-6 <= t <= t1 + 1e-6 for t0, t1, *_ in self._transitions):
                continue
            out.append((t, b["index"]))
        return out

    def _check_switch_gaps(self):
        """明るさの変化が大きい切り替え（着地の白・whip・wipe_diagonal などの FLASHY のつなぎ・背景の全面切替）は、前の切り替えから MIN_FLASH_GAP 以上空ける（止める）。
        着地の白どうしの間隔は build_plan が見ているので、つなぎ・背景の全面切替が絡む組だけここで止める。つなぎのある曲だけに掛かる"""
        from look import LookError

        events = [(c["land"], f"行{c['index']}の着地の白", False) for c in self.plan if c.get("flash")]
        events += [(r["t0"], f"行{self.plan[r['j']]['index']}の{r['name']}", True) for r in self._trans_recs if r["name"] in kinetic_trans.FLASHY]
        if self.themed:
            events += [(t, f"行{idx}の背景の全面切替", True) for t, idx in self._bg_switch_times()]
        events.sort()
        for (ta, na, wa), (tb, nb, wb) in zip(events, events[1:]):
            if (wa or wb) and tb - ta < MIN_FLASH_GAP - 1e-9:
                raise LookError(f"direction: {na}（{ta:.2f} 秒）と {nb}（{tb:.2f} 秒）の間が {tb - ta:.2f} 秒で、{MIN_FLASH_GAP} 秒を割ります"
                                f"（明るさの変化が大きい切り替えは前の切り替えから {MIN_FLASH_GAP} 秒以上空ける）。止めました")

    def _trans_at(self, t):
        k = bisect.bisect_right(self._trans_t0s, t + 1e-6) - 1
        if k < 0:
            return None
        r = self._trans_recs[k]
        return r if t < r["t1"] - 1e-6 else None

    def _trans_ok_now(self, r):
        """描く直前の再確認（プランを信用しない）：前の行の終わりと今の開始の差が TRANS_GAP_SEC 未満のまま。外れていれば、黙って変な画を出さずつなぎを掛けない"""
        j = r["j"]
        return j > 0 and abs(self.plan[j - 1]["end"] - self.plan[j]["start"]) < TRANS_GAP_SEC

    def _trans_A(self, r):
        """A＝前の行の最後の状態の完成フレーム（着地の白は描かない）。転換ごとに 1 枚だけ持つ（_fx_cache に載せる。行 j−1 の鍵で、_fx_evict が捨てない）。
        時刻は _last_state_t(j−1)。ただし今の行が描かれ始める時刻より手前に収める"""
        j = r["j"]
        key = ("trans_A", j - 1)
        hit = self._fx_cache.get(key)
        if hit is None:
            for k in [k for k in self._fx_cache if k[0] == "trans_A"]:
                del self._fx_cache[k]
            tA = min(self._last_state_t(j - 1), self.handoff[j] - 1e-3)
            hit = self._frame_core(tA, no_flash=True)
            self._fx_cache[key] = hit
        return hit

    def _trans_release(self):
        """転換が終わったら A を捨てる"""
        if self._fx_cache:
            for k in [k for k in self._fx_cache if k[0] == "trans_A"]:
                del self._fx_cache[k]

    def _frame_trans(self, r, t):
        if not self._trans_ok_now(r):
            self._trans_skipped += 1
            self._trans_skipped_rows.add(self.plan[r["j"]]["index"])
            return self._frame_core(t)
        p = round((t - r["t0"]) / r["sec"], 9)
        A = self._trans_A(r)
        if not p > 0:
            return A.copy()
        B = self._frame_core(t)
        return kinetic_trans.blend(r["name"], A, B, p, r["params"], r["ctx"], dp=1.0 / (FPS * r["sec"]))

    def check_trans_flicker(self, t_start=None, t_end=None):
        """書き出しの前の検査：つなぎ1回ごとに、A を TRANS_FLICKER_PRE_SEC 秒 → つなぎの全フレーム → B を TRANS_FLICKER_PRE_SEC 秒 の並びを、書き出し後の検査器
        （measure_flicker の FlickerMeter。--strict-g12 と同じ評価＝画面全体・540×960 の9窓・360×480 の12窓）に通す。
        360×480 の12窓か合否の窓のどれかで 1秒に 3 回以上の激しい明暗の変化があれば LookError で止める（どの行の何のつなぎか、何回／秒かを書く）。2 回は look_report の注に出す。
        つなぎの途中の画は本番と同じ blend（シャッター込み）で描く。B はつなぎが終わる時刻の画で固定する（測定台と同じ）。
        「1回の転換の中の往復」は MIN_FLASH_GAP（切り替えの間隔）の検査には掛からないので、ここで見る。t_start・t_end を渡すと、その区間にかかるつなぎだけを見る"""
        if not self._trans_recs or not TRANS_FLICKER_CHECK:
            return []
        import measure_flicker as mf
        from concurrent.futures import ThreadPoolExecutor
        from look import LookError

        def row_of(im):
            return mf.window_means(mf.small_from_frame(np.asarray(im)))        # 窓の平均（純粋な計算。別スレッドで並べて行う。画を描く側とは共有しない）

        notes = []
        pool = ThreadPoolExecutor(max_workers=TRANS_FLICKER_THREADS, thread_name_prefix="trans_flicker")
        try:
            return self._check_trans_flicker(pool, row_of, mf, LookError, notes, t_start, t_end)
        finally:
            pool.shutdown(wait=True)

    def _flicker_worst(self, r, pool, row_of, mf):
        """つなぎ r 1回ぶんの事前検査（A を前に・つなぎの全フレーム・B を後ろに並べて、書き出し後の検査器と同じ評価に通す）。戻り値 (1秒の最大の往復回数, その窓の名前)"""
        A = self._trans_A(r)
        B = self._frame_core(r["t1"])
        # 窓の平均（縮小・線形化。重い）は並べて計算し、画は 1 枚ずつ（_frame_core・blend は描画器の状態を使うので並べない）順に描く
        f_a, f_b = pool.submit(row_of, A), pool.submit(row_of, B)
        futs = []
        k = int(math.ceil(r["t0"] * FPS - 1e-9))
        while k / FPS < r["t1"] - 1e-9:
            p = round((k / FPS - r["t0"]) / r["sec"], 9)
            im = A if not p > 0 else kinetic_trans.blend(r["name"], A, B, p, r["params"], r["ctx"], dp=1.0 / (FPS * r["sec"]))
            futs.append(pool.submit(row_of, im))
            k += 1
        row_a, row_b = f_a.result(), f_b.result()
        m = mf.FlickerMeter(FPS, strict_g12=True)
        m.rows += [row_a] * int(round(TRANS_FLICKER_PRE_SEC * FPS))
        m.rows += [f.result() for f in futs]
        m.rows += [row_b] * int(round(TRANS_FLICKER_PRE_SEC * FPS))
        s = m.result()["summary"]
        g = s["g12_warn"]
        worst = max(g["max_events_1s"], s["worst_max_events_1s"])
        where = g["worst_window"] if g["max_events_1s"] >= s["worst_max_events_1s"] else s["worst_window"]
        return worst, where

    def _check_trans_flicker(self, pool, row_of, mf, LookError, notes, t_start, t_end):
        for r in self._trans_recs:
            if r.get("auto"):
                continue            # 自動のつなぎは描画器を組んだ直後に見てある（_resolve_auto_trans。範囲に関わらず全部）
            if t_start is not None and r["t1"] < t_start - 1e-9:
                continue
            if t_end is not None and r["t0"] > t_end + 1e-9:
                continue
            if not self._trans_ok_now(r):
                self._trans_skipped_rows.add(self.plan[r["j"]]["index"])       # 検査しない境目も報告に載せる（描くときも同じ理由で掛けない）
                continue
            worst, where = self._flicker_worst(r, pool, row_of, mf)
            row = self.plan[r["j"]]["index"]
            if worst >= mf.FAIL_N:
                raise LookError(f"direction: 行{row} の trans '{r['name']}'（{r['t0']:.2f} 秒）は、つなぎの中で窓（{where}）の明るさが 1秒に {worst} 回以上、大きく往復します"
                                f"（点滅の規則：3回/秒以上は出さない。360×480 の窓で測っています）。行の項目 trans_seed を変えて向き・本数を引き直すか、別のつなぎにしてください。止めました")
            if worst >= mf.WARN_N:
                notes.append(f"行{row}：trans '{r['name']}' はつなぎの中で窓（{where}）の明るさが 1秒に {worst} 回往復する（警告。3回で止める）")
        self._trans_release()
        self._trans_notes.extend(n for n in notes if n not in self._trans_notes)
        return notes

    def _resolve_auto_trans(self):
        """自動のつなぎ（trans_auto。kinetic_auto が置く）の点滅の事前検査。描画器を組んだ直後に、**範囲に関わらず**全部見る（部分書き出しと全編で同じ結果にするため）。
        direction で名指ししたつなぎは、不合格なら止めて監督に trans_seed を引き直させる。自動のつなぎには直す人がいないので、止めずに：
        向き・本数を引き直す（種 1〜AUTO_TRANS_RESEEDS。決まった順なので同じ入力なら同じ結果）→ 直らなければそのつなぎだけ掛けない（注を残す）。
        2 回/秒は警告として注に残す。TRANS_FLICKER_CHECK が False の道具では見ない"""
        autos = [r for r in self._trans_recs if r.get("auto")]
        if not autos or not TRANS_FLICKER_CHECK:
            return
        import measure_flicker as mf
        from concurrent.futures import ThreadPoolExecutor

        def row_of(im):
            return mf.window_means(mf.small_from_frame(np.asarray(im)))

        pool = ThreadPoolExecutor(max_workers=TRANS_FLICKER_THREADS, thread_name_prefix="trans_flicker")
        dropped = []
        try:
            for r in autos:
                if not self._trans_ok_now(r):
                    continue
                row = self.plan[r["j"]]["index"]
                worst, where = self._flicker_worst(r, pool, row_of, mf)
                k = 0
                while worst >= mf.FAIL_N and k < AUTO_TRANS_RESEEDS:
                    k += 1
                    r["params"] = kinetic_trans.params(r["name"], TRANS_SEED + k, row, VIDEO_SIZE)
                    worst, where = self._flicker_worst(r, pool, row_of, mf)
                if worst >= mf.FAIL_N:
                    dropped.append((r, worst, where))
                    continue
                if k:
                    self._trans_notes.append(f"行{row}：自動のつなぎ '{r['name']}' は向き・本数を {k} 回引き直して点滅の規則に収めた（種 {TRANS_SEED + k}）")
                if worst >= mf.WARN_N:
                    self._trans_notes.append(f"行{row}：trans '{r['name']}' はつなぎの中で窓（{where}）の明るさが 1秒に {worst} 回往復する（警告。3回で外す）")
        finally:
            pool.shutdown(wait=True)
        self._trans_release()
        if not dropped:
            return
        for r, worst, where in dropped:
            idx = self.plan[r["j"]]["index"]
            self._trans_recs.remove(r)
            self._trans_notes[:] = [n for n in self._trans_notes if not n.startswith(f"行{idx}：")]
            self._trans_dropped.append(f"行{idx}：自動のつなぎ '{r['name']}' は掛けませんでした。つなぎの中で窓（{where}）の明るさが 1秒に {worst} 回以上往復し、"
                                       f"向き・本数の引き直し {AUTO_TRANS_RESEEDS} 回でも直りませんでした（点滅の規則：3回/秒以上は出さない）")
        # 外した境目の置き換えを戻し、見え始め・表示の終わり・つなぎの時間をやり直す
        self._trans_apply()
        self.entry_log = {}
        self._compute_shown()
        self._trans_end = {}
        self._trans_t0s = [r["t0"] for r in self._trans_recs]
        self._trans_windows()
        self._trans_notes[:] = list(dict.fromkeys(self._trans_notes))

    def trans_skipped_lines(self):
        """描く直前の再確認（_trans_ok_now）で外れて、つなぎを掛けずに書き出した境目の報告（書き出しの最後に出す）。外れが無ければ空。歌詞は書かない"""
        if not self._trans_skipped_rows:
            return []
        rows = sorted(self._trans_skipped_rows)
        return [f"場面のつなぎ：描く直前の再確認で外れ、つなぎを掛けずに書き出した境目が {len(rows)} 件あります（行{'・'.join(str(n) for n in rows)}。"
                f"掛けなかったフレーム {self._trans_skipped} 枚）。プランの前の行の終わりと今の開始の差が {TRANS_GAP_SEC} 秒以上になっています。プランを作り直してください"]

    def trans_report_lines(self):
        """look_report に足す節（つなぎがあるときだけ）。歌詞は書かない"""
        out = ["", "## 場面のつなぎ", "",
               "つなぎは前の行の退場と今の行の入りを置き換える。長さ＝min(部品の長さ, 行の長さ × 0.45, 読める時間の予算)（下限 0.12、上限 0.6）。"
               f"予算＝歌い終わりまでの読める区間の終わり − {TRANS_READ_MIN_SEC} 秒 − 今の行が描かれ始める時刻（縮めて注を出す。予算が 0.12 秒を下回る境目は掛けない）。"
               "読める区間＝つなぎが終わってから歌い終わりまで（走査 _read_run。保持の動き・carry の移動は除く。下限 "
               f"{TRANS_READ_MIN_SEC} 秒）。余韻を含む値は参考（合否に使わない）。", "",
               "| 行 | 部品 | 開始 | 終わり | 長さ（秒） | 範囲に収めた | 予算（秒） | 読める区間（秒・歌い終わりまで） | 余韻を含む（参考） |", "|---|---|---|---|---|---|---|---|---|"]
        for r in self._trans_recs:
            out.append(f"| {self.plan[r['j']]['index']} | {r['name']} | {r['t0']:.2f} | {r['t1']:.2f} | {r['sec']:.3f} | {'はい' if r['clipped'] else ''} | "
                       f"{r['budget']:.3f} | {r['read']:.2f} | {r['read_tail']:.2f} |")
        for n in self._trans_dropped + self._trans_notes:
            out.append("")
            out.append(n)
        return out

    def short_shown_lines(self):
        """歌い終わりより早く消える行と、その不足秒数（歌い終わり − 表示の終わり）。歌い終わりを持つプラン（sung_end）だけ。表示が歌い終わりまで続かない行は、
        歌っている間に読めない時間がある（つなぎの予算もその分小さくなる）。歌詞は書かない"""
        rows = []
        for j, c in enumerate(self.plan):
            se = c.get("sung_end")
            if se is not None and se - self.shown_until[j] > 1e-6:
                rows.append((c["index"], se - self.shown_until[j]))
        if not any(c.get("sung_end") is not None for c in self.plan):
            return []
        out = ["", "## 歌い終わりより早く消える行", ""]
        if rows:
            out += ["表示の終わり（次の行へ延ばした分を含む）が歌い終わりより早い行と、その不足秒数。", "", "| 行 | 不足（秒） |", "|---|---|"]
            out += [f"| {n} | {s_:.2f} |" for n, s_ in rows]
        else:
            out.append("なし")
        return out

    def _plain_background(self, t, bg_cam):
        """従来の背景（添字のパレット・背景画像・間奏の効果・ワイプ）"""
        mode, prev, p = self._bg_mode_at(t)
        kc = bisect.bisect_right(self.starts, t) - 1
        cur_cut = self.plan[kc] if 0 <= kc < len(self.plan) and mode == self.plan[kc]["bg"] else None
        ki = bisect.bisect_right(self.interlude_starts, t) - 1
        in_interlude = ki >= 0 and self.interludes[ki][0] <= t <= self.interludes[ki][1] and mode == "image" and prev is None
        bar_j = None
        if in_interlude and not self.kids and self.bar_pool:
            # 小節ごとに、絵・カメラの動き・エフェクトを順に替える。替わり目で一瞬寄る
            s0 = self.interludes[ki][0]
            bar_j = int((t - s0) / self.bar_sec)
            u = (t - s0 - bar_j * self.bar_sec) / self.bar_sec
            name = INTERLUDE_CAMERAS[(ki * 3 + bar_j) % len(INTERLUDE_CAMERAS)]
            zoom, px, py, ang = camera_move(name, u, -1, bar_j)
            zoom *= 1.0 + 0.10 * math.exp(-(u * self.bar_sec) / 0.12)
            bg_cam = (zoom, px, py, ang)
            img = self.bar_pool[(ki * 5 + bar_j) % len(self.bar_pool)]
            frame = ImageEnhance.Brightness(self.bg.frame(mode, t, bg_cam, None, img)).enhance(INTERLUDE_BAR_BRIGHTEN)
        elif in_interlude:
            frame = self.bg.frame(mode, t, bg_cam, None, self.interlude_images[ki])
        else:
            frame = self.bg.frame(mode, t, bg_cam, cur_cut)
        k = bisect.bisect_right(self.interlude_starts, t) - 1
        if k >= 0 and mode == "image" and prev is None:
            s0, e0, effect = self.interludes[k]
            if s0 <= t <= e0:
                strength = min((t - s0) / INTERLUDE_FADE, (e0 - t) / INTERLUDE_FADE, 1.0)
                bi = bisect.bisect_right(self.bg.beats, t) - 1
                beat_amt = 0.0
                if bi >= 0:
                    beat_amt = math.exp(-(t - self.bg.beats[bi]) / 0.12)
                pal = self.palette
                if self.kids:
                    effect = ("sparkle", "kaleido_soft", "duotone")[k % 3]
                elif bar_j is not None:
                    # 絵とエフェクトの組み合わせが同じ周期で固定されないよう、4小節ごとにずらす
                    effect = INTERLUDE_BAR_EFFECTS[(k + bar_j + bar_j // 4) % len(INTERLUDE_BAR_EFFECTS)]
                frame = apply_interlude_effect(frame, effect, strength, t, bi, beat_amt,
                                               (pal[0][0], pal[0][3]) if k % 2 else (pal[1][0], pal[2][0]))
        if prev is not None:
            prev_cut = self.plan[kc - 1] if kc > 0 else None
            old = self.bg.frame(prev, t, bg_cam, prev_cut if prev_cut and prev_cut["bg"] == prev else None)
            kind = cur_cut.get("wipe", "straight") if cur_cut else "straight"
            mask = kinetic_bg.wipe_mask(kind, _ease_out(p), kc)
            frame = Image.composite(frame, old, mask)
        return frame

    def _scene_font(self, j):
        """scene の行の書体（テーマ付きは行の役の書体、従来の経路は強さに合う書体）。行ごとに 1 回"""
        hit = self._scene_fonts.get(j)
        if hit is None:
            c = self.plan[j]
            hit = self._look_context(c)["font"] if self.themed else (FONT_QUIET if c["level"] == 1 else FONT_HEAVY)
            self._scene_fonts[j] = hit
        return hit

    def _draw_scene(self, frame, j, t):
        c = self.plan[j]
        text_color, _stroke, accent = self.cuts[j].colors
        tl = self._cut_time(j, t) - c["start"]
        if tl < -0.2:
            return
        kinetic_scene.draw_scene(c["scene"], frame, self.sprites.fonts, c, max(tl, 0.0), max(c["end"] - c["start"], 0.1), _hex(text_color), _hex(accent),
                                 self._deco_bg(j, t), self._scene_font(j))

    def _deco_bg(self, j, t):
        """増補の装飾・背景の絵が読む背景色（RGB）。テーマ付きは時刻の背景色、従来の経路は単色の行の色（背景が絵の行は暗い色で代用）"""
        if self.themed:
            return tuple(int(round(v)) for v in self.bg_color_at(t))
        pb = self.cuts[j].palette_bg
        return _hex(pb) if isinstance(pb, str) else (tuple(pb) if pb else (16, 16, 20))

    def _foreground(self, frame, t, bg_cam, g_zoom, sx, sy, no_flash=False):
        active = self._active(t)
        if self._backs:
            self._draw_back(frame, t, active)    # 裏写り（C2）。背景のすぐ上、decor・点の層・読み字より下
        for j in active:
            text_color, _stroke, accent = self.cuts[j].colors
            dctx = None
            if kinetic_deco.is_deco("decor", self.plan[j].get("decor")):
                dctx = {"bg": self._deco_bg(j, t), "rect": self._screen_rect(self.cuts[j]) if self.cuts[j].glyphs else None}
            self.decor.draw(frame, self.plan[j], self._cut_time(j, t), _hex(text_color), _hex(accent), bg_cam, dctx)
        if self.halftone:
            color_ = tuple(int(round(v)) for v in self.palette_color_at(t, self.theme.get("points_color", "text")))
            kinetic_points.render_halftone(frame, t, color_, self.halftone)   # 網点。点の層の下
        if self.points:
            self._draw_points(frame, t)   # 点の層。decor の上、カウンターと読み字の下
        if self.counter is not None:
            avoid, clip = self._counter_rects(t)
            self.counter_skipped += self.counter.draw(frame, t, avoid, clip, shatter_pieces)   # 外の層。文字の下
        grain = 0.0
        for j in active:
            for p, dim in self._stack_prev.get(j, ()):
                # 残した列（stack）。前の行の最後の状態（表示の終わりの1フレーム前。退場は swap だけなので掛け率は 1）を dim で描く
                self.cuts[p].draw(frame, self._last_state_t(p), self.sprites, bg_cam, dim=dim)
            for rec in self._up_of.get(j, ()):
                # 送った行の写し（page.axis: "up"）。歌っている行 j の入りのコマ（handoff）から、消す時刻の前まで。動かさずに跳ぶ（関門①）
                if self.handoff[j] - 1e-9 <= t < rec["until"]:
                    rec["cut"].draw(frame, self._last_state_t(rec["p"]), self.sprites, bg_cam, dim=rec["dim"], alpha_step=100)
            if self._page_of:
                self._fx_evict(j)
                for p, pdx, pa in self._page_state(j, t):
                    # 送られた行（page。U1）。前の行の最後の状態を、時間で変わるずれと濃さで描く（0.01 刻み）。
                    # focus・trace（T39）を書いた group の行だけ、行の形の画像（V1）から描く。書いていない行は従来どおり
                    fx = self._sent_fx(j, p, t) if self._page_fx else None
                    if fx is None:
                        self.cuts[p].draw(frame, self._last_state_t(p), self.sprites, bg_cam, dim=pa, dx=pdx, alpha_step=100)
                    else:
                        self._draw_sent_fx(frame, p, pdx, pa, fx, bg_cam)
            if self._soak_sung:
                self._draw_soak_sung(frame, j, t)
            en = self._page_enter(j, t) if self._page_of else 1.0
            if self.plan[j].get("scene"):
                self._draw_scene(frame, j, t)       # 動きつき構図・立体・紙の変形（kinetic_scene）。字ごとの描き方（_Cut.draw）を通らない
            elif en < 1.0:
                self.cuts[j].draw(frame, self._cut_time(j, t), self.sprites, bg_cam, dim=en, alpha_step=100)
            else:
                self.cuts[j].draw(frame, self._cut_time(j, t), self.sprites, bg_cam)
            c = self.plan[j]
            if c.get("texture") == "grain":
                tl = t - c["start"]
                grain = max(grain, min(max(tl + 0.2, 0) / 0.3, (c["end"] - t) / 0.3 + 1, 1.0))
            if c["flash"] and not no_flash:
                df = (t - c["land"]) * FPS
                if 0 <= df < 2:
                    white = Image.new("RGB", VIDEO_SIZE, (255, 255, 255))
                    frame = Image.blend(frame, white, 0.7 if df < 1 else 0.3)
        if grain > 0:
            frame = kinetic_fx.apply_grain(frame, t, grain)
        M, pose = self._screen_matrix(t, active)       # 画面全体のカメラ（検査と同じ行列。S2-E5）
        if pose is not None:
            # 増補のカメラ（画面全体）。寄り・揺れ（g_zoom・sx・sy）の変換と1回にまとめて写す（2回に分けると、2回ぼやける）
            frame = frame.transform(VIDEO_SIZE, Image.AFFINE, (M[0, 0], M[0, 1], M[0, 2], M[1, 0], M[1, 1], M[1, 2]), resample=Image.BILINEAR,
                                    fillcolor=tuple(pose.get("fill") or (0, 0, 0)))
            if self._copy_tex and self.themed:
                # texture.copy のある曲：縮めて空いた外を、地の単色でなく、そのコマの質感ありの地の画で塗る。型（全面 255）を同じ行列で写し、
                # 完全に埋まった画素だけを写した画にする（縁の半端な画素は地の側。内側の画素は変わらない）。ぼかしは1回のまま
                mask = Image.new("L", VIDEO_SIZE, 255).transform(VIDEO_SIZE, Image.AFFINE, (M[0, 0], M[0, 1], M[0, 2], M[1, 0], M[1, 1], M[1, 2]),
                                                                 resample=Image.BILINEAR, fillcolor=0)
                frame = Image.composite(frame, self._themed_background(t), mask.point(lambda v: 255 if v >= 255 else 0))
            if pose["blur"] > 0.4:
                frame = frame.filter(ImageFilter.GaussianBlur(pose["blur"]))
            return frame
        if g_zoom > 1.0005 or sx or sy:
            frame = frame.transform(VIDEO_SIZE, Image.AFFINE, (M[0, 0], M[0, 1], M[0, 2], M[1, 0], M[1, 1], M[1, 2]), resample=Image.BILINEAR)
        return frame

    def _deco_pose(self, t, active, fill=None):
        """増補のカメラ（画面全体）の姿勢。今描いているカットのうち、camera に増補の名前を持つ最後のカット。無ければ None"""
        for j in reversed(active):
            c = self.plan[j]
            if kinetic_deco.is_deco("cam", c.get("camera")):
                return kinetic_deco.cam_pose(c["camera"], c, max(t - c["start"], 0.0), max(c["end"] - c["start"], 0.1), bg=fill if fill is not None else self._deco_bg(j, t),
                                             enter_len=self._enter_len(j))
        return None


def render_kinetic(image_path, audio_path, plan, beats, style, output_path, progress=None,
                   t_start=None, t_end=None, backgrounds=None, look=None):
    """t_start / t_end を渡すと、その区間だけを書き出す（音声も同じ区間）。"""
    from moviepy import AudioFileClip, VideoClip

    audio = AudioFileClip(str(audio_path))
    # subclipped の後は audio.duration が切り出した長さになるので、曲全体の長さは先に控える
    song_duration = audio.duration
    t0 = max(float(t_start or 0.0), 0.0)
    t1 = min(float(t_end), song_duration) if t_end is not None else song_duration
    if t1 - t0 < 0.1:
        raise ValueError(f"書き出す区間が短すぎます: {t0:.2f}〜{t1:.2f}秒")
    partial = t0 > 0 or t1 < song_duration
    # 部分書き出しは、描く区間のフレームだけ点の層を走査する（全編の書き出しは全区間。T35 R0-12）
    renderer = KineticRenderer(image_path, plan, beats, style, duration=song_duration, backgrounds=backgrounds, look=look,
                               scan_range=(t0, t1) if partial else None)
    renderer.check_trans_flicker(t0 if partial else None, t1 if partial else None)    # つなぎの中の明暗の往復（書き出しの前に止める）
    if renderer.themed and (look or {}).get("direction") and (look or {}).get("cache_dir"):
        renderer.write_look_report(look["cache_dir"], part=partial)   # 部分書き出しは別ファイル（全編の報告を部分区間の値で上書きしない）
    if (look or {}).get("cache_dir"):
        renderer.write_parts_used(look["cache_dir"], look.get("direction_data"), (t0, t1) if partial else None)   # 部分書き出しは別ファイル（全編の記録を上書きしない）
    if t0 > 0 or t1 < song_duration:
        audio = audio.subclipped(t0, t1)
    total = t1 - t0

    # 途中で切り出したものは、頭と尻が唐突に始まって唐突に終わる。
    # 短い出入りを付けて、曲の途中から切ったことが分かるようにする。
    fade_in = 0.25 if t0 > 0 else 0.0
    fade_out = min(0.8, total * 0.25) if t1 < song_duration - 0.05 else 0.0
    if fade_in or fade_out:
        from moviepy.audio.fx import AudioFadeIn, AudioFadeOut
        fx = []
        if fade_in:
            fx.append(AudioFadeIn(fade_in))
        if fade_out:
            fx.append(AudioFadeOut(fade_out))
        audio = audio.with_effects(fx)

    def frame(t):
        if progress:
            progress(min(t / total, 0.99))
        im = np.asarray(renderer.frame_at(t0 + t))
        # 画は音より短く暗転させる（切れ際だけ。頭は暗転させない）
        if fade_out and t > total - fade_out * 0.6:
            k = max(0.0, (total - t) / (fade_out * 0.6))
            im = (im * k).astype(np.uint8)
        return im

    clip = VideoClip(frame_function=frame, duration=total).with_audio(audio)
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    clip.write_videofile(
        str(output_path), fps=FPS, codec="libx264", audio_codec="aac",
        preset="medium", logger=None,
    )
    post_export_report(renderer, output_path, (look or {}).get("cache_dir"), part=partial)
    return output_path


def post_export_report(renderer, output_path, cache_dir=None, part=False):
    """書き出したあとの報告（書き出しは止めない）。①描く直前の再確認で外れたつなぎ（外れがあるときだけ）②書き出した動画の点滅の検査
    （measure_flicker の --strict-g12 と同じ評価＝画面全体・540×960 の9窓・360×480 の12窓。POST_FLICKER_CHECK が False なら掛けない）。
    標準出力に出し、つなぎのある曲の look_report（部分書き出しは look_report.part.md）にも追記する。止めるのは書き出しの前の、つなぎ1回ごとの検査（check_trans_flicker）だけ。
    ここで不合格が出ても動画は消さない・例外にしない（曲の書き出しを安全の都合で止めると関門に出せなくなる）。戻り値は出した文の一覧"""
    lines = list(renderer.trans_skipped_lines())
    flick = []
    if POST_FLICKER_CHECK:
        import measure_flicker as mf

        try:
            res = mf.measure_video(output_path, strict_g12=True)
            flick = mf.format_summary(res).split("\n")
            if res["summary"]["verdict"] == "fail":
                flick.append("  （書き出しは止めていません。動画は残してあります。時刻の前後だけ測り直すなら measure_flicker.py <動画> --from 秒 --to 秒 --strict-g12）")
        except (RuntimeError, OSError, ValueError) as e:
            flick = [f"点滅の検査: 測れませんでした（{e}）"]
    for ln in lines + flick:
        print(ln)
    if renderer._trans_recs and (lines or flick) and cache_dir:
        path = Path(cache_dir) / ("look_report.part.md" if part else "look_report.md")
        if path.exists():       # 書き出しの前に write_look_report が書いたものに足す（direction のある曲だけ）
            add = ["", "## 書き出し後の確認", ""]
            if lines:
                add += lines + [""]
            if flick:
                add += ["書き出した動画に点滅の検査を掛けた結果（measure_flicker --strict-g12 と同じ評価）。書き出しは止めない。", ""] + [f"- {x.strip()}" for x in flick]
            with open(path, "a", encoding="utf-8") as f:
                f.write("\n".join(add) + "\n")
    return lines + flick


def render_stills(image_path, plan, beats, style, out_dir, cuts_per_sheet=8, backgrounds=None, look=None, safe_overlay=False):
    """各カットの 0/25/50/75/100% と入りの着地直後を静止画にし、
    一覧画像（コンタクトシート）にまとめる。書き出し前の目視確認用。"""
    renderer = KineticRenderer(image_path, plan, beats, style, backgrounds=backgrounds, look=look)
    if (look or {}).get("cache_dir"):
        renderer.write_parts_used(look["cache_dir"], look.get("direction_data"))
    plan = renderer.plan      # 字幕に出す行（hidden の行は一覧に載せない。位置 s + r で renderer.cuts・seen_at を引くため、描画器と同じ並びで回す）
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    thumb_w, thumb_h = 216, 384
    fractions = [0.0, 0.25, 0.5, 0.75, 0.97]
    # 歌い終わりまで残す方式のプランは、「歌い終わりの 0.2 秒前」の列を足す（歌っている最中に消えていないかの確認用）
    sung_col = any(c.get("sung_end") is not None for c in plan)
    ncols = len(fractions) + (1 if sung_col else 0)
    sheets = []
    for s in range(0, len(plan), cuts_per_sheet):
        chunk = plan[s:s + cuts_per_sheet]
        sheet = Image.new("RGB", (thumb_w * ncols + 80, thumb_h * len(chunk)), (40, 40, 40))
        d = ImageDraw.Draw(sheet)
        label_font = ImageFont.truetype(FONT_HEAVY, 22)
        for r, c in enumerate(chunk):
            d.text((6, r * thumb_h + 8), f"#{c['index']}", font=label_font, fill=(255, 255, 255))
            d.text((6, r * thumb_h + 40), c["motion"][:7], font=label_font, fill=(200, 200, 200))
            d.text((6, r * thumb_h + 70), (c["layout"][:7] + ("+vt" if c.get("vertical_typeset") else "")), font=label_font, fill=(200, 200, 200))
            dur = c["end"] - c["start"]
            first_frame = _entrance_frames_of(c["entrance"], dur, len("".join(c["rows"]))) / FPS
            for k, fr in enumerate(fractions):
                t = c["start"] + max(dur * fr, 0 if fr else 0) + (min(first_frame * 0.5, dur * 0.2) if fr == 0 else 0)
                if fr == 0:
                    t = max(t, renderer.seen_at[s + r])   # 1列目は、この行が実際に描かれる最初のフレーム以降（延ばした間は前の行が写る）
                im = renderer.still_frame(t, safe_overlay).resize((thumb_w, thumb_h), Image.BILINEAR)
                sheet.paste(im, (80 + k * thumb_w, r * thumb_h))
                if renderer.themed and renderer.cuts[s + r].karaoke:
                    n_lit, n_all = renderer.cuts[s + r].lit_count(t - c["start"])   # 点灯済み字数／全字数
                    d.text((80 + k * thumb_w + 4, r * thumb_h + 4), f"点灯 {n_lit}/{n_all}",
                           font=ImageFont.truetype(FONT_HEAVY, 13), fill=(255, 230, 120))
            if renderer.themed:
                # 役・配色・背景色と文字色の色コード（コントラストの照合用）
                pal = renderer.theme["palettes"][c["bg"]]
                tiny = ImageFont.truetype(FONT_HEAVY, 13)
                role_info = renderer._fonts.get(c["font_role"], {})
                size_px = renderer.cuts[s + r].size
                for k2, line in enumerate((f"{c['font_role']} {size_px}px", f"{c['bg']} {c.get('accent_mode', '')}",
                                           f"bg {pal['bg']}", f"tx {pal['text']}",
                                           f"{Path(str(role_info.get('path', ''))).name[:10]} i{role_info.get('index', '')}")):
                    d.text((6, r * thumb_h + 204 + k2 * 17), line, font=tiny, fill=(190, 210, 255))
                if c.get("impact"):
                    # 衝撃の段階と、寄りの値（外接矩形で頭打ちにした後）
                    d.text((6, r * thumb_h + 204 + 5 * 17),
                           f"衝撃 {c['impact']} 寄り{renderer.impact_zoom.get(c['index'], 0):.3f}",
                           font=tiny, fill=(190, 210, 255))
            if sung_col:
                e = c.get("sung_end")
                small = ImageFont.truetype(FONT_HEAVY, 15)
                if e is None:
                    d.text((6, r * thumb_h + 100), "E なし", font=small, fill=(255, 160, 160))
                else:
                    t = max(e - 0.2, c["start"])
                    nxt = plan[s + r + 1] if s + r + 1 < len(plan) else None
                    switched = nxt is not None and t >= nxt["start"]   # この列は次の行を写している
                    im = renderer.still_frame(t, safe_overlay).resize((thumb_w, thumb_h), Image.BILINEAR)
                    sheet.paste(im, (80 + len(fractions) * thumb_w, r * thumb_h))
                    d.text((6, r * thumb_h + 100), f"E {e:.2f}", font=small, fill=(255, 220, 120))
                    if switched:
                        # 次の行が E−0.2 秒より前に始まる。この列の絵は次の行で、「歌っている最中に消えた」ではない
                        d.text((80 + len(fractions) * thumb_w + 4, r * thumb_h + 4), "次の行に切替済",
                               font=small, fill=(255, 120, 120))
                    d.text((6, r * thumb_h + 120), f"W {_fmt(c.get('sung_w'))}", font=small, fill=(200, 200, 200))
                    d.text((6, r * thumb_h + 140), f"D {_fmt(c.get('sung_d'))}", font=small, fill=(200, 200, 200))
                    d.text((6, r * thumb_h + 160), f"余韻 {_fmt(c.get('tail'))}", font=small, fill=(200, 200, 200))
                    d.text((6, r * thumb_h + 180), f"終 {c['end']:.2f}", font=small, fill=(200, 200, 200))
        path = out_dir / f"sheet_{s // cuts_per_sheet + 1:02d}.png"
        sheet.save(path)
        sheets.append(path)
    if renderer.themed and (look or {}).get("direction"):
        # 動きの静止画（別シート）と、検査の報告。今の列（上）は変えない
        sheets.extend(render_motion_sheets(renderer, out_dir, cuts_per_sheet=cuts_per_sheet, safe_overlay=safe_overlay))
        if (look or {}).get("cache_dir"):
            renderer.write_look_report(look["cache_dir"])
    return sheets


def render_motion_sheets(renderer, out_dir, cuts_per_sheet=8, safe_overlay=False):
    """動きの静止画の別シート（sheet_motion_NN.png）。行の種類に応じた列。
    ラベル：時刻・役と大きさ・背景色と文字色の色コード・点灯済み字数・カウンターの値と不透明度・画面の寄り"""
    ent = renderer.motion_entries()
    if not ent:
        return []
    out_dir = Path(out_dir)
    thumb_w, thumb_h = 216, 384
    ncols = max(len(e[3]) for e in ent)
    label_font = ImageFont.truetype(FONT_HEAVY, 22)
    tiny = ImageFont.truetype(FONT_HEAVY, 12)
    sheets = []
    for s0 in range(0, len(ent), cuts_per_sheet):
        chunk = ent[s0:s0 + cuts_per_sheet]
        sheet = Image.new("RGB", (thumb_w * ncols + 140, thumb_h * len(chunk)), (40, 40, 40))
        d = ImageDraw.Draw(sheet)
        for r, (label, row, kind, times) in enumerate(chunk):
            y0 = r * thumb_h
            d.text((6, y0 + 8), f"#{row}" if row else "間奏", font=label_font, fill=(255, 255, 255))
            d.text((6, y0 + 40), label, font=tiny, fill=(255, 230, 120))
            if row:
                c = renderer.plan_all[row - 1]
                pal = renderer.theme["palettes"][c["bg"]]
                for k, line in enumerate((f"{c['font_role']} {renderer.cuts[renderer.pos_of_line[row]].size}px", f"bg {pal['bg']}", f"tx {pal['text']}")):
                    d.text((6, y0 + 60 + k * 16), line, font=tiny, fill=(190, 210, 255))
            for k, t in enumerate(times):
                im = renderer.still_frame(t, safe_overlay).resize((thumb_w, thumb_h), Image.BILINEAR)
                x0 = 140 + k * thumb_w
                sheet.paste(im, (x0, y0))
                lines = [f"{t:.3f}s"]
                if row:
                    c = renderer.plan_all[row - 1]
                    o = renderer.cuts[renderer.pos_of_line[row]]
                    if o.karaoke:
                        n_lit, n_all = o.lit_count(t - c["start"])
                        lines.append(f"点灯 {n_lit}/{n_all}")
                    bg = renderer.bg_color_at(t)
                    lines.append("bg #%02X%02X%02X" % tuple(int(round(v)) for v in bg))
                if renderer.counter is not None:
                    sts = renderer.counter.states(t)
                    lines.append("C " + (" ".join(f"{s_['value']}({s_['alpha']:.2f}{'' if s_['phase'] == 'run' else s_['phase'][0]})" for s_ in sts) or "なし"))
                _b, z, sx, sy = renderer.camera_at(t)
                lines.append(f"寄り {z:.3f}")
                for m, line in enumerate(lines):
                    d.text((x0 + 4, y0 + 4 + m * 14), line, font=tiny, fill=(255, 230, 120))
        path = out_dir / f"sheet_motion_{s0 // cuts_per_sheet + 1:02d}.png"
        sheet.save(path)
        sheets.append(path)
    return sheets


PLAN_VERSION = 14       # 14（W4）：自動の割り当てに構図の意匠・字の加工の意匠・場面のつなぎが入り、背景が絵でないショットのカメラを still にした。


def _direction_items(direction, n_lines):
    """行ごとの項目（行番号 0 始まりの配列）。direction の lines を展開する"""
    import look

    by_line = look.parse_line_keys(direction.get("lines", {}), n_lines)
    return [by_line.get(i + 1, {}) for i in range(n_lines)]


def direction_line_options(direction, n_lines, vdefaults, voice_key="voice"):
    """build_plan に渡す行ごとの余韻（tails）と固定の終わり（fixed_ends）と hidden（字幕に出さない行。U13）。
    余韻は 行の tail → 声の既定 → None（style の tail_sec）の順"""
    items = _direction_items(direction, n_lines)
    tails, fixed, hiddens = [], [], []
    for it in items:
        tail = it.get("tail")
        if tail is None:
            tail = (vdefaults.get(it.get(voice_key)) or {}).get("tail")
        tails.append(None if tail is None else float(tail))
        fixed.append(None if it.get("end") is None else float(it["end"]))
        hiddens.append(bool(it.get("hidden")))
    return tails, fixed, hiddens


def _is_chorus_or_bridge(section):
    """Chorus・Bridge の区分か。Pre-Chorus は含まない（slam は Pre-Chorus には使える。動き §9-7 ②）"""
    t = (section or "").lower()
    for pre in ("pre-chorus", "pre chorus", "prechorus"):
        t = t.replace(pre, "")
    return "chorus" in t or "bridge" in t


def _next_shown(plan, i):
    """行 i（0 始まり）の次に字幕に出す行のカット（hidden の行は隣と見ない）。無ければ None"""
    for k in range(i + 1, len(plan)):
        if not plan[k].get("hidden"):
            return plan[k]
    return None


def _window_words(words, plan, i):
    """行 i の区間 [開始 − 0.3, 次の行の開始) に始まる単語（開始順。sung_ends_from_words と同じ区間）"""
    lo = plan[i]["start"] - WORD_WINDOW_LEAD
    hi = plan[i + 1]["start"] if i + 1 < len(plan) else float("inf")
    return [w for w in words if lo <= w["start"] < hi]


def _match_line(flat, words, use_lcs):
    """行の字（段を連結した並び）と、区間の単語の字を、align と同じ取り方で対応させる（別の照合を作らない）。
    戻り値: (time_of {字の位置: 単語の開始}, word_of {字の位置: 単語の番号}, 照合の対象になる字数)。
    照合の対象は _normalize_char が None にしない字（空白・記号は対象外）。連続一致が MIN_MATCH_BLOCK 未満の字は対応させない"""
    import difflib

    from align import MIN_MATCH_BLOCK, _monotonic_blocks, _normalize_char

    units = [(i, n) for i, n in ((i, _normalize_char(ch)) for i, ch in enumerate(flat)) if n]
    w_chars, w_idx = [], []
    for wi, w in enumerate(words):
        for ch in w["word"]:
            n = _normalize_char(ch)
            if n:
                w_chars.append(n)
                w_idx.append(wi)
    a_chars = [u[1] for u in units]
    if use_lcs:
        blocks = _monotonic_blocks(a_chars, w_chars)
    else:
        blocks = difflib.SequenceMatcher(None, a_chars, w_chars, autojunk=False).get_matching_blocks()
    time_of, word_of = {}, {}
    for ia, ib, size in blocks:
        if size < MIN_MATCH_BLOCK:
            continue
        for k in range(size):
            time_of[units[ia + k][0]] = float(words[w_idx[ib + k]]["start"])
            word_of[units[ia + k][0]] = w_idx[ib + k]
    return time_of, word_of, len(units)


def _karaoke_times(n, time_of, start, cap):
    """n 字の点灯の時刻。対応した字 ＝ 単語の開始。対応しない字は、前後の対応した字の時刻の間を字数で均等割り
    （先頭側で前が無い字は行の開始、末尾側で後ろが無い字は cap（歌い終わり）に向けて割る。cap の字自体は作らない）。
    先頭は開始以上、末尾は cap 以下、単調増加に直す。対応が1字も無ければ None"""
    if not time_of:
        return None
    t = [None] * n
    for i, v in time_of.items():
        t[i] = v
    matched = sorted(time_of)
    for i in range(matched[0]):
        t[i] = start
    for a, b in zip(matched, matched[1:]):
        for i in range(a + 1, b):
            t[i] = t[a] + (t[b] - t[a]) * (i - a) / (b - a)
    last = matched[-1]
    for i in range(last + 1, n):
        t[i] = t[last] + (max(cap, t[last]) - t[last]) * (i - last) / (n - last)
    out, prev = [], start
    hi = max(cap, start)
    for x in t:
        x = max(min(max(x, start), hi), prev)
        out.append(round(x, 3))
        prev = x
    return out


def split_rows_after(rows, break_after, index):
    """break_after（{"<段番号>": <字の位置>}）を段に当てて、段を増やす。段番号は rows（全角スペースで分けた段）を 0 から数え、
    字の位置はその段の頭からの字数（その字の後で切る）。字は増減しない（鍵語の位置はずれない）。範囲外は止める"""
    import look

    out = []
    for ri, row in enumerate(rows):
        pos = break_after.get(str(ri))
        if pos is None:
            out.append(row)
            continue
        if not 0 < pos < len(row):
            raise look.LookError(f"direction: 行{index} の break_after[{ri}]＝{pos} は、段 {ri}（{len(row)}字）の中で切れる位置ではありません"
                                 f"（1〜{len(row) - 1} で書いてください）")
        out.extend([row[:pos], row[pos:]])
    for key in break_after:
        if int(key) >= len(rows):
            raise look.LookError(f"direction: 行{index} の break_after の段番号 {key} が、段の数（{len(rows)}）以上です")
    return out


def _has_layers(c):
    """この行は面・格子・区画・札（構図の原理）を持つか。プランの欄だけで決まる。描画器の前の行を延ばす判定（_compute_shown）も、これを呼ぶ（答えは1か所）"""
    return bool(c.get("layout_design")) and kinetic_layout.has_layers(c["layout"], c["layout_design"])


def _resolve_row_reveal(c, spec, match_result):
    """row_reveal の {"<段番号>": "word" | 秒} を {"<段番号>": 絶対時刻（秒）} に直す。段の番号が段の数以上・時刻が行の表示の外（開始より前・表示の終わり以降）なら止める"""
    import look

    rows = c["rows"]
    out = {}
    for key, v in sorted(spec.items(), key=lambda kv: int(kv[0])):
        ri = int(key)
        if ri >= len(rows):
            raise look.LookError(f"direction: 行{c['index']} の row_reveal の段番号 {key} が、段の数（{len(rows)}）以上です")
        if v == "word":
            time_of = match_result[0]
            off = sum(len(r) for r in rows[:ri])
            hit = [k for k in time_of if off <= k < off + len(rows[ri])]
            if not hit:
                raise look.LookError(f"direction: 行{c['index']} の row_reveal[{key}]: 段 {key} に単語へ対応した字がありません。秒（絶対時刻）で書いてください")
            t = float(time_of[min(hit)])
        else:
            t = float(v)
        if not c["start"] - 1e-6 <= t < c["end"]:
            raise look.LookError(f"direction: 行{c['index']} の row_reveal[{key}]＝{t:.3f}秒が、行の表示（{c['start']:.3f}〜{c['end']:.3f}秒）の外です")
        out[str(ri)] = round(t, 3)
    return out


def apply_direction(plan, direction, vdefaults, alignment=None, words=None, use_lcs=False, notes=None, theme=None):
    """build_plan の後に、曲の演出（direction）を当てる。
    direction のある曲は、自動割り当て（装飾・質感・保持・退場・背景処理・下敷き・切替・強調・コマ打ち・フラッシュ・
    巨大文字・カメラ・寄りの漸増・強さ3の揺れ）を全カットでいったん切り、指定のある項目だけ当てる。
    指定の無い行の入りは cut（動かない入り）。退場は、次の行まで残る行は swap（退場なし）、空きがある行は fade。
    段3（impacts・karaoke・land・break_after）は、そのキーがある行・曲だけ動く。words は 開始順の単語時刻（whisper）。
    notes には警告の文を足す（呼び出し側が表示する）。カットの marks には kinetic_plan.md に出す印を足す。
    theme：曲のテーマ（無ければ None）。面を持つ行の小さな空きで退場を swap にするのは、前の行を延ばせる（_compute_shown が働く＝テーマ付き）曲だけ"""
    import look

    items = _direction_items(direction, len(plan))
    impacts = direction.get("impacts")
    kcfg = direction.get("karaoke")
    if notes is None:
        notes = []

    def mark(c, text):
        c.setdefault("marks", []).append(text)
        notes.append(f"行{c['index']}: {text}")

    for i, (c, it) in enumerate(zip(plan, items)):
        c.pop("layout_design", None)       # 構図の原理の意匠（書いた行だけプランに入れる）
        c.pop("scene", None)               # 動きつき構図・立体・紙の変形（書いた行だけプランに入れる）
        c.pop("treat", None)               # 字の加工の意匠（書いた行だけプランに入れる。PLAN_VERSION は上げない）
        c.pop("hold_beat_label", None)
        c.pop("hold_grid", None)           # 保持の拍の格子（hold_beat を書いた行だけプランに入れる）
        c.update({"decor": None, "texture": None, "hold": None, "exit": None, "under": None, "bgfx": None,
                  "wipe": "straight", "emphasis": False, "koma": 0, "flash": False,
                  "echo": False, "camera": "still", "creep": 0.0, "shake": 0, "land_zoom": 0.0,
                  "beat_zoom": 0.0})
        if direction.get("latin_row_chars") is not None and c.get("latin"):
            # 英語の行の1段の上限を曲ごとに（build_plan は定数 LATIN_ROW_CHARS で折っている。グロウルの行も同じ値）。段の折りは _split_latin_rows の1か所
            c["rows"] = _split_latin_rows(c["text"], int(direction["latin_row_chars"]))
        if it.get("row_words"):
            # 英語の行の段を、段ごとの語の数で決める（row_lengths の英語版。読点・上限による自動の切れ目より優先する。語は増減しない）
            if not c.get("latin"):
                raise look.LookError(f"direction: 行{c['index']} の row_words は英語の行だけに書けます（日本語の行は row_lengths・break_after）")
            words_rw = c["text"].split()
            if sum(it["row_words"]) != len(words_rw):
                raise look.LookError(f"direction: 行{c['index']} の row_words {it['row_words']} の合計 {sum(it['row_words'])} が、"
                                     f"行の語の数 {len(words_rw)}（空白で分けた数）と違います")
            pos_rw, rows_rw = 0, []
            for n_ in it["row_words"]:
                rows_rw.append(" ".join(words_rw[pos_rw:pos_rw + n_]))
                pos_rw += n_
            c["rows"] = rows_rw
            c["row_words"] = list(it["row_words"])
        entrance = it.get("entrance", "cut")
        if entrance not in kinetic_parts.entrance_names(direction=True):
            raise RuntimeError(f"direction 行{c['index']}: 入り '{entrance}' は未対応です（{', '.join(kinetic_parts.entrance_names(direction=True))}）")
        c["entrance"] = c["motion"] = entrance
        if it.get("layout") is not None:
            if it["layout"] not in kinetic_parts.names("layout", direction=True):
                raise RuntimeError(f"direction 行{c['index']}: 構図 '{it['layout']}' は未対応です")
            c["layout"] = it["layout"]
            if it["layout"] in kinetic_layout.PRINCIPLES:
                dn = it.get(it["layout"])
                if dn not in kinetic_layout.design_names(it["layout"]):
                    raise RuntimeError(f"direction 行{c['index']}: 構図 {it['layout']} の意匠 '{dn}' は未対応です（{', '.join(kinetic_layout.design_names(it['layout']))}）")
                c["layout_design"] = dn
                if kinetic_layout.vertical_box(it["layout"], dn) is not None:
                    c["vertical_typeset"] = "vert"      # 縦組みの意匠：段の切り方と大きさは arrange_vertical が意匠の枠で決める
            elif it["layout"] == "vertical":
                # direction で縦組みを指定した行だけ新しい組版（vert）。自動の構図選びで vertical になった行は従来の描き方のまま
                c["vertical_typeset"] = "vert"
                if it.get("max_col_chars") is not None:
                    c["max_col_chars"] = it["max_col_chars"]
        if it.get("hold") is not None:
            if it["hold"] not in kinetic_parts.names("hold", direction=True):
                raise RuntimeError(f"direction 行{c['index']}: 保持 '{it['hold']}' は未対応です")
            c["hold"] = it["hold"]
            for hk in ("hold_amp", "hold_hz"):
                if it.get(hk) is not None:
                    c[hk] = float(it[hk])      # 書いた行だけプランに入れる（書かない曲のプランは今までと同じ）
            if it.get("hold_beat") is not None:
                c["hold_grid"] = look.hold_grid_for(direction["hold_grid"], it["hold_beat"])     # 保持の拍の格子（"1"＝毎拍、"P0"・"P1"＝2拍に1回。畳んだ値。書いた行だけ）
                c["hold_beat_label"] = it["hold_beat"]     # プランの表に出す印（"1"・"P0"・"P1"）
            if it["hold"] == CARRY:
                c["carry"] = json.loads(json.dumps(it["carry"]))      # 書き込み先（プラン）と direction を共有しない
        if it.get("soak") is not None:
            c["soak"] = {k: (v if k != "from" else float(v)) for k, v in it["soak"].items()}     # 歌っている行の染み込み（T39 回2）
        if it.get("decor") is not None:
            c["decor"] = it["decor"]
        if it.get("scene") is not None:
            c["scene"] = it["scene"]             # 動きつき構図・立体・紙の変形（kinetic_scene の scene 群。書いた行だけ）
        if it.get("camera") is not None:
            if kinetic_deco.is_deco("cam", it["camera"]) and kinetic_deco.load_design("cam", it["camera"])["params"].get("enter_only") and not kinetic_motion.is_motion("enter", entrance):
                raise look.LookError(f"direction: 行{c['index']} のカメラ {it['camera']} は入りの間だけ動く版（enter_only）で、行の W6 の入りの長さに合わせます。"
                                     f"この行の入り（{entrance}）は W6 の入りではありません。W6 の入りを持つ行にだけ使ってください")
            c["camera"] = it["camera"]           # 増補のカメラ（画面全体。kinetic_deco の cam 群。書いた行だけ）
        if it.get("bgfx") is not None:
            c["bgfx"] = "deco:" + it["bgfx"]     # 増補の背景の絵（kinetic_deco の bg 群。書いた行だけ）
        if it.get("text_y") is not None:
            c["text_y"] = float(it["text_y"])    # 文字の中心位置（画面の高さに対する割合。既定 0.5。点の層の下で読み字を下寄りに置く等）
        for k_ in ("text_left", "text_top"):
            if it.get(k_) is not None:
                c[k_] = float(it[k_])            # 全段の行の頭の x・1段目の上端の y（px。layout: center の横組みの行だけ。描画器 _Cut が当てる）
        if it.get("turn") is not None:
            c["turn"] = it["turn"]               # 行を90度倒す（"right"＝時計回り。上から下へ読む）。描画器 _Cut が base_angle・字の向き・位置を決める
            c["turn_head"] = float(it["turn_head"])   # 倒した行の全段の頭（字の送りの原点）の y（px）
        if it.get("align_to_prev"):
            c["align_to_prev"] = True            # 前の行の先頭字の x にそろえる（描画器が、カットを組んだ後に当てる）
        if it.get("ink") is not None:
            c["read_ink"] = dict(it["ink"])     # 読み字の質感（かすれ。_Cut が掛ける）
        if it.get("treat") is not None:
            c["treat"] = json.loads(json.dumps(it["treat"]))     # 字の加工（edge・shadow・fill・mark・warp。名前だけ。値は意匠の JSON）。書き込み先（プラン）と direction を共有しない
        if it.get("voice") is not None:
            c["voice"] = it["voice"]
        if it.get("trans") is not None:
            c["trans"] = it["trans"]             # その行の頭の境目に掛ける場面のつなぎ（書いた行だけプランに入れる）。パラメータは描画時に _crc から決める
            if it.get("trans_sec") is not None:
                c["trans_sec"] = float(it["trans_sec"])
            if it.get("trans_seed") is not None:
                c["trans_seed"] = int(it["trans_seed"])      # つなぎの向き・本数などの引き直し（書いた行だけプランに入れる。PLAN_VERSION は上げない）

        # --- 段3：衝撃の段階（slam）。impacts のある曲だけ。無ければ今までの slam
        if entrance == "slam" and impacts is not None:
            name = it.get("impact") or "m"
            if name not in impacts:
                raise look.LookError(f"direction: 行{c['index']} は impact の指定が無く、既定の 'm' が impacts にありません")
            if _is_chorus_or_bridge(c["section"]):
                raise look.LookError(f"direction: 行{c['index']}（{c['section']}）は Chorus・Bridge の区分なので slam は使えません")
            c["impact"] = name
            c["impact_vals"] = dict(impacts[name])
        # --- 着地の時刻
        if it.get("land") is not None:
            LF = c["impact_vals"]["land_frames"] if c.get("impact_vals") else 3
            floor = c["start"] + LF / FPS      # 入りの頭（着地 − 着地フレーム）が行の開始より前に来ないように
            # 入りの頭（p＝0）を、行の開始以降で最初に描かれる 30fps のフレームに置く（遅れは最大1フレーム）。
            # 着地 ＝ その格子の時刻 ＋ 着地フレーム ÷ 30。こうすると描かれるフレームの p は 0, 1, 2, … の整数になる
            grid_land = math.ceil(c["start"] * FPS - 1e-9) / FPS + LF / FPS
            digits = 3
            if it["land"] == "start":
                land, digits = grid_land, 6
            else:
                if words is None:
                    raise look.LookError(f"direction: 行{c['index']} の land: first_word には単語時刻（whisper_words）が要ります")
                win = _window_words(words, plan, i)
                if not win:
                    land, digits = grid_land, 6
                    mark(c, "着地：区間に単語が無いので 開始のフレームに寄せる（land: start と同じ）")
                else:
                    w0 = float(win[0]["start"])
                    if w0 - c["start"] >= 0.5:
                        land, digits = grid_land, 6
                        mark(c, f"着地：最初の単語が開始より {w0 - c['start']:.2f} 秒遅いので 開始のフレームに寄せる（land: start と同じ。開始時刻の確認が要る）")
                    else:
                        land = max(w0, floor)
            c["land"] = round(land, digits)
        # --- karaoke と break_after・row_lengths の単語の途中の警告（同じ対応表を使う）
        need_match = (entrance == "karaoke" or it.get("break_after") or it.get("row_lengths")
                      or "word" in (it.get("row_reveal") or {}).values())
        match_result = None
        if need_match:
            if words is None:
                raise look.LookError(f"direction: 行{c['index']} の karaoke / break_after には単語時刻（whisper_words）が要ります")
            flat = "".join(c["rows"])
            match_result = _match_line(flat, _window_words(words, plan, i), use_lcs)
        if it.get("step") is not None:
            if entrance != "karaoke":
                raise look.LookError(f"direction: 行{c['index']} の step（踏み込み）は entrance: karaoke の行だけに書けます")
            c["step"] = it["step"]
        if it.get("reveal") is not None:
            if entrance not in ("karaoke", "cut"):
                raise look.LookError(f"direction: 行{c['index']} の reveal（入りの切り抜き）は entrance: karaoke か cut の行だけに書けます")
            c["reveal"] = {"dir": it["reveal"]["dir"], "sec": float(it["reveal"]["sec"])}
        if it.get("rule_in"):
            if not c.get("reveal"):
                raise look.LookError(f"direction: 行{c['index']} の rule_in（線から字へ）は reveal を書いた行だけに書けます")
            c["rule_in"] = True
        if it.get("bouten"):
            if entrance != "karaoke":
                raise look.LookError(f"direction: 行{c['index']} の bouten（傍点）は entrance: karaoke の行だけに書けます")
            c["bouten"] = True
        if entrance == "karaoke":
            c["karaoke"] = {"unlit_opacity": kcfg["unlit_opacity"], "light_frames": kcfg["light_frames"],
                            "keyword_unlit": kcfg.get("keyword_unlit", "text")}
            if it.get("karaoke_land"):
                c["karaoke_land"] = True
                if match_result[0]:
                    c["karaoke_land_at"] = round(max(min(match_result[0].values()), c["start"]), 3)   # 最初の単語の開始
            time_of, word_of_k, n_units = match_result
            if c.get("step"):
                # 踏み込みの着地は、最初の単語の開始（行の開始より前にならない）
                c["step_at"] = round(max(min(time_of.values()), c["start"]), 3) if time_of else round(c["start"], 3)
            cover = len(time_of) / n_units if n_units else 0.0
            c["karaoke_cover"] = round(cover, 2)
            match = (alignment[i].get("match") if alignment else None)
            if (match is not None and match < kcfg["min_match"]) or cover < kcfg["min_cover"] or not time_of:
                c["karaoke_all_lit"] = True
                mark(c, f"karaoke：対応が足りない（match {match}、対応 {cover:.0%}）ので全文点灯に落とした")
            else:
                # 点灯の上限は表示の終わり（direction の end で固定した行は sung_end が end より後になりうる）
                cap = min(c["sung_end"], c["end"]) if c.get("sung_end") is not None else c["end"]
                if it.get("karaoke_cap") == "word" and word_of_k:
                    # karaoke_cap: word（T35 U9）：点灯の上限を、声の終わりでなく、最後に対応した単語の終わりにする（表示の終わりを超えない）
                    win_k = _window_words(words, plan, i)
                    cap = min(float(win_k[word_of_k[max(word_of_k)]]["end"]), c["end"])
                c["char_times"] = _karaoke_times(len(flat), time_of, c["start"], cap)
                if it.get("karaoke_at") and c["char_times"]:
                    # karaoke_at：単語時刻が声の頭とずれる字だけ、点灯の秒を直接置く（行の開始〜表示の終わりに収め、前の字は遅くしない・後ろの字は早くしない）
                    ctl = c["char_times"]
                    for k_, t_ in it["karaoke_at"].items():
                        k_ = int(k_)
                        if k_ >= len(ctl):
                            raise look.LookError(f"direction: 行{c['index']} の karaoke_at の位置 {k_} が字数（{len(ctl)}）以上です")
                        t_ = round(min(max(float(t_), c["start"]), c["end"]), 3)
                        ctl[k_] = t_
                        for j in range(k_):
                            ctl[j] = min(ctl[j], t_)
                        for j in range(k_ + 1, len(ctl)):
                            ctl[j] = max(ctl[j], t_)
        # --- 段3後半：カウンター（行の状態と、増える時刻の元になる単語の開始）・solo
        if direction.get("counter") is not None:
            if words is None:
                raise look.LookError(f"direction: 行{c['index']}：counter には単語時刻（whisper_words）が要ります")
            if "counter" in it:
                c["counter"] = it["counter"]
            # 数えるのは、その行の表示の中 [開始, 表示の終わり) に始まる単語だけ（動き §10-8 ③）。開始 − 0.3 の前倒しは karaoke・着地用で、
            # 隣の行と重ねて2回数えない。表示の終わりの後の隙間（歌詞外の声）の単語では増やさない。次の行へ入れ替わる行（終わり ≧ 次の開始）は
            # 次の行の開始まで
            hi = c["end"]
            nx_ = _next_shown(plan, i)          # 隣＝次に字幕に出す行（hidden の行は隣と見ない。U13）
            if nx_ is not None and c["end"] >= nx_["start"] - 0.0015:
                hi = nx_["start"]
            c["counter_words"] = [round(float(w["start"]), 3) for w in words if c["start"] <= w["start"] < hi]
        if it.get("solo"):
            c["solo"] = True
        if it.get("break_after"):
            split_rows_after(c["rows"], it["break_after"], c["index"])   # 範囲の検査（ここで止める）
            _time_of, word_of, _n = match_result
            for key, pos in sorted(it["break_after"].items(), key=lambda kv: int(kv[0])):
                off = sum(len(r) for r in c["rows"][:int(key)]) + pos
                if off in word_of and off - 1 in word_of:
                    if word_of[off] == word_of[off - 1]:
                        mark(c, f"break_after[{key}]＝{pos}：単語の途中で切っています（段 {key} の {pos} 字目の後）")
                else:
                    mark(c, f"break_after[{key}]＝{pos}：単語の途中かは判定できません（隣の字が単語に対応していない）")
        if it.get("row_lengths"):
            # 段の切れ目（先頭からの字数の和）が単語の途中なら、break_after と同じ印（T-6b）
            _time_of, word_of, _n = match_result
            off = 0
            sp_pos, pos_ = set(), 0                      # 全角スペースのある位置（次の字の通し番号）。切れ目がここと重なれば単語の途中ではない
            for ch_ in c["text"]:
                if ch_ == "\u3000":
                    sp_pos.add(pos_)
                else:
                    pos_ += 1
            for k_, n_ in enumerate(it["row_lengths"][:-1]):
                off += n_
                if off in sp_pos:
                    continue
                if off in word_of and off - 1 in word_of:
                    if word_of[off] == word_of[off - 1]:
                        mark(c, f"row_lengths[{k_}]＝{n_}：単語の途中で切っています（先頭から {off} 字目の後）")
                else:
                    mark(c, f"row_lengths[{k_}]＝{n_}：単語の途中かは判定できません（隣の字が単語に対応していない）")
        if it.get("row_reveal"):
            # 段の一部を後から出す：段ごとの出の時刻（絶対時刻の秒）を決めてプランに入れる。"word" はその段で最初に単語に対応した字の単語の開始
            # （break_after・row_lengths の警告と同じ対応表 match_result。新しい照合は作らない）。秒は耳で決めた値の上書き
            c["row_reveal"] = _resolve_row_reveal(c, it["row_reveal"], match_result)
    for gi, st in enumerate(direction.get("stack") or []):
        a, b = st["lines"]
        for k in range(a, b + 1):
            c = plan[k - 1]
            nxt = _next_shown(plan, k - 1)      # 隣＝次に字幕に出す行（stack.lines に hidden の行は検証で止まる）
            if nxt is None and st["clear_at_line"] == "end":
                pass                            # 曲の終わりまで残す行：表示が曲の長さまで続くかは描画器（曲の長さを知っている）が検査する
            elif nxt is None or c["end"] < nxt["start"] - 0.0015:
                raise look.LookError(f"direction: stack[{gi}] の行{k} の表示が、次の行の開始まで続きません（終わり {c['end']:.2f}秒）。"
                                     f"積んだ列を残すには、行に tail（行の長さより大きい値）か end を書いて、次の行の開始まで表示してください")
            c["stack_group"], c["stack_dim"], c["stack_clear_line"] = gi, float(st["dim"]), st["clear_at_line"]
    for gi, g in enumerate((direction.get("page") or {}).get("groups") or []):
        a, b = g["lines"]
        for k in range(a - 1, b + 1):
            if k >= a:
                plan[k - 1]["page_group"] = gi          # 前の行を送って見せる行（描画器が direction.page.groups[gi] を読む）
            if k < b:
                # 送られる側の行（a−1〜b−1）。次の行の開始まで表示が続くこと（続かないと、送られる前に消える）
                c = plan[k - 1]
                nxt = _next_shown(plan, k - 1)
                if nxt is None or c["end"] < nxt["start"] - 0.0015:
                    raise look.LookError(f"direction: page.groups[{gi}] の行{k}の表示が、次の行の開始まで続きません（終わり {c['end']:.2f}秒）。"
                                         f"送る行を残すには、行に tail（行の長さより大きい値）か end を書いて、次の行の開始まで表示してください")
    for i, (c, it) in enumerate(zip(plan, items)):
        if c.get("hidden"):
            c["exit"] = "swap"     # 字幕に出さない行は退場を持たない（描画器に渡らない）
            continue
        nxt = _next_shown(plan, i)     # 隣＝次に字幕に出す行（hidden の行は隣と見ない。U13）
        name = it.get("exit")
        if name is None:
            if nxt is not None:
                # 面・格子・区画を持つ行は、小さな空き（TRANS_GAP_SEC 未満）でも swap（面が消えて戻る瞬きを避ける。描画器が前の行を延ばす）
                # 前の行を延ばせるのは、テーマ付きの曲だけ（_compute_shown は self._strict ＝ _setup_theme が立てる。テーマの無い direction では働かない）。
                # 延ばせない曲で swap にすると、面が薄れずに突然消えるだけなので、従来どおり fade にする
                gap_face = (theme is not None and 0 < nxt["start"] - c["end"] < TRANS_GAP_SEC and (_has_layers(c) or _has_layers(nxt)))
                name = "swap" if c["end"] >= nxt["start"] - 0.0015 or gap_face else "fade"
            else:
                # 後ろに字幕に出す行が無い。表示の終わりが曲の長さに届いた行（build_plan の印 until_song_end）は出したまま（swap）、
                # 届かない行・hidden を使わない曲の最後の行は薄れて消える（fade。従来どおり）
                name = "swap" if c.get("until_song_end") else "fade"
        elif not (name in kinetic_parts.names("exit", direction=True) or _exit_fade_sec(name) is not None):
            raise RuntimeError(f"direction 行{c['index']}: 消え方 '{name}' は未対応です")
        if c.get("stack_group") is not None:
            name = "swap"          # 積んだ列は消え方の動きを持たない（残した列を最後の状態のまま描くため）
        c["exit"] = name
        _fit_exit_to_tail(c)
        if name != c["exit"] and it.get("exit") is not None:
            # S2-E2：direction で名指しした退場が、余韻に収まらず fade に落ちた。止めずに記録する（描画器が look_notes に1行出す）
            c["exit_fell"] = {"from": name, "len": round(_exit_len_sec(dict(c, exit=name)), 3),
                              "tail": round(c["end"] - c["sung_end"], 3)}
    return plan


def _mark_col(c, notes, text):
    """col_lengths の印（apply_direction の mark と同じ形：プランの marks と notes の両方）"""
    c.setdefault("marks", []).append(text)
    if notes is not None:
        notes.append(f"行{c['index']}: {text}")


def arrange_vertical(plan, direction, theme, vdefaults, words=None, use_lcs=False, notes=None):
    """direction で縦組みを指定した行（vertical_typeset）の、段の切り方と字の大きさを決めてプランに書く（rows・vertical_size・
    vertical_top・vertical_h・vertical_kana_shift）。段の切れ目は break_after があればそれ、無ければ単語の切れ目
    （単語時刻が無ければ字種の変わり目）。禁則・ぶら下げ・縦中横は kinetic_vertical。下限を割るなら段を増やし、それでも割るなら止める"""
    import re
    import look

    marked = [c for c in plan if c.get("vertical_typeset")]
    if not marked:
        return
    kinetic_vertical.need_raqm()
    items = _direction_items(direction, len(plan)) if direction is not None else [{} for _ in plan]
    vspec = (direction or {}).get("vertical") or {}
    top = float(vspec.get("top", kinetic_vertical.DEFAULT_TOP))
    height = float(vspec.get("height", kinetic_vertical.DEFAULT_H))
    for i, (c, it) in enumerate(zip(plan, items)):
        if not c.get("vertical_typeset"):
            continue
        flat = "".join(c["rows"])
        if re.search(r"[A-Za-z]{3,}", flat):
            raise look.LookError(f"direction: 行{c['index']} は縦組みですが、3字以上の欧文の語を含みます（縦組みにしません）。止めました")
        if c.get("profile_kids"):
            raise look.LookError(f"direction: 行{c['index']}: 縦組み（vert）は子ども向けの書体には使えません")
        # 上限・下限：テーマあり＝役（行の max_px・min_px が先）、無し＝従来の上限（強さ1＝320・他＝220）と下限 60
        if theme is not None:
            vd = vdefaults.get(c.get("voice")) or {}
            role = c.get("font_role") or it.get("role") or vd.get("role") or theme.get("default_role")
            spec = theme["fonts"][role]
            cap_role, min_role = look.role_limits(theme["fonts"], role, c.get("row_roles"))     # 段ごとの役がある行は、行の役と段の役のうち厳しい方（T35 L2）。描画器の _look_context と同じ関数
            cap = int(c.get("max_px") or cap_role)
            min_px = int(c.get("min_px") or min_role)
        else:
            cap, min_px = (320 if c["tier"] == 1 else 220), 60
        forced = None
        if it.get("keep_rows") and not it.get("break_after"):
            forced = [len(r) for r in c["rows"]]      # 縦組みの列を、歌詞の段（全角スペースで分けた段）のまま使う（字数で均さない）
        if it.get("break_after"):
            split = split_rows_after(c["rows"], it["break_after"], c["index"])
            forced = [len(r) for r in split]
            c["break_after"] = it["break_after"]
        if it.get("col_lengths"):
            # 列の字数を直接指定（単一の句が12字を超える行。組み立て前の段が自動の折りなので break_after では指定できない）。禁則・上限は arrange が検査する
            if sum(it["col_lengths"]) != len(flat):
                raise look.LookError(f"direction: 行{c['index']} の col_lengths {it['col_lengths']} の合計 {sum(it['col_lengths'])} が、行の字数 {len(flat)} と違います")
            forced = list(it["col_lengths"])
            c["col_lengths"] = list(it["col_lengths"])
        word_of = {}
        if words is not None:
            _t, word_of, _n = _match_line(flat, _window_words(words, plan, i), use_lcs)
        if it.get("col_lengths"):
            # 列の切れ目が単語の途中なら、break_after・row_lengths と同じ印（T38 M-3）。単語時刻が無い・照合できない行は「判定できません」
            off_ = 0
            for k_, n_ in enumerate(it["col_lengths"][:-1]):
                off_ += n_
                if off_ in word_of and off_ - 1 in word_of:
                    if word_of[off_] == word_of[off_ - 1]:
                        _mark_col(c, notes, f"col_lengths[{k_}]＝{n_}：単語の途中で切っています（先頭から {off_} 字目の後）")
                else:
                    _mark_col(c, notes, f"col_lengths[{k_}]＝{n_}：単語の途中かは判定できません（単語の時刻が無いか、隣の字が単語に対応していない）")
        mid = kinetic_vertical.mid_word_flags(flat, word_of)
        box = kinetic_layout.vertical_box(c["layout"], c["layout_design"]) if c.get("layout_design") else None     # 構図の原理の縦組み：意匠の枠で組む
        c_height = box["h"] if box else height
        c_top = box["top"] if box and box["top"] is not None else top
        base_w = box["w"] if box else (theme.get("layout") or {}).get("text_width") if theme is not None else None    # 縦組みの横幅はテーマの text_width に従う（無ければ従来の 896。T35 U8-b）
        max_col = int(c.get("max_col_chars", kinetic_vertical.DEFAULT_MAX_COL))
        rows, size = kinetic_vertical.arrange(flat, mid, max_col, c_height, cap, min_px, forced=forced, usable_w=base_w)
        if c.get("treat"):
            # 字の加工（treat。縦組みで書けるのは edge・fill・shadow）が列の外へ出す分を、使える幅・高さから引いて大きさを決める。
            # 外へ出す量は大きさで決まるので、大きさが落ち着くまで繰り返す（量は大きさの増加関数。1つ前の大きさで引くので、足りなくなる側には間違えない）
            treats_ = [kinetic_treat.resolve([e])[0] for e in c["treat"]]
            w_all = float(base_w if base_w is not None else kinetic_vertical.USABLE_W)
            # 変形（warp）は字の送りを k × sy 倍にする（warp_params_v の pitch）。列の長さの見積もりは、その最大の倍率で割った高さで行う（保守的。倍率が 1 以下なら今までと同じ）
            warp_ = next((r_ for r_ in treats_ if r_["principle"] == "warp"), None)
            pitch_max = 1.0
            if warp_ is not None:
                pitch_max = max([1.0] + [kinetic_treat.warp_params_v(warp_["d"], k_, ch_, 100)["pitch"] for k_, ch_ in enumerate(flat)])
            for _ in range(8):
                el, et, er, eb = kinetic_treat.extent(treats_, size, vertical=True)
                rows2, size2 = kinetic_vertical.arrange(flat, mid, max_col, max(c_height - et - eb, 1.0) / pitch_max, cap, min_px, forced=forced,
                                                        usable_w=max(w_all - 2 * max(el, er), 1.0))
                if size2 >= size:
                    break
                rows, size = rows2, size2
        if notes is not None and not word_of and len(rows) > 1:
            # 単語の時刻が照合できない行は、字種の変わり目で切る（助詞が段の頭に来ることがある）。黙らず知らせる
            heads = [r[0] for r in rows[1:] if r[0] in kinetic_vertical.PARTICLES]
            if heads:
                msg = (f"縦組み: 単語の時刻が照合できないため、段の切れ目を字種の変わり目で決めました。"
                       f"助詞（{''.join(heads)}）が段の頭に来ています。break_after で切れ目を指定してください")
                c.setdefault("marks", []).append(msg)
                notes.append(f"行{c['index']}: {msg}")
        c["rows"] = rows
        c["vertical_size"] = size
        c["vertical_top"] = c_top
        c["vertical_h"] = c_height
        if vspec.get("kana_shift"):
            c["vertical_kana_shift"] = float(vspec["kana_shift"])


def col_block_width(c):
    """縦組みの行の列のまとまりの幅（px）。列の中心の間隔 × (列数−1) ＋ 字の枠1つ。インクの端ではなく字の枠（マス）の端で測る"""
    return ((len(c["rows"]) - 1) * kinetic_vertical.COL_PITCH + 1) * c["vertical_size"]


def page_dx_for_right(c, right_x):
    """その行の列のまとまりの右端（字の枠）が right_x に来る、アンカーの x の画面の中央からの差（px）"""
    size = c["vertical_size"]
    anchor_x = right_x - ((len(c["rows"]) - 1) / 2 * kinetic_vertical.COL_PITCH + 0.5) * size
    return anchor_x - VIDEO_SIZE[0] / 2


def arrange_page(plan, direction):
    """page（送り。U1）の、歌っている行の位置。縦組みの全行の列のまとまりの右端を page.right にそろえ（M2：行頭そろえ）、列の上端を vertical.top にそろえる（上辺そろえ。2026-10-09 ユーザー指示）。
    group に入らない行（前の行を持たない行）も同じ右端。stack の行は、このあと arrange_stack が上書きする"""
    page = (direction or {}).get("page")
    if not page:
        return
    top = float(((direction or {}).get("vertical") or {}).get("top", kinetic_vertical.DEFAULT_TOP))
    for c in plan:
        if c.get("vertical_typeset") and not c.get("hidden"):
            c["stack_dx"] = round(page_dx_for_right(c, float(page["right"])), 2)
            # 上辺そろえ：全行の列の上端を同じ y（vertical.top）に置く。描画器は箱 [vertical_top, +vertical_h] の中央に最長の列を置いて
            # 列の頭をそろえるので、箱の高さを最長の列の長さにして上端を top に固定する（列の長さが違っても上端は動かない）
            c["vertical_top"] = top
            c["vertical_h"] = round(max(kinetic_vertical.row_extent(r) for r in c["rows"]) * c["vertical_size"] * kinetic_vertical.PITCH, 2)


def arrange_stack(plan, direction):
    """stack（前の列を残して薄くする。T35 C2）の、列の位置。積む行（lines の最初〜最後）の全部の列を右から順に並べ、**積んだ全部の幅の中央を
    画面の中央に置く**（後の行が来ても前の列が動かない）。行ごとの横のずれ stack_dx（px。その行の組版の中央の位置からの差）をプランに書く。
    列の送りは行の字の大きさ × COL_PITCH。収まるか（左右の余白）はカットを組んだ後の検査（KineticRenderer._setup_stack）"""
    for st in (direction or {}).get("stack") or []:
        a, b = st["lines"]
        cuts = [plan[k - 1] for k in range(a, b + 1)]
        widths = [len(c["rows"]) * c["vertical_size"] * kinetic_vertical.COL_PITCH for c in cuts]
        if st.get("right") is not None:
            # 右端そろえ（U2）：最初の行の右端の字の枠を right に置き、次の行は gap を空けて左へ。行の右端は字の枠（マス）の端で測る
            # （インクの端ではない。page と同じ測り方なので、同じ right の page の行と右端がそろう）
            off = 0.0
            for c in cuts:
                c["stack_dx"] = round(page_dx_for_right(c, float(st["right"]) - off), 2)
                off += col_block_width(c) + float(st.get("gap", 0.0))
            continue
        right = sum(widths) / 2
        off = 0.0
        for c, w in zip(cuts, widths):
            c["stack_dx"] = round(right - off - w / 2, 2)
            off += w


def apply_accent_rows(plan):
    """accent: rows の行の accent_rows（段番号。0 始まり）を、差し色にする字の位置 accent_idx（段を連ねた中の位置。key_word と同じ持ち方）に直す。
    段が確定した後（break_after・縦組みの段の切り方の後）に呼ぶ。段番号が段の数以上なら止める（T35 L1）"""
    import look

    for c in plan:
        for k in (c.get("row_roles") or {}):       # 段ごとの書体の役（L2）の段番号の範囲
            if int(k) >= len(c["rows"]):
                raise look.LookError(f"direction: 行{c['index']} の row_roles の段番号 {k} が、段の数（{len(c['rows'])}）以上です")
        for k in (c.get("row_reveal") or {}):      # 段の一部を後から出す（row_reveal）の段番号の範囲
            if int(k) >= len(c["rows"]):
                raise look.LookError(f"direction: 行{c['index']} の row_reveal の段番号 {k} が、段の数（{len(c['rows'])}）以上です")
        if c.get("accent_mode") != "rows":
            continue
        rows = c["rows"]
        idx = []
        for ri in c["accent_rows"]:
            if ri >= len(rows):
                raise look.LookError(f"direction: 行{c['index']} の accent_rows の段番号 {ri} が、段の数（{len(rows)}）以上です")
            off = sum(len(r) for r in rows[:ri])
            idx.extend(range(off, off + len(rows[ri])))
        c["accent_idx"] = idx


def extract_key_word(plan, spec):
    """鍵語を、実行時に歌詞から取り出す。rule == first_bracket: from_line 行目の最初の「」の中の文字列。
    歌詞の文字列は direction にもテーマにも書かない（ここで取り出すだけ）"""
    import re
    import look

    n = spec["from_line"]
    m = re.search(r"「([^」]+)」", plan[n - 1]["text"])
    if not m:
        raise look.LookError(f"direction: key_word の取り出し元の行{n}に「」がありません")
    return m.group(1)


def apply_look(plan, theme, direction, vdefaults):
    """テーマ（書体の役・名前付きの配色）を、各カットに当てる。direction があれば行ごとの指定を使い、
    無ければ（--look だけ）テーマの default_role・default_palette を全カットに当てる。
    カットに入れるもの: font_role（役）、bg（配色の名前。添字ではない）、accent_mode（none・key_word・fill・outline）、
    accent_idx（key_word のとき、行の文字を段の順に並べた中の差し色にする位置）、max_px・tracking（行ごとの上書き）。
    背景画像は使わない（bg は常に配色の名前）。戻り値: 見つかった食い違いの一覧（表示用）"""
    import look

    items = _direction_items(direction, len(plan)) if direction is not None else [{} for _ in plan]
    key_text = None
    if direction is not None and direction.get("key_word"):
        key_text = extract_key_word(plan, direction["key_word"])
    notes = []
    flagged, containing = set(), set()
    for c, it in zip(plan, items):
        if c.get("hidden"):
            continue       # 字幕に出さない行（U13）は書体・配色を持たない（描画器に渡らない）
        vd = vdefaults.get(it.get("voice") or c.get("voice")) or {}
        role = it.get("role") or vd.get("role") or theme.get("default_role")
        palette = it.get("palette") or vd.get("palette") or theme.get("default_palette")
        if role is None or palette is None:
            raise look.LookError(
                f"行{c['index']}: 書体の役か配色が決まりません（行の role・palette、声の role・palette、"
                f"テーマの default_role・default_palette のどれかで指定してください）")
        c["font_role"] = role
        c["bg"] = palette
        mode = it.get("accent", "none")
        c["accent_mode"] = mode
        if mode == "rows":
            c["accent_rows"] = list(it["accent_rows"])      # 字の位置（accent_idx）は段が確定した後（apply_accent_rows）
        if it.get("row_roles"):
            c["row_roles"] = dict(it["row_roles"])
        for key in ("max_px", "tracking", "min_px", "clear_cap"):
            if key in it:
                c[key] = it[key]
        if it.get("row_lengths"):
            # 自動の段（build_plan の「最後の2字」の切れ目など）を捨てて、行の字を先頭から指定の字数ずつの段にする（T35 U5。字は増減しない）
            if c.get("vertical_typeset"):      # direction に書いた縦組みは look 側の検査が先に止める。自動で縦組みになった行は apply_look が center に戻すので通す
                raise look.LookError(f"direction: 行{c['index']} の row_lengths は横組みの行だけに書けます")
            if c.get("latin") or any(ch.isspace() and ch != "\u3000" for ch in c["text"]):
                raise look.LookError(f"direction: 行{c['index']} の row_lengths は、半角スペースなど全角スペース以外の空白を含む行・欧文の行には書けません"
                                     f"（段を字数で組み直すと空白が消えて語がくっつく。break_after を使ってください）")
            flat_rl = "".join(c["rows"])
            if flat_rl != c["text"].replace("\u3000", ""):
                raise look.LookError(f"direction: 行{c['index']} の row_lengths：行の字（全角スペースを除く）がプランの段と一致しません。何も直さず止めました")
            if sum(it["row_lengths"]) != len(flat_rl):
                raise look.LookError(f"direction: 行{c['index']} の row_lengths {it['row_lengths']} の合計 {sum(it['row_lengths'])} が、"
                                     f"行の字数 {len(flat_rl)} と違います")
            pos, new_rows = 0, []
            for n_ in it["row_lengths"]:
                new_rows.append(flat_rl[pos:pos + n_])
                pos += n_
            c["rows"] = new_rows
            c["row_lengths"] = list(it["row_lengths"])
            # 全角スペース：段の中に来たものは 0.5字分の空きとして描く（row_gaps＝段ごとの、空きを置く字の段内の位置）。段の切れ目に来たものは描かない（T35 U11）
            starts, acc = [], 0
            for n_ in it["row_lengths"]:
                starts.append(acc)
                acc += n_
            gaps = [[] for _ in new_rows]
            pos = 0
            for ch_ in c["text"]:
                if ch_ == "\u3000":
                    for ri_, n_ in enumerate(it["row_lengths"]):
                        if starts[ri_] < pos < starts[ri_] + n_ and (pos - starts[ri_]) not in gaps[ri_]:   # 続いた全角スペースは1つの空き
                            gaps[ri_].append(pos - starts[ri_])
                else:
                    pos += 1
            if any(gaps):
                c["row_gaps"] = gaps
        if it.get("break_after") and not c.get("vertical_typeset"):   # 縦組み（vert）の段は arrange_vertical が切る
            c["rows"] = split_rows_after(c["rows"], it["break_after"], c["index"])
            c["break_after"] = it["break_after"]
        pal = theme["palettes"][palette]
        if direction is not None and look.is_light_palette(pal):
            bad = [name for name, hit in (
                (f"入り {c.get('entrance')}", c.get("entrance") in look.LIGHT_BAD_ENTRANCES),
                (f"decor {c.get('decor')}", c.get("decor") in look.LIGHT_BAD_DECOR),
                (f"質感 {c.get('texture')}", c.get("texture") in look.LIGHT_BAD_TEXTURES),
                ("flash", bool(c.get("flash")))) if hit]
            if bad:
                raise look.LookError(f"行{c['index']}: 配色 '{palette}' は明るい地（背景が文字より明るい）ですが、白地で合わない部品"
                                     f"（{', '.join(bad)}）が指定されています。止めました（neon・tape・misregister・long_shadow・flash は暗い地用）")
        if mode == "glow":
            gspec = (theme.get("parts") or {}).get("glow")
            if gspec is None:
                raise look.LookError(f"direction: 行{c['index']} は accent: glow ですが、テーマに parts.glow がありません")
            ratio = look.contrast(pal["text"], look.over(pal.get("accent", pal["text"]), pal["bg"], gspec["max_alpha"]))
            if ratio < look.GLOW_MIN_CONTRAST:
                raise look.LookError(f"行{c['index']}: 配色 '{palette}' の文字と glow を重ねた背景の比が {ratio:.2f} で、"
                                     f"{look.GLOW_MIN_CONTRAST} を割ります。止めました")
        if c.get("entrance") == "karaoke":
            u = pal.get("unlit_opacity", (c.get("karaoke") or {}).get("unlit_opacity", 0.65))
            ratio = look.worst_contrast(pal["text"], pal["bg"], u)
            if ratio < look.UNLIT_MIN_CONTRAST:
                raise look.LookError(f"行{c['index']}: 配色 '{palette}' の未点灯（不透明度 {u}、最悪の背景＝背景±10。暗い地は +10・明るい地は −10）の比が {ratio:.2f} で、"
                                     f"{look.UNLIT_MIN_CONTRAST} を割ります。この組だけ unlit_opacity を上げてください。止めました")
        if c["layout"] == "vertical" and not c.get("vertical_typeset"):
            # 自動の構図選びで vertical になった行は center に戻す（従来どおり。出力を変えない）。
            # direction で縦組みを指定した行（vertical_typeset）は通す（raqm の vert で縦用の字形を取る）
            c["layout"] = "center"
        flat = "".join(c["rows"])
        idx = []
        if key_text:
            pos = flat.find(key_text)
            while pos >= 0:
                idx.extend(range(pos, pos + len(key_text)))
                pos = flat.find(key_text, pos + len(key_text))
            if idx:
                containing.add(c["index"])
        if mode == "key_word":
            flagged.add(c["index"])
            if not key_text:
                raise look.LookError(f"direction: 行{c['index']}は accent: key_word ですが、direction に key_word の規則がありません")
            if idx:
                c["accent_idx"] = idx
            else:
                notes.append(f"行{c['index']}: accent は key_word ですが、鍵語がこの行にありません（差し色なし）")
        else:
            c.pop("accent_idx", None)
    for n in sorted(containing - flagged):
        notes.append(f"行{n}: 鍵語を含みますが accent が key_word ではありません（差し色なし）")
    return notes


def _plan_variant(style, theme, direction, sung_ends, duration):
    """既定の経路（既定スタイル・テーマなし・direction なし）では None。それ以外は設計を決める入力の digest。
    kinetic_plan.json のキャッシュ判定に使う（PLAN_VERSION は上げない。上げると既存の曲のプランが全部作り直される）"""
    import look

    if style.get("hold_mode", "cap") == "cap" and theme is None and direction is None:
        return None
    return look._digest({
        "hold_mode": style.get("hold_mode", "cap"), "tail_sec": style.get("tail_sec"),
        "theme": None if theme is None else look.theme_digest(theme),
        "direction": None if direction is None else look.direction_digest(direction),
        "sung_ends": sung_ends,
        "duration": None if duration is None else round(float(duration), 2),
    })


def prepare_plan(cache_dir, alignment, sections, beats, style, *, meta=None, backgrounds=None,
                 plan_path=None, replan=False, duration=None, look_name=None, use_direction=True,
                 lyric_lines=None, quiet=False, direction_data=None):
    """カット設計を作る入口。CLI と GUI（プレビュー・書き出し・静止画）はここを通る。
    cache_dir/direction.json があれば（use_direction のとき）曲の演出を当てる。--look / direction の look でテーマを読む。
    plan_path があればキャッシュ（kinetic_plan.json）を使う。無ければ毎回作る（GUI のプレビュー用）。
    direction_data を渡すと、cache_dir の direction.json の代わりにそれを使う（--direction-from が、置く前に検査するため）。
    戻り値: (plan, runtime)。runtime["style"] は描画に渡す style（direction のある曲は歌い終わり方式）。"""
    import look
    from align import VOCALS_NAME, detect_language, words_cache_path, words_source_of

    cache_dir = Path(cache_dir)
    direction = direction_data if direction_data is not None else (look.load_direction(cache_dir) if use_direction else None)
    if direction is not None:
        look.check_direction(direction, len(alignment))
    theme_name = look_name or (direction or {}).get("look")
    theme = look.load_theme(theme_name) if theme_name else None
    fonts = look.resolve_theme_fonts(theme) if theme else {}
    if theme and not quiet:
        print(f"      見た目: {theme_name}（{look.theme_digest(theme)}）")
        for role, f in fonts.items():
            print(f"        役 {role}: {f['family']} {f['style']} index {f['index']}  {f['path']}")
    if direction is not None and not quiet:
        print(f"      演出: {look.direction_path(cache_dir)}（{len(direction.get('lines', {}))}件の行指定）")

    eff_style = dict(style)
    if direction is not None:
        eff_style["hold_mode"] = "sung_end"   # 歌い終わり E ＋ 余韻。余韻は direction の声・行で決まる
    sung_ends = tails = fixed = hiddens = None
    words, use_lcs = None, False
    vdefaults = look.voice_defaults(direction, theme)
    if direction is not None:
        look.validate_direction(direction, len(alignment), vdefaults, theme)
    if eff_style.get("hold_mode") == "sung_end":
        cached = json.loads((cache_dir / "alignment.json").read_text(encoding="utf-8"))
        lines = lyric_lines if lyric_lines is not None else [a["line"] for a in alignment]
        wpath = words_cache_path(cache_dir, detect_language(lines), vocals=words_source_of(cached) == "vocals")
        wsegs = json.loads(wpath.read_text(encoding="utf-8"))
        w_ends = sung_ends_from_words(alignment, wsegs)
        # 単語時刻（開始順）。slam の着地・karaoke の点灯・break_after の警告が同じ読み込みを使う
        words = sorted((w for seg in wsegs for w in seg.get("words", [])), key=lambda w: w["start"])
        use_lcs = words_source_of(cached) == "vocals"
        vpath = cache_dir / VOCALS_NAME
        d_ends = vocal_ends(alignment, vpath, cache_dir, w_ends=w_ends) if vpath.exists() else None
        sung_ends = combine_sung_ends(w_ends, d_ends)
        if direction is not None:
            tails, fixed, hiddens = direction_line_options(direction, len(alignment), vdefaults)

    def post(plan):
        if direction is not None:
            stage_notes = []
            apply_direction(plan, direction, vdefaults, alignment=alignment, words=words, use_lcs=use_lcs,
                            notes=stage_notes, theme=theme)
            if not quiet:
                for note in stage_notes:
                    print(f"      [警告] {note}")
            for c, tl in zip(plan, tails):
                c["tail"] = eff_style.get("tail_sec", 0.6) if tl is None else tl
        if theme is not None:
            for note in apply_look(plan, theme, direction, vdefaults):
                if not quiet:
                    print(f"      [警告] {note}")
        if direction is not None:
            vnotes = []
            arrange_vertical(plan, direction, theme, vdefaults, words=words, use_lcs=use_lcs, notes=vnotes)
            arrange_page(plan, direction)
            arrange_stack(plan, direction)
            apply_accent_rows(plan)
            if not quiet:
                for note in vnotes:
                    print(f"      [警告] {note}")
        return plan

    variant = _plan_variant(eff_style, theme, direction, sung_ends, duration)
    header = None
    if theme:
        header = [f"<!-- 見た目: {theme_name}（{look.theme_digest(theme)}） -->"] + [
            f"<!-- 役 {r}: {f['family']} {f['style']} index {f['index']} {f['path']} -->" for r, f in fonts.items()]
    # 自動の部品（構図の意匠・字の加工の意匠・場面のつなぎ。W4）を置くのは、テーマなし・direction なしの曲だけ
    # （direction のある曲は演出設計書が名指しした部品だけ。テーマだけの曲は意匠を組む道が従来の経路と違うので置かない）
    auto_parts = direction is None and theme is None
    kwargs = dict(meta=meta, backgrounds=backgrounds, sung_ends=sung_ends, tails=tails, fixed_ends=fixed,
                  duration=duration, post=post, hiddens=hiddens, auto_parts=auto_parts)
    if plan_path is None:
        plan = post(build_plan(alignment, sections, beats, eff_style, meta, backgrounds, sung_ends=sung_ends,
                               tails=tails, fixed_ends=fixed, duration=duration, hiddens=hiddens, auto_parts=auto_parts))
    else:
        plan = load_or_build_plan(plan_path, alignment, sections, beats, eff_style, replan=replan,
                                  variant=variant, md_header=header, **kwargs)
    runtime = {"style": eff_style, "look": theme_name, "theme": theme, "fonts": fonts,
               "direction": direction is not None, "direction_data": direction, "variant": variant,
               "duration": duration, "cache_dir": str(cache_dir),
               "digest": {"look": None if theme is None else look.theme_digest(theme),
                          "direction": None if direction is None else look.direction_digest(direction)}}
    return plan, runtime


def load_or_build_plan(plan_path, alignment, sections, beats, style, replan=False, meta=None, backgrounds=None,
                       sung_ends=None, tails=None, fixed_ends=None, duration=None, variant=None, post=None,
                       md_header=None, hiddens=None, auto_parts=False):
    """variant: 既定の経路では None。それ以外（歌い終わり方式・テーマ・direction）は設計を決める入力の digest。
    保存する JSON には variant を既定の経路以外のときだけ書く（既存の曲のファイルは1バイトも変わらない）。"""
    plan_path = Path(plan_path)
    lines = [a["line"] for a in alignment]
    only_variant = False
    if plan_path.exists() and not replan:
        saved = json.loads(plan_path.read_text(encoding="utf-8"))
        same_base = ([c["text"] for c in saved.get("plan", [])] == lines and saved.get("alignment") == alignment
                     and saved.get("version") == PLAN_VERSION and saved.get("meta") == meta
                     and saved.get("backgrounds") == (backgrounds or []))
        if same_base and saved.get("variant") == variant:
            return saved["plan"]
        only_variant = same_base
        print("      kinetic_plan.json は歌詞・タイミング・曲情報・設計の版のいずれかが変わったため作り直します")
    if only_variant:
        # 設計の入力（--look・--no-direction・direction・スタイルの違い）だけが変わった作り直し。
        # 手で直したプランを消さないよう、alignment.bak-* と同じ形で退避してから上書きする
        bak = plan_path.with_name(f"{plan_path.stem}.bak-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json")
        shutil.copy2(plan_path, bak)
        print(f"      既存の {plan_path.name} を退避: {bak.name}")
    plan = build_plan(alignment, sections, beats, style, meta, backgrounds, sung_ends=sung_ends,
                      tails=tails, fixed_ends=fixed_ends, duration=duration, hiddens=hiddens, auto_parts=auto_parts)
    if post is not None:
        plan = post(plan)
    plan_path.parent.mkdir(parents=True, exist_ok=True)
    saved = {"version": PLAN_VERSION, "meta": meta, "backgrounds": backgrounds or [],
             "alignment": alignment, "plan": plan}
    if variant is not None:
        saved["variant"] = variant
    plan_path.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
    plan_path.with_suffix(".md").write_text(plan_to_markdown(plan, md_header), encoding="utf-8")
    return plan
