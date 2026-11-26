"""
RC桁橋 統合設計Webアプリケーション バックエンドサーバー
Python標準ライブラリ (http.server) のみで動作し、rc_bridge_design.web_api を直接呼び出す。
"""

from __future__ import annotations

import json
import mimetypes
import os
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlparse

from rc_bridge_design.config import DesignCode
from rc_bridge_design.web_api import (
    config_from_dict,
    get_factors_preset,
    get_presets,
    run_and_serialize,
)
from compare_cases import build_comparison_cases

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class RCBridgeRequestHandler(BaseHTTPRequestHandler):
    """REST API + 静的ファイル配信ハンドラ"""

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, status: int, payload: Any) -> None:
        def _default(o: Any) -> Any:
            if hasattr(o, "item"):
                return o.item()
            return str(o)

        body = json.dumps(payload, ensure_ascii=False, default=_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, filepath: str) -> None:
        if not os.path.isfile(filepath):
            self.send_error(404, "File Not Found")
            return
        ctype, _ = mimetypes.guess_type(filepath)
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"
        with open(filepath, "rb") as f:
            data = f.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/" or path == "/index.html":
            self._send_file(os.path.join(STATIC_DIR, "index.html"))
            return
        if path in ("/style.css", "/app.js"):
            self._send_file(os.path.join(STATIC_DIR, path.lstrip("/")))
            return
        if path.startswith("/static/"):
            rel = path[len("/static/"):]
            safe_path = os.path.normpath(os.path.join(STATIC_DIR, rel))
            if safe_path.startswith(STATIC_DIR):
                self._send_file(safe_path)
            else:
                self.send_error(403, "Forbidden")
            return
        if path == "/api/presets":
            self._send_json(200, {"presets": get_presets()})
            return
        if path == "/api/factors_preset":
            self._send_json(200, get_factors_preset())
            return
        if path == "/api/health":
            self._send_json(200, {"status": "ok"})
            return

        self.send_error(404, "Not Found")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        try:
            body = json.loads(raw.decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": f"JSONパースエラー: {e}"})
            return

        if path == "/api/calculate":
            try:
                cfg = config_from_dict(body)
                data = run_and_serialize(cfg, include_mphi=True)
                self._send_json(200, data)
            except Exception as e:
                self._send_json(400, {"error": str(e), "trace": traceback.format_exc()})
            return

        if path == "/api/compare_default":
            try:
                code = DesignCode(str(body.get("code", "JRA")).upper())
                cases = build_comparison_cases(code)
                results = [run_and_serialize(c, include_mphi=False) for c in cases]
                self._send_json(200, {"results": results})
            except Exception as e:
                self._send_json(400, {"error": str(e), "trace": traceback.format_exc()})
            return

        if path == "/api/compare_configs":
            try:
                cfg_dicts = body.get("configs", [])
                if not isinstance(cfg_dicts, list) or not cfg_dicts:
                    raise ValueError("比較対象の設定リスト(configs)が空です。")
                results = [
                    run_and_serialize(config_from_dict(cd), include_mphi=False)
                    for cd in cfg_dicts
                ]
                self._send_json(200, {"results": results})
            except Exception as e:
                self._send_json(400, {"error": str(e), "trace": traceback.format_exc()})
            return

        self.send_error(404, "Not Found")


def start_server(host: str = "127.0.0.1", port: int = 8501) -> None:
    server = ThreadingHTTPServer((host, port), RCBridgeRequestHandler)
    print("=" * 64)
    print(f"RC桁橋 統合設計Webアプリケーションを起動しました")
    print(f"  URL: http://{host}:{port}")
    print("  終了するには Ctrl+C を押してください。")
    print("=" * 64)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nサーバーを停止しました。")
    finally:
        server.server_close()
