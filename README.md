# RC桁橋 汎用設計計算スタジオ

道路橋示方書（III コンクリート橋・コンクリート部材編：`JRA`）および コンクリート標準示方書（`JSCE`）に対応した、RC桁橋の汎用設計計算システムです。
単体のPythonプログラムとしてCLI実行できるほか、ブラウザ上のWebアプリ（ローカルサーバー版／GitHub Pages上のPyodideブラウザ完結版）として操作できます。

## 主な機能
- **構造形式**：単純桁（単径間・多径間）、連続桁、ゲルバー桁（内部ヒンジ）、ラーメン橋、変断面（ハンチ）
- **断面形状**：矩形（`RECT`）、T形（`T`）、I形（`I`）、箱形・中空（`BOX`）
- **設計計算・照査**：2D骨組FEM解析、終局曲げ（ファイバー法・等価応力ブロック法・$M-\phi$曲線）、せん断、使用限界状態（応力度・曲げひび割れ幅・たわみ）、構造細目、付着・定着
- **プロジェクト管理・比較**：複数案の保存、名前順ソート、チェックボックスによる比較絞り込み、`.json` / 計算書 `.md` のエクスポート＆再読込

---

## GitHub Pages で公開・共有する手順（サーバー不要）

`docs/` フォルダに Pyodide（WebAssembly上のPython）で完結する静的サイト一式を収録しています。

1. このリポジトリを GitHub にプッシュします（`.gitignore` によりローカルのPDFや出力物は除外されます）。
2. GitHub のリポジトリページで **Settings → Pages** を開きます。
3. **Build and deployment** の Source を **Deploy from a branch** にし、Branch を **`main`**、Folder を **`/docs`** に設定して **Save** を押します。
4. 数分後に表示される URL（`https://<ユーザー名>.github.io/<リポジトリ名>/`）を共有すれば、相手はPythonのインストール不要でブラウザ上からそのまま利用できます。

> PythonコードやUIを修正した後は、以下を実行して `docs/` を最新化してからプッシュしてください。
> ```bash
> python build_github_pages.py
> ```

---

## ローカル環境での実行方法

### 1. 必要パッケージのインストール
```bash
pip install -r requirements.txt
```

### 2. Webアプリケーションとして起動
```bash
python run_web_app.py
```
ブラウザで `http://127.0.0.1:8501` を開いてください。

### 3. Pythonスクリプト単体で実行
```bash
# 単一案の設計計算・計算書(Markdown)・グラフ(PNG)出力
python main_design.py

# 複数橋梁案の一括比較
python compare_cases.py

# 理論解・参考資料例題との精度検証
python verify_with_reference.py
```
