"""部品が実際に画に出ているかを数字で確かめる。
同じ時刻を「その部品あり」「なし」で描いて、違うピクセルの割合（%）を出す。0% なら、その部品は描けていない。

使い方（scripts/lyric_video で実行）：
  measure_parts.py <背景画像> <音源ハッシュ>                      既定の部品（fall/drift/breathe/wave/jitter/long_shadow）を、プランで使っている行で測る
  measure_parts.py <背景画像> <音源ハッシュ> --part exit:fall     指定した部品を測る（複数回書ける。群:名前。群は kinetic_parts の群）
  measure_parts.py <背景画像> <音源ハッシュ> --all                登録表の全部品を一巡し、0% の部品と、測れない部品を最後に一覧で出す

プランでその部品を使っている行があればその行で測る。無ければ、使える行に仮付けして測る（「仮付け」と出す）。
行の項目がプランに無い部品（点の層・間奏の効果・つなぎ）と、仮付けに追加の指定が要る部品（karaoke・carry）は「測れない」と出す。
背景カメラ（cam）・背景の模様（bg）は背景画像に掛かるので、<背景画像> には模様のある画像を渡す（なめらかな画像だと差が閾値に届かず 0% に出る）。"""
import argparse
import copy
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import numpy as np

import kinetic
import kinetic_fx
import kinetic_parts
from styles import DEFAULT_STYLE, get_style

LEGACY = ("fall", "drift", "breathe", "wave", "jitter", "long_shadow")

# 群 → (プランの項目, 「なし」の値)。値の入れ方が単純なものだけ。ここに無い群・部品は「測れない」
FIELD = {"enter": ("entrance", "cut"), "hold": ("hold", None), "exit": ("exit", "swap"), "decor": ("decor", None),
         "layout": ("layout", "center"), "cam": ("camera", "still")}
# 仮付けに追加の指定が要る（テーマ・単語時刻・carry の指定など）ので測れない部品
NEEDS_EXTRA = {("enter", "karaoke"), ("hold", "carry"), ("treat", "bouten"), ("treat", "read_ink")}


def load(image, hash_):
    work = HERE / "_work" / hash_
    data = json.load(open(work / "kinetic_plan.json"))
    beats = json.load(open(work / "beats.json"))
    beats = beats["beats"] if isinstance(beats, dict) and "beats" in beats else beats
    return data, beats, get_style(DEFAULT_STYLE)


class Meter:
    def __init__(self, image, hash_):
        self.image = image
        self.data, self.beats, self.style = load(image, hash_)
        self.plan = self.data["plan"]

    def diff_ratio(self, plan_a, plan_b, t):
        bg = self.data.get("backgrounds")
        ra = kinetic.KineticRenderer(self.image, plan_a, self.beats, self.style, backgrounds=bg)
        rb = kinetic.KineticRenderer(self.image, plan_b, self.beats, self.style, backgrounds=bg)
        a = np.asarray(ra.frame_at(t).convert("L"), dtype=np.int16)
        b = np.asarray(rb.frame_at(t).convert("L"), dtype=np.int16)
        return float((np.abs(a - b) > 24).mean() * 100)

    def apply(self, group, name, cut, on):
        """cut に部品を付ける／外す（on=False は「なし」の値）。付けられない部品は None を返す"""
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
            cut["bgfx"] = (name if name == "duotone" else f"pattern:{name}") if on else None
        elif group == "fx" and name == "flash":
            cut["flash"] = bool(on)
        elif group in FIELD:
            key, off = FIELD[group]
            cut[key] = name if on else off
            if group == "enter":
                cut["motion"] = cut[key]
        else:
            return None
        return cut

    def uses(self, group, name, cut):
        c = self.apply(group, name, copy.deepcopy(cut), True)
        if c is None:
            return False
        if group == "treat" and name in ("emphasis", "koma"):
            return bool(cut.get(name))
        if group == "bg":
            return cut.get("bgfx") == (name if name == "duotone" else f"pattern:{name}")
        if group == "fx":
            return bool(cut.get("flash"))
        key = FIELD[group][0] if group in FIELD else "texture"
        return cut.get(key) == name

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
        if group == "exit":
            out = max(min(dur * 0.3, 0.55), 0.14)
            return [("退場の直前", cut["end"] - out - 0.05), ("退場の半ば", cut["end"] - out / 2), ("終わり", cut["end"] - 0.02)]
        if group == "hold":
            return [("入りの直後", cut["start"] + 0.1), ("止まっている間", cut["start"] + dur * 0.5)]
        if group == "enter":
            e = kinetic.ENTRANCE_FRAMES.get(name, 6) / kinetic.FPS
            ts = [("入りの途中", cut["start"] + max(e * 0.5, 0.02)), ("止まっている間", cut["start"] + dur * 0.5)]
            if name == "erase":
                ts.append(("退場の終わり（右から消える）", cut["end"] - 0.03))
            return ts
        return [("止まっている間", cut["start"] + dur * 0.5)]

    def pick_cut(self, group, name):
        """(行, 仮付けか)。プランで使っている最初の行。無ければ使える行に仮付け"""
        for c in self.plan:
            if not c.get("hidden") and self.uses(group, name, c):
                return c, False
        need = 1.5 if group in ("exit", "hold") else 1.0
        cands = [c for c in self.plan if not c.get("hidden") and c["end"] - c["start"] >= need
                 and not c.get("vertical_typeset") and c.get("layout") != "vertical" and c.get("entrance") != "karaoke"]
        if group == "cam" or (group == "bg" and name == "duotone"):
            # 背景カメラ・二色化は背景の画像に掛かる。背景が写真の行で測る（単色の行では見えない）。背景画像は模様のある画像を渡すこと
            cands = [c for c in cands if c["bg"] == "image"] or cands
        elif (group == "treat" and name == "long_shadow") or group == "bg":
            cands = [c for c in cands if c["bg"] != "image" and c.get("decor") is None] or cands
        if group == "decor" and name == "kanji":
            cands = [c for c in cands if any(kinetic_fx._is_kanji(ch) for ch in c["text"])]
            if not cands:
                return None, True
        if not cands:
            cands = [c for c in self.plan if not c.get("hidden")]
        return (cands[0] if cands else None), True

    def measure(self, group, name):
        """戻り値 (状態, 文)。状態：ok / zero（0%） / skip（測れない） / error"""
        label = f"{group}:{name}"
        if (group, name) in NEEDS_EXTRA:
            return "skip", f"{label}: 測れない（仮付けに追加の指定が要る）"
        if group in FIELD and FIELD[group][1] == name:
            return "skip", f"{label}: 測れない（「なし」の値と同じ名前。差は出ない）"
        cut, provisional = self.pick_cut(group, name)
        if cut is None:
            return "skip", f"{label}: 測れない（仮付けできる行が無い。例：漢字を含む行が無い曲）"
        if cut is None or self.apply(group, name, copy.deepcopy(cut), True) is None:
            return "skip", f"{label}: 測れない（行の項目がプランに無い、または対応する行が無い）"
        idx = self.plan.index(cut)
        on = copy.deepcopy(self.plan)
        off = copy.deepcopy(self.plan)
        # カメラと背景の模様はショット単位（build_plan がショットごとに決める）。同じショットの全行に付け外しする
        same_shot = [i for i, c in enumerate(self.plan) if c.get("shot") == cut.get("shot")] if group in ("cam", "bg") else [idx]
        for i in same_shot:
            self.apply(group, name, on[i], True)
            self.apply(group, name, off[i], False)
        vals = []
        try:
            for tname, t in self.times(group, name, cut):
                vals.append((tname, self.diff_ratio(on, off, t)))
        except Exception as e:  # noqa: BLE001 描けない部品を一覧に出すために止めない
            return "error", f"{label}: 描画で例外 {type(e).__name__}: {e}"
        tag = "（仮付け）" if provisional else ""
        text = f"#{cut['index']} {label}{tag} dur={cut['end'] - cut['start']:.2f}s: " + ", ".join(f"{n} {v:.2f}%" for n, v in vals)
        return ("zero" if max(v for _n, v in vals) == 0 else "ok"), text


def legacy(meter):
    """今までの既定：プランで使っている fall/drift/breathe/wave/jitter/long_shadow を測る。long_shadow は無ければサビの単色背景に仮付け"""
    plan = meter.plan
    done = set()
    forced = [c for c in plan if c["level"] == 3 and c["bg"] != "image" and c["end"] - c["start"] >= 0.8]
    if forced and not any(c.get("texture") == "long_shadow" for c in plan):
        c = forced[0]
        on = copy.deepcopy(plan)
        on[plan.index(c)]["texture"] = "long_shadow"
        t = c["start"] + (c["end"] - c["start"]) * 0.5
        print(f"#{c['index']} texture=long_shadow（仮付け）: 止まっている間 {meter.diff_ratio(on, plan, t):.2f}%")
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
                print(f"#{c['index']} {key}={v} dur={dur:.2f}s: " + ", ".join(f"{n} {meter.diff_ratio(plan, off, t):.2f}%" for n, t in ts))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image")
    ap.add_argument("hash")
    ap.add_argument("--part", action="append", metavar="群:名前", help="測る部品（複数可）")
    ap.add_argument("--all", action="store_true", help="登録表の全部品を一巡して、0% と測れないものを一覧で出す")
    args = ap.parse_args()
    meter = Meter(args.image, args.hash)
    if not args.part and not args.all:
        legacy(meter)
        return 0
    targets = []
    if args.all:
        targets = [(g, n) for g in kinetic_parts.GROUPS for n in kinetic_parts.names(g)]
    for spec in args.part or []:
        g, _, n = spec.partition(":")
        if g not in kinetic_parts.GROUPS or not kinetic_parts.is_registered(g, n):
            print(f"[ERROR] --part {spec}: 登録表にありません（群 {', '.join(kinetic_parts.GROUPS)}）")
            return 2
        if (g, n) not in targets:
            targets.append((g, n))
    summary = {"ok": [], "zero": [], "skip": [], "error": []}
    for g, n in targets:
        state, text = meter.measure(g, n)
        summary[state].append(f"{g}:{n}")
        print(f"[{state}] {text}")
    print(f"\n合計 {len(targets)} 部品：画に出ている {len(summary['ok'])}／0%（描けていない）{len(summary['zero'])}／測れない {len(summary['skip'])}／例外 {len(summary['error'])}")
    for k, label in (("zero", "0% の部品"), ("skip", "測れない部品"), ("error", "例外の部品")):
        if summary[k]:
            print(f"{label}: {', '.join(summary[k])}")
    return 1 if summary["zero"] or summary["error"] else 0


if __name__ == "__main__":
    sys.exit(main())
