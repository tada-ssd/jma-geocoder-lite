# geo-lookup-pc（PC ローカル計算版）

PC 上で逆ジオコーダを計算する HTTP サーバです（ESP 版と同じデコーダコードを PC でビルドしたもの）。地震カテゴリのみ・名称付きで結果を返します。4カテゴリ版は ESP 版（`firmware/`）か `decoder/host/example_lookup.cpp` を使ってください。

## ビルド

```sh
# パックから geo_data.h を生成
python3 ../bin2header.py ../../data/geocoder_v2.bin geo_data.h
# Windows (MinGW, 静的リンク)
g++ -O2 -I. -static -o geo_lookup.exe geo_server.cpp -lws2_32 -lz
# Linux
g++ -O2 -I. -o geo_lookup geo_server.cpp -lz
```

## 使い方

`geo_lookup.exe` を起動すると http://127.0.0.1:8766/ で地図ページが開きます（Windows ではブラウザが自動で開きます）。地図クリックまたは緯度経度入力で、コード・名称・応答時間を表示します。
