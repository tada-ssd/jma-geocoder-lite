# geo-api-esp（WiFi API 版ファームウェア）

ESP32-S3 が地図ページと逆ジオコーダ API を自前で配信するファームウェアです。PC は表示だけで、計算はすべて ESP 側で行います。

## ビルドと書き込み

前提：arduino-cli（esp32 core 4.0.0）または Arduino IDE。フラッシュ 8 MB の ESP32-S3（StampS3 等）。

```sh
# リポジトリルートで、パックから geo_data.h を生成してこのフォルダへ置く
python3 ../../tools/bin2header.py ../../data/geocoder_v2.bin geo_data.h

arduino-cli compile --fqbn esp32:esp32:esp32s3:FlashSize=8M,PartitionScheme=custom,CDCOnBoot=cdc .
arduino-cli upload  --fqbn esp32:esp32:esp32s3:FlashSize=8M,PartitionScheme=custom,CDCOnBoot=cdc -p <PORT> .
```

パーティションは同フォルダの `partitions.csv`（app 0x7A0000＋coredump）が使われます。

## 使い方

1. 初回起動時は設定用 AP `GEO-LOOKUP-SETUP` が立ちます。接続して http://192.168.4.1/ で自宅等の SSID とパスワードを入れると保存され、再起動して接続します
2. 接続できるとシリアルに `STA: http://<IP>/` と出ます。mDNS 名 `geolookup.local` でも開けます
3. 地図をクリックするか緯度経度を入れると、4カテゴリのコード・名称と ESP 側の実測応答時間を表示します。海上・範囲外は「該当なし」
4. WiFi 設定を消すときは `/wifireset` を開いて再起動

## 実装メモ

- 逆ジオコーダの計算は専用タスク（スタック 48 KB）で実行します。Web ハンドラ内（loopTask のスタック）では inflate の作業領域が収まりません
- デコーダの作業バッファは静的確保です。WiFi と併用する構成では、実行時 malloc の失敗がそのまま「全て該当なし」になるため、確保は起動時に固定しています。計算タスクの生成は WiFi 接続後に行います
