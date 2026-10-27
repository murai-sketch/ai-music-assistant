# THIRD_PARTY

`scripts/lyric_video/` の文字アニメーション（キネティックタイポグラフィ）は、次の2つの MIT ライセンスのプロジェクトの考え方を参考にしています。
どちらも、コードをそのまま貼ったのではなく、考え方を Python と PIL に書き直して取り入れたものです。
MIT ライセンスの条件に従い、著作権表示と許諾文を下に置きます。

## LYRIMO

- 版：v3.6.3
- 公開ページ：https://amfmu49-spec.github.io/lyrimo/
- ソース：https://github.com/amfmu49-spec/lyric-motion-app
- ライセンスの所在：アプリ内の「ライセンス情報」（GitHub のリポジトリには LICENSE ファイルがありません）
- 取り入れたもの：
  - 部品を群に分け、名前・向く気分・重み・状態を1か所の表に持つ構え（`kinetic_parts.py`）
  - 場面と場面のつなぎを「前の場面の終わりの絵」と「今の絵」の2枚から作る考え方（今後の追加分。取り込み済みのコードはまだありません）
  - 部品の原理の分類（同じ原理の意匠違いを部品として数えない）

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

## JIZURA

- 提供元：https://github.com/852wa/JIZURA （MIT）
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
