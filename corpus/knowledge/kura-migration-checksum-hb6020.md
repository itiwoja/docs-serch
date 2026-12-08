---
title: kura migrate で HB-6020 checksum mismatch（Windows で改行が CRLF になってた）
tags: [kura, マイグレーション, HB-6020, 開発環境]
date: 2024-02-15
author: 森下 さくら
---
## 症状
ステージングへのデプロイで migration ジョブが失敗。

```
$ kura migrate up
KuraMigrationError: HB-6020 checksum mismatch for 20240208_add_vehicle_capacity_kg.sql
  recorded: 3f1c9a0e...  (applied 2024-02-09T02:14:33Z)
  current:  b72d44e1...
Refusing to continue. If the change is intentional, run `kura migrate repair`.
```

内容は 1 文字も変えてない（はず）。

## 原因
新しく入った業務委託の方が Windows で作業していて、git の `core.autocrlf=true` で該当ファイルをチェックアウト→何かのついでに保存→ CRLF でコミットされていた。kura はファイルのバイト列で SHA-256 を取るので、改行コードが変わるだけで別物扱い。

## 解決
1. ファイルを LF に戻してコミット（内容はステージングに適用済みのものと同一）。
2. `.gitattributes` を追加：
```
migrations/*.sql text eol=lf
```
3. CI に `kura migrate verify` を追加（適用済み checksum とリポジトリのファイルを突合し、不一致なら PR を落とす）。

## やってはいけないこと
`kura migrate repair` は記録済み checksum を今のファイルで上書きするだけ。中身が本当に変わっている場合、本番とステージングでスキーマがずれたまま気づけなくなる。使うときは DBA（長谷部さん）に確認。

## 似たエラー
- HB-6021：migration のファイルが消えている（適用済みなのにリポジトリに無い）
- HB-6020：あるけど中身（バイト列）が違う
