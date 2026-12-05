# geo-serial-pc（シリアル版プロキシ）

地図ページを PC で配信し、問い合わせを USB シリアル接続の ESP（`firmware/geo-serial-esp/`）へ中継するプロキシです。PC 側では計算しません。

## ビルドと実行

```sh
# Windows (MinGW, 静的リンク)
g++ -O2 -static -o geo_serial_proxy.exe geo_serial_proxy.cpp -lws2_32
geo_serial_proxy.exe          # 既定は COM3。変える場合は geo_serial_proxy.exe COM5
```

起動後 http://127.0.0.1:8766/ を開きます。ESP が未接続の場合は「ESP未接続」と表示されます。
