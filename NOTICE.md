# 出典・ライセンスに関する注記

## 気象庁データ

`data/` のパックおよび `decoder/names4.h` の名称データは、気象庁が「気象データ高度利用ポータル」で公開する GIS シェープファイルを加工して作成したものです。

- 出典：気象庁（Japan Meteorological Agency）
- 取得元：https://www.data.jma.go.jp/developer/gis/ （個別のファイル名・版・SHA256 は `pipeline/manifest.json` と `data/README.md` に記載）
- 本データは、元のシェープファイルを簡略化・再符号化する加工を行っています
- 利用条件：気象庁ウェブサイトのコンテンツは「政府標準利用規約（第2.0版）」に準拠して提供されています。出典の記載と、編集・加工を行った場合はその旨の明記が必要です。詳細は気象庁の利用規約を確認してください：https://www.jma.go.jp/jma/kishou/info/coment.html

シェープファイルそのものは本リポジトリに含まれません（`pipeline/fetch_data.py` で各自取得してください）。

## 地理院タイル

同梱の地図ページ（`tools/` の HTML テンプレート、および姉妹リポジトリ esp32-jma-geocoder のファームウェア）は、国土地理院の「地理院タイル」を表示に使用します。出典：地理院タイル（国土地理院）。

## 第三者ソフトウェア

- **Leaflet 1.9.4**（`tools/geo-lookup-pc/leaflet.js`, `leaflet.css`、および生成済みページヘッダ内）: BSD 2-Clause License。Copyright (c) 2010-2023, Vladimir Agafontin, mapbox など。ライセンス文はファイル内の表記を参照。
- **miniz**（`decoder/host/miniz.h` ほか）: パブリックドメイン（miniz.c 由来の tinfl 実装）。ESP32 では ROM 内蔵の tinfl を使用。
- **ESP32 Arduino core**: ファームウェアのビルドに使用。各コンポーネントのライセンスは上流（Espressif / Arduino）に従います。

## 本リポジトリのコード

MIT ライセンス（`LICENSE` 参照）。上記のデータおよび第三者ソフトウェアには適用されません。
