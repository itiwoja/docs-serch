---
title: dispatcher の見積運賃と ledger の請求運賃が 1 銭ずれる（Python の round() と float）
tags: [hb-dispatcher, Python, 端数処理, 金額, 仕様の誤解]
date: 2024-10-15
author: 野口 浩二
---
## 症状
10 月から、dispatcher が出す「見積運賃」と ledger の「請求運賃」が 1 銭ずれる注文がちらほら。距離比例の燃料サーチャージ（距離 × 単価 × 料率）の計算部分。

```
WARN dispatcher.estimate estimate_mismatch ord_01JA2... estimate_minor=48213 ledger_minor=48212 diff=1
```

## 原因
dispatcher（Python）：
```python
surcharge = round(distance_m * rate_sen_per_km / 1000 * fuel_ratio)
```
- Python の `round()` は **銀行丸め（偶数丸め）**。
- でも途中で `/ 1000` と `* fuel_ratio`（float の 0.135 とか）をしているので、float 誤差で .5 ちょうどの判定がブレる。

ledger（Go）は 2024-10 から整数演算の銀行丸め（`DivRoundHalfEven`）。2024-09 までは切り捨てだったので、それまでは dispatcher の round() との差が **もっと頻繁に** 出ていたが、見積は参考値なので誰も気にしていなかった。10 月で「同じ銀行丸めなのに合わない」ことで初めて気づかれた。

## 解決
- float をやめて整数＋`Decimal` で計算し、丸めは 1 回だけ：
```python
from decimal import Decimal, ROUND_HALF_EVEN
ratio_bp = 1350  # 13.5% をベーシスポイントで
raw = Decimal(distance_m) * rate_sen_per_km * ratio_bp / (1000 * 10000)
surcharge_minor = int(raw.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
```
- 燃料料率は ledger と同じく bp（整数）で設定ファイルに持つ（`fuel_ratio: 0.135` → `fuel_ratio_bp: 1350`）。

## 注意
2024-09 以前の請求期間の再計算と突き合わせる場合、ledger は切り捨てなので差が出るのが正しい。
