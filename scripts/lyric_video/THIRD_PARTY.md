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
