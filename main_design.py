"""
RC桁橋 汎用設計計算 メインスクリプト
------------------------------------------------------------
このファイル上部の「設計変数設定」を変更するだけで、
道路橋示方書 (JRA) / コンクリート標準示方書 (JSCE) の切り替え、
構造形式 (単純桁・連続桁・ゲルバー桁・ラーメン橋・変断面)、
断面形状 (矩形・T形・I形・箱形/中空)、材料強度、荷重、安全係数など
すべての変数を自由に変更して一貫設計計算・計算書・図表出力ができます。

実行方法:
    python3.14 main_design.py
"""

from __future__ import annotations

import os
from rc_bridge_design import (
    BridgeConfig,
    BridgeType,
    CheckScope,
    DesignCode,
    DesignConfig,
    EnvironmentClass,
    LoadConfig,
    MaterialConfig,
    RebarArrangement,
    SafetyFactors,
    SectionConfig,
    SectionType,
    run_design,
)
from rc_bridge_design.report import (
    generate_markdown_report,
    plot_moment_curvature,
    plot_section,
    plot_structural_diagrams,
)


def create_design_config() -> DesignConfig:
    """
    === 設計変数設定 (ここを自由に編集してください) ===
    課題文で固定されている値 (橋長100m, 幅1000mm, 上載荷重52kN/m, γrc=24.5kN/m3等) も
    すべて変更可能です。
    """

    # 1. 準拠基準・環境区分
    code = DesignCode.JRA               # DesignCode.JRA (道路橋示方書) または DesignCode.JSCE (コンクリート標準示方書)
    env = EnvironmentClass.NORMAL       # NORMAL / CORROSIVE / SEVERE

    # 2. 材料特性 (変更可能)
    material = MaterialConfig(
        fck=30.0,                       # コンクリート設計基準強度 f'ck (N/mm^2)
        steel_grade="SD345",            # 主鉄筋鋼種 (SD295A / SD345 / SD390 / SD490)
        fyk=None,                       # Noneで鋼種から自動設定 (直接数値指定も可, 例: 345.0)
        stirrup_grade="SD345",          # スターラップ鋼種
        es=200000.0,                    # 鉄筋ヤング係数 (N/mm^2)
        ec=None,                        # Noneで道示表から自動算出 (直接指定も可)
        modular_ratio_n=None,           # Noneで自動 (JRA: 15.0, JSCE: Es/Ec)
        gamma_rc=24.5,                  # RC単位体積重量 (kN/m^3)
        g_max=20.0,                     # 粗骨材最大寸法 Gmax (mm)
    )

    # 3. 安全係数・部分係数 (Noneならcodeに応じた標準値を自動設定、個別に上書きも可能)
    factors = SafetyFactors.for_code(code)
    # 例: 課題文と同様に自重係数1.0, 活荷重係数1.2等にしたい場合は以下のように変更可:
    # factors.gamma_fd1 = 1.0
    # factors.gamma_fl = 1.2

    # 4. 断面形状・配筋 (RECT / T / I / BOX すべて対応、全寸法変更可能)
    section = SectionConfig(
        section_type=SectionType.BOX,   # RECT / T / I / BOX
        h=2200.0,                       # 支間中央の桁高 h (mm)
        b_top=1000.0,                   # 上フランジ幅 b_top (mm) ※任意に変更可能
        t_top=280.0,                    # 上フランジ厚 t_top (mm)
        b_w=450.0,                      # ウェブ総幅 (T, Iで使用) (mm)
        b_bot=1000.0,                   # 下フランジ幅 (I, BOXで使用) (mm)
        t_bot=250.0,                    # 下フランジ厚 (I, BOXで使用) (mm)
        n_webs=2,                       # BOX断面のウェブ本数
        t_web=200.0,                    # BOX断面の1枚あたりウェブ厚 (mm) -> 総ウェブ幅 400mm
        bottom_rebar=RebarArrangement(
            bar_name="D35",             # 下側主鉄筋径
            layers=[9, 9],              # 外縁側から各段の本数 (例: [9, 9] = 18本)
            cover=40.0,                 # かぶり (mm)
        ),
        top_rebar=RebarArrangement(
            bar_name="D35",             # 上側主鉄筋径 (連続桁・ラーメン橋の負曲げ用)
            layers=[10, 10, 10],        # 外縁側から各段の本数 (例: [10, 10, 10] = 30本)
            cover=40.0,
        ),
        stirrup_bar="D16",              # スターラップ径
        stirrup_legs=4,                 # スターラップ組数 (BOX 2ウェブなら4本組など)
        stirrup_spacing=150.0,          # スターラップ間隔 (mm)
    )

    # 5. 荷重条件 (変更可能)
    loads = LoadConfig(
        include_self_weight=True,       # 断面から自重を自動算定して載荷
        w_dead_extra=0.0,               # 舗装・高欄等の付加死荷重 (kN/m)
        w_live_uniform=52.0,            # 上載荷重・等分布活荷重 (kN/m)
        use_moving_live_load=False,     # Trueにすると市松載荷・L荷重(p1+p2)移動載荷包絡線を算定
        p1_load=0.0,                    # 道示L荷重 p1 (kN/m)
        p1_length=10.0,                 # 道示L荷重 p1 載荷長 D (m)
        p2_load=0.0,                    # 道示L荷重 p2 (kN/m)
        impact_factor=0.0,              # 衝撃係数 i
        horizontal_load_kn=0.0,         # 水平荷重 (kN, ラーメン橋等で使用可)
    )

    # 6. 構造形式・スパン割・変断面設定 (変更可能)
    bridge = BridgeConfig(
        bridge_type=BridgeType.CONTINUOUS,  # SIMPLE / CONTINUOUS / GERBER / RAHMEN
        spans=[30.0, 40.0, 30.0],           # 各径間の支間長 (m) -> 合計100m (任意長に変更可)
        variable_depth=True,                # Trueで中間支点上にハンチ(変断面)を付与
        h_support=3000.0,                   # 中間支点上の桁高 (mm)
        haunch_ratio=0.25,                  # 支間に対するハンチ長比
        elements_per_span=20,               # 1径間あたりのFEM要素分割数
        deflection_limit_ratio=600.0,       # 活荷重たわみ制限 L / 600
    )

    return DesignConfig(
        project_name="3径間連続変断面RC箱桁橋 (道路橋示方書モード)",
        code=code,
        environment=env,
        material=material,
        factors=factors,
        section=section,
        loads=loads,
        bridge=bridge,
        fiber_divisions=100,
    )


def main() -> None:
    cfg = create_design_config()
    result = run_design(cfg)

    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output")
    os.makedirs(out_dir, exist_ok=True)

    report_path = os.path.join(out_dir, "calculation_report.md")
    diagrams_path = os.path.join(out_dir, "diagrams.png")
    section_path = os.path.join(out_dir, "section.png")
    mphi_path = os.path.join(out_dir, "m_phi.png")

    generate_markdown_report(result, report_path)
    plot_structural_diagrams(result, diagrams_path)
    plot_section(result.section_midspan, section_path, title="支間中央断面")
    plot_moment_curvature(result, mphi_path)

    # コンソールへの要約出力
    ana = result.analysis
    print("=" * 68)
    print(f"プロジェクト: {cfg.project_name}")
    print(f"設計基準: {cfg.code.value} | 構造形式: {cfg.bridge.bridge_type.value} | スパン割: {cfg.bridge.spans} m")
    print(f"断面形状: {cfg.section.section_type.value} (h={cfg.section.h:.0f}mm"
          + (f", 支点上 h={cfg.bridge.h_support:.0f}mm)" if cfg.bridge.variable_depth else ")"))
    print("-" * 68)
    print(f"平均自重: {ana.avg_self_weight_kn_m:.2f} kN/m | コンクリート体積: {ana.total_concrete_volume_m3:.2f} m^3")
    print(f"ULS 最大正曲げ Md(+): {ana.max_pos_moment_uls:10.1f} kN·m  -> Mud(+): {result.bending_pos_fiber.m_ud_knm:10.1f} kN·m "
          f"(比={result.bending_pos_fiber.ratio:.3f}) [{'OK' if result.bending_pos_fiber.ok else 'NG'}]")
    if result.bending_neg_fiber is not None:
        print(f"ULS 最大負曲げ Md(-): {abs(ana.max_neg_moment_uls):10.1f} kN·m  -> Mud(-): {result.bending_neg_fiber.m_ud_knm:10.1f} kN·m "
              f"(比={result.bending_neg_fiber.ratio:.3f}) [{'OK' if result.bending_neg_fiber.ok else 'NG'}]")
    sh = result.shear_check
    ref_tag = " (参考)" if result.check_scope == CheckScope.BENDING_ONLY else ""
    print(f"ULS 最大せん断 |Vd| : {sh.v_design_demand_kn:10.1f} kN    -> Vud   : {sh.v_ud_kn:10.1f} kN   "
          f"(比={sh.shear_ratio:.3f}) [{'OK' if sh.ok else 'NG'}]{ref_tag}")
    print(f"SLS ひび割れ幅 w(+) : {result.sls_pos.crack_width_mm:10.3f} mm    -> wa    : {result.sls_pos.allowable_crack_width_mm:10.3f} mm   "
          f"[{'OK' if result.sls_pos.ok_crack else 'NG'}]{ref_tag}")
    print(f"SLS 活荷重たわみ δL : {result.deflection_check.delta_live_mm:10.2f} mm    -> 許容  : {result.deflection_check.delta_limit_mm:10.1f} mm   "
          f"[{'OK' if result.deflection_check.ok else 'NG'}]{ref_tag}")
    print(f"構造細目照査        : {'OK' if result.ok_detailing else 'NG'} "
          f"({sum(1 for d in result.detailing_checks if d.ok)}/{len(result.detailing_checks)} 項目適合)")
    print(f"照査範囲            : {result.check_scope.value}")
    print("-" * 68)
    print(f"総合判定: {'OK (全項目満足)' if result.ok_all else 'NG (一部項目要見直し)'}")
    print(f"出力ファイル:")
    print(f"  計算書 : {report_path}")
    print(f"  断面力 : {diagrams_path}")
    print(f"  断面図 : {section_path}")
    print(f"  M-φ図  : {mphi_path}")
    print("=" * 68)


if __name__ == "__main__":
    main()
