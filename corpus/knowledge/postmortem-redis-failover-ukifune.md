---
title: 【ポストモーテム】Redis フェイルオーバー後に Ukifune の consumer が復帰しなかった（2024-09-12）
tags: [Ukifune, Redis, ポストモーテム, 障害対応, hb-dispatcher, hb-ledger]
date: 2024-09-17
author: 高瀬 美咲
---
## 概要
- 発生：2024-09-12 14:21 JST（05:21 UTC）
- 復旧：2024-09-12 15:08 JST
- 影響：配車確定が 47 分遅延（約 3,900 注文）。請求書生成も遅延。データ消失なし。

## 症状
Redis（ElastiCache）のプライマリでハードウェア障害 → 自動フェイルオーバー。hb-api の publish はすぐ復帰したが、dispatcher と ledger の consumer は止まったまま。ログ：

```
2024-09-12T05:21:44Z ERROR ukifune.consumer HB-5001 connection lost: READONLY You can't write against a read only replica.
2024-09-12T05:21:45Z ERROR ukifune.consumer HB-5001 connection lost: READONLY You can't write against a read only replica.
... (以降 1 秒ごとに同じログ)
```

## 原因
- consumer は XREADGROUP（書き込み扱い）を発行する。フェイルオーバー直後、DNS が新プライマリを指すまでの間に、旧プライマリ（降格してレプリカになった）に繋ぎ直してしまった。
- Python/Go の Ukifune クライアントは「接続断」では再接続するが、「READONLY エラー」は接続が生きているので再接続しない実装だった。TCP 接続を張ったまま READONLY を受け続けた。
- hb-api（TS クライアント）は ioredis の `reconnectOnError` で READONLY 時に再接続する設定があったので無事だった。

## 解決（対応）
- 15:02 原因特定、dispatcher と ledger の Pod を rollout restart → 15:08 復旧。

## 再発防止
- Python/Go クライアントに「READONLY を受けたら接続を破棄して DNS 再解決」を実装（ukifune-py 2.4.1、ukifune-go 2.3.2）。
- HB-5001 が 60 秒以上継続したらページング（それまではSlack通知のみだった）。
- 四半期ごとに ElastiCache のフェイルオーバー試験をステージングで実施。
