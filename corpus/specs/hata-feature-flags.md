# Hata：フィーチャーフラグ基盤

## Hata の概要
Hata は社内のフィーチャーフラグ基盤で、管理画面（`https://hata.internal.minamo-lt.jp`）、評価サーバー `hata-server`、各言語の SDK からなる。SDK は起動時と `HATA_REFRESH_SEC`（既定 30 秒）ごとにフラグ定義を取得してメモリに持ち、評価はローカルで行う（評価ごとの通信はない）。SDK の認証には環境ごとの `HATA_SDK_KEY` を使う。フラグ定義の変更は監査ログ（`hata_audit`）に残る。

## フラグの命名規約
フラグ名は `<サービス>.<領域>.<機能>` の3階層以上で、小文字のスネークケースをドットで区切る。

- 良い例：`ledger.rounding.bankers`、`api.v1.sunset_block`、`tsunagu.carrier.yamaneko.paused`
- 悪い例：`bankersRounding`（サービス名がない）、`ledger-rounding-bankers`（区切りがハイフン）、`ledger.new_feature`（何の機能か分からない）

サービス部分は `api` / `dispatcher` / `ledger` / `tsunagu` / `ukifune` / `kura` / `web` のいずれか。`hb-api` のように `hb-` を付けない。命名違反は管理画面での作成時に拒否される。

## フラグの種類
| 種類 | 用途 | 期限 |
|---|---|---|
| `release` | 新機能の段階公開 | 作成から 90 日以内に削除 |
| `ops` | 運用上の切替（停止スイッチなど） | 無期限 |
| `experiment` | A/B テスト | 60 日 |
| `permission` | 荷主ごとの機能開放 | 無期限 |

`release` フラグが期限を過ぎると、毎週月曜に作成者へ Slack で催促が届く。`ledger.rounding.bankers` は `release` で作られたが、2024-11 に全適用済みで削除待ちになっている。

## ターゲティング
評価のコンテキストには `tenant`（`shp_` ID）、`env`、`service`、`depot_id`、`carrier` を渡せる。ルールは上から順に評価し、最初に一致したものを使う。割合による段階公開は `tenant` のハッシュ（MurmurHash3）で決めるので、同じ荷主には常に同じ結果になる。

```ts
const on = hata.isEnabled('dispatcher.solver.ortools_v9', {
  tenant: order.shipperId, service: 'dispatcher', depot_id: plan.depotId,
});
```

## 既定値とフェイルセーフ
SDK の呼び出しには必ずコード側の既定値を書く（`hata.isEnabled(name, ctx, { default: false })`）。`hata-server` に接続できない場合、SDK は最後に取得した定義を使い続ける。起動時から一度も取得できていない場合はコード側の既定値を使い、警告 `HATA_STALE_DEFINITIONS` を出す。定義が `HATA_MAX_STALENESS_SEC`（既定 600）より古くなると、メトリクス `hata_definitions_age_seconds` でアラートが出る。`HATA_REFRESH_SEC` と `HATA_MAX_STALENESS_SEC` は役割が違うので取り違えないこと。

## 変更の手順と承認
本番環境のフラグ変更には、`ops` と `permission` 以外は2人の承認が必要。`ledger.*` のフラグは月末の締め凍結期間中に変更できない（Hata 側でロックされる）。緊急停止用の `ops` フラグ（`tsunagu.carrier.*.paused`、`api.orders.write_disabled` など）はオンコール担当が1人で切り替えてよいが、変更後に `#hb-incident` へ報告する。

## 主なフラグ一覧
| フラグ | 種類 | 説明 |
|---|---|---|
| `api.v1.sunset_block` | permission | v1 を 410 で拒否（HB-1015） |
| `api.orders.write_disabled` | ops | 注文の書き込みを一時停止（503） |
| `dispatcher.solver.ortools_v9` | release | OR-Tools 9.10 を使う |
| `dispatcher.break.strict_mode` | ops | 休憩規則の厳格適用 |
| `ledger.rounding.bankers` | release | 銀行丸め（全適用済み） |
| `tsunagu.carrier.yamaneko.paused` | ops | ヤマネコ便連携の一時停止 |
| `tsunagu.carrier.saikai.paused` | ops | 西海運輸連携の一時停止 |
| `ukifune.consumer.strict_schema` | ops | スキーマ不一致を即 DLQ |

## テストでの扱い
テストでは Hata に接続しない。TypeScript は `@minamo/hata/testing` の `fakeHata({ 'api.v1.sunset_block': true })`、Python は `hata.testing.override_flags(...)` コンテキストマネージャー、Go は `hatatest.New(map[string]bool{...})` を使う。テスト内でフラグ定義のない名前を評価すると例外になる（実際の SDK は既定値を返すので挙動が違う点に注意）。
