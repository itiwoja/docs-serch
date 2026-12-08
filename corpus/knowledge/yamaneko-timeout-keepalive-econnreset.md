---
title: ヤマネコ便 API が日中ランダムに応答が返らない → keep-alive のソケット再利用
tags: [Tsunagu, ヤマネコ便, Node, keep-alive, HB-4010]
date: 2024-05-16
author: 大槻 拓海
---
## 症状
22 時台の件とは別で、日中に 1 時間 3〜5 件ほど HB-4010 が出る。応答が返らないまま 15 秒待ってタイムアウト、たまに ECONNRESET。

```
code=HB-4010 carrier=yamaneko op=tracking.get msg="carrier request timed out after 15000ms"
code=HB-4010 carrier=yamaneko op=tracking.get cause="read ECONNRESET"
```

リクエストのアクセスログを見ると、失敗したのは全部「前回の通信から 55〜65 秒空いた後の最初のリクエスト」。

## 原因
ヤマネコ便の LB は idle timeout が 60 秒。Tsunagu の undici Agent は `keepAliveTimeout` がデフォルト 4 秒だが、Tsunagu 側で `keepAliveTimeout: 120_000` に伸ばしていた（2023 年に北斗エクスプレス向けの性能改善で全キャリア共通にしてしまった）。

その結果、相手がもう閉じたソケットに書き込み → 応答なし or RST。

## 解決
キャリアごとに Agent を分けて、ヤマネコ便は相手より短くする。

```ts
// tsunagu/src/carriers/yamaneko/client.ts
const agent = new Agent({
  keepAliveTimeout: 50_000,   // 相手の 60s より短く
  keepAliveMaxTimeout: 50_000,
  connections: 32,
});
```

あわせて GET 系（tracking.get）は冪等なので ECONNRESET 時に 1 回だけ即リトライ。POST（pickup.create）は勝手にリトライしない（二重集荷になる）。

## メモ
北斗は idle 300 秒、西海運輸は 30 秒（！）。`carriers/*.yaml` に `idleTimeoutMs` として記録した。
