---
title: ledger-bankers-rounding フラグは削除済み（2024-10 以降、Hata で丸めを切り替える手順は無効）
tags: [Hata, hb-ledger, 端数処理, フィーチャーフラグ, 仕様変更]
date: 2024-11-12
author: Liang Wei
---
## 症状
Someone followed the old runbook "銀行丸めを荷主単位で先行適用する" and tried to turn on `ledger-bankers-rounding` for a shipper in Hata. 管理画面ではフラグが見つからず、ローカルの `.hata.local.json` に書いても何も変わらない。

ledger 起動時のログ：
```
level=warn svc=hb-ledger msg="unknown hata flag in local override, ignored" flag=ledger-bankers-rounding
```

## 原因
- 2024-06〜09 は、銀行丸めを開発・検証するために Hata フラグ `ledger-bankers-rounding` を使っていた（セグメント `shp_*` 単位）。本番で ON にしていたのは社内テスト用の荷主アカウントだけで、実際の荷主の請求は 2024-09 分まですべて切り捨て。
- 2024-10 の本番切り替えで、丸めモードは **請求期間の開始日で自動決定**（2024-10-01 JST 以降 → BANKERS、それ以前 → TRUNCATE）に変わった。フラグは 10/15 に Hata から削除、コードからも削除（ledger v2.18.0）。
- 古い runbook と、6 月に書かれた「Hata のフラグがローカルで効かない」ナレッジの例（`.hata.local.json` に ledger-bankers-rounding が書いてある）がそのまま残っていた。

## 解決
- 何もしなくてよい。丸めモードを荷主単位で切り替える手段は今は無い。
- 先行適用期間の名残で TRUNCATE/BANKERS が期間と食い違っている下書きは HB-3007 になる → `ledgerctl invoice rebuild` で作り直す（10 月のナレッジ参照）。
- runbook の該当章を削除。`.hata.local.json` の例も消すようお願いした。

## まとめ（時系列）
| 時期 | 丸めの決まり方 |
|---|---|
| 〜2024-05 | 全部切り捨て |
| 2024-06〜09 | 切り捨て。Hata フラグ ON のテスト用荷主・ステージングだけ銀行丸め（検証用） |
| 2024-10〜 | 請求期間で自動決定。フラグ無し |
