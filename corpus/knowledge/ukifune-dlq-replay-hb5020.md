---
title: Ukifune の DLQ（HB-5020）に落ちたメッセージの調べ方と再投入
tags: [Ukifune, DLQ, 運用, hbctl, HB-5020]
date: 2024-05-21
author: 野口 浩二
---
## 症状
こういうログが出たら DLQ 行き：

```
level=warn svc=ukifune code=HB-5020 msg="message moved to dead letter" stream=uf:shipment.updated id=1716258401123-0 group=cg:tsunagu deliveries=5 last_error="HB-4010 carrier request timed out after 15000ms"
```

## 原因（仕組み）
- Ukifune は同じメッセージの配信回数（delivery count）が `maxDeliveries`（デフォルト 5）に達すると、`<stream>:dlq`（例 `uf:shipment.updated:dlq`）に移して元のストリームでは ACK する。
- HB-5020 自体は原因ではなく「DLQ に移した」という結果。本当の原因は `last_error` を見る。

## 解決（手順）
1. 中身を見る
```
hbctl ukifune dlq ls --stream uf:shipment.updated --limit 20
hbctl ukifune dlq show --stream uf:shipment.updated --id 1716258401123-0
```
2. 原因を直す（今回はヤマネコ便のタイムアウト → 22 時台の件）
3. 再投入
```
hbctl ukifune dlq replay --stream uf:shipment.updated --since 2024-05-20T13:00:00Z --until 2024-05-20T14:00:00Z --dry-run
hbctl ukifune dlq replay --stream uf:shipment.updated --since 2024-05-20T13:00:00Z --until 2024-05-20T14:00:00Z
```
`--since/--until` は UTC。JST で指定したい場合は `+09:00` 付きで書く（`2024-05-20T22:00:00+09:00`）。

## 注意
- replay は元ストリームに **新しいメッセージ ID** で XADD し直す。consumer 側が冪等でないと二重処理になる。
- DLQ の保持期間は 14 日。それ以上前のものは消えている。
- `--group` を付けると特定のグループにだけ再配信（内部的には専用の replay ストリーム経由）。
