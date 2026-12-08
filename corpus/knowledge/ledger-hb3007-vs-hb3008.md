---
title: HB-3007 と HB-3008 の違い（どっちも「合わない」系）
tags: [hb-ledger, エラーコード, 端数処理]
date: 2024-10-21
author: 佐伯 遼
---
## 症状
オンコールで「HB-300x の金額不一致が出てます」と言われて HB-3008 の手順（調整行）を流したら、実は HB-3007 で何も直らなかった。

```
code=HB-3007 msg="rounding mode mismatch" invoice=inv_01JA7T2K... expected=BANKERS actual=TRUNCATE
code=HB-3008 msg="invoice total mismatch" invoice=inv_01J04A9X... header_total=1234567 lines_total=1234566 diff=1
```

## 原因
番号が隣なのでよく混同されるが別物：

- **HB-3007 rounding mode mismatch**：請求書の `rounding_mode` と、請求期間から決まるべき丸めモードが一致しない。今回は、切り替えリリース（ledger v2.17.0、10/3 デプロイ）より前の 10/1〜10/2 に作られた 10 月分の下書きが、旧ロジック（Hata フラグ `ledger-bankers-rounding` が OFF の荷主は TRUNCATE）で作られていたのが原因。
- **HB-3008 invoice total mismatch**：ヘッダと明細の合計の差。2024-09 以前（切り捨て）の請求書で起きる。

## 解決
HB-3007 は下書きを作り直す：
```
go run ./cmd/ledgerctl invoice rebuild --invoice inv_01JA7T2K... --reason "HB-3007 rounding mode"
```
rebuild は下書き（DRAFT）のみ可能。確定済みのものは HB-3012 で拒否されるので、赤伝（クレジットノート）で対応する。

## 覚え方
- 3007 = 「モード」が違う
- 3008 = 「合計」が違う
- 3012 = 「確定済み」なので触れない
