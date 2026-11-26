"""
GitHub Pages 公開用静的サイト (docs/) ビルドスクリプト
web_app/static/ のフロントエンドと rc_bridge_design/ のPythonモジュールを
docs/ に同期する (Pyodide でブラウザ完結動作させるため)。

実行方法:
    python3.14 build_github_pages.py
"""

from __future__ import annotations

import os
import shutil

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_SRC = os.path.join(ROOT_DIR, "web_app", "static")
PY_SRC = os.path.join(ROOT_DIR, "rc_bridge_design")
DOCS_DIR = os.path.join(ROOT_DIR, "docs")
DOCS_PY_DIR = os.path.join(DOCS_DIR, "py", "rc_bridge_design")


def build_docs() -> None:
    os.makedirs(DOCS_DIR, exist_ok=True)
    if os.path.exists(DOCS_PY_DIR):
        shutil.rmtree(DOCS_PY_DIR)
    os.makedirs(DOCS_PY_DIR, exist_ok=True)

    # .nojekyll (GitHub Pages で __init__.py 等の先頭アンダースコアファイルが除外されないようにする)
    with open(os.path.join(DOCS_DIR, ".nojekyll"), "w", encoding="utf-8") as f:
        f.write("")

    # 静的ファイルコピー
    for fname in ["index.html", "style.css", "app.js"]:
        shutil.copy2(os.path.join(STATIC_SRC, fname), os.path.join(DOCS_DIR, fname))

    # Python パッケージコピー
    copied_py = []
    for fname in sorted(os.listdir(PY_SRC)):
        if fname.endswith(".py"):
            shutil.copy2(os.path.join(PY_SRC, fname), os.path.join(DOCS_PY_DIR, fname))
            copied_py.append(fname)

    print("=" * 60)
    print("GitHub Pages 用静的サイト (docs/) を生成しました")
    print(f"  出力先: {DOCS_DIR}")
    print(f"  Pythonファイル ({len(copied_py)}件): {', '.join(copied_py)}")
    print("=" * 60)


if __name__ == "__main__":
    build_docs()
