---
title: 西海運輸 API で住所が文字化けする（Shift_JIS と機種依存文字）
tags: [Tsunagu, 西海運輸, 文字コード, Shift_JIS, 運送会社API]
date: 2024-02-20
author: 野口 浩二
---
## 症状
西海運輸の送り状登録で、一部の住所が「?」になったり、HB-4011 で弾かれる。

```
code=HB-4011 carrier=saikai msg="carrier rejected request: invalid character" field=consignee.address1 value="東京都葛飾区高砂１－２－３　髙橋ビル"
```

または登録は通るが、伝票に「?橋ビル」と印字される。

## 原因
西海運輸の API はいまだに **Shift_JIS（CP932 ではなく JIS X 0208 の範囲）の XML** しか受け付けない。

- 「髙」（はしごだか）「﨑」（たつさき）は CP932 の拡張領域で JIS X 0208 に無い → 拒否または ? に置換
- 「－」（全角ハイフンマイナス U+FF0D）も同じく NG
- iconv-lite の `Shift_JIS` でエンコードすると、変換できない文字を `?` にして黙って通す

## 解決
Tsunagu の西海運輸アダプタで、エンコード前に置換テーブルを通す：

```ts
const SAIKAI_REPLACE: Record<string, string> = {
  '髙': '高', '﨑': '崎', '𠮷': '吉', '－': '-', '～': '〜',
};
const normalized = [...addr].map((c) => SAIKAI_REPLACE[c] ?? c).join('');
const buf = iconv.encode(normalized, 'Shift_JIS');
if (iconv.decode(buf, 'Shift_JIS') !== normalized) {
  throw new TsunaguError('HB-4011', `unencodable char in ${field}`);
}
```

置換した場合は注文の `carrierNotes` に「住所の一部文字を置換して送信」と残す。

## 補足
ヤマネコ便・北斗エクスプレスは UTF-8 JSON なのでこの問題はない。
