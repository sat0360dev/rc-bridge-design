"""
RC桁橋 汎用設計計算パッケージ (道路橋示方書 / コンクリート標準示方書 対応)

主要モジュール:
- config: 設計条件・断面・材料・荷重・安全係数の設定データクラス
- materials: コンクリート・鉄筋の材料特性と応力-ひずみ関係、異形棒鋼規格表
- section: 矩形・T形・I形・箱形(中空)断面の幾何特性、配筋、構造細目照査
- structural_analysis: 2D骨組FEMによる断面力・たわみ解析(単純/連続/ゲルバー/ラーメン/変断面対応)
- bending: ファイバー法・等価応力ブロック法による終局曲げ耐力、M-φ関係
- shear: 道路橋示方書/コンクリート標準示方書に基づくせん断耐力・スターラップ設計
- serviceability: 弾性応力度・曲げひび割れ幅・たわみ照査(限界状態1/使用限界状態)
- anchorage: 付着・定着長・標準フック・曲げ内半径の算定
- report: 構造計算書(Markdown)出力および断面図・BMD/SFD描画
- runner: 一貫設計計算の実行
"""

from .config import (
    DesignCode,
    BridgeType,
    SectionType,
    EnvironmentClass,
    CheckScope,
    MaterialConfig,
    SafetyFactors,
    RebarArrangement,
    SectionConfig,
    LoadConfig,
    BridgeConfig,
    DesignConfig,
)
from .runner import run_design, DesignResult

__all__ = [
    "DesignCode",
    "BridgeType",
    "SectionType",
    "EnvironmentClass",
    "CheckScope",
    "MaterialConfig",
    "SafetyFactors",
    "RebarArrangement",
    "SectionConfig",
    "LoadConfig",
    "BridgeConfig",
    "DesignConfig",
    "run_design",
    "DesignResult",
]
