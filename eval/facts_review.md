# facts の確認シート

各問いの事実が「答えて実装するのに欠かせないもの」か、足りない・余計なものがないかを見る。直すときは eval/facts_draft/*.jsonl を直して `merge_facts.py --apply` をやり直す。

## q01 [error_code]
質問: POST /v2/orders のリトライ処理を入れたら、2 回目の送信で 409 と HB-1024 が返るようになった。少し待って再送すれば通るのか、それとも送り方を直す必要があるのか？

- `本文のハッシュ | different payload` （idempotency.md）
  - 待っても通らない理由＝保存済みと本文が違うことが原因
- `requested_at` （idempotency.md）
  - 再送のたびに入れ直すタイムスタンプが典型原因で、直す対象
- `同じ冪等キー` （idempotency.md）
  - 同じキーで本文を変えずに再送するのが正しい送り方

## q02 [error_code]
質問: kura でドライバー情報を更新すると HB-6010 が出る。とりあえず同じ処理を数回リトライするようにしたが、何度やっても通らない。正しい対処は？

- `retryOptimistic` （kura-hb6010-vs-hb6011.md）
  - HB-6010 用の正しい API（kura は自動リトライしない）
- `ビジネスロジックを再適用` （kura-hb6010-vs-hb6011.md）
  - 楽観ロック競合は同じ処理の再実行でなく最新を読んで再適用が対処の核心
- `findOne からやり直す` （kura-hb6010-vs-hb6011.md）
  - fn 内で毎回読み直さないと古い version のまま失敗し続ける

## q03 [error_code]
質問: 請求書の宛名を直すために再発行 API を呼んだら 423 と HB-1047 が返ってきた。何が原因で、どうすればいい？

- `締めロック` （api-v2-resources.md）
  - 原因は ledger の締めロック保持中であること
- `締め処理中` （api-v2-resources.md）
  - 締め処理中に呼んだのが 423 の条件
- `時間をおいて再試行` （api-v2-resources.md）
  - 対処は時間をおいて再試行（宛名修正自体は再発行で正しい）

## q04 [error_code]
質問: 月次の締めジョブが HB-3018 を出して、ある荷主だけ締めが止まった（period=2024-10）。何を確認して直せばいい？

- `ledger.rounding.bankers` （hb-ledger-2024-10-31.log）
  - 原因の Hata フラグ名（ログにのみ記載。確認・ON にする対象）
- `荷主のフラグが OFF` （hb-ledger-2024-10-31.log）
  - 原因：その荷主だけフラグ OFF で切り捨て計算された
- `"expected":"bankers" | 銀行丸めの対象` （hb-ledger-2024-10-31.log）
  - 期間 2024-10 は銀行丸めが期待値（期間と方式の食い違いが HB-3018）
- `rounding_mode` （hb-ledger-2024-10-31.log）  （10 チャンクに出る）
  - 請求書の rounding_mode と期間の方式を突き合わせる確認点。要確認: 正解チャンクには直し方（フラグ ON 後の再締め/rebuild 等）が明記されておらず、q56 の『丸めは期間で自動決定・フラグ削除済み』ナレッジとも食い違う

> 要確認: 請求書の rounding_mode と期間の方式を突き合わせる確認点。要確認: 正解チャンクには直し方（フラグ ON 後の再締め/rebuild 等）が明記されておらず、q56 の『丸めは期間で自動決定・フラグ削除済み』ナレッジとも食い違う

## q05 [error_code]
質問: 配車最適化のワーカーで HB-2052 が出ている。Pod のメモリ上限を上げれば解決する？ 何か自動で再試行される？

- `DISPATCHER_SOLVER_MEMORY_LIMIT_MB` （dispatcher-optimization.md）
  - HB-2052 の閾値は Pod 上限ではなくこの設定キー
- `子プロセス` （dispatcher-optimization.md）
  - 制限は子プロセス単位で効くので Pod 上限を上げても解決しない
- `訪問先の上限を半分` （dispatcher-optimization.md）
  - 自動再試行の内容（訪問先を半分にする）
- `1 回だけ再試行` （dispatcher-optimization.md）
  - 自動再試行は 1 回だけ

## q06 [error_code]
質問: 本番で新しいトピックを購読する変更をデプロイしたら、dispatcher のワーカーが起動直後に HB-5003 で落ちて CrashLoopBackOff になった。何が足りない？

- `ukifune/groups.yaml` （ukifune-topics.md）
  - 新トピック購読時に追記すべきファイル
- `ukifune-provision` （ukifune-topics.md）
  - コンシューマーグループを作るマイグレーションジョブ名
- `プロビジョニングを先にデプロイ` （ukifune-topics.md）
  - グループ作成を購読より先に出すというデプロイ順の対処

## q07 [error_code]
質問: ヤマネコ便から届く Webhook がすべて 401 と HB-4022 になる。秘密鍵の設定は正しいはず。どこを疑えばいい？

- `rawBody | 生の本文` （tsunagu-adapters.md）
  - 原因：パース済み本文ではなく生の本文で検証する必要
- `再シリアライズ` （tsunagu-adapters.md）
  - 再シリアライズして検証すると失敗する（疑うべき点）
- `HMAC-SHA256` （tsunagu-adapters.md）
  - 署名の計算方式（本文の HMAC-SHA256 を Base64）
- `TSUNAGU_YAMANEKO_WEBHOOK_SECRET_PREV` （tsunagu-adapters.md）
  - 鍵ローテーション中は旧鍵でも検証する設定キー

## q08 [error_code]
質問: 毎月決まった日の深夜だけ、西海運輸向けの送信で HB-4013 のアラートが大量に鳴る。503 なのに Retry-After が付いていない。どう扱えばいい？

- `第2火曜` （saikai-maintenance-window-hb4013.md）
  - 原因：毎月第2火曜 2:00〜5:00 JST の定期メンテ
- `メンテ窓` （saikai-maintenance-window-hb4013.md）
  - 対処：アダプタにメンテ窓を定義し窓の間は送信しない（窓中はアラート対象外）
- `uf:tsunagu.retry` （saikai-maintenance-window-hb4013.md）
  - 窓の間に積む遅延キュー名
- `graceMinutes | 5:30` （saikai-maintenance-window-hb4013.md）
  - メンテ終了が 5:30 頃まで延びるので猶予を持たせる設定

## q09 [error_code]
質問: Tsunagu から svc_ トークンを付けて hb-api の GET /v2/orders/{id} を呼ぶと 400 の HB-1009 が返る。認証は通っているように見えるが、何が足りない？

- `X-Hb-Tenant` （auth-and-rate-limit.md）
  - 足りないのはこのヘッダー（答えの核心）
- `tenant header missing` （auth-and-rate-limit.md）
  - HB-1009 の意味＝テナントヘッダー欠落であることの裏付け

## q10 [error_code]
質問: ledgerctl adjust で返金分のマイナス調整を入れようとしたら HB-3040 で止まった。どうすれば通せる？

- `--allow-negative` （ledger-rounding-and-closing.md）
  - 負の請求額を通すためのフラグ
- `経理の手動承認` （ledger-rounding-and-closing.md）
  - フラグ使用には経理の承認が必要という運用条件

## q11 [log_fragment]
質問: 配車結果を発行するところで次の例外が出て、割り当て結果のイベントが出ていない。上限を上げればいい？ `ukifune.errors.PayloadTooLarge: HB-5020 payload 411932 bytes exceeds UKIFUNE_MAX_PAYLOAD_BYTES=262144`

- `hb-blob` （ukifune-2024-11-08.log）
  - 上限を上げずに大きなデータを置く先
- `blob_ref` （ukifune-2024-11-08.log）
  - 参照を渡すフィールド名（正しい対処）
- `経路ジオメトリ` （ukifune-2024-11-08.log）
  - 何を外に出すか（ペイロード肥大の中身）

## q12 [log_fragment]
質問: dispatcher の最適化が急に全く動かなくなり、order.created.v2 のメッセージが DLQ に行く。ログにはこれが出ている。 `AttributeError: type object 'FirstSolutionStrategy' has no attribute 'PATH_CHEAPEST_ARC '`

- `DISPATCHER_SOLVER_FIRST_STRATEGY` （hb-dispatcher-2024-11-18.log）
  - 原因の環境変数名（ログにのみ記載）
- `末尾空白` （hb-dispatcher-2024-11-18.log）
  - 原因：値に末尾空白が入っていて getattr が失敗する（空白を除去して直す）

## q13 [log_fragment]
質問: デプロイで migrate ジョブが失敗し、アプリが一切出なくなった。コメントを直しただけなのに。 `KuraMigrationError: HB-6009 checksum mismatch for 202411011030_add_cancel_fee_to_orders (recorded 5e1f0a9c, computed b2d7c341)`

- `適用済みマイグレーションのファイルが変更されています` （kura-migrate-2024-11-14.log）
  - 原因＝適用済みファイルの書き換えでチェックサムが変わった
- `PR #4821` （kura-migrate-2024-11-14.log）
  - どの変更が原因か（コメントだけ修正した PR）
- `sync wave -2 failed` （kura-migrate-2024-11-14.log）
  - アプリが出ない理由＝migrate の wave 失敗で wave 0 が始まらない
- `適用済みファイルを戻す` （error-codes.md）  **← 正解チャンクの外**
  - 対処（error-codes.md の表。正解チャンクのログには無い）

## q14 [log_fragment]
質問: hb-api の配車割り当てイベントの購読処理で Pod が再起動を繰り返す。原因は？ `TypeError: Cannot read properties of undefined (reading 'driverId') at applyAssignment (/app/dist/consumers/dispatchAssigned.js:41:38)`

- `HB-5025` （hb-api-2024-11-12.log）
  - 真因を示すコード（TypeError は症状）。ログにしか無い
- `schema_version mismatch` （hb-api-2024-11-12.log）
  - スキーマ版の不一致（expected=1 got=2）が原因
- `payload.assignments` （hb-api-2024-11-12.log）
  - payload.assignment が assignments に改名されたことが undefined の理由

## q15 [log_fragment]
質問: ledger が運送会社ステータス更新のイベントを処理中にプロセスごと落ちた。そのメッセージがその後どうなったかも知りたい。 `panic: assignment to entry in nil map` `internal/settlement.(*Accumulator).Add`

- `HB-5014` （hb-ledger-2024-10-31.log）
  - メッセージのその後を示すコード
- `reclaimed after ack timeout` （hb-ledger-2024-10-31.log）
  - ack タイムアウト後に別 Pod が再取得したという事実
- `delivery_count` （hb-ledger-2024-10-31.log）
  - 再配信（2 回目）であることを示すフィールド。要確認: 値 2 はログの JSON 表記でしか出ないためキー名のみにした

> 要確認: 再配信（2 回目）であることを示すフィールド。要確認: 値 2 はログの JSON 表記でしか出ないためキー名のみにした

## q16 [log_fragment]
質問: 購読側のサービスがメッセージを受け取らなくなり、ログに次が延々と出続けている。再起動しないと直らないのはなぜ？ `HB-5001 connection lost: READONLY You can't write against a read only replica.`

- `旧プライマリ` （postmortem-redis-failover-ukifune.md）
  - フェイルオーバー直後に降格した旧プライマリ（レプリカ）へ繋ぎ直した
- `再接続しない` （postmortem-redis-failover-ukifune.md）
  - READONLY は接続が生きているので Python/Go クライアントが再接続しない＝再起動が必要な理由
- `DNS 再解決` （postmortem-redis-failover-ukifune.md）
  - 恒久対処：READONLY を受けたら接続破棄して DNS 再解決
- `ukifune-py 2.4.1 | ukifune-go 2.3.2` （postmortem-redis-failover-ukifune.md）
  - 修正済みクライアントのバージョン

## q17 [log_fragment]
質問: GET /v2/orders が 500 を返すようになった。何が接続を使い切っている？ `KuraPoolExhaustedError: HB-6001 connection pool exhausted (acquire timeout 5000ms, max 20) at async Kura.replicaOrPrimary`

- `long transaction detected` （hb-api-2024-11-12.log）
  - 接続を握り続けている犯人は長時間トランザクション
- `period 92 days` （hb-api-2024-11-12.log）
  - 92 日分の期間指定クエリが原因
- `no index hit` （hb-api-2024-11-12.log）
  - インデックスが効いていないことが長時間化の理由

## q18 [log_fragment]
質問: インデックスを追加するマイグレーションが失敗した。そのまま再実行していい？ `code=HB-6052 msg="lock timeout" lock_timeout=5s relation=api.orders pg_code=55P03`

- `DROP INDEX CONCURRENTLY` （kura-migrate-2024-11-14.log）
  - 再実行前に必要な手順
- `INVALID のまま残って` （kura-migrate-2024-11-14.log）
  - そのまま再実行してはいけない理由（INVALID インデックスが残る）
- `hb-api batch job` （kura-migrate-2024-11-14.log）
  - ロックを握っていた相手（長時間バッチ）。要確認: 対処として必須かは判断が分かれる

> 要確認: ロックを握っていた相手（長時間バッチ）。要確認: 対処として必須かは判断が分かれる

## q19 [log_fragment]
質問: 西海運輸への出荷登録が失敗して、メッセージが再送されずに DLQ に入った。 `EncodeError: HB-4050 unmappable character U+20BB7 at encodeSjis (/app/dist/adapters/saikai/encoding.js:22:11)`

- `Shift_JIS への変換に失敗` （tsunagu-2024-11-07.log）
  - 失敗の原因（U+20BB7 が Shift_JIS に無い）
- `charmap.ts` （tsunagu-2024-11-07.log）
  - 直す場所（代替文字の置換表）
- `代替文字の定義がありません` （tsunagu-2024-11-07.log）
  - charmap.ts に定義が無いことが根本原因
- `permanent error` （tsunagu-2024-11-07.log）  （7 チャンクに出る）
  - 再送されず DLQ に入った理由（恒久エラー扱い）

## q20 [log_fragment]
質問: 西海運輸の API から次の SOAP Fault が返ってくる。こちらが送っている何が悪い？ `faultcode: Client.InvalidKyakuRef, faultstring: 顧客参照番号の形式が不正です`

- `KyakuRef max length 24` （tsunagu-2024-11-07.log）
  - 原因：KyakuRef の上限は 24 文字（ログにのみ記載）
- `cs_ id is 29 chars` （tsunagu-2024-11-07.log）
  - 送っている cs_ ID が 29 文字で上限超過
- `"retryable":false` （tsunagu-2024-11-07.log）
  - リトライしても直らない（リトライ不可の Fault）

## q21 [log_fragment]
質問: 注文一覧を順にたどるクライアントで、2 ページ目以降の取得が 400 になる。 `code=HB-1060 status=400 msg="cursor signature mismatch"`

- `&page=2` （hb-api-2024-11-12.log）
  - クライアントがカーソル URL に page を付け足したのが署名不一致の原因
- `v1 style` （hb-api-2024-11-12.log）
  - v1 のページ番号方式を持ち込んだこと
- `v2 はカーソル方式` （hb-api-2024-11-12.log）
  - 正しい対処＝next_cursor をそのまま使うカーソル方式に従う

## q22 [log_fragment]
質問: 一括注文で数百件まとめて送ると hb-api が 500 を返す。ログはこれ。 `UkifuneError: HB-5011 message too large: stream=uf:order.bulk_created size=91342 limit=65536`

- `Claim check` （ukifune-message-too-large-hb5011.md）
  - 採用した解決パターン名
- `ID のリストだけ` （ukifune-message-too-large-hb5011.md）
  - メッセージには ID だけ入れ本体は DB から引く
- `500 件ごとにチャンク分割` （ukifune-message-too-large-hb5011.md）
  - ID だけでも 64KiB を超えうるため分割が必要

## q23 [paraphrase]
質問: 注文を作るクライアントで、タイムアウト後に送り直すと注文が 2 件できてしまうことがある。同じ依頼を何度送っても 1 件しか作られないようにするには、リクエストに何を付ければいい？

- `X-Hb-Idempotency-Key` （idempotency.md）  （11 チャンクに出る）
  - 付けるべきヘッダー名
- `UUID か ULID` （idempotency.md）
  - クライアントが生成するキーの種類
- `8〜128 文字` （idempotency.md）
  - キーの形式制約

## q24 [paraphrase]
質問: 重複を防ぐためのヘッダーを付けて送り直しているのに、障害から復旧したあと溜まっていた分をまとめて送ったら注文が二重にできた。送り直したのは前日に失敗したリクエスト。

- `24 時間` （idempotency-24h-expiry-duplicate.md）  （12 チャンクに出る）
  - 原因：冪等キーの保持は 24 時間で、27 時間後の再送ではキーが失効していた
- `externalRef` （idempotency-24h-expiry-duplicate.md）
  - 対処：24 時間超の再送は externalRef（荷主側注文番号）で重複防止
- `HB-1031` （idempotency-24h-expiry-duplicate.md）
  - externalRef 重複時に返るコード（期限なし）

## q25 [paraphrase]
質問: 注文作成が入力チェックで失敗して DB には何も残っていないのに、配車サービス側には『注文ができた』という通知が届いて処理が走っていた。なぜ？

- `publish を呼んだ瞬間に確定 | トランザクション境界は DB のみ` （kura-tx-ukifune-publish-rollback.md）
  - 原因＝Ukifune への publish はロールバックで取り消せない
- `ukifune.outbox(tx)` （kura-tx-ukifune-publish-rollback.md）
  - 正しい対処に使う API
- `hb-outbox-relay` （kura-tx-ukifune-publish-rollback.md）
  - コミット後に relay が流す仕組みであること

## q26 [paraphrase]
質問: 配車計算のワーカー Pod が、計算を 1 回こなすごとに使用メモリが数百 MB ずつ増え、十数回目で強制終了される。Python 側のメモリ計測ではほとんど増えていない。

- `lru_cache` （dispatcher-memory-leak-ortools.md）
  - 参照を保持し続けていた原因のキャッシュ
- `RoutingModel` （dispatcher-memory-leak-ortools.md）
  - キャッシュに入れてはいけない OR-Tools のモデル
- `C++ 側` （dispatcher-memory-leak-ortools.md）
  - Python 計測で増えない理由（C++ 側のメモリ）
- `maxtasksperchild=50` （dispatcher-memory-leak-ortools.md）
  - 保険としての worker 定期再作成の設定

## q27 [paraphrase]
質問: 注文一覧の画面が重い。発行された SQL を見ると、注文 100 件に対して荷主を 1 件ずつ取りに行くクエリが 100 本出ていた。まとめて取るにはどう書く？

- `include: { shipper` （kura-n-plus-one-include.md）
  - kura の include で荷主をまとめて取る書き方
- `WHERE id IN` （kura-n-plus-one-include.md）
  - include が IN 句の 2 本目のクエリで解決されること
- `strategy: 'batch'` （kura-n-plus-one-include.md）
  - 一覧では join ではなく batch 推奨（既定）

## q28 [paraphrase]
質問: 1 件の処理に 40 秒以上かかるメッセージを扱っていると、同じメッセージが別の Pod でも処理されて二重になる。まだ処理中だと知らせる方法は？

- `extendLease()` （ukifune-retry-dlq.md）
  - 処理中であることを知らせる API
- `UKIFUNE_ACK_TIMEOUT_MS` （ukifune-retry-dlq.md）
  - 再配信までのアイドル時間の設定キー
- `30000 | 30 秒` （ukifune-retry-dlq.md）  （14 チャンクに出る）
  - 既定のタイムアウト値（これを超える処理で二重処理になる）

## q29 [paraphrase]
質問: 何度やっても処理に失敗して隔離されたメッセージを、原因を直したあとで処理し直させたい。同じトピックを読んでいるほかのサービスに二重に届かないようにするには？

- `ukifune-cli dlq replay` （ukifune-retry-dlq.md）
  - 再投入に使うコマンド
- `--group` （ukifune-retry-dlq.md）  （6 チャンクに出る）
  - 対象グループの指定が必須
- `uf:<topic>.replay.<group> | 指定したグループにだけ届く` （ukifune-retry-dlq.md）
  - 他グループに二重配信されない理由（再投入用ストリーム）

## q30 [paraphrase]
質問: ある運送会社に送る住所に『髙』のような漢字が入ると、送信が拒否されたり、伝票に『?』が印字されたりする。

- `西海運輸` （saikai-shiftjis-mojibake.md）  （12 チャンクに出る）
  - 該当する運送会社の特定
- `JIS X 0208` （saikai-shiftjis-mojibake.md）
  - 受け付ける文字範囲（CP932 拡張は不可）が原因
- `iconv-lite` （saikai-shiftjis-mojibake.md）
  - 変換不能文字を ? にして黙って通す原因の部品
- `置換テーブル` （saikai-shiftjis-mojibake.md）
  - エンコード前に置換する対処

## q31 [paraphrase]
質問: 日本時間で月初の朝 8 時ごろに配達が終わった荷物が、前月分の請求に入ってしまっている。集計の期間の区切り方がおかしい？

- `UTC で保存` （utc-jst-invoice-month-boundary.md）
  - delivered_at が UTC 保存であること（原因の前提）
- `UTC の月` （utc-jst-invoice-month-boundary.md）
  - UTC の月で区切っていたのが原因
- `JST で計算してから UTC に変換` （utc-jst-invoice-month-boundary.md）
  - 正しい対処：境界を JST で計算して UTC に変換
- `Asia/Tokyo` （utc-jst-invoice-month-boundary.md）
  - 使うタイムゾーン名（Go/SQL 両方の実装で必要）

## q32 [paraphrase]
質問: 請求書 PDF に印字される発行日時が、手元の Mac では正しいのに、ステージングのコンテナで作ると 9 時間早く出る。

- `distroless` （ledger-container-tz-time-local.md）
  - 原因：コンテナは distroless で TZ 未設定のため UTC のまま出る
- `loc=UTC` （ledger-container-tz-time-local.md）
  - 対処1：DSN を loc=UTC に固定
- `In(clock.JST)` （ledger-container-tz-time-local.md）
  - 対処2：表示時に明示的に JST へ変換
- `time.FixedZone | time/tzdata` （ledger-container-tz-time-local.md）
  - distroless に tzdata が無いので LoadLocation を使わず FixedZone か tzdata 埋め込みで JST を定義

## q33 [paraphrase]
質問: vitest で現在時刻を止めているのに、DB に入れたレコードの作成日時だけ実行した日の時刻になり、スナップショットが毎日落ちる。

- `DEFAULT now()` （test-freeze-time-kura-clock.md）
  - 原因＝created_at は DB 側の now() で入りフェイクタイマーが効かない
- `fixedClock` （test-freeze-time-kura-clock.md）
  - 対処に使う API（clock に渡す）
- `kura v3.2` （test-freeze-time-kura-clock.md）
  - KuraClock 注入が使える前提バージョン
- `timezone required` （test-freeze-time-kura-clock.md）
  - タイムゾーンなし文字列だと HB-6050 で落ちる注意点

## q34 [paraphrase]
質問: 運送会社 API への呼び出しが日中ぽつぽつと応答なしのまま切れたり、接続がリセットされたりする。調べると、しばらく通信が空いた直後の最初の呼び出しばかり失敗している。

- `idle timeout が 60 秒` （yamaneko-timeout-keepalive-econnreset.md）
  - 相手 LB 側の切断時間が原因の片方
- `keepAliveTimeout` （yamaneko-timeout-keepalive-econnreset.md）
  - Tsunagu 側の設定キー（120_000 に伸ばしていた）
- `50_000` （yamaneko-timeout-keepalive-econnreset.md）
  - 相手より短くする具体値。要確認: 数値単独で汎用的
- `キャリアごとに Agent を分けて` （yamaneko-timeout-keepalive-econnreset.md）
  - 全キャリア共通設定をやめる対処

> 要確認: 相手より短くする具体値。要確認: 数値単独で汎用的

## q35 [paraphrase]
質問: 運送会社連携のサービスが 1 日に何度か数秒間まるごと固まり、生存確認に失敗して再起動される。その間は関係ない運送会社への通信まで止まる。

- `xml2js` （tsunagu-event-loop-block-xml.md）
  - 原因：xml2js による巨大 XML の同期パース
- `/tracking/bulk` （tsunagu-event-loop-block-xml.md）
  - 原因となった西海運輸の一括追跡照会エンドポイント
- `saxes` （tsunagu-event-loop-block-xml.md）
  - 対処：ストリーミングパーサへの変更
- `tsunagu-saikai-poller` （tsunagu-event-loop-block-xml.md）
  - 対処：一括追跡を専用 worker に分離

## q36 [paraphrase]
質問: ある運送会社経由の荷物だけ、管理画面の配達完了時刻が実際より 9 時間先の未来になっている。

- `北斗` （hokuto-webhook-jst-without-tz.md）  （8 チャンクに出る）
  - 該当の運送会社（北斗エクスプレス）
- `タイムゾーンが付いていない` （hokuto-webhook-jst-without-tz.md）
  - 原因：deliveredAt に TZ が付いていない（日本時間）
- `ローカル時刻` （hokuto-webhook-jst-without-tz.md）
  - Node が TZ なし文字列をローカル時刻（Pod は UTC）として解釈
- `parseCarrierLocal` （hokuto-webhook-jst-without-tz.md）
  - 対処：TZ なし日時を JST として解釈する関数

## q37 [paraphrase]
質問: 購読側のサービスを数時間止めてメンテしたら、その間に作られた注文の一部が再開後も処理されない。エラーも出ておらず、未処理の件数も 0 と表示される。

- `maxLen: 100000 | MAXLEN ~` （ukifune-maxlen-trim-message-loss.md）
  - 原因＝件数ベースのトリム設定
- `読み取り位置を考慮しない` （ukifune-maxlen-trim-message-loss.md）
  - 未読でもトリムされる理由
- `outbox republish` （ukifune-maxlen-trim-message-loss.md）
  - 消えた注文の再投入手段
- `minIdRetention: 72h` （ukifune-maxlen-trim-message-loss.md）
  - 再発防止の設定（時間ベースのトリム）

## q38 [paraphrase]
質問: 注文取得 API の応答は普段 20ms 程度なのに、遅い方の 1% だけ 400ms を超える。CPU プロファイルでは、応答を文字列にする処理と GC が大半を占めている。

- `fast-json-stringify` （hbapi-p99-response-serialization.md）
  - schema があると使われる高速シリアライザ
- `TypeBox で response schema` （hbapi-p99-response-serialization.md）
  - response schema 定義が対処の核心
- `toPlain()` （hbapi-p99-response-serialization.md）
  - kura エンティティの内部プロパティ走査を避ける
- `黙って落ちる` （hbapi-p99-response-serialization.md）
  - schema に無いフィールドが消える注意点

## q39 [paraphrase]
質問: 月初に走る請求のまとめ処理が前月より何倍も遅くなり、途中でメモリ不足で強制終了された。大口の荷主で特にひどい。

- `[]Charge` （ledger-monthly-close-oom-performance.md）
  - 原因1：全件をスライスに読み込んでいた（OOM）
- `単体しかなく` （ledger-monthly-close-oom-performance.md）
  - 原因2：インデックスが delivered_at 単体のみ
- `(shipper_id, delivered_at) | idx_charges_shipper_delivered` （ledger-monthly-close-oom-performance.md）
  - 対処：複合インデックスの追加
- `ストリームで回して` （ledger-monthly-close-oom-performance.md）
  - 対処：pgx Rows をストリームで処理して小計だけ保持

## q40 [paraphrase]
質問: 手元の開発環境で新機能の切り替えを ON にしたつもりなのに、コード上の判定がずっと false のまま変わらない。

- `HATA_MODE=local` （hata-flag-not-working-local.md）
  - 原因1：未指定だと remote モードになる。.env.local に設定する
- `.hata.local.json` （hata-flag-not-working-local.md）
  - 原因2：上書きファイルの正しい名前（.hata.json ではない）
- `HATA_POLL_INTERVAL_MS | 30 秒` （hata-flag-not-working-local.md）  （9 チャンクに出る）
  - ファイル反映は 30 秒ごとのポーリング（短縮する設定）

## q41 [convention]
質問: hb-api（TypeScript）のリクエストに料金のフィールドを追加する。JSON での型や単位、フィールド名の付け方に決まりはある？ 円の小数で持っていい？

- `整数の「銭」単位 | minor units` （api-v2-overview.md）
  - 単位と型の規則（円の小数は不可）
- `_sen` （api-v2-overview.md）  （19 チャンクに出る）
  - フィールド名の接尾辞の規則
- `Number.isSafeInteger` （api-v2-overview.md）
  - TypeScript での整数検査の方法
- `float は禁止` （api-v2-overview.md）
  - 内部でも float を使わない規則

## q42 [convention]
質問: kura のモデル定義に金額の列を追加したい。PostgreSQL の numeric を使えばいい？

- `sen()` （kura-orm.md）
  - 金額カラムに使う型（numeric ではない）
- `bigint` （kura-orm.md）
  - 対応する PostgreSQL / TS の型
- `KURA-L003` （kura-orm.md）
  - numeric を使うと kura lint で出るエラー

## q43 [convention]
質問: Go の ledger で消費税額を計算するコードを書く。税率の持ち方、割り算、端数の扱いはどう書くのが決まり？ float64 で計算して丸めてもいい？

- `RateBP` （ledger-bankers-rounding-go-impl.md）
  - 税率の持ち方（ベーシスポイント）
- `money.DivRound | DivRoundHalfEven` （ledger-bankers-rounding-go-impl.md）
  - 割り算・丸めに使う関数
- `演算子を金額に使わない` （ledger-rounding-and-closing.md）
  - / 演算子を金額に使わない規約
- `float 禁止` （ledger-bankers-rounding-go-impl.md）
  - float64 で計算してよいかへの答え（禁止）

## q44 [convention]
質問: 新しいリソース種別を API に追加する。ID の形式や接頭辞のルールは？

- `接頭辞付きの ULID` （api-v2-overview.md）
  - ID は接頭辞付き ULID
- `26 文字` （api-v2-overview.md）
  - 接頭辞＋アンダースコアの後の長さ
- `Crockford Base32` （api-v2-overview.md）
  - 使う文字集合
- `HB-1088` （api-v2-overview.md）
  - 接頭辞が種別と合わない時に返すコード

## q45 [convention]
質問: 新しいサービスのログ出力を書いている。どんなフィールドを必ず入れる？ traceId のようなキャメルケースの名前でもいい？

- `スネークケース` （logging-conventions.md）
  - キャメルケース不可の規則
- `trace_id` （logging-conventions.md）  （58 チャンクに出る）
  - 必須フィールド名（traceId ではない）
- `span_id` （logging-conventions.md）  （6 チャンクに出る）
  - 必須フィールド名
- `svc` （logging-conventions.md）  （46 チャンクに出る）
  - サービス名のフィールド名（service ではない）。要確認: 3 文字で短く svc_ トークン等にも誤一致しうる

> 要確認: サービス名のフィールド名（service ではない）。要確認: 3 文字で短く svc_ トークン等にも誤一致しうる

## q46 [convention]
質問: ID の接頭辞と、その後ろの 26 文字の部分は、大文字・小文字のどちらにそろえるのが正しい形？ 比較やフラグ判定に渡す前に何かすべき？

- `接頭辞は小文字` （hata-flag-segment-staging.md）
  - 正規形（接頭辞）
- `ULID 部分は大文字` （hata-flag-segment-staging.md）
  - 正規形（ULID 部分）
- `normalizeId` （hata-flag-segment-staging.md）
  - フラグ判定前に通す正規化関数
- `@hakobune/ids` （hata-flag-segment-staging.md）
  - normalizeId のあるパッケージ

## q47 [convention]
質問: 使わなくなった列を消すマイグレーションと、NOT NULL の列を追加するマイグレーションを書きたい。社内で決まった手順はある？

- `コードから参照を外して` （kura-orm.md）
  - 列削除の 1 段目
- `次のリリース` （kura-orm.md）
  - DROP COLUMN は次のリリースで行う（2 段階）
- `既定値付きで追加 → バックフィル → 制約付与` （kura-orm.md）
  - NOT NULL 列追加の 3 段階手順
- `lock_timeout` （kura-orm.md）
  - ロック待ちの固定設定（5s）

## q48 [convention]
質問: 新機能を段階公開するための切り替えスイッチを新しく作る。名前はどう付ければいい？ ハイフン区切りやキャメルケースでもいい？

- `<サービス>.<領域>.<機能>` （hata-feature-flags.md）
  - 命名の形式
- `3階層以上` （hata-feature-flags.md）
  - 階層数の下限
- `小文字のスネークケース` （hata-feature-flags.md）
  - キャメルケース不可：小文字スネークケース
- `ドットで区切る` （hata-feature-flags.md）
  - ハイフン区切り不可：ドット区切り

## q49 [convention]
質問: 注文 ID の並び順を作成順とみなしてページングしたい。ID で並べれば厳密に作成順になる？

- `同じミリ秒の中では順序がランダム` （ulid-ordering-same-millisecond.md）
  - 厳密な作成順にならない根本理由
- `時計が数 ms ずれ` （ulid-ordering-same-millisecond.md）
  - Pod 間の時計ずれで順序がずれる
- `ソートキーもカーソルも` （ulid-ordering-same-millisecond.md）
  - 対処＝ソートキーとカーソルを id に統一
- `monotonic: true | monotonic モード` （ulid-ordering-same-millisecond.md）
  - 同一 Pod 内の順序を保つ生成器の設定

## q50 [convention]
質問: テストを書くときの時刻・ID・機能フラグ・金額の扱いに決まりはある？

- `freezeTime` （local-dev-and-testing.md）
  - 時刻は固定時計を使う
- `testUlid` （local-dev-and-testing.md）
  - ID は決定的な値を使う
- `fake で明示的に設定` （local-dev-and-testing.md）
  - Hata フラグは fake で明示設定（未定義は失敗）
- `端数が出るケース` （local-dev-and-testing.md）
  - 金額テストで必須のケース

## q51 [confusable]
質問: 社内メモには『冪等キーが処理中のときは HB-1013 が返り、ロックは 60 秒で外れる』とあるが、今の hb-api のログには HB-1042 が出ている。処理中ロックが何秒で切れる前提でリトライを設計すればいい？

- `開始から 30 秒` （idempotency.md）
  - ロックは 60 秒ではなく 30 秒で切れる
- `HB_API_IDEMPOTENCY_LOCK_SEC=30` （idempotency.md）
  - その設定キーと値
- `Retry-After: 2` （idempotency.md）
  - リトライ間隔の目安として返るヘッダー

## q52 [confusable]
質問: 古い連携先のログに `"code":1024` と status 429 が出ている。冪等キーの本文違いとして調べればいい？

- `レート制限超過 | rate limit exceeded` （hb-api-2024-11-05.log）
  - v1 の 1024 はレート制限超過であり冪等キー競合ではない（区別が答え）
- `HB-1029` （api-v1-legacy.md）
  - v2 でのレート制限に対応するコード
- `APIバージョンを先に確認 | "api_version":"v1"` （hb-api-2024-11-05.log）
  - ログの API バージョンを先に確認する（v1 のログ）

## q53 [confusable]
質問: v1 から v2 へ移行した荷主の運賃が、管理画面で 100 倍に見える。v1 と v2 で金額の持ち方はどう違い、荷主の送信値と表示側のどちらを疑うべき？

- `÷100 を忘れていた` （api-v1-v2-amount-unit-100x.md）
  - 真因＝表示側の単位変換漏れ（荷主の送信値は正しい）
- `hb-console` （api-v1-v2-amount-unit-100x.md）
  - 疑うべきは管理画面側
- `formatMinor` （api-v1-v2-amount-unit-100x.md）
  - 表示の正しい直し方
- `小数文字列` （api-v1-v2-amount-unit-100x.md）
  - v1 は円の小数文字列、v2 は銭の整数という違い

## q54 [confusable]
質問: 2024-09 期間の請求書を今再計算したら、税額が切り捨てで出た。今は銀行丸めのはずなのでバグ？

- `締め期間の開始日で判定` （ledger-rounding-and-closing.md）
  - 適用判定の基準（再計算日ではない）
- `切り捨てのまま` （ledger-rounding-and-closing.md）
  - 2024-09 以前は再計算しても切り捨てなのでバグではない
- `LEDGER_ROUNDING_EFFECTIVE_FROM` （ledger-rounding-and-closing.md）
  - 切替期間を決める設定キー

## q55 [confusable]
質問: 締め手順書に『請求書の合計と明細合計の 1 銭差は調整スクリプトで埋める』とある。2024-10 分の締めでも流すべき？

- `ledger-adjust を削除` （ledger-bankers-rounding-no-adjust-needed.md）
  - 2024-10 以降は手順から削除済み＝流さない
- `銀行丸め` （ledger-bankers-rounding-no-adjust-needed.md）  （13 チャンクに出る）
  - 2024-10 から端数処理が銀行丸めに変わった
- `必ず一致` （ledger-bankers-rounding-no-adjust-needed.md）
  - ヘッダ合計と明細合計が設計上必ず一致する理由
- `請求期間開始日` （ledger-bankers-rounding-no-adjust-needed.md）
  - 判定基準は請求期間開始日（発行日ではない）

## q56 [confusable]
質問: 古い runbook に従って、ある荷主だけ銀行丸めを先に適用しようと Hata で ledger-bankers-rounding フラグを探したが見つからない。ローカルの上書きファイルに書いても効かない。

- `削除済み | Hata から削除` （hata-ledger-bankers-rounding-flag-removed.md）
  - フラグは 2024-10 に削除済みなので見つからない・効かない
- `請求期間の開始日で自動決定` （hata-ledger-bankers-rounding-flag-removed.md）
  - 現在の丸めモードは請求期間の開始日で自動決定
- `手段は今は無い` （hata-ledger-bankers-rounding-flag-removed.md）
  - 荷主単位で切り替える手段は無い（何もしなくてよい）
- `ledgerctl invoice rebuild` （hata-ledger-bankers-rounding-flag-removed.md）
  - 期間と食い違う下書き（HB-3007）の作り直しコマンド

## q57 [confusable]
質問: オンコールで ledger から HB-3007 が出ている。HB-3008 のときの調整行を入れる手順で直る？

- `rounding mode mismatch` （ledger-hb3007-vs-hb3008.md）
  - HB-3007 は丸めモード不一致で HB-3008（合計差）とは別物
- `ledgerctl invoice rebuild` （ledger-hb3007-vs-hb3008.md）
  - 正しい対処＝下書きの作り直し
- `下書き（DRAFT）のみ | DRAFT` （ledger-hb3007-vs-hb3008.md）
  - rebuild できるのは下書きだけ
- `赤伝` （ledger-hb3007-vs-hb3008.md）  （6 チャンクに出る）
  - 確定済みは赤伝で対応

## q58 [confusable]
質問: dispatcher で order not found（HB-2101）が出る。以前はトランザクション内での発行が原因だったと聞いたが、今は outbox 経由にしてある。夕方のピーク時に集中している。

- `リードレプリカ` （dispatcher-order-not-found-replica-lag.md）
  - 今回の原因（読み取り先の変更）
- `replica lag` （dispatcher-order-not-found-replica-lag.md）
  - ピーク時に遅延が伸びたのが直接原因
- `use_primary=True` （dispatcher-order-not-found-replica-lag.md）
  - 受けた直後の読み取りをプライマリに戻す対処
- `retry_after=2s` （dispatcher-order-not-found-replica-lag.md）
  - HB-2101 時に即 DLQ でなく遅延リトライする対処

## q59 [confusable]
質問: Tsunagu で HB-6001（プール枯渇）が出た。以前の hb-api の件と同じ接続の返し忘れを疑ったが、リーク検出の警告は出ておらず、pg_stat_activity には idle in transaction の接続が並んでいる。

- `トランザクション内で外部 API` （kura-pool-exhausted-hb6001-long-tx.md）
  - 原因：トランザクション中に外部 API を呼んで接続を長時間保持
- `トランザクションの外に出す` （kura-pool-exhausted-hb6001-long-tx.md）
  - 対処：外部呼び出しをトランザクション外へ
- `idleInTransactionTimeoutMs` （kura-pool-exhausted-hb6001-long-tx.md）
  - あわせて設定する kura のオプション

## q60 [confusable]
質問: 荷主から一括作成 API で 429 が多いので上限を上げてほしいと依頼された。HB_API_RATE_LIMIT_RPM と HB_API_TENANT_RATE_LIMIT_RPM のどちらを上げればいい？

- `HB_API_ROUTE_LIMITS` （hb-api-2024-11-05.log）
  - どちらでもなく、エンドポイント別制限の設定キーを変える（区別が答え）
- `orders:batch` （hb-api-2024-11-05.log）
  - 一括作成 API のエンドポイント
- `毎分 10 回 | "rpm": 10` （auth-and-rate-limit.md）
  - 現在の上限値（荷主ごと毎分 10 回）

## q61 [confusable]
質問: kura を 3.5 に上げたらテストで `UkifuneError: HB-5010 direct publish inside kura transaction is not allowed` が出るようになった。メッセージが DLQ に移されたということ？

- `実行時に検出して例外 | 実行時ガード` （ukifune-hb5010-guard-in-transaction.md）
  - DLQ ではなく publish 時の実行時ガードによる例外であること
- `ukifune.outbox(tx).publish` （ukifune-hb5010-guard-in-transaction.md）
  - 正しい対処の API
- `引数で渡す` （ukifune-hb5010-guard-in-transaction.md）
  - サービス関数に tx を渡す必要がある
- `allowInTransaction` （ukifune-hb5010-guard-in-transaction.md）
  - 一時回避のオプション（2024-12 末削除予定）

## q62 [confusable]
質問: dispatcher のログに HB-2031 が出ている。古い wiki では『指定時間に間に合わない』エラーと説明されていたので時間窓を広げたが消えない。今の HB-2031 は何を意味する？

- `ジオコーディング` （dispatcher-optimization.md）
  - 現在の HB-2031 の意味（時間窓とは無関係）
- `住所に座標がない` （dispatcher-optimization.md）
  - 発生条件
- `Michishirube` （dispatcher-optimization.md）
  - ジオコーディングを行う経路サービス

## q63 [config]
質問: 重複送信を防ぐキーの結果を何時間保持しているのか、どの設定で決まっているのか知りたい。

- `24 時間` （idempotency.md）  （12 チャンクに出る）
  - 保持時間
- `HB_API_IDEMPOTENCY_TTL_SEC=86400` （idempotency.md）
  - それを決める設定キーと値

## q64 [config]
質問: 一覧 API で 1 ページに取れる最大件数と、次のページを取るためのトークンが何分有効なのかを知りたい。

- `1〜200` （api-v2-overview.md）
  - limit の範囲（最大 200）
- `15 分 | HB_API_CURSOR_TTL_SEC=900` （api-v2-overview.md）
  - カーソルの有効期限
- `next_cursor` （api-v2-overview.md）
  - 次ページ取得に使うレスポンスのフィールド

## q65 [config]
質問: 配車の最適化 1 回あたりの探索時間の上限や、1 回に入れる訪問先の数の上限を変えたい。設定名と既定値は？

- `DISPATCHER_SOLVER_TIMEOUT_SEC` （dispatcher-optimization.md）
  - 探索時間上限の設定名
- `DISPATCHER_SOLVER_MAX_STOPS` （dispatcher-optimization.md）
  - 訪問先上限の設定名
- `| 45 |` （dispatcher-optimization.md）
  - 探索時間の既定値（表のセル表記で照合）
- `| 400 |` （dispatcher-optimization.md）
  - 訪問先上限の既定値。要確認: 数値単独だと誤一致するため表セル形式にしたが、整形の違う返答では落ちうる

> 要確認: 訪問先上限の既定値。要確認: 数値単独だと誤一致するため表セル形式にしたが、整形の違う返答では落ちうる

## q66 [config]
質問: 運送会社 API の 1 回の待ち時間とリトライ回数の既定値を知りたい。SOAP の会社だけ遅いので個別に延ばせる？

- `TSUNAGU_CARRIER_TIMEOUT_MS` （tsunagu-adapters.md）
  - 1 回の待ち時間の設定キー
- `TSUNAGU_RETRY_MAX` （tsunagu-adapters.md）
  - リトライ回数の設定キー（既定 4）
- `TSUNAGU_SAIKAI_TIMEOUT_MS` （tsunagu-adapters.md）
  - SOAP の西海運輸だけ延ばす個別キー（20000）
- `8000` （tsunagu-adapters.md）
  - 待ち時間の既定値。要確認: 短い数値で値 4・20000 は判定対象外

> 要確認: 待ち時間の既定値。要確認: 短い数値で値 4・20000 は判定対象外

## q67 [config]
質問: メッセージの最大配信回数を設定したい。古い設定名 UKIFUNE_MAX_RETRIES を使っているサービスがあり、値の意味の違いと、両方設定したときにどちらが効くのかも知りたい。

- `最初の配信を含む最大配信回数` （ukifune-retry-dlq.md）
  - 新名 UKIFUNE_MAX_DELIVERIES の意味
- `最初の配信を含まない` （ukifune-retry-dlq.md）
  - 旧名 UKIFUNE_MAX_RETRIES の意味の違い
- `+1 して読み替え` （ukifune-retry-dlq.md）
  - 旧名の読み替え方
- ``UKIFUNE_MAX_DELIVERIES` が優先 | UKIFUNE_MAX_DELIVERIES=5 wins` （mixed-2024-12-02.log）
  - 両方設定時の優先

## q68 [config]
質問: hb-api の Pod あたりの DB 最大接続数と、接続取得の待ち時間上限、トランザクションの制限時間の既定値は？

- `KURA_POOL_MAX` | 20` （kura-orm.md）
  - 最大接続数のキーと既定値 20。要確認: 表の書式（バッククォート・|）込みの文字列で、表を整形し直して返すと一致しない
- `KURA_POOL_ACQUIRE_TIMEOUT_MS` | 5000` （kura-orm.md）
  - 接続取得の待ち時間上限のキーと既定値 5000。要確認: 同上・25 文字超
- `KURA_TX_TIMEOUT_MS` | 10000` （kura-orm.md）
  - トランザクション制限のキーと既定値 10000。要確認: 同上

> 要確認: 最大接続数のキーと既定値 20。要確認: 表の書式（バッククォート・|）込みの文字列で、表を整形し直して返すと一致しない / 接続取得の待ち時間上限のキーと既定値 5000。要確認: 同上・25 文字超 / トランザクション制限のキーと既定値 10000。要確認: 同上

## q69 [config]
質問: 請求締めでロックが取れなかったとき、何分おきに何回再試行するのか。ロックを持ち続けられる上限時間はいくつか。

- `5 分後に再試行` （ledger-rounding-and-closing.md）
  - 再試行の間隔
- `LEDGER_CLOSE_LOCK_RETRIES=6 | 最大 6 回` （ledger-rounding-and-closing.md）
  - 再試行回数
- `LEDGER_CLOSE_LOCK_TTL_SEC` （ledger-rounding-and-closing.md）
  - 保持上限の設定キー
- `既定 900` （ledger-rounding-and-closing.md）
  - 保持上限の既定値（秒）

## q70 [config]
質問: 機能切り替えの管理サーバーに繋がらないとき、SDK はどう振る舞う？ 定義の再取得間隔と、古すぎるとアラートになる閾値の設定名は？

- `最後に取得した定義` （hata-feature-flags.md）
  - 接続不可時の振る舞い（キャッシュ定義を使い続ける）
- `コード側の既定値` （hata-feature-flags.md）
  - 一度も取得できていない時のフォールバック
- `HATA_REFRESH_SEC` （hata-feature-flags.md）
  - 再取得間隔の設定名
- `HATA_MAX_STALENESS_SEC` （hata-feature-flags.md）
  - アラート閾値の設定名（取り違え注意）
