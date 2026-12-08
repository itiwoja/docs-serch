---
title: ヤマネコ便の OAuth トークンが切れて HB-4001 が大量発生
tags: [Tsunagu, ヤマネコ便, 認証, OAuth, 障害対応]
date: 2024-07-03
author: 森下 さくら
---
## 症状
2024-07-02 09:00 JST ちょうどから、ヤマネコ便向けの全リクエストが失敗。

```
code=HB-4001 carrier=yamaneko msg="carrier auth failed" status=401 body={"error":"invalid_token","error_description":"The access token expired"}
```

約 25 分間で 4,100 件失敗。

## 原因
- ヤマネコ便のアクセストークンは有効期限 24 時間。Tsunagu は期限の 5 分前にリフレッシュするジョブ（`token-refresher`）を持っている。
- 7/1 のデプロイで token-refresher の CronJob の `schedule` が `*/5 * * * *` → `0 */6 * * *`（6時間ごと）に誤って変更されていた（別 CronJob の設定をコピペした）。
- トークンの発行時刻が 7/1 09:00 JST だったので、7/2 09:00 に失効。次の実行（09:00 ちょうど）は失効と同時刻でレースして失敗、その次は 15:00…という状態。

## 解決
1. 手動リフレッシュ：
```
kubectl -n tsunagu create job --from=cronjob/token-refresher token-refresh-manual-0702
```
2. CronJob を `*/5 * * * *` に戻す。
3. 失敗分は Tsunagu の再送キューから再投入（集荷依頼は clientRef で重複チェックしてから）。

## 再発防止
- 401 を受けたら、その場で 1 回だけリフレッシュ → リトライするよう client に組み込んだ（refresher が死んでも自己回復する）。
- トークン残り有効期限を `tsunagu_carrier_token_ttl_seconds` で出して、1 時間を切ったらアラート。
