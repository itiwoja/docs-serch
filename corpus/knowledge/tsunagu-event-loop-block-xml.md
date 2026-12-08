---
title: Tsunagu の応答が数秒止まる → 西海運輸の巨大 XML の同期パースでイベントループがブロック
tags: [Tsunagu, Node, 西海運輸, 性能, イベントループ]
date: 2024-10-02
author: 大槻 拓海
---
## 症状
Tsunagu の healthcheck が 1 日数回 timeout して Pod が再起動される。ほぼ同時刻にヤマネコ便・北斗向けのリクエストも全部止まる（HB-4010 が他キャリアにも波及）。

```
WARN tsunagu event loop lag 4820ms (threshold 200ms)
code=HB-4010 carrier=hokuto op=label.create msg="carrier request timed out after 15000ms"
kubelet: Liveness probe failed: Get "http://10.4.12.8:8080/healthz": context deadline exceeded
```

## 原因
西海運輸の「一括追跡照会」（`/tracking/bulk`）は最大 500 伝票分の XML を返し、サイズが 20〜30MB になる。これを xml2js で同期的にパースしていて、メインスレッドが 4〜5 秒ブロックしていた。その間、他の全リクエストのソケットも処理されない。

（だから「北斗がタイムアウトした」と見えても北斗は悪くない。HB-4010 は「Tsunagu から見て応答が取れなかった」だけで、どちらが遅いかは区別しない。）

## 解決
1. ストリーミングパーサ（`saxes`）に変更して、`<Tracking>` 要素単位で処理。
2. それでも CPU は食うので、一括追跡は専用の worker（`tsunagu-saikai-poller` Deployment）に分離。API を受ける Pod ではやらない。
3. 一括照会の単位を 500 → 100 伝票に。

```ts
const parser = new SaxesParser();
parser.on('closetag', (tag) => {
  if (tag.name === 'Tracking') emit(current); // 1 件ずつ Ukifune に流す
});
for await (const chunk of res.body) parser.write(chunk.toString('latin1')); // ※実際は Shift_JIS デコーダを通す
```

## メモ
- `perf_hooks.monitorEventLoopDelay` で lag をメトリクス化した（`tsunagu_event_loop_lag_ms`）。
- 西海運輸の Shift_JIS は iconv-lite の decodeStream で逐次デコードできる。
