---
title: ledger のコンテナだけ時刻が 9 時間ずれる（TZ と time.Local）
tags: [hb-ledger, Go, タイムゾーン, Docker, ハマりどころ]
date: 2024-08-02
author: Liang Wei
---
## 症状
PDF 請求書の発行日時が、ローカルでは「2024/08/01 10:00」なのにステージングでは「2024/08/01 01:00」になる。

## 原因
- PDF テンプレートで `inv.IssuedAt.Format("2006/01/02 15:04")` していた。`IssuedAt` は DB から UTC で読まれた `time.Time`。
- ローカルの Mac は TZ=Asia/Tokyo で、ledger の DB ドライバ設定 `loc=Local` のせいで JST に変換されて表示されていた。
- ステージングのコンテナは distroless で TZ 未設定 → UTC のまま出ていた。

つまりローカルの方が「たまたま正しく見えていた」だけ。表示は JST という規約に対して、どちらも明示的に変換していなかった。

## 解決
1. DSN を `loc=UTC` に固定（環境に依存させない）。
2. 表示時に明示的に JST に変換：
```go
inv.IssuedAt.In(clock.JST).Format("2006/01/02 15:04")
```
3. `clock.JST` は `time.LoadLocation` に失敗しない様に `time.FixedZone("JST", 9*60*60)` で定義（distroless には tzdata が無いので LoadLocation が失敗する。`import _ "time/tzdata"` でもよい）。

## Tips
- `time.Local` に依存するコードは golangci-lint の `forbidigo` で `time\.Local` を禁止した。
- 「保存は UTC・表示は JST」の変換ポイントは PDF/CSV/メール本文の 3 か所だけにしている。
