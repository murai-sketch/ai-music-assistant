# THIRD_PARTY

`scripts/lyric_video/` の文字アニメーション（キネティックタイポグラフィ）のうち、他のプロジェクトから取り入れたものを記します。
JIZURA は MIT ライセンスです。コードをそのまま貼ったのではなく、考え方を Python と PIL に書き直して取り入れています。
MIT ライセンスの条件に従い、著作権表示と許諾文を下に置きます。

## JIZURA

- 提供元：https://github.com/852wa/JIZURA （MIT）
- ライセンス全文の取得元：https://raw.githubusercontent.com/852wa/JIZURA/main/LICENSE （取得日 2026-10-27。下の全文と著作権表示はこの取得内容のとおり）
- 取り入れたもの（2026-09-24）：
  - 行が止まっている間の小さな動き（保持：breathe・wave・jitter）
  - 間のある退場（fall・drift）と、退場の長さをカットの長さに比例させて上下限で止める目安
  - 長い影（long_shadow）
  - コマ打ち（koma）
- 取り入れたもの（2026-10-27。`ae/data.json` は version 2、部品 860・スタイル 27・群 10 の版を読んだ）：
  - 場面のつなぎ（カット間の転換）の考え方：掛ける条件（前の行の終わりと次の行の開始の差が 0.06 秒未満・間奏の直後でない・行が 0.5 秒より長い・前の行を固定していない）、
    長さの式（部品ごとの長さを、行の長さの 45% と 0.6 秒で頭打ちに、下限 0.12 秒）、つなぎが前の行の退場と今の行の入りを置き換えること、
    前のカットの最後の画と今のカットの画を合成すること（前のカットの最後の画は転換ごとに描く）、進みの端（0 以下は前の画・1 以上は今の画）の守り、
    差し色の細線を画面の短辺に対する割合で持つこと
  - つなぎ 22 本の原理（エッジワイプ・プッシュ・カバー・アンカバー・観音開き・ブラインド・市松・ブロック崩し・短冊ずらし・升目送り・罫線ワイプ・短冊スラム・斜め帯ワイプ・クロックワイプ・アイリス・インク・
    ズームスルー・回転アウト・ホイップパン・タイル崩落・モザイク・キューブ）。名前と長さの目安（0.30〜0.50 秒）を参考にし、描き方は PIL で書き直した。
    uncover・doors の新しい面の拡大は外した。JIZURA の刻みカット・砂嵐カット・まばたき・コーナースイングは取り入れていない
  - 構図の原理 7 つの考え方（面に載せる・マスに収める・画面を区画に割る・1 字を巨大に置く・1 字ずつ散らす・道に沿わせる・版面に流す）と、意匠の名前
    （札・短冊・暖簾・掛け軸・絵馬・荷札・付箋・判子・原稿用紙・方形組・障子・網点の柱・割れ目・ステンシル・輪郭・階段・折れ線・波・渦・輪・吊り・新聞・雑誌・縦目盛り・一覧表など）。
    構図ごとの描き方は PIL で書き直し、意匠の数値（余白・縁・影・格子の太さなど）はこの組み立てで決めた JSON（`layouts/`）。
    JIZURA の構図のうち、動きを持つもの（立体・紙の変形・回転する面）と、ホラーの束の構図、歌詞の記法（ルビ）を要る構図は取り入れていない
  - 字の加工の原理 5 つの考え方（字の縁を重ねる・影を重ねる・面の中を塗りで置き換える・字や行に線と面を添える・行の中で字ごとに静止した変形を掛ける）と、意匠の名前
    （二重の縁・袋文字・点線の縁・ステッカー・硬い影・立体の影・映り込み・縞・斜線・階調・光沢・上下二色・マーカー・下線・取り消し線・箱組み・丸囲み・かぎ括弧・水位・斜体・平体・長体・大小の波・断ち切りなど）。
    描き方は PIL と numpy で書き直し、意匠の数値（縁の太さ・影の段数・縞の間隔・変形の倍率など）はこの組み立てで決めた JSON（`treats/`）。
    JIZURA の字の加工のうち、太らせ・字間は既存の機能（thicken・tracking）で足りるため、虹・金属は色の列を部品に埋め込むことになるため、取り入れていない

  - 入り・保持・退場の動きの原理 15＋15＋3 と、意匠の名前（2026-10-28。`ae/data.json` は version 2、部品 860 の版のうち、前回の 707 から増えた入り 25・保持 14・退場 23 ＝ 62 と、それ以外から計画の例として足した 7 件 ＝ 計 69 を読んだ）：
    入り（語ごとスラム・打鍵→拡大・語ごと回転・手前から語・蝶番おろし・伸び出し・入れ替わり登場・ループ入り・急ブレーキ・押し込み・キー字先行・一字ずつ拡大・下線から立つ・行送りワイプ・
    点から字・ルビから・括弧が開く・打ち直し・間の悪い出現・瞬きの間に・飛び出し・鏡文字・垂直同期・浮かび上がる・爪痕から）、
    退場（語ごと蹴り出し・押し出し退場・一字へ突入・急発進・一語ずつ消灯・詰めて消える・ジャンプカット・積んで落とす・線で消す・点に戻る・改行送り・括弧閉じ・番号に変わる・一字残し・下線へ沈む・
    縦組に折れる・引きずり込み・一字残る・背を向ける・震えて消える・闇に呑まれる・明滅して消える・滴り落ちる）、
    保持（語ごとの拍・逆回転ゆれ・語の波乗り・刻みシフト・拍で傾く・語間の呼吸・一字の鼓動・読み送り・白抜き明滅・字間ステップ・痙攣・見つめる字・遅れる一字・切れかけの灯）。
    計画の例として足した 7 件：入り（分解→集合・一画ずつ）、退場（吸い込み・一点に吸われる・溶ける・ステッカー剥がし・破り捨て）。一画ずつは、JIZURA でも筆順のデータは持たず、字を小片に割って左上から右下へ順に出す作りで、それを格子の小片に書き直した（筆順の動きではない）。
    各部品の時間の使い方（入り・退場の長さの式、語どうしのずらし方、拍の使い方）と、動きの数値（倍率・角度・割合）の組み立てを、PIL と numpy で書き直した。
    原理（語ごとに着地する・列になって動く・線を引いて字が絡む・字を差し替える・窓で切る・多角形の窓・行まるごとの荒い動きなど）と意匠の数値は、この組み立てで決めた JSON（`motions/`）。
    JIZURA の書体・配色・質感の束（スタイル 27）と、この 69 件より前から入っていた部品（前回取り入れた保持・退場の 5 件を含む）は含まない。
    取り入れなかった入り・保持・退場（JIZURA の 286 件のうち 212 件）は、この 69 件に入れる範囲の外として残している（理由と数は計画の実装記録に書いた）

```
MIT License

Copyright (c) 2026 hakoniwa

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 参考にしただけのもの

- LYRIMO（公開ページ https://amfmu49-spec.github.io/lyrimo/ ）：配布されている形に、利用を許す旨のライセンス表示を確認できていません。そのため、**コードは使っていません。**動きの観察から、部品を分けて数える考え方を参考にしただけです。LYRIMO のライセンスとして載せるものはありません。
  （LYRIMO の配信物の中にある「MIT License / Copyright (c) 2026 hakoniwa」の表示は、LYRIMO が取り込んだ JIZURA のものとみられ（配信物に JIZURA 由来のコードが含まれているため）、上の JIZURA の節と同じ内容です。）
