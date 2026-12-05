[English](README.en.md) | 日本語

# jma-geocoder-lite

気象庁の予報区等 GIS データ（市町村級）を、緯度経度から引ける 3.7 MB のバイナリパックに変換した逆ジオコーダーです。デコーダは単一ヘッダの C++ で、マイコンから PC まで同じコードが動作します。

| 項目 | 内容 |
|---|---|
| 対象 | 地震・気象・洪水・火山の 4 カテゴリ、市町村級コード（地震 1,894／気象 1,805／洪水 1,741／火山 1,745） |
| パック | GEO1 形式、3,665,495 bytes（元の shp 合計 905 MB の 0.40%）。仕様は [FORMAT.md](FORMAT.md) |
| 精度 | 陸点の 98.91% が元データと完全一致、不一致は全て元境界から 250 m 以内（[ACCURACY.md](ACCURACY.md)） |
| 検索時間 | ESP32-S3 実機で平均 244 ms、PC では 1 ms 以下 |
| 元データ | 気象庁「予報区等 GIS データ」（公共データ利用規約（第 1.0 版））を加工 |

ブラウザで試せるデモ（検証サイト）もあります： https://tada-ssd.github.io/jma-geocoder-lite/

## クイックスタート

パックは `data/` に同梱されているため、ダウンロードは不要です。

```sh
python3 tools/bin2header.py data/geocoder_v2.bin decoder/host/geo_data.h
g++ -O2 -I decoder -I decoder/host decoder/host/example_lookup.cpp -o /tmp/lookup -lz
/tmp/lookup 35.681 139.767
# quake   1310100 千代田区
# weather 1310100 千代田区
# river   1310100 千代田区
# volcano 1310100 千代田区
```

Python（標準ライブラリのみ）でも引けます。

```sh
python3 pipeline/lookup_py.py 35.681 139.767
# {"lat": 35.681, "lon": 139.767, "quake": "1310100", "weather": "1310100", ...}
```

検証ベクタ（218 点）での確認は `decoder/host/example_check.cpp` を同じ手順でビルドして実行してください（参照デコーダと 202/218 一致）。

## 使い方（デコーダ API）

`decoder/geo_impl.h` をインクルードし、パックから生成した `geo_data.h` を同じフォルダに置きます。座標は経度・緯度を 1e5 倍した整数です。

```cpp
#include "geo_impl.h"

// 起動時に1回だけ：パックのヘッダからセクション位置を初期化する
N_ARCS = rd32(B + 4);  N_FACES = rd32(B + 8);  N_AB = rd32(B + 12);
AB_IDX_OFF = rd32(B + 16);  FACES_OFF = rd32(B + 20);  GRID_OFF = rd32(B + 24);
// （辞書走査を含む完全な初期化は decoder/host/example_lookup.cpp の initGeo() を参照）

char out[4][16];
int32_t px = (int32_t)(lon * 100000.0f), py = (int32_t)(lat * 100000.0f);
if (lookupAll(px, py, out) >= 0) {
  // out = {地震, 気象, 洪水, 火山} のコード文字列。該当なしは -1 を返す
}
```

名称が必要な場合は `decoder/names4.h` の表（コード→名称・正式名）を引いてください。依存は inflate（zlib / miniz 等）のみです。

## データの再構築

気象庁が GIS データの版を更新したら、パイプラインで再構築できます。

```sh
python3 pipeline/rebuild.py            # 取得→構築→マージ→パック→名称表→検証→配置
python3 pipeline/rebuild.py --refresh  # 新版の確認と manifest 更新を先に行う
```

構築は都道府県単位の並列処理で、数 GB のメモリと相応の時間を使います。生成記録は `data/PROVENANCE.json` に残ります。

保証の範囲は、manifest と PROVENANCE に記録された検証済み版だけです。異なる版の shp を渡すと警告して停止します（意図した新版のみ `--allow-unverified` で続行）。気象庁サーバーへのアクセスは手動実行時の取得だけで、ポーリングや自動巡回は行いません。

## ドキュメント

- [FORMAT.md](FORMAT.md) - GEO1 パック形式の仕様
- [ACCURACY.md](ACCURACY.md) - 精度検証の方法と結果、信頼範囲マップ
- [data/README.md](data/README.md) - パックの出所と版
- [NOTICE.md](NOTICE.md) - 出典・ライセンスの詳細
- [CONTRIBUTING.md](CONTRIBUTING.md) - コントリビュートの手順

ESP32-S3 向けの実装は姉妹リポジトリ [esp32-jma-geocoder](https://github.com/tada-ssd/esp32-jma-geocoder) にあります。

## ライセンス

コードは MIT ライセンス（`LICENSE`）。データは公共データ利用規約（第 1.0 版）（PDL1.0）に従います。出典は気象庁ホームページ（https://www.data.jma.go.jp/developer/gis.html ）で、本パックは同データを加工して作成したものです。詳細は `NOTICE.md` を参照してください。
