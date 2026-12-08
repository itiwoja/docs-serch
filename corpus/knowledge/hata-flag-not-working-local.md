---
title: Hata のフラグがローカルで効かない
tags: [Hata, フィーチャーフラグ, ローカル開発, ハマりどころ]
date: 2024-06-03
author: 長谷部 健
---
## 症状
ローカルで `new-routing-v2` を ON にしたつもりなのに、`hata.isEnabled('new-routing-v2', ctx)` がずっと false。

ログにはこれだけ出てる：
```
[hata] mode=remote endpoint=https://hata.stg.internal.minamo.dev fallback=false
[hata] flag "new-routing-v2" not found in snapshot, returning default(false)
```

## 原因
2つ重なってた。

1. `.env.local` に `HATA_MODE=local` を書いてなかった。Hata SDK は未指定だと remote モードになり、ステージングの Hata サーバーを見に行く（VPN 切ってると取れなくて全部 default）。
2. ローカル上書きファイルの名前を `.hata.json` にしていた。正しくは **`.hata.local.json`**（リポジトリルート直下）。

## 解決
```
# .env.local
HATA_MODE=local
```

```json
// .hata.local.json
{
  "new-routing-v2": true,
  "ledger-bankers-rounding": { "enabled": true, "segments": ["shp_*"] }
}
```

それでも効かない場合：SDK は 30 秒ごとにファイルをポーリングしてるので、書き換え直後は最大 30 秒待つ。待てないなら `HATA_POLL_INTERVAL_MS=1000`。

## 注意
`.hata.local.json` は .gitignore 済み。

【2024-08 追記】ステージングで効かない件は別原因（セグメント条件）だった。「Hata ステージングで一部の荷主だけフラグが効かない」を見てください。
