---
title: Ukifune consumer 起動時に HB-5002 NOGROUP で落ちる
tags: [Ukifune, Redis Streams, ローカル開発, HB-5002]
date: 2024-03-12
author: 大槻 拓海
---
## 症状
ローカルで `docker compose up` して dispatcher を起動すると即死。

```
ukifune.consumer.UkifuneError: HB-5002 consumer group does not exist: stream=uf:order.created group=cg:dispatcher
  caused by: redis.exceptions.ResponseError: NOGROUP No such key 'uf:order.created' or consumer group 'cg:dispatcher' in XREADGROUP with GROUP option
```

## 原因
Ukifune のストリームとコンシューマグループは、本番・ステージングでは `ukifune-provisioner` が `streams.yaml` から作る。ローカルの Redis は空なので、グループが存在しない。

ちなみに `docker compose down -v` で Redis のボリュームごと消したときも同じことになる。

## 解決
ローカルではプロビジョナを一度流す：

```
hbctl ukifune provision --env local
# or
docker compose run --rm ukifune-provisioner
```

`streams.yaml` に定義が無いストリームを使いたいときは、先に yaml に追加すること。Ukifune クライアントの `autoCreateGroup` オプションもあるが、**本番では false 固定**（勝手にグループを作ると `$` から読み始めてしまい、過去メッセージを取りこぼす事故が 2023 年にあった）。

```python
consumer = UkifuneConsumer(stream="uf:order.created", group="cg:dispatcher",
                           auto_create_group=os.getenv("HB_ENV") == "local")
```

## 補足
HB-5002 と HB-5020 は別物。5020 は DLQ に送られたことを示すエラー（下流で処理失敗）。
