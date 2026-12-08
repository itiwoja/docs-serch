---
title: 銀行丸めの実装で math.RoundToEven を使ったら負の値と大きな値でずれた
tags: [hb-ledger, Go, 端数処理, 銀行丸め, 実装]
date: 2024-09-19
author: 大槻 拓海
---
## 症状
2024-10 の銀行丸め切り替えに向けた実装中、プロパティテストが落ちる。

```
--- FAIL: TestRoundHalfEven_Property (0.21s)
    money_test.go:88: input=900719925474099350 (num) / 10 (den): got 90071992547409936 want 90071992547409935
```

## 原因
最初の実装は `math.RoundToEven(float64(n) / float64(d))` だった。float64 は 2^53 を超えると整数を正確に表せないので、巨大な値（集計用の中間値）でずれる。そもそも金額を float にするのは規約違反（金額は整数の銭、float 禁止）。

## 解決
`internal/money` に整数だけで書いた `DivRoundHalfEven` を追加：

```go
// DivRoundHalfEven は n/d を銀行丸めする。d > 0 前提。
func DivRoundHalfEven(n, d int64) int64 {
	q, r := n/d, n%d
	if r < 0 { // Go の % は被除数の符号に従う
		q, r = q-1, r+d
	}
	twice := 2 * r
	switch {
	case twice > d:
		return q + 1
	case twice < d:
		return q
	default: // ちょうど .5
		if q%2 != 0 {
			return q + 1
		}
		return q
	}
}
```

税計算は `DivRoundHalfEven(amount*rateBp, 10000)`（税率はベーシスポイント。10% = 1000）。

テストケース（抜粋）：
- 25 / 10 → 2、35 / 10 → 4、-25 / 10 → -2
- 33333 * 1000 / 10000 = 3333.3 → 3333

## 補足
`math/big` 版も書いたがベンチで 8 倍遅かったので不採用。オーバーフロー対策で amount * rateBp が int64 を超えないこと（請求1件あたり 9.2e14 銭 = 9.2兆円未満）を前提にしている。
