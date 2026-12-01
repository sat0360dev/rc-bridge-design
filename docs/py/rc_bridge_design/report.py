"""
構造計算書レポート生成および図表描画モジュール
- Markdown形式の構造計算書出力
- BMD / SFD / たわみ図 の描画 (matplotlib)
- 断面形状・配筋図の描画 (matplotlib)
- M-φ (曲げモーメント-曲率) 曲線の描画 (matplotlib)
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from enum import Enum
from typing import Any, Optional

from .bending import calc_moment_curvature
from .config import CheckScope, SectionType
from .runner import DesignResult
from .section import RCSection


def _import_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.patches as patches
    import numpy as np

    for font in ["Yu Gothic", "Meiryo", "MS Gothic", "IPAGothic", "Noto Sans CJK JP", "DejaVu Sans"]:
        try:
            plt.rcParams["font.family"] = font
            break
        except Exception:
            continue
    plt.rcParams["axes.unicode_minus"] = False
    return plt, patches, np


def _setup_japanese_font() -> None:
    """後方互換用フォント設定ヘルパー"""
    _import_matplotlib()


def _status(ok: bool) -> str:
    return "OK" if ok else "**NG**"


def generate_markdown_report(result: DesignResult, filepath: Optional[str] = None) -> str:
    """DesignResult から構造計算書 (Markdown) を生成する"""
    cfg = result.config
    mat = cfg.material
    fac = cfg.factors
    assert fac is not None
    sec = result.section_midspan
    ana = result.analysis

    is_bend_only = (result.check_scope == CheckScope.BENDING_ONLY)
    scope_label = "曲げ主体 (終局曲げ + 構造細目のみ判定)" if is_bend_only else "全項目 (終局曲げ + 構造細目 + せん断 + 使用限界状態)"

    lines = []
    lines.append(f"# {cfg.project_name} — RC桁橋 構造計算書")
    lines.append("")
    lines.append(f"- **準拠基準モード**: `{cfg.code.value}` (道路橋示方書 / コンクリート標準示方書)")
    lines.append(f"- **照査範囲**: `{result.check_scope.value}` ({scope_label})")
    lines.append(f"- **構造形式**: `{cfg.bridge.bridge_type.value}` / スパン割: `{cfg.bridge.spans}` m (橋長 {sum(cfg.bridge.spans):.2f} m)")
    lines.append(f"- **断面形状**: `{cfg.section.section_type.value}` / 桁高 `h = {sec.h:.0f}` mm"
                 + (f" (支点上変断面 `h_sup = {result.section_support.h:.0f}` mm)" if cfg.bridge.variable_depth else ""))
    lines.append(f"- **環境区分**: `{cfg.environment.value}`")
    lines.append("")

    # 総合判定サマリー
    lines.append("## 1. 総合照査結果サマリー")
    lines.append("")
    lines.append(f"> 照査範囲: **{scope_label}**")
    lines.append("")
    lines.append("| 照査項目 | 判定 | 備考 |")
    lines.append("| :--- | :---: | :--- |")
    lines.append(f"| 終局曲げ照査 (正・負曲げ + 鉄筋比) | {_status(result.ok_bending_uls)} | "
                 f"正曲げ比={result.bending_pos_fiber.ratio:.3f}"
                 + (f", 負曲げ比={result.bending_neg_fiber.ratio:.3f}" if result.bending_neg_fiber else "") + " |")
    lines.append(f"| 構造細目 (かぶり・あき・最小厚) | {_status(result.ok_detailing)} | "
                 f"{sum(1 for d in result.detailing_checks if d.ok)}/{len(result.detailing_checks)} 項目適合 |")
    shear_status_str = f"参考 (判定対象外: {_status(result.ok_shear)})" if is_bend_only else _status(result.ok_shear)
    sls_status_str = f"参考 (判定対象外: {_status(result.ok_sls)})" if is_bend_only else _status(result.ok_sls)
    lines.append(f"| せん断照査 (耐力・斜め圧縮・細目) | {shear_status_str} | "
                 f"せん断比={result.shear_check.shear_ratio:.3f}, 斜め圧縮比={result.shear_check.web_crush_ratio:.3f} |")
    lines.append(f"| 使用限界状態 (応力度・ひび割れ・たわみ) | {sls_status_str} | "
                 f"正曲げw={result.sls_pos.crack_width_mm:.3f}mm (wa={result.sls_pos.allowable_crack_width_mm:.3f}mm), "
                 f"たわみ={result.deflection_check.delta_live_mm:.1f}mm |")
    lines.append(f"| **総合判定** | {_status(result.ok_all)} | コンクリート体積 {ana.total_concrete_volume_m3:.2f} m³ |")
    lines.append("")

    # 活荷重の載荷方法記述
    lcfg = cfg.loads
    if lcfg.use_moving_live_load:
        live_desc = (
            f"全径間一様載荷に加え、径間組合せ載荷(市松載荷)および主荷重 p1={lcfg.p1_load:.1f} kN/m"
            f"(載荷長 D={lcfg.p1_length:.1f} m, 衝撃係数 i={lcfg.impact_factor:.2f}) の移動載荷による包絡値"
        )
    else:
        live_desc = (
            f"上載荷重 {lcfg.w_live_uniform:.1f} kN/m を全径間に一様載荷"
            f"（径間ごとの市松載荷・移動載荷は考慮しない）"
        )

    # 設計条件
    lines.append("## 2. 設計条件・材料特性・安全係数")
    lines.append("")
    lines.append("| 項目 | 値 | 単位 |")
    lines.append("| :--- | ---: | :--- |")
    lines.append(f"| コンクリート設計基準強度 f'ck | {mat.fck:.1f} | N/mm² |")
    lines.append(f"| コンクリートヤング係数 Ec | {mat.resolved_ec():.0f} | N/mm² |")
    lines.append(f"| 主鉄筋鋼種 / 降伏強度 fyk | {mat.steel_grade} / {mat.resolved_fyk():.1f} | N/mm² |")
    lines.append(f"| 鉄筋ヤング係数 Es / ヤング係数比 n | {mat.es:.0f} / {mat.resolved_n(cfg.code):.2f} | N/mm² / - |")
    lines.append(f"| 鉄筋コンクリート単位体積重量 γ_rc | {mat.gamma_rc:.2f} | kN/m³ |")
    lines.append(f"| 粗骨材最大寸法 Gmax | {mat.g_max:.1f} | mm |")
    lines.append(f"| 平均桁自重 (自動計算) | {ana.avg_self_weight_kn_m:.2f} | kN/m |")
    lines.append(f"| 付加死荷重 / 上載活荷重 | {cfg.loads.w_dead_extra:.2f} / {cfg.loads.w_live_uniform:.2f} | kN/m |")
    lines.append(f"| 活荷重の載荷方法 | {live_desc} | - |")
    lines.append(f"| 荷重係数 (自重 γfd1 / 付加 γfd2 / 活荷重 γfl) | {fac.gamma_fd1:.2f} / {fac.gamma_fd2:.2f} / {fac.gamma_fl:.2f} | - |")
    lines.append(f"| 材料・部材・抵抗係数 (γc / γs / γb / φb / φs) | {fac.gamma_c:.2f} / {fac.gamma_s:.2f} / {fac.gamma_b_bending:.2f} / {fac.phi_b:.2f} / {fac.phi_s:.2f} | - |")
    lines.append(f"| 構造解析係数 γa / 構造物係数 γi | {fac.gamma_a:.2f} / {fac.gamma_i:.2f} | - |")
    lines.append("")

    # 断面諸元・構造細目
    lines.append("## 3. 断面諸元および構造細目照査")
    lines.append("")
    lines.append(f"- 断面積 `A = {sec.area_mm2():.0f}` mm² (`{sec.area_m2():.4f}` m²), "
                 f"図心 `yG = {sec.centroid_y_from_top():.1f}` mm, "
                 f"全断面二次モーメント `Ig = {sec.inertia_gross_m4():.5f}` m⁴")
    lines.append(f"- 下側主鉄筋: `{cfg.section.bottom_rebar.bar_name}` × `{cfg.section.bottom_rebar.layers}` "
                 f"(計 {sum(cfg.section.bottom_rebar.layers)} 本, `As = {sec.total_bottom_steel_area():.1f}` mm², "
                 f"有効高さ `d = {sec.effective_depth_positive():.1f}` mm)")
    lines.append(f"- 上側主鉄筋: `{cfg.section.top_rebar.bar_name}` × `{cfg.section.top_rebar.layers}` "
                 f"(計 {sum(cfg.section.top_rebar.layers)} 本, `As' = {sec.total_top_steel_area():.1f}` mm², "
                 f"負曲げ有効高さ `d = {sec.effective_depth_negative():.1f}` mm)")
    lines.append("")
    lines.append("| 細目項目 | 実際値 | 規定値 | 判定 | 備考 |")
    lines.append("| :--- | ---: | ---: | :---: | :--- |")
    for item in result.detailing_checks:
        lines.append(
            f"| {item.name} | {item.actual:.1f} {item.unit} | {item.operator} {item.limit:.1f} {item.unit} | "
            f"{_status(item.ok)} | {item.note} |"
        )
    lines.append("")

    # 構造解析結果
    lines.append("## 4. 構造解析結果 (2D骨組FEM)")
    lines.append("")
    lines.append(f"- **載荷条件**: {live_desc}")
    lines.append("")
    lines.append("| 断面力・変位 | 最大値 | 発生位置 x | 備考 |")
    lines.append("| :--- | ---: | ---: | :--- |")
    lines.append(f"| ULS 最大正曲げモーメント Md(+) | {ana.max_pos_moment_uls:.1f} kN·m | {ana.max_pos_moment_x:.2f} m | 下側引張 |")
    lines.append(f"| ULS 最大負曲げモーメント Md(-) | {ana.max_neg_moment_uls:.1f} kN·m | {ana.max_neg_moment_x:.2f} m | 上側引張 |")
    lines.append(f"| ULS 最大せん断力 |Vd| | {ana.max_shear_uls:.1f} kN | {ana.max_shear_x:.2f} m | - |")
    lines.append(f"| SLS 最大正 / 負曲げモーメント | {ana.max_pos_moment_sls:.1f} / {ana.max_neg_moment_sls:.1f} kN·m | - | 使用限界状態 |")
    lines.append(f"| 活荷重最大たわみ δL (全荷重 δ) | {ana.max_deflection_live_mm:.2f} mm ({ana.max_deflection_sls_mm:.2f} mm) | - | 許容 L/{result.deflection_check.limit_ratio:.0f} = {result.deflection_check.delta_limit_mm:.1f} mm |")
    lines.append("")

    # 終局曲げ照査
    lines.append("## 5. 終局曲げ照査 (限界状態3)")
    lines.append("")
    lines.append("| 照査ケース | 解析手法 | 作用 |Md| (kN·m) | 耐力 Mu (kN·m) | 設計耐力 Mud (kN·m) | 中立軸 x (mm) | 照査比 γi|Md|/Mud | 判定 |")
    lines.append("| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: |")
    for b in [result.bending_pos_fiber, result.bending_pos_block, result.bending_neg_fiber, result.bending_neg_block]:
        if b is None:
            continue
        lines.append(
            f"| {b.direction} | {b.method} | {b.m_d_knm:.1f} | {b.m_u_knm:.1f} | "
            f"{b.m_ud_knm:.1f} | {b.neutral_axis_x_mm:.1f} | {b.ratio:.3f} | {_status(b.ok)} |"
        )
    lines.append("")
    lines.append("### 引張鉄筋比・つり合い鉄筋比照査 (`0.003 <= pt <= 0.75 * ptb`, `ptb = pb + pf`)")
    lines.append("")
    lines.append("| 照査ケース | pt = As/(bw·d) | pb | pf (フランジ) | ptb | 上限 0.75·ptb | 判定 |")
    lines.append("| :--- | ---: | ---: | ---: | ---: | ---: | :---: |")
    for b in [result.bending_pos_fiber, result.bending_neg_fiber]:
        if b is None:
            continue
        lines.append(
            f"| {b.direction} | {b.pt:.5f} | {b.pb:.5f} | {b.pf:.5f} | {b.ptb:.5f} | {0.75 * b.ptb:.5f} | {_status(b.pt_ok)} |"
        )
    lines.append("")
    # せん断照査
    sh = result.shear_check
    lines.append("## 6. せん断照査")
    lines.append("")
    lines.append("| 項目 | 値 | 判定 / 備考 |")
    lines.append("| :--- | ---: | :--- |")
    lines.append(f"| 設計せん断力 γi|Vd| | {sh.v_design_demand_kn:.1f} kN | |Vd| = {sh.v_d_kn:.1f} kN |")
    lines.append(f"| コンクリート負担耐力 Vcd (φsSc) | {sh.v_cd_kn:.1f} kN | 補強筋要否: {'必要' if sh.stirrup_required_by_calc else '計算上不要(最小配筋)'} |")
    lines.append(f"| スターラップ負担耐力 Vsd (φsSs) | {sh.v_sd_kn:.1f} kN | {sh.stirrup_bar}×{sh.stirrup_legs}本組 @{sh.stirrup_spacing_mm:.0f}mm |")
    lines.append(f"| 合計設計せん断耐力 Vud | {sh.v_ud_kn:.1f} kN | 照査比 = {sh.shear_ratio:.3f} ({_status(sh.ok_strength)}) |")
    lines.append(f"| 斜め圧縮破壊上限 Vwcd | {sh.v_wcd_kn:.1f} kN | 照査比 = {sh.web_crush_ratio:.3f} ({_status(sh.ok_web_crush)}) |")
    lines.append(f"| スターラップ比 pw / 最小規定 pw_min | {sh.pw_actual:.5f} / {sh.pw_min:.5f} | 最大許容間隔 {sh.max_spacing_by_detail_mm:.1f} mm ({_status(sh.ok_detailing)}) |")
    lines.append("")

    # 使用限界状態
    lines.append("## 7. 使用限界状態照査 (限界状態1: 応力度・ひび割れ・たわみ)")
    lines.append("")
    lines.append("| ケース | σc / σca (N/mm²) | σs / σsa (N/mm²) | ひび割れ幅 w / wa (mm) | 判定 |")
    lines.append("| :--- | ---: | ---: | ---: | :---: |")
    for sls in [result.sls_pos, result.sls_neg]:
        if sls is None:
            continue
        lines.append(
            f"| {sls.direction} | {sls.sigma_c_mpa:.2f} / {sls.sigma_ca_mpa:.1f} ({_status(sls.ok_sigma_c)}) | "
            f"{sls.sigma_s_mpa:.1f} / {sls.sigma_sa_mpa:.1f} ({_status(sls.ok_sigma_s)}) | "
            f"{sls.crack_width_mm:.3f} / {sls.allowable_crack_width_mm:.3f} ({_status(sls.ok_crack)}) | {_status(sls.ok)} |"
        )
    lines.append("")

    # 付着・定着
    an = result.anchorage
    lines.append("## 8. 付着・定着・標準フック諸元")
    lines.append("")
    lines.append(f"- 主鉄筋 `{an.main_bar}` (φ={an.main_bar_dia_mm:.1f}mm): 設計付着強度 `fbod = {an.f_bod_mpa:.2f}` N/mm², "
                 f"係数 `α = {an.alpha_confine:.1f}` (kc={an.kc:.2f}) → **基本定着長 `ld = {an.basic_dev_length_ld_mm:.0f}` mm**")
    lines.append(f"- 圧縮定着長: フック無し `{an.comp_dev_length_mm:.0f}` mm / フック有り `{an.comp_dev_with_hook_mm:.0f}` mm")
    lines.append(f"- 標準フック: 主鉄筋半円形フック内半径 `{an.main_hook_radius_mm:.0f}` mm (延長 `{an.main_hook_ext_mm:.0f}` mm), "
                 f"スターラップ `{an.stirrup_bar}` 直角フック内半径 `{an.stirrup_hook_radius_mm:.0f}` mm (延長 `{an.stirrup_hook_ext_mm:.0f}` mm)")
    lines.append("")

    # 再読込用の設計条件JSONをHTMLコメントとして埋め込む
    def _json_default(o: Any) -> Any:
        if isinstance(o, Enum):
            return o.value
        return str(o)

    cfg_json = json.dumps(asdict(cfg), ensure_ascii=False, default=_json_default)
    lines.append(f"<!-- RC_BRIDGE_CONFIG_JSON: {cfg_json} -->")

    report_text = "\n".join(lines)
    if filepath:
        os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(report_text)
    return report_text


def plot_structural_diagrams(result: DesignResult, filepath: str) -> None:
    """BMD, SFD, たわみ図を3段グラフとして保存"""
    plt, _, _ = _import_matplotlib()
    ana = result.analysis
    x = ana.x_m

    fig, axes = plt.subplots(3, 1, figsize=(11, 9), sharex=True)
    fig.suptitle(f"{result.config.project_name} — 断面力図 (BMD・SFD) および たわみ図", fontsize=13)

    # 1. BMD (下側を正として土木慣用に合わせる)
    ax = axes[0]
    ax.plot(x, ana.m_uls_max, color="#1f77b4", lw=1.8, label="ULS M_max (正曲げ)")
    ax.plot(x, ana.m_uls_min, color="#d62728", lw=1.8, label="ULS M_min (負曲げ)")
    ax.fill_between(x, ana.m_uls_min, ana.m_uls_max, color="#aec7e8", alpha=0.3)
    ax.axhline(0, color="black", lw=0.8)
    for sx in ana.support_positions_m:
        ax.axvline(sx, color="gray", ls="--", lw=0.7)
    ax.invert_yaxis()
    ax.set_ylabel("曲げモーメント M (kN·m)\n[下側引張が正]")
    ax.grid(True, ls=":", alpha=0.6)
    ax.legend(loc="best", fontsize=9)

    # 2. SFD
    ax = axes[1]
    ax.plot(x, ana.v_uls_max, color="#2ca02c", lw=1.6, label="ULS V_max")
    ax.plot(x, ana.v_uls_min, color="#ff7f0e", lw=1.6, label="ULS V_min")
    ax.fill_between(x, ana.v_uls_min, ana.v_uls_max, color="#98df8a", alpha=0.25)
    ax.axhline(0, color="black", lw=0.8)
    for sx in ana.support_positions_m:
        ax.axvline(sx, color="gray", ls="--", lw=0.7)
    ax.set_ylabel("せん断力 V (kN)")
    ax.grid(True, ls=":", alpha=0.6)
    ax.legend(loc="best", fontsize=9)

    # 3. Deflection
    ax = axes[2]
    ax.plot(x, ana.deflection_live_mm, color="#9467bd", lw=1.8, label="活荷重たわみ δL")
    ax.plot(x, ana.deflection_sls_mm, color="#8c564b", lw=1.4, ls="--", label="SLS全荷重たわみ δ")
    ax.axhline(result.deflection_check.delta_limit_mm, color="red", ls=":", lw=1.2,
               label=f"許容たわみ L/{result.deflection_check.limit_ratio:.0f} = {result.deflection_check.delta_limit_mm:.1f}mm")
    ax.axhline(0, color="black", lw=0.8)
    for sx in ana.support_positions_m:
        ax.axvline(sx, color="gray", ls="--", lw=0.7)
    ax.invert_yaxis()
    ax.set_xlabel("橋軸方向位置 x (m)")
    ax.set_ylabel("鉛直たわみ δ (mm)")
    ax.grid(True, ls=":", alpha=0.6)
    ax.legend(loc="best", fontsize=9)

    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    fig.savefig(filepath, dpi=150)
    plt.close(fig)


def plot_section(section: RCSection, filepath: str, title: str = "RC主桁 断面配筋図") -> None:
    """任意断面(RECT/T/I/BOX)と上下鉄筋配置を描画"""
    plt, patches, np = _import_matplotlib()
    c = section.cfg
    h = c.h

    fig, ax = plt.subplots(figsize=(6, 7))
    ax.set_title(f"{title} ({c.section_type.value}, h={h:.0f}mm)", fontsize=12)

    # コンクリート外形描画 (中心 x=0, 上縁 y=h, 下縁 y=0)
    if c.section_type == SectionType.BOX:
        # 外枠を描き、内部中空を白で抜く
        outer_w = max(c.b_top, c.b_bot)
        # 上床版・下床版・左右ウェブ
        poly_outer = [
            (-c.b_top / 2, h), (c.b_top / 2, h),
            (c.b_top / 2, h - c.t_top), (c.b_bot / 2, h - c.t_top),
            (c.b_bot / 2, 0), (-c.b_bot / 2, 0),
            (-c.b_bot / 2, h - c.t_top), (-c.b_top / 2, h - c.t_top),
        ]
        ax.add_patch(patches.Polygon(poly_outer, closed=True, facecolor="#d9d9d9", edgecolor="black", lw=1.5))
        void_w = max(0.0, c.b_bot - c.n_webs * c.t_web)
        if void_w > 0:
            ax.add_patch(
                patches.Rectangle(
                    (-void_w / 2, c.t_bot), void_w, h - c.t_top - c.t_bot,
                    facecolor="white", edgecolor="black", lw=1.2,
                )
            )
    else:
        for y0, y1, w in section.concrete_strips():
            # y0, y1 は上縁からの距離 -> グラフ座標 y_plot = h - y
            rect = patches.Rectangle(
                (-w / 2.0, h - y1), w, y1 - y0,
                facecolor="#d9d9d9", edgecolor="black", lw=1.2,
            )
            ax.add_patch(rect)

    # 鉄筋描画 (section.py で算出した x_positions を使用)
    for layer in section.all_rebar_layers():
        y_plot = h - layer.y_from_top
        if layer.x_positions:
            xs = list(layer.x_positions)
        elif layer.count == 1:
            xs = [0.0]
        else:
            span_w = (layer.count - 1) * layer.center_h_spacing
            xs = np.linspace(-span_w / 2.0, span_w / 2.0, layer.count)
        color = "#d62728" if layer.side == "bottom" else "#1f77b4"
        for rx in xs:
            circ = patches.Circle((float(rx), y_plot), radius=layer.bar_dia / 2.0, facecolor=color, edgecolor="black", lw=0.6)
            ax.add_patch(circ)

    max_w = max(w for _, _, w in section.concrete_strips())
    pad = max(max_w, h) * 0.12
    ax.set_xlim(-max_w / 2.0 - pad, max_w / 2.0 + pad)
    ax.set_ylim(-pad, h + pad)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("断面幅方向 (mm)")
    ax.set_ylabel("断面高さ方向 (mm)")
    ax.grid(True, ls=":", alpha=0.5)

    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    fig.savefig(filepath, dpi=150)
    plt.close(fig)


def plot_moment_curvature(result: DesignResult, filepath: str) -> None:
    """正曲げ(および負曲げ)の M-φ 曲線を描画"""
    plt, _, _ = _import_matplotlib()
    phi_p, m_p = calc_moment_curvature(result.config, result.section_midspan, positive=True)

    fig, ax = plt.subplots(figsize=(7, 5))
    ax.plot(phi_p, m_p, color="#1f77b4", lw=2.0, label="正曲げ (支間中央断面)")
    ax.axhline(result.bending_pos_fiber.m_d_knm, color="#1f77b4", ls="--", lw=1.2,
               label=f"作用正曲げ Md(+) = {result.bending_pos_fiber.m_d_knm:.0f} kN·m")

    if result.bending_neg_fiber is not None:
        phi_n, m_n = calc_moment_curvature(result.config, result.section_support, positive=False)
        ax.plot(phi_n, m_n, color="#d62728", lw=2.0, label="負曲げ (支点上断面)")
        ax.axhline(result.bending_neg_fiber.m_d_knm, color="#d62728", ls="--", lw=1.2,
                   label=f"作用負曲げ |Md(-)| = {result.bending_neg_fiber.m_d_knm:.0f} kN·m")

    ax.set_title(f"{result.config.project_name} — 曲げモーメント-曲率 (M-φ) 関係", fontsize=12)
    ax.set_xlabel("曲率 φ (1/m)")
    ax.set_ylabel("曲げモーメント M (kN·m)")
    ax.grid(True, ls=":", alpha=0.6)
    ax.legend(loc="best", fontsize=9)

    plt.tight_layout()
    os.makedirs(os.path.dirname(os.path.abspath(filepath)), exist_ok=True)
    fig.savefig(filepath, dpi=150)
    plt.close(fig)
