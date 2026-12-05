# geo-serial-esp（USB シリアル版ファームウェア）

WiFi を使わず、USB CDC シリアルで逆ジオコーダ問い合わせに応答する ESP32-S3 ファームウェアです。PC 側は `tools/geo-serial-pc/` のプロキシが地図ページを配信し、問い合わせをシリアルへ中継します（PC は計算しません）。

## ビルドと書き込み

```sh
python3 ../../tools/bin2header.py ../../data/geocoder_v2.bin geo_data.h
arduino-cli compile --fqbn esp32:esp32:esp32s3:FlashSize=8M,PartitionScheme=custom,CDCOnBoot=cdc .
arduino-cli upload  --fqbn esp32:esp32:esp32s3:FlashSize=8M,PartitionScheme=custom,CDCOnBoot=cdc -p <PORT> .
```

## プロトコル

115200 baud、1行1リクエスト（改行終端）:

- `PING` → `{"ok":true}`
- `<lat> <lon>`（空白区切り）→ `{"lat":…,"lon":…,"quake":"1310300","quake_name":"港区","weather":…,"river":…,"volcano":…,"us":1234}`（海上・範囲外は各コードが null）
- 起動時に `{"ready":true,"device":"geo-serial-esp"}` を1行出します

計算は専用タスク（スタック 96 KB）で実行します。
