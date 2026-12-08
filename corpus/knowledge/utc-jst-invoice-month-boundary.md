---
title: 月末 23 時台の注文が翌月の請求に入る / 入らない問題
tags: [hb-ledger, hb-api, タイムゾーン, UTC, JST, 請求]
date: 2024-02-07
author: 佐伯 遼
---
## 症状
荷主から「1/31 23:30 に出した注文が 1 月分の請求書に載っていない。2 月分に載っている」と問い合わせ。逆に、2/1 08:00 頃の注文が 1 月分に入っているケースも見つかった。

## 原因
ledger の集計 SQL がこうなっていた：

```sql
WHERE o.delivered_at >= '2024-01-01' AND o.delivered_at < '2024-02-01'
```

`delivered_at` は UTC で保存しているので、これだと **UTC の月** で区切ってしまう。JST の 2/1 00:00〜08:59 は UTC では 1/31 15:00〜23:59 なので、1 月分に入っていた。請求月は JST の暦月で区切る契約なので 9 時間ずれていたことになる。

ちなみに最初の問い合わせの「1/31 23:30 の注文」は、配達完了が 2/1 JST だったので 2 月分で正しい（請求月は注文日時ではなく配達完了日時で決まる）。2/1 08:00 の方が本物のバグだった。

## 解決
期間境界を JST で計算してから UTC に変換して渡す。

```go
loc := clock.JST // time.LoadLocation("Asia/Tokyo")
startJST := time.Date(2024, 1, 1, 0, 0, 0, 0, loc)
start := startJST.UTC()               // 2023-12-31T15:00:00Z
end := startJST.AddDate(0, 1, 0).UTC() // 2024-01-31T15:00:00Z（JST 上で AddDate してから UTC に）
```

SQL 側でやるなら：
```sql
WHERE o.delivered_at >= ('2024-01-01 00:00' AT TIME ZONE 'Asia/Tokyo')
  AND o.delivered_at <  ('2024-02-01 00:00' AT TIME ZONE 'Asia/Tokyo')
```

## 再発防止
- 請求期間は `period_start` / `period_end` を UTC で invoices に持たせ、集計はそれを使う（期間を SQL にリテラルで書かない）。
- 請求月の判定基準は「配達完了日時（delivered_at）の JST 日付」。注文日時ではない。
