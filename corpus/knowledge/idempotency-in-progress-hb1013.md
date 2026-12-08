---
title: HB-1013（冪等キー処理中）を受けたらどうリトライするか
tags: [hb-api, 冪等キー, リトライ, HB-1013, Tsunagu]
date: 2024-08-26
author: 長谷部 健
---
## 症状
Tsunagu から hb-api に集荷結果を書き戻す処理で、ときどき以下が出てジョブが失敗扱いになっていた。

```
409 {"error":{"code":"HB-1013","message":"Request with this idempotency key is still in progress","retryAfterMs":500}}
```

## 原因
Tsunagu のリトライ設定が「レスポンスが返らなかったら 3 秒で切ってすぐ再送」になっていた。hb-api 側は最初のリクエストをまだ処理中（ヤマネコ便の応答待ちで 5 秒くらいかかることがある）なので、同じキーの 2 回目は HB-1013 になる。

HB-1012（キー再利用でボディ違い）と違い、HB-1013 は **待てば成功する** 種類の 409。

## 解決
- クライアント側の timeout を 3s → 10s に延長
- HB-1013 のときは `retryAfterMs`（なければ `Retry-After` ヘッダ）だけ待って**同じキー・同じボディで**再送する
```ts
if (err.code === 'HB-1013') {
  await sleep(err.retryAfterMs ?? 500);
  return send(sameKey, sameBody); // キーを変えないこと！
}
```
- キーを変えて再送すると二重登録になる（まさに 2024-08 の二重請求インシデントの直接原因。ポストモーテム参照）

## メモ
処理中ロックは 60 秒で自動解除される。hb-api がリクエスト処理中に落ちた場合、60 秒間は HB-1013 が返り続け、その後は新規扱いで再実行される。
