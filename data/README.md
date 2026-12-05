# data/ — GEO1 パック

気象庁の市町村級シェープファイルを加工して作成した逆ジオコーダ用パックです。形式は `FORMAT.md`、精度は `ACCURACY.md` を参照してください。

| ファイル | 内容 | サイズ | MD5 |
|---|---|---|---|
| `geocoder_v2.bin` | 標準版：地震・気象・洪水・火山の4カテゴリ | 3,665,495 bytes | 4a3ed333fba1f192b4c9f14a5181ee2b |
| `geocoder_quake.bin` | 地震カテゴリのみ（他カテゴリは空） | 3,658,769 bytes | 0a6da471dd66538f1d7b7b5a313f4092 |

## 出所

出典：気象庁ホームページ（https://www.data.jma.go.jp/developer/gis.html ）で公開されている予報区等 GIS データ。以下の4セットを重ね合わせて構築しました（版はファイル名の日付。完全な URL と SHA256 は `pipeline/manifest.json`）。

| セット | 版（zip） |
|---|---|
| 市町村等（地震津波関係） | 20241128_AreaInformationCity_quake_GIS.zip |
| 市町村等（気象警報等） | 20261202_AreaInformationCity_weather_GIS.zip |
| 市町村等（指定河川洪水予報） | 20241025_AreaInformationCity_river_GIS.zip |
| 市町村等（火山関係） | 20241226_AreaInformationCity_volcano_GIS.zip |

本パックは上記データを加工して作成したものです（簡略化（許容誤差 250 m）と再符号化を行っています）。利用条件は公共データ利用規約（第1.0版）（PDL1.0）に従います。出典と加工の記載、地理院データに関する承認表記については `NOTICE.md` を参照してください。

機械可読な生成記録は `data/PROVENANCE.json`（元の版・SHA256・パックの統計。`pipeline/rebuild.py` が生成時に更新します）。新しい版のシェープファイルで作り直す場合は `pipeline/rebuild.py --refresh` から再実行できます。
