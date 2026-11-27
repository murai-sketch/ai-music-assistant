# -*- coding: utf-8 -*-
"""
kinetic_parts.py
キネティックの部品の登録表。群ごとに、部品の名前・状態・出どころを1か所にまとめる。

ここに置くのは「名前の表」だけ。描画の実体は今までの場所に残す（入りの長さ＝kinetic.ENTRANCE_FRAMES、
装飾＝kinetic_fx.Decor、点の層＝kinetic_points ほか）。表の名前を変えても描画は変わらない。
direction の名前の検査（入り・構図・保持・退場・装飾・行の項目・送りの項目・曲全体の層）はこの表を見る。表に無い名前は、綴りの違いでも止まる。

群（公開されているアプリの動きを観察して、部品を群に分けて数える構えを考えた。コードは使っていない。THIRD_PARTY.md）：
  layout 構図 / enter 入り / hold 保持 / exit 退場 / decor 装飾 / treat 字の加工 /
  bg 背景の模様 / cam カメラ / fx 効果（間奏・着地の白） / trans 場面のつなぎ（カット間の転換。kinetic_trans.py）
  ＋ points 点の層（この組み立ての独自の層。群として整っていたので別に置く）
  ＋ under 文字の下敷き / wipe 背景の色面の切り替え方（背景専用。trans とは別）
  ＋ item 行の仕掛け / page 送りの仕掛け / layer 曲全体の層（direction でだけ名指しする、名前を持つ仕掛け）
  ＋ design 構図の意匠（layouts/<原理>/<意匠>.json。名前は「原理/意匠」。構図の原理は layout 群、意匠はこの群。意匠は JSON を足すだけで増える）
  ＋ treat_design 字の加工の意匠（treats/<原理>/<意匠>.json。原理は edge・shadow・fill・mark・warp。名前は「原理/意匠」。direction の行の項目 treat で名指しする。
    既存の treat 群（プランの texture・emphasis など。自動の割り当てが置く）には触れない）
  ＋ decor・bg・cam・fx の増補（decos/<群>/<原理>/<意匠>.json。kinetic_deco。名前は各群の中で1つ）：decor＝行の項目 decor／bg＝行の項目 bgfx／
    cam＝行の項目 camera（画面全体を動かす。今までの cam は背景の絵だけを動かす）／fx＝direction の interludes の kind（区間の中の完成した 1 枚にかける）
  ＋ scene 動きつき構図（kind: motion）と立体・紙の変形（kind: surface）（decos/scene/<原理>/<意匠>.json。kinetic_scene。行の項目 scene。語ごとに行列で描き、字ごとの経路 _Cut.draw を通らない）

各部品の項目：
  tags       向く気分（MOODS の鍵）。kinetic_fx.enabled_techniques がこの表を引く（曲の性格 → 気分 → 部品）。自動の割り当てが使う部品にだけ付けている（W4）
  off        その気分が立っているとき自動の候補から外す（kids だけ）
  w          選ばれる重み（自動の割り当てで重み付き抽選に使う。W4 で使う部品は重みを持つ。使わない部品は 1.0 のまま）
  since      出どころ。JIZURA は取り込み済みの MIT の字面ツール（THIRD_PARTY.md）。それ以外はこの組み立てで作ったもの
  status     候補 / 採用 / 見送り。見送りは自動の候補から外すだけで、コードも direction での名指しも残す
  direction  direction で名指しできるか。False は自動の割り当て専用（例：構図 grid、字の加工、下敷き、ワイプ）
  where      direction の中の置き場の補足。空は「その群の項目」。page 群の back・axis だけ "page"（page 直下の項目で、group の項目ではない）
  entrance_alias  True は「入りの名前の欄（entrance）に書く別名」。erase は退場の動きだが、direction では entrance: erase と書き、
                  motion を erase にして右から消える退場を選ぶ。入りの検査（entrance_names）はこの別名も受け付ける

群の境目で注意すること：
  - 同じ名前が複数の群にある：fall（入り・退場）／drift（退場・カメラ）／rings（装飾・背景の模様）／duotone（背景の模様・効果）／soak（行の仕掛け・送りの仕掛け）。
    自動の割り当て（kinetic_fx.enabled_techniques）が返す名前は「群:名前」（W4 で切り替えた）。VERSE/QUIET/HOOK_MOTIONS・MEANING_RULES・kinetic_bg の PATTERNS_* も同じ。
    プランの欄（motion・entrance・bgfx など）に置く値は名前だけ（kinetic_parts.bare で外す）。上の5つの同名は、群を付けた名前で解けている
  - erase は退場の動き（行の終わりの 8 フレームで右から消える）。入りではない。自動の割り当ては motion=erase・entrance=mask で置く
  - cam：単色の地の行では何も動かない（カメラは背景の絵に掛かる）。自動の割り当ては地が絵かどうかを見ずに置く。記録では「使った」に数えられる
  - bg（模様・二色化）・cam・wipe は、テーマ付きの曲の背景の道（単色＋紙の粒）を通らない。direction の曲では画に出ない
  - exit の "fade:<秒>" は fade の秒指定。名前の検査は kinetic.apply_direction が表と _exit_fade_sec の両方を見る（書式は fade: に続く数）

この波では表に入れないもの（先送りの記録。落としたのではない）：
  - 行の項目のうち、値や指定で、名前を持つ仕掛けではないもの（voice・tail・end・role・palette・accent・max_px・tracking・impact・land・karaoke_land・solo・
    break_after・min_px・max_col_chars・ink・text_y・carry の指定値・accent_rows・row_roles・row_lengths・clear_cap・karaoke_cap・hidden・bouten・karaoke_at・
    col_lengths・hold_amp・hold_hz・hold_beat・hold_grid・row_words・text_left・text_top・row_reveal・turn・turn_head）。counter も行の項目と曲全体の項目の両方にあるので、定義が決まるまで入れない
  - direction の最上位のうち、配色・時間・声の指定（voices・look・key_word・bg_transitions・impacts・slam_voice・karaoke・counter・interludes・vertical・safe_area・latin_row_chars）。
    interludes の kind は fx 群（間奏の効果）の名前を使う。points の kind は points 群
  - 送りの group の指定値（keep・dims・fade・shift_sec・out・readable・lines）

乱数の種：この表は乱数を使わない。新しい部品が乱数を要るときは kinetic_points._crc を使う
（kinetic._hash01 と kinetic_fx._hash01 は式が違う。+78.233 の有無。既存の見た目が変わるので今は直さない。新しい部品はどちらも使わない）。

未知の群の扱い：names と counts は ValueError（群の名前の綴りの間違いは止める）、info と is_registered は None / False（名前を尋ねる関数は例外を投げない）。

点検：python kinetic_parts.py   （表と、各部品の実体の名前が食い違っていないかを、両方向で確かめる）
"""

import sys
from pathlib import Path

GROUPS = ("layout", "enter", "hold", "exit", "decor", "treat", "bg", "cam", "fx", "trans", "points",
          "under", "wipe", "item", "page", "layer", "design", "treat_design", "scene")
# 構図の原理（kinetic_layout.PRINCIPLES と同じ。点検が見る）。意匠の置き場は layouts/<原理>/<意匠>.json
PRINCIPLES = ("plate", "cell", "zone", "big_char", "strew", "path", "page")
LAYOUT_DIR = Path(__file__).resolve().parent / "layouts"
# 字の加工の原理（kinetic_treat.PRINCIPLES と同じ。点検が見る）。意匠の置き場は treats/<原理>/<意匠>.json
TREAT_PRINCIPLES = ("edge", "shadow", "fill", "mark", "warp")
TREAT_DIR = Path(__file__).resolve().parent / "treats"


def design_names(principle):
    """原理ごとの意匠の名前（ファイル名の順。ファイルを開かない）"""
    d = LAYOUT_DIR / principle
    return tuple(sorted(p.stem for p in d.glob("*.json"))) if d.is_dir() else ()


def treat_design_names(principle):
    """字の加工の原理ごとの意匠の名前（ファイル名の順。ファイルを開かない）"""
    d = TREAT_DIR / principle
    return tuple(sorted(p.stem for p in d.glob("*.json"))) if d.is_dir() else ()
STATUSES = ("候補", "採用", "見送り")

_OWN = "この組み立て"
_JIZURA = "JIZURA"

# 記録（parts_used）で、1件が何の単位か。群ごとに決まる
_UNITS = {"fx": "区間", "points": "層"}
_LAYER_UNIT = "層"


def _p(since=_OWN, *, direction=True, status="採用", note="", where="", entrance_alias=False):
    return {"tags": (), "off": (), "w": 1.0, "since": since, "status": status, "direction": direction, "note": note,
            "where": where, "entrance_alias": entrance_alias}


# つなぎ（trans 群）の採用 22 本。名前と並びは kinetic_trans.KINDS と同じ（点検が見る）
_TRANS_ADOPTED = ("wipe_edge", "push", "cover", "uncover", "doors", "blinds", "checker", "blocks", "slice_shift",
                  "cell_feed", "rule_wipe", "strip_slam", "wipe_diagonal", "wipe_clock", "iris", "ink_blob",
                  "zoom_through", "spin_out", "whip", "tiles_fall", "pixelate", "cube", "corner_swing")
_TRANS_NOTES = {
    "wipe_edge": "直線の境目が通り、境目に差し色の細線。背景の色面のワイプ（wipe 群）と違い、文字を含む完成フレーム同士",
    "push": "2枚が連なって送られる（画面を送る。page の送りは行を送る）",
    "cover": "新しい面が外から覆いかぶさる。前は少しだけ押され、暗くなる",
    "uncover": "前の面がどいて、下から新しい面が見える。新しい面の拡大は意匠として外した（貼り替えだけにするため）",
    "doors": "中心線から観音開き（画面を割る。SHAPE_EXITS の doors は形の字を割る）。新しい面の拡大は外した",
    "blinds": "7〜12本の帯が少しずつ遅れて開く",
    "checker": "市松のマスが順に替わる（背景の模様 checker は止まった模様）",
    "blocks": "四角いブロックが、種から決まる順で崩れて替わる",
    "slice_shift": "短冊状に切って左右（上下）へずらす",
    "cell_feed": "升目送り：マスを読み順（縦書きなら右の列から下へ）に1マスずつ送る。checker は市松の波で読み順ではない",
    "rule_wipe": "罫線ワイプ：行ごとに左（右）から1行ずつ送る。blinds は帯が同時に開く",
    "strip_slam": "短冊スラム：短冊が1本ずつ落ちて弾んで着地する。slice_shift は左右へずらす。速く落ちる短冊が窓の明暗を1フレームおきに往復させるので、シャッター3分割（kinetic_trans.SHUTTER。線形で平均）を掛けている",
    "wipe_diagonal": "斜めの帯が通過して入れ替わる。slash（退場）は字を線で切る。これは画面を面で覆う",
    "wipe_clock": "中心から角度が回る（扇形）",
    "iris": "円が開く（中心をずらせる）。縁に差し色の輪",
    "ink_blob": "墨の染みが点から広がる（うねる輪郭と飛沫）。背景の torn は直線がほつれる縁",
    "zoom_through": "前の面が手前へ抜け、新しい面が奥から来る",
    "spin_out": "前の面が回りながら小さくなって抜ける",
    "whip": "速い横ぶれ（残像のぼけ）で替わる。明るさの変化が大きい部類として、前の切り替えから kinetic.MIN_FLASH_GAP 以上空ける",
    "tiles_fall": "タイルに割れて落ちて替わる。マスは 120〜148px（13〜16 分割。大きいマスは落ちる暗い破片が明るい面を1フレームおきに覆って点滅になる）",
    "pixelate": "モザイクが粗くなって、戻ったら替わっている",
    "cube": "立方体が1面転がる（縦の帯を拡縮して遠近をつける。最も重い部品）",
    "corner_swing": "画面の角を軸に、前の面が90度振れて抜け、今の面が反対側から振れて入る（コーナースイング）。spin_out は中心で回る。空いた所は地の色。デモの書き出し後の点滅の検査：暗い地は 4 つの角とも合格（警告 2回/秒が 2 角）、白地は角 0 で 3回/秒の不合格（要判定。向きは行の項目 trans_seed で引き直せる）",
}

# 登録の順は、表に写す前の定義の順のまま（direction の検査の文に名前を並べるとき、前と同じ並びになる）
PARTS = {
    # 構図。direction で書けるのは kinetic.LAYOUTS の6つ。grid は自動の割り当てが後から入れる（direction では指名できない）
    "layout": {
        "center": _p(), "left": _p(), "right": _p(), "vertical": _p(), "diagonal": _p(), "arc": _p(),
        "grid": _p(direction=False, note="自動の割り当てが4字の行にだけ入れる"),
        # 構図の原理7つ（kinetic_layout）。direction で名指ししたときだけ出る。自動の循環（kinetic.LAYOUTS）には足さない。意匠は design 群
        "plate": _p(note="字を載せる面を敷き、その上に字を組む（札・短冊・暖簾・掛け軸・判子ほか）。面の中は横組みか縦組み"),
        "cell": _p(note="細い罫で格子を引き、1マスに1字を収める（原稿用紙ほか）"),
        "zone": _p(note="画面を区画に割り、区画ごとに別の地と模様を持たせる。区画の中に字を組む"),
        "big_char": _p(note="1字（または数字）を画面幅いっぱいに置き、残りの字は添える。字形を割る・抜く・輪郭にもできる"),
        "strew": _p(note="1字ずつ独立に散らす。1字ごとに小さな札を付けられる"),
        "path": _p(note="字を道（階段・折れ線・波・渦・輪・吊り）に沿わせる"),
        "page": _p(note="役（見出し・リード・柱・ノンブル）ごとに置き場を決めた版面に流す"),
    },
    # 入り。長さ（フレーム）は kinetic.ENTRANCE_FRAMES。縦組みで使える入りは kinetic_vertical.ENTRANCES。
    # erase は退場の動きなので exit 群にある（direction の entrance 欄には別名として書ける＝entrance_names）
    "enter": {n: _p() for n in (
        "slam", "slash", "shake", "stagger", "slide_l", "slide_r", "dash", "mask", "spread", "converge", "rotate",
        "fall", "grow", "float", "stamp", "scatter", "pop", "neon", "bounce", "cut", "karaoke")},
    # 保持。breathe・wave・jitter は kinetic.HOLD_MOTIONS、heartbeat と carry は外付け
    "hold": {
        "breathe": _p(_JIZURA), "wave": _p(_JIZURA), "jitter": _p(_JIZURA),
        "heartbeat": _p(), "carry": _p(note="行全体を一定の速さで動かす。direction で書いた行だけ"),
    },
    # 退場。名前の表はここだけ（描画は kinetic.glyph_state ほかの if に散っている。そこは今は統合しない）。
    # "fade:<秒>" は fade の秒指定で、kinetic._exit_fade_sec が読む（名前の検査は kinetic.apply_direction が両方見る）。
    # プランの exit が None の行は、名前を持たない既定の退場（fade と同じ道）
    "exit": {
        "swap": _p(note="退場なし。次の行の入りと同じフレームで差し替わる"),
        "fade": _p(note="fade:<秒> の形でも書ける。exit が None の行（既定）も同じ道"),
        "fall": _p(_JIZURA), "drift": _p(_JIZURA),
        "fly": _p(), "split": _p(), "shatter": _p(),
        "erase": _p(direction=False, entrance_alias=True,
                    note="行の終わりの 8 フレームで右から消える。motion が erase の行で、退場が fade（または None）のときだけ効く。direction では entrance: erase と書く"),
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
    # build_plan / apply_direction が直接置く名前（kinetic.camera_move が持つ）。単色の地の行では何も動かない（上の注意）
    "cam": {n: _p(direction=False) for n in ("pan_l", "push_in", "tilt_up", "pan_r", "pull_out", "dutch", "tilt_down", "punch", "drift", "still")},
    # 効果。間奏の効果（kinetic.INTERLUDE_EFFECTS）と、着地の白（プランの flash）
    "fx": {
        "rgb_split": _p(direction=False), "glitch": _p(direction=False), "duotone": _p(direction=False),
        "scan": _p(direction=False), "kaleido": _p(direction=False),
        "flash": _p(direction=False, note="着地の白。2フレーム。間隔は kinetic.MIN_FLASH_GAP。境目に置く版（JIZURA のフラッシュ転換）は別の部品を作らず、これで足りるとして扱う"),
    },
    # 場面のつなぎ（カット間の転換）。direction の行の項目 trans で名指しした行の頭の境目にだけ掛かる（自動の割り当てには入れない）。
    # 描画は kinetic_trans.py（採用の名前と一致させる。点検が見る）。背景の色面の切り替え（下の wipe 群）は背景専用で、ここには入れない。
    # 採用 22 本は第1段（矩形の貼り替え）12・第2段（マスク）4・第3段（リサンプル）6。名前は kinetic_trans.KINDS と同じ並び。
    # flash_cross（フラッシュ転換）は部品を増やさない：原理が既存の fx:flash（着地の白）と同じで、数字違いの部品を作らないため。
    # 下の3件は候補（direction で名指しできない）、1件は見送り（採らない理由を残す。消さない）
    "trans": dict(
        [(n, _p(_JIZURA, note=_TRANS_NOTES.get(n, ""))) for n in _TRANS_ADOPTED] + [
            ("noise_cut", _p(_JIZURA, direction=False, status="候補",
                             note="ノイズで覆って切り替える（JIZURA の砂嵐カット）。ERPJ の grain と層が違う。ホラー寄りで、いまの曲に当てる世界観が無いので作っていない")),
            ("eyelid", _p(_JIZURA, direction=False, status="候補",
                          note="上下の瞼が閉じて開く（JIZURA のまばたき）。転換の真ん中で画面がほぼ黒になるので、点滅と読ませる時間の規則に照らしてから作る。いまは作っていない")),
            ("stutter_cut", _p(_JIZURA, direction=False, status="見送り",
                               note="採らない：実装は 0.36 秒の間に4回のハードカット（1秒に換算して 10 回を超える明暗の変化）で、点滅の規則"
                                    "（1秒に3回以上の 0.10 以上の変化を出さない）に正面からぶつかる")),
        ]),
    # 点の層（direction の points の kind）
    "points": {"tsubu": _p(), "tate_line": _p(), "shape": _p()},
    # 文字の下敷き（プランの under）。kinetic_bg.assign_backgrounds が置く。direction の曲では置かない（None）。
    # 下敷きを広げるときは、ここに足す
    "under": {
        "brush": _p(direction=False, note="筆の帯。字の下に左から引く"),
        "card": _p(direction=False, note="縁取りのカード。背景の模様がある強い行に置く"),
    },
    # 背景の色面の切り替え方（プランの wipe。kinetic_bg.wipe_mask）。背景が替わる行の頭の約 0.17 秒だけ効く。
    # 背景専用で、場面のつなぎ（trans 群）とは別。テーマ付きの曲の背景の道には掛からない。全行が値を持つ（既定 straight）が、画に出るのは背景が替わる行だけ
    "wipe": {
        "straight": _p(direction=False, note="直線で押す。向きは行の番号の偶奇で変わる"),
        "torn": _p(direction=False, note="ちぎった縁"),
        "circle": _p(direction=False, note="中心から円"),
    },
    # 構図の意匠（layouts/<原理>/<意匠>.json）。名前は「原理/意匠」。JSON を足すと増える（下で一覧を作る）。direction では行の項目 <原理>: <意匠> で名指しする
    "design": {f"{pr}/{dn}": _p(note="意匠の JSON（layouts/）") for pr in PRINCIPLES for dn in design_names(pr)},
    # 字の加工の意匠（treats/<原理>/<意匠>.json）。名前は「原理/意匠」。JSON を足すと増える。direction では行の項目 treat: ["原理/意匠", …] で名指しする（1カット2つまで）。
    # 既存の部品を畳んだ6つ：edge/single（_look_stroke）・shadow/long（texture: long_shadow）・fill/kasure と fill/dots（ink）・mark/bouten（bouten）・warp/emphasis（emphasis）
    "treat_design": {f"{pr}/{dn}": _p(note="意匠の JSON（treats/）") for pr in TREAT_PRINCIPLES for dn in treat_design_names(pr)},
    # 動きつき構図（kind: motion）と、立体・紙の変形（kind: surface）。decos/scene/<原理>/<意匠>.json（kinetic_scene）。direction の行の項目 scene で名指しする。
    # この群の行は、今までの字ごとの描き方（_Cut.draw）を通らず、語ごとに行列で描く。構図の原理（layout 群）・字の加工・入り・保持・退場の名指しとは一緒に使えない
    "scene": {},
    # 行の仕掛け：direction の行の項目で名指しする、名前を持つ仕掛け（look.LINE_ITEM_KEYS の名前はここから引く）。値の指定は表に入れない
    "item": {
        "reveal": _p(note="入りの切り抜き。字の枠の下端から持ち上がる／上端から下りる"),
        "step": _p(note="踏み込み（s／m／l）。karaoke の行だけ"),
        "rule_in": _p(note="線から字へ。線を引き終えてから字が出る"),
        "soak": _p(note="歌っている行の染み込み"),
        "align_to_prev": _p(note="先頭字の x を前の行にそろえる"),
        "keep_rows": _p(note="縦組みの列を歌詞の段のまま使う"),
    },
    # 送りの仕掛け：page の group の項目（look.PAGE_GROUP_OPTIONAL_KEYS の名前はここから引く）。
    # back は group の項目ではなく page 直下の項目（where で区別する）
    "page": {
        "focus": _p(note="送られた行を薄れの進みに合わせてぼかす"),
        "trace": _p(note="インクが 0 になる group で、字の形の紙のくぼみが現れる"),
        "soak": _p(note="送られた行の染み込み。インクが残る group だけ"),
        "pull": _p(note="引き戻し。送りきった後、行と行の空きの一部だけ左へ戻る"),
        "enter": _p(note="歌っている行の不透明度の立ち上がり。0.3 秒以内"),
        "clear": _p(note="送られた行を位置のまま 0 へ消す"),
        "back": _p(where="page", note="裏写り。group の紙面を左右反転・ぼけ・ごく薄く背景のすぐ上に"),
        "axis": _p(where="page", note="送る向き。x＝縦組みの右送り（既定）／up＝横組みの行を上へ送って残す（送った行は送った大きさで組み直した写し）"),
        "sent_px": _p(note="axis: up。送った行の大きさ px（group の全部の送る行に同じ値）"),
        "gap_ratio": _p(note="axis: up。送った塊の下端と歌っている行の1段目の上端の間（歌っている行の1段目の px × この値）"),
        "sung_end": _p(note="axis: up。送る行ごとの歌い終わり E（秒）。消す時刻＝max(E, 次の行の開始)＋tail"),
        "tail": _p(note="axis: up。送った行の余韻（秒）"),
        "sent_accent": _p(note="axis: up。false なら送った行を差し色なし（全部の字を本文の色）で組む"),
    },
    # 曲全体の層：direction の最上位の項目で名指しする、名前を持つ層（look.DIRECTION_TOP_KEYS の名前はここから引く）
    "layer": {
        "stack": _p(note="前の列を残して薄くする"),
        "page": _p(note="送り。次の行の開始で前の行を右へ1行分送る。部品は page 群"),
        "halftone": _p(note="網点"),
        "backdrops": _p(note="背景の質感（texture）と下の帯の滲み（band）。単色の地の上に静止画の揺れを重ねる"),
    },
}


# W6 の入り・保持・退場（kinetic_motion）。意匠は motions/<群>/<原理>/<意匠>.json。名前は群の中で1つ。JSON を足すと増える
import kinetic_motion as _km

for _ph in ("enter", "hold", "exit"):
    for _n in _km.design_names(_ph):
        _d = _km.load_design(_ph, _n)
        PARTS[_ph][_n] = _p(_JIZURA, note=f"{_d['label']}（{_d['principle']}）。{_d['note']}" + ("。点滅の規則に近い動き（自動の割り当てには入れない）" if _d["fast"] else ""))


# 装飾・背景・カメラ・効果の増補（kinetic_deco）。意匠は decos/<群>/<原理>/<意匠>.json。名前は群の中で1つ。JSON を足すと増える。
# direction で名指しできる：decor＝行の項目 decor／bg＝行の項目 bgfx／cam＝行の項目 camera（画面全体を動かす）／fx＝interludes の kind（区間の中だけ。画面全体にかける）
import kinetic_deco as _kd

for _g in _kd.GROUPS:
    for _n in _kd.design_names(_g):
        _d = _kd.load_design(_g, _n)
        PARTS[_g][_n] = _p(_JIZURA, note=f"{_d['label']}（{_d['principle']}）。{_d['note']}" + ("。点滅の規則に近い動き（自動の割り当てには入れない）" if _d["fast"] else "")
                           + (f"。見え方が重なる：{_d['overlaps']}" if _d.get("overlaps") else "") + (f"。要判定：{_d['judge']}" if _d.get("judge") else ""))


# ---------------------------------------------------------------------------
# 気分（mood）と、自動の割り当てが引く表（tags・off）
#
# 自動の割り当て（kinetic_fx.enabled_techniques）は「曲の性格 → 気分の集合」だけを決め、気分から部品を引くのはこの表（tags）にする。
# 名前は「群:名前」で持つ（fall＝入り/退場、drift＝退場/カメラ、rings＝装飾/背景、duotone＝背景/効果、soak＝行の仕掛け/送りの仕掛け のように、群をまたぐ同名があるため）。
#   tags  その気分のどれかが立っていれば候補に入る（和集合）
#   off   その気分が立っていれば候補から外す（kids だけが使う。幼児と親向けは攻撃的な部品を外す）
# 気分の鍵（kinetic_fx.profile_moods が曲の性格から立てる）：
#   repeat 繰り返しの多い歌詞（繰り返しの割合 0.08 以上）／kanji 漢字の多い歌詞（0.25 以上）／fast 速い（BPM 128 以上）／wa 和／pop ポップ（和でないとき）／
#   slow ゆっくりまたは疎（BPM 100 未満、または 1 秒あたりの字数 2.5 未満）／quiet 囁きの区分がある／mid BPM 110 以上／mid_modern 和でなく BPM 110 以上／
#   always 常に／kids 幼児と親向け
# 床（どの気分も背景の賑やかな装飾を出さなかったときに wall と radial を足す）は表に載せられない（「ほかに何も無いとき」という条件なので）。kinetic_fx.enabled_techniques が持つ。

MOODS = ("repeat", "kanji", "fast", "wa", "pop", "slow", "quiet", "mid", "mid_modern", "always", "kids")
# 背景の賑やかな装飾（床の判定に使う。BUSY は kinetic_bg.BUSY_DECOR とは別の定義：kanji と rings を含み、sparkle を含まない）
FLOOR_BUSY = ("decor:wall", "decor:tunnel", "decor:rings", "decor:tape", "decor:radial", "decor:kanji")
FLOOR_ADD = ("decor:wall", "decor:radial")

_AUTO_TAGS = {
    ("decor", "wall"): ("repeat",), ("decor", "tunnel"): ("repeat",), ("decor", "kanji"): ("kanji",), ("decor", "tape"): ("fast",),
    ("decor", "radial"): ("wa",), ("decor", "rings"): ("wa", "pop", "kids"), ("decor", "sparkle"): ("kids",),
    ("treat", "emphasis"): ("kanji",), ("treat", "misregister"): ("wa",), ("treat", "grain"): ("slow", "quiet"),
    ("treat", "long_shadow"): ("mid_modern",),
    ("enter", "stamp"): ("wa",), ("enter", "neon"): ("pop",), ("enter", "scatter"): ("slow", "quiet", "kids"), ("enter", "bounce"): ("kids",),
    ("exit", "split"): ("fast",), ("exit", "fly"): ("fast",), ("exit", "shatter"): ("fast",), ("exit", "fall"): ("mid",),
    ("exit", "drift"): ("always",),
    ("layout", "grid"): ("slow",),
    ("hold", "heartbeat"): ("quiet", "kids"), ("hold", "breathe"): ("always",), ("hold", "jitter"): ("fast",), ("hold", "wave"): ("kids",),
}
# kids の気分が立っているとき、候補から外す部品（tags の kids より先に外す）
_AUTO_OFF = {
    "kids": (("decor", "tape"), ("exit", "split"), ("exit", "shatter"), ("enter", "stamp"), ("treat", "misregister"), ("treat", "grain"),
             ("decor", "kanji"), ("enter", "neon"), ("decor", "wall"), ("decor", "tunnel"), ("decor", "radial"), ("hold", "jitter"),
             ("exit", "fall"), ("treat", "long_shadow")),
}
# W2・W3・W1 の部品（構図の意匠 design・字の加工の意匠 treat_design・つなぎ trans の採用）には気分のタグを付けない：どの曲の候補にも入る（tags は always のみ）。
# 理由＝「実装できるものはまず実装。使って不要なものは排除する」（先に絞らない）。気分に当てる判断（和の曲に札、など）は mv-type／mv-director のもので、推測で埋めない。
# 使い分けは、気分ではなく重み w（いまは全部 1.0）と、直前に使ったものを下げる novelty（kinetic_auto）でつける。
# 字の加工は子ども向けの書体・neon の入りには掛けられない（_Cut が止める）ので kids では外す
for _n, _p_ in PARTS["design"].items():
    _AUTO_TAGS[("design", _n)] = ("always",)
for _n, _p_ in PARTS["treat_design"].items():
    _AUTO_TAGS[("treat_design", _n)] = ("always",)
    _AUTO_OFF.setdefault("kids", ())
    _AUTO_OFF["kids"] = _AUTO_OFF["kids"] + (("treat_design", _n),)
for _n, _p_ in PARTS["trans"].items():
    if _p_["status"] == "採用":
        _AUTO_TAGS[("trans", _n)] = ("always",)
for (_g, _n), _t in _AUTO_TAGS.items():
    PARTS[_g][_n]["tags"] = _t
for _mood, _lst in _AUTO_OFF.items():
    for _g, _n in _lst:
        PARTS[_g][_n]["off"] = PARTS[_g][_n]["off"] + (_mood,)


def q(group, name):
    """「群:名前」の文字列。登録されていない組は ValueError（綴りの間違いを、割り当ての中で黙って通さない）"""
    if not is_registered(group, name):
        raise ValueError(f"部品 '{group}:{name}' は登録表にありません")
    return f"{group}:{name}"


def split_q(qname):
    """「群:名前」→ (群, 名前)。形が違う・登録されていないときは ValueError"""
    if not isinstance(qname, str) or ":" not in qname:
        raise ValueError(f"'{qname}' は「群:名前」の形ではありません")
    g, n = qname.split(":", 1)
    q(g, n)
    return g, n


def bare(qname):
    """「群:名前」→ 名前（プランの欄に置く値。プランには群を付けない）"""
    return split_q(qname)[1]


def by_mood(moods):
    """気分の集合に当たる部品（tags が交わるもの）の「群:名前」の集合"""
    moods = set(moods)
    return {f"{g}:{n}" for g in GROUPS for n, p in PARTS[g].items() if moods & set(p["tags"])}


def off_by_mood(mood):
    """その気分が立っているとき候補から外す部品の「群:名前」の集合"""
    return {f"{g}:{n}" for g in GROUPS for n, p in PARTS[g].items() if mood in p["off"]}


def _group(group):
    if group not in PARTS:
        raise ValueError(f"群 '{group}' は {GROUPS} にありません")
    return PARTS[group]


def names(group, direction=False):
    """群の部品の名前（登録の順のタプル）。direction=True なら direction で名指しできるものだけ。未知の群は ValueError"""
    return tuple(n for n, p in _group(group).items() if p["direction"] or not direction)


def entrance_names(direction=False):
    """入り（entrance）の欄に書ける名前＝enter 群＋別名（erase など。entrance_alias の部品）。direction=True は enter 群のうち direction で名指しできるものに
    別名を足す（別名は entrance の欄に書く経路なので、その部品自身の direction の値に関わらず受け付ける。受理の範囲は表に写す前と同じ）。別名は enter 群の後ろに付ける"""
    alias = tuple(n for g in GROUPS if g != "enter" for n, p in PARTS[g].items() if p["entrance_alias"])
    return names("enter", direction) + alias


# --- つなぎが置き換えるもの（**定義はここ1か所**。描画器 kinetic._trans_prepare と台帳 kinetic.parts_used の両方がこれを呼ぶ）---
# つなぎは「前の行の退場」と「今の行の入りの動き」を置き換える（前の行は退場なし＝swap、今の行は入りなし＝cut）。
# 入りの名前のうち、入りの動きではない振る舞いも持つものは、置き換えの効き方が違う：
#   TRANS_KEEP_ENTRANCES：入りの動きを持たない（karaoke＝歌い進みの点灯／erase＝退場の別名）。**入りは置き換えず、そのまま残す**（点灯・行末の消え方は変わらない）
#   TRANS_STOP_ENTRANCES：行を組むときに決まる状態（neon＝光の組み方／stamp＝傾きと枠／scatter＝字の並び）が、入りを cut に替えても残る。
#       置き換えが効かない（効いたふりになる）ので、direction の段階で止める（行番号つき）
#   それ以外（slam・rotate など、時間で動くだけの入り）：入りの動きを cut に置き換える（行の最後まで続く入りなど、転換より長い入りは丸ごと無くなる＝look_report に注を出す。mask・float は下で止める）
#   TRANS_STOP_LONG_ENTRANCES：転換より長く続く入り（mask・float）。置き換えると入りの動きが丸ごと無くなる（転換が終わった後も本来は続いていた入りが消え、窓より後のフレームが変わる）。
#       黙って見え方を変えないため、direction の段階で止める（行番号つき）。止めるのは「名指しの入り＋つなぎ」の組み合わせだけで、部品は落とさない
TRANS_KEEP_ENTRANCES = ("karaoke", "erase")
TRANS_STOP_ENTRANCES = ("neon", "stamp", "scatter")
TRANS_STOP_LONG_ENTRANCES = ("mask", "float")


def trans_entrance_reason(entrance):
    """この入りの行にはつなぎを掛けられない理由の文（direction の検査 look と描画器 kinetic の両方がこれを呼ぶ。理由を 1 か所に持つ）。掛けられる入りなら None"""
    if entrance in TRANS_STOP_ENTRANCES:
        return (f"{entrance} は行を組むときに決まる状態（光・傾き・並び）を持つので、つなぎが入りを置き換えても残ります"
                f"（置き換えが効かない）。入りを変えるか、つなぎを外してください")
    if entrance in TRANS_STOP_LONG_ENTRANCES:
        return (f"{entrance} は転換より長く続く入りで、つなぎが入りを置き換えると入りの動きが丸ごと無くなります"
                f"（転換が終わった後の画が変わる）。見え方を黙って変えないため止めました。入りを変えるか、つなぎを外してください")
    return None


def trans_replacement(prev_cut, cur_cut):
    """つなぎが置き換える欄。戻り値 (前の行に上書きする欄の dict, 今の行に上書きする欄の dict)。
    描画器は _Cut の cut に、台帳は collect_used に渡すプランの写しに、**同じこの dict** を当てる（別々に書き換えない）。
    入りの動きを置き換える行（TRANS_KEEP の名前以外）は、entrance と motion の両方を cut にする（プランでは entrance == motion。motion は台帳の数え方の側の欄）"""
    cur = {} if cur_cut.get("entrance") in TRANS_KEEP_ENTRANCES else {"entrance": "cut", "motion": "cut"}
    return {"exit": "swap"}, cur


def _erase_on(c):
    """退場の実体が erase か（motion が erase で、退場の名前が既定／素の fade）。台帳の数え方と退場の始まりの時刻が同じ判定を使う"""
    return c.get("motion") == "erase" and _exit_base(c.get("exit")) in (None, "fade")


def exit_counted(c):
    """この行の退場として台帳の exit 群に数える名前（collect_used が数える名前と同じ）"""
    if _erase_on(c):
        return "erase"
    return "fade" if c.get("exit") is None else _exit_base(c.get("exit"))


def trans_replaced(prev_cut, over_prev):
    """つなぎに置き換えられて、画に出なくなった前の行の退場。戻り値 {"exit": 退場の名前}（置き換えで台帳に数える名前が変わるときだけ。変わらなければ空）。
    例：既定の退場 fade の行の次につなぎを置くと {"exit": "fade"}。退場がもともと swap の行は空（置き換えるものが無い）。
    台帳はこの退場を「使った」と数えず（exit 群に入れない）、つなぎの欄の replaced に残す。置き換えは trans_replacement の dict を渡す"""
    before = exit_counted(prev_cut)
    after = exit_counted(dict(prev_cut, **over_prev))
    return {"exit": before} if before != after else {}


def info(group, name):
    """部品の項目。群・名前が無ければ None（例外は投げない）"""
    return PARTS.get(group, {}).get(name)


def is_registered(group, name):
    """名前が群に登録されているか。未知の群・名前でないものは False（例外は投げない）"""
    return isinstance(name, str) and name in PARTS.get(group, {})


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

SOURCES = ("auto", "direction", "direction_default")


def _exit_base(name):
    return "fade" if isinstance(name, str) and name.startswith("fade:") else name


_PAGE_OPTIONS = ("focus", "trace", "soak", "pull", "enter", "clear", "sent_px", "gap_ratio", "sung_end", "tail", "sent_accent")


def collect_used(cuts, items=None, interludes=(), points=(), *, has_direction=False, interludes_named=False,
                 wipes=(), layers=(), page_groups=None, trans=(), hold_start=None, exit_start=None, no_exit=()):
    """プランのカット（字幕に出す行）から、群 → 部品 → {n, unit, first_t, source, …} を集める。数えるのは「振る舞い」＝画に効く使われ方で、プランの欄の有無ではない。
      n＝使った件数、unit＝件数の単位（行／区間／層）、first_t＝最初の時刻（秒）。
      source＝auto（direction を使わない曲）／direction（direction を使う曲で、行の項目か最上位の項目に名指しがある。1件でもあれば）／
              direction_default（direction を使う曲で、名指しが無く、既定のまま使われた）。direction を使う曲に auto は無い。
      direction を使う曲では named＝名指しされた件数も付ける。
      exit：プランの exit が None の行も数える（既定の退場＝fade と同じ道）。by_default＝名前を持たない既定（None と素の fade）の件数。
            motion が erase で退場が fade（または None）の行は、画に出るのが erase なので fade ではなく erase に数える。
      enter：entrance と motion の両方を見る（違うときは両方数える）。erase は enter ではなく exit に数える。
    登録表に無い名前も落とさず数え、registered: false を付ける。曲名・歌詞は入れない。
    first_t＝その部品が画に出始める時刻：入り・構図・装飾などは行の開始／保持は入りが終わった時刻（hold_start(c) が返す。渡さなければ行の開始）／
      退場は退場が始まる時刻＝行の終わり − 退場の長さ（exit_start(c) が返す。渡さなければ行の終わり。erase は行の終わり − 8 フレーム）／
      つなぎは境目（trans＝[(名前, 境目の時刻)] か [(名前, 境目の時刻, 置き換えた欄)]。単位は、そのつなぎに入る行。置き換えた欄は trans_replaced の dict
      で、つなぎの欄の replaced に {群: {名前: 件数}} として残す。つなぎの欄は常に replaced を持つ（置き換えが無ければ空 {}））／着地の白は着地の時刻。
      no_exit：退場を数えない行の番号（つなぎに退場を置き換えられた行。「使った」と数えず、つなぎの replaced に残す）。
    items：direction の行ごとの項目（行番号 1 始まり → 項目の dict）。interludes：[(開始, 終了, 効果名)]（interludes_named＝名指し）。
    points：[(kind, 開始秒)]。wipes：背景のワイプが画に出る行の番号の集合。layers：[(群, 名前, 開始秒)]（網点・背景の質感・裏写りなど。単位は層）。
    page_groups：direction.page.groups（送りの group の項目を数えるため）"""
    out = {g: {} for g in GROUPS}
    named_n = {}
    default_n = {}
    replaced_n = {}
    items = items or {}
    wipes = set(wipes)
    no_exit = set(no_exit)

    def add(group, name, t, named, unit=None, by_default=False):
        if not name:
            return
        d = out[group].get(name)
        if d is None:
            d = {"n": 0, "unit": unit or _UNITS.get(group, "行"), "first_t": round(float(t), 3)}
            if not is_registered(group, name):
                d["registered"] = False
            out[group][name] = d
        else:
            d["first_t"] = min(d["first_t"], round(float(t), 3))
        d["n"] += 1
        key = (group, name)
        if named:
            named_n[key] = named_n.get(key, 0) + 1
        if by_default:
            default_n[key] = default_n.get(key, 0) + 1

    for c in cuts:
        it = items.get(c["index"], {})

        def nm(*keys):
            return has_direction and any(it.get(k) is not None and it.get(k) is not False for k in keys)

        t = c["start"]
        t_hold = t if hold_start is None else hold_start(c)
        t_exit = c["end"] if exit_start is None else exit_start(c)
        motion = c.get("motion")
        erase_on = _erase_on(c)
        seen = []
        for n in (c.get("entrance"), motion):
            if n and n != "erase" and n not in seen:
                seen.append(n)
                add("enter", n, t, nm("entrance"))
        add("layout", c.get("layout"), t, nm("layout"))
        if c.get("layout_design"):
            add("design", f"{c['layout']}/{c['layout_design']}", t, nm("layout"))
        add("hold", c.get("hold"), t_hold, nm("hold"))
        ex = c.get("exit")
        if c["index"] in no_exit:
            pass       # つなぎに退場を置き換えられた行：数えない（つなぎの replaced に残る）
        elif erase_on:
            add("exit", "erase", t_exit, nm("entrance"))
        elif ex is None:
            add("exit", "fade", t_exit, False, by_default=True)
        else:
            base = _exit_base(ex)
            add("exit", base, t_exit, nm("exit"), by_default=(ex == "fade"))
        add("decor", c.get("decor"), t, nm("decor"))
        add("scene", c.get("scene"), t, nm("scene"))
        add("treat", c.get("texture"), t, False)
        for ent_ in c.get("treat") or ():
            add("treat_design", ent_["name"], t, nm("treat"))
        if c.get("emphasis"):
            add("treat", "emphasis", t, False)
        if c.get("koma"):
            add("treat", "koma", t, False)
        if c.get("read_ink"):
            add("treat", "read_ink", t, nm("ink"))
        if c.get("bouten"):
            add("treat", "bouten", t, nm("bouten"))
        bgfx = c.get("bgfx")
        if bgfx:
            add("bg", bgfx.split(":", 1)[1] if bgfx.startswith(("pattern:", "deco:")) else bgfx, t, nm("bgfx") if bgfx.startswith("deco:") else False)
        add("cam", c.get("camera"), t, nm("camera"))
        if c.get("flash"):
            add("fx", "flash", c.get("land", t), False)
        add("under", c.get("under"), t, False)
        if c["index"] in wipes:
            add("wipe", c.get("wipe") or "straight", t, False)
        for key in ("reveal", "step", "rule_in", "soak", "align_to_prev"):
            if c.get(key):
                add("item", key, t, nm(key))
        if it.get("keep_rows") and has_direction:
            add("item", "keep_rows", t, True)
        if c.get("stack_group") is not None:
            add("layer", "stack", t, has_direction)
        gi = c.get("page_group")
        if gi is not None:
            add("layer", "page", t, has_direction)
            g = (page_groups or [])[gi] if page_groups and gi < len(page_groups) else {}
            for opt in _PAGE_OPTIONS:
                if g.get(opt) is not None:
                    add("page", opt, t, has_direction)
    for t0, _t1, name in interludes:
        add("fx", name, t0, interludes_named)
    for tr in trans:
        name, t0 = tr[0], tr[1]
        add("trans", name, t0, has_direction)       # direction で名指しした行にだけ掛かる
        for g_, n_ in ((tr[2] if len(tr) > 2 else None) or {}).items():
            d_ = replaced_n.setdefault(name, {}).setdefault(g_, {})
            d_[n_] = d_.get(n_, 0) + 1
    for kind, t0 in points:
        add("points", kind, t0, has_direction)
    for group, name, t0 in layers:
        add(group, name, t0, has_direction, unit=_LAYER_UNIT)

    res = {}
    for g in GROUPS:
        if not out[g]:
            continue
        res[g] = {}
        for name in sorted(out[g]):
            d = out[g][name]
            key = (g, name)
            if has_direction:
                d["source"] = "direction" if named_n.get(key) else "direction_default"
                d["named"] = named_n.get(key, 0)
            else:
                d["source"] = "auto"
            if default_n.get(key):
                d["by_default"] = default_n[key]
            if g == "trans":
                d["replaced"] = replaced_n.get(name, {})
            res[g][name] = d
    return res


# ---------------------------------------------------------------------------
# 点検：表と実体の名前の食い違い（表→実体と、実体→表の両方向）

# 自動の割り当てが、プランの欄（キー）に置く名前の、ソース上のキー → 群
_ASSIGN_KEY_GROUP = {"decor": "decor", "texture": "treat", "exit": "exit", "hold": "hold", "layout": "layout",
                     "camera": "cam", "under": "under", "wipe": "wipe", "motion": "enter", "entrance": "enter"}


def _assigned_literals(func):
    """関数のソースにある `c["キー"] = "文字列"` と `キー = "文字列"`（連続代入・if 式の両枝を含む）を (キー, 名前) の集合で返す。
    `patterns, wipe_kinds = [...], [...]` の形の一覧（wipe_kinds）も拾う。None は拾わない"""
    import ast
    import inspect
    import textwrap

    found = set()

    def strs(node):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
        elif isinstance(node, ast.IfExp):
            yield from strs(node.body)
            yield from strs(node.orelse)
        elif isinstance(node, (ast.List, ast.Tuple)):
            for e in node.elts:
                yield from strs(e)

    def key_of(t):
        if isinstance(t, ast.Subscript) and isinstance(t.slice, ast.Constant) and isinstance(t.slice.value, str):
            return t.slice.value
        if isinstance(t, ast.Name):
            return t.id
        return None

    tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        pairs = []
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Tuple) and isinstance(node.value, ast.Tuple):
            pairs = list(zip(node.targets[0].elts, node.value.elts))
        else:
            pairs = [(t, node.value) for t in node.targets]
        for t, v in pairs:
            key = key_of(t)
            if key in _ASSIGN_KEY_GROUP:
                for s in strs(v):
                    found.add((key, s))
            elif key == "wipe_kinds":
                for s in strs(v):
                    found.add(("wipe", s))
    return found


def _legacy_enabled_techniques(profile):
    """【凍結した写し】表に切り替える前の enabled_techniques（if の列。平らな名前の集合を返す）。
    表から引く新しい enabled_techniques が、すべての性格の組で「これと同じ集合」を返すことを verify が確かめる（W4 の P8）。
    この関数は参照用の比べ元で、割り当てには使わない。条件を変えるときは、この写しを書き換えず、変えたことを記録に残して比べを外す"""
    on = set()
    if profile["repeat_ratio"] >= 0.08:
        on |= {"wall", "tunnel"}
    if profile["kanji_ratio"] >= 0.25:
        on |= {"kanji", "emphasis"}
    if profile["bpm"] >= 128:
        on |= {"tape", "split", "fly", "shatter"}
    if profile["wa"]:
        on |= {"radial", "stamp", "misregister", "rings"}
    elif profile["pop"]:
        on |= {"neon", "rings"}
    if profile["bpm"] < 100 or profile["density"] < 2.5:
        on |= {"scatter", "grid", "grain"}
    if profile["has_quiet"]:
        on |= {"grain", "scatter", "heartbeat"}
    if not on & {"wall", "tunnel", "rings", "tape", "radial", "kanji"}:
        on |= {"wall", "radial"}
    on |= {"breathe", "drift"}
    if profile["bpm"] >= 128:
        on |= {"jitter"}
    if profile["bpm"] >= 110:
        on |= {"fall"}
    if not profile["wa"] and profile["bpm"] >= 110:
        on |= {"long_shadow"}
    if profile.get("kids"):
        on -= {"tape", "split", "shatter", "stamp", "misregister", "grain", "kanji",
               "neon", "wall", "tunnel", "radial", "jitter", "fall", "long_shadow"}
        on |= {"rings", "scatter", "heartbeat", "sparkle", "bounce", "wave"}
    return on


# 平らな名前 → 群（同じ名前が群をまたぐものは、自動の割り当てが使う側）。凍結した写しの出力を「群:名前」に直すための対応
_LEGACY_GROUP = {
    "wall": "decor", "tunnel": "decor", "kanji": "decor", "tape": "decor", "radial": "decor", "rings": "decor", "sparkle": "decor",
    "emphasis": "treat", "misregister": "treat", "grain": "treat", "long_shadow": "treat",
    "stamp": "enter", "neon": "enter", "scatter": "enter", "bounce": "enter",
    "split": "exit", "fly": "exit", "shatter": "exit", "fall": "exit", "drift": "exit",
    "grid": "layout", "heartbeat": "hold", "breathe": "hold", "jitter": "hold", "wave": "hold",
}


def check_enabled_equivalence():
    """kinetic_fx.enabled_techniques（表から引く）が、凍結した if の列（_legacy_enabled_techniques）と、性格のあらゆる組で同じ集合を返すか。
    閾値の両側（0.08 の前後、0.25 の前後、BPM 100・110・128 の前後、字数密度 2.5 の前後）を含む格子で、全部の組を比べる。食い違いの文の一覧と、比べた組の数を返す"""
    import itertools

    import kinetic_fx

    bad = []
    n = 0
    universe = {f"{g_}:{n_}" for n_, g_ in _LEGACY_GROUP.items()}
    grid = (
        (0.0, 0.079, 0.08, 0.2),            # repeat_ratio
        (0.0, 0.249, 0.25, 0.3),            # kanji_ratio
        (90.0, 99.9, 100.0, 109.9, 110.0, 127.9, 128.0, 140.0),   # bpm
        (1.0, 2.49, 2.5, 3.0),              # density
        (False, True), (False, True), (False, True), (False, True),   # wa, pop, has_quiet, kids
    )
    for rr, kr, bpm, dens, wa, pop, hq, kids in itertools.product(*grid):
        prof = {"repeat_ratio": rr, "kanji_ratio": kr, "bpm": bpm, "density": dens, "wa": wa, "pop": pop, "has_quiet": hq, "kids": kids}
        old = {f"{_LEGACY_GROUP[x]}:{x}" for x in _legacy_enabled_techniques(prof)}
        new = kinetic_fx.enabled_techniques(prof) & universe       # 比べるのは凍結した if の列が持っていた部品の範囲（W2・W3・W1 の部品は後から表に足したもの）
        n += 1
        if old != new:
            bad.append(f"{prof}: 凍結した if の列にだけ {sorted(old - new)} / 表から引いた側にだけ {sorted(new - old)}")
            if len(bad) >= 5:
                break
    return bad, n


def verify():
    """登録表と、各部品の実体（別の場所にある名前の表・メソッド）を突き合わせる。食い違いの文の一覧を返す（空なら一致）。
    表→実体（表の名前が実体にあるか）と、実体→表（実体・自動の割り当てが使う名前が表にあるか）の両方を見る"""
    import inspect
    import itertools

    import kinetic
    import kinetic_bg
    import kinetic_fx
    import kinetic_motion
    import kinetic_points
    import kinetic_vertical
    import look

    bad = []

    def same(label, table, real):
        a, b = list(table), list(real)
        if sorted(a) != sorted(b):
            bad.append(f"{label}: 表にだけ {sorted(set(a) - set(b))} / 実体にだけ {sorted(set(b) - set(a))}")

    def in_table(label, group_names, group):
        miss = sorted(set(group_names) - set(names(group)))
        if miss:
            bad.append(f"{label}: 表の {group} 群に無い名前 {miss}")

    for g in GROUPS:
        for n, p in PARTS[g].items():
            if p["status"] not in STATUSES:
                bad.append(f"{g}:{n} の状態 '{p['status']}' が {STATUSES} にありません")
            if not isinstance(p["tags"], tuple):
                bad.append(f"{g}:{n} の tags がタプルではありません")
    # 表 → 実体
    same("enter（kinetic.ENTRANCE_FRAMES）", entrance_names(), kinetic.ENTRANCE_FRAMES)
    same("enter の縦組み（kinetic_vertical.ENTRANCES は入りの名前の部分集合）", [], [n for n in kinetic_vertical.ENTRANCES if n not in entrance_names()])
    same("layout（direction で書ける ＝ kinetic.LAYOUTS_DIRECTION）", names("layout", direction=True), kinetic.LAYOUTS_DIRECTION)
    same("layout（自動の循環 kinetic.LAYOUTS に構図の原理を足していない）", [n for n in kinetic.LAYOUTS if n in PRINCIPLES], [])
    import kinetic_layout

    same("構図の原理（kinetic_parts.PRINCIPLES ＝ kinetic_layout.PRINCIPLES）", PRINCIPLES, kinetic_layout.PRINCIPLES)
    same("layout 群の原理（登録表 ＝ PRINCIPLES）", [n for n in names("layout") if n in PRINCIPLES], PRINCIPLES)
    for pr in PRINCIPLES:
        same(f"design（{pr}：表 ＝ layouts/{pr}/ のファイル ＝ kinetic_layout の一覧）", [n.split("/", 1)[1] for n in names("design") if n.startswith(pr + "/")],
             kinetic_layout.design_names(pr))
    bad.extend(kinetic_layout.catalog_problems())
    for pr in PRINCIPLES:
        if pr not in look.LINE_ITEM_KEYS:
            bad.append(f"direction の行の項目 {pr}（意匠名）が look.LINE_ITEM_KEYS にありません")
    import kinetic_treat

    same("字の加工の原理（kinetic_parts.TREAT_PRINCIPLES ＝ kinetic_treat.PRINCIPLES）", TREAT_PRINCIPLES, kinetic_treat.PRINCIPLES)
    for pr in TREAT_PRINCIPLES:
        same(f"treat_design（{pr}：表 ＝ treats/{pr}/ のファイル ＝ kinetic_treat の一覧）", [n.split("/", 1)[1] for n in names("treat_design") if n.startswith(pr + "/")],
             kinetic_treat.design_names(pr))
    bad.extend(kinetic_treat.catalog_problems())
    if "treat" not in look.LINE_ITEM_KEYS:
        bad.append("direction の行の項目 treat が look.LINE_ITEM_KEYS にありません")
    same("treat_design（全部の名前 ＝ kinetic_treat.all_names）", names("treat_design"), kinetic_treat.all_names())
    same("hold（kinetic.HOLD_MOTIONS ＋ heartbeat ＋ carry ＋ W6 の保持）", names("hold"),
         tuple(kinetic.HOLD_MOTIONS) + ("heartbeat", kinetic.CARRY) + kinetic_motion.design_names("hold"))
    # W6（kinetic_motion）：意匠の JSON の検査・原理の置き場・群ごとの名前（登録表 ＝ motions/ のファイル）・既存の名前と重ならない
    bad.extend(kinetic_motion.catalog_problems())
    for ph in ("enter", "hold", "exit"):
        same(f"{ph} の W6 の意匠（登録表の since=JIZURA で motions/{ph}/ のもの ＝ kinetic_motion の一覧）",
             [n for n, p in PARTS[ph].items() if n in kinetic_motion.design_names(ph)], kinetic_motion.design_names(ph))
    old_names = {"enter": set(kinetic.ENTRANCE_FRAMES) - set(kinetic_motion.design_names("enter")),
                 "hold": set(kinetic.HOLD_MOTIONS) | {"heartbeat", kinetic.CARRY},
                 "exit": {"swap", "fade", "fall", "drift", "fly", "split", "shatter", "erase"}}
    for ph, olds in old_names.items():
        dup = sorted(olds & set(kinetic_motion.design_names(ph)))
        if dup:
            bad.append(f"{ph}: W6 の意匠の名前が今までの名前と重なります {dup}")
    import kinetic_deco

    bad.extend(kinetic_deco.catalog_problems())
    for g_ in kinetic_deco.GROUPS:
        same(f"{g_} の増補（登録表の since=JIZURA で decos/{g_}/ のもの ＝ kinetic_deco の一覧）",
             [n for n in names(g_) if n in kinetic_deco.design_names(g_)], kinetic_deco.design_names(g_))
    old_decor = ("wall", "tunnel", "rings", "tape", "radial", "sparkle", "kanji")
    old_bg = ("stripes", "dots", "rings", "checker", "waves", "halftone", "seigaiha", "duotone")
    old_cam = tuple(kinetic.CAMERA_MOVES) + ("punch", "drift", "still")
    old_fx = tuple(kinetic.INTERLUDE_EFFECTS) + ("flash",)
    for g_, olds in (("decor", old_decor), ("bg", old_bg), ("cam", old_cam), ("fx", old_fx)):
        dup = sorted(set(olds) & set(kinetic_deco.design_names(g_)))
        if dup:
            bad.append(f"{g_}: 増補の意匠の名前が今までの名前と重なります {dup}")
    for n in names("decor"):
        if n not in kinetic_deco.design_names("decor") and not hasattr(kinetic_fx.Decor, "_" + n):
            bad.append(f"decor '{n}' に Decor._{n} がありません")
    for k_ in ("camera", "bgfx"):
        if k_ not in look.LINE_ITEM_KEYS:
            bad.append(f"direction の行の項目 {k_} が look.LINE_ITEM_KEYS にありません")
    miss_ = sorted(n for n in names("fx", direction=True) if n not in look.INTERLUDE_KINDS)
    if miss_:
        bad.append(f"fx（look.INTERLUDE_KINDS）: 表にあって許可リストに無い名前 {miss_}")
    same("cam（kinetic.CAMERA_MOVES ＋ punch・drift・still ＋ 増補）", names("cam"), old_cam + kinetic_deco.design_names("cam"))
    same("fx（間奏の効果 ＋ 増補）", [n for n in names("fx") if n != "flash"], tuple(kinetic.INTERLUDE_EFFECTS) + kinetic_deco.design_names("fx"))
    same("points（kinetic_points.KINDS）", names("points"), kinetic_points.KINDS)
    import kinetic_trans

    same("trans（採用 ＝ kinetic_trans.KINDS）", [n for n in names("trans") if PARTS["trans"][n]["status"] == "採用"], kinetic_trans.KINDS)
    same("trans（direction で名指しできる ＝ 採用）", names("trans", direction=True), [n for n in names("trans") if PARTS["trans"][n]["status"] == "採用"])
    for n in names("trans"):
        if PARTS["trans"][n]["status"] != "採用" and not PARTS["trans"][n]["note"]:
            bad.append(f"trans '{n}' は作っていないのに理由（note）がありません")
    miss = sorted(set(kinetic_trans.KINDS) - set(kinetic_trans.DEFAULT_SEC))
    if miss:
        bad.append(f"kinetic_trans.DEFAULT_SEC に無いつなぎ {miss}")
    for n in names("bg"):
        if n != "duotone" and n not in kinetic_deco.design_names("bg") and kinetic_bg.pattern_mask(n, 0.0, 0.0, 0) is None:
            bad.append(f"bg '{n}' が kinetic_bg.pattern_mask で None を返します（模様の実体がありません）")
    # direction の項目の置き場（look.py の許可リストが表から作られていること）
    for k_ in ("trans", "trans_sec", "trans_seed"):
        if k_ not in look.LINE_ITEM_KEYS:
            bad.append(f"direction の行の項目 {k_} が look.LINE_ITEM_KEYS にありません")
    # つなぎの置き換え（trans_replacement）：台帳に渡すプランの写しに同じ dict を当てて数える。karaoke の行は enter:karaoke が残り、erase の行は exit:erase が残る
    # （描画器は入りの動きだけを置き換える。台帳が別に motion を書き換えると、描画と逆の数になる）
    def _row(i, ent):
        return {"index": i, "start": float(i), "end": float(i) + 2.0, "entrance": ent, "motion": ent, "layout": "center", "exit": None, "hold": None}

    for ent, want in (("karaoke", [("enter", "karaoke"), ("exit", "swap"), ("exit", "fade")]), ("erase", [("exit", "erase"), ("exit", "swap")]),
                      ("slam", [("enter", "cut"), ("exit", "swap"), ("exit", "fade")])):
        pv, cu = _row(1, "cut"), _row(2, ent)
        o_p, o_c = trans_replacement(pv, cu)
        eff = [dict(pv, **o_p), dict(cu, **o_c)]
        got = collect_used(eff, has_direction=True)
        for g_, n_ in want:
            if n_ not in got.get(g_, {}):
                bad.append(f"つなぎの置き換え: 入り {ent} の行を置き換えた後の台帳に {g_}:{n_} がありません（{sorted(got.get(g_, {}))}）")
        if ent == "slam" and "slam" in got.get("enter", {}):
            bad.append("つなぎの置き換え: slam の入りは cut に置き換わるのに、台帳に enter:slam が残っています")
        if ent == "karaoke" and "cut" in got.get("enter", {}) and "karaoke" not in got.get("enter", {}):
            bad.append("つなぎの置き換え: karaoke は置き換えないのに、台帳が cut に数えています")
    # つなぎを掛けられない入り：理由の文が出る入りと、出ない入り（direction の検査 look と描画器が同じ関数を呼ぶ）
    for ent_ in TRANS_STOP_ENTRANCES + TRANS_STOP_LONG_ENTRANCES:
        if ent_ not in entrance_names():
            bad.append(f"つなぎを止める入り '{ent_}' が登録表の入りにありません")
        if not trans_entrance_reason(ent_):
            bad.append(f"つなぎを止める入り '{ent_}' の理由の文がありません")
    for ent_ in ("cut", "karaoke", "erase", "slam", None):
        if trans_entrance_reason(ent_) is not None:
            bad.append(f"入り {ent_} はつなぎを止めないはずです: {trans_entrance_reason(ent_)}")
    # 置き換えられた退場は「使った」と数えず（exit 群に入れない）、つなぎの replaced に残す。もともと swap の退場は置き換えるものが無い（replaced は空）
    for ex_, mo_, want_rep, want_exit in ((None, "cut", {"exit": "fade"}, {"fade": 1}), ("fade:0.3", "cut", {"exit": "fade"}, {"fade": 1}),
                                          ("swap", "cut", {}, {"swap": 1, "fade": 1}), (None, "erase", {"exit": "erase"}, {"fade": 1})):
        pv, cu = dict(_row(1, "cut"), exit=ex_, motion=mo_), _row(2, "cut")
        o_p, o_c = trans_replacement(pv, cu)
        rep_ = trans_replaced(pv, o_p)
        if rep_ != want_rep:
            bad.append(f"つなぎの replaced: 前の行の退場 {ex_}・動き {mo_} で {rep_}（{want_rep} のはず）")
        eff = [dict(pv, **o_p), dict(cu, **o_c)]
        got = collect_used(eff, has_direction=True, trans=[("push", 2.0, rep_)], no_exit={1} if rep_ else ())
        have = {n_: v_["n"] for n_, v_ in got.get("exit", {}).items()}
        if have != want_exit:
            bad.append(f"つなぎの replaced: 前の行の退場 {ex_}・動き {mo_} の exit 群が {have}（{want_exit} のはず。置き換えられた退場を数えない）")
        want_tr = {"exit": {want_rep["exit"]: 1}} if want_rep else {}
        if got["trans"]["push"].get("replaced") != want_tr:
            bad.append(f"つなぎの replaced: trans の欄の replaced が {got['trans']['push'].get('replaced')}（{want_tr} のはず）")
    for group, keys, label in (("item", look.LINE_ITEM_KEYS, "look.LINE_ITEM_KEYS"),
                               ("page", look.PAGE_GROUP_OPTIONAL_KEYS | look.PAGE_TOP_KEYS, "look.PAGE_GROUP_OPTIONAL_KEYS ＋ PAGE_TOP_KEYS"),
                               ("layer", look.DIRECTION_TOP_KEYS, "look.DIRECTION_TOP_KEYS")):
        miss = sorted(n for n in names(group, direction=True) if n not in keys)
        if miss:
            bad.append(f"{group}（{label}）: 表にあって許可リストに無い名前 {miss}")
    src = inspect.getsource(kinetic)
    for group in ("item", "page"):
        for n in names(group):
            if f'"{n}"' not in src:
                bad.append(f'{group} \'{n}\' の綴り "{n}" が kinetic.py に出てきません（描画・組み立ての側に実体が無い）')
    # 実体 → 表（自動の割り当て・定数が使う名前が、表に無いまま通らないようにする）
    def in_table_q(label, qnames, groups):
        """「群:名前」の形の名前が、表に登録されていて、期待する群のものか（形が違う・未登録・別の群は食い違い）"""
        for qn in qnames:
            try:
                g_, n_ = split_q(qn)
            except ValueError as e:
                bad.append(f"{label}: {e}")
                continue
            if g_ not in groups:
                bad.append(f"{label}: '{qn}' は {'・'.join(groups)} 群の名前のはずです")

    in_table_q("kinetic.VERSE_MOTIONS・QUIET_MOTIONS・HOOK_MOTIONS", kinetic.VERSE_MOTIONS + kinetic.QUIET_MOTIONS + kinetic.HOOK_MOTIONS, ("enter",))
    in_table_q("kinetic.MEANING_RULES の動き", [m for _w, m in kinetic.MEANING_RULES], ("enter", "exit"))      # erase は退場の動き（exit 群）
    in_table("kinetic.INTERLUDE_BAR_EFFECTS", kinetic.INTERLUDE_BAR_EFFECTS, "fx")
    in_table("kinetic.INTERLUDE_CAMERAS", kinetic.INTERLUDE_CAMERAS, "cam")
    in_table_q("kinetic_bg の PATTERNS_*", set(kinetic_bg.PATTERNS_WA) | set(kinetic_bg.PATTERNS_POP) | set(kinetic_bg.PATTERNS_DEFAULT) | set(kinetic_bg.PATTERNS_KIDS), ("bg",))
    flat = set()
    for prof in itertools.product((0.0, 0.2), (0.0, 0.3), (90.0, 105.0, 120.0, 140.0), (False, True), (False, True),
                                  (1.0, 3.0), (False, True), (False, True)):
        flat |= kinetic_fx.enabled_techniques({"repeat_ratio": prof[0], "kanji_ratio": prof[1], "bpm": prof[2], "wa": prof[3],
                                               "pop": prof[4], "density": prof[5], "has_quiet": prof[6], "kids": prof[7]})
    in_table_q("kinetic_fx.enabled_techniques が返す名前", flat, GROUPS)
    # 自動の割り当て（kinetic_auto）：除いた部品は登録されていて理由がある／候補の数／1カットの上限／同じ行の続きの境目
    import kinetic_auto

    for (g_, n_), why in kinetic_auto.excluded().items():
        if not is_registered(g_, n_):
            bad.append(f"kinetic_auto が除いた部品 {g_}:{n_} が登録表にありません")
        if not why:
            bad.append(f"kinetic_auto が除いた部品 {g_}:{n_} に理由がありません")
    on_all = by_mood({"always"})
    for g_ in ("design", "treat_design", "trans"):
        if not kinetic_auto.candidates(on_all, g_):
            bad.append(f"自動の候補が空です: {g_}")
    ok_c = {"layout": "center", "layout_design": None, "texture": None, "treat": [{"name": "edge/single"}], "trans": "push"}
    if kinetic_auto.check_limits(ok_c):
        bad.append(f"1カットの上限: 通るはずの行が止まりました {kinetic_auto.check_limits(ok_c)}")
    for label, c_ in (("同じ原理2つ", {"layout": "center", "treat": [{"name": "edge/single"}, {"name": "edge/double"}]}),
                      ("3つ", {"layout": "center", "treat": [{"name": "edge/single"}, {"name": "fill/stripes"}, {"name": "mark/box"}]}),
                      ("texture＋2つ", {"layout": "center", "texture": "grain", "treat": [{"name": "edge/single"}, {"name": "fill/stripes"}]}),
                      ("長い影が重なる", {"layout": "center", "texture": "long_shadow", "treat": [{"name": "shadow/hard"}]}),
                      ("意匠なのに原理でない", {"layout": "center", "layout_design": "fuda"})):
        if not kinetic_auto.check_limits(c_):
            bad.append(f"1カットの上限: 超えているはずの行が通りました（{label}）")
    prev_ = {"index": 1, "start": 0.0, "end": 2.0, "stack_group": 0}
    for label, cur_, item_ in (("page", {"index": 2, "page_group": 0}, None), ("stack", {"index": 2, "stack_group": 0}, None),
                               ("align_to_prev", {"index": 2, "align_to_prev": True}, None), ("keep_rows", {"index": 2}, {"keep_rows": True})):
        if not kinetic.same_line_send(prev_, cur_, item_):
            bad.append(f"同じ行の続き（{label}）の境目が、つなぎを掛けられる境目になっています")
    if kinetic.same_line_send(prev_, {"index": 2, "stack_group": 1}, None) or kinetic.same_line_send(prev_, {"index": 2}, None):
        bad.append("別の行の境目（stack の群が違う・送りなし）が、同じ行の続きと判定されています")
    eq_bad, _n = check_enabled_equivalence()
    bad.extend("enabled_techniques（表から引く）が凍結した if の列と違います: " + b_ for b_ in eq_bad)
    assigned = set()
    for func in (kinetic_fx.assign_techniques, kinetic.build_plan, kinetic_bg.assign_backgrounds):
        assigned |= _assigned_literals(func)
    for key, name in sorted(assigned):
        group = _ASSIGN_KEY_GROUP.get(key, "wipe" if key == "wipe" else None)
        if group is None:
            continue
        ok = is_registered(group, name) or (group == "enter" and name in entrance_names())
        if not ok:
            bad.append(f"自動の割り当てが {key} に置く名前 '{name}' が表の {group} 群にありません")
    for group in ("under", "wipe"):
        keys = [n for k, n in assigned if _ASSIGN_KEY_GROUP.get(k, k) == group]
        same(f"{group}（kinetic_bg.assign_backgrounds が置く名前）", names(group), keys)
    return bad


def selftest():
    """collect_used の数え方（振る舞いを数える）を、小さな合成プランで確かめる。食い違いの文の一覧を返す（空なら一致）"""
    bad = []

    def cut(i, **kw):
        c = {"index": i, "start": float(i), "end": float(i) + 1.0, "entrance": "cut", "motion": "cut", "layout": "center",
             "exit": None, "hold": None, "decor": None, "texture": None, "camera": "still"}
        c.update(kw)
        return c

    def get(res, g, n):
        return res.get(g, {}).get(n)

    cuts = [cut(1), cut(2, exit="fade"), cut(3, exit="fade:0.5"), cut(4, motion="erase", entrance="mask"),
            cut(5, motion="erase", entrance="mask", exit="swap"), cut(6, motion="erase", entrance="mask", exit="fall"),
            cut(7, entrance="mask", motion="slam")]
    auto = collect_used(cuts)
    fade = get(auto, "exit", "fade")
    if not fade or fade["n"] != 4 or fade.get("by_default") != 3:
        bad.append(f"exit:fade（None 2 行・素の fade 1 行・fade:秒 1 行。既定は 3 行）の数え方が違います: {fade}")
    erase = get(auto, "exit", "erase")
    if not erase or erase["n"] != 1:
        bad.append(f"exit:erase は退場が None の行 1 つだけのはずです（swap・fall の行では効かない）: {erase}")
    if get(auto, "enter", "erase"):
        bad.append("erase が enter に数えられています")
    if not get(auto, "enter", "mask") or not get(auto, "enter", "slam"):
        bad.append("enter は entrance と motion の両方を数えるはずです")
    if any(v["source"] != "auto" for g in auto.values() for v in g.values()):
        bad.append("direction を使わない曲の source は auto だけのはずです")
    items = {2: {"exit": "fade"}, 4: {"entrance": "erase"}}
    d = collect_used(cuts, items=items, has_direction=True)
    sources = {v["source"] for g in d.values() for v in g.values()}
    if sources - {"direction", "direction_default"}:
        bad.append(f"direction を使う曲に auto／mixed が出ています: {sources}")
    f2 = get(d, "exit", "fade")
    if not f2 or f2["source"] != "direction" or f2["named"] != 1 or f2["n"] != 4:
        bad.append(f"exit:fade は 4 行のうち 1 行が名指しのはずです: {f2}")
    if get(d, "exit", "erase")["source"] != "direction":
        bad.append("entrance: erase で名指しした erase は direction のはずです")
    # first_t：退場・保持は画に出る時刻、つなぎは境目
    tc = collect_used([cut(1, exit="fade", hold="breathe")], hold_start=lambda c: c["start"] + 0.2,
                      exit_start=lambda c: c["end"] - 0.1, trans=[("push", 5.0)], has_direction=True)
    if get(tc, "exit", "fade")["first_t"] != 1.9 or get(tc, "hold", "breathe")["first_t"] != 1.2:
        bad.append(f"first_t（退場は終わり − 長さ、保持は入りの後）が違います: {get(tc, 'exit', 'fade')} {get(tc, 'hold', 'breathe')}")
    tr_ = get(tc, "trans", "push")
    if not tr_ or tr_["first_t"] != 5.0 or tr_["n"] != 1 or tr_["unit"] != "行" or tr_["source"] != "direction":
        bad.append(f"trans の数え方が違います: {tr_}")
    w = collect_used([cut(1, wipe="torn"), cut(2, wipe="circle")], wipes=[2])
    if list(w.get("wipe", {})) != ["circle"]:
        bad.append(f"ワイプは背景が替わる行だけ数えるはずです: {w.get('wipe')}")
    return bad


if __name__ == "__main__":
    problems = verify() + selftest()
    print("登録数：" + "、".join(f"{g} {n}" for g, n in counts().items()))
    for p in problems:
        print("食い違い：" + p)
    print("一致" if not problems else f"{len(problems)} 件の食い違い")
    sys.exit(1 if problems else 0)
