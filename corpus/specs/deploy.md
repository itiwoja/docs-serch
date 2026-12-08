# デプロイ手順と環境

## 環境の構成
環境は `dev`（開発者共用）、`stg`（ステージング）、`prd`（本番）の3つ。すべて Kubernetes（`hb-k8s-tokyo` クラスター、本番のみ大阪に DR クラスター `hb-k8s-osaka`）で動く。名前空間は `hakobune-<env>`。設定値は環境ごとの Helm values（`deploy/values/<service>/<env>.yaml`）に置き、秘密情報は Vault から `vault-agent` で注入する。環境変数を Pod に直接 `kubectl set env` するのは禁止（次の同期で消えるため）。

## リリーストレイン
本番リリースは火曜と木曜の 14:00 JST（05:00 UTC）に行う「リリーストレイン」で出す。締め切りは前日 18:00 JST で、それまでに `main` にマージされ stg で 2 時間以上動いた変更が対象。トレイン以外の本番デプロイは「ホットフィックス」扱いで、オンコール責任者の承認が必要。月末の締め凍結期間（最終 2 営業日と翌月第 1 営業日）は hb-ledger のトレインを出さない。

## hbctl によるデプロイ
デプロイはコマンドラインツール `hbctl` で行い、内部で ArgoCD の Application を更新する。

```bash
hbctl deploy hb-api --env stg --version 2024.11.05-3
hbctl deploy hb-ledger --env prd --version 2024.11.07-1 --train
hbctl status hb-api --env prd
hbctl rollback hb-api --env prd --to 2024.11.05-2
```

`--train` を付けないと本番へのデプロイは拒否される（ホットフィックスは `--hotfix --approver <id>`）。凍結期間中に hb-ledger をデプロイしようとすると `FREEZE_ACTIVE` で止まる。

## デプロイの順序（sync wave）
ArgoCD の sync wave で順序を決めている。
1. wave -2：`kura-migrate` ジョブ（全スキーマのマイグレーション）
2. wave -1：`ukifune-provision` ジョブ（ストリームとコンシューマーグループの作成）
3. wave 0：各サービスの Deployment
4. wave 1：CronJob（`ledger-closing`、`hb-api-janitor` など）

マイグレーションが失敗するとアプリは出ない。アプリは起動時にマイグレーションの適用を確認し、未適用なら HB-6004 で readiness を落とす。

## カナリアと自動ロールバック
hb-api と Tsunagu は Argo Rollouts でカナリアを行う。10% → 30% → 100% と 10 分ずつ進め、各段階で 5xx 率が 1% を超えるか、p99 レイテンシが直前の版より 30% 以上悪化すると自動でロールバックする。hb-dispatcher と hb-ledger はワーカー型なのでカナリアをせず、ローリング更新（`maxUnavailable: 0`、`maxSurge: 1`）。hb-ledger は締め処理中の Pod を落とさないよう `terminationGracePeriodSeconds: 900`（締めロック TTL と同じ）にしている。

## バージョン番号
バージョンは `YYYY.MM.DD-<連番>` で、日付は JST。コンテナイメージは `registry.minamo-lt.jp/hakobune/<service>:<version>`。Git のタグも同じ形式で `<service>/<version>`（例：`hb-ledger/2024.11.07-1`）。`latest` タグの使用は禁止。

## ロールバックの注意
アプリのロールバックはできるが、マイグレーションは前進のみなので戻せない。そのため「新しいコードと古いスキーマ」「古いコードと新しいスキーマ」の両方で動くようにマイグレーションを書く（kura のマイグレーション規約の2段階削除を守る）。Ukifune のトピックの版を上げたリリースをロールバックすると、新トピックにだけ発行されたイベントを古い購読者が読めなくなる。トピック版の変更は、デュアルパブリッシュの期間を挟んで別リリースにする。

## デプロイ後の確認
デプロイ後 30 分は Grafana の「Release Watch」ダッシュボードを見る。確認項目は 5xx 率、HB- エラーコード別の件数（前週同時刻との比較）、Ukifune の PEL とラグ、kura の接続プール使用率。異常があれば `hbctl rollback` し、`#hb-release` に報告する。リリースノートは `hbctl notes` で PR タイトルから自動生成される。
