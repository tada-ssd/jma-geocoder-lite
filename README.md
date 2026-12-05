# jma-geocoder-lite

気象庁が公開する防災情報 GIS シェープファイル（市町村級の地域区分）を、マイコンでも引ける軽量なバイナリパックに変換し、緯度経度から地域コードを引く逆ジオコーダーです。

*A lightweight reverse geocoder for Japan Meteorological Agency (JMA) municipality-level area codes. The official GIS shapefiles (~905 MB for the four sets) are packed into a 3.7 MB binary with a portable C decoder; ESP32-S3 is the reference port, the same decoder also builds and runs on PC (Windows/Linux).*

## 特徴

- **小さい**: 4セット合計 905 MB のシェープファイルを 3.67 MB のパック（GEO1 形式）に圧縮。共有アーク＋位相保持型簡略化（許容誤差 250 m）
- **4カテゴリ同時**: 地震・気象・洪水・火山の市町村級コードを1回の検索で全部返す（地震 1,894 コード等、全コードを維持）
- **移植可能**: デコーダは単一ヘッダの C++（依存は inflate のみ）。ESP32 でも PC でも同じコードが動く
- **検証済み**: 元シェープファイルとの全国グリッド照合で陸点の 98.91% が完全一致、不一致は全て元境界から 250 m 以内（詳細は [ACCURACY.md](ACCURACY.md)）
- **更新に追従**: シェープファイルは再配布せず、各自が気象庁から取得する方式。取得（SHA256 検証付き）→構築→パック→検証のパイプラインを同梱し、気象庁の版が上がったら再実行で追従できる

## すぐ試す

パックは `data/` に同梱されています（気象庁データの加工物。利用条件は下記）。

ホスト（PC）で検証ベクタを実行:

```sh
python3 tools/bin2header.py data/geocoder_v2.bin decoder/host/geo_data.h
g++ -O2 -I decoder -I decoder/host decoder/host/example_check.cpp -o /tmp/check -lz
/tmp/check                      # 参照デコーダとの照合 202/218 が目安
g++ -O2 -I decoder -I decoder/host decoder/host/example_lookup.cpp -o /tmp/lookup -lz
/tmp/lookup 35.681 139.767      # 東京駅 → 1310100 千代田区 など4カテゴリ
```

Python 参照デコーダで1点だけ引く場合:

```sh
python3 pipeline/lookup_py.py 35.681 139.767
```

## 構成

| パス | 内容 |
|---|---|
| `data/` | GEO1 パック（標準版＝4カテゴリ／地震のみ版）。出所と条件は `data/README.md` |
| `decoder/` | 移植可能なデコーダ `geo_impl.h` と名称表 `names4.h`。`host/` に PC 用シムと使用例 |
| `pipeline/` | 取得（`fetch_data.py`）→構築（`build_arcs.py` 等）→パック（`pack_geocoder.py`）→検証（`verify_grid.py`） |
| `firmware/` | ESP32-S3 用スケッチ2種：WiFi API 版（ESP が地図ページと `/lookup` を配信）と USB シリアル版 |
| `tools/` | PC 用ツール：ローカル計算サーバ、シリアル版プロキシ、`bin2header.py` |
| `docs/BENCH.md` | StampS3（ESP32-S3）実機ベンチ結果（平均 244 ms、warm 平均 131 ms） |
| `FORMAT.md` | GEO1 パック形式の仕様 |

ファームウェアのビルドには、対象スケッチのフォルダへ `geo_data.h` を生成して置く必要があります:

```sh
python3 tools/bin2header.py data/geocoder_v2.bin firmware/geo-api-esp/geo_data.h
```

## シェープファイルから再構築する

```sh
cd pipeline
python3 fetch_data.py            # 気象庁から4セット取得し SHA256 を検証（約610 MB）
python3 run_parallel.py <dataset-dir> --prefs <都道府県コード列>   # 構築は重い処理です
# 以後 merge_arcs.py → pack_geocoder.py の順。手順の詳細は pipeline/ 内各スクリプト冒頭の docstring を参照
```

構築には数 GB のメモリと相応の時間を使います（都道府県単位に分割して並列実行する前提の構成です）。

## データの出所と条件

- 出典：気象庁「気象データ高度利用ポータル」GIS データ（https://www.data.jma.go.jp/developer/gis/ ）
- 本リポジトリのパックは上記データを加工して作成したものです。気象庁ウェブサイトの利用規約（政府標準利用規約 第2.0版）にしたがって利用してください（出典の記載と、加工した旨の明記が必要です）。詳細は `NOTICE.md` と `data/README.md`。
- 地図ページのタイルは国土地理院「地理院タイル」を使用しています。

## ライセンス

コードは MIT ライセンス（`LICENSE`）。データ（`data/` のパックと名称表の元データ）は気象庁の利用条件に従います。同梱の第三者ソフトウェア（Leaflet、miniz）については `NOTICE.md` を参照してください。
