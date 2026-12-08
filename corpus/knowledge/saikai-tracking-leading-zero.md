---
title: 西海運輸の伝票番号の先頭ゼロが落ちて追跡できない（HB-4031）
tags: [Tsunagu, 西海運輸, 伝票番号, HB-4031]
date: 2024-06-26
author: 高瀬 美咲
---
## 症状
西海運輸の追跡ステータスが一部の荷物だけ更新されない。Tsunagu のログ：

```
code=HB-4031 carrier=saikai msg="invalid tracking number format" trackingNo="12345678901" expected=/^\d{12}$/
```

## 原因
西海運輸の伝票番号は **12 桁固定で先頭ゼロあり**（例 `012345678901`）。西海運輸のレスポンス XML から伝票番号を取り出すところで、xml2js の `parseNumbers: true` を有効にしていたため、数値として解釈されて先頭ゼロが落ちていた。

2024-06-24 のリファクタで、重量（kg）を数値で受けたくて全体に `parseNumbers` を付けたのが発端。

## 解決
- `parseNumbers` を外し、重量など数値が必要なフィールドだけ個別にパースする。
- 既に壊れて保存された trackingNo（11 桁以下）は `padStart(12, '0')` で補正する migration を実行（Tsunagu の DB、`shipments.carrier_tracking_no`、413 件）。

```sql
UPDATE shipments
SET carrier_tracking_no = LPAD(carrier_tracking_no, 12, '0')
WHERE carrier = 'saikai' AND LENGTH(carrier_tracking_no) < 12;
```

## 似たエラーコードに注意
- HB-4031：伝票番号のフォーマット不正（こちら）
- HB-4013：西海運輸のメンテナンス中（503）
- HB-4011：文字コード起因の不正文字
