# 認証とレート制限

## 認証方式の概要
外部向けには OAuth 2.0 の Client Credentials でアクセストークンを発行する。トークンエンドポイントは `POST https://auth.hakobune.minamo-lt.jp/oauth/token`。アクセストークンは JWT（RS256）で、有効期限は 3600 秒。リフレッシュトークンは発行しない。社内サービス間は mTLS とサービストークン（`svc_` で始まる不透明トークン）を併用する。トークンがない場合は HB-1001、期限切れは HB-1003、署名不正は HB-1005 を返す。期限切れと署名不正を区別したのは、時刻ずれを調査しやすくするためである。

## JWT のクレームと検証
hb-api は JWKS（`/.well-known/jwks.json`）を 10 分キャッシュする（`HB_API_JWKS_CACHE_SEC=600`）。鍵ローテーション直後に未知の `kid` が来た場合、キャッシュを無視して1回だけ再取得する。検証するクレームは `iss`、`aud`（`hakobune-api`）、`exp`、`nbf`、`shp`（荷主ID）、`scope`。時刻のずれは 60 秒まで許容する（`HB_API_JWT_CLOCK_SKEW_SEC=60`）。`shp` クレームが `shp_` 接頭辞でない古いトークン（2023年以前の発行分）は HB-1005 で拒否する。

## サービストークン（社内）
社内サービスは Vault から `svc_` トークンを取得し、`Authorization: Bearer svc_...` と `X-Hb-Tenant` ヘッダーを付けて hb-api を呼ぶ。サービストークンの有効期限は 24 時間で、各サービスのサイドカー（`hb-token-agent`）が 12 時間ごとに更新する。`X-Hb-Tenant` を付け忘れると、社内呼び出しでも HB-1001 ではなく HB-1009（tenant header missing）になる。hb-dispatcher や Tsunagu からの呼び出しでよく見かける。

## レート制限の仕組み
レート制限はトークンバケット方式で、Redis（Ukifune とは別の `redis-ratelimit` クラスター）に状態を持つ。制限は2段階ある。

| 設定キー | 既定値 | 単位 |
|---|---|---|
| `HB_API_RATE_LIMIT_RPM` | 600 | APIキーごとの毎分リクエスト数 |
| `HB_API_RATE_LIMIT_BURST` | 100 | APIキーごとのバースト |
| `HB_API_TENANT_RATE_LIMIT_RPM` | 3000 | 荷主（テナント）全体の毎分リクエスト数 |

APIキー単位と荷主単位のどちらかを超えると 429 と HB-1029 を返す。`HB_API_RATE_LIMIT_RPM` と `HB_API_TENANT_RATE_LIMIT_RPM` は名前が似ているので、引き上げ依頼の際はどちらに当たっているかをレスポンスの `X-RateLimit-Scope`（`key` / `tenant`）で確認する。

## レート制限のレスポンスヘッダー
すべてのレスポンスに `X-RateLimit-Limit`、`X-RateLimit-Remaining`、`X-RateLimit-Reset`（UNIX秒）を付ける。429 のときは `Retry-After`（秒）も付ける。クライアントには `Retry-After` に従い、ジッター付きで待つよう案内している。v1 では制限超過のコードが数値の `1024` だったため、v2 の HB-1024（冪等キー競合）と混同しないこと。

## エンドポイント別の追加制限
一部のエンドポイントには独自の上限がある。`POST /v2/orders:batch` は荷主ごとに毎分 10 回、`GET /v2/invoices/{id}/pdf` は毎分 60 回、`POST /v2/dispatch-plans/{id}:replan` は計画ごとに 5 分に 1 回。これらは `HB_API_ROUTE_LIMITS` に JSON で設定する。

```json
{"POST /v2/orders:batch": {"rpm": 10, "per": "tenant"},
 "GET /v2/invoices/:id/pdf": {"rpm": 60, "per": "key"}}
```

## Redis 障害時の挙動
`redis-ratelimit` に接続できないとき、hb-api はフェイルオープン（制限をかけずに通す）で動く。ただし `HB_API_RATE_LIMIT_FAIL_MODE=closed` にすると 503 と HB-1031 を返す。本番は open、ステージングは closed にしている。フェイルオープン中は `ratelimit_bypass=true` がログに出るので、異常なトラフィックがないか監視する。

## 制限値の引き上げ手順
荷主から引き上げ依頼があったら、Slack の `#hb-api-support` でチケットを切る。荷主単位の上書きは `rate_limit_overrides` テーブルに行を入れ、5 分以内に全 Pod に反映される（`HB_API_OVERRIDE_REFRESH_SEC=300`）。上書きの上限は APIキーで 3000 rpm、荷主で 12000 rpm。それを超える場合は SRE の承認が必要。
