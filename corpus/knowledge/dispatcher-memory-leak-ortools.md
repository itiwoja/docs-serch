---
title: dispatcher worker のメモリがジョブごとに増え続ける（OR-Tools のモデル参照が残る）
tags: [hb-dispatcher, Python, メモリリーク, OR-Tools, 性能]
date: 2024-08-20
author: 森下 さくら
---
## 症状
dispatcher の solver worker の RSS がジョブを処理するたびに 150〜300MB ずつ増え、だいたい 12 ジョブ目で OOMKilled（limit 4GiB）。

```
kubectl get pod -n dispatcher
dispatcher-solver-7d9c8-xk2fq   0/1   OOMKilled   14   6h
```

再起動中に来た Ukifune のメッセージは他の Pod に回るので致命的ではないが、朝のピークで配車確定が遅れる。

## 原因
`tracemalloc` では Python 側の増加は 20MB 程度。増えているのは C++ 側（OR-Tools）のメモリ。

solver の結果をキャッシュするデコレータで、`RoutingModel` を持った `SolveResult` オブジェクトごと `functools.lru_cache` に入れていた。Python オブジェクトが GC されないので、紐づく C++ のモデル（距離行列のコールバック込み）も解放されない。

```python
@lru_cache(maxsize=64)
def solve(job_key: str) -> SolveResult:  # SolveResult が routing / manager を保持している
    ...
```

## 解決
- キャッシュには解（ルート = `list[list[str]]` の ord_ ID 列と、整数の銭のコスト）だけを入れる。`RoutingModel` は関数スコープで捨てる。
- 念のため worker を `max_jobs_per_child=50` で定期的に作り直す（`multiprocessing.Pool(maxtasksperchild=50)`）。

```python
def solve(job) -> RouteResult:
    manager = pywrapcp.RoutingIndexManager(...)
    routing = pywrapcp.RoutingModel(manager)
    ...
    return RouteResult(routes=extract_routes(manager, routing, solution), cost_minor=int(solution.ObjectiveValue()))
```

## 結果
RSS は 1.1〜1.4GB で安定。OOMKill ゼロ。

## メモ
コストを `float` で持っていたのもついでに `cost_minor: int` に直した（ledger に渡すと HB-3101 で弾かれる）。
