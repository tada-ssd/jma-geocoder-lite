# WebAssembly デモ（検証サイト）

リポジトリのデコーダ（`decoder/geo_impl.h`）を無改造で WebAssembly にコンパイルし、ブラウザで GEO1 パックを検索できるようにしたデモです。公開サイトは GitHub Pages（gh-pages ブランチ）で配信しています。

- `index.html` - 地図（Leaflet / OpenStreetMap）をクリックして検索するページ
- `wasm_main.cpp` - デコーダへの薄いラッパ。パックは実行時に fetch して静的バッファへ読み込み、結果は ESP32 ファームの `/lookup` と同じ JSON 形式で返します
- `geo_data.h` - 実行時ロード用の GEO_DATA 差し替え（通常ビルドでは bin2header.py が生成）
- `build.sh` - emscripten でビルドし、配信ファイル一式を `demo/out/` へ揃えます

ビルドには emscripten が必要です。

```sh
demo/build.sh
```

検索はブラウザ内で完結し、座標はサーバーへ送信されません。ページ上の「検証ベクタを実行」ボタンで、パック埋め込みの 218 点ベクタによる自己テストもブラウザ上で実行できます。
