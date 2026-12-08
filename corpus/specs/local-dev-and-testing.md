# ローカル開発環境とテスト規約

## リポジトリ構成
Hakobune はモノレポ `minamo-lt/hakobune` で管理している。主なディレクトリは `services/hb-api`、`services/hb-dispatcher`、`services/hb-ledger`、`services/tsunagu`、`packages/kura`、`packages/ukifune`（TS クライアント）、`libs/ukifune-py`、`libs/ukifune-go`、`db/migrations`、`deploy/`。Node は pnpm workspace（Node 20）、Python は uv（3.12）、Go は 1.22 の go.work で管理する。必要なツールのバージョンは `.tool-versions`（asdf）に書いてある。

## ローカル環境の起動
Docker Compose で依存ミドルウェアと全サービスを起動する。

```bash
make dev-up        # postgres, redis-ukifune, redis-ratelimit, michishirube-mock, hata-mock を起動
make migrate       # pnpm kura migrate:up を全スキーマに実行
make seed          # テスト用の荷主・ドライバー・車両を投入
make dev-services  # hb-api, dispatcher, ledger, tsunagu をホットリロードで起動
```

| サービス | ポート |
|---|---|
| hb-api | 3100 |
| Tsunagu | 3400 |
| hb-dispatcher | 8200 |
| hb-ledger | 8300 |
| PostgreSQL | 5432 |
| redis-ukifune | 6379 |
| redis-ratelimit | 6380 |
| Michishirube モック | 8080 |

## ローカルの環境変数
各サービスの `.env.example` を `.env.local` にコピーして使う。ローカル専用の値として `HB_ENV=local`、`HATA_SDK_KEY=local-dummy`（hata-mock は任意の値を受け付ける）、`KURA_DATABASE_URL=postgres://hb:hb@localhost:5432/hakobune`、`UKIFUNE_REDIS_URL=redis://localhost:6379/0`。`UKIFUNE_REDIS_URL` と `HB_API_RATELIMIT_REDIS_URL`（6380）を逆にすると、レート制限のキーが Ukifune のストリームと混ざる。ローカルでよくある取り違えなので注意。

## シードデータ
`make seed` は固定の ID でデータを入れるので、テストやドキュメントで同じ ID を参照できる。代表的なものは荷主 `shp_01HSEED0000000000000000001`（ミナモ商事・月末締め）、`shp_01HSEED0000000000000000002`（なぎさ食品・15日締め）、ドライバー `drv_01HSEED00000000000000000D1`〜`D5`、車両 `veh_01HSEED00000000000000000V1`（2t 冷蔵）。運送会社の認証情報はダミーで、Tsunagu は `TSUNAGU_CARRIER_MODE=mock` のときアダプターをモックに差し替える。

## テストの種類と置き場所
| 種類 | 置き場所 | 実行 |
|---|---|---|
| 単体 | 各サービスの `test/unit` | `pnpm test` / `pytest` / `go test ./...` |
| 結合（DB・Redis 実体） | `test/integration` | `make test-integration`（testcontainers） |
| 契約（Ukifune スキーマ・API） | `contracts/` | `make test-contracts` |
| E2E | `e2e/` | stg に対して夜間実行 |

単体テストでは DB と Redis に接続しない。kura はインメモリのフェイク（`@minamo/kura/testing`）、Ukifune は `FakeBroker` を使う。

## テスト規約
1. 金額のテストでは必ず端数が出るケース（例：税額が x.5 銭になる額）を入れる。ledger は切り捨てと銀行丸めの両方の期間でテストする（`period=2024-09` と `2024-10`）。
2. 日時は固定時計（`@minamo/time/testing` の `freezeTime`、Python は `time-machine`、Go は `clockwork`）を使う。テスト内で JST と UTC の境界（JST 0〜9 時）をまたぐケースを入れる。
3. ID はランダムな ULID ではなく、`testUlid('ord', 1)` のような決定的な値を使う。
4. Hata のフラグは fake で明示的に設定する。未定義のフラグを評価するとテストは失敗する。
5. kura のストリクトモード（N+1 検出、HB-6015）はテストで常に有効。

## CI
GitHub Actions で、変更のあったサービスだけテストする（`dorny/paths-filter`）。`db/migrations` や `packages/kura`、`packages/ukifune` に変更があると全サービスのテストが走る。マイグレーションの PR では `kura migrate:check` が、既存の適用済みファイルの変更（チェックサム変更）を検出して失敗させる。カバレッジの下限は hb-ledger が 85%、ほかは 70%。マージには CI の成功と 1 人以上の承認（ledger とマイグレーションは 2 人）が必要。

## よくあるトラブル
- `make migrate` で HB-6009：ローカルで適用済みのマイグレーションをブランチ切替で書き換えた。`make db-reset` で作り直す。
- dispatcher のテストが遅い：OR-Tools のテストはデフォルトで `DISPATCHER_SOLVER_TIMEOUT_SEC=2` に上書きされる。`pytest -m "not slow"` で重いものを除ける。
- ledger のテストが月末だけ落ちる：固定時計を使わずに `time.Now()` を使っている箇所がある。`nowfunc` リンターで検出できる。
