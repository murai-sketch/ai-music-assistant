# -*- coding: utf-8 -*-
"""
kinetic_auto.py
自動の割り当て（W4）：構図の意匠（W2）・字の加工の意匠（W3）・場面のつなぎ（W1）を、direction を使わない曲に置く。
kinetic_fx.assign_techniques の最後から呼ばれる（auto_parts のとき＝テーマなし・direction なしの曲だけ）。direction のある曲には何も置かない
（演出設計書が名指しした部品だけが出る）。

置き方（JIZURA の pickTrans / novelty の構えを、構図・加工にも同じ式で使った）：
  1. 気分で絞る：kinetic_fx.enabled_techniques が返す「群:名前」の集合 on から、この3群（design・treat_design・trans）の候補を取る。
     W2・W3・W1 の部品には気分のタグを付けていない（kinetic_parts の説明）ので、どの曲でも候補に入る。子ども向けは字の加工を外す。
  2. 置く行・境目を絞る：行（境目）ごとに確率 p = 0.1 + 0.22 × 動きの強さ（+ 強調の行で 0.08）で置くか決める（J6）。**全部には置かない**。
     動きの強さ＝(level − 1) / 2（囁き 0・通常 0.5・サビ 1）。強調の行＝プランの emphasis が True の行。
     つなぎは、掛けられる境目（kinetic.trans_blocker。条件は1か所）だけが対象。同じ行の続きを繋ぐ既存の送り（page・stack・align_to_prev・keep_rows）の境目は
     掛けられない境目に数える（J7。自動の曲には送りが無いので、実際に外れるのは direction の道）。
  3. 重み × novelty の重み付き抽選：候補の重み w（kinetic_parts。いまは全部 1.0）に、直前の3回の抽選で使った回数に応じた novelty（0.25 の累乗）を掛ける。
  4. 1曲の種類の上限：構図の意匠 3 種・字の加工の意匠 3 種・つなぎ 2 種（計画 §3-2 の3。上限に達したら、すでに使った種類だけから選ぶ）。
  5. 1カットの上限：構図は1つ、字の加工は1つ（上限は2。check_limits が見る）、つなぎは1つ。texture（grain・misregister・long_shadow）は残すので、texture ＋ treat は 2 まで。
  6. 組めるかを試す：構図・加工は、描画器が組むのと同じ _Cut の組み立てで試して（kinetic.trial_cut）、止まったら別の意匠を引き直す（8 回まで。それでも組めなければ置かない）。
     つなぎは kinetic.trans_blocker を通ったものだけ置く。書き出しのときの点滅の事前検査で不合格なら、描画器が向き・本数を引き直し、それでも直らなければ外す
     （kinetic.KineticRenderer._resolve_auto_trans）。
乱数は kinetic_points._crc（種・群・行番号・行の字の crc から決まる。同じ入力なら同じ結果。歌詞そのものは記録しない）。

自動に入れない部品（理由つき。登録表には残る。direction で名指しすれば使える）は EXCLUDED に持つ。点検（kinetic_parts.verify）が、除いた部品に理由があることを見る。
"""

import kinetic_layout
import kinetic_parts
import kinetic_points
import kinetic_treat

SEED = 0
RATE_BASE, RATE_PER_STRENGTH, RATE_EMPHASIS = 0.10, 0.22, 0.08      # J6（JIZURA の pickTrans）。構図・加工にも同じ式を使った（計画にない判断）
MAX_KINDS = {"design": 3, "treat_design": 3, "trans": 2}             # 1曲の種類の上限（計画 §3-2 の3）
NOVELTY_WINDOW, NOVELTY_DECAY = 3, 0.25                              # 直前の3回の抽選で使った回数 × 0.25 の累乗
ATTEMPTS = 8                                                         # 構図・加工を試すとき、組めなければ引き直す回数
TEXTURE_MAX_WITH_TREAT = 2                                           # texture ＋ treat（1カットあたり）の上限

# 自動に入れない部品：{(群, 名前): 理由}。登録表には残る（direction で名指しできるものは今までどおり）
_WARP_WHY = ("字の変形（warp）は、役の書体で幅を決めるテーマ付きの道（_fit_look_rows）だけに掛かる。テーマの無い従来の経路には幅の見積もりが無く、"
             "_Cut が止める。自動に入れるには従来の経路に warp の幅の見積もりを足す必要がある（別課題）")


_FAST_WHY = ("フレームごとに出る・消える・明るさが飛ぶ動き（kinetic_motion の fast）。点滅の規則（1秒に3回以上の 0.10 以上の変化を出さない）に近く、"
             "自動の割り当ては書き出したあとの点滅の検査（measure_flicker）を通る保証を持たないので入れない。direction で名指しして、書き出しの検査で確かめる")
_MOTION_WHY = ("語・行・鍵の字など行の形（kinetic_motion.Geo。語は字種の変わり目で切る。単語の時刻を持たない）に頼る動き。自動の曲（direction なし・テーマなし）の行での見え方が"
               "未検証（背景の絵・下敷き・装飾と重なったときの見え方。要検証）なので、いまは入れない。direction で名指しして使う")


def excluded():
    """自動の割り当てに入れない部品 {(群, 名前): 理由}。構図の縦組みの意匠は kinetic_layout.uses_vertical で拾う（ファイルを開くので遅延）"""
    out = {}
    for pr in kinetic_layout.PRINCIPLES:
        for dn in kinetic_layout.design_names(pr):
            if kinetic_layout.uses_vertical(pr, dn):
                out[("design", f"{pr}/{dn}")] = ("縦組みの字形を使う。縦組みの段の切り方と大きさは direction の道（kinetic.arrange_vertical）が意匠の枠で決めるもので、"
                                                "自動の曲には組版の道が無い（組まずに通ると横に組まれて意匠の形にならない）")
    for dn in kinetic_treat.design_names("warp"):
        out[("treat_design", f"warp/{dn}")] = _WARP_WHY
    out[("treat_design", "mark/bouten")] = "傍点は karaoke の入りの行（direction の曲だけ）に掛かる。自動の曲には karaoke の行が無い"
    # 重ね打ち（同じ字をわずかにずらして打ち重ねる）。字の大きさに比例したずらし量で、白地・色紙の上での見え方と小さな字での穴の潰れが自動の曲では未検証。direction で名指しして使う
    for n in ("overprint_diag", "overprint_down"):
        out[("treat_design", f"shadow/{n}")] = "重ね打ち。字の大きさに合わせたずらし量で、自動の曲の行（背景・字の大きさが未知）での穴の潰れ・見え方が未検証。direction の treat で名指しして使う"
    # 曲ごとに direction で名指しして使う組の意匠。自動の曲の行（背景・字の大きさが未知）での見え方は未検証で、足すと今までの自動の曲の候補の並び（抽選）が変わる
    for n in ("edge/offset_mix", "edge/inline_dark", "shadow/extrude_mix"):
        out[("treat_design", n)] = ("曲ごとに direction で名指しして使う組の意匠。自動の曲の行（背景・字の大きさが未知）での見え方は未検証で、"
                                    "足すと今までの自動の曲の候補の並び（抽選）が変わる。direction の treat で名指しして使う")
    # W6（入り・保持・退場の増補。kinetic_motion）は気分のタグを付けていない（kinetic_parts の tags は空）ので、enabled_techniques は選ばない。理由を残す
    import kinetic_motion
    for ph in ("enter", "hold", "exit"):
        for dn in kinetic_motion.design_names(ph):
            d = kinetic_motion.load_design(ph, dn)
            out[(ph, dn)] = (_FAST_WHY if d["fast"] else _MOTION_WHY)
    # 増補の装飾・背景・カメラ・効果（kinetic_deco）。気分のタグを付けていない。理由は群ごと
    import kinetic_deco
    why = {"decor": "読み字の外接矩形・行の文字から隅や縁に置き場を決める装飾で、自動の曲（direction なし・テーマなし）の行での見え方（背景の絵・既存の装飾との重なり）が未検証。direction で名指しして使う",
           "bg": "背景の絵そのもの。自動の曲では背景の絵・模様・下敷きと重なり、文字との対比が背景の明暗に左右される（未検証）。direction の行の項目 bgfx で名指しして使う",
           "cam": "画面全体（背景・装飾・字ごと）を動かす。今までのカメラ（背景の絵だけを動かす）と見え方が重なり、自動の曲の字の読ませる時間への影響が未検証。direction の行の項目 camera で名指しして使う",
           "scene": "行を語に分けて語ごとに行列で描く別の描き方（今までの字ごとの経路を通らない）。読み字の安全域・余白の検査・点の層の空け・stack・page が掛からず、自動の曲の字の読ませる時間への影響が未検証。direction の行の項目 scene で名指しして使う",
           "fx": "画面全体にかける効果で、direction の interludes の区間の中だけに掛かる（自動の曲に間奏の効果の指定の道が無い）。名指しして使う"}
    for g_ in kinetic_deco.GROUPS:
        for dn in kinetic_deco.design_names(g_):
            out[(g_, dn)] = why[g_] + ("。点滅の規則に近い動き" if kinetic_deco.load_design(g_, dn)["fast"] else "")
    out[("trans", "corner_swing")] = ("面が角を軸に振れて空いた所に地の色が広く見え、明るさの変化が大きい部類。点滅の事前検査（自動の割り当ては向き・本数を引き直す）の通り方が未検証で、"
                                      "追加すると今までの曲の自動のつなぎの選び方（候補の並び）が変わる。direction で名指しして使う")
    for n in ("whip", "wipe_diagonal"):
        out[("trans", n)] = ("明るさの変化が大きい部類（kinetic_trans.FLASHY）。前の切り替えから 2 秒以上空ける規則（MIN_FLASH_GAP）と絡み、"
                             "違反すると描画器が止まる。自動の割り当ては切り替えの間隔を調整しないので入れない（direction で間隔を見て名指しする）")
    return out


_EXCLUDED = None


def _excluded():
    global _EXCLUDED
    if _EXCLUDED is None:
        _EXCLUDED = excluded()
    return _EXCLUDED


def candidates(on, group):
    """on（enabled_techniques の戻り＝「群:名前」の集合）から、この群の自動の候補（「群:名前」。名前の順）"""
    ex = _excluded()
    out = []
    for qn in sorted(on):
        g, n = kinetic_parts.split_q(qn)
        if g == group and (g, n) not in ex:
            out.append(qn)
    return out


def strength(c):
    """動きの強さ 0〜1（囁き 0・通常 0.5・サビ 1）"""
    return (int(c.get("level", 2)) - 1) / 2.0


def rate(c):
    """置く確率（J6）：0.1 + 0.22 × 動きの強さ（+ 強調の行で 0.08）"""
    return RATE_BASE + RATE_PER_STRENGTH * strength(c) + (RATE_EMPHASIS if c.get("emphasis") else 0.0)


def u01(*parts):
    """[0, 1) の決まった乱数（kinetic_points._crc。種・群・行番号・字の crc から）"""
    return kinetic_points._crc(*parts) / 4294967296.0


def novelty(history, qname):
    """直前の NOVELTY_WINDOW 回の抽選で使った回数に応じて重みを下げる（同じものが続かない）"""
    return NOVELTY_DECAY ** sum(1 for h in history[-NOVELTY_WINDOW:] if h == qname)


def draw(cands, history, group, u):
    """候補（「群:名前」）から重み w × novelty の重み付き抽選で1つ選ぶ。u は [0, 1) の乱数。1曲の種類の上限に達していれば、使った種類だけから選ぶ。候補が空なら None"""
    used = set(history)
    if len(used) >= MAX_KINDS[group]:
        cands = [q for q in cands if q in used]
    if not cands:
        return None
    ws = [kinetic_parts.info(*kinetic_parts.split_q(q))["w"] * novelty(history, q) for q in cands]
    x = u * sum(ws)
    for q, w in zip(cands, ws):
        x -= w
        if x < 0:
            return q
    return cands[-1]


def _salt(c):
    """行ごとの塩（行の字の crc。歌詞は残さない）"""
    return kinetic_points._crc(c.get("text", ""))


def _has_small_gap(plan, j):
    """行 j の前後に、面が瞬く小さな空き（0 より大きく TRANS_GAP_SEC 未満）があるか。テーマの無い経路には前の行を延ばす仕組みが無いので、面を持つ意匠は避ける"""
    import kinetic

    for a, b in ((j - 1, j), (j, j + 1)):
        if 0 <= a and b < len(plan):
            g = plan[b]["start"] - plan[a]["end"]
            if 0 < g < kinetic.TRANS_GAP_SEC:
                return True
    return False


def assign_layouts(plan, on, ctx):
    """構図の意匠を、確率 rate の行に置く。戻り値は置いた行数"""
    import kinetic

    hist = []
    placed = 0
    base = candidates(on, "design")
    for j, c in enumerate(plan):
        if c.get("hidden") or c["layout"] == "grid" or c.get("emphasis") or c.get("entrance") in ("stamp", "scatter"):
            continue
        salt = _salt(c)
        if u01(SEED, "design", c["index"], salt) >= rate(c):
            continue
        cands = list(base)
        if _has_small_gap(plan, j):
            cands = [q for q in cands if not kinetic_layout.has_layers(*kinetic_parts.bare(q).split("/", 1))]
        for a in range(ATTEMPTS):
            q = draw(cands, hist, "design", u01(SEED, "design-pick", c["index"], salt, a))
            if q is None:
                break
            pr, dn = kinetic_parts.bare(q).split("/", 1)
            old = (c["layout"], c.get("layout_design"))
            c["layout"], c["layout_design"] = pr, dn
            why = kinetic.trial_cut(plan, j, ctx)
            if why is None:
                hist.append(q)
                placed += 1
                break
            c["layout"] = old[0]
            c.pop("layout_design", None)
            cands = [x for x in cands if x != q]
    return placed


def assign_treats(plan, on, ctx):
    """字の加工の意匠を、確率 rate の行に1つ置く。戻り値は置いた行数"""
    import kinetic
    import kinetic_fx

    hist = []
    placed = 0
    base = candidates(on, "treat_design")
    if not base:
        return 0
    for j, c in enumerate(plan):
        if c.get("hidden") or c.get("layout_design") or c.get("entrance") in ("stamp", "scatter", "neon", "karaoke"):
            continue
        salt = _salt(c)
        if u01(SEED, "treat_design", c["index"], salt) >= rate(c):
            continue
        cands = list(base)
        if c.get("texture") == "long_shadow":
            cands = [q for q in cands if not q.startswith("treat_design:shadow/")]      # 長い影が2つ重なる
        for a in range(ATTEMPTS):
            q = draw(cands, hist, "treat_design", u01(SEED, "treat_design-pick", c["index"], salt, a))
            if q is None:
                break
            full = kinetic_parts.bare(q)
            d = kinetic_treat.load_design(*kinetic_treat.split_name(full))
            ent = {"name": full}
            if d["scope"] == "at":
                # 字を指す意匠：行の要の漢字（kinetic_fx.key_kanji。装飾 kanji と同じ選び方）の位置（1 始まり）。漢字が無い行には掛けない
                key = kinetic_fx.key_kanji(c["text"])
                flat = "".join(c["rows"])
                if key is None or key not in flat:
                    cands = [x for x in cands if x != q]
                    continue
                ent["at"] = flat.index(key) + 1
            c["treat"], c["treat_auto"] = [ent], True
            why = kinetic.trial_cut(plan, j, ctx)
            if why is None:
                hist.append(q)
                placed += 1
                break
            c.pop("treat", None)
            c.pop("treat_auto", None)
            cands = [x for x in cands if x != q]
    return placed


def assign_trans(plan, on, ctx):
    """場面のつなぎを、掛けられる境目（kinetic.trans_blocker が None）のうち確率 rate の境目に置く。戻り値は置いた境目の数"""
    import kinetic

    hist = []
    placed = 0
    base = candidates(on, "trans")
    if not base:
        return 0
    ints = kinetic.find_interludes(plan, ctx.get("duration"))
    for j in range(1, len(plan)):
        c = plan[j]
        if c.get("hidden") or kinetic.trans_blocker(plan, j, ints) is not None:
            continue
        salt = _salt(c)
        if u01(SEED, "trans", c["index"], salt) >= rate(c):
            continue
        q = draw(base, hist, "trans", u01(SEED, "trans-pick", c["index"], salt))
        if q is None:
            continue
        c["trans"], c["trans_auto"] = kinetic_parts.bare(q), True
        hist.append(q)
        placed += 1
    return placed


def assign(plan, on, *, duration=None, beats=None, style=None, kids=False, wa=False):
    """構図の意匠 → 字の加工の意匠 → つなぎ の順に置く（構図が決まってから加工の可否が決まる／つなぎは最後の姿のプランで掛けられる境目を見る）。
    戻り値は {"design": 行数, "treat_design": 行数, "trans": 境目の数}"""
    ctx = {"duration": duration, "beats": beats, "style": style or {}, "kids": kids, "wa": wa}
    out = {"design": assign_layouts(plan, on, ctx)}
    out["treat_design"] = assign_treats(plan, on, ctx)
    out["trans"] = assign_trans(plan, on, ctx)
    return out


def check_limits(c):
    """1カットの上限（計画 §3-2 の4）の食い違いの文の一覧。空なら守られている。
    構図は1つ（layout_design は layout が原理のときだけ）／字の加工は原理ごとに1つ・全部で2つまで（edge・fill・shadow は合わせて2、mark は1、warp は1）／
    つなぎは1つ（trans は文字列）／texture ＋ treat は 2 まで／長い影の texture と shadow の加工は一緒に置かない"""
    bad = []
    if c.get("layout_design") and c["layout"] not in kinetic_layout.PRINCIPLES:
        bad.append("layout_design があるのに layout が構図の原理ではありません")
    ents = c.get("treat") or []
    if len(ents) > kinetic_treat.MAX_TREATS:
        bad.append(f"treat が {len(ents)} 個（上限 {kinetic_treat.MAX_TREATS}）")
    prs = [e["name"].split("/", 1)[0] for e in ents]
    if len(set(prs)) != len(prs):
        bad.append("同じ原理の treat が2つあります")
    if sum(1 for p in prs if p in ("edge", "fill", "shadow")) > 2 or prs.count("mark") > 1 or prs.count("warp") > 1:
        bad.append("edge・fill・shadow は合わせて2、mark は1、warp は1 までです")
    if (1 if c.get("texture") else 0) + len(ents) > TEXTURE_MAX_WITH_TREAT:
        bad.append(f"texture ＋ treat が {TEXTURE_MAX_WITH_TREAT} を超えています")
    if c.get("texture") == "long_shadow" and "shadow" in prs:
        bad.append("長い影の texture と shadow の加工が重なっています")
    if c.get("trans") is not None and not isinstance(c["trans"], str):
        bad.append("trans は1つの名前（文字列）です")
    return bad
