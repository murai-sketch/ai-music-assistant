#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bake_backdrop.py
backdrops（mode: band）に渡す背景画像を作る道具。単色の地と紙の粒の上に、画面の縁からの光と細い線を焼き込んだ画像（PNG）を作る。
色はテーマの1か所（palettes.<配色>.accent と .bg）から読む。この道具にも画像にも、色コードを直接書かない。
曲名・歌詞・時刻・合否の数は持たない。形（辺・深さ・峰・線の位置）は引数で受ける。

なぜ焼き込むか
  画像の「塗っていない画素」＝本番の背景（テーマの地の色＋紙の粒）と画素まで同じ。mix（arr*(1-m*lv) + img*(m*lv)）は、塗っていない画素では
  割合 lv が何でも元のまま。だから、塗った画素の濃さ（α）は level そのもの（光＝level×峰×形、線＝level）になり、線はベタ（level 1.0）まで出せる。
  光と線は別の項目（別の画像・別の level）に分ける。後の項目が前の項目を上書きしないように、線の項目は band の to_y で掛かる範囲を線の行だけに絞る。

作るもの
  <work>/backgrounds/<名前>.png        焼き込んだ画像（1080×1920）
  <work>/backgrounds/<名前>.bake.json  どの色・どの設計から作ったかの記録（色・設計・画素の md5・道具の版）。曲名・歌詞・仮題・音源名は入れない

使い方（scripts/lyric_video で実行）:
    bake_backdrop.py make  --theme テーマ.json [--palette 配色名] --name 名前 [--work-dir <_work>]
                           [--light 辺:深さ[:峰]]   辺＝top|bottom|left|right、深さ＝縁からの px（縁で峰、深さで 0 へ線形に下がる）、峰＝画像の最大の割合（既定 1.0）
                           [--line x0,y0,x1,y1 ...]   線の矩形（px。x1・y1 は含まない）。何本でも書ける（本数・太さの合否は measure_accent 側で外から判定）
    bake_backdrop.py check --theme テーマ.json [--palette 配色名] --name 名前 [--work-dir <_work>]
                           記録の設計と「いまのテーマ」から画像を作り直し、画素の md5 が置いてある画像と一致するかを調べる（再現確認）。一致しなければ終了コード 1
    bake_backdrop.py gate  --theme テーマ.json [--palette 配色名] --direction direction.json [--work-dir <_work>] [--stamp 印.json]
                           direction の backdrops が使う画像のうち、記録（.bake.json）を持つものを全部 check する。書き出しの前に必ず通す門。
                           1つでも一致しなければ終了コード 1（書き出しに進まない）。通ると印（--stamp）に「どの画像・どのテーマで一致したか」を残す
    bake_backdrop.py --selftest

終了コード 0＝一致／作れた、1＝一致しない（または門に落ちた）、2＝引数・テーマ・記録が不正
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import kinetic_backdrop   # noqa: E402  （画像の置き場の規則と find_image を共有する。同じ考えの実装を2つ持たない）
import kinetic_bg         # noqa: E402  （紙の粒。本番と同じ関数・同じ種）

W, H = kinetic_backdrop.W, kinetic_backdrop.H
SCHEMA = 1
EDGES = ("top", "bottom", "left", "right")


class BakeError(Exception):
    pass


# ---------------------------------------------------------------- 色（テーマが正本）
def _hex(s):
    s = str(s).strip().lstrip("#")
    if len(s) != 6:
        raise BakeError(f"色は #rrggbb で書いてください: {s}")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


def read_theme(theme_path, palette=None):
    """テーマ JSON から、焼き込みに要るものだけを読む。戻り値 dict(accent, bg, paper, palette, digest)。
    地の色が配色ごとに違うと、1枚の画像で本番の地と画素まで揃えられない（焼き込みの前提が崩れる）ので止める"""
    th = json.loads(Path(theme_path).read_text(encoding="utf-8"))
    pals = th.get("palettes") or {}
    if not pals:
        raise BakeError("テーマに palettes がありません")
    name = palette or th.get("default_palette") or next(iter(pals))
    if name not in pals:
        raise BakeError(f"テーマに配色 '{name}' がありません（{', '.join(pals)}）")
    bgs = {_hex(p["bg"]) for p in pals.values()}
    if len(bgs) != 1:
        raise BakeError("テーマの配色の地の色（bg）が配色ごとに違います。焼き込む画像は地の色が1つであることが前提です（本番の地と画素が合いません）")
    p = pals[name]
    out = {"palette": name, "accent": "#%02X%02X%02X" % _hex(p["accent"]), "bg": "#%02X%02X%02X" % _hex(p["bg"]),
           "paper": (th.get("texture") or {}).get("paper", "plain") != "none"}      # kinetic.py の紙の有無の判定（_paper）と同じ条件
    out["digest"] = hashlib.sha1(json.dumps({k: out[k] for k in ("palette", "accent", "bg", "paper")}, sort_keys=True).encode()).hexdigest()[:12]
    return out


# ---------------------------------------------------------------- 画像を作る
def base_image(bg, paper):
    """本番の背景（kinetic.py の _themed_background）と同じ作り：地の色＋紙の粒（int16 で足して uint8 に切る）"""
    arr = np.empty((H, W, 3), dtype=np.int16)
    arr[:, :] = _hex(bg)
    if paper:
        arr += kinetic_bg.paper_texture(False)
    return np.clip(arr, 0, 255).astype(np.uint8)


def light_profile(edge, depth, peak):
    """縁からの光の濃さ g（H×W）。縁で peak、深さ depth で 0 へ線形に下がり、深さより先は 0（深さでクリップ。裾を伸ばさない）"""
    if edge not in EDGES:
        raise BakeError(f"辺は {'|'.join(EDGES)} のどれかで書いてください: {edge}")
    if not depth > 0 or not 0 < peak <= 1:
        raise BakeError("光の深さは正の数、峰は 0 より大きく 1 以下で書いてください")
    n = H if edge in ("top", "bottom") else W
    d = np.arange(n, dtype=np.float64)
    if edge in ("bottom", "right"):
        d = d[::-1]
    g = np.clip(1.0 - d / float(depth), 0.0, 1.0) * float(peak)
    return (g[:, None] * np.ones((1, W))) if edge in ("top", "bottom") else (np.ones((H, 1)) * g[None, :])


def render_image(design, colors):
    """設計（light・lines）と色（read_theme の戻り値）から、画像（uint8 H×W×3）を作る。
    塗っていない画素＝本番の背景そのもの。光＝背景＋形×(差し色−地)。線＝差し色そのもの（ベタ）"""
    bg, acc = np.array(_hex(colors["bg"]), np.float64), np.array(_hex(colors["accent"]), np.float64)
    base = base_image(colors["bg"], colors["paper"])
    img = base.copy()
    if design.get("light"):
        L = design["light"]
        g = light_profile(L["edge"], L["depth"], L.get("peak", 1.0))
        img = np.clip(np.rint(base.astype(np.float64) + g[:, :, None] * (acc - bg)[None, None, :]), 0, 255).astype(np.uint8)
    for x0, y0, x1, y1 in design.get("lines") or []:
        if not (0 <= x0 < x1 <= W and 0 <= y0 < y1 <= H):
            raise BakeError(f"線の矩形が画面（{W}×{H}）の外です: {x0},{y0},{x1},{y1}")
        img[y0:y1, x0:x1] = acc.astype(np.uint8)
    return img


def pixel_md5(arr):
    return hashlib.md5(np.ascontiguousarray(arr, dtype=np.uint8).tobytes()).hexdigest()


def file_md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def code_version():
    return hashlib.sha1(Path(__file__).read_bytes()).hexdigest()[:12]


def direction_hints(design):
    """direction の backdrops に書く band の目安（記録に残す。拘束ではない）。ramp 1 のとき、焼いた行はちょうどマスク 1 になる"""
    hints = {}
    if design.get("light"):
        hints["light"] = {"band": {"from_y": -1, "ramp": 1}}          # 最上行からマスク 1（from_y ≤ −ramp）。光の項目は level が時間の正本
    if design.get("lines"):
        y0 = min(r[1] for r in design["lines"]); y1 = max(r[3] for r in design["lines"])
        hints["lines"] = {"band": {"from_y": y0 - 1, "ramp": 1, "to_y": y1}}   # 線の行だけに掛かる。光の項目を上書きしない
    return hints


# ---------------------------------------------------------------- 記録・再現確認
def paths(work_dir, name):
    d = Path(work_dir) / "backgrounds"
    return d / f"{name}.png", d / f"{name}.bake.json"


def make(theme, palette, name, work_dir, light=None, lines=()):
    colors = read_theme(theme, palette)
    design = {}
    if light:
        design["light"] = light
    if lines:
        design["lines"] = [list(r) for r in lines]
    if not design:
        raise BakeError("光（--light）も線（--line）も指定されていません")
    img = render_image(design, colors)
    png, rec = paths(work_dir, name)
    png.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img).save(png)
    record = {"schema": SCHEMA, "tool": "bake_backdrop", "tool_version": code_version(), "size": [W, H],
              "colors": {k: colors[k] for k in ("palette", "accent", "bg", "paper", "digest")},
              "design": design, "pixel_md5": pixel_md5(img), "file_md5": file_md5(png), "direction_hints": direction_hints(design)}
    rec.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    return record


def check(theme, palette, name, work_dir):
    """記録の設計と、いまのテーマから画像を作り直して、置いてある画像と画素の md5 を比べる。戻り値 (一致か, 理由の一覧, 記録)"""
    png, rec_path = paths(work_dir, name)
    if not rec_path.is_file() or not png.is_file():
        raise BakeError(f"画像か記録がありません: {png.name} / {rec_path.name}")
    rec = json.loads(rec_path.read_text(encoding="utf-8"))
    if rec.get("schema") != SCHEMA:
        raise BakeError(f"記録の版が違います: {rec.get('schema')}")
    colors = read_theme(theme, palette or rec["colors"]["palette"])
    why = []
    for k in ("palette", "accent", "bg", "paper"):
        if colors[k] != rec["colors"][k]:
            why.append(f"テーマの {k} が記録と違う（記録 {rec['colors'][k]} → いま {colors[k]}）＝画像を作り直す")
    on_disk = np.asarray(Image.open(png).convert("RGB"))
    if on_disk.shape != (H, W, 3):
        why.append(f"画像の大きさが {on_disk.shape[1]}×{on_disk.shape[0]} です")
    rebuilt = render_image(rec["design"], colors)
    if on_disk.shape == rebuilt.shape and pixel_md5(on_disk) != pixel_md5(rebuilt):
        n = int((np.abs(on_disk.astype(int) - rebuilt.astype(int)).max(axis=-1) > 0).sum())
        why.append(f"作り直した画像と置いてある画像が一致しない（違う画素 {n}）")
    if pixel_md5(on_disk) != rec["pixel_md5"]:
        why.append("置いてある画像が、記録した md5 と違う（作った後に画像が書き換わっている）")
    return (not why), why, rec


def gate(theme, palette, direction_path, work_dir, stamp=None):
    """direction の backdrops の画像のうち記録を持つものを全部 check する。戻り値 (通ったか, 結果の一覧)"""
    d = json.loads(Path(direction_path).read_text(encoding="utf-8"))
    results, ok = [], True
    for i, it in enumerate(d.get("backdrops") or []):
        p = kinetic_backdrop.find_image(it.get("image", ""), Path(work_dir))
        if p is None:
            results.append({"item": i, "image": it.get("image"), "result": "画像が見つかりません"})
            ok = False
            continue
        name = str(p.relative_to(Path(work_dir) / "backgrounds").with_suffix(""))
        if not (p.parent / f"{p.stem}.bake.json").is_file():
            results.append({"item": i, "image": name, "result": "対象外（焼き込みの記録が無い画像）"})
            continue
        good, why, rec = check(theme, palette, name, work_dir)
        ok &= good
        results.append({"item": i, "image": name, "result": "一致" if good else "不一致", "why": why, "pixel_md5": rec["pixel_md5"], "theme_digest": rec["colors"]["digest"]})
    if not any(r["result"] in ("一致", "不一致") for r in results):
        ok = False
        results.append({"result": "焼き込みの記録を持つ画像が direction の backdrops に1つも無い（門を通す対象が無い）"})
    if stamp:
        Path(stamp).write_text(json.dumps({"gate": "通った" if ok else "落ちた", "tool_version": code_version(), "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    return ok, results


# ---------------------------------------------------------------- 自己点検
def selftest():
    import tempfile
    tmp = Path(tempfile.mkdtemp())
    th = {"palettes": {"a": {"bg": "#16191B", "accent": "#4E8F86", "text": "#C0C3C1"}, "b": {"bg": "#16191B", "accent": "#4E8F86"}}, "default_palette": "a", "texture": {"paper": "plain"}}
    (tmp / "t.json").write_text(json.dumps(th), encoding="utf-8")
    fails = []

    def chk(cond, msg):
        print(("OK  " if cond else "NG  ") + msg)
        if not cond:
            fails.append(msg)

    rec = make(tmp / "t.json", None, "x", tmp, light={"edge": "top", "depth": 150, "peak": 1.0}, lines=[(132, 250, 600, 256)])
    img = np.asarray(Image.open(tmp / "backgrounds" / "x.png").convert("RGB"))
    base = base_image("#16191B", True)
    acc = np.array(_hex("#4E8F86"), np.uint8)
    chk((img[250:256, 132:600] == acc).all(), "線の画素が差し色そのもの（ベタ）")
    chk((img[:250, 132:600].reshape(-1, 3) >= 0).all() and not (img[249, 132:600] == acc).all(), "線の外は差し色ではない")
    outside = np.ones((H, W), bool); outside[:150] = False; outside[250:256, 132:600] = False
    chk((img[outside] == base[outside]).all(), "光の深さの外・線の外の画素は、本番の背景（地＋紙の粒）と画素まで一致")
    chk(((img[0].astype(int) - base[0]) @ (acc.astype(int) - np.array(_hex('#16191B')))).mean() > 0, "最上行（縁）に光がある（最上行が地のまま欠けていない）")
    col = np.abs(img[:150].astype(int) - base[:150].astype(int)).sum(axis=(1, 2))
    chk(col[0] > col[75] > col[140] >= 0, "光は縁から内へ下がる")
    chk(rec["pixel_md5"] == pixel_md5(img) and rec["file_md5"] == file_md5(tmp / "backgrounds" / "x.png"), "記録の md5 が画像と一致")
    chk(check(tmp / "t.json", None, "x", tmp)[0], "check：同じテーマで作り直すと一致")
    rec2 = make(tmp / "t.json", None, "y", tmp, light={"edge": "top", "depth": 150, "peak": 1.0}, lines=[(132, 250, 600, 256)])
    chk(rec2["pixel_md5"] == rec["pixel_md5"], "同じ引数で作り直すと md5 が一致（再現）")
    th2 = json.loads(json.dumps(th)); th2["palettes"]["a"]["accent"] = "#4E8F87"
    (tmp / "t2.json").write_text(json.dumps(th2), encoding="utf-8")
    good, why, _ = check(tmp / "t2.json", None, "x", tmp)
    chk(not good and any("accent" in w for w in why), "（落ちる側）テーマの差し色を 1 だけ変えると check が落ちる")
    th3 = json.loads(json.dumps(th)); th3["texture"] = {"paper": "none"}
    (tmp / "t3.json").write_text(json.dumps(th3), encoding="utf-8")
    chk(not check(tmp / "t3.json", None, "x", tmp)[0], "（落ちる側）テーマの紙の指定を変えると check が落ちる")
    arr = img.copy(); arr[300, 300] = (0, 0, 0)
    Image.fromarray(arr).save(tmp / "backgrounds" / "x.png")
    good, why, _ = check(tmp / "t.json", None, "x", tmp)
    chk(not good and any("書き換わって" in w for w in why), "（落ちる側）画像を1画素書き換えると check が落ちる")
    th4 = json.loads(json.dumps(th)); th4["palettes"]["b"]["bg"] = "#16191C"
    (tmp / "t4.json").write_text(json.dumps(th4), encoding="utf-8")
    try:
        read_theme(tmp / "t4.json")
        chk(False, "（落ちる側）配色ごとに地の色が違うテーマは止まる")
    except BakeError:
        chk(True, "（落ちる側）配色ごとに地の色が違うテーマは止まる")
    d = {"backdrops": [{"image": "y", "mode": "band", "level": [[0, 0.1]], "band": {"from_y": -1, "ramp": 1}}]}
    (tmp / "d.json").write_text(json.dumps(d), encoding="utf-8")
    ok, _ = gate(tmp / "t.json", None, tmp / "d.json", tmp, tmp / "stamp.json")
    chk(ok and json.loads((tmp / "stamp.json").read_text())["gate"] == "通った", "gate：一致する画像だけの direction は通り、印が残る")
    ok, _ = gate(tmp / "t2.json", None, tmp / "d.json", tmp)
    chk(not ok, "（落ちる側）gate：テーマの色が変わると落ちる")
    d2 = {"backdrops": [{"image": "nothing", "mode": "band", "level": [[0, 0.1]], "band": {"from_y": 0, "ramp": 1}}]}
    (tmp / "d2.json").write_text(json.dumps(d2), encoding="utf-8")
    chk(not gate(tmp / "t.json", None, tmp / "d2.json", tmp)[0], "（落ちる側）gate：画像が無い direction は通らない")
    for edge in ("bottom", "left", "right"):
        g = light_profile(edge, 100, 0.5)
        sl = {"bottom": g[-1, 0], "left": g[0, 0], "right": g[0, -1]}[edge]
        chk(abs(sl - 0.5) < 1e-9, f"{edge} の縁が峰")
    print("合格" if not fails else f"不合格 {len(fails)} 件")
    return 0 if not fails else 1


def _parse_light(s):
    parts = s.split(":")
    if len(parts) not in (2, 3):
        raise BakeError("--light は 辺:深さ[:峰] で書いてください")
    return {"edge": parts[0], "depth": float(parts[1]), "peak": float(parts[2]) if len(parts) == 3 else 1.0}


def _parse_line(s):
    v = [int(x) for x in s.split(",")]
    if len(v) != 4:
        raise BakeError("--line は x0,y0,x1,y1 で書いてください")
    return tuple(v)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[1].split("作るもの")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    for nm in ("make", "check", "gate"):
        sp = sub.add_parser(nm)
        sp.add_argument("--theme", required=True)
        sp.add_argument("--palette")
        sp.add_argument("--work-dir", default=str(HERE / "_work"))
        if nm in ("make", "check"):
            sp.add_argument("--name", required=True)
        if nm == "make":
            sp.add_argument("--light")
            sp.add_argument("--line", action="append", default=[])
        if nm == "gate":
            sp.add_argument("--direction", required=True)
            sp.add_argument("--stamp")
    a = ap.parse_args(argv)
    if a.selftest:
        return selftest()
    try:
        if a.cmd == "make":
            rec = make(a.theme, a.palette, a.name, a.work_dir, _parse_light(a.light) if a.light else None, [_parse_line(x) for x in a.line])
            print(f"作りました: {paths(a.work_dir, a.name)[0]}  画素 md5 {rec['pixel_md5']}  色の記録 {rec['colors']['digest']}")
            print("direction の目安:", json.dumps(rec["direction_hints"], ensure_ascii=False))
            return 0
        if a.cmd == "check":
            good, why, rec = check(a.theme, a.palette, a.name, a.work_dir)
            print(("一致" if good else "不一致") + f"  画素 md5 {rec['pixel_md5']}")
            for w in why:
                print("  -", w)
            return 0 if good else 1
        if a.cmd == "gate":
            ok, res = gate(a.theme, a.palette, a.direction, a.work_dir, a.stamp)
            for r in res:
                print(f"  {r.get('image', '-')}: {r['result']}" + (("  " + " / ".join(r["why"])) if r.get("why") else ""))
            print("門：通った" if ok else "門：落ちた（書き出しに進まない）")
            return 0 if ok else 1
        ap.print_help()
        return 2
    except (BakeError, KeyError, ValueError, FileNotFoundError, json.JSONDecodeError) as e:
        print(f"[ERROR] {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
