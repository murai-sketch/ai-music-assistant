#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
demo_parts.py
部品のデモ動画を作る。本番と同じ経路（make_lyric_video.main → prepare_plan → KineticRenderer → render_kinetic）を通す。
デモ専用の描き方は持たない。手で作るのは、曲ノート・タイミング（alignment・単語時刻・ビート）・無音の音声・direction だけ。
歌詞ではない汎用の短い文だけを使う（下の S1〜S6。足さない）。

  python3 demo_parts.py D1            # 縦組みの約物（暗い地・明るい地 × 小書きの仮名を寄せない／寄せる）
  python3 demo_parts.py D2            # 長い行の縦組み（karaoke あり・なし、横組み center）
  python3 demo_parts.py D1o           # 縁（輪郭線）のある縦組みの約物（テーマ無しの direction／テーマの outline × 暗い地・明るい地）
  python3 demo_parts.py D2o           # 縁のある縦組みの長い行（同じ4通り）
  python3 demo_parts.py D3            # 縦の線（流れる版 3本＋位置が切り替わる版 3本。ファイル名は 候補A〜F。暗い地・白地）
  python3 demo_parts.py D4            # 字が絵になる（円盤・渦・同心円・点列。集まりの長さ違いの3本。候補A〜C）
  python3 demo_parts.py D5            # 静と密（粒と形の字数を 20 ↔ 700／400 に）
  python3 demo_parts.py D6            # 白地黒字＋質感（読み字にかすれを掛けた版・掛けない版。候補A・B）
  python3 demo_parts.py D3R           # D3 の候補C（流れ・240px/秒）を流れの向き違いで作り直す（暗い地。混在／全部下向き／全部上向き）
  python3 demo_parts.py D6-P          # 検査器の確認の対照（同じ字数を 0.6 秒で1回だけ増やす。明るい地・純白の2本）
  python3 demo_parts.py D6-N --unsafe-flicker-demo   # 検査器の確認（わざと点滅させた見本。**人に見せない・再生しない**。静止画と数値だけを使う）
  python3 demo_parts.py C1            # carry（行全体を一定の速さで動かす保持）。あり・なし × 横組み3行（流れの線つき）・縦組み2列（T35 C1）
  python3 demo_parts.py C2            # 列を積む（前の列を残して薄くする）。あり・なし（T35 C2）
  python3 demo_parts.py K1            # 送られた行の終わり方（濃さだけ／focus／圧痕／focus→圧痕。T39 回1）。置き場は _work/_demo_T38/T39/回1/。値と記号の対応は回1/_対応表_見せない.md
  python3 demo_parts.py K2            # 転換（薄れが止まる）と長い1行の保持（静止／染み込み／breathe）。T39 回2。置き場は _work/_demo_T38/T39/回2/。値と記号の対応は回2/_対応表_見せない.md
  python3 demo_parts.py K3            # 間奏明けの切れ目（その場で替わる／裏写り）。T39 回3。置き場は _work/_demo_T38/T39/回3/。値と記号の対応は回3/_対応表_見せない.md
  python3 demo_parts.py T1            # 場面のつなぎ（カット間の転換）。段ごと（第1段12・第2段4・第3段6）× 暗い地・白地 × 長さ3通り（候補A〜C）。置き場は _work/_demo_T33/T1/。値と記号の対応は T1/_対応表_見せない.md
  python3 demo_parts.py T1F           # 点滅を直した2本（strip_slam・tiles_fall）の「直す前／直した後」。各2本、記号だけ。置き場は _work/_demo_T33/T1_直し2本/。値と記号の対応は _対応表_見せない.md
  python3 demo_parts.py T1F-M         # 同じ2本の点滅の測定用（境目24か所×前後×暗い地・白地。人に見せない）。置き場は _work/_demo_T33/_test_再生しない/T1F/。境目ごとに --strict-g12 と同じ評価をして表で出す
  python3 demo_parts.py T2            # 構図の原理7つ（板・格子・区画・巨大な字・散らし・道・版面）× 意匠 × 暗い地・白地。原理ごとに1本（意匠を行ごとに順に見せる）と、同じ文・同じ時刻の center を左に並べた等倍版。
                                      # あわせて、格子の意匠×升目送り（つなぎ）と、境目の小さな空き（前の行の面を延ばす）の各1本。置き場は _work/_demo_T33/T2/。値と記号の対応は T2/_対応表_見せない.md
  python3 demo_parts.py T3            # 字の加工の原理5つ（縁・影・塗り・印・変形）× 代表の意匠3つ × 暗い地・白地。原理ごとに1本（意匠を行ごとに順に見せる）と、同じ文・同じ時刻の「掛けない」を左に並べた等倍版。
                                      # あわせて、2つ重ねた版（F）と、明朝に塗りの模様を掛けた版（G。白地だけ）。置き場は _work/_demo_T33/T3/。値と記号の対応は T3/_対応表_見せない.md
  python3 demo_parts.py T5            # 入り・保持・退場の増補（W6）62 件と、計画の例として足した 7 件（N・O）。記号（A〜O）ごとに5件（M は4件・J は3件・N は2件）を行ごとに順に見せる1本と、同じ文・同じ時刻の「掛けない」を左に並べた等倍版。暗い地・白地。
                                      # 置き場は _work/_demo_T33/T5/。値と記号の対応は T5/_対応表_見せない.md。--measure で 62 件が画に出ているかの測定（T5/_測定_見せない.md）だけを行う
  python3 demo_parts.py T6            # 装飾・背景・カメラ・効果の増補 37 件（kinetic_deco）。記号（A〜H）ごとに行ごとに順に見せる1本と、同じ文・同じ時刻の「掛けない」を左に並べた等倍版。暗い地・白地。
                                      # 置き場は _work/_demo_T33/T6/。値と記号の対応は T6/_対応表_見せない.md。--measure で 37 件が画に出ているかの測定（T6/_測定_見せない.md）だけを行う
  python3 demo_parts.py T7            # 動きつき構図 14・立体・紙の変形 20（kinetic_scene）と、つなぎ corner_swing（4つの角）。記号（A〜H）ごとに行ごとに順に見せる1本と、同じ文・同じ時刻の「掛けない」を左に並べた等倍版。暗い地・白地。
                                      # 置き場は _work/_demo_T33/T7/。値と記号の対応は T7/_対応表_見せない.md。--measure で画に出ているかと 1 フレームの費用（ms）の測定（T7/_測定_見せない.md）だけを行う
  python3 demo_parts.py D1 --stills   # 静止画一覧も作る

出力は _work/_demo_T33/<名前>/（Git に入らない）。--out で変える。
D6-N・D6-P（検査器の確認用。人に見せない・再生しない）だけは、既定の出力先が _work/_demo_T33/_test_再生しない/<名前>/（ユーザーに見せるフォルダと分ける）。
作業データ（alignment・単語時刻・ビート・direction の登録）も _work/_demo_T33/_cache/ に置く（実曲のキャッシュ _work/<hash>/ に混ぜない）。
"""

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

from PIL import Image

import kinetic
import kinetic_layout
import kinetic_motion
import kinetic_points
import kinetic_trans
import kinetic_treat
import make_lyric_video
import align
import beats as beats_mod
from align import WORK_DIR, _audio_hash
from styles import DEFAULT_STYLE, get_style

DEMO_DIR = WORK_DIR / "_demo_T33"

# 歌詞ではない汎用の文（単語＝文節の切れ目を | で書く）
S1 = "雨の|あとの|道"
S2 = "窓を|あけて、|風を|入れる。"
S3 = "ちょっと|待ってて"
S4 = "ノートの|最後の|ページ"
S5 = "（ここから|先は、|まだ|白い）"
S6 = "駅までの坂道を|ゆっくり歩いて、|角のパン屋で|立ち止まる"

SHIFT = 0.12   # 小書きの仮名を右上へ寄せる量（字の大きさの割合。仮）

# 行：(文, 開始, 終わり, 歌い終わり)
D1_LINES = [(S2, 0.3, 2.5, 2.1), (S3, 2.6, 4.9, 4.5), (S4, 5.0, 7.4, 7.0), (S5, 7.5, 9.9, 9.5)]
D2_LINES = [(S6, 0.5, 7.5, 7.0)]


def _words(text, start, sung_end):
    """単語（文節）の時刻。字を均等に割る"""
    parts = text.split("|")
    n = sum(len(p) for p in parts)
    done, out = 0, []
    for p in parts:
        t0 = start + (sung_end - start) * done / n
        done += len(p)
        t1 = start + (sung_end - start) * done / n
        out.append({"word": p, "start": round(t0, 3), "end": round(t1, 3)})
    return out


DEMO_CACHE = DEMO_DIR / "_cache"

# テーマ無しの direction の背景（画像）。字は白＋暗い縁（max(字の大きさ/24, 3)px）で描かれる
IMAGE_DARK = ((40, 56, 92), (22, 28, 52))      # 上端・下端の色（縁の暗い色が見える中間の暗さ）
IMAGE_LIGHT = ((236, 228, 206), (214, 200, 170))


def _bg_image(path, colors=None):
    if colors is None:
        if not path.exists():
            Image.new("RGB", (1080, 1920), (20, 20, 24)).save(path)
        return
    (r0, g0, b0), (r1, g1, b1) = colors
    im = Image.new("RGB", (1080, 1920))
    px = im.load()
    for y in range(1920):
        k = y / 1919
        c = (round(r0 + (r1 - r0) * k), round(g0 + (g1 - g0) * k), round(b0 + (b1 - b0) * k))
        for x in range(1080):
            px[x, y] = c
    im.save(path)


def make_case(case, lines, duration, direction, style_name=DEFAULT_STYLE, out_dir=None, stills=False, image=None, root=None, work_name=None):
    """1本のデモを作る。lines は (文, 開始, 終わり, 歌い終わり) の並び。direction は dict（n_lines は自動で入る）。
    root：置き場（既定は _work/_demo_T33＝今までのデモは変わらない）。root を渡すと、作業データ（曲ノート・無音・alignment・direction）は root/_cache/ に置く。work_name：作業データの置き場の名前（既定は case。回をまたいで同じ記号を使うときに分ける）"""
    # D6-N・D6-P（検査器の確認用。人に見せない・再生しない）は、ユーザーに見せるフォルダと分ける
    if root is not None:
        demo_cache = Path(root) / "_cache"
        d = demo_cache / "cases" / (work_name or case)
    else:
        demo_cache = DEMO_CACHE
        d = (DEMO_DIR / "_test_再生しない" if case.startswith(("D6N_", "D6P_")) else DEMO_DIR) / case
    d.mkdir(parents=True, exist_ok=True)
    texts = ["".join(l[0].split("|")) for l in lines]
    note = d / "note.md"
    note.write_text("---\ntitle: \"demo\"\nbpm: 120\ngenre: \"\"\n---\n\n## 歌詞 & 楽曲構成\n\n```\n[Verse]\n" + "\n".join(texts) + "\n```\n",
                    encoding="utf-8")
    audio = d / "silence.mp3"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t", str(duration),
                    "-metadata", f"comment={case}", "-q:a", "9", str(audio)], check=True)
    img = d / "bg.png"
    _bg_image(img, image)
    cache = demo_cache / _audio_hash(audio)
    cache.mkdir(parents=True, exist_ok=True)
    alignment = [{"line": t, "start": s, "end": e, "src": i, "match": 1.0, "section": "Verse"}
                 for i, (t, (_x, s, e, _u)) in enumerate(zip(texts, lines))]
    (cache / "alignment.json").write_text(json.dumps({"lyric_lines": texts, "alignment": alignment}, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    segs = []
    for (x, s, e, u) in lines:
        ws = _words(x, s, u)
        segs.append({"start": s, "end": u, "text": "".join(w["word"] for w in ws), "words": ws})
    (cache / "whisper_words.json").write_text(json.dumps(segs, ensure_ascii=False, indent=1), encoding="utf-8")
    style = get_style(style_name)
    beats = [round(0.5 * k, 3) for k in range(int(duration / 0.5))]
    (cache / "beats.json").write_text(json.dumps({"params": {
        "min_gap_sec": style["beat_min_gap_sec"], "strength_percentile": style["beat_strength_percentile"], "bpm_hint": 120},
        "beats": beats}, ensure_ascii=False, indent=2), encoding="utf-8")
    dirn = dict(direction, n_lines=len(lines))
    dpath = d / "direction.json"
    dpath.write_text(json.dumps(dirn, ensure_ascii=False, indent=1), encoding="utf-8")
    out = Path(out_dir or d)
    out.mkdir(parents=True, exist_ok=True)
    base = ["make_lyric_video.py", "--song", str(note), "--audio", str(audio), "--image", str(img), "--style", style_name,
            "--direction-from", str(dpath), "--replan"]
    # 作業データの置き場を _work/_demo_T33/_cache/ に切り替える（終わったら戻す）
    saved = (align.WORK_DIR, beats_mod.WORK_DIR, make_lyric_video.WORK_DIR)
    align.WORK_DIR = beats_mod.WORK_DIR = make_lyric_video.WORK_DIR = demo_cache
    try:
        sys.argv = base + ["--out", str(out / f"{case}.mp4")]
        make_lyric_video.main()
        if stills:
            sys.argv = base + ["--stills", str(out / f"{case}_stills")]
            make_lyric_video.main()
    finally:
        align.WORK_DIR, beats_mod.WORK_DIR, make_lyric_video.WORK_DIR = saved
    return out / f"{case}.mp4"


def d1(out_dir=None, stills=False):
    """縦組みの約物。暗い地・明るい地 × 小書きの仮名を寄せない／寄せる"""
    made = []
    for look, tag in (("demo-dark", "dark"), ("demo-light", "light")):
        for shift, stag in ((0.0, "noshift"), (SHIFT, "shift")):
            direction = {"look": look, "lines": {"1-4": {"layout": "vertical", "entrance": "cut"}}}
            if shift:
                direction["vertical"] = {"kana_shift": shift}
            made.append(make_case(f"D1_{tag}_{stag}", D1_LINES, 10.0, direction, out_dir=out_dir, stills=stills))
    return made


def d2(out_dir=None, stills=False):
    """長い行の縦組み。karaoke あり・なし、横組み center の同じ行"""
    karaoke = {"unlit_opacity": 0.65, "light_frames": 3, "keyword_unlit": "text", "min_match": 0.5, "min_cover": 0.5}
    made = []
    for tag, line in (("plain", {"layout": "vertical", "entrance": "cut"}),
                      ("karaoke", {"layout": "vertical", "entrance": "karaoke"}),
                      ("yoko_center", {"layout": "center", "entrance": "cut"})):
        direction = {"look": "demo-dark", "lines": {"1": line}}
        if line["entrance"] == "karaoke":
            direction["karaoke"] = karaoke
        made.append(make_case(f"D2_{tag}", D2_LINES, 8.0, direction, out_dir=out_dir, stills=stills))
    return made


def _outline_cases(prefix, lines, duration, line_item, out_dir, stills):
    """縁のある縦組み：テーマ無しの direction（画像の地・白字＋暗い縁）／テーマの accent: outline（差し色の縁 3px）× 暗い地・明るい地"""
    made = []
    for tag, image in (("dark", IMAGE_DARK), ("light", IMAGE_LIGHT)):
        direction = {"lines": {"1-%d" % len(lines): dict(line_item)}}
        made.append(make_case(f"{prefix}_plain_{tag}", lines, duration, direction, out_dir=out_dir, stills=stills, image=image))
    for look, tag in (("demo-dark", "dark"), ("demo-light", "light")):
        direction = {"look": look, "lines": {"1-%d" % len(lines): dict(line_item, accent="outline")}}
        made.append(make_case(f"{prefix}_theme_{tag}", lines, duration, direction, out_dir=out_dir, stills=stills))
    return made


def d1o(out_dir=None, stills=False):
    """縁のある縦組みの約物（D1 と同じ行）"""
    return _outline_cases("D1o", D1_LINES, 10.0, {"layout": "vertical", "entrance": "cut"}, out_dir, stills)


def d2o(out_dir=None, stills=False):
    """縁のある縦組みの長い行（D2 と同じ行）"""
    return _outline_cases("D2o", D2_LINES, 8.0, {"layout": "vertical", "entrance": "cut"}, out_dir, stills)


# --- 点の層のデモ（D3〜D6）。ユーザーに見せるときは候補の記号（A・B・C…）だけを出す。候補と値の対応は MAP_NAME に書く（見せない） ---

MAP_NAME = "_対応表.json"
GROUNDS = (("demo-dark", "暗", "heavy"), ("ink-white", "白", "read_v"))   # (テーマ, 名前, 読み字の役)


def _note_map(entries):
    """候補の記号と値の対応を DEMO_DIR/_対応表.json に足す（デモの出力先には置かない）"""
    path = DEMO_DIR / MAP_NAME
    cur = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    cur.update(entries)
    path.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")


def _lines_dir(n, role, extra=None):
    item = {"role": role, "entrance": "cut"}
    item.update(extra or {})
    return {"1-%d" % n: item}


def d3(out_dir=None, stills=False):
    """縦の線。A〜C＝流れる（速さ違い）、D〜F＝位置が切り替わる（出ている時間違い）。暗い地・白地"""
    lines = [(S1, 2.0, 5.0, 4.6), (S2, 6.5, 9.5, 9.1)]
    flow_track = [{"at": 0, "density": 1}, {"at": 3.0, "density": 1}, {"at": 3.6, "density": 2},
                  {"at": 6.0, "density": 2}, {"at": 6.6, "density": 3}]
    cands = [("A", {"motion": "flow", "speed_px_s": 80, "track": flow_track}),
             ("B", {"motion": "flow", "speed_px_s": 120, "track": flow_track}),
             ("C", {"motion": "flow", "speed_px_s": 240, "track": flow_track}),
             ("D", {"motion": "switch", "on_sec": 0.25, "count": 2}),
             ("E", {"motion": "switch", "on_sec": 0.4, "count": 2}),
             ("F", {"motion": "switch", "on_sec": 0.6, "count": 2})]
    made, mp = [], {}
    for tag, extra in cands:
        mp[f"D3_候補{tag}"] = {k: v for k, v in extra.items() if k != "track"}
        for look, gname, role in GROUNDS:
            pt = dict({"kind": "tate_line", "span": {"start": 0, "end": 10}, "source": "line", "size_px": [20, 28],
                       "opacity": [0.4, 0.7]}, **extra)
            direction = {"look": look, "lines": _lines_dir(2, role), "points": [pt]}
            made.append(make_case(f"D3_候補{tag}_{gname}", lines, 10.0, direction, out_dir=out_dir, stills=stills))
    _note_map(mp)
    return made


def _star(cx, cy, r_out, r_in, n=5):
    """五角形の星の頂点（0〜1 の割合）。点列の outline の例（数字だけ）"""
    pts = []
    for k in range(2 * n):
        r = r_out if k % 2 == 0 else r_in
        a = -math.pi / 2 + math.pi * k / n
        pts.append([round((cx * 1080 + r * math.cos(a)) / 1080, 4), round((cy * 1920 + r * math.sin(a)) / 1920, 4)])
    return pts


SHAPE_DISPERSE = 0.5     # 形の散り（秒）。shape の散りの下限（kinetic_points.DISPERSE_MIN_SEC）に合わせる（T35 R0-11）
SHAPE_GATHER = 0.8       # 形の集まり（秒）。draw_on 0.6 のとき字が現れきる長さが 0.5 秒以上になる値（D4 候補C と同じ。R0-11）


def _shape_items(t0, g, hold, disperse, ink=None):
    """4つの形を順に。集まり g 秒、保つ hold 秒、散り disperse 秒。小さい字（12〜20px）を主体に、大きめの字を少数混ぜる"""
    win = g + hold + disperse
    big = {"ratio": 0.05, "size_px": [28, 36]}
    base = {"kind": "shape", "source": "line", "size_px": [12, 20], "opacity": [0.4, 0.8], "from": "scatter", "orient": "upright",
            "gather": g, "draw_on": 0.6, "disperse": disperse, "flow": 0.1, "wobble_px": 3.0, "big": big}
    shapes = [({"type": "disc", "center": [0.5, 0.46], "r0": 60, "r": 260}, 360),
              ({"type": "spiral", "center": [0.5, 0.46], "r0": 20, "turns": 2.5, "r_max": 400}, 220),
              ({"type": "concentric", "center": [0.5, 0.46], "rings": 3, "r_min": 150, "gap": 90}, 150),
              ({"type": "outline", "points": _star(0.5, 0.46, 380, 150)}, 260)]
    items = []
    for k, (sh, n) in enumerate(shapes):
        it = dict(base, shape=sh, count=n, span={"start": round(t0 + k * win, 3), "end": round(t0 + (k + 1) * win, 3)})
        if ink:
            it["ink"] = dict(ink["disc"] if sh["type"] == "disc" else ink["other"])
        items.append(it)
    return items, win


def d4(out_dir=None, stills=False):
    """字が絵になる。集まりの長さ違いの3本（候補A〜C）。保つ時間は約2.5秒、保つ間にわずかに変形する。暗い地"""
    made, mp = [], {}
    for tag, g in (("A", 0.3), ("B", 0.5), ("C", 0.8)):
        a_in = kinetic_points.shape_appear_sec(g, 0.6)          # 字が現れきる長さ（_shape_items の draw_on は 0.6）
        if g < kinetic_points.GATHER_MIN_SEC - 1e-9:
            print(f"[DEMO] D4_候補{tag}：集まり {g} 秒は下限（{kinetic_points.GATHER_MIN_SEC} 秒）未満なので作りません（T35 R0-6。ユーザーの選び直しは進行管理 Q-6）")
            continue
        if a_in < kinetic_points.EDGE_FADE_SEC - 1e-9:
            print(f"[DEMO] D4_候補{tag}：集まり {g} 秒では字が現れきるまでが {a_in:.2f} 秒（0.5 秒以上が必要）なので作りません"
                  f"（T35 R0-11。draw_on 0.6 のとき集まりは 0.8 秒など。ユーザーの選び直しは進行管理 Q-6）")
            continue
        items, win = _shape_items(0.4, g, 2.5, SHAPE_DISPERSE)
        lines = [(S1, round(0.4 + k * win + g + 0.2, 3), round(0.4 + k * win + g + 2.3, 3), round(0.4 + k * win + g + 2.0, 3))
                 for k in range(4)]
        total = round(0.4 + 4 * win + 0.4, 2)
        mp[f"D4_候補{tag}"] = {"gather_sec": g, "hold_sec": 2.5, "window_sec": round(win, 2)}
        direction = {"look": "demo-dark", "lines": _lines_dir(4, "heavy", {"text_y": 0.74}), "points": items}
        made.append(make_case(f"D4_候補{tag}", lines, total, direction, out_dir=out_dir, stills=stills))
    _note_map(mp)
    return made


def d5(out_dir=None, stills=False):
    """静と密。粒 20字 ↔ 700字（0.6 秒かけて増減）、形 20字 → 400字。読み字（S4・S2・S1）と同居。暗い地"""
    lines = [(S4, 0.5, 3.5, 3.1), (S2, 5.0, 8.0, 7.6), (S1, 9.5, 11.5, 11.1)]
    tsubu = {"kind": "tsubu", "span": {"start": 0, "end": 9.4}, "source": "line", "size_px": [8, 18], "opacity": [0.3, 0.7],
             "track": [{"at": 0, "count": 20}, {"at": 4.0, "count": 20}, {"at": 4.6, "count": 700},
                       {"at": 8.4, "count": 700}, {"at": 9.0, "count": 20}]}
    shape = {"kind": "shape", "span": {"start": 9.0, "end": 12.2}, "source": "line", "size_px": [12, 20], "opacity": [0.4, 0.8],
             "shape": {"type": "disc", "center": [0.5, 0.42], "r0": 40, "r": 250},
             "track": [{"at": 0, "count": 20}, {"at": 0.8, "count": 20}, {"at": 1.4, "count": 400}],
             "gather": SHAPE_GATHER, "draw_on": 0.6, "disperse": SHAPE_DISPERSE, "flow": 0.1, "wobble_px": 3.0,
             "big": {"ratio": 0.05, "size_px": [28, 36]}}
    direction = {"look": "demo-dark", "lines": {"1-2": {"role": "heavy", "entrance": "cut"},
                                                "3": {"role": "heavy", "entrance": "cut", "text_y": 0.74}},
                 "points": [tsubu, shape]}
    return [make_case("D5", lines, 12.4, direction, out_dir=out_dir, stills=stills)]


def d6(out_dir=None, stills=False):
    """白地黒字＋質感。点の字に kasure 0.3、円盤だけ dots（間隔 6px）。候補A＝読み字にかすれ 0.15 を掛けた版、B＝掛けない版。白地"""
    lines = [(S1, 1.0, 3.0, 2.7), (S4, 4.0, 6.4, 6.0), (S2, 8.0, 11.0, 10.6)]
    items, _w = _shape_items(0.0, SHAPE_GATHER, 2.5, SHAPE_DISPERSE, ink={"disc": {"mode": "dots", "pitch": 6}, "other": {"mode": "kasure", "amount": 0.3}})
    items = items[:2]                                # 円盤（dots）・渦（kasure）の2つ
    for it in items:
        it["size_px"] = [14, 20] if it["shape"]["type"] == "disc" else [14, 28]
        it.pop("big", None)
    tsubu = {"kind": "tsubu", "span": {"start": 7.0, "end": 13.0}, "source": "line", "size_px": [8, 18], "opacity": [0.3, 0.7],
             "ink": {"mode": "kasure", "amount": 0.3},
             "track": [{"at": 0, "count": 20}, {"at": 1.0, "count": 20}, {"at": 1.6, "count": 700},
                       {"at": 4.4, "count": 700}, {"at": 5.0, "count": 20}]}
    made, mp = [], {}
    for tag, read_ink in (("A", {"mode": "kasure", "amount": 0.15}), ("B", None)):
        item = {"role": "read_v", "entrance": "cut", "min_px": 96}
        if read_ink:
            item["ink"] = read_ink
        direction = {"look": "ink-white", "lines": {"1-3": item}, "points": items + [tsubu]}
        mp[f"D6_候補{tag}"] = {"read_ink": read_ink}
        made.append(make_case(f"D6_候補{tag}", lines, 13.4, direction, out_dir=out_dir, stills=stills))
    _note_map(mp)
    return made


DEMO_OUT_FIXED = DEMO_DIR / "_修正後_20261006"


def d3r(out_dir=None, stills=False):
    """D3 の候補C（流れ・240px/秒）を、流れの向き違いで作り直す（T35 R0-7）。暗い地。
    混在＝線ごとに乱数（今までの指定）、全部下向き（dir: down）、全部上向き（dir: up）。ユーザーに見せるときは候補の数字を書かない"""
    out_dir = out_dir or DEMO_OUT_FIXED
    lines = [(S1, 2.0, 5.0, 4.6), (S2, 6.5, 9.5, 9.1)]
    flow_track = [{"at": 0, "density": 1}, {"at": 3.0, "density": 1}, {"at": 3.6, "density": 2},
                  {"at": 6.0, "density": 2}, {"at": 6.6, "density": 3}]
    made = []
    for tag, extra in (("", {}), ("_全部下向き", {"dir": "down"}), ("_全部上向き", {"dir": "up"})):
        pt = dict({"kind": "tate_line", "span": {"start": 0, "end": 10}, "source": "line", "size_px": [20, 28], "opacity": [0.4, 0.7],
                   "motion": "flow", "speed_px_s": 240, "track": flow_track}, **extra)
        direction = {"look": "demo-dark", "lines": _lines_dir(2, "heavy"), "points": [pt]}
        made.append(make_case(f"D3R_候補C_暗{tag}", lines, 10.0, direction, out_dir=out_dir, stills=stills))
    return made


def _flicker_cases(kind, out_dir, stills):
    """D6-N（わざと点滅させた見本）／D6-P（同じ字数を 0.6 秒で1回だけ増やす対照）。明るい地（ink-white）と純白（demo-flicker-white）の2本ずつ。
    粒 800字（20px）＋形（円盤）200字（48px）。N は 0.2 秒ごとに全部出す／全部消す"""
    lines = [(S1, 0.5, 2.5, 2.2), (S4, 3.0, 5.4, 5.0)]
    end = 7.0
    span = {"start": 0, "end": end}

    def rise(n):
        """0.6 秒で1回だけ増やす（D6-P）"""
        return [{"at": 0, "density": 0}, {"at": 1.0, "density": 0}, {"at": 1.6, "count": n}]

    def hard(n):
        """一気に切り替える列（同じ時刻に2点）"""
        tr, state = [{"at": 0, "density": 0}], 0
        for k in range(30):
            t = round(1.0 + 0.2 * k, 3)
            new = n if k % 2 == 0 else 0
            tr.append({"at": t, "density": 0} if state == 0 else {"at": t, "count": state})
            tr.append({"at": t, "count": new} if new else {"at": t, "density": 0})
            state = new
        return tr

    made = []
    for look, tag in (("ink-white", "明るい地"), ("demo-flicker-white", "純白")):
        tsubu = {"kind": "tsubu", "span": dict(span), "source": "line", "size_px": [20, 20], "opacity": [0.3, 0.7],
                 "track": hard(800) if kind == "N" else rise(800)}
        shape = {"kind": "shape", "span": dict(span), "source": "line", "size_px": [48, 48], "opacity": [0.4, 0.8],
                 "shape": {"type": "disc", "center": [0.5, 0.42], "r0": 40, "r": 300}, "gather": SHAPE_GATHER, "draw_on": 0.6, "disperse": SHAPE_DISPERSE,
                 "flow": 0.1, "wobble_px": 3.0, "track": hard(200) if kind == "N" else rise(200)}
        item = {"role": "read_v", "entrance": "cut", "min_px": 96}
        direction = {"look": look, "lines": {"1-2": item}, "points": [tsubu, shape]}
        made.append(make_case(f"D6{kind}_{tag}", lines, end + 0.4, direction, out_dir=out_dir, stills=stills))
    return made


def d6n(out_dir=None, stills=False):
    return _flicker_cases("N", out_dir, stills)


def d6p(out_dir=None, stills=False):
    return _flicker_cases("P", out_dir, stills)


# --- 新しい動き2つのデモ（T35 C1・C2）。曲の direction には書かない。ユーザーが見て決める。歌詞ではない汎用の文だけ ---

C1_FLOW = {"kind": "tate_line", "span": {"start": 0, "end": 16}, "source": "line", "size_px": [20, 28], "opacity": [0.4, 0.7],
           "motion": "flow", "speed_px_s": 240, "dir": "down", "track": [{"at": 0, "density": 3}, {"at": 16, "density": 3}]}


def c1(out_dir=None, stills=False):
    """carry。横組み3行（下へ 8px/秒。背後に流れの線）・縦組み2列（右の列は上へ・左の列は下へ 6px/秒）。それぞれ carry なしの対照つき。暗い地。
    行は次の行の開始まで表示（tail を大きく）。ユーザーに見せるときは速さの数字を並べない"""
    made = []
    h_lines = [(S1, 1.0, 5.2, 4.8), (S4, 5.5, 9.7, 9.3), (S2, 10.0, 14.2, 13.8)]
    v_lines = [(S2, 1.0, 9.0, 8.6)]
    for tag, carry in (("あり", {"hold": "carry", "carry": {"px_s": 8, "dir": "down"}}), ("なし", {})):
        item = dict({"layout": "center", "role": "heavy", "entrance": "cut", "tail": 60}, **carry)    # 構図は自動に任せず中央（弧・斜めにしない）
        direction = {"look": "demo-dark", "lines": {"1-3": item}, "points": [dict(C1_FLOW)]}
        made.append(make_case(f"C1_{tag}_横組み", h_lines, 15.0, direction, out_dir=out_dir, stills=stills))
    for tag, carry in (("あり", {"hold": "carry", "carry": {"0": {"px_s": 6, "dir": "up"}, "1": {"px_s": 6, "dir": "down"}}}), ("なし", {})):
        item = dict({"layout": "vertical", "role": "heavy", "entrance": "cut", "tail": 60, "break_after": {"0": 6}}, **carry)
        direction = {"look": "demo-dark", "lines": {"1": item}}
        made.append(make_case(f"C1_{tag}_縦組み", v_lines, 10.0, direction, out_dir=out_dir, stills=stills))
    return made


def c2(out_dir=None, stills=False):
    """列を積む。縦組み4行（6〜10字）を右から積み、5行目（横組み）で全部消す。なし＝同じ4行を1行ずつ（今の縦組み）。暗い地"""
    lines = [(S1, 1.0, 3.8, 3.4), (S3, 4.0, 6.8, 6.4), ("駅までの|坂道を", 7.0, 9.8, 9.4), (S4, 10.0, 12.8, 12.4), (S2, 13.0, 15.6, 15.2)]
    made = []
    for tag, with_stack in (("あり", True), ("なし", False)):
        vert = {"layout": "vertical", "role": "heavy", "entrance": "cut", "tail": 60, "max_px": 100}
        direction = {"look": "demo-dark", "lines": {"1-4": vert, "5": {"role": "heavy", "entrance": "cut"}}}
        if with_stack:
            direction["stack"] = [{"lines": [1, 4], "dim": 0.55, "clear_at_line": 5}]
        made.append(make_case(f"C2_{tag}", lines, 16.0, direction, out_dir=out_dir, stills=stills))
    return made


# --- 場面のつなぎ（カット間の転換）のデモ。汎用の文だけ。境目ごとに違うつなぎを掛ける。長さの候補は3通り（記号だけ見せる。値は _対応表_見せない.md） ---
# 行は切れ目なく並べる（前の行の終わり＝次の行の開始）。1行の長さは、つなぎのあと歌い終わりまでに 1.0 秒以上読める長さ（本番の検査と同じ）にする

T1_ROW_SEC = 2.4
T1_TEXTS = [S1, S2, S3, S4]
T1_LAYOUTS = ["center", "left", "right", "center"]
T1_LENGTHS = {"A": 0.7, "B": 1.0, "C": 1.4}          # 部品ごとの標準の長さに掛ける倍率
T1_LOOKS = {"暗い地": ("demo-dark", "heavy"), "白地": ("ink-white", "quiet")}


def _t1_lines(n_rows):
    """切れ目なく並べた行（文・開始・終わり・歌い終わり）"""
    out = []
    for i in range(n_rows):
        t0 = 0.5 + i * T1_ROW_SEC
        out.append((T1_TEXTS[i % len(T1_TEXTS)], t0, t0 + T1_ROW_SEC, t0 + T1_ROW_SEC - 0.1))
    return out


def _t1_direction(look_name, role, names, factor):
    base = {"role": role, "entrance": "cut", "tail": 60}
    lines = {f"1-{len(names) + 1}": dict(base)}
    for i, nm in enumerate(names):
        lines[str(i + 2)] = {"layout": T1_LAYOUTS[(i + 1) % len(T1_LAYOUTS)], "trans": nm, "trans_sec": round(kinetic_trans.DEFAULT_SEC[nm] * factor, 3)}
    lines["1"] = {"layout": T1_LAYOUTS[0]}
    return {"look": look_name, "lines": lines}


def t1(out_dir=None, stills=False):
    """場面のつなぎ。段（第1段12本・第2段4本・第3段6本）ごとに、1本の動画に境目ごと違うつなぎを順に掛ける。同じ文・同じ時刻・同じ配置で、
    つなぎの長さだけが違う3本（候補A〜C）を暗い地と白地で作る。ユーザーには記号だけを見せる。置き場 _work/_demo_T33/T1/"""
    out_dir = Path(out_dir or (DEMO_DIR / "T1"))
    out_dir.mkdir(parents=True, exist_ok=True)
    stages = {"第1段": kinetic_trans.STAGE1, "第2段": kinetic_trans.STAGE2, "第3段": kinetic_trans.STAGE3}
    made, table = [], []
    for stage, names in stages.items():
        n_rows = len(names) + 1
        lines = _t1_lines(n_rows)
        dur = lines[-1][2] + 1.0
        for look_tag, (look_name, role) in T1_LOOKS.items():
            for sym, factor in T1_LENGTHS.items():
                case = f"T1_{stage}_{look_tag}_{sym}"
                made.append(make_case(case, lines, dur, _t1_direction(look_name, role, list(names), factor), out_dir=out_dir, stills=stills,
                                      root=out_dir, work_name=case))
                table.append(f"| {case} | {', '.join(names)} | ×{factor} |")
    (out_dir / "_対応表_見せない.md").write_text(
        "# T1 の対応表（ユーザーには見せない）\n\n候補の記号と、つなぎの長さの倍率（部品ごとの標準の長さに掛ける。範囲 0.12〜min(0.6, 行の長さ×0.45) に収まる）。"
        "境目は行の順（行2の頭の境目から順に、並べた部品を掛ける）。\n\n| ファイル | 掛けた部品（順） | 長さ |\n|---|---|---|\n" + "\n".join(table) + "\n", encoding="utf-8")
    return made


# --- 点滅を直した2本（strip_slam のシャッター・tiles_fall のマスを小さく）の「直す前／直した後」。同じ文・同じ時刻・同じ配置・同じ長さで、直したところだけが違う ---
# 直す前は、直した値を差し替えて作る（SHUTTER から strip_slam を外す／TILES_FALL_N を (6, 9) に戻す）。描画の経路は本番と同じ

import contextlib

T1F_PARTS = {"slam": "strip_slam", "tiles": "tiles_fall"}


@contextlib.contextmanager
def _t1f_state(fixed):
    """fixed=False は直す前の値（シャッターなし・マス 6〜9）。終わったら戻す"""
    saved = (dict(kinetic_trans.SHUTTER), kinetic_trans.TILES_FALL_N, kinetic.TRANS_FLICKER_CHECK)
    if not fixed:
        kinetic_trans.SHUTTER = {k: v for k, v in kinetic_trans.SHUTTER.items() if k not in T1F_PARTS.values()}
        kinetic_trans.TILES_FALL_N = (6, 9)
        kinetic.TRANS_FLICKER_CHECK = False       # 直す前は、書き出しの前の点滅の検査（つなぎの中の往復）に掛かって書き出せない。比べるために外す（この道具の中だけ）
    try:
        yield
    finally:
        kinetic_trans.SHUTTER, kinetic_trans.TILES_FALL_N, kinetic.TRANS_FLICKER_CHECK = saved


def _t1f_lines(n_rows, demo):
    """デモ（demo=True）は 2 つの文を中央で交互に並べる（字が大きく中央にあって、点滅しやすい組み合わせ。直す前の違いが出る）。測定は T1 と同じ並び"""
    if not demo:
        return _t1_lines(n_rows)
    out = []
    for i in range(n_rows):
        t0 = 0.5 + i * T1_ROW_SEC
        out.append(((S4, S1)[i % 2], t0, t0 + T1_ROW_SEC, t0 + T1_ROW_SEC - 0.1))
    return out


def _t1f_direction(look_name, role, name, n_rows, seeds=None, demo=False):
    base = {"role": role, "entrance": "cut", "tail": 60}
    lines = {f"1-{n_rows}": dict(base)}
    for i in range(1, n_rows):
        lay = "center" if demo else T1_LAYOUTS[i % len(T1_LAYOUTS)]
        lines[str(i + 1)] = {"layout": lay, "trans": name, "trans_sec": kinetic_trans.DEFAULT_SEC[name]}
        if seeds and seeds.get(i + 1):
            lines[str(i + 1)]["trans_seed"] = seeds[i + 1]
    lines["1"] = {"layout": "center" if demo else T1_LAYOUTS[0]}
    return {"look": look_name, "lines": lines}


def _t1f_render(case, part, fixed, n_rows, look_tag, out_dir, root, work_name, seeds=None, check=True, demo=False):
    name = T1F_PARTS[part]
    lines = _t1f_lines(n_rows, demo)
    look_name, role = T1_LOOKS[look_tag]
    with _t1f_state(fixed):
        if not check:
            kinetic.TRANS_FLICKER_CHECK = False
        return make_case(case, lines, lines[-1][2] + 1.0, _t1f_direction(look_name, role, name, n_rows, seeds, demo), out_dir=out_dir,
                         root=root, work_name=work_name)


# 記号 → (部品, 直した後か)。並びは混ぜてある（記号の順で前後が分からないように）
T1F_SYMBOLS = {"直し確認_1_ア": ("slam", True), "直し確認_1_イ": ("slam", False),
               "直し確認_2_ア": ("tiles", False), "直し確認_2_イ": ("tiles", True)}
# 境目ごとの trans_seed（行番号 → 整数）。直す前に点滅の規則（3回/秒以上）に触れ、直した後に通る境目を選んである（見え方の違いが出る境目を見せるため。
# 行の順に 2・3・4 行目の頭の境目）。空なら seed 0
T1F_SEEDS = {"slam": {2: 3, 4: 4}, "tiles": {}}
T1F_ROWS = 5          # デモの行数（境目は 4 つ）
T1FM_ROWS = 25        # 測定用の行数（境目は 24。つなぎのパラメータは境目の番号で変わるので、いろいろな組み合わせを見る）


def t1f(out_dir=None, stills=False):
    out_dir = Path(out_dir or (DEMO_DIR / "T1_直し2本"))
    out_dir.mkdir(parents=True, exist_ok=True)
    made, table = [], []
    for sym, (part, fixed) in T1F_SYMBOLS.items():
        made.append(_t1f_render(sym, part, fixed, T1F_ROWS, "暗い地", out_dir, out_dir, sym, seeds=T1F_SEEDS[part], demo=True))
        table.append(f"| {sym} | {T1F_PARTS[part]} | {'直した後' if fixed else '直す前'} |")
    (out_dir / "_対応表_見せない.md").write_text(
        "# 点滅を直した2本の対応表（ユーザーには見せない）\n\n同じ文・同じ時刻・同じ配置・同じ長さ（部品の標準の長さ）・暗い地・境目 4つ（全部同じ部品。中央に並べた2つの文を交互に）。直したところだけが違う。\n\n"
        "- 境目の向き・本数は trans_seed で選んである（" + str(T1F_SEEDS) + "。行番号→seed。直す前の側で点滅の規則に触れ、直した後の側で通る境目を選んだ）。直す前の側は書き出しの前の点滅の検査（check_trans_flicker）を外して作った（検査に止められるため）。**直す前の動画は点滅の規則に触れる。人に見せるときは注意**\n"
        "- strip_slam：直した後＝シャッター3分割（線形で平均）。直す前＝シャッターなし\n- tiles_fall：直した後＝マス 13〜16（120〜148px）。直す前＝マス 6〜9（213〜320px）\n\n"
        "| ファイル | 部品 | 状態 |\n|---|---|---|\n" + "\n".join(table) + "\n", encoding="utf-8")
    return made


def t1fm(out_dir=None, stills=False):
    """測定用。25行（境目 24）× 2部品 × 前後 × 暗い地・白地 の8本を書き出し、境目ごと（境目の前後 0.4秒を含む）に 360×480 の12窓の1秒あたり最大回数を
    --strict-g12 と同じ評価で出す。境目の番号＝行番号＝つなぎのパラメータ（本数・向き）の種。表は 測定結果.md と 測定結果.json に書く"""
    import measure_flicker
    out_dir = Path(out_dir or (DEMO_DIR / "_test_再生しない" / "T1F"))
    out_dir.mkdir(parents=True, exist_ok=True)
    made, cols, data = [], [], {}
    for part in T1F_PARTS:
        for look_tag in T1_LOOKS:
            for fixed in (False, True):
                tag = f"M_{part}_{look_tag}_{'後' if fixed else '前'}"
                mp4 = out_dir / f"{tag}.mp4"
                if not mp4.exists():
                    _t1f_render(tag, part, fixed, T1FM_ROWS, look_tag, out_dir, out_dir, tag, check=False)
                made.append(mp4)
                sec = kinetic_trans.DEFAULT_SEC[T1F_PARTS[part]]
                per = {}
                for k in range(1, T1FM_ROWS):
                    t0 = 0.5 + k * T1_ROW_SEC
                    s_ = measure_flicker.measure_video(mp4, max(t0 - 0.4, 0), t0 + sec + 0.4, strict_g12=True)["summary"]
                    per[k] = [s_["g12_warn"]["max_events_1s"], s_["g12_warn"]["worst_window"], s_["worst_max_events_1s"]]
                data[tag] = per
                cols.append(tag)
    import json as _json
    (out_dir / "測定結果.json").write_text(_json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    lines = ["| 境目 | " + " | ".join(c[2:] for c in cols) + " |", "|---|" + "---|" * len(cols)]
    for k in range(1, T1FM_ROWS):
        lines.append(f"| {k} | " + " | ".join(str(data[c][k][0]) for c in cols) + " |")
    lines.append("| 最大 | " + " | ".join(str(max(v[0] for v in data[c].values())) for c in cols) + " |")
    text = "\n".join(lines)
    (out_dir / "測定結果.md").write_text("# T1F-M 測定（境目ごと、境目の前後 0.4秒を含む。360×480 の12窓の1秒あたり最大回数）\n\n" + text + "\n", encoding="utf-8")
    print(text)
    return made


# --- 送られた行の終わり方（T39 回1）。汎用の文だけ。見出しは記号だけ。記号と値の対応は _対応表_見せない.md に書く ---

T39_ROOT = WORK_DIR / "_demo_T38" / "T39"
K1_LINES = [(S2, 1.0, 7.5, 7.0), (S4, 7.5, 14.0, 13.5), (S3, 14.0, 20.5, 20.0), (S1, 20.5, 27.0, 26.5)]
K1_BREAK = {"1": {"0": 6}, "2": {"0": 4}, "3": {"0": 4}}      # 行番号 → break_after（縦組みの列の切れ目）
K1_FOCUS = 0.07       # ぼけの半径の最大（字の大きさの割合）。主の4列
K1_AMP = 6            # 跡の明暗の差（/255）。主の4列


def _k1_direction(focus=None, trace=None):
    """送られた行の終わり方を変えるだけの direction。focus／trace が無い＝濃さだけ（T38 の page のまま）。trace があるときはインクを 0 まで薄れさせる"""
    base = {"role": "letter_body", "palette": "body", "layout": "vertical", "entrance": "cut", "tail": 30}
    lines = {"1-4": dict(base)}
    for n, ba in K1_BREAK.items():
        lines[n] = {"break_after": ba}
    group = {"lines": [2, 4], "keep": 1, "dims": [0.3], "fade": {"to": [0.0 if trace else 0.12], "sec": 2.6},
             "shift_sec": 0.35, "out": "fade", "enter": {"delay": 0.1, "sec": 0.2}}
    if focus:
        group["focus"] = {"r_max": focus}
    if trace:
        group["trace"] = {"amp": trace}
    return {"look": "letter", "lines": lines, "vertical": {"top": 300, "height": 1140},
            "safe_area": {"left": 132, "right": 132, "top": 300, "bottom": 1440, "corner": {"y_from": 940, "x_max": 850}},
            "page": {"right": 840, "gap": 86, "groups": [group]}}


# 記号 → (説明, focus, trace)。ユーザーには記号だけを見せる
K1_CASES = {
    "A": ("濃さだけ", None, None),
    "B": ("focus（ぼけ）", K1_FOCUS, None),
    "C": ("圧痕", None, K1_AMP),
    "D": ("focus→圧痕", K1_FOCUS, K1_AMP),
    "E1": ("圧痕 振幅違い", None, 3),
    "E2": ("圧痕 振幅違い", None, 10),
    "E3": ("圧痕 振幅違い（Cと同じ値）", None, 6),
    "F1": ("focus 半径違い", 0.04, None),
    "F2": ("focus 半径違い", 0.10, None),
    "F3": ("focus 半径違い（Bと同じ値）", 0.07, None),
}


def k1(out_dir=None, stills=False):
    """T39 回1：前半の、送られた行の終わり方。同じ文・同じ時刻・同じ配置で、部品の指定だけが違う。置き場 _work/_demo_T38/T39/回1/"""
    out_dir = out_dir or (T39_ROOT / "回1")
    made = []
    for sym, (_what, focus, trace) in K1_CASES.items():
        made.append(make_case(sym, K1_LINES, 28.0, _k1_direction(focus, trace), out_dir=out_dir, stills=stills, root=T39_ROOT))
    return made


# --- 転換と長い1行の保持（T39 回2）。前半の終わり方は focus→圧痕（回1 の D）に決まった前提。汎用の文だけ。記号と値の対応は _対応表_見せない.md ---
# 行1〜3＝前半（回1 の D と同じ薄れ。行2・3 を歌うとき、前の行が focus→圧痕）／行4 を歌うとき、行3 が薄れかけて止まる（転換。実曲の行19→20 に当たる）／
# 行5＝読める濃さで送られる（実曲の行20→21 に当たる）／行6＝長い1行の保持（実曲の行23・28 に当たる。送られた行なし）
K2_LINES = [(S2, 1.0, 7.5, 7.0), (S4, 7.5, 14.0, 13.5), (S3, 14.0, 20.5, 20.0), (S1, 20.5, 28.5, 28.0),
            (S2, 28.5, 35.0, 34.5), (S5, 35.0, 46.5, 46.0)]
K2_STOP_AT = 20.5 + 0.35 + 0.86       # 行3 の薄れが止まる時刻（送り＋1拍）
K2_HOLD_AT = 35.0                      # 保持の行の開始
K2_STOP_FADE = 0.24                    # 止まったときのインクの濃さ
K2_STOP_FOCUS = 0.03                   # 止まったときのぼけ（字の大きさの割合）
K2_SOAK = {"r_max": 8, "opacity": 0.10}      # 染み込みの最終の半径（px）・不透明度
K2_SOAK_STOP_SEC = 6.0                 # 送られた行の染み込みにかける秒（止まった時刻から）
K2_SOAK_HOLD_FROM, K2_SOAK_HOLD_SEC = 0.3, 9.0     # 保持の行：入りの後 0.3 秒から 9 秒かけて
K2_SOAK_WEAK = 0.5                     # 読める濃さで送られた行（行4→5）の染み込みは、不透明度をこの倍率で弱く
K2_BREATHE = {"hold": "breathe", "hold_amp": 0.010, "hold_hz": 0.58}


def _k2_direction(stop_soak=None, hold=None):
    """前半は回1 の D（focus 0.07・圧痕 6）。stop_soak：転換で止まった行に染み込みを付ける指定 {"r_max","opacity"}。
    hold：保持の行（行6）の項目（{"soak": …} か breathe の指定）。None＝静止"""
    base = {"role": "letter_body", "palette": "body", "layout": "vertical", "entrance": "cut", "tail": 30}
    lines = {"1-6": dict(base),
             "2": {"break_after": {"0": 6}}, "3": {"break_after": {"0": 4}}, "4": {"break_after": {"0": 4}},
             "6": {"col_lengths": [8, 5]}}
    if hold:
        lines["6"] = dict(lines["6"], **hold)
    enter = {"delay": 0.1, "sec": 0.2}
    soak = lambda o, sec: {"from": "stop", "sec": sec, "r_max": stop_soak["r_max"], "opacity": round(stop_soak["opacity"] * o, 4)}
    g_d = {"lines": [2, 3], "keep": 1, "dims": [0.3], "fade": {"to": [0.0], "sec": 2.6}, "shift_sec": 0.35, "out": "fade", "enter": enter,
           "focus": {"r_max": K1_FOCUS}, "trace": {"amp": K1_AMP}}
    g_stop = {"lines": [4, 4], "keep": 1, "dims": [0.3], "fade": {"to": [K2_STOP_FADE], "sec": 0.86}, "shift_sec": 0.35, "out": "fade", "enter": enter,
              "focus": {"r_max": K2_STOP_FOCUS}}
    g_read = {"lines": [5, 5], "keep": 1, "dims": [0.8], "shift_sec": 0.35, "out": "slide", "enter": enter, "readable": True}
    if stop_soak:
        g_stop["soak"] = soak(1.0, K2_SOAK_STOP_SEC)
        g_read["soak"] = soak(K2_SOAK_WEAK, K2_SOAK_STOP_SEC)
    return {"look": "letter", "lines": lines, "vertical": {"top": 300, "height": 1140},
            "safe_area": {"left": 132, "right": 132, "top": 300, "bottom": 1440, "corner": {"y_from": 940, "x_max": 850}},
            "page": {"right": 840, "gap": 86, "groups": [g_d, g_stop, g_read]}}


def _k2_soak_hold(r_max, opacity):
    return {"soak": {"from": K2_SOAK_HOLD_FROM, "sec": K2_SOAK_HOLD_SEC, "r_max": r_max, "opacity": opacity}}


# 記号 → (転換の染み込み, 保持の行の項目)。ユーザーには記号だけを見せる
K2_CASES = {
    "A": ("止まるだけ／保持 静止", None, None),
    "B": ("止まって染み込み／保持 染み込み", K2_SOAK, _k2_soak_hold(**K2_SOAK)),
    "C": ("止まるだけ／保持 breathe", None, dict(K2_BREATHE)),
    "D": ("止まって染み込み／保持 breathe（組み合わせ。計画書に無い置き方）", K2_SOAK, dict(K2_BREATHE)),
    "E1": ("染み込み 半径違い", {"r_max": 4, "opacity": 0.10}, _k2_soak_hold(4, 0.10)),
    "E2": ("染み込み 半径違い", {"r_max": 12, "opacity": 0.10}, _k2_soak_hold(12, 0.10)),
    "E3": ("染み込み 不透明度違い", {"r_max": 8, "opacity": 0.06}, _k2_soak_hold(8, 0.06)),
    "E4": ("染み込み（Bと同じ値）", K2_SOAK, _k2_soak_hold(**K2_SOAK)),
    "F1": ("breathe 振幅違い", None, dict(K2_BREATHE, hold_amp=0.015)),
    "F2": ("breathe（Cと同じ値）", None, dict(K2_BREATHE)),
}


def k2(out_dir=None, stills=False):
    """T39 回2：転換（薄れが止まる）と長い1行の保持。同じ文・同じ時刻・同じ配置で、部品の指定だけが違う。置き場 _work/_demo_T38/T39/回2/"""
    out_dir = out_dir or (T39_ROOT / "回2")
    made = []
    for sym, (_what, stop_soak, hold) in K2_CASES.items():
        made.append(make_case(sym, K2_LINES, 48.0, _k2_direction(stop_soak, hold), out_dir=out_dir, stills=stills, root=T39_ROOT, work_name=f"回2_{sym}"))
    return made


# --- 間奏明けの切れ目（T39 回3）。前半の終わり方は focus→圧痕（回1 の D）、転換は止まって染み込み・保持は breathe（回2 の D）に決まった前提。
# 汎用の文だけ。記号と値の対応は _対応表_見せない.md ---
# 紙1＝行1〜3（行3 は長く、歌い終わりの後が間奏＝送られた行なしで残る。実曲の行12 に当たる）／切れ目＝行4 の開始（実曲の行13 の開始 111.22 に当たる）／
# 紙2＝行4〜5／行6 で次の紙（実曲の次の切れ目。裏写りはここへ向けて消える）
K3_LINES = [(S2, 1.0, 7.5, 7.0), (S4, 7.5, 14.0, 13.5), (S5, 14.0, 28.0, 20.0), (S1, 28.0, 34.5, 34.0),
            (S3, 34.5, 41.0, 40.5), (S2, 41.0, 48.0, 47.5)]
K3_CUT_AT = 28.0                        # 切れ目（行4 の開始）
K3_BACK = {"from_group": 0, "at_line": 4, "until_line": 6, "blur": 3.0, "opacity": 0.08}      # 主


def _k3_direction(back=None):
    """切れ目の出方だけを変える direction。back が無い＝その場で替わる（行3 が消え、行4 が現れるだけ）。
    前半は回1 の D（focus・圧痕）、紙2 の行5 が行4 を送るときも同じ。保持の行は静止（実曲の行12 は動かさない）"""
    base = {"role": "letter_body", "palette": "body", "layout": "vertical", "entrance": "cut", "tail": 30}
    lines = {"1-6": dict(base),
             "2": {"break_after": {"0": 6}}, "3": {"col_lengths": [8, 5]}, "4": {"break_after": {"0": 4}}, "5": {"break_after": {"0": 4}}}
    enter = {"delay": 0.1, "sec": 0.2}
    d_group = lambda a, b: {"lines": [a, b], "keep": 1, "dims": [0.3], "fade": {"to": [0.0], "sec": 2.6}, "shift_sec": 0.35, "out": "fade",
                            "enter": enter, "focus": {"r_max": K1_FOCUS}, "trace": {"amp": K1_AMP}}
    page = {"right": 840, "gap": 86, "groups": [d_group(2, 3), d_group(5, 5)]}
    if back is not None:
        page["back"] = [dict(K3_BACK, **back)]
    return {"look": "letter", "lines": lines, "vertical": {"top": 300, "height": 1140},
            "safe_area": {"left": 132, "right": 132, "top": 300, "bottom": 1440, "corner": {"y_from": 940, "x_max": 850}},
            "page": page}


# 記号 → (説明, back の上書き)。ユーザーには記号だけを見せる。強め S1（めくり）は計画書の V9 に無いので作らない
K3_CASES = {
    "A": ("その場で替わる", None),
    "B": ("裏写り 主", {}),
    "C": ("裏写り 弱め（ぼけを大きく・薄く）", {"blur": 4.0, "opacity": 0.06}),
    "D": ("裏写り 強め（ぼけを小さく・濃く）", {"blur": 2.0, "opacity": 0.10}),
}


def k3(out_dir=None, stills=False):
    """T39 回3：間奏明けの切れ目。同じ文・同じ時刻・同じ配置で、部品の指定だけが違う。置き場 _work/_demo_T38/T39/回3/"""
    out_dir = out_dir or (T39_ROOT / "回3")
    made = []
    for sym, (_what, back) in K3_CASES.items():
        made.append(make_case(sym, K3_LINES, 49.0, _k3_direction(back), out_dir=out_dir, stills=stills, root=T39_ROOT, work_name=f"回3_{sym}"))
    return made


# --- 構図の原理（kinetic_layout）のデモ。汎用の文だけ（S1・S2・S6。足さない）。1本の動画に、1つの原理の意匠を行ごとに順に見せる。記号だけを見せ、対応は _対応表_見せない.md ---
# 「使ったときの見え方を見てもらう材料」であって、部品を選別する試験ではない（判定はユーザーが決める）。
# 数字を含む文が無いので、big_char の numeral は先頭の字を大きくする（意匠の定義どおり。描画器が注に出す）

T2_ROW_SEC = 2.4
T2_TEXTS = [("S1", S1), ("S2", S2), ("S6", S6)]
T2_SYMS = dict(zip(kinetic_layout.PRINCIPLES, "ABCDEFG"))


def _t2_try(case, principle, design, text_names, look_name, role, out_dir):
    """1つの意匠を、文を順に替えて試し、描ける最初の文で作る（長い文が縦の枠に収まらないなど、止まった理由は表に残す）。戻り値 (mp4, 文の名前, 止まった理由の一覧)"""
    stops = []
    for nm, txt in T2_TEXTS:
        if text_names and nm not in text_names:
            continue
        lines = [(txt, 0.5, 0.5 + T2_ROW_SEC, 0.5 + T2_ROW_SEC - 0.1)]
        item = {"role": role, "entrance": "cut", "tail": 60, "layout": principle, principle: design}
        try:
            p = make_case(case, lines, lines[0][2] + 1.0, {"look": look_name, "lines": {"1": item}}, out_dir=out_dir, root=out_dir, work_name=case)
            return p, nm, stops
        except SystemExit:
            stops.append(nm)
    return None, None, stops


def _t2_series(sym, principle, look_tag, out_dir, table):
    """原理 principle の意匠を、1行ずつ順に見せる1本（と、同じ文・同じ時刻の center を並べた版）。文は意匠ごとに、描ける最初のものを選んで固定する"""
    look_name, role = T1_LOOKS[look_tag]
    designs = kinetic_layout.design_names(principle)
    picked = []
    for i, dn in enumerate(designs):
        order = [T2_TEXTS[(i + k) % len(T2_TEXTS)][0] for k in range(len(T2_TEXTS))]
        probe = f"T2probe_{principle}_{dn}_{look_tag}"
        chosen, stops = None, []
        for nm in order:
            p, got, st = _t2_try(probe, principle, dn, [nm], look_name, role, out_dir / "_probe")
            if p is not None:
                chosen = nm
                break
            stops += st
        picked.append((dn, chosen, stops))
    usable = [(dn, nm) for dn, nm, _s in picked if nm]
    for dn, nm, st in picked:
        if not nm:
            table.append(f"| {sym}（{look_tag}）の意匠 {dn} | 作れなかった（S1・S2・S6 のどれも止まった） | |")
    if not usable:
        return []
    txt = dict(T2_TEXTS)
    lines = []
    for i, (dn, nm) in enumerate(usable):
        t0 = 0.5 + i * T2_ROW_SEC
        lines.append((txt[nm], t0, t0 + T2_ROW_SEC, t0 + T2_ROW_SEC - 0.1))
    base = {"role": role, "entrance": "cut", "tail": 60}
    dir_new = {"look": look_name, "lines": {str(i + 1): dict(base, layout=principle, **{principle: dn}) for i, (dn, _n) in enumerate(usable)}}
    dir_old = {"look": look_name, "lines": {f"1-{len(usable)}": dict(base, layout="center")}}
    dur = lines[-1][2] + 1.0
    case = f"T2_{sym}_{look_tag}"
    new = make_case(case, lines, dur, dir_new, out_dir=out_dir, root=out_dir, work_name=case)
    old = make_case(case + "_center", lines, dur, dir_old, out_dir=out_dir / "_center", root=out_dir, work_name=case + "_center")
    side = out_dir / f"T2_{sym}_{look_tag}_並べ.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(old), "-i", str(new), "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]",
                    "-map", "[v]", "-map", "1:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", str(side)], check=True)
    for i, (dn, nm) in enumerate(usable):
        table.append(f"| {case} | 行{i + 1}（{0.5 + i * T2_ROW_SEC:.1f}秒〜） | {principle}/{dn} | {nm} |")
    return [new, side]


def _t2_cell_feed(look_tag, out_dir, table):
    """格子の意匠を、升目送り（つなぎ）で次の行へ送る1本。行は切れ目なく並べる。格子と升目送りが組で効くかを見るためのもの"""
    look_name, role = T1_LOOKS[look_tag]
    designs = ["genkou", "mass", "genkou_tate", "keisen"]
    texts = [S2, S1, S4, S2]
    lines = []
    for i, tx in enumerate(texts):
        t0 = 0.5 + i * T1_ROW_SEC
        lines.append((tx, t0, t0 + T1_ROW_SEC, t0 + T1_ROW_SEC - 0.1))
    base = {"role": role, "entrance": "cut", "tail": 60}
    d = {"look": look_name, "lines": {}}
    for i, dn in enumerate(designs):
        it = dict(base, layout="cell", cell=dn)
        if i > 0:
            it["trans"] = "cell_feed"
        d["lines"][str(i + 1)] = it
    case = f"T2_H_{look_tag}"
    p = make_case(case, lines, lines[-1][2] + 1.0, d, out_dir=out_dir, root=out_dir, work_name=case)
    table.append(f"| {case} | 行1〜4 | cell/{'・'.join(designs)}（行2〜4の頭の境目に cell_feed） | S2・S1・S4・S2 |")
    return [p]


def _t2_gap(look_tag, out_dir, table):
    """境目に小さな空き（0.03 秒）のある2行。前の行の面を空きのあいだ延ばす（面だけが消えて戻らない）"""
    look_name, role = T1_LOOKS[look_tag]
    lines = [(S1, 0.5, 2.9, 2.8), (S4, 2.93, 5.33, 5.23), (S2, 5.36, 7.76, 7.66)]
    base = {"role": role, "entrance": "cut", "tail": 60}
    d = {"look": look_name, "lines": {"1": dict(base, layout="plate", plate="fuda"), "2": dict(base, layout="plate", plate="nifuda"),
                                      "3": dict(base, layout="cell", cell="genkou")}}
    case = f"T2_I_{look_tag}"
    p = make_case(case, lines, 8.76, d, out_dir=out_dir, root=out_dir, work_name=case)
    table.append(f"| {case} | 行1→2→3 の境目（空き 0.03 秒） | plate/fuda → plate/nifuda → cell/genkou | S1・S4・S2 |")
    return [p]


def t2(out_dir=None, stills=False):
    """構図の原理7つのデモ。原理ごとに記号（A〜G）、格子×升目送りは H、境目の空きは I。暗い地・白地。置き場 _work/_demo_T33/T2/"""
    out_dir = Path(out_dir or (DEMO_DIR / "T2"))
    out_dir.mkdir(parents=True, exist_ok=True)
    made, table = [], []
    for look_tag in T1_LOOKS:
        for principle, sym in T2_SYMS.items():
            made += _t2_series(sym, principle, look_tag, out_dir, table)
        made += _t2_cell_feed(look_tag, out_dir, table)
        made += _t2_gap(look_tag, out_dir, table)
    (out_dir / "_対応表_見せない.md").write_text(
        "# T2 の対応表（ユーザーには見せない）\n\n構図の原理ごとに記号（A〜G）。1本の動画に、意匠を行ごとに順に見せる。"
        "「_並べ」は、左が同じ文・同じ時刻の center、右が新しい構図（等倍。2160×1920）。H は格子の意匠×升目送り、I は境目の空き（0.03 秒）。\n\n"
        "原理の記号：" + "、".join(f"{v}＝{k}" for k, v in T2_SYMS.items()) + "\n\n"
        "文は S1・S2・S6 のうち、その意匠で描ける最初のもの（長い文は縦の枠に収まらないなどで止まることがある）。数字を含む文は無いので、big_char/numeral は先頭の字を大きくする。\n\n"
        "| ファイル | 行 | 意匠 | 文 |\n|---|---|---|---|\n" + "\n".join(table) + "\n", encoding="utf-8")
    return made


# --- 字の加工（kinetic_treat）のデモ。汎用の文だけ（S1・S2・S6。足さない）。1本の動画に、1つの原理の代表の意匠3つを行ごとに順に見せる。記号だけを見せ、対応は _対応表_見せない.md ---
# 「使ったときの見え方を見てもらう材料」であって、部品を選別する試験ではない（判定はユーザーが決める）。同じ文・同じ書体・同じ時刻で「掛けない」を左に並べた等倍版（差が見えない加工は、ここで落ちる）。
# 白地は ink-white の配色（demo-white＝ink-white と同じ配色・demo-dark と同じ書体の役。ink-white には角ゴ W9 の役が無く、袋文字・縞などが成り立つ線幅 12px 以上の書体が要るため）。
# G だけは明朝（ink-white の quiet）に塗りの模様を掛けて、なぜ「線幅 12px 以上」の条件を付けたかを見てもらう

T3_ROW_SEC = 2.4
T3_LOOKS = {"暗い地": ("demo-dark", "heavy"), "白地": ("demo-white", "heavy")}
T3_SERIES = {"A": ("edge", ["edge/double", "edge/offset", "edge/hollow"]),
             "B": ("shadow", ["shadow/long", "shadow/extrude", "shadow/soft"]),
             "C": ("fill", ["fill/stripes", "fill/grad_sweep", "fill/split"]),
             "D": ("mark", ["mark/marker", "mark/reverse", "mark/box"]),
             "E": ("warp", ["warp/wide", "warp/size_wave", "warp/drop_cap"]),
             "F": ("2つ重ね", [["edge/double", "mark/underline"], ["fill/grad_sweep", "shadow/hard"], ["warp/tall", "edge/offset"]])}
T3_G = ("G", "明朝に塗りの模様", ["fill/stripes", "fill/dots", "fill/hatch"])


def _t3_probe(case, treats, text_names, look_name, role, out_dir):
    """意匠を、文を順に替えて試し、描ける最初の文を返す（書き出さずに、登録の検査と描画器の組み立てまで通す）。戻り値 (文の名前 か None, 止まった理由の一覧)"""
    stops = []
    for nm, txt in T2_TEXTS:
        if text_names and nm not in text_names:
            continue
        lines = [(txt, 0.5, 0.5 + T3_ROW_SEC, 0.5 + T3_ROW_SEC - 0.1)]
        item = {"role": role, "entrance": "cut", "tail": 60, "layout": "center", "treat": list(treats)}
        saved = kinetic.render_kinetic
        kinetic.render_kinetic = lambda *a, **k: Path("/dev/null")       # 検査と組み立てだけ。書き出さない
        try:
            make_case(case, lines, lines[0][2] + 1.0, {"look": look_name, "lines": {"1": item}}, out_dir=out_dir, root=out_dir, work_name=case)
            return nm, stops
        except SystemExit:
            stops.append(nm)
        finally:
            kinetic.render_kinetic = saved
    return None, stops


def _t3_series(sym, label, designs, look_tag, look_name, role, out_dir, table, order_shift=0):
    """記号 sym の1本（と、同じ文・同じ時刻の「掛けない」を並べた版）。designs の各要素は意匠名か、重ねる意匠名の配列。文は意匠ごとに描ける最初のものを固定する"""
    picked = []
    for i, dsg in enumerate(designs):
        treats = [dsg] if isinstance(dsg, str) else list(dsg)
        order = [T2_TEXTS[(i + k + order_shift) % len(T2_TEXTS)][0] for k in range(len(T2_TEXTS))]
        chosen, stops = None, []
        for nm in order:
            got, st = _t3_probe(f"T3probe_{sym}{i}_{look_tag}", treats, [nm], look_name, role, out_dir / "_probe")
            if got:
                chosen = got
                break
            stops += st
        picked.append((treats, chosen, stops))
    usable = [(t, nm) for t, nm, _s in picked if nm]
    for t, nm, st in picked:
        if not nm:
            table.append(f"| T3_{sym}_{look_tag} | 作れなかった（{' + '.join(t)}。S1・S2・S6 のどれも止まった） | | |")
    if not usable:
        return []
    txt = dict(T2_TEXTS)
    lines = []
    for i, (_t, nm) in enumerate(usable):
        t0 = 0.5 + i * T3_ROW_SEC
        lines.append((txt[nm], t0, t0 + T3_ROW_SEC, t0 + T3_ROW_SEC - 0.1))
    base = {"role": role, "entrance": "cut", "tail": 60, "layout": "center"}
    dir_new = {"look": look_name, "lines": {str(i + 1): dict(base, treat=list(t)) for i, (t, _n) in enumerate(usable)}}
    dir_old = {"look": look_name, "lines": {f"1-{len(usable)}": dict(base)}}
    dur = lines[-1][2] + 1.0
    case = f"T3_{sym}_{look_tag}"
    new = make_case(case, lines, dur, dir_new, out_dir=out_dir, root=out_dir, work_name=case)
    old = make_case(case + "_なし", lines, dur, dir_old, out_dir=out_dir / "_なし", root=out_dir, work_name=case + "_なし")
    side = out_dir / f"T3_{sym}_{look_tag}_並べ.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(old), "-i", str(new), "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]",
                    "-map", "[v]", "-map", "1:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", str(side)], check=True)
    for i, (t, nm) in enumerate(usable):
        table.append(f"| {case} | 行{i + 1}（{0.5 + i * T3_ROW_SEC:.1f}秒〜） | {' + '.join(t)} | {nm} |")
    return [new, side]


def t3(out_dir=None, stills=False):
    """字の加工の原理5つのデモ。原理ごとに記号（A〜E）、2つ重ねは F、明朝に塗りの模様は G（白地だけ）。暗い地・白地。置き場 _work/_demo_T33/T3/"""
    out_dir = Path(out_dir or (DEMO_DIR / "T3"))
    out_dir.mkdir(parents=True, exist_ok=True)
    made, table = [], []
    for look_tag, (look_name, role) in T3_LOOKS.items():
        for sym, (_pr, designs) in T3_SERIES.items():
            made += _t3_series(sym, _pr, designs, look_tag, look_name, role, out_dir, table)
    sym, label, designs = T3_G
    made += _t3_series(sym, label, designs, "白地", "ink-white", "quiet", out_dir, table)
    (out_dir / "_対応表_見せない.md").write_text(
        "# T3 の対応表（ユーザーには見せない）\n\n字の加工の原理ごとに記号（A〜E）。1本の動画に、代表の意匠3つを行ごとに順に見せる。"
        "「_並べ」は、左が同じ文・同じ時刻の「掛けない」（center）、右が加工あり（等倍。2160×1920）。F は2つ重ねた3行、G は明朝（白地・ink-white の quiet）に塗りの模様を掛けた3行（白地だけ）。\n\n"
        "原理の記号：" + "、".join(f"{k}＝{v[0]}" for k, v in T3_SERIES.items()) + f"、{T3_G[0]}＝{T3_G[1]}\n\n"
        "地：暗い地＝demo-dark の heavy（角ゴ W9）、白地＝demo-white の heavy（配色は ink-white と同じ・書体の役は demo-dark と同じ。ink-white には角ゴ W9 の役が無い）。G だけ ink-white の quiet（明朝）。\n\n"
        "文は S1・S2・S6 のうち、その意匠で描ける最初のもの（止まった文があれば表に残す）。\n\n"
        "| ファイル | 行 | 意匠 | 文 |\n|---|---|---|---|\n" + "\n".join(table) + "\n", encoding="utf-8")
    return made


# --- 入り・保持・退場の増補（kinetic_motion。W6）のデモ。T1〜T3 と同じ作り：記号だけを見せ、対応は _対応表_見せない.md。
# 1本の動画に、5件（最後だけ4件）を行ごとに順に見せる。同じ文・同じ書体・同じ時刻で「掛けない」を左に並べた等倍版（差が見えない動きは、ここで落ちる）。
# 入りの行：2.4 秒。退場の行：3.0 秒（歌い終わりは終わりの 1.35 秒前）。保持の行：3.4 秒（まれにしか出ない保持も拾うため長め）。
# 「使ったときの見え方を見てもらう材料」であって、部品を選別する試験ではない

T5_SERIES = {
    "A": ("enter", ["word_slam", "type_to_slam", "word_spin", "dive_in", "hinge_drop"]),
    "B": ("enter", ["stretch_out", "replace_in", "loop_in", "brake_in", "push_in"]),
    "C": ("enter", ["key_first", "zoom_one", "under_lift", "line_wipe", "dot_grow"]),
    "D": ("enter", ["ruby_drop", "bracket_open", "retype", "uneasy", "blink_creep"]),
    "E": ("enter", ["jump_scare", "mirror_snap", "v_hold", "manifest", "claw_reveal"]),
    "F": ("exit", ["word_kick", "push_out", "dive_glyph", "launch", "word_blink"]),
    "G": ("exit", ["close_gap", "jump_cut_out", "stack_away", "strike", "to_dot"]),
    "H": ("exit", ["line_feed", "bracket_close", "to_index", "key_last", "under_sink"]),
    "I": ("exit", ["fold_vert", "pulled_down", "look_back", "turn_away", "shiver"]),
    "J": ("exit", ["swallow", "flicker_die", "drain"]),
    "K": ("hold", ["word_pulse", "counter_rock", "word_ride", "tick_shift", "beat_lean"]),
    "L": ("hold", ["gap_breath", "key_pulse", "read_cursor", "outline_blink", "track_step"]),
    "M": ("hold", ["twitch", "stare", "lag_one", "flicker_light"]),
    # 計画の例として足した 7 件（入り 2・退場 5）。62 件の外
    "N": ("enter", ["assemble", "stroke_order"]),
    "O": ("exit", ["collapse", "vacuum_out", "melt", "peel_off", "tear_out"]),
}
T5_ROW = {"enter": 2.4, "exit": 3.0, "hold": 3.4}
T5_TEXTS = [S1, S4, S2]
T5_FIELD = {"enter": "entrance", "hold": "hold", "exit": "exit"}


def _t5_rows(phase, names):
    """行（文・開始・終わり・歌い終わり）と direction の行の項目（動きあり／なし）"""
    sec = T5_ROW[phase]
    lines, with_, without = [], {}, {}
    for i, nm in enumerate(names):
        t0 = 0.5 + i * sec
        sung = t0 + sec - (1.35 if phase == "exit" else 0.1)
        lines.append((T5_TEXTS[i % len(T5_TEXTS)], t0, t0 + sec, sung))
    return lines


def _t5_items(phase, names, look_role, with_motion):
    base = {"role": look_role, "entrance": "cut", "tail": 60, "layout": "center"}
    d = {}
    for i, nm in enumerate(names):
        it = dict(base)
        if with_motion:
            it[T5_FIELD[phase]] = nm
        d[str(i + 1)] = it
    return d


def _t5_series(sym, phase, names, look_tag, look_name, role, out_dir, table):
    lines = _t5_rows(phase, names)
    dur = lines[-1][2] + 1.0
    case = f"T5_{sym}_{look_tag}"
    new = make_case(case, lines, dur, {"look": look_name, "lines": _t5_items(phase, names, role, True)}, out_dir=out_dir, root=out_dir, work_name=case)
    old = make_case(case + "_なし", lines, dur, {"look": look_name, "lines": _t5_items(phase, names, role, False)}, out_dir=out_dir / "_なし", root=out_dir, work_name=case + "_なし")
    side = out_dir / f"T5_{sym}_{look_tag}_並べ.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(old), "-i", str(new), "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]",
                    "-map", "[v]", "-map", "1:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", str(side)], check=True)
    for i, nm in enumerate(names):
        t0 = lines[i][1]
        d = kinetic_motion.load_design(phase, nm)
        table.append((case, i, f"| {case} | 行{i + 1}（{t0:.1f}秒〜） | {phase}/{d['principle']}/{nm}（{d['label']}） | {'S1' if T5_TEXTS[i % 3] == S1 else 'S4' if T5_TEXTS[i % 3] == S4 else 'S2'} |"))
    return [new, side]


def t5(out_dir=None, stills=False, series=None):
    """入り・保持・退場の増補（W6）の62件のデモ。記号 A〜M。暗い地・白地。置き場 _work/_demo_T33/T5/"""
    out_dir = Path(out_dir or (DEMO_DIR / "T5"))
    out_dir.mkdir(parents=True, exist_ok=True)
    made, table = [], []
    for look_tag, (look_name, role) in T3_LOOKS.items():
        for sym, (phase, names) in T5_SERIES.items():
            if series and sym not in series:
                continue
            made += _t5_series(sym, phase, names, look_tag, look_name, role, out_dir, table)
    # 記号を絞って作ったとき（--series）も、前に作った記号の行を残す：行を {(ファイル名, 行番号): 文} で持ち越す
    rows_path = out_dir / "_対応表_行.json"
    keep = json.loads(rows_path.read_text(encoding="utf-8")) if rows_path.exists() else {}
    for case, i, line in table:
        keep[f"{case}|{i}"] = line
    rows_path.write_text(json.dumps(keep, ensure_ascii=False, indent=0), encoding="utf-8")
    table = [keep[k] for k in sorted(keep, key=lambda k: (k.split("|")[0].split("_")[2], k.split("|")[0].split("_")[1], int(k.split("|")[1])))]
    (out_dir / "_対応表_見せない.md").write_text(
        "# T5 の対応表（ユーザーには見せない）\n\n入り・保持・退場の増補（W6）62 件と、計画の例として足した 7 件（N・O）。記号（A〜O）ごとに5件（M は4件・J は3件・N は2件）を、行ごとに順に見せる。"
        "「_並べ」は、左が同じ文・同じ時刻の「掛けない」（入り・保持・退場の動きなし）、右が動きあり（等倍。2160×1920）。\n\n"
        "記号：" + "、".join(f"{k}＝{v[0]}" for k, v in T5_SERIES.items()) + "\n\n"
        "地：暗い地＝demo-dark の heavy（角ゴ W9）、白地＝demo-white の heavy。文は S1・S4・S2 を順に使う（汎用の文だけ）。"
        "行の長さ：入り 2.4 秒・退場 3.0 秒（歌い終わりは終わりの 1.35 秒前）・保持 3.4 秒。\n\n"
        "| ファイル | 行 | 動き | 文 |\n|---|---|---|---|\n" + "\n".join(table) + "\n", encoding="utf-8")
    return made


def t5_measure(out_dir=None, series=None):
    """62 件が画に出ているかの測定（人に見せない）。動きあり・なしを、行の全フレーム（30fps）で比べ、見える画素（RGB の差の最大値 2 以上）の割合の最大と、見えたフレームの数を出す。
    暗い地・白地。保持は T5 の行（3.4 秒）、入りは入りの長さ＋止まっている間、退場は退場の窓。結果は T5/_測定_見せない.md"""
    import numpy as np

    out_dir = Path(out_dir or (DEMO_DIR / "T5"))
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    saved = kinetic.render_kinetic
    try:
        for look_tag, (look_name, role) in T3_LOOKS.items():
            for sym, (phase, names) in T5_SERIES.items():
                if series and sym not in series:
                    continue
                lines = _t5_rows(phase, names)
                dur = lines[-1][2] + 1.0
                rens = {}
                for with_ in (True, False):
                    case = f"T5m_{sym}_{look_tag}_{'a' if with_ else 'n'}"
                    cap = {}

                    def fake(image_path, audio_path, plan, beats, style, output_path, progress=None, t_start=None, t_end=None, backgrounds=None, look=None, cap=cap):
                        cap.update(image_path=image_path, plan=plan, beats=beats, style=style, backgrounds=backgrounds, look=look)
                        return Path("/dev/null")

                    kinetic.render_kinetic = fake
                    make_case(case, lines, dur, {"look": look_name, "lines": _t5_items(phase, names, role, with_)}, out_dir=out_dir / "_測定の作業", root=out_dir / "_測定の作業", work_name=case)
                    rens[with_] = kinetic.KineticRenderer(cap["image_path"], cap["plan"], cap["beats"], cap["style"], duration=dur, backgrounds=cap["backgrounds"], look=cap["look"])
                for i, nm in enumerate(names):
                    t0, t1 = lines[i][1], lines[i][2]
                    if i == len(names) - 1:
                        t1 = dur - 0.03          # 最後の行は曲の長さまで延びる（退場は延びた終わりで起きる）
                    vis, mx, md = 0, 0.0, 0
                    nfr = 0
                    for k in range(int(t0 * 30), int(t1 * 30)):
                        t = k / 30.0
                        a = np.asarray(rens[True].frame_at(t).convert("RGB"), dtype=np.int16)
                        b = np.asarray(rens[False].frame_at(t).convert("RGB"), dtype=np.int16)
                        d = np.abs(a - b).max(axis=2)
                        r = float((d >= 2).mean() * 100)
                        nfr += 1
                        if r > 0.0:
                            vis += 1
                        mx = max(mx, r)
                        md = max(md, int(d.max()))
                    rows.append((phase, nm, look_tag, nfr, vis, mx, md))
    finally:
        kinetic.render_kinetic = saved
    # 記号を絞って測ったとき（--series）も、前に測った行を残す
    rows_path = out_dir / "_測定_行.json"
    keep = json.loads(rows_path.read_text(encoding="utf-8")) if rows_path.exists() else {}
    for r in rows:
        keep[f"{r[0]}|{r[1]}|{r[2]}"] = list(r)
    rows_path.write_text(json.dumps(keep, ensure_ascii=False, indent=0), encoding="utf-8")
    rows = [tuple(v) for v in keep.values()]
    _write_measure_md(tag, rows, out_dir)
    return rows


def tn_measure_merge(tag, out_dir=None):
    """分割して測った結果（<tag>/_測定分割/<記号>/_測定_行.json）を集めて、<tag>/_測定_見せない.md を作る"""
    out_dir = Path(out_dir or (DEMO_DIR / tag))
    rows = []
    for f in sorted((out_dir / "_測定分割").glob("*/_測定_行.json")):
        rows += [tuple(v) for v in json.loads(f.read_text(encoding="utf-8")).values()]
    keep = {f"{r[0]}|{r[1]}|{r[2]}": list(r) for r in rows}
    (out_dir / "_測定_行.json").write_text(json.dumps(keep, ensure_ascii=False, indent=0), encoding="utf-8")
    _write_measure_md(tag, [tuple(v) for v in keep.values()], out_dir)
    return len(keep)


def _write_measure_md(tag, rows, out_dir):
    names_all = {(r[0], r[1]) for r in rows}
    lines_out = [f"# {tag} の測定（人に見せない）", "",
                 "部品あり・なしを同じ文・同じ時刻で描き、行（画面効果は区間。つなぎは境目の 0.6 秒前から 1.4 秒後まで）の全フレーム（30fps）で RGB の差の最大値が 2 以上の画素の割合（見える %）を取った。"
                 "見える%の最大が 0 の部品が「画に出ていない」。ms の列は、分割して並行に測ったので機械の負荷で膨らんでいる（**費用の判断には使わない。費用は _費用_見せない.md**）。", "",
                 f"部品の数：{len(names_all)}。画に出ていない（どの地でも見えたフレームが 0）：{len([1 for k in names_all if all(x[4] == 0 for x in rows if (x[0], x[1]) == k)])} 件。", "",
                 "| 群 | 部品 | 地 | 測ったフレーム数 | 見えたフレーム数 | 見える%の最大 | maxΔ |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines_out.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]:.2f} | {r[6]} |")
    (out_dir / "_測定_見せない.md").write_text("\n".join(lines_out) + "\n", encoding="utf-8")


# --- 装飾・背景・カメラ・効果の増補（kinetic_deco。T6）と、動きつき構図・立体・紙の変形・コーナースイング（kinetic_scene・kinetic_trans。T7）のデモ。
# T1〜T5 と同じ作り：記号だけを見せ、対応は _対応表_見せない.md。装飾（direction の行の項目 decor）・背景の絵（bgfx）・カメラ（camera。画面全体）・scene（scene）は行ごと。
# 画面効果は direction の interludes の区間（行の後の空き）。つなぎ（trans）は行と行の境目。
# 同じ文・同じ書体・同じ時刻で「掛けない」を左に並べた等倍版。「使ったときの見え方を見てもらう材料」であって、部品を選別する試験ではない

T6_SERIES = {
    "A": ("decor", ["claw_scratches", "sigil", "watch_eye", "static_patch", "dust_beam"]),
    "B": ("decor", ["ink_drips", "cracks", "speed_trail", "word_ticks", "colophon"]),
    "C": ("decor", ["running_head", "glyph_body_lines", "text_rule", "type_scale", "big_punct"]),
    "D": ("decor", ["leaders", "seal", "kamon", "seigaiha", "chochin"]),
    "E": ("bg", ["failing_lamp", "corridor", "mold", "dead_trees", "scan_bars"]),
    "F": ("cam", ["nervous", "dutch_snap", "read_pan", "tilt_kick"]),
    "G": ("cam", ["card_flip", "shear_kick", "jump_cut", "rush_in"]),
    "H": ("fx", ["subliminal", "signal_loss", "passing_shadow", "dust_scratches"]),
}
T7_SERIES = {
    "A": ("scene", ["slam_stack", "quarter_turn", "swap_center", "zoom_dive", "flow_snap"]),
    "B": ("scene", ["seesaw", "type_slam", "rhythm_cuts", "path_ride", "gear_words"]),
    "C": ("scene", ["collide", "tumble", "reflow", "pad_grid"]),
    "D": ("scene", ["cube", "cylinder", "flip_cards", "flip_board", "accordion"]),
    "E": ("scene", ["flag", "ribbon", "origami", "zipper", "curtain"]),
    "F": ("scene", ["fisheye", "perspective", "depth_stack", "wall", "slice_stack"]),
    "G": ("scene", ["zoom_repeat", "mirror", "sideways", "shadow_play", "kaleido"]),
    "H": ("trans", ["corner_swing_0", "corner_swing_1", "corner_swing_2", "corner_swing_3"]),
}
T6_ROW = {"decor": 2.4, "bg": 2.4, "cam": 3.0, "fx": 4.0, "scene": 3.4, "trans": 2.4}
T6_TEXTS = [S1, S4, S2]
T6_FIELD = {"decor": "decor", "bg": "bgfx", "cam": "camera", "scene": "scene"}
T6_FX_LINE = 1.6         # 画面効果の行：字を出す秒数。残りが区間（効果がかかる空き）
_TN = {"T6": T6_SERIES, "T7": T7_SERIES}


def _t6_rows(group, names):
    sec = T6_ROW[group]
    lines = []
    n_rows = len(names) + (1 if group == "trans" else 0)       # つなぎは境目が要るので、行を1つ多く
    for i in range(n_rows):
        t0 = 0.5 + i * sec
        if group == "fx":
            lines.append((T6_TEXTS[i % len(T6_TEXTS)], t0, t0 + T6_FX_LINE, t0 + T6_FX_LINE - 0.1))
        else:
            lines.append((T6_TEXTS[i % len(T6_TEXTS)], t0, t0 + sec, t0 + sec - 0.1))
    return lines


def _t6_direction(group, names, look_name, role, with_part):
    base = {"role": role, "entrance": "cut", "tail": 60, "layout": "center"}
    d = {"look": look_name, "lines": {}}
    n_rows = len(names) + (1 if group == "trans" else 0)
    for i in range(n_rows):
        it = dict(base)
        if with_part and group in T6_FIELD:
            it[T6_FIELD[group]] = names[i]
        if with_part and group == "trans" and i >= 1:
            nm = names[i - 1]
            it["trans"] = nm.rsplit("_", 1)[0]
            it["trans_seed"] = int(nm.rsplit("_", 1)[1])
        d["lines"][str(i + 1)] = it
    if group == "fx" and with_part:
        sec = T6_ROW["fx"]
        d["interludes"] = [{"start": round(0.5 + i * sec + T6_FX_LINE + 0.05, 3), "end": round(0.5 + (i + 1) * sec - 0.05, 3), "kind": nm}
                           for i, nm in enumerate(names)]
    return d


def _t6_duration(group, names):
    lines = _t6_rows(group, names)
    return (0.5 + len(names) * T6_ROW["fx"] + 0.3) if group == "fx" else lines[-1][2] + 1.0


def _t6_label(group, nm):
    import kinetic_deco
    if group == "trans":
        import kinetic_parts
        base = nm.rsplit("_", 1)[0]
        return f"trans/{base}（{kinetic_parts.info('trans', base)['note'][:12]}…）seed {nm.rsplit('_', 1)[1]}"
    d = kinetic_deco.load_design(group, nm)
    return f"{group}/{d['principle']}/{nm}（{d['label']}）"


def _t6_series(tag, sym, group, names, look_tag, look_name, role, out_dir, table):
    lines = _t6_rows(group, names)
    dur = _t6_duration(group, names)
    case = f"{tag}_{sym}_{look_tag}"
    new = make_case(case, lines, dur, _t6_direction(group, names, look_name, role, True), out_dir=out_dir, root=out_dir, work_name=case)
    old = make_case(case + "_なし", lines, dur, _t6_direction(group, names, look_name, role, False), out_dir=out_dir / "_なし", root=out_dir, work_name=case + "_なし")
    side = out_dir / f"{tag}_{sym}_{look_tag}_並べ.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(old), "-i", str(new), "-filter_complex", "[0:v][1:v]hstack=inputs=2[v]",
                    "-map", "[v]", "-map", "1:a?", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-c:a", "aac", str(side)], check=True)
    table.extend(_t6_table_rows(case, group, names))
    return [new, side]


def _t6_table_rows(case, group, names):
    lines = _t6_rows(group, names)
    out = []
    for i, nm in enumerate(names):
        t0 = lines[i + (1 if group == "trans" else 0)][1]
        out.append((case, i, f"| {case} | {'境目' if group == 'trans' else '行'}{i + 1}（{t0:.1f}秒〜） | {_t6_label(group, nm)} | {'S1' if T6_TEXTS[i % 3] == S1 else 'S4' if T6_TEXTS[i % 3] == S4 else 'S2'} |"))
    return out


def tn(tag, out_dir=None, stills=False, series=None, table_only=False, ground=None):
    """T6（装飾・背景・カメラ・効果の増補 37 件）／T7（動きつき構図 14・立体・紙の変形 20・コーナースイング）のデモ。記号 A〜H。暗い地・白地。置き場 _work/_demo_T33/<tag>/"""
    ser = _TN[tag]
    out_dir = Path(out_dir or (DEMO_DIR / tag))
    out_dir.mkdir(parents=True, exist_ok=True)
    made, table = [], []
    for look_tag, (look_name, role) in T3_LOOKS.items():
        if ground and look_tag != ground:
            continue
        for sym, (group, names) in ser.items():
            if series and sym not in series:
                continue
            if table_only:
                table.extend(_t6_table_rows(f"{tag}_{sym}_{look_tag}", group, names))
                continue
            made += _t6_series(tag, sym, group, names, look_tag, look_name, role, out_dir, table)
    rows_path = out_dir / "_対応表_行.json"
    keep = json.loads(rows_path.read_text(encoding="utf-8")) if rows_path.exists() else {}
    for case, i, line in table:
        keep[f"{case}|{i}"] = line
    rows_path.write_text(json.dumps(keep, ensure_ascii=False, indent=0), encoding="utf-8")
    table = [keep[k] for k in sorted(keep, key=lambda k: (k.split("|")[0].split("_")[2], k.split("|")[0].split("_")[1], int(k.split("|")[1])))]
    what = ("装飾・背景・カメラ・効果の増補 37 件（kinetic_deco）" if tag == "T6" else "動きつき構図 14・立体・紙の変形 20（kinetic_scene）と、つなぎ corner_swing（4つの角）")
    rowsec = ("装飾・背景 2.4 秒・カメラ 3.0 秒・画面効果は 4.0 秒（字が 1.6 秒、残りの空きが効果のかかる区間）" if tag == "T6"
              else "scene の行 3.4 秒・つなぎ（H）は行 2.4 秒×5（境目 4 つ。trans_seed 0〜3 で角が変わる）")
    (out_dir / "_対応表_見せない.md").write_text(
        f"# {tag} の対応表（ユーザーには見せない）\n\n{what}。記号（A〜H）ごとに4〜5件を、行ごとに順に見せる。"
        "「_並べ」は、左が同じ文・同じ時刻の「掛けない」、右が掛けた版（等倍。2160×1920）。\n\n"
        "記号：" + "、".join(f"{k}＝{v[0]}" for k, v in ser.items()) + "\n\n"
        f"地：暗い地＝demo-dark の heavy（角ゴ W9）、白地＝demo-white の heavy。文は S1・S4・S2 を順に使う（汎用の文だけ）。行の長さ：{rowsec}。\n\n"
        "| ファイル | 行 | 部品 | 文 |\n|---|---|---|---|\n" + "\n".join(table) + "\n", encoding="utf-8")
    return made


def t6(out_dir=None, stills=False, series=None):
    return tn("T6", out_dir, stills, series)


def t7(out_dir=None, stills=False, series=None):
    return tn("T7", out_dir, stills, series)


def tn_measure(tag, out_dir=None, series=None):
    """部品が画に出ているかと、1フレームの費用（ms）の測定（人に見せない）。部品あり・なしを同じ文・同じ時刻で、行（画面効果は区間。つなぎは境目の前後を含む行）の全フレーム（30fps）で比べ、
    見える画素（RGB の差の最大値 2 以上）の割合の最大と、見えたフレームの数、フレームを描く時間（ms。あり・なしそれぞれの中央値と最大）を出す。結果は <tag>/_測定_見せない.md"""
    import numpy as np
    import time

    ser = _TN[tag]
    out_dir = Path(out_dir or (DEMO_DIR / tag))
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    saved = kinetic.render_kinetic
    try:
        for look_tag, (look_name, role) in T3_LOOKS.items():
            for sym, (group, names) in ser.items():
                if series and sym not in series:
                    continue
                lines = _t6_rows(group, names)
                dur = _t6_duration(group, names)
                rens = {}
                for with_ in (True, False):
                    case = f"{tag}m_{sym}_{look_tag}_{'a' if with_ else 'n'}"
                    cap = {}

                    def fake(image_path, audio_path, plan, beats, style, output_path, progress=None, t_start=None, t_end=None, backgrounds=None, look=None, cap=cap):
                        cap.update(image_path=image_path, plan=plan, beats=beats, style=style, backgrounds=backgrounds, look=look)
                        return Path("/dev/null")

                    kinetic.render_kinetic = fake
                    make_case(case, lines, dur, _t6_direction(group, names, look_name, role, with_), out_dir=out_dir / "_測定の作業", root=out_dir / "_測定の作業", work_name=case)
                    rens[with_] = kinetic.KineticRenderer(cap["image_path"], cap["plan"], cap["beats"], cap["style"], duration=dur, backgrounds=cap["backgrounds"], look=cap["look"])
                for i, nm in enumerate(names):
                    if group == "fx":
                        t0, t1 = 0.5 + i * T6_ROW["fx"], 0.5 + (i + 1) * T6_ROW["fx"] - 0.03
                    elif group == "trans":
                        t0, t1 = lines[i][1] + lines[i][2] - lines[i][1] - 0.6, lines[i + 1][1] + 1.4          # 境目の 0.6 秒前から 1.4 秒後まで
                    else:
                        t0, t1 = lines[i][1], lines[i][2]
                        if i == len(names) - 1:
                            t1 = dur - 0.03
                    vis, mx, md, nfr = 0, 0.0, 0, 0
                    ton, toff = [], []
                    for k in range(int(t0 * 30), int(t1 * 30)):
                        t = k / 30.0
                        c0 = time.perf_counter()
                        fa = rens[True].frame_at(t)
                        c1 = time.perf_counter()
                        fb = rens[False].frame_at(t)
                        c2 = time.perf_counter()
                        ton.append((c1 - c0) * 1000)
                        toff.append((c2 - c1) * 1000)
                        a = np.asarray(fa.convert("RGB"), dtype=np.int16)
                        b = np.asarray(fb.convert("RGB"), dtype=np.int16)
                        d = np.abs(a - b).max(axis=2)
                        r = float((d >= 2).mean() * 100)
                        nfr += 1
                        if r > 0.0:
                            vis += 1
                        mx = max(mx, r)
                        md = max(md, int(d.max()))
                    ton.sort()
                    toff.sort()
                    rows.append((group, nm, look_tag, nfr, vis, mx, md, ton[len(ton) // 2], toff[len(toff) // 2], ton[-1]))
    finally:
        kinetic.render_kinetic = saved
    rows_path = out_dir / "_測定_行.json"
    keep = json.loads(rows_path.read_text(encoding="utf-8")) if rows_path.exists() else {}
    for r in rows:
        keep[f"{r[0]}|{r[1]}|{r[2]}"] = list(r)
    rows_path.write_text(json.dumps(keep, ensure_ascii=False, indent=0), encoding="utf-8")
    rows = [tuple(v) for v in keep.values()]
    names_all = {(r[0], r[1]) for r in rows}
    lines_out = [f"# {tag} の測定（人に見せない）", "",
                 "部品あり・なしを同じ文・同じ時刻で描き、行（画面効果は区間）の全フレーム（30fps）で RGB の差の最大値が 2 以上の画素の割合（見える %）を取った。"
                 "見える%の最大が 0 の部品が「画に出ていない」。あわせて、frame_at 1枚を描く時間（ms）を、あり・なしそれぞれの中央値と、ありの最大で出した（差＝あり−なしの中央値。**測ったときの機械の負荷で変わる。判断はユーザー**）。", "",
                 f"部品の数：{len(names_all)}。画に出ていない（どの地でも見えたフレームが 0）：{len([1 for k in names_all if all(x[4] == 0 for x in rows if (x[0], x[1]) == k)])} 件。", "",
                 "| 群 | 部品 | 地 | 測ったフレーム数 | 見えたフレーム数 | 見える%の最大 | maxΔ | あり 中央値ms | なし 中央値ms | 差ms | あり 最大ms |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines_out.append(f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[5]:.2f} | {r[6]} | {r[7]:.1f} | {r[8]:.1f} | {r[7] - r[8]:.1f} | {r[9]:.1f} |")
    (out_dir / "_測定_見せない.md").write_text("\n".join(lines_out) + "\n", encoding="utf-8")
    return rows


def tn_cost(tag, out_dir=None, series=None, ground="暗い地", rounds=3):
    """1フレームあたりの費用（ms）を部品ごとに測る（人に見せない。機械が空いているときに、他の処理を走らせずに1つだけ動かす）。
    部品あり・なしを同じ文・同じ時刻で、行の中の5つの時刻（行の頭から 0.25・0.6・1.0・1.6・2.4 秒。行の長さを超える点は除く）で描き、各時刻を {rounds} 回描いた中央値の平均を出す。
    最初の 1 回は書体・キャッシュの準備なので数えない。出力 <tag>/_費用_見せない.md（部品ごとに あり／なし／差／あり側の最大の時刻）"""
    import time

    ser = _TN[tag]
    out_dir = Path(out_dir or (DEMO_DIR / tag))
    out_dir.mkdir(parents=True, exist_ok=True)
    look_name, role = T3_LOOKS[ground]
    rows = []
    saved = kinetic.render_kinetic
    try:
        for sym, (group, names) in ser.items():
            if series and sym not in series:
                continue
            if group == "fx":
                pass
            lines = _t6_rows(group, names)
            dur = _t6_duration(group, names)
            rens = {}
            for with_ in (True, False):
                case = f"{tag}c_{sym}_{'a' if with_ else 'n'}"
                cap = {}

                def fake(image_path, audio_path, plan, beats, style, output_path, progress=None, t_start=None, t_end=None, backgrounds=None, look=None, cap=cap):
                    cap.update(image_path=image_path, plan=plan, beats=beats, style=style, backgrounds=backgrounds, look=look)
                    return Path("/dev/null")

                kinetic.render_kinetic = fake
                make_case(case, lines, dur, _t6_direction(group, names, look_name, role, with_), out_dir=out_dir / "_費用の作業", root=out_dir / "_費用の作業", work_name=case)
                rens[with_] = kinetic.KineticRenderer(cap["image_path"], cap["plan"], cap["beats"], cap["style"], duration=dur, backgrounds=cap["backgrounds"], look=cap["look"])
            for i, nm in enumerate(names):
                if group == "fx":
                    base, span = 0.5 + i * T6_ROW["fx"] + T6_FX_LINE, T6_ROW["fx"] - T6_FX_LINE
                elif group == "trans":
                    base, span = lines[i][2] - 0.4, 1.2
                else:
                    base, span = lines[i][1], lines[i][2] - lines[i][1]
                ts = [base + o for o in (0.25, 0.6, 1.0, 1.6, 2.4) if o < span - 0.02] or [base + span / 2]
                for t in ts:
                    rens[True].frame_at(t)
                    rens[False].frame_at(t)
                on_l, off_l = [], []
                for t in ts:
                    a, b = [], []
                    for _ in range(rounds):
                        c0 = time.perf_counter()
                        rens[True].frame_at(t)
                        c1 = time.perf_counter()
                        rens[False].frame_at(t)
                        c2 = time.perf_counter()
                        a.append((c1 - c0) * 1000)
                        b.append((c2 - c1) * 1000)
                    on_l.append(sorted(a)[len(a) // 2])
                    off_l.append(sorted(b)[len(b) // 2])
                rows.append((group, nm, sum(on_l) / len(on_l), sum(off_l) / len(off_l), max(on_l), len(ts)))
    finally:
        kinetic.render_kinetic = saved
    lines_out = [f"# {tag} の費用（人に見せない。1フレームあたりの ms）", "",
                 f"部品あり・なしを同じ文・同じ時刻で描き、行の中の最大5つの時刻 × {rounds} 回の中央値の平均（書体・キャッシュの準備の1回は数えない）。地は {ground}。"
                 "差＝あり−なし。**測ったときの機械の負荷で変わる**（測るときは他の処理を止める）。判断（落とす・残す・自動に入れる）はユーザー。", "",
                 "| 群 | 部品 | あり ms | なし ms | 差 ms | あり側の最大 ms | 時刻数 |", "|---|---|---|---|---|---|---|"]
    for g, nm, on, off, mx, n in rows:
        lines_out.append(f"| {g} | {nm} | {on:.1f} | {off:.1f} | {on - off:.1f} | {mx:.1f} | {n} |")
    (out_dir / "_費用_見せない.md").write_text("\n".join(lines_out) + "\n", encoding="utf-8")
    return rows

def t6_measure(out_dir=None, series=None):
    return tn_measure("T6", out_dir, series)


def t7_measure(out_dir=None, series=None):
    return tn_measure("T7", out_dir, series)

def main():
    ap = argparse.ArgumentParser(description="部品のデモ動画を作る（本番と同じ描画の経路）")
    ap.add_argument("demo", choices=["D1", "D2", "D1o", "D2o", "D3", "D3R", "D4", "D5", "D6", "D6-N", "D6-P", "C1", "C2", "K1", "K2", "K3", "T1", "T1F", "T1F-M", "T2", "T3", "T5", "T6", "T7"])
    ap.add_argument("--series", help="T5・T6 だけ：作る記号（例 A,B）。省略は全部")
    ap.add_argument("--measure", action="store_true", help="T5・T6 だけ：デモ動画は作らず、画に出ているかの測定だけを行う（T5/_測定_見せない.md・T6/_測定_見せない.md）")
    ap.add_argument("--ground", choices=["暗い地", "白地"], help="T6・T7 だけ：作る地（省略は両方）")
    ap.add_argument("--merge", action="store_true", help="T6・T7 の --measure だけ：分割して測った結果（--out <tag>/_測定分割/<記号>）を集めて md を作る")
    ap.add_argument("--cost", action="store_true", help="T6・T7 だけ：1フレームあたりの費用（ms）を部品ごとに測る（人に見せない。T?/_費用_見せない.md。機械が空いているときに）")
    ap.add_argument("--table-only", action="store_true", help="T6・T7 だけ：動画は作らず、対応表（_対応表_見せない.md）だけを作り直す")
    ap.add_argument("--out", help="出力先（既定: _work/_demo_T33/<名前>/。D6-N・D6-P は _work/_demo_T33/_test_再生しない/<名前>/）")
    ap.add_argument("--stills", action="store_true", help="静止画一覧も作る")
    ap.add_argument("--no-trans-check", action="store_true",
                    help="測定・比較用。書き出しの前のつなぎの点滅の検査（kinetic.check_trans_flicker）を外す。デモ・測定の道具の中だけ（本番の CLI・GUI・direction からは外せない）")
    ap.add_argument("--unsafe-flicker-demo", action="store_true",
                    help="試験用。字数の増減の速さの規則（点滅の防御）を外して D6-N（わざと点滅させた見本）を作る。人に見せない・再生しない。"
                         "本番の CLI・GUI・direction からは指定できない（この道具の中だけ）")
    args = ap.parse_args()
    if args.demo == "D6-N" and not args.unsafe_flicker_demo:
        ap.error("D6-N は点滅の防御を外して作る見本です。--unsafe-flicker-demo を付けてください（人に見せない・再生しない）")
    if args.unsafe_flicker_demo and args.demo != "D6-N":
        ap.error("--unsafe-flicker-demo は D6-N だけに使えます")
    if args.unsafe_flicker_demo:
        kinetic_points.UNSAFE_SKIP_TRACK_RULES = True
    if args.no_trans_check:
        kinetic.TRANS_FLICKER_CHECK = False
    if args.demo == "T5":
        if args.measure:
            rows = t5_measure(args.out, args.series.split(",") if args.series else None)
            print(f"[DEMO] 測定 {len(rows)} 行")
            return
        for p in t5(args.out, args.stills, args.series.split(",") if args.series else None):
            print(f"[DEMO] {p}")
        return
    if args.demo in ("T6", "T7"):
        if args.cost:
            rows = tn_cost(args.demo, args.out, args.series.split(",") if args.series else None, args.ground or "暗い地")
            print(f"[DEMO] 費用 {len(rows)} 行")
            return
        if args.measure:
            if args.merge:
                print(f"[DEMO] 測定 {tn_measure_merge(args.demo, args.out)} 行（分割した結果を集めた）")
                return
            rows = tn_measure(args.demo, args.out, args.series.split(",") if args.series else None)
            print(f"[DEMO] 測定 {len(rows)} 行")
            return
        for p in tn(args.demo, args.out, args.stills, args.series.split(",") if args.series else None, args.table_only, args.ground):
            print(f"[DEMO] {p}")
        return
    for p in {"D1": d1, "D2": d2, "D1o": d1o, "D2o": d2o, "D3": d3, "D3R": d3r, "D4": d4, "D5": d5, "D6": d6,
              "D6-N": d6n, "D6-P": d6p, "C1": c1, "C2": c2, "K1": k1, "K2": k2, "K3": k3, "T1": t1, "T1F": t1f, "T1F-M": t1fm, "T2": t2, "T3": t3}[args.demo](args.out, args.stills):
        print(f"[DEMO] {p}")


if __name__ == "__main__":
    main()
