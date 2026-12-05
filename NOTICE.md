# 出典・ライセンスに関する注記

## 気象庁データ

`data/` のパックおよび `decoder/names4.h` の名称データは、気象庁ホームページで公開されている予報区等 GIS データを加工して作成したものです。

- 出典：気象庁ホームページ（https://www.data.jma.go.jp/developer/gis.html）
- 本パックは、上記の GIS データを加工して作成したものです（簡略化および再符号化を行っています）
- 利用条件：公共データ利用規約（第1.0版）（PDL1.0）に従ってください
  - 規約原文：https://www.digital.go.jp/resources/open_data/public_data_license_v1.0
  - 気象庁ホームページの利用規約と出典記載例：https://www.jma.go.jp/jma/kishou/info/coment.html
- 個別のファイル名・版・SHA256 は `pipeline/manifest.json` と `data/README.md` に記載しています

なお、上記 GIS データは、国土地理院長の承認を得て、同院発行の数値地図25000（空間データ基盤）、数値地図（国土基本情報）、電子国土基本図（地図情報）を使用して気象庁が作成したものです（承認番号：平30情使 第401号、令2情使 第125号、令3情使 第90号、令3情使 第123号、令3情使 第648号、令4情使 第437号、令5情使 第71号、令6情使 第382号、令7情使 第395号）。

シェープファイルそのものは本リポジトリに含まれません（`pipeline/fetch_data.py` で各自取得してください）。

## 地理院タイル

同梱の地図ページ（`tools/` の HTML テンプレート、および姉妹リポジトリ esp32-jma-geocoder のファームウェア）は、国土地理院の「地理院タイル」を表示に使用します。出典：地理院タイル（国土地理院）。

## 第三者ソフトウェア

- **Leaflet 1.9.4**（`tools/geo-lookup-pc/leaflet.js`, `leaflet.css`、および生成済みページヘッダ内）: BSD 2-Clause License。Copyright (c) 2010-2023, Vladimir Agafontin, mapbox など。ライセンス文はファイル内の表記を参照。
- **miniz**（`decoder/host/miniz.h` ほか）: パブリックドメイン（miniz.c 由来の tinfl 実装）。ESP32 では ROM 内蔵の tinfl を使用。
- **ESP32 Arduino core**: ファームウェアのビルドに使用。各コンポーネントのライセンスは上流（Espressif / Arduino）に従います。

## 本リポジトリのコード

MIT ライセンス（`LICENSE` 参照）。上記のデータおよび第三者ソフトウェアには適用されません。
