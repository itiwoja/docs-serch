---
title: 北斗の Webhook の配達完了時刻が 9 時間未来になる
tags: [Tsunagu, 北斗エクスプレス, タイムゾーン, 運送会社APIの癖]
date: 2024-09-02
author: 森下 さくら
---
## 症状
北斗エクスプレス経由の注文だけ、管理画面の「配達完了」が未来の時刻になっている。例えば実際は 14:05 に配達されたのに 23:05 と表示。

DB を見ると：
```
ord_01J6Z...  delivered_at = 2024-08-30 14:05:00+00   -- 本来は 05:05:00+00 のはず
```

## 原因
北斗の Webhook ペイロード：
```json
{ "trackingNo": "HX2408300012", "status": "DELIVERED", "deliveredAt": "2024-08-30T14:05:00" }
```

`deliveredAt` に **タイムゾーンが付いていない**。北斗のドキュメントでは「日本時間」と書いてある。Tsunagu は `new Date('2024-08-30T14:05:00')` でパースしていたが、Node は TZ なしの日時文字列を **ローカル時刻** として解釈し、Pod の TZ が UTC なので UTC 14:05 として保存された → 表示で JST に直して 23:05。

（ヤマネコ便は `+09:00` 付き、西海運輸は `YYYYMMDDHHmmss` 形式の JST で、これも TZ なし。）

## 解決
キャリアアダプタ層で、TZ なし日時は明示的に JST として解釈して UTC に変換する。

```ts
import { parseCarrierLocal } from '../time';
// parseCarrierLocal('2024-08-30T14:05:00', 'Asia/Tokyo') -> 2024-08-30T05:05:00.000Z
const deliveredAt = parseCarrierLocal(payload.deliveredAt, 'Asia/Tokyo');
```

`new Date(string)` は Tsunagu で lint 禁止にした。

## 影響データ補正
2024-08-01 以降の北斗経由 2,317 件について `delivered_at - interval '9 hours'`。8 月の請求月判定（JST 暦月）に影響したのは月末の 6 件のみで、ledger 側で 8 月分下書きを rebuild した（確定前だったので赤伝不要）。
