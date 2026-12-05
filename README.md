# jma-geocoder-lite

気象庁が公開する防災情報 GIS シェープファイル（市町村級の地域区分）を軽量なバイナリパック（GEO1 形式）に変換し、緯度経度から地域コードを引く逆ジオコーダーです。4セット合計 905 MB のシェープファイルが 3.67 MB のパックになり、デコーダは単一ヘッダの C++ で、ESP32 等のマイコンから PC まで同じコードで動作します。

*A lightweight reverse geocoder for Japan Meteorological Agency (JMA) municipality-level warning areas. The official GIS shapefiles (905 MB in total) are packed into a 3.7 MB binary (GEO1 format) with a portable single-header C++ decoder.*

## Getting Started（導入）

開発とテストの目的で、ローカルマシン上でプロジェクトのコピーを作成して実行する手順を示します。

パック（`data/geocoder_v2.bin`）はリポジトリに含まれているため、試すだけならデータのダウンロードは不要です。

### Prerequisites（前提条件）

- ホスト用デコーダのビルド：C++ コンパイラ（g++ 等）と zlib 開発ファイル
- Python 参照実装とパイプライン：Python 3.11 以上。パイプラインの実行には uv（PEP 723 の依存解決に使用）
- シェープファイルから再構築する場合：数 GB の空きメモリとディスク容量

### Installing（インストール）

ホスト（PC）でデコーダをビルドし、検証ベクタを実行するまでの手順です。

1. パックから C ヘッダを生成します。

```
python3 tools/bin2header.py data/geocoder_v2.bin decoder/host/geo_data.h
```

2. 検証用プログラムをビルドします。

```
g++ -O2 -I decoder -I decoder/host decoder/host/example_check.cpp -o /tmp/check -lz
```

3. 実行します。パックに同梱された検証ベクタ 218 点について、参照デコーダとの一致数が表示されます。

```
/tmp/check
# lookup: 202/218 correct, avg ... us, max ... us
```

4. 任意の座標を引く例です。

```
g++ -O2 -I decoder -I decoder/host decoder/host/example_lookup.cpp -o /tmp/lookup -lz
/tmp/lookup 35.681 139.767
# quake   1310100 千代田区
# weather 1310100 千代田区
# river   1310100 千代田区
# volcano 1310100 千代田区
```

Python だけでも引けます（標準ライブラリのみ）。

```
python3 pipeline/lookup_py.py 35.681 139.767
```

## Running the tests（テストの実行）

### Break down into end to end tests（テストの詳細説明）

- `decoder/host/example_check.cpp`：パック生成時に採取した検証ベクタ（218 点）でデコーダを検証します。202/218 は参照デコーダ（Python）との一致数で、残りは境界付近で隣の面に落ちる点です
- 精度検証：元シェープファイルとの全国グリッド照合（0.005 度、陸点 1,524,875 点）で 98.91% が完全一致、不一致は全て元境界から 250 m 以内でした。方法と結果は `ACCURACY.md`、再現用スクリプトは `pipeline/verify_grid.py` と `pipeline/lookup_ref.py` です
- GitHub Actions（`.github/workflows/ci.yml`）が push のたびに上記のビルドと検証を実行します

### And coding style tests（コーディングスタイルのテスト）

標準ライブラリのみで書かれたツールは CI で `python3 -m py_compile` による構文チェックを行います。リンタの強制はありません。

## Deployment（デプロイ方法）

### 自分のプロジェクトへの組み込み

`decoder/geo_impl.h`（と名称が必要な場合は `decoder/names4.h`）をプロジェクトにコピーし、使用するパックから `tools/bin2header.py` で `geo_data.h` を生成して同じフォルダに置いてください。デコーダの依存は inflate（zlib / miniz 等）のみです。ESP32-S3 向けの完成した実装は姉妹リポジトリ [esp32-jma-geocoder](https://github.com/tada-ssd/esp32-jma-geocoder) にあります。

### データの再構築（気象庁の版更新への追従）

駆動スクリプト `pipeline/rebuild.py` が、取得→構築→マージ→パック→名称表→検証→配置を通します。

```
python3 pipeline/rebuild.py               # 現在の manifest の版で再構築
python3 pipeline/rebuild.py --refresh     # 気象庁の新版を確認して取り込んでから再構築
```

生成のたびに `data/PROVENANCE.json`（元の版・SHA256・パック統計）が更新されます。

気象庁サーバーへのアクセスは、データ取得のための手動実行のときだけです。ポーリング、自動巡回、定期ダウンロードは行いません。取得した zip は SHA256 が一致する限り再ダウンロードせず、版の確認（`--refresh`）もページを 1 回読むだけです。アクセスの際は User-Agent でツール名を名乗ります。

動作保証の範囲：精度の保証（`ACCURACY.md` の数値）が及ぶのは、`pipeline/manifest.json` と `data/PROVENANCE.json` に記録された検証済み版のシェープファイルだけです。記録と異なる shp（サイズ／レコード数／SHA256 のいずれかが不一致）を渡すと、取得・構築の各段階で警告を表示して停止します。意図した新版である場合のみ `--allow-unverified` を付けて続行してください（その場合も、検証を通して PROVENANCE が再生成されるまでは未検証扱いです）。

## Built With（ビルド方法）

- Python 3.11+（パイプライン。依存は PEP 723 で宣言し uv で解決）
- shapely / pyshp / pyproj（シェープファイルの処理と座標変換）
- C++（デコーダ。zlib はホスト用、ESP32 では ROM の tinfl を使用）
- Leaflet 1.9.4（`tools/` の地図ページ）

## Contributing（コントリビュート）

プルリクエストのプロセスについては `CONTRIBUTING.md` を参照してください。

## Versioning（バージョン管理）

バージョン管理には SemVer を使用します。利用可能なバージョンについては、このリポジトリのタグを参照してください。データパックの版は、元の気象庁データの版とともに `data/PROVENANCE.json` に記録されます。

## Authors（著者）

- **tada-ssd** - *初期作業*

## License（ライセンス）

コードは MIT ライセンスの下でライセンスされています。詳細は `LICENSE` ファイルを参照してください。

データ（`data/` のパックと名称表の元データ）は気象庁の利用条件（政府標準利用規約 第 2.0 版）に従います。詳細は `NOTICE.md` を参照してください。

## Acknowledgments（謝辞）

- 気象庁 - 防災情報 GIS データの公開
- 国土地理院 - 地理院タイル
- Leaflet / miniz の各プロジェクト
