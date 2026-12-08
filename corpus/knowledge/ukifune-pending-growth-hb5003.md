---
title: Ukifune の pending が増え続ける（HB-5003）— consumer が死んだまま ACK されない
tags: [Ukifune, Redis Streams, 障害対応, XAUTOCLAIM]
date: 2024-06-11
author: 高瀬 美咲
---
## 症状
`uf:invoice.requested` の pending entries list (PEL) が 6/10 夜から単調増加。朝にはアラート：

```
[ALERT] ukifune_pending_entries{stream="uf:invoice.requested",group="cg:ledger"} = 12043 (> 5000)
code=HB-5003 msg="pending entries over threshold"
```

ledger 自体は動いていて、新しいメッセージは処理されている。

## 原因
- ledger の Pod が OOMKill → 再起動するたびに consumer 名が変わる（`ledger-<pod-name>`）。
- 死んだ consumer に配られていたメッセージは PEL に残り、誰も拾わない。
- Ukifune の Go クライアントには XAUTOCLAIM による回収ループがあるが、ledger は古い v1.8 クライアントのままで回収ループが無かった。

## 解決
1. 応急：手動で回収
```
hbctl ukifune claim --stream uf:invoice.requested --group cg:ledger --min-idle 5m --to ledger-recover
```
2. ledger の Ukifune クライアントを v2.3 に更新。`ReclaimInterval: 30 * time.Second, MinIdle: 2 * time.Minute`。
3. 死んだ consumer を掃除（XGROUP DELCONSUMER）するのも `hbctl ukifune gc-consumers` で可能。

## 注意
回収したメッセージは **2 回目の処理** になりうる。ledger の `invoice.requested` ハンドラは inv_ の存在チェックで冪等になっているので OK だったが、冪等じゃないハンドラで同じことをすると二重処理になる。

【2024-08 追記】`uf:charge.created` ハンドラが冪等でなかったために実際に二重計上が起きた（2024-08 二重請求ポストモーテム）。

OOMKill の原因は別途「ledger 月次締めのメモリ」で対応。
