# kura：社内ORMの使い方とマイグレーション規約

## kura の概要
kura は hb-api・Tsunagu・社内ツールで使う TypeScript の社内ORMで、PostgreSQL 15 専用。パッケージ名は `@minamo/kura`。テーブル定義からの型生成、クエリビルダー、トランザクション、マイグレーションを提供する。Python の hb-dispatcher は SQLAlchemy、Go の hb-ledger は sqlc を使っており、kura は使わない。ただしマイグレーションは全サービス共通で kura の仕組みで管理する（スキーマの単一管理のため）。

## 接続プールの設定
| 設定キー | 既定値 | 説明 |
|---|---|---|
| `KURA_DATABASE_URL` | なし | プライマリの接続文字列 |
| `KURA_REPLICA_URL` | なし | リードレプリカ。未設定ならプライマリを使う |
| `KURA_POOL_MAX` | 20 | Pod あたりの最大接続数 |
| `KURA_POOL_ACQUIRE_TIMEOUT_MS` | 5000 | 接続取得の待ち時間上限 |
| `KURA_POOL_IDLE_TIMEOUT_MS` | 30000 | アイドル接続を閉じるまで |
| `KURA_TX_TIMEOUT_MS` | 10000 | トランザクション全体の上限 |
| `KURA_REPLICA_MAX_LAG_MS` | 3000 | これを超える遅延でプライマリへ切替 |

接続取得が `KURA_POOL_ACQUIRE_TIMEOUT_MS` を超えると HB-6001（pool exhausted）。`KURA_POOL_MAX` と `KURA_POOL_MAX_CONNECTIONS`（pgbouncer 側の設定名）を混同しないこと。

## モデル定義とクエリ
モデルは `src/db/models/*.ts` に `defineTable` で書く。金額カラムは `sen()` 型を使う。これは PostgreSQL の `bigint` に対応し、TypeScript では `bigint` になる。`numeric` や `double precision` を金額に使うと、`kura lint` が `KURA-L003: money column must use sen()` でエラーにする。

```ts
export const orders = defineTable('orders', {
  id: ulidId('ord'),
  shipperId: ref('shp'),
  status: text<OrderStatus>(),
  declaredValueSen: sen().nullable(),
  version: int().default(1),
  createdAt: timestampUtc(),
});
const rows = await kura.from(orders).where({ status: 'pending' }).limit(50).all();
```

`timestampUtc()` は `timestamptz` で、読み出し時に JST へ変換しない。表示用の変換は `@minamo/time` の `toJst()` で行う。

## トランザクションと楽観ロック
トランザクションは `kura.tx(async (tx) => { ... })` で書く。`KURA_TX_TIMEOUT_MS` を超えると中断し HB-6020。`version` カラムを持つテーブルの `update` は自動で `WHERE version = ?` を付け、更新件数が 0 なら HB-6012（optimistic lock failed）を投げる。hb-api はこれを 412 と HB-1054 に変換する。デッドロック（PostgreSQL の `40P01`）は HB-6031 として投げ、`kura.tx` は自動で 2 回までリトライする（`KURA_TX_DEADLOCK_RETRIES=2`）。

## N+1 検出とストリクトモード
`KURA_STRICT=true` にすると、同じ形のクエリが 1 リクエスト内で 20 回以上（`KURA_N_PLUS_ONE_THRESHOLD=20`）発行されたときに HB-6015 を投げる。テストと開発環境では常に有効、本番では警告ログのみ（`KURA_STRICT=warn`）。`include()` で関連を先読みすれば回避できる。ソフトデリート（`deleted_at` が入った行）を `update` しようとすると HB-6040 になる。復元には `restore()` を使う。

## マイグレーションの書き方
マイグレーションは `db/migrations/<YYYYMMDDHHmm>_<snake_case>.ts` に置く。タイムスタンプは UTC。適用履歴は `kura_migrations` テーブル（`id`, `name`, `checksum`, `applied_at`）に残る。

```bash
pnpm kura migrate:new add_cancel_fee_to_orders
pnpm kura migrate:up          # 未適用分を適用
pnpm kura migrate:status      # 適用状況を確認
pnpm kura migrate:down --to 202410011200   # ローカル専用
```

適用済みのファイルを書き換えるとチェックサムが変わり、次回起動時に HB-6009 で起動を拒否する。

## マイグレーション規約
1. 本番は前進のみ。`down` はローカルとステージングだけで使う。
2. 列の削除は2段階：まずコードから参照を外してデプロイ、次のリリースで `DROP COLUMN`。
3. `NOT NULL` 列の追加は、既定値付きで追加 → バックフィル → 制約付与の3回に分ける。
4. 100 万行を超えるテーブルへのインデックス作成は `CREATE INDEX CONCURRENTLY`（`concurrent: true` オプション）。
5. 1 マイグレーションのロック待ちは `lock_timeout = '5s'` に固定。超えたら失敗させてやり直す。
6. ledger 関連テーブル（`invoices`, `invoice_lines`, `ledger_entries`）は月末締めの凍結期間中は変更しない。

## 起動時のスキーマ確認
各サービスは起動時に `kura_migrations` を読み、コードが期待する最新マイグレーションが適用されているかを確かめる。未適用なら HB-6004（migration pending）を出して readiness を false にする。Go と Python のサービスも、共通の小さなチェッカー（`schema-guard`）を init コンテナで走らせて同じ確認をする。デプロイ順序は「マイグレーションジョブ → アプリ」で、ArgoCD の sync wave で保証している。
