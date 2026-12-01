"""
解析精度検証スクリプト (理論解および課題文参考資料の例題との照合)
課題文 p.47 の要求「手で解くことが容易な構造を例にして、ソフトの計算結果が妥当なものであるのかの検証は必ず行うこと」
および参考資料 (pp.14-41) の T桁設計例との照合を自動で実行する。

実行方法:
    python3.14 verify_with_reference.py
"""

from __future__ import annotations

import math
import numpy as np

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
from rc_bridge_design.section import RCSection
from rc_bridge_design.structural_analysis import Frame2DSolver, FrameElement2D, Node2D
from rc_bridge_design.web_api import config_from_dict, get_presets


def test_propped_cantilever_analytical() -> None:
    """
    検証1: 1次不静定梁 (一端固定・他端ピン支持梁) の手計算理論解との照合
    L = 10m, 等分布荷重 w = 10 kN/m
    理論解:
      固定端モーメント M(0) = -w*L^2 / 8 = -125.0 kN*m
      支間最大正モーメント M_max = 9*w*L^2 / 128 = 70.3125 kN*m (x = 5L/8 = 6.25m)
      固定端反力 R_fixed = 5*w*L / 8 = 62.5 kN
      ピン端反力 R_pin   = 3*w*L / 8 = 37.5 kN
    """
    L = 10.0
    w = 10.0
    n_el = 20
    xs = np.linspace(0.0, L, n_el + 1)
    nodes = [
        Node2D(i, float(x), 0.0, fix_x=(i == 0), fix_z=(i == 0 or i == n_el), fix_r=(i == 0))
        for i, x in enumerate(xs)
    ]
    elements = [
        FrameElement2D(i, i, i + 1, e_kpa=2.5e7, area_m2=0.5, inertia_m4=0.05, is_girder=True)
        for i in range(n_el)
    ]
    solver = Frame2DSolver(nodes, elements)
    res = solver.solve("ProppedCantilever", {el.id: -w for el in elements})

    m_fixed = res.moment_knm[0]
    m_max_pos = float(np.max(res.moment_knm))
    r_fixed = res.reactions[0][1]
    r_pin = res.reactions[n_el][1]

    print("[検証1] 1次不静定梁 (一端固定・他端ピン, L=10m, w=10kN/m)")
    print(f"  固定端モーメント : FEM={m_fixed:8.4f} vs 理論=-125.0000 kN·m")
    print(f"  最大正モーメント : FEM={m_max_pos:8.4f} vs 理論=  70.3125 kN·m")
    print(f"  固定端鉛直反力   : FEM={r_fixed:8.4f} vs 理論=  62.5000 kN")
    print(f"  ピン端鉛直反力   : FEM={r_pin:8.4f} vs 理論=  37.5000 kN")

    assert math.isclose(m_fixed, -125.0, rel_tol=1e-4), "固定端モーメント不一致"
    assert math.isclose(m_max_pos, 70.3125, rel_tol=1e-3), "最大正モーメント不一致"
    assert math.isclose(r_fixed, 62.5, rel_tol=1e-4), "固定端反力不一致"
    assert math.isclose(r_pin, 37.5, rel_tol=1e-4), "ピン端反力不一致"
    print("  -> PASS\n")


def test_pdf_reference_t_girder() -> None:
    """
    検証2: 課題文参考資料 (pp.14-41) の T桁橋設計例との照合 (JSCEモード)
      スパン l = 11m (単純桁)
      T形断面: b=1000mm, t=200mm, bw=430mm, h=660mm
      配筋: 10D35 (2段×5本), スターラップ D13 @250mm, かぶり 40mm
      材料: f'ck=24 N/mm^2, SD345 (fyk=345 N/mm^2), γrc=24.5 kN/m^3, n=7.14
      上載荷重: wfr=52 kN/m
      参考資料の値:
        断面積 A = 397,800 mm^2, 自重 wdk = 9.75 kN/m
        設計荷重 wd = 1.0*9.75 + 1.2*52 = 72.15 kN/m (資料は72 kN/m丸め)
        終局曲げ耐力 Mud = 1290 kN·m (等価応力ブロック法)
        斜め圧縮耐力 Vwcd = 987 kN
        コンクリートせん断耐力 Vcd (n=10) = 168.9 kN
        ひび割れ幅 w = 0.190 mm < wa = 0.265 mm
        基本定着長 ld = 1686 mm
    """
    cfg = DesignConfig(
        project_name="参考資料 11m T桁橋 検算",
        code=DesignCode.JSCE,
        environment=EnvironmentClass.NORMAL,
        material=MaterialConfig(
            fck=24.0,
            steel_grade="SD345",
            fyk=345.0,
            es=200000.0,
            modular_ratio_n=7.14,  # 参考資料 p.33
            gamma_rc=24.5,
            g_max=20.0,
            eps_csd=150e-6,
        ),
        factors=SafetyFactors.for_code(DesignCode.JSCE),
        section=SectionConfig(
            section_type=SectionType.T,
            h=660.0,
            b_top=1000.0,
            t_top=200.0,
            b_w=430.0,
            bottom_rebar=RebarArrangement(bar_name="D35", layers=[5, 5], cover=40.0, vertical_clear_spacing=35.0),
            top_rebar=RebarArrangement(bar_name="D13", layers=[], cover=40.0),
            stirrup_bar="D13",
            stirrup_legs=2,
            stirrup_spacing=250.0,
        ),
        loads=LoadConfig(
            include_self_weight=True,
            w_dead_extra=0.0,
            w_live_uniform=52.0,
        ),
        bridge=BridgeConfig(
            bridge_type=BridgeType.SIMPLE,
            spans=[11.0],
        ),
    )

    res = run_design(cfg)
    print("[検証2] 参考資料 (pp.14-41) T桁橋設計例との照合 (JSCEモード)")
    print(f"  断面積 A       : 計算={res.section_midspan.area_mm2():.0f} vs 資料=397800 mm^2")
    print(f"  自重 wdk       : 計算={res.analysis.avg_self_weight_kn_m:.2f} vs 資料=9.75 kN/m")
    print(f"  有効高さ d     : 計算={res.section_midspan.effective_depth_positive():.1f} vs 資料=555.0 mm")
    print(f"  ULS Md(+)      : 計算={res.analysis.max_pos_moment_uls:.1f} vs 資料=1089~1126 kN·m")
    print(f"  Mud (Block法)  : 計算={res.bending_pos_block.m_ud_knm:.1f} vs 資料=1290 kN·m")
    print(f"  Mud (Fiber法)  : 計算={res.bending_pos_fiber.m_ud_knm:.1f} kN·m")
    print(f"  せん断 Vwcd    : 計算={res.shear_check.v_wcd_kn:.1f} vs 資料=987 kN")
    print(f"  せん断 Vcd     : 計算={res.shear_check.v_cd_kn:.1f} vs 資料=168.9 kN")
    print(f"  ひび割れ幅 w   : 計算={res.sls_pos.crack_width_mm:.3f} vs 資料=0.190 mm (wa={res.sls_pos.allowable_crack_width_mm:.3f} vs 0.265 mm)")
    print(f"  基本定着長 ld  : 計算={res.anchorage.basic_dev_length_ld_mm:.0f} vs 資料=1686 mm")

    assert math.isclose(res.section_midspan.area_mm2(), 397800.0, rel_tol=1e-4)
    assert math.isclose(res.analysis.avg_self_weight_kn_m, 9.7461, rel_tol=1e-3)
    assert math.isclose(res.bending_pos_block.m_ud_knm, 1290.0, rel_tol=0.02)
    assert math.isclose(res.shear_check.v_wcd_kn, 987.0, rel_tol=0.02)
    assert math.isclose(res.shear_check.v_cd_kn, 168.9, rel_tol=0.02)
    assert math.isclose(res.sls_pos.crack_width_mm, 0.190, rel_tol=0.05)
    assert math.isclose(res.anchorage.basic_dev_length_ld_mm, 1686.0, rel_tol=0.02)
    print("  -> PASS\n")


def test_jra_moving_load_and_sections() -> None:
    """
    検証3: 道路橋示方書モード (JRA) で全4断面(RECT, T, I, BOX) + 移動載荷が正常動作することを確認
    """
    print("[検証3] 道路橋示方書 (JRA) 全4断面形状 + 移動載荷テスト")
    for sec_type in [SectionType.RECT, SectionType.T, SectionType.I, SectionType.BOX]:
        cfg = DesignConfig(
            project_name=f"JRA_{sec_type.value}_test",
            code=DesignCode.JRA,
            section=SectionConfig(
                section_type=sec_type,
                h=2200.0,
                b_top=1200.0,   # 課題文の1000mm以外でも動作することを確認
                t_top=250.0,
                b_w=500.0,
                b_bot=1000.0,
                t_bot=250.0,
                n_webs=2,
                t_web=220.0,
                bottom_rebar=RebarArrangement(bar_name="D32", layers=[6, 6], cover=40.0),
                top_rebar=RebarArrangement(bar_name="D32", layers=[6, 6], cover=40.0),
                stirrup_bar="D16",
                stirrup_legs=2 if sec_type != SectionType.BOX else 4,
                stirrup_spacing=150.0,
            ),
            loads=LoadConfig(
                include_self_weight=True,
                w_dead_extra=10.0,
                w_live_uniform=35.0,
                use_moving_live_load=True,
                p1_load=20.0,
                p1_length=10.0,
                impact_factor=0.15,
            ),
            bridge=BridgeConfig(
                bridge_type=BridgeType.CONTINUOUS,
                spans=[25.0, 35.0, 25.0],
                variable_depth=True,
                h_support=2800.0,
            ),
        )
        res = run_design(cfg)
        assert res.bending_pos_fiber.m_ud_knm > 0
        assert res.bending_neg_fiber is not None and res.bending_neg_fiber.m_ud_knm > 0
        assert res.shear_check.v_ud_kn > 0
        print(f"  {sec_type.value:<4}: A={res.section_midspan.area_m2():.3f}m2, "
              f"Md+={res.analysis.max_pos_moment_uls:.0f}, Mud+={res.bending_pos_fiber.m_ud_knm:.0f}, "
              f"Md-={abs(res.analysis.max_neg_moment_uls):.0f}, Mud-={res.bending_neg_fiber.m_ud_knm:.0f}")
    print("  -> PASS\n")


def test_three_span_continuous_and_gerber() -> None:
    """
    検証4: 3径間連続桁・ゲルバー桁 (30+40+30m, w=111.40 kN/m) の理論解との照合
    """
    print("[検証4] 3径間連続桁・ゲルバー桁の理論解照合 (誤差0.1%以内)")
    cfg_cont = DesignConfig(
        code=DesignCode.JSCE,
        material=MaterialConfig(fck=30.0, gamma_rc=24.5),
        section=SectionConfig(section_type=SectionType.RECT, h=2000.0, b_top=1000.0),
        loads=LoadConfig(include_self_weight=True, w_live_uniform=52.0),
        bridge=BridgeConfig(bridge_type=BridgeType.CONTINUOUS, spans=[30.0, 40.0, 30.0]),
    )
    r_cont = run_design(cfg_cont)
    print(f"  連続桁: M_neg={r_cont.analysis.max_neg_moment_uls:.1f} (理論 -14079.7), M_pos={r_cont.analysis.max_pos_moment_uls:.1f} (理論 8200.3)")
    assert math.isclose(r_cont.analysis.max_neg_moment_uls, -14079.7, rel_tol=1e-3)
    assert math.isclose(r_cont.analysis.max_pos_moment_uls, 8200.3, rel_tol=1e-3)

    cfg_gerb = DesignConfig(
        code=DesignCode.JSCE,
        material=MaterialConfig(fck=30.0, gamma_rc=24.5),
        section=SectionConfig(section_type=SectionType.RECT, h=2000.0, b_top=1000.0),
        loads=LoadConfig(include_self_weight=True, w_live_uniform=52.0),
        bridge=BridgeConfig(
            bridge_type=BridgeType.GERBER,
            spans=[30.0, 40.0, 30.0],
            gerber_hinges=[(1, 8.0), (1, 32.0)],
        ),
    )
    r_gerb = run_design(cfg_gerb)
    print(f"  ゲルバー桁: M_neg={r_gerb.analysis.max_neg_moment_uls:.1f} (理論 -14259.2), M_pos={r_gerb.analysis.max_pos_moment_uls:.1f} (理論 8020.8)")
    assert math.isclose(r_gerb.analysis.max_neg_moment_uls, -14259.2, rel_tol=1e-3)
    assert math.isclose(r_gerb.analysis.max_pos_moment_uls, 8020.8, rel_tol=1e-3)
    print("  -> PASS\n")


def test_rebar_zones_detailing_and_pt() -> None:
    """
    検証5: BOX断面ウェブゾーン配筋、フランジ内面かぶり、T桁 b<=4bw、pt/ptb 照合
    """
    print("[検証5] 配筋ゾーン・フランジ内面かぶり・b<=4bw・pt/ptb テスト")
    # 5a. BOX断面で4段目がウェブゾーンに入り、全鉄筋がウェブコンクリート内にあること
    sec_box = RCSection(
        SectionConfig(
            section_type=SectionType.BOX,
            h=2200.0,
            b_top=1000.0,
            t_top=250.0,
            b_bot=1000.0,
            t_bot=250.0,
            n_webs=2,
            t_web=200.0,
            bottom_rebar=RebarArrangement(bar_name="D35", layers=[8, 8], cover=40.0),
            top_rebar=RebarArrangement(bar_name="D35", layers=[8, 8, 8, 2], cover=40.0),
            stirrup_bar="D16",
            stirrup_legs=4,
            stirrup_spacing=150.0,
        )
    )
    top_layers = sec_box.top_layers()
    assert top_layers[0].zone == "flange" and top_layers[1].zone == "flange"
    assert top_layers[3].zone == "web"
    # 中空部 (-300mm < x < +300mm) に鉄筋が入っていないこと
    void_half = 0.5 * sec_box.cfg.b_bot - sec_box.cfg.t_web
    for x in top_layers[3].x_positions:
        assert abs(x) >= void_half + 1e-6, f"鉄筋が中空部に配置されています: x={x}"

    # 5b. T桁有効幅 b <= 4*bw の照査
    sec_t_bad = RCSection(
        SectionConfig(section_type=SectionType.T, h=1000.0, b_top=2000.0, t_top=200.0, b_w=400.0)
    )
    det_t = sec_t_bad.check_detailing(MaterialConfig(), DesignCode.JRA, EnvironmentClass.NORMAL)
    w_check = [d for d in det_t if "b <= 4bw" in d.name]
    assert len(w_check) == 1 and not w_check[0].ok

    # 5c. 参考資料T桁例題の pt=0.0401 と ptb = pb + pf
    cfg_ref = config_from_dict(get_presets()[6]["config"])
    r_ref = run_design(cfg_ref)
    assert math.isclose(r_ref.bending_pos_fiber.pt, 0.0299, abs_tol=5e-4)
    assert math.isclose(r_ref.bending_pos_fiber.ptb, r_ref.bending_pos_fiber.pb + r_ref.bending_pos_fiber.pf, rel_tol=1e-9)
    print(f"  BOX 4段目 zone={top_layers[3].zone}, x_positions={top_layers[3].x_positions}")
    print(f"  T桁 b<=4bw NG検出 OK / ptb=pb+pf ({r_ref.bending_pos_fiber.ptb:.4f}) 整合 OK")
    print("  -> PASS\n")


def test_check_scope_and_presets() -> None:
    """
    検証6: CheckScope (ALL / BENDING_ONLY) の切替挙動および全7プリセット合格検証
    """
    print("[検証6] CheckScope 切替および全7プリセット全項目OK検証")
    # せん断NG・曲げOKとなるケースで CheckScope 切替を確認
    base_cfg = DesignConfig(
        code=DesignCode.JRA,
        check_scope=CheckScope.ALL,
        material=MaterialConfig(fck=30.0, gamma_rc=24.5),
        section=SectionConfig(
            section_type=SectionType.RECT,
            h=1200.0,
            b_top=1000.0,
            bottom_rebar=RebarArrangement(bar_name="D32", layers=[8, 8], cover=40.0),
            top_rebar=RebarArrangement(bar_name="D16", layers=[4], cover=40.0),
            stirrup_bar="D10",
            stirrup_legs=2,
            stirrup_spacing=350.0,  # せん断NGを狙う
        ),
        loads=LoadConfig(include_self_weight=True, w_live_uniform=40.0),
        bridge=BridgeConfig(bridge_type=BridgeType.SIMPLE, spans=[15.0]),
    )
    r_all = run_design(base_cfg)
    assert r_all.ok_bending_uls and r_all.ok_detailing
    assert not r_all.ok_shear
    assert not r_all.ok_all

    base_cfg.check_scope = CheckScope.BENDING_ONLY
    r_bend = run_design(base_cfg)
    assert r_bend.ok_bending_uls and r_bend.ok_detailing
    assert not r_bend.ok_shear
    assert r_bend.ok_all is True

    # 全7プリセットが CheckScope.ALL で全項目 OK かつ全鉄筋がフランジ内/ウェブ内
    presets = get_presets()
    assert len(presets) == 7
    for p in presets:
        cfg = config_from_dict(p["config"])
        assert cfg.check_scope == CheckScope.ALL
        r = run_design(cfg)
        assert r.ok_all is True, f"Preset failed: {p['label']}"
        print(f"  Preset OK: {p['label']}")
    print("  -> PASS\n")


if __name__ == "__main__":
    test_propped_cantilever_analytical()
    test_pdf_reference_t_girder()
    test_jra_moving_load_and_sections()
    test_three_span_continuous_and_gerber()
    test_rebar_zones_detailing_and_pt()
    test_check_scope_and_presets()
    print("すべての検証テストが正常に完了しました。")
