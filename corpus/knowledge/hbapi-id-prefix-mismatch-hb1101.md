---
title: HB-1101 invalid id prefix — drv_ と veh_ を取り違えたリクエスト
tags: [hb-api, ID, ULID, バリデーション, HB-1101]
date: 2024-05-02
author: 佐伯 遼
---
## 症状
荷主の自社配送部門（自社便モード）から、ドライバー割当 API でエラーになると連絡。

```
PUT /v2/orders/ord_01HWX.../assignment
{"driverId":"veh_01HWV3Q8...","vehicleId":"drv_01HWT0P5..."}

400 {"error":{"code":"HB-1101","message":"invalid id prefix: driverId expects 'drv_' but got 'veh_'"}}
```

## 原因
単純に driverId と vehicleId が逆。荷主側の画面で列が入れ替わっていた。

ただ、こちらにも反省点があって、v1 では ID に接頭辞がなく（素の ULID）、v1 から移行中の荷主は「ID なんてどれも同じ 26 文字」と思っている。v2 では全 ID に接頭辞が必須で、hb-api は接頭辞を検証する。

| 接頭辞 | 対象 |
|---|---|
| `ord_` | 注文 |
| `drv_` | ドライバー |
| `shp_` | 荷主 |
| `inv_` | 請求書 |
| `veh_` | 車両 |

## 解決
- 荷主に案内して修正してもらった。
- エラーメッセージに「期待している接頭辞」と「受け取った接頭辞」を両方出すように改善（上のメッセージは改善後）。以前は `"invalid id"` だけだった。

## v1 の ID を v2 で使いたい場合
v1 の素の ULID は、対応する接頭辞を付けるだけで v2 でも使える（ULID 部分は共通）。
```
v1: 01HWT0P5K3N8Q2R6S9V1X4Y7Z0
v2: drv_01HWT0P5K3N8Q2R6S9V1X4Y7Z0
```
大文字小文字：接頭辞は小文字、ULID 部分は大文字が正規形。受け付け時は ULID 部分の大小を無視するが、レスポンスは正規形で返す。

## 補足
HB-1101 と HB-1011 は別物（1011 は冪等キーの形式不正。キーは 1〜255 文字の ASCII 印字可能文字）。
