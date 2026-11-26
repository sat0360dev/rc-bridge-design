"""
RC桁橋 統合設計Webアプリケーション 起動スクリプト
実行方法:
    python3.14 run_web_app.py
起動後、ブラウザで http://127.0.0.1:8501 を開いて操作できます。
"""

import argparse
from web_app.server import start_server


def main() -> None:
    parser = argparse.ArgumentParser(description="RC桁橋 統合設計Webアプリケーションを起動")
    parser.add_argument("--host", default="127.0.0.1", help="待受ホスト (デフォルト: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8501, help="待受ポート (デフォルト: 8501)")
    args = parser.parse_args()
    start_server(host=args.host, port=args.port)


if __name__ == "__main__":
    main()
