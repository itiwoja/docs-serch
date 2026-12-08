---
title: 西海運輸の定期メンテ（毎月第2火曜 2:00〜5:00）で HB-4013
tags: [Tsunagu, 西海運輸, メンテナンス, 運用]
date: 2024-04-10
author: 木村 茜
---
## 症状
4/9（火）深夜、オンコールに大量のアラート。

```
code=HB-4013 carrier=saikai msg="carrier under maintenance" status=503 retryAfter=null
```

## 原因
西海運輸は **毎月第2火曜 2:00〜5:00 JST** に定期メンテで API が全停止する。事前通知はメールで来るが、宛先が退職者の個人アドレスになっていた。

厄介なのは、メンテ中は 503 だが `Retry-After` ヘッダを返さないこと、たまにメンテ終了が 5:30 くらいまで延びること。

## 解決
- Tsunagu の西海運輸アダプタにメンテ窓を定義。窓の間は送信せず、Ukifune の遅延キュー（`uf:tsunagu.retry`）に積む。

```yaml
# tsunagu/config/carriers/saikai.yaml
maintenance:
  - cron: "0 2 8-14 * 2"   # 第2火曜 2:00 JST（8〜14日の火曜）
    durationMinutes: 180
    timezone: Asia/Tokyo
    graceMinutes: 45
```
※ cron の「日」と「曜日」を両方書くと標準 cron では OR になるので、Tsunagu の独自パーサ（AND 解釈）前提。他で流用しないこと。

- メンテ窓中の HB-4013 はアラート対象外にした（窓の外で出たら鳴る）。
- 通知メールの宛先を `carrier-notice@minamo-logi.example` に変更。

## 補足
ヤマネコ便・北斗は定期メンテなし（不定期で事前告知あり）。
