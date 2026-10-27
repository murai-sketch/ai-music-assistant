# -*- coding: utf-8 -*-
"""
kinetic_parts.py
キネティックの部品の登録表。群ごとに、部品の名前・状態・出どころを1か所にまとめる。

ここに置くのは「名前の表」だけ。描画の実体は今までの場所に残す（入りの長さ＝kinetic.ENTRANCE_FRAMES、
装飾＝kinetic_fx.Decor、点の層＝kinetic_points ほか）。表の名前を変えても描画は変わらない。
direction の名前の検査（入り・構図・保持・退場・装飾）はこの表を見る。表に無い名前は、綴りの違いでも止まる。

群（LYRIMO の10群の構えを借りた。考え方だけで、コードは移していない）：
  layout 構図 / enter 入り / hold 保持 / exit 退場 / decor 装飾 / treat 字の加工 /
  bg 背景の模様 / cam カメラ / fx 効果（間奏・着地の白） / trans 場面のつなぎ（まだ空）
  ＋ points 点の層（この組み立ての独自の層。群として整っていたので別に置く）

各部品の項目：
  tags       向く気分。自動の割り当てを登録表に切り替えるとき enabled_techniques の条件から写す。今は空（推測で埋めない）
  w          選ばれる重み。その切り替えまで使わない（1.0 のまま）
  since      出どころ。JIZURA は取り込み済みの MIT の字面ツール（THIRD_PARTY.md）。それ以外はこの組み立てで作ったもの
  status     候補 / 採用 / 見送り。見送りは自動の候補から外すだけで、コードも direction での名指しも残す
  direction  direction の行の項目で名指しできるか。False は自動の割り当て専用（例：構図 grid、字の加工）

乱数の種：この表は乱数を使わない。新しい部品が乱数を要るときは kinetic_points._crc を使う
（kinetic._hash01 と kinetic_fx._hash01 は式が違う。+78.233 の有無。既存の見た目が変わるので今は直さない。新しい部品はどちらも使わない）。

点検：python kinetic_parts.py   （表と、各部品の実体の名前が食い違っていないかを確かめる）
"""

import sys

GROUPS = ("layout", "enter", "hold", "exit", "decor", "treat", "bg", "cam", "fx", "trans", "points")
STATUSES = ("候補", "採用", "見送り")

_OWN = "この組み立て"
_JIZURA = "JIZURA"


def _p(since=_OWN, *, direction=True, status="採用", note=""):
    return {"tags": (), "w": 1.0, "since": since, "status": status, "direction": direction, "note": note}


# 登録の順は、表に写す前の定義の順のまま（direction の検査の文に名前を並べるとき、前と同じ並びになる）
PARTS = {
    # 構図。direction で書けるのは kinetic.LAYOUTS の6つ。grid は自動の割り当てが後から入れる（direction では指名できない）
    "layout": {
        "center": _p(), "left": _p(), "right": _p(), "vertical": _p(), "diagonal": _p(), "arc": _p(),
        "grid": _p(direction=False, note="自動の割り当てが4字の行にだけ入れる"),
    },
    # 入り。長さ（フレーム）は kinetic.ENTRANCE_FRAMES。縦組みで使える入りは kinetic_vertical.ENTRANCES
    "enter": {n: _p() for n in (
        "slam", "slash", "shake", "stagger", "slide_l", "slide_r", "dash", "mask", "spread", "converge", "rotate",
        "fall", "grow", "float", "erase", "stamp", "scatter", "pop", "neon", "bounce", "cut", "karaoke")},
    # 保持。breathe・wave・jitter は kinetic.HOLD_MOTIONS、heartbeat と carry は外付け
    "hold": {
        "breathe": _p(_JIZURA), "wave": _p(_JIZURA), "jitter": _p(_JIZURA),
        "heartbeat": _p(), "carry": _p(note="行全体を一定の速さで動かす。direction で書いた行だけ"),
    },
    # 退場。名前の表はここだけ（描画は kinetic.glyph_state ほかの if に散っている。そこは今は統合しない）。
    # "fade:<秒>" は fade の秒指定で、kinetic._exit_fade_sec が読む（名前の検査は kinetic.apply_direction が両方見る）
    "exit": {
        "swap": _p(note="退場なし。次の行の入りと同じフレームで差し替わる"),
        "fade": _p(note="fade:<秒> の形でも書ける"),
        "fall": _p(_JIZURA), "drift": _p(_JIZURA),
        "fly": _p(), "split": _p(), "shatter": _p(),
    },
    # 装飾。kinetic_fx.Decor の _<名前> メソッドと一致させる（点検が見る）
    "decor": {n: _p() for n in ("wall", "tunnel", "rings", "tape", "radial", "sparkle", "kanji")},
    # 字の加工。どれも direction の行の項目に treat が無いので、名指しできない（direction で書けるのは ink と bouten だけで、別の項目）。
    # grain・misregister・long_shadow はプランの texture（1カットに1つ）、emphasis・koma はプランの同名の項目
    "treat": {
        "grain": _p(direction=False), "misregister": _p(direction=False),
        "long_shadow": _p(_JIZURA, direction=False),
        "emphasis": _p(direction=False, note="漢字を大きく仮名を小さく"),
        "koma": _p(_JIZURA, direction=False, note="コマ打ち"),
        "read_ink": _p(direction=False, note="読み字のかすれ。direction の項目は ink"),
        "bouten": _p(direction=False, note="傍点。direction の項目は bouten（karaoke の行だけ）"),
    },
    # 背景の模様（bgfx の pattern:<名前>）と、写真の二色化。kinetic_bg.pattern_mask / apply_bgfx
    "bg": {n: _p(direction=False) for n in ("stripes", "dots", "rings", "checker", "waves", "halftone", "seigaiha", "duotone")},
    # カメラの動き。前の7つは kinetic.CAMERA_MOVES（自動の循環）。punch（強さ3の区切り）・drift（強さ1）・still（動かない・direction の曲の既定）は
    # build_plan / apply_direction が直接置く名前（kinetic.camera_move が持つ）
    "cam": {n: _p(direction=False) for n in ("pan_l", "push_in", "tilt_up", "pan_r", "pull_out", "dutch", "tilt_down", "punch", "drift", "still")},
    # 効果。間奏の効果（kinetic.INTERLUDE_EFFECTS）と、着地の白（プランの flash）
    "fx": {
        "rgb_split": _p(direction=False), "glitch": _p(direction=False), "duotone": _p(direction=False),
        "scan": _p(direction=False), "kaleido": _p(direction=False),
        "flash": _p(direction=False, note="着地の白。2フレーム。間隔は kinetic.MIN_FLASH_GAP"),
    },
    # 場面のつなぎ。まだ1つも無い（場面のつなぎを足すときに入れる）。背景の色面の切り替え（kinetic_bg.wipe_mask）は背景専用で、ここには入れない
    "trans": {},
    # 点の層（direction の points の kind）
    "points": {"tsubu": _p(), "tate_line": _p(), "shape": _p()},
}


def names(group, direction=False):
    """群の部品の名前（登録の順のタプル）。direction=True なら direction の行の項目で名指しできるものだけ"""
    return tuple(n for n, p in PARTS[group].items() if p["direction"] or not direction)


def info(group, name):
    """部品の項目。無ければ None"""
    return PARTS[group].get(name)


def is_registered(group, name):
    return isinstance(name, str) and name in PARTS[group]


def counts():
    return {g: len(PARTS[g]) for g in GROUPS}


def treat_list(value):
    """字の加工の指定（今のプランの texture は文字列か None。字の加工を複数掛けられるようにするとき配列に広げる）を、名前のタプルにそろえる。
    それまでは値を足さない。登録されていない名前は ValueError で止める（黙って通さない）"""
    if value is None or value is False:
        return ()
    items = (value,) if isinstance(value, str) else tuple(value)
    for n in items:
        if not is_registered("treat", n):
            raise ValueError(f"字の加工 '{n}' は登録表にありません（{', '.join(names('treat'))}）")
    return items


# ---------------------------------------------------------------------------
# 使った部品の記録（parts_used.json）

def _exit_base(name):
    return "fade" if isinstance(name, str) and name.startswith("fade:") else name


def collect_used(cuts, items=None, interludes=(), points=()):
    """プランのカット（字幕に出す行）から、群 → 部品 → {lines, first_t, source} を集める。
    lines＝その部品を使った行の数（間奏の効果は区間の数）、first_t＝最初の時刻（秒）、
    source＝direction の行の項目に書いてあれば direction、無ければ auto（direction の無い曲は全部 auto）。同じ部品に両方あれば mixed。
    登録表に無い名前も落とさず数え、registered: false を付ける。曲名・歌詞は入れない。
    items：direction の行ごとの項目（行番号 1 始まり → 項目の dict）。interludes：[(開始, 終了, 効果名)]。points：[(kind, 開始秒)]"""
    out = {g: {} for g in GROUPS}

    def add(group, name, t, src):
        if not name:
            return
        d = out[group].get(name)
        if d is None:
            d = {"lines": 0, "first_t": round(float(t), 3), "source": src}
            if not is_registered(group, name):
                d["registered"] = False
            out[group][name] = d
        else:
            d["first_t"] = min(d["first_t"], round(float(t), 3))
            if d["source"] != src:
                d["source"] = "mixed"
        d["lines"] += 1

    for c in cuts:
        it = (items or {}).get(c["index"], {})

        def src(*keys):
            return "direction" if any(it.get(k) is not None and it.get(k) is not False for k in keys) else "auto"

        t = c["start"]
        add("enter", c.get("entrance") or c.get("motion"), t, src("entrance"))
        add("layout", c.get("layout"), t, src("layout"))
        add("hold", c.get("hold"), t, src("hold"))
        add("exit", _exit_base(c.get("exit")), t, src("exit"))
        add("decor", c.get("decor"), t, src("decor"))
        add("treat", c.get("texture"), t, "auto")
        if c.get("emphasis"):
            add("treat", "emphasis", t, "auto")
        if c.get("koma"):
            add("treat", "koma", t, "auto")
        if c.get("read_ink"):
            add("treat", "read_ink", t, src("ink"))
        if c.get("bouten"):
            add("treat", "bouten", t, src("bouten"))
        bgfx = c.get("bgfx")
        if bgfx:
            add("bg", bgfx.split(":", 1)[1] if bgfx.startswith("pattern:") else bgfx, t, "auto")
        add("cam", c.get("camera"), t, "auto")
        if c.get("flash"):
            add("fx", "flash", t, "auto")
    for t0, _t1, name in interludes:
        add("fx", name, t0, "auto")
    for kind, t0 in points:
        add("points", kind, t0, "direction")
    return {g: dict(sorted(out[g].items())) for g in GROUPS if out[g]}


# ---------------------------------------------------------------------------
# 点検：表と実体の名前の食い違い

def verify():
    """登録表と、各部品の実体（別の場所にある名前の表・メソッド）を突き合わせる。食い違いの文の一覧を返す（空なら一致）"""
    import kinetic
    import kinetic_bg
    import kinetic_fx
    import kinetic_points
    import kinetic_vertical

    bad = []

    def same(label, table, real):
        a, b = list(table), list(real)
        if sorted(a) != sorted(b):
            bad.append(f"{label}: 表にだけ {sorted(set(a) - set(b))} / 実体にだけ {sorted(set(b) - set(a))}")

    for g in GROUPS:
        for n, p in PARTS[g].items():
            if p["status"] not in STATUSES:
                bad.append(f"{g}:{n} の状態 '{p['status']}' が {STATUSES} にありません")
            if not isinstance(p["tags"], tuple):
                bad.append(f"{g}:{n} の tags がタプルではありません")
    same("enter（kinetic.ENTRANCE_FRAMES）", names("enter"), kinetic.ENTRANCE_FRAMES)
    same("enter の縦組み（kinetic_vertical.ENTRANCES は enter の部分集合）", [], [n for n in kinetic_vertical.ENTRANCES if n not in names("enter")])
    same("layout（direction で書ける ＝ kinetic.LAYOUTS）", names("layout", direction=True), kinetic.LAYOUTS)
    same("hold（kinetic.HOLD_MOTIONS ＋ heartbeat ＋ carry）", names("hold"), tuple(kinetic.HOLD_MOTIONS) + ("heartbeat", kinetic.CARRY))
    same("decor（kinetic_fx.DECOR_NAMES）", names("decor"), kinetic_fx.DECOR_NAMES)
    for n in names("decor"):
        if not hasattr(kinetic_fx.Decor, "_" + n):
            bad.append(f"decor '{n}' に Decor._{n} がありません")
    same("cam（kinetic.CAMERA_MOVES ＋ punch・drift・still）", names("cam"), tuple(kinetic.CAMERA_MOVES) + ("punch", "drift", "still"))
    same("fx（間奏の効果）", [n for n in names("fx") if n != "flash"], kinetic.INTERLUDE_EFFECTS)
    same("points（kinetic_points.KINDS）", names("points"), kinetic_points.KINDS)
    for n in names("bg"):
        if n != "duotone" and kinetic_bg.pattern_mask(n, 0.0, 0.0, 0) is None:
            bad.append(f"bg '{n}' が kinetic_bg.pattern_mask で None を返します（模様の実体がありません）")
    return bad


if __name__ == "__main__":
    problems = verify()
    print("登録数：" + "、".join(f"{g} {n}" for g, n in counts().items()))
    for p in problems:
        print("食い違い：" + p)
    print("一致" if not problems else f"{len(problems)} 件の食い違い")
    sys.exit(1 if problems else 0)
