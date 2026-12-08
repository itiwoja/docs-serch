# hb-dispatcher：配車最適化

## 概要
hb-dispatcher は Python 3.12 で書かれた配車最適化サービスで、FastAPI の HTTP サーバー（ポート 8200）と、Ukifune を購読するワーカー（`dispatcher-worker`）からなる。ソルバーは Google OR-Tools の Routing Solver（CVRPTW：容量・時間窓付き配送計画問題）。`order.created.v2` を受けて注文を「配車待ちプール」に入れ、デポごとに 10 分ごと（`DISPATCHER_BATCH_INTERVAL_SEC=600`）または待ち件数が 50 件を超えた時点で最適化を走らせる。結果は `dispatch.assigned.v1` として発行する。

## 最適化の入力スナップショット
最適化の入力は、注文・ドライバー勤務表・車両・距離行列をまとめた「スナップショット」として固める。スナップショットの作成から最適化開始までに `DISPATCHER_SNAPSHOT_MAX_AGE_SEC`（既定 120 秒）を超えると、古い入力とみなして HB-2045 で中止し、作り直す。最適化の結果を保存するとき、対象注文の `version` がスナップショット時と変わっていれば（途中で取消や変更があった）、HB-2040（plan conflict）としてその注文だけ次回に回す。

## ソルバーの設定
| 設定キー | 既定値 | 説明 |
|---|---|---|
| `DISPATCHER_SOLVER_TIMEOUT_SEC` | 45 | 1 回の探索時間の上限 |
| `DISPATCHER_SOLVER_MAX_STOPS` | 400 | 1 回の最適化に入れる訪問先の上限 |
| `DISPATCHER_SOLVER_FIRST_STRATEGY` | `PATH_CHEAPEST_ARC` | 初期解の作り方 |
| `DISPATCHER_SOLVER_METAHEURISTIC` | `GUIDED_LOCAL_SEARCH` | 改善の探索法 |
| `DISPATCHER_MAX_WORKERS` | 8 | 並列に動かす最適化の数 |
| `DISPATCHER_SOLVER_MEMORY_LIMIT_MB` | 3072 | 1 プロセスのメモリ上限 |

時間内に実行可能解が1つも見つからないと HB-2001（solver timeout）。実行可能解はあるが最適性を確認できずに打ち切った場合はエラーではなく `solver_status=feasible` になる。訪問先が上限を超えると、デポを地理的に分割して複数回に分ける。

## 制約と違反時のエラー
- 積載量：車両の `capacity_kg` と `capacity_m3_milli` を超えない。単一注文で車両容量を超えるものは HB-2010。
- 時間窓：配達時間窓に間に合わない注文しか残らないと HB-2013（infeasible time window）。
- 免許区分：ドライバーの免許が車両の要件を満たさない組み合わせは候補から外し、HB-2017 を警告ログに出す。
- 拘束時間：1日の拘束時間 13 時間（`DISPATCHER_MAX_SHIFT_MINUTES=780`）、連続運転 4 時間で 30 分休憩（`DISPATCHER_BREAK_AFTER_MINUTES=240`）。超えると HB-2066。
- ドライバー不足：配車できない注文が残ると HB-2004 で、注文は `pending` のまま次回に回る。

## 距離行列と地図API
距離と所要時間は社内の経路サービス Michishirube（`http://michishirube.hakobune.svc:8080`）から取得する。行列は 1 回 100×100 まで、それを超えるときは分割して並列に取る。Michishirube の呼び出しが失敗すると HB-2021。キャッシュは `redis-dispatch` に 6 時間（`DISPATCHER_MATRIX_CACHE_TTL_SEC=21600`）。住所に座標がない注文はジオコーディング（同じく Michishirube の `/geocode`）を行い、失敗すると HB-2031 でその注文を `pending` のまま「要確認」フラグを付ける。

## 処理時間と ack の延長
最適化は最大 45 秒かかるため、Ukifune の ack タイムアウト（30 秒）を超える。ワーカーは 10 秒ごとに `consumer.extend_lease(msg)` を呼んで処理中であることを知らせる。これを忘れると別 Pod に再配信されて同じデポの最適化が二重に走り、後から保存しようとした側が HB-2040 になる。二重実行を防ぐため、デポ単位のロック（`redis-dispatch` の `lock:dispatch:<depot_id>`、TTL 120 秒）も併用している。

## メモリとプロセス
OR-Tools はネイティブメモリを大きく使うため、最適化は `multiprocessing` の子プロセスで実行し、終わるたびに子プロセスを捨てる。子プロセスのメモリが `DISPATCHER_SOLVER_MEMORY_LIMIT_MB` を超えると `resource.setrlimit` により `MemoryError` が起き、HB-2052 として扱う。この場合は訪問先の上限を半分にして 1 回だけ再試行する。Pod のメモリ上限は 8Gi。

## 再最適化（replan）
hb-api の `POST /v2/dispatch-plans/{id}:replan` は `dispatch.replan_requested.v1` を発行し、dispatcher が既存計画を初期解として再最適化する。すでに `picked_up` の注文は固定し、未集荷の注文だけを動かす。replan は計画ごとに 5 分に 1 回まで。実行中に再度要求されると hb-api 側で HB-1058 を返す。replan の結果、ドライバーが変わった注文には `dispatch.replanned.v1` を発行し、Tsunagu 経由の外部委託分は運送会社側の登録を取り消して登録し直す。

## フィーチャーフラグ
主なフラグは `dispatcher.solver.ortools_v9`（OR-Tools 9.10 への更新。デポ単位で段階適用中）、`dispatcher.pool.size_trigger`（待ち件数での即時最適化。既定 ON）、`dispatcher.break.strict_mode`（休憩規則を厳格に適用。2024-04 の法改正対応で ON）。
