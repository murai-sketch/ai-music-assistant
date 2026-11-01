"""部品が実際に画に出ているかを数字で確かめる。
同じ時刻を「その部品あり」「なし」で描いて、違うピクセルの割合（%）を出す。

差の見方（RGB の各チャネルの差の最大値 d を画素ごとに取る）：
  見える    d >= 2 の画素の割合（%）。合否はこちら。0% なら「見えない」
  はっきり  d > 24 の画素の割合（%）。参考値
  maxΔ     d の最大値。0 は「本当に何も描いていない」、0 より大きいのに見える側が 0% は「薄い（差はあるが 2 に届かない）」
状態：ok（見える側が 0% でない）／zero（maxΔ が 0＝描いていない）／thin（薄い）／skip（この曲では測れない。理由を出す）／error（描画で例外）

使い方（scripts/lyric_video で実行）：
  measure_parts.py <背景画像> <音源ハッシュ>                      既定の部品（fall/drift/breathe/wave/jitter/long_shadow）を、プランで使っている行で測る
  measure_parts.py <背景画像> <音源ハッシュ> --part exit:fall     指定した部品を測る（複数回書ける。群:名前。群は kinetic_parts の群）
  measure_parts.py <背景画像> <音源ハッシュ> --all                登録表の全部品を一巡し、0% の部品と、測れない部品を最後に一覧で出す
  measure_parts.py <背景画像> <音源ハッシュ> --all --group exit --group hold   群を絞る（複数回書ける）
  --look <テーマ名>      direction.json が無い曲でテーマだけ使っているとき、そのテーマ名（direction があれば direction の look、無ければプランの md の1行目から読む）
  --duration <秒>        曲の長さ。direction の曲で省くと、最後の行の終わり + 6 秒で代用する（出力の頭に「推定」と出す）

曲ごとに、本番と同じ道（テーマ・書体・direction・点の層）で描く。direction.json がある曲はテーマ付きの道を通る。
テーマ付きの道は背景が単色（＋紙の粒）なので、背景カメラ（cam）・背景の模様と二色化（bg）・ワイプ（wipe）は画に出ない。それらは「測れない」と理由を出す。
プランでその部品を使っている行があればその行で測る。無ければ、使える行に仮付けして測る（「仮付け」と出す）。
適した行が無いときは、条件を黙って落とさず「測れない」と理由を出す（背景の絵が無い曲で bg:duotone や cam を測れない、など）。
行の項目が値の指定を要する部品（item／page／layer／点の層・間奏の効果・karaoke・carry など）は「測れない」と出す。
境目に掛かる群（trans）は行の項目ではないので、別の測り方をする（measure_trans）：①つなぎを掛けられる境目（掛ける条件を満たす。プランで既に使っている境目 → 仮付けできる境目の順）を選ぶ
②その境目に trans を付けた画と、付けない画を、転換の 25%・50%・75% の時刻で描いて差を取る ③出す値は読み字の群と同じ3つ（見える・はっきり・maxΔ）。
つなぎは背景の道に依存しないので、テーマ付きの曲（direction のある曲）なら測れる。direction の無い曲には掛からない（つなぎは direction で名指しした行だけ）ので「測れない」と理由を出す。
構図の原理（layout 群の plate・cell・zone・big_char・strew・path・page と、design 群の「原理/意匠」）は direction のあるテーマ付きの曲だけで測る：行を center にした画（なし）と、原理と意匠を付けた画（あり）を比べる
（原理だけを指すときは意匠の先頭の1つ。縦組みの意匠は、本番と同じ道 kinetic.arrange_vertical で段と大きさを決めてから描く）。その曲の safe_area などの検査が止める行は「測れない」と理由を出す。
字の加工の意匠（treat_design 群の「原理/意匠」）は、テーマ付きの曲で測る：行を加工なしにした画（なし）と、行の項目 treat に意匠を付けた画（あり）を比べる
（字を指す意匠は 2 字目に付ける。縦組み・karaoke・構図の原理の行、mark・warp は center・left・right・diagonal 以外の行は測れない行として外す。fill/kasure は字 96px 以上の行だけ）。
背景カメラ・背景の模様は背景画像に掛かるので、<背景画像> には模様のある画像を渡す（なめらかな画像だと差が小さく出る）。
増補の装飾・背景・カメラ（decor・bg・cam の decos/ にある名前）は、テーマ付きでもテーマ無しでも掛かる（行の項目 decor・bgfx・camera）。増補の画面効果（fx）は interludes の区間が要るので、この道具では測れない（デモ T6 の測定が区間の全フレームで測る）。
動きつき構図・立体・紙の変形（scene 群）は、行の項目 scene で名指しした行と、付けない行を比べる（center 系の構図で、字の加工・保持・つなぎが無い、2 秒以上の行）。
--cost：画に出ているかではなく、部品あり・なしを同じ行・同じ時刻で描いた 1 フレームの時間（ms）の差を出す。測るときは他の処理を止める（機械の負荷で変わる）。"""
import argparse
import contextlib
import copy
import io
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np

import kinetic
import kinetic_fx
import kinetic_deco
import kinetic_layout
import kinetic_motion
import kinetic_parts
import kinetic_treat
from styles import DEFAULT_STYLE, get_style

LEGACY = ("fall", "drift", "breathe", "wave", "jitter", "long_shadow")
VISIBLE = 2     # 見える：RGB の差の最大値がこれ以上
CLEAR = 24      # はっきり：これより大きい

# 群 → (プランの項目, 「なし」の値)。値の入れ方が単純なものだけ。ここに無い群・部品は「測れない」
FIELD = {"enter": ("entrance", "cut"), "hold": ("hold", None), "exit": ("exit", "swap"), "decor": ("decor", None), "scene": ("scene", None),
         "layout": ("layout", "center"), "cam": ("camera", "still"), "under": ("under", None), "wipe": ("wipe", None)}
# ワイプの「なし」は別の種類にする（全行が値を持つので None にできない）
WIPE_OTHER = {"straight": "circle", "circle": "straight", "torn": "straight"}
# 仮付けに追加の指定が要る（テーマ・単語時刻・carry の指定など）ので測れない部品
NEEDS_EXTRA = {("enter", "karaoke"), ("hold", "carry"), ("treat", "bouten"), ("treat", "read_ink"), ("treat_design", "mark/bouten")}
# 値の指定（向き・秒・group の範囲など）が要る群。この道具では測れない
NEEDS_VALUE_GROUPS = ("item", "page", "layer", "points")
# 行の項目ではなく、境目に掛かる群（measure_trans で測る）
BOUNDARY_GROUPS = ("trans",)
# テーマ付きの道（単色の背景）を通らない群
BACKGROUND_GROUPS = ("cam", "bg", "wipe")


class NotMeasurable(Exception):
    pass


def theme_name_from_md(work):
    """kinetic_plan.md の1行目 `<!-- 見た目: 名前（…） -->` からテーマ名を読む。無ければ None"""
    p = Path(work) / "kinetic_plan.md"
    if not p.exists():
        return None
    m = re.search(r"見た目:\s*(\S+?)（", p.read_text(encoding="utf-8").split("\n", 1)[0])
    return m.group(1) if m else None


def build_look(work, plan, look_name=None, duration=None):
    """曲ごとの見た目（本番の prepare_plan が返す runtime と同じ形）。テーマ・direction が無い曲は (style, None, 注記)。
    プランは作り直さない（手で直したプランをそのまま測る）。戻り値 (style, runtime か None, 注記の文)"""
    import look

    style = get_style(DEFAULT_STYLE)
    direction = look.load_direction(work)
    name = look_name or (direction or {}).get("look") or theme_name_from_md(work)
    if direction is None and not name:
        return style, None, "テーマ: なし／direction: なし（従来の道）"
    theme = look.load_theme(name) if name else None
    fonts = look.resolve_theme_fonts(theme) if theme else {}
    note_dur = "未指定"
    if direction is not None:
        style = dict(style, hold_mode="sung_end")     # prepare_plan と同じ（direction のある曲は歌い終わり方式）
        if duration is None:
            duration = plan[-1]["end"] + 6.0
            note_dur = f"推定 {duration:.1f}秒（最後の行の終わり + 6 秒）"
        else:
            note_dur = f"{duration:.1f}秒"
    rt = {"style": style, "look": name, "theme": theme, "fonts": fonts, "direction": direction is not None,
          "direction_data": direction, "variant": None, "duration": duration, "cache_dir": str(work)}
    where = f"テーマ: {name}／direction: {'あり' if direction is not None else 'なし'}／duration: {note_dur}"
    return style, rt, where


class Meter:
    def __init__(self, image, hash_, look_name=None, duration=None):
        self.image = image
        work = HERE / "_work" / hash_
        if not (work / "kinetic_plan.json").exists():
            raise FileNotFoundError(f"kinetic_plan.json が無いため測れません（{work.name}）")
        if not (work / "beats.json").exists():
            raise FileNotFoundError(f"beats.json が無いため測れません（{work.name}）。この曲は拍が取れていないので、先に拍を作ってください")
        self.data = json.load(open(work / "kinetic_plan.json"))
        beats = json.load(open(work / "beats.json"))
        self.beats = beats["beats"] if isinstance(beats, dict) and "beats" in beats else beats
        self.plan = self.data["plan"]
        self.style, self.rt, self.where = build_look(work, self.plan, look_name, duration)
        self.themed = bool(self.rt and self.rt.get("theme"))
        if self.rt and self.rt.get("direction_data") is not None:
            import look

            look.check_direction(self.rt["direction_data"], len(self.data.get("alignment") or self.plan))

    def header(self):
        pts = ""
        if self.rt and self.rt.get("direction_data") is not None:
            r = self.renderer(self.plan)
            pts = f"／点の層 {len(r.points)} 件／描画器の themed: {r.themed}"
        return f"[曲] 行 {len(self.plan)}／{self.where}／themed: {'True' if self.themed else 'False'}{pts}"

    def renderer(self, plan):
        rt = None if self.rt is None else dict(self.rt)
        return kinetic.KineticRenderer(self.image, plan, self.beats, self.style, duration=(rt or {}).get("duration"),
                                       backgrounds=self.data.get("backgrounds"), look=rt)

    @staticmethod
    def stats(ra, rb, t):
        """(見える %, はっきり %, maxΔ)。RGB の各チャネルの差の最大値で見る"""
        a = np.asarray(ra.frame_at(t).convert("RGB"), dtype=np.int16)
        b = np.asarray(rb.frame_at(t).convert("RGB"), dtype=np.int16)
        d = np.abs(a - b).max(axis=2)
        return float((d >= VISIBLE).mean() * 100), float((d > CLEAR).mean() * 100), int(d.max())

    def diff_ratio(self, plan_a, plan_b, t):
        """（旧名の入口）見える側の割合だけ返す"""
        return self.stats(self.renderer(plan_a), self.renderer(plan_b), t)[0]

    def apply(self, group, name, cut, on):
        """cut に部品を付ける／外す（on=False は「なし」の値）。付けられない部品は None を返す"""
        if group in ("layout", "design") and (group == "design" or name in kinetic_layout.PRINCIPLES):
            # 構図の原理（原理だけを測るときは、意匠の先頭の1つを付ける）。「なし」は center。縦組みの意匠の段・大きさは finish_layout が決める
            if on:
                pr, dn = name.split("/", 1) if group == "design" else (name, kinetic_layout.design_names(name)[0])
                cut["layout"], cut["layout_design"] = pr, dn
            else:
                cut["layout"] = "center"
                cut.pop("layout_design", None)
                cut.pop("vertical_typeset", None)
            return cut
        if group == "treat_design":
            if on:
                d = kinetic_treat.load_design(*kinetic_treat.split_name(name))
                cut["treat"] = [{"name": name, "at": 2} if d["scope"] == "at" else {"name": name}]
            else:
                cut.pop("treat", None)
            return cut
        if group == "treat":
            if name in ("grain", "misregister", "long_shadow"):
                cut["texture"] = name if on else None
            elif name == "emphasis":
                cut["emphasis"] = bool(on)
            elif name == "koma":
                cut["koma"] = 12 if on else 0
            else:
                return None
        elif group == "bg":
            if kinetic_deco.is_deco("bg", name):
                cut["bgfx"] = f"deco:{name}" if on else None        # 増補の背景の絵（direction の行の項目 bgfx）
            else:
                cut["bgfx"] = (name if name == "duotone" else f"pattern:{name}") if on else None
        elif group == "fx" and name == "flash":
            cut["flash"] = bool(on)
        elif group == "exit" and name == "erase":
            # 退場の動き。motion が erase で、退場が fade のときだけ右から消える。「なし」は motion を別の値にする
            cut["motion"] = "erase" if on else "cut"
            cut["exit"] = "fade"
        elif group == "wipe":
            cut["wipe"] = name if on else WIPE_OTHER[name]
        elif group in FIELD:
            key, off = FIELD[group]
            cut[key] = name if on else off
            if group == "enter":
                cut["motion"] = cut[key]
        else:
            return None
        return cut

    def finish_layout(self, plan):
        """構図の原理の仮付けのあと：縦組みの意匠の行に、本番と同じ道（kinetic.arrange_vertical）で段の切り方と大きさを決める"""
        import look

        marked = [c for c in plan if c.get("layout_design") and kinetic_layout.vertical_box(c["layout"], c["layout_design"]) is not None]
        if not marked:
            return
        for c in marked:
            c["vertical_typeset"] = "vert"
        direction = self.rt.get("direction_data")
        theme = self.rt.get("theme")
        kinetic.arrange_vertical(plan, direction, theme, look.voice_defaults(direction, theme))

    def uses(self, group, name, cut):
        if group == "treat_design":
            return any(e["name"] == name for e in cut.get("treat") or [])
        if group == "design":
            return f"{cut.get('layout')}/{cut.get('layout_design')}" == name
        if group == "layout" and name in kinetic_layout.PRINCIPLES:
            return cut.get("layout") == name
        if group == "treat" and name in ("emphasis", "koma"):
            return bool(cut.get(name))
        if group == "treat":
            return cut.get("texture") == name
        if group == "bg":
            return cut.get("bgfx") == (f"deco:{name}" if kinetic_deco.is_deco("bg", name) else name if name == "duotone" else f"pattern:{name}")
        if group == "fx":
            return bool(cut.get("flash"))
        if group == "exit" and name == "erase":
            return cut.get("motion") == "erase" and cut.get("exit") in (None, "fade")
        if group == "wipe":
            return cut.get("wipe") == name
        if group in FIELD:
            return cut.get(FIELD[group][0]) == name
        return False

    def times(self, group, name, cut):
        dur = cut["end"] - cut["start"]
        if group == "fx" and name == "flash":
            return [("着地の直後", cut["land"] + 0.5 / kinetic.FPS)]
        if group == "treat" and name == "koma":
            e = kinetic.ENTRANCE_FRAMES.get(cut.get("entrance"), 6) / kinetic.FPS
            return [("入りの途中", cut["start"] + max(e * 0.5, 0.02)), ("入りの直後", cut["start"] + e + 0.1)]
        if group == "hold" and name == "heartbeat":
            # 脈は拍に合わせて出る。行の中の最初の拍の少し後を2点と、中ほど（拍の直後すぎる点は差が出ないことがある）
            bt = [b for b in self.beats if isinstance(b, (int, float)) and cut["start"] + 0.4 < b < cut["end"] - 0.5]
            b0 = bt[0] if bt else cut["start"] + dur * 0.5
            return [("拍の0.2秒後", b0 + 0.2), ("拍の0.4秒後", b0 + 0.4), ("止まっている間", cut["start"] + dur * 0.5)]
        if group == "exit" and name == "erase":
            # 行の終わりの 8 フレームで右から消える
            return [("消え始め", cut["end"] - 7.5 / kinetic.FPS), ("消えの半ば", cut["end"] - 4 / kinetic.FPS), ("終わり", cut["end"] - 0.02)]
        if group == "exit" and kinetic_motion.is_motion("exit", name):
            # W6 の退場：退場の進み p＝0.25・0.5・0.75・0.95（行の終わりから退場の長さだけ遡る）
            lx = kinetic_motion.phase_len("exit", name, dur)
            return [(f"退場 p={q:g}", cut["end"] - lx * (1 - q)) for q in (0.25, 0.5, 0.75, 0.95)]
        if group == "exit":
            out = max(min(dur * 0.3, 0.55), 0.14)
            return [("退場の直前", cut["end"] - out - 0.05), ("退場の半ば", cut["end"] - out / 2), ("終わり", cut["end"] - 0.02)]
        if group == "hold" and kinetic_motion.is_motion("hold", name):
            # W6 の保持：量が立ち上がった後の、拍・乱数で出る動きを拾うため、行の中ほどから 0.1 秒おきに 10 点（まれにしか出ない動きがある）
            t0 = cut["start"] + min(dur * 0.4, 1.0)
            return [(f"保持 +{k * 0.1:.1f}秒", t0 + k * 0.1) for k in range(10)]
        if group == "hold":
            return [("入りの直後", cut["start"] + 0.1), ("止まっている間", cut["start"] + dur * 0.5)]
        if group == "scene":
            return [("0.4秒", cut["start"] + min(0.4, dur * 0.2)), ("1.0秒", cut["start"] + min(1.0, dur * 0.45)), ("止まっている間", cut["start"] + dur * 0.6)]
        if group == "cam" and kinetic_deco.is_deco("cam", name):
            # 増補のカメラ（画面全体）：行の頭・語のあたり・中ほど・終わり近く（語に合わせて動くものは前半に動く）
            return [("行の頭 0.15秒", cut["start"] + 0.15), ("行の 0.6秒", cut["start"] + min(0.6, dur * 0.4)), ("止まっている間", cut["start"] + dur * 0.5)]
        if group == "decor" and kinetic_deco.is_deco("decor", name):
            return [("0.5秒", cut["start"] + min(0.5, dur * 0.3)), ("止まっている間", cut["start"] + dur * 0.6)]
        if group == "wipe":
            # 背景が替わる行の頭の 5 フレームがワイプ。p=0.4 と 0.8
            return [("ワイプの途中", cut["start"] + 2 / kinetic.FPS), ("ワイプの終わり近く", cut["start"] + 4 / kinetic.FPS)]
        if group == "enter" and kinetic_motion.is_motion("enter", name):
            e = kinetic_motion.phase_len("enter", name, dur, len("".join(cut["rows"])))
            return [(f"入り p={q:g}", cut["start"] + e * q) for q in (0.25, 0.5, 0.75)] + [("止まっている間", cut["start"] + dur * 0.5)]
        if group == "enter":
            e = kinetic.ENTRANCE_FRAMES.get(name, 6) / kinetic.FPS
            return [("入りの途中", cut["start"] + max(e * 0.5, 0.02)), ("止まっている間", cut["start"] + dur * 0.5)]
        return [("止まっている間", cut["start"] + dur * 0.5)]

    def suitable(self, group, name, i, c):
        """この行で、この部品の差が画に出うるか。(はい／いいえ, 満たさない条件の文)"""
        if c.get("hidden"):
            return False, "字幕に出さない行"
        need = 1.5 if group in ("exit", "hold") else 1.0
        if group in ("enter", "hold", "exit") and kinetic_motion.is_motion(group, name):
            need = max(need, kinetic_motion.min_cut_sec(group, name) + (1.0 if group == "enter" else 0.0))     # W6：意匠の min_cut（入りは、入りの後の止まっている点も測るので 1 秒足す）
        if c["end"] - c["start"] < need:
            return False, f"行の長さが {need} 秒未満"
        if (c.get("vertical_typeset") or c.get("layout") == "vertical") and group not in ("layout", "design"):
            return False, "縦組みの行"
        if group in ("layout", "design") and (c.get("vertical_typeset") or c.get("layout") == "vertical"):
            return False, "縦組みの行（段が縦用に組んである）"
        if c.get("entrance") == "karaoke":
            return False, "karaoke の行"
        if group == "treat_design":
            p_, n_ = kinetic_treat.split_name(name)
            if c.get("layout") in kinetic_layout.PRINCIPLES:
                return False, "構図の原理の行"
            if p_ in ("mark", "warp") and c.get("layout") not in ("center", "left", "right", "diagonal"):
                return False, "構図が center・left・right・diagonal の行ではない"
            if c.get("treat"):
                return False, "字の加工を既に掛けている行"
            if name == "fill/kasure" and len(c.get("text", "")) > 4:
                return False, "字が 96px 以上にならない長さの行（kasure は 96px 以上だけ）"
            if c.get("read_ink") and p_ == "fill":
                return False, "ink を掛けている行"
        if group == "scene":
            if (c.get("hold") or c.get("treat") or c.get("trans") or c.get("layout") not in ("center", "left", "right", "diagonal")
                    or c.get("read_ink") or c.get("bouten")):
                return False, "字の加工・保持・つなぎ・center 系でない構図の行（scene と一緒に使えない）"
            if len(c.get("rows") or []) < 1 or c["end"] - c["start"] < 2.0:
                return False, "行の長さが 2.0 秒未満"
        deco = group in ("decor", "bg", "cam", "fx") and kinetic_deco.is_deco(group, name)
        if deco:
            pass        # 増補（kinetic_deco）は、背景が単色でも絵でも、テーマ付きでも掛かる
        elif group == "cam" or (group == "bg" and name == "duotone"):
            # 背景カメラ・二色化は背景の画像に掛かる。背景が写真の行で測る（単色の行では見えない）
            if c["bg"] != "image":
                return False, "背景が絵の行ではない（カメラ・二色化は背景の絵に掛かる）"
        elif (group == "treat" and name == "long_shadow") or group == "bg":
            if c["bg"] == "image" or c.get("decor") is not None:
                return False, "背景が単色で装飾が無い行ではない"
        if group == "design" or (group == "layout" and name in kinetic_layout.PRINCIPLES):
            if c.get("layout") not in ("center", name.split("/", 1)[0]):
                return False, "構図が center の行ではない"
        if group == "treat" and name == "koma" and not kinetic.ENTRANCE_FRAMES.get(c.get("entrance"), 0):
            return False, "入りの動きが無い行（コマ打ちは入りの動きを刻む。cut は動かない）"
        if group == "decor" and name == "kanji" and not any(kinetic_fx._is_kanji(ch) for ch in c["text"]):
            return False, "漢字を含む行ではない"
        if group == "wipe" and self._prev_bg(i) == c["bg"]:
            return False, "背景が替わる行ではない（ワイプは背景が替わる行の頭だけ）"
        return True, ""

    def _prev_bg(self, i):
        """ワイプの元の背景（描画器と同じ決め方）。plan 全体（hidden を含む）の並びで、隣の行を見る"""
        if i > 0 and self.plan[i]["start"] - self.plan[i - 1]["end"] <= kinetic.GAP_FOR_REST:
            return self.plan[i - 1]["bg"]
        return "image"

    def pick_cuts(self, group, name):
        """([(行, 仮付けか)…], 理由)。条件を満たす行を、プランで使っている行 → 満たす行（仮付け）の順に並べる。
        満たす行が無ければ ([], 満たさなかった理由)＝条件を黙って落とさない"""
        why = {}
        ok = []
        for i, c in enumerate(self.plan):
            good, reason = self.suitable(group, name, i, c)
            if good:
                ok.append(c)
            else:
                why[reason] = why.get(reason, 0) + 1
        used = [(c, False) for c in ok if self.uses(group, name, c)]
        rest = [(c, True) for c in ok if not self.uses(group, name, c)]
        return used + rest, "、".join(f"{k} {v}行" for k, v in sorted(why.items(), key=lambda kv: -kv[1])[:3])

    def measure(self, group, name):
        """戻り値 (状態, 文)。状態：ok / zero / thin / skip（測れない） / error"""
        import look

        label = f"{group}:{name}"
        if group in BOUNDARY_GROUPS:
            return self.measure_trans(name)
        if group in NEEDS_VALUE_GROUPS:
            return "skip", f"{label}: 測れない（値の指定が要る部品。この道具では仮付けできない）"
        if (group, name) in NEEDS_EXTRA:
            return "skip", f"{label}: 測れない（仮付けに追加の指定が要る）"
        if group in FIELD and FIELD[group][1] == name:
            return "skip", f"{label}: 測れない（「なし」の値と同じ名前。差は出ない）"
        if group == "fx" and kinetic_deco.is_deco("fx", name):
            return "skip", f"{label}: 測れない（direction の interludes の区間が要る。デモ T6 の測定が、区間の全フレームで測る）"
        if group == "fx" and name != "flash":
            return "skip", f"{label}: 測れない（間奏の効果。間奏の区間で測る必要がある）"
        if self.themed and group in BACKGROUND_GROUPS and not kinetic_deco.is_deco(group, name):
            return "skip", f"{label}: 測れない（テーマ付きの曲の背景は単色で、{group} は画に出ない）"
        if group == "treat_design" and not self.themed:
            return "skip", f"{label}: 測れない（テーマの無い道には掛からない。字の加工はテーマ付きの direction の行の項目 treat で名指ししたときだけ）"
        if group in ("layout", "design") and (group == "design" or name in kinetic_layout.PRINCIPLES):
            if (self.rt or {}).get("direction_data") is None:
                return "skip", f"{label}: 測れない（direction の無い曲には出ない。構図の原理は direction の行の項目 layout で名指ししたときだけ）"
            if not self.themed:
                return "skip", f"{label}: 測れない（テーマの無い direction。測るのはテーマ付きの道）"
        cands, why = self.pick_cuts(group, name)
        if not cands:
            return "skip", f"{label}: 測れない（この曲に、測れる行が無い。満たさなかった条件：{why}）"
        if self.apply(group, name, copy.deepcopy(cands[0][0]), True) is None:
            return "skip", f"{label}: 測れない（行の項目がプランに無い、または対応する行が無い）"
        stopped = []
        for cut, provisional in cands[:16]:
            idx = self.plan.index(cut)
            on = copy.deepcopy(self.plan)
            off = copy.deepcopy(self.plan)
            # カメラと背景の模様はショット単位（build_plan がショットごとに決める）。同じショットの全行に付け外しする
            same_shot = [i for i, c in enumerate(self.plan) if c.get("shot") == cut.get("shot")] if group in ("cam", "bg") else [idx]
            for i in same_shot:
                self.apply(group, name, on[i], True)
                self.apply(group, name, off[i], False)
            vals = []
            if group in ("layout", "design"):
                try:
                    with contextlib.redirect_stdout(io.StringIO()):
                        self.finish_layout(on)
                except look.LookError as e:
                    stopped.append(f"#{cut['index']}: {str(e)[:60]}")
                    continue
            try:
                with contextlib.redirect_stdout(io.StringIO()):     # 描画器の注記（書体・延長など）は出さない
                    ra, rb = self.renderer(on), self.renderer(off)
                    for tname, t in self.times(group, name, cut):
                        vals.append((tname,) + self.stats(ra, rb, t))
            except look.LookError as e:
                # 本番の検査（安全域・下限など）が、この行への仮付けを止めた。別の行で測り直す
                stopped.append(f"#{cut['index']}: {str(e)[:60]}")
                continue
            except Exception as e:  # noqa: BLE001 描けない部品を一覧に出すために止めない
                return "error", f"{label}: 描画で例外 {type(e).__name__}: {e}"
            tag = "（仮付け）" if provisional else ""
            if stopped:
                tag += f"（先に試した {len(stopped)} 行は本番の検査が止めた）"
            text = (f"#{cut['index']} {label}{tag} dur={cut['end'] - cut['start']:.2f}s: "
                    + ", ".join(f"{n} 見える{v:.2f}%／はっきり{c:.2f}%／maxΔ{m}" for n, v, c, m in vals))
            return judge(vals), text
        return "skip", f"{label}: 測れない（試した {len(stopped)} 行すべてで本番の検査が止めた：{stopped[0]}）"

    def cost(self, group, name, rounds=3):
        """1フレームあたりの費用（ms）。部品あり・なしを同じ行・同じ時刻で描き、時刻ごとの中央値の差を出す。戻り値 (状態, 文, 差の ms か None)。
        測れない部品は理由を返す（落とさない）。描く時刻は times() と同じ（複数点の最大を『重い側』として併記）"""
        label = f"{group}:{name}"
        if group in BOUNDARY_GROUPS or group in NEEDS_VALUE_GROUPS or (group, name) in NEEDS_EXTRA:
            return "skip", f"{label}: 費用は測れない（この道具で仮付けできない部品）", None
        if group == "fx" and kinetic_deco.is_deco("fx", name):
            return "skip", f"{label}: 費用は区間（interludes）が要るので、デモ T6 の測定側で測る", None
        if self.themed and group in BACKGROUND_GROUPS and not kinetic_deco.is_deco(group, name):
            return "skip", f"{label}: 費用は測れない（テーマ付きの曲では画に出ない）", None
        cands, why = self.pick_cuts(group, name)
        if not cands:
            return "skip", f"{label}: 費用は測れない（測れる行が無い。満たさなかった条件：{why}）", None
        import time

        cut = cands[0][0]
        idx = self.plan.index(cut)
        on, off = copy.deepcopy(self.plan), copy.deepcopy(self.plan)
        self.apply(group, name, on[idx], True)
        self.apply(group, name, off[idx], False)
        with contextlib.redirect_stdout(io.StringIO()):
            ra, rb = self.renderer(on), self.renderer(off)
        ts = [t for _n, t in self.times(group, name, cut)][:6]
        rows = []
        for t in ts:
            ra.frame_at(t)
            rb.frame_at(t)        # 1回目は準備（書体・キャッシュ）なので数えない
        for t in ts:
            a, b = [], []
            for _ in range(rounds):
                t0 = time.perf_counter()
                ra.frame_at(t)
                a.append((time.perf_counter() - t0) * 1000)
                t0 = time.perf_counter()
                rb.frame_at(t)
                b.append((time.perf_counter() - t0) * 1000)
            rows.append((sorted(a)[len(a) // 2], sorted(b)[len(b) // 2]))
        d = [x - y for x, y in rows]
        return "ok", (f"{label}（行#{cut['index']}）: あり {sum(x for x, _ in rows) / len(rows):.1f}ms／なし {sum(y for _, y in rows) / len(rows):.1f}ms／"
                      f"差の平均 {sum(d) / len(d):.1f}ms・最大 {max(d):.1f}ms（{len(ts)} 時刻×{rounds} 回の中央値）"), sum(d) / len(d)

    def trans_pick(self, name):
        """([(行の位置, 仮付けか)…], 理由)。つなぎを掛けられる境目。プランで既に name を使っている境目 → 仮付けできる境目の順。
        掛ける条件のうち、前の行の終わりと今の開始の差・行の長さ・前の行の exit 名指し・hidden をここで見る（間奏・読める区間は描画器の検査が止める）"""
        import kinetic_trans

        dir_ = self.rt.get("direction_data") if self.rt else None
        items = kinetic._direction_items(dir_, len(self.plan)) if dir_ is not None else []
        need = kinetic_trans.DEFAULT_SEC[name] + kinetic.TRANS_READ_MIN_SEC
        why = {}
        used, rest = [], []
        for j, c in enumerate(self.plan):
            if j == 0:
                why["最初の行（前の行が無い）"] = why.get("最初の行（前の行が無い）", 0) + 1
                continue
            p = self.plan[j - 1]
            reason = None
            if c.get("hidden") or p.get("hidden"):
                reason = "字幕に出さない行が絡む"
            elif abs(p["end"] - c["start"]) >= kinetic.TRANS_GAP_SEC:
                reason = f"前の行との境目が {kinetic.TRANS_GAP_SEC} 秒以上空いている"
            elif c["end"] - c["start"] < need:
                reason = f"行の長さが {need:.2f} 秒未満（つなぎ＋読める区間 {kinetic.TRANS_READ_MIN_SEC} 秒に足りない）"
            elif j - 1 < len(items) and items[p["index"] - 1].get("exit") is not None:
                reason = "前の行が exit を名指ししている"
            elif c.get("flash"):
                reason = "着地の白と同じ境目"
            elif c.get("entrance") in kinetic_parts.TRANS_STOP_ENTRANCES:
                reason = "入りが neon・stamp・scatter（つなぎで置き換わらない）"
            elif c.get("entrance") in kinetic_parts.TRANS_STOP_LONG_ENTRANCES:
                reason = "入りが mask・float（つなぎで置き換えると入りの動きが丸ごと無くなる）"
            if reason:
                why[reason] = why.get(reason, 0) + 1
            elif c.get("trans") == name:
                used.append((j, False))
            elif not c.get("trans"):
                rest.append((j, True))
        return used + rest, "、".join(f"{k} {v}行" for k, v in sorted(why.items(), key=lambda kv: -kv[1])[:3])

    def measure_trans(self, name):
        """境目に掛かる群の測り方。戻り値 (状態, 文)。テーマ付き・direction のある曲だけ（trans は direction で名指しした行にだけ掛かる）"""
        import look

        label = f"trans:{name}"
        if not self.themed or (self.rt or {}).get("direction_data") is None:
            return "skip", f"{label}: 測れない（direction の無い曲には掛からない。つなぎは direction で名指しした行だけ）"
        if kinetic_parts.info("trans", name)["status"] != "採用":
            return "skip", f"{label}: 測れない（作っていない：{kinetic_parts.info('trans', name)['note']}）"
        cands, why = self.trans_pick(name)
        if not cands:
            return "skip", f"{label}: 測れない（この曲に、つなぎを掛けられる境目が無い。満たさなかった条件：{why}）"
        stopped = []
        for j, provisional in cands[:12]:
            on = copy.deepcopy(self.plan)
            on[j]["trans"] = name
            off = copy.deepcopy(self.plan)
            off[j].pop("trans", None)
            off[j].pop("trans_sec", None)
            off[j].pop("trans_seed", None)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    ra, rb = self.renderer(on), self.renderer(off)
                    rec = next((r for r in ra._trans_recs if r["j"] == j), None)
                    if rec is None:      # 読める時間の予算で掛けなかった境目（描画器が外した）
                        stopped.append(f"#{self.plan[j]['index']}: 読める時間の予算が足りず掛けなかった")
                        continue
                    vals = [(f"転換の {int(q * 100)}%",) + self.stats(ra, rb, rec["t0"] + rec["sec"] * q) for q in (0.25, 0.5, 0.75)]
            except look.LookError as e:
                stopped.append(f"#{self.plan[j]['index']}: {str(e)[:70]}")
                continue
            except Exception as e:  # noqa: BLE001
                return "error", f"{label}: 描画で例外 {type(e).__name__}: {e}"
            tag = "（仮付け）" if provisional else ""
            if stopped:
                tag += f"（先に試した {len(stopped)} 境目は本番の検査が止めた）"
            c = self.plan[j]
            text = (f"#{c['index']} {label}{tag} 長さ{rec['sec']:.2f}s: "
                    + ", ".join(f"{n} 見える{v:.2f}%／はっきり{cl:.2f}%／maxΔ{m}" for n, v, cl, m in vals))
            return judge(vals), text
        return "skip", f"{label}: 測れない（試した {len(stopped)} 境目すべてで本番の検査が止めた：{stopped[0]}）"


def judge(vals):
    """vals＝[(時刻の名前, 見える%, はっきり%, maxΔ)]。表示（小数 2 桁）と判定を揃える"""
    if max(m for _n, _v, _c, m in vals) == 0:
        return "zero"
    if max(round(v, 2) for _n, v, _c, _m in vals) == 0:
        return "thin"
    return "ok"


def legacy(meter):
    """今までの既定：プランで使っている fall/drift/breathe/wave/jitter/long_shadow を測る。long_shadow は無ければサビの単色背景に仮付け"""
    plan = meter.plan

    def show(label, on, off, ts):
        ra, rb = meter.renderer(on), meter.renderer(off)
        print(f"{label}: " + ", ".join("{} 見える{:.2f}%／はっきり{:.2f}%／maxΔ{}".format(n, *meter.stats(ra, rb, t)) for n, t in ts))

    done = set()
    forced = [c for c in plan if c["level"] == 3 and c["bg"] != "image" and c["end"] - c["start"] >= 0.8]
    if forced and not any(c.get("texture") == "long_shadow" for c in plan):
        c = forced[0]
        on = copy.deepcopy(plan)
        on[plan.index(c)]["texture"] = "long_shadow"
        t = c["start"] + (c["end"] - c["start"]) * 0.5
        show(f"#{c['index']} texture=long_shadow（仮付け）", on, plan, [("止まっている間", t)])
    for c in plan:
        for key in ("exit", "hold", "texture"):
            v = c.get(key)
            if v in LEGACY and (key, v) not in done:
                done.add((key, v))
                off = copy.deepcopy(plan)
                off[plan.index(c)][key] = None
                dur = c["end"] - c["start"]
                if key == "exit":
                    out = max(min(dur * 0.3, 0.55), 0.14)
                    ts = [("退場の直前", c["end"] - out - 0.05), ("退場の半ば", c["end"] - out / 2), ("終わり", c["end"] - 0.02)]
                elif key == "hold":
                    ts = [("入りの直後", c["start"] + 0.1), ("止まっている間", c["start"] + dur * 0.5)]
                else:
                    ts = [("止まっている間", c["start"] + dur * 0.5)]
                show(f"#{c['index']} {key}={v} dur={dur:.2f}s", plan, off, ts)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("hash")
    ap.add_argument("--part", action="append", metavar="群:名前", help="測る部品（複数可）")
    ap.add_argument("--all", action="store_true", help="登録表の全部品を一巡して、0%% と測れないものを一覧で出す")
    ap.add_argument("--group", action="append", metavar="群", help="--all の対象を群に絞る（複数可）")
    ap.add_argument("--cost", action="store_true", help="画に出ているかではなく、1フレームあたりの費用（ms。部品あり・なしの差）を測る")
    ap.add_argument("--look", metavar="テーマ名", help="direction.json が無い曲でテーマだけ使っているときのテーマ名")
    ap.add_argument("--duration", type=float, metavar="秒", help="曲の長さ（direction の曲で省くと最後の行の終わり + 6 秒）")
    args = ap.parse_args()
    for g in args.group or []:
        if g not in kinetic_parts.GROUPS:
            print(f"[ERROR] --group {g}: 群にありません（{', '.join(kinetic_parts.GROUPS)}）")
            return 2
    try:
        meter = Meter(args.image, args.hash, look_name=args.look, duration=args.duration)
    except FileNotFoundError as e:
        print(f"[ERROR] {e}")
        return 2
    print(meter.header())
    if not args.part and not args.all:
        legacy(meter)
        return 0
    targets = []
    if args.all:
        targets = [(g, n) for g in kinetic_parts.GROUPS if not args.group or g in args.group for n in kinetic_parts.names(g)]
    for spec in args.part or []:
        g, _, n = spec.partition(":")
        if g not in kinetic_parts.GROUPS or not kinetic_parts.is_registered(g, n):
            print(f"[ERROR] --part {spec}: 登録表にありません（群 {', '.join(kinetic_parts.GROUPS)}）")
            return 2
        if (g, n) not in targets:
            targets.append((g, n))
    if args.cost:
        rows_ = []
        for g, n in targets:
            state, text, d = meter.cost(g, n)
            print(f"[{state}] {text}")
            if d is not None:
                rows_.append((d, f"{g}:{n}"))
        rows_.sort(reverse=True)
        print(f"\n費用の差（ms/フレーム）：" + "、".join(f"{n} {d:.1f}" for d, n in rows_))
        return 0
    summary = {"ok": [], "zero": [], "thin": [], "skip": [], "error": []}
    for g, n in targets:
        state, text = meter.measure(g, n)
        summary[state].append(f"{g}:{n}")
        print(f"[{state}] {text}")
    print(f"\n合計 {len(targets)} 部品：画に出ている {len(summary['ok'])}／描いていない（maxΔ 0）{len(summary['zero'])}／薄い（差はあるが見えない側が 0%）{len(summary['thin'])}"
          f"／測れない {len(summary['skip'])}／例外 {len(summary['error'])}")
    for k, label in (("zero", "描いていない部品（maxΔ 0）"), ("thin", "薄い部品"), ("skip", "測れない部品"), ("error", "例外の部品")):
        if summary[k]:
            print(f"{label}: {', '.join(summary[k])}")
    return 1 if summary["zero"] or summary["thin"] or summary["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
