"""
複数橋梁案の一括比較・最適案検討スクリプト
課題文の案1〜案5（単純桁・3径間連続桁・3径間単純桁・3径間ゲルバー桁・3径間ラーメン橋）や
変断面(ハンチ)・断面形状(矩形/T/I/箱形)の違いを一括で構造解析・設計照査し、
比較表(Markdown)およびBMD比較グラフを出力する。

実行方法:
    python3.14 compare_cases.py
"""

from __future__ import annotations

import os
from typing import List, Tuple

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from rc_bridge_design import (
    BridgeConfig,
    BridgeType,
    CheckScope,
    DesignCode,
    DesignConfig,
    DesignResult,
    EnvironmentClass,
    LoadConfig,
    MaterialConfig,
    RebarArrangement,
    SafetyFactors,
    SectionConfig,
    SectionType,
    run_design,
)
from rc_bridge_design.report import _setup_japanese_font
from rc_bridge_design.web_api import config_from_dict, get_presets


def build_comparison_cases(code: DesignCode = DesignCode.JRA) -> List[DesignConfig]:
    """比較する複数橋梁案のリストを作成 (web_api.get_presets() の案1〜案5と整合)"""
    presets = get_presets()[:6]  # 案1〜案5
    cases: List[DesignConfig] = []
    for p in presets:
        cfg = config_from_dict(p["config"])
        if cfg.code != code:
            cfg.code = code
            cfg.factors = SafetyFactors.for_code(code)
        cases.append(cfg)
    return cases


def main() -> None:
    cases = build_comparison_cases(DesignCode.JRA)
    results: List[DesignResult] = [run_design(c) for c in cases]

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(out_dir, exist_ok=True)

    # Markdown比較表生成
    lines = [
        "# RC桁橋 複数橋梁案 比較サマリー (道路橋示方書モード)",
        "",
        "| 案 | 桁高 h (mm) | コンクリート量 (m³) | 最大正曲げ Md(+) (kN·m) | 最大負曲げ Md(-) (kN·m) | 正曲げ比 | 負曲げ比 | せん断比 | 活荷重たわみ (mm) | 終局曲げ+細目 | 全照査 |",
        "| :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: |",
    ]

    print("=" * 115)
    print(f"{'案':<38} | {'Vol(m3)':>7} | {'Md+(kNm)':>9} | {'Md-(kNm)':>9} | {'正比':>5} | {'負比':>5} | {'剪比':>5} | {'δL(mm)':>6} | {'曲げ':>4} | {'全項':>4}")
    print("-" * 115)

    for res in results:
        cfg = res.config
        ana = res.analysis
        h_str = f"{cfg.section.h:.0f}" + (f"~{cfg.bridge.h_support:.0f}" if cfg.bridge.variable_depth else "")
        pos_r = res.bending_pos_fiber.ratio
        neg_r = res.bending_neg_fiber.ratio if res.bending_neg_fiber else 0.0
        sh_r = res.shear_check.shear_ratio
        sh_str = f"{sh_r:.2f}{'(参考)' if res.check_scope == CheckScope.BENDING_ONLY else ''}"
        df_str = f"{ana.max_deflection_live_mm:.1f}{'(参考)' if res.check_scope == CheckScope.BENDING_ONLY else ''}"
        ok_b = "OK" if (res.ok_bending_uls and res.ok_detailing) else "NG"
        ok_a = "OK" if res.ok_all else "NG"

        print(f"{cfg.project_name:<38} | {ana.total_concrete_volume_m3:7.1f} | "
              f"{ana.max_pos_moment_uls:9.0f} | {abs(ana.max_neg_moment_uls):9.0f} | "
              f"{pos_r:5.2f} | {neg_r:5.2f} | {sh_str:>9} | {df_str:>9} | {ok_b:>4} | {ok_a:>4}")

        lines.append(
            f"| {cfg.project_name} | {h_str} | {ana.total_concrete_volume_m3:.1f} | "
            f"{ana.max_pos_moment_uls:.0f} | {abs(ana.max_neg_moment_uls):.0f} | "
            f"{pos_r:.3f} | {neg_r:.3f} | {sh_r:.3f}{' (参考)' if res.check_scope == CheckScope.BENDING_ONLY else ''} | "
            f"{ana.max_deflection_live_mm:.1f}{' (参考)' if res.check_scope == CheckScope.BENDING_ONLY else ''} | {ok_b} | {ok_a} |"
        )
    print("=" * 115)

    md_path = os.path.join(out_dir, "comparison_summary.md")
    with open(md_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    # 案2〜5 のBMD比較プロット (案1は桁違いに大きいため別途または分けて表示)
    _setup_japanese_font()
    fig, ax = plt.subplots(figsize=(11, 5.5))
    for res in results[1:]:
        ax.plot(res.analysis.x_m, res.analysis.m_uls_max, lw=1.7, label=res.config.project_name)
    ax.axhline(0, color="black", lw=0.8)
    ax.invert_yaxis()
    ax.set_title("3径間系 橋梁案の曲げモーメント分布 (BMD) 比較", fontsize=12)
    ax.set_xlabel("橋軸方向位置 x (m)")
    ax.set_ylabel("曲げモーメント M (kN·m) [下側引張が正]")
    ax.grid(True, ls=":", alpha=0.6)
    ax.legend(loc="best", fontsize=8.5)
    plt.tight_layout()
    bmd_path = os.path.join(out_dir, "comparison_bmd.png")
    fig.savefig(bmd_path, dpi=150)
    plt.close(fig)

    print(f"比較レポート出力: {md_path}")
    print(f"BMD比較グラフ出力: {bmd_path}")


if __name__ == "__main__":
    main()
