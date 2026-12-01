"""
WebUI / Pyodide 共通APIアダプターモジュール
http.server にも matplotlib にも依存せず、純粋な JSON 辞書 <-> DesignConfig 変換と
設計計算・プリセット生成を提供する。
"""

from __future__ import annotations

import json
from typing import Any, Dict, List

from .bending import calc_moment_curvature
from .config import (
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
)
from .report import generate_markdown_report
from .runner import run_design


def _parse_layers(val: Any) -> List[int]:
    if isinstance(val, list):
        return [int(x) for x in val if int(x) > 0]
    if isinstance(val, str):
        parts = [p.strip() for p in val.replace("、", ",").split(",") if p.strip()]
        return [int(p) for p in parts if int(p) > 0]
    return []


def _parse_spans(val: Any) -> List[float]:
    if isinstance(val, list):
        return [float(x) for x in val if float(x) > 0]
    if isinstance(val, str):
        parts = [p.strip() for p in val.replace("、", ",").split(",") if p.strip()]
        return [float(p) for p in parts if float(p) > 0]
    return [30.0, 40.0, 30.0]


def _parse_hinges(val: Any) -> List[tuple[int, float]]:
    if not val:
        return []
    out: List[tuple[int, float]] = []
    if isinstance(val, list):
        for item in val:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                out.append((int(item[0]), float(item[1])))
    elif isinstance(val, str):
        for tok in val.split(","):
            tok = tok.strip()
            if ":" in tok:
                a, b = tok.split(":", 1)
                out.append((int(a.strip()), float(b.strip())))
    return out


def config_from_dict(d: Dict[str, Any]) -> DesignConfig:
    """フロントエンドからのJSON辞書を DesignConfig に変換"""
    code = DesignCode(str(d.get("code", "JRA")).upper())
    env = EnvironmentClass(str(d.get("environment", "NORMAL")).upper())
    check_scope = CheckScope(str(d.get("check_scope", "ALL")).upper())

    mat_d = d.get("material", {})
    material = MaterialConfig(
        fck=float(mat_d.get("fck", 30.0)),
        steel_grade=str(mat_d.get("steel_grade", "SD345")),
        fyk=float(mat_d["fyk"]) if mat_d.get("fyk") not in (None, "") else None,
        stirrup_grade=str(mat_d.get("stirrup_grade", "SD345")),
        fwyk=float(mat_d["fwyk"]) if mat_d.get("fwyk") not in (None, "") else None,
        es=float(mat_d.get("es", 200000.0)),
        ec=float(mat_d["ec"]) if mat_d.get("ec") not in (None, "") else None,
        modular_ratio_n=float(mat_d["modular_ratio_n"]) if mat_d.get("modular_ratio_n") not in (None, "") else None,
        gamma_rc=float(mat_d.get("gamma_rc", 24.5)),
        g_max=float(mat_d.get("g_max", 20.0)),
        eps_csd=float(mat_d.get("eps_csd", 150e-6)),
        sigma_ca=float(mat_d["sigma_ca"]) if mat_d.get("sigma_ca") not in (None, "") else None,
        sigma_sa=float(mat_d["sigma_sa"]) if mat_d.get("sigma_sa") not in (None, "") else None,
    )

    fac_d = d.get("factors")
    if fac_d:
        base_f = SafetyFactors.for_code(code)
        factors = SafetyFactors(
            gamma_c=float(fac_d.get("gamma_c", base_f.gamma_c)),
            gamma_s=float(fac_d.get("gamma_s", base_f.gamma_s)),
            gamma_b_bending=float(fac_d.get("gamma_b_bending", base_f.gamma_b_bending)),
            gamma_b_shear=float(fac_d.get("gamma_b_shear", base_f.gamma_b_shear)),
            phi_b=float(fac_d.get("phi_b", base_f.phi_b)),
            phi_s=float(fac_d.get("phi_s", base_f.phi_s)),
            gamma_fd1=float(fac_d.get("gamma_fd1", base_f.gamma_fd1)),
            gamma_fd2=float(fac_d.get("gamma_fd2", base_f.gamma_fd2)),
            gamma_fl=float(fac_d.get("gamma_fl", base_f.gamma_fl)),
            gamma_fd1_sls=float(fac_d.get("gamma_fd1_sls", base_f.gamma_fd1_sls)),
            gamma_fd2_sls=float(fac_d.get("gamma_fd2_sls", base_f.gamma_fd2_sls)),
            gamma_fl_sls=float(fac_d.get("gamma_fl_sls", base_f.gamma_fl_sls)),
            gamma_a=float(fac_d.get("gamma_a", base_f.gamma_a)),
            gamma_i=float(fac_d.get("gamma_i", base_f.gamma_i)),
        )
    else:
        factors = SafetyFactors.for_code(code)

    sec_d = d.get("section", {})
    bot_d = sec_d.get("bottom_rebar", {})
    top_d = sec_d.get("top_rebar", {})
    section = SectionConfig(
        section_type=SectionType(str(sec_d.get("section_type", "BOX")).upper()),
        h=float(sec_d.get("h", 2200.0)),
        b_top=float(sec_d.get("b_top", 1000.0)),
        t_top=float(sec_d.get("t_top", 250.0)),
        b_w=float(sec_d.get("b_w", 450.0)),
        b_bot=float(sec_d.get("b_bot", 1000.0)),
        t_bot=float(sec_d.get("t_bot", 250.0)),
        n_webs=int(sec_d.get("n_webs", 2)),
        t_web=float(sec_d.get("t_web", 200.0)),
        bottom_rebar=RebarArrangement(
            bar_name=str(bot_d.get("bar_name", "D35")),
            layers=_parse_layers(bot_d.get("layers", [8, 8])),
            cover=float(bot_d.get("cover", 40.0)),
            vertical_clear_spacing=(
                float(bot_d["vertical_clear_spacing"])
                if bot_d.get("vertical_clear_spacing") not in (None, "")
                else None
            ),
        ),
        top_rebar=RebarArrangement(
            bar_name=str(top_d.get("bar_name", "D35")),
            layers=_parse_layers(top_d.get("layers", [9, 9, 9])),
            cover=float(top_d.get("cover", 40.0)),
            vertical_clear_spacing=(
                float(top_d["vertical_clear_spacing"])
                if top_d.get("vertical_clear_spacing") not in (None, "")
                else None
            ),
        ),
        stirrup_bar=str(sec_d.get("stirrup_bar", "D16")),
        stirrup_legs=int(sec_d.get("stirrup_legs", 4)),
        stirrup_spacing=float(sec_d.get("stirrup_spacing", 150.0)),
        stirrup_angle_deg=float(sec_d.get("stirrup_angle_deg", 90.0)),
    )

    load_d = d.get("loads", {})
    loads = LoadConfig(
        include_self_weight=bool(load_d.get("include_self_weight", True)),
        w_dead_extra=float(load_d.get("w_dead_extra", 0.0)),
        w_live_uniform=float(load_d.get("w_live_uniform", 52.0)),
        use_moving_live_load=bool(load_d.get("use_moving_live_load", False)),
        p1_load=float(load_d.get("p1_load", 0.0)),
        p1_length=float(load_d.get("p1_length", 10.0)),
        p2_load=float(load_d.get("p2_load", 0.0)),
        impact_factor=float(load_d.get("impact_factor", 0.0)),
        horizontal_load_kn=float(load_d.get("horizontal_load_kn", 0.0)),
    )

    br_d = d.get("bridge", {})
    spans = _parse_spans(br_d.get("spans", [30.0, 40.0, 30.0]))
    if not spans:
        raise ValueError("スパン割は1つ以上の正の数値で指定してください。")
    bridge = BridgeConfig(
        bridge_type=BridgeType(str(br_d.get("bridge_type", "CONTINUOUS")).upper()),
        spans=spans,
        gerber_hinges=_parse_hinges(br_d.get("gerber_hinges", [])),
        pier_height=float(br_d.get("pier_height", 10.0)),
        pier_width=float(br_d.get("pier_width", 1000.0)),
        pier_depth=float(br_d.get("pier_depth", 1400.0)),
        pier_base_fixed=bool(br_d.get("pier_base_fixed", True)),
        variable_depth=bool(br_d.get("variable_depth", False)),
        h_support=float(br_d["h_support"]) if br_d.get("h_support") not in (None, "") else None,
        haunch_ratio=float(br_d.get("haunch_ratio", 0.25)),
        elements_per_span=int(br_d.get("elements_per_span", 20)),
        deflection_limit_ratio=float(br_d.get("deflection_limit_ratio", 600.0)),
    )

    return DesignConfig(
        project_name=str(d.get("project_name", "RC桁橋 設計計算")),
        code=code,
        environment=env,
        check_scope=check_scope,
        material=material,
        factors=factors,
        section=section,
        loads=loads,
        bridge=bridge,
        fiber_divisions=int(d.get("fiber_divisions", 80)),
    )


def config_to_dict(cfg: DesignConfig) -> Dict[str, Any]:
    fac = cfg.factors or SafetyFactors.for_code(cfg.code)
    return {
        "project_name": cfg.project_name,
        "code": cfg.code.value,
        "environment": cfg.environment.value,
        "check_scope": cfg.check_scope.value,
        "fiber_divisions": cfg.fiber_divisions,
        "material": {
            "fck": cfg.material.fck,
            "steel_grade": cfg.material.steel_grade,
            "fyk": cfg.material.fyk,
            "stirrup_grade": cfg.material.stirrup_grade,
            "fwyk": cfg.material.fwyk,
            "es": cfg.material.es,
            "ec": cfg.material.ec,
            "modular_ratio_n": cfg.material.modular_ratio_n,
            "gamma_rc": cfg.material.gamma_rc,
            "g_max": cfg.material.g_max,
            "eps_csd": cfg.material.eps_csd,
            "sigma_ca": cfg.material.sigma_ca,
            "sigma_sa": cfg.material.sigma_sa,
        },
        "factors": {
            "gamma_c": fac.gamma_c,
            "gamma_s": fac.gamma_s,
            "gamma_b_bending": fac.gamma_b_bending,
            "gamma_b_shear": fac.gamma_b_shear,
            "phi_b": fac.phi_b,
            "phi_s": fac.phi_s,
            "gamma_fd1": fac.gamma_fd1,
            "gamma_fd2": fac.gamma_fd2,
            "gamma_fl": fac.gamma_fl,
            "gamma_fd1_sls": fac.gamma_fd1_sls,
            "gamma_fd2_sls": fac.gamma_fd2_sls,
            "gamma_fl_sls": fac.gamma_fl_sls,
            "gamma_a": fac.gamma_a,
            "gamma_i": fac.gamma_i,
        },
        "section": {
            "section_type": cfg.section.section_type.value,
            "h": cfg.section.h,
            "b_top": cfg.section.b_top,
            "t_top": cfg.section.t_top,
            "b_w": cfg.section.b_w,
            "b_bot": cfg.section.b_bot,
            "t_bot": cfg.section.t_bot,
            "n_webs": cfg.section.n_webs,
            "t_web": cfg.section.t_web,
            "bottom_rebar": {
                "bar_name": cfg.section.bottom_rebar.bar_name,
                "layers": cfg.section.bottom_rebar.layers,
                "cover": cfg.section.bottom_rebar.cover,
                "vertical_clear_spacing": cfg.section.bottom_rebar.vertical_clear_spacing,
            },
            "top_rebar": {
                "bar_name": cfg.section.top_rebar.bar_name,
                "layers": cfg.section.top_rebar.layers,
                "cover": cfg.section.top_rebar.cover,
                "vertical_clear_spacing": cfg.section.top_rebar.vertical_clear_spacing,
            },
            "stirrup_bar": cfg.section.stirrup_bar,
            "stirrup_legs": cfg.section.stirrup_legs,
            "stirrup_spacing": cfg.section.stirrup_spacing,
            "stirrup_angle_deg": cfg.section.stirrup_angle_deg,
        },
        "loads": {
            "include_self_weight": cfg.loads.include_self_weight,
            "w_dead_extra": cfg.loads.w_dead_extra,
            "w_live_uniform": cfg.loads.w_live_uniform,
            "use_moving_live_load": cfg.loads.use_moving_live_load,
            "p1_load": cfg.loads.p1_load,
            "p1_length": cfg.loads.p1_length,
            "p2_load": cfg.loads.p2_load,
            "impact_factor": cfg.loads.impact_factor,
            "horizontal_load_kn": cfg.loads.horizontal_load_kn,
        },
        "bridge": {
            "bridge_type": cfg.bridge.bridge_type.value,
            "spans": cfg.bridge.spans,
            "gerber_hinges": [list(h) for h in cfg.bridge.gerber_hinges],
            "pier_height": cfg.bridge.pier_height,
            "pier_width": cfg.bridge.pier_width,
            "pier_depth": cfg.bridge.pier_depth,
            "pier_base_fixed": cfg.bridge.pier_base_fixed,
            "variable_depth": cfg.bridge.variable_depth,
            "h_support": cfg.bridge.h_support,
            "haunch_ratio": cfg.bridge.haunch_ratio,
            "elements_per_span": cfg.bridge.elements_per_span,
            "deflection_limit_ratio": cfg.bridge.deflection_limit_ratio,
        },
    }


def _serialize_bending(b) -> Dict[str, Any] | None:
    if b is None:
        return None
    return {
        "direction": b.direction,
        "method": b.method,
        "m_d_knm": round(b.m_d_knm, 2),
        "m_u_knm": round(b.m_u_knm, 2),
        "m_ud_knm": round(b.m_ud_knm, 2),
        "ratio": round(b.ratio, 4) if b.ratio < 1e6 else 999.9,
        "ok": bool(b.ok),
        "neutral_axis_x_mm": round(b.neutral_axis_x_mm, 1),
        "effective_depth_d_mm": round(b.effective_depth_d_mm, 1),
        "tensile_steel_area_mm2": round(b.tensile_steel_area_mm2, 1),
        "tensile_steel_strain": float(b.tensile_steel_strain),
        "tensile_steel_yielded": bool(b.tensile_steel_yielded),
        "pt": round(b.pt, 5),
        "pb": round(b.pb, 5),
        "pf": round(b.pf, 5),
        "ptb": round(b.ptb, 5),
        "pt_ok": bool(b.pt_ok),
    }


def _serialize_sls(s) -> Dict[str, Any] | None:
    if s is None:
        return None
    return {
        "direction": s.direction,
        "m_sls_knm": round(s.m_sls_knm, 2),
        "neutral_axis_x_mm": round(s.neutral_axis_x_mm, 1),
        "i_cr_mm4": float(s.i_cr_mm4),
        "sigma_c_mpa": round(s.sigma_c_mpa, 2),
        "sigma_ca_mpa": round(s.sigma_ca_mpa, 2),
        "ok_sigma_c": bool(s.ok_sigma_c),
        "sigma_s_mpa": round(s.sigma_s_mpa, 2),
        "sigma_sa_mpa": round(s.sigma_sa_mpa, 2),
        "ok_sigma_s": bool(s.ok_sigma_s),
        "crack_width_mm": round(s.crack_width_mm, 4),
        "allowable_crack_width_mm": round(s.allowable_crack_width_mm, 4),
        "ok_crack": bool(s.ok_crack),
        "ok": bool(s.ok),
    }


def run_and_serialize(cfg: DesignConfig, include_mphi: bool = True) -> Dict[str, Any]:
    """設計計算を実行し、フロントエンド描画用のJSON互換辞書を返す"""
    res = run_design(cfg)
    sec = res.section_midspan
    ana = res.analysis
    sh = res.shear_check
    df = res.deflection_check
    an = res.anchorage

    phi_pos, m_pos = ([], [])
    phi_neg, m_neg = ([], [])
    if include_mphi:
        pp, mp = calc_moment_curvature(cfg, sec, positive=True, n_points=30)
        phi_pos = [round(float(v), 6) for v in pp]
        m_pos = [round(float(v), 2) for v in mp]
        if res.bending_neg_fiber is not None:
            pn, mn = calc_moment_curvature(cfg, res.section_support, positive=False, n_points=30)
            phi_neg = [round(float(v), 6) for v in pn]
            m_neg = [round(float(v), 2) for v in mn]

    report_md = generate_markdown_report(res, filepath=None)

    rebar_layers_json = [
        {
            "side": l.side,
            "layer_index": l.layer_index,
            "bar_name": l.bar_name,
            "bar_dia": l.bar_dia,
            "count": l.count,
            "area": round(l.area, 1),
            "y_from_top": round(l.y_from_top, 1),
            "clear_h_spacing": round(l.clear_h_spacing, 1),
            "center_h_spacing": round(l.center_h_spacing, 1),
            "zone": l.zone,
            "x_positions": [round(float(x), 1) for x in l.x_positions],
        }
        for l in sec.all_rebar_layers()
    ]

    return {
        "config": config_to_dict(cfg),
        "summary": {
            "check_scope": res.check_scope.value,
            "ok_all": bool(res.ok_all),
            "ok_bending_uls": bool(res.ok_bending_uls),
            "ok_detailing": bool(res.ok_detailing),
            "ok_shear": bool(res.ok_shear),
            "ok_sls": bool(res.ok_sls),
            "total_concrete_volume_m3": round(ana.total_concrete_volume_m3, 2),
            "avg_self_weight_kn_m": round(ana.avg_self_weight_kn_m, 2),
            "resolved_ec": round(cfg.material.resolved_ec(), 0),
            "resolved_fyk": round(cfg.material.resolved_fyk(), 1),
            "resolved_n": round(cfg.material.resolved_n(cfg.code), 2),
        },
        "section_geom": {
            "section_type": cfg.section.section_type.value,
            "h": sec.h,
            "h_support": res.section_support.h,
            "b_top": cfg.section.b_top,
            "t_top": cfg.section.t_top,
            "b_w": sec.b_web_total,
            "b_bot": cfg.section.b_bot,
            "t_bot": cfg.section.t_bot,
            "n_webs": cfg.section.n_webs,
            "t_web": cfg.section.t_web,
            "area_mm2": round(sec.area_mm2(), 0),
            "area_m2": round(sec.area_m2(), 4),
            "centroid_y_from_top": round(sec.centroid_y_from_top(), 1),
            "inertia_gross_m4": round(sec.inertia_gross_m4(), 5),
            "d_pos": round(sec.effective_depth_positive(), 1),
            "d_neg": round(sec.effective_depth_negative(), 1),
            "as_bot": round(sec.total_bottom_steel_area(), 1),
            "as_top": round(sec.total_top_steel_area(), 1),
            "strips": [list(s) for s in sec.concrete_strips()],
            "rebar_layers": rebar_layers_json,
        },
        "detailing": [
            {
                "name": item.name,
                "actual": round(item.actual, 1),
                "limit": round(item.limit, 1),
                "unit": item.unit,
                "operator": item.operator,
                "ok": bool(item.ok),
                "note": item.note,
            }
            for item in res.detailing_checks
        ],
        "analysis": {
            "x_m": [round(float(v), 3) for v in ana.x_m],
            "h_mm": [round(float(v), 1) for v in ana.h_mm],
            "m_uls_max": [round(float(v), 2) for v in ana.m_uls_max],
            "m_uls_min": [round(float(v), 2) for v in ana.m_uls_min],
            "v_uls_max": [round(float(v), 2) for v in ana.v_uls_max],
            "v_uls_min": [round(float(v), 2) for v in ana.v_uls_min],
            "deflection_live_mm": [round(float(v), 3) for v in ana.deflection_live_mm],
            "deflection_sls_mm": [round(float(v), 3) for v in ana.deflection_sls_mm],
            "support_positions_m": [round(float(v), 3) for v in ana.support_positions_m],
            "max_pos_moment_uls": round(ana.max_pos_moment_uls, 2),
            "max_pos_moment_x": round(ana.max_pos_moment_x, 2),
            "max_neg_moment_uls": round(ana.max_neg_moment_uls, 2),
            "max_neg_moment_x": round(ana.max_neg_moment_x, 2),
            "max_shear_uls": round(ana.max_shear_uls, 2),
            "max_shear_x": round(ana.max_shear_x, 2),
            "max_pos_moment_sls": round(ana.max_pos_moment_sls, 2),
            "max_neg_moment_sls": round(ana.max_neg_moment_sls, 2),
            "max_deflection_live_mm": round(ana.max_deflection_live_mm, 2),
            "max_deflection_sls_mm": round(ana.max_deflection_sls_mm, 2),
        },
        "bending": {
            "pos_fiber": _serialize_bending(res.bending_pos_fiber),
            "pos_block": _serialize_bending(res.bending_pos_block),
            "neg_fiber": _serialize_bending(res.bending_neg_fiber),
            "neg_block": _serialize_bending(res.bending_neg_block),
            "m_phi_pos": {"phi": phi_pos, "m": m_pos},
            "m_phi_neg": {"phi": phi_neg, "m": m_neg},
        },
        "shear": {
            "code": sh.code,
            "v_d_kn": round(sh.v_d_kn, 2),
            "v_design_demand_kn": round(sh.v_design_demand_kn, 2),
            "v_cd_kn": round(sh.v_cd_kn, 2),
            "v_sd_kn": round(sh.v_sd_kn, 2),
            "v_ud_kn": round(sh.v_ud_kn, 2),
            "v_wcd_kn": round(sh.v_wcd_kn, 2),
            "shear_ratio": round(sh.shear_ratio, 4),
            "web_crush_ratio": round(sh.web_crush_ratio, 4),
            "stirrup_required_by_calc": bool(sh.stirrup_required_by_calc),
            "stirrup_bar": sh.stirrup_bar,
            "stirrup_legs": sh.stirrup_legs,
            "stirrup_spacing_mm": sh.stirrup_spacing_mm,
            "req_spacing_by_strength_mm": round(sh.req_spacing_by_strength_mm, 1) if sh.req_spacing_by_strength_mm < 1e6 else None,
            "max_spacing_by_detail_mm": round(sh.max_spacing_by_detail_mm, 1),
            "pw_actual": round(sh.pw_actual, 5),
            "pw_min": round(sh.pw_min, 5),
            "ok_strength": bool(sh.ok_strength),
            "ok_web_crush": bool(sh.ok_web_crush),
            "ok_detailing": bool(sh.ok_detailing),
            "ok": bool(sh.ok),
        },
        "serviceability": {
            "pos": _serialize_sls(res.sls_pos),
            "neg": _serialize_sls(res.sls_neg),
            "deflection": {
                "max_span_m": df.max_span_m,
                "delta_live_mm": round(df.delta_live_mm, 2),
                "delta_sls_mm": round(df.delta_sls_mm, 2),
                "limit_ratio": df.limit_ratio,
                "delta_limit_mm": round(df.delta_limit_mm, 1),
                "ratio": round(df.ratio, 4),
                "ok": bool(df.ok),
            },
        },
        "anchorage": {
            "main_bar": an.main_bar,
            "main_bar_dia_mm": an.main_bar_dia_mm,
            "f_bod_mpa": round(an.f_bod_mpa, 2),
            "kc": round(an.kc, 2),
            "alpha_confine": an.alpha_confine,
            "basic_dev_length_ld_mm": round(an.basic_dev_length_ld_mm, 0),
            "comp_dev_length_mm": round(an.comp_dev_length_mm, 0),
            "comp_dev_with_hook_mm": round(an.comp_dev_with_hook_mm, 0),
            "main_hook_radius_mm": round(an.main_hook_radius_mm, 0),
            "main_hook_ext_mm": round(an.main_hook_ext_mm, 0),
            "stirrup_bar": an.stirrup_bar,
            "stirrup_hook_radius_mm": round(an.stirrup_hook_radius_mm, 0),
            "stirrup_hook_ext_mm": round(an.stirrup_hook_ext_mm, 0),
        },
        "report_md": report_md,
    }


def get_presets() -> List[Dict[str, Any]]:
    """テンプレートプリセット一覧を生成 (プロジェクト管理の「プリセットから新規作成」用)"""
    mat30 = MaterialConfig(fck=30.0, steel_grade="SD345", gamma_rc=24.5, g_max=20.0)
    mat40 = MaterialConfig(fck=40.0, steel_grade="SD345", gamma_rc=24.5, g_max=20.0)
    mat50 = MaterialConfig(fck=50.0, steel_grade="SD390", gamma_rc=24.5, g_max=20.0)
    loads = LoadConfig(include_self_weight=True, w_dead_extra=0.0, w_live_uniform=52.0)

    def make_box(
        h: float,
        bot_layers: List[int],
        top_layers: List[int],
        b_top: float = 1000.0,
        t_top: float = 250.0,
        b_bot: float = 1000.0,
        t_bot: float = 250.0,
        t_web: float = 200.0,
        bot_bar: str = "D35",
        top_bar: str = "D35",
        cover: float = 40.0,
        stirrup_spacing: float = 150.0,
    ) -> SectionConfig:
        return SectionConfig(
            section_type=SectionType.BOX,
            h=h,
            b_top=b_top,
            t_top=t_top,
            b_bot=b_bot,
            t_bot=t_bot,
            n_webs=2,
            t_web=t_web,
            bottom_rebar=RebarArrangement(bar_name=bot_bar, layers=bot_layers, cover=cover),
            top_rebar=RebarArrangement(bar_name=top_bar, layers=top_layers, cover=cover),
            stirrup_bar="D16",
            stirrup_legs=4,
            stirrup_spacing=stirrup_spacing,
        )

    code = DesignCode.JRA
    cases: List[DesignConfig] = [
        DesignConfig(
            project_name="案1: 100m単純桁 (箱形 h=9500mm)",
            code=code,
            environment=EnvironmentClass.NORMAL,
            material=mat50,
            factors=SafetyFactors.for_code(code),
            section=make_box(
                9500.0,
                [30, 30, 30, 30],
                [8],
                b_top=3000.0,
                t_top=250.0,
                b_bot=3000.0,
                t_bot=420.0,
                t_web=180.0,
                bot_bar="D41",
                top_bar="D35",
                cover=45.0,
                stirrup_spacing=120.0,
            ),
            loads=loads,
            bridge=BridgeConfig(bridge_type=BridgeType.SIMPLE, spans=[100.0]),
        ),
        DesignConfig(
            project_name="案2a: 3径間連続桁・均一断面 (30+40+30m)",
            code=code,
            environment=EnvironmentClass.NORMAL,
            material=mat30,
            factors=SafetyFactors.for_code(code),
            section=make_box(2900.0, [9, 9], [10, 10, 10], t_top=280.0),
            loads=loads,
            bridge=BridgeConfig(bridge_type=BridgeType.CONTINUOUS, spans=[30.0, 40.0, 30.0]),
        ),
        DesignConfig(
            project_name="案2b: 3径間連続桁・変断面 (h=2000~3000mm)",
            code=code,
            environment=EnvironmentClass.NORMAL,
            material=mat30,
            factors=SafetyFactors.for_code(code),
            section=make_box(2000.0, [9, 9], [10, 10, 10], t_top=280.0),
            loads=loads,
            bridge=BridgeConfig(
                bridge_type=BridgeType.CONTINUOUS,
                spans=[30.0, 40.0, 30.0],
                variable_depth=True,
                h_support=3000.0,
                haunch_ratio=0.25,
            ),
        ),
        DesignConfig(
            project_name="案3: 3径間単純桁 (33.3+33.4+33.3m)",
            code=code,
            environment=EnvironmentClass.NORMAL,
            material=mat40,
            factors=SafetyFactors.for_code(code),
            section=make_box(3200.0, [12, 12, 12], [4], t_bot=280.0),
            loads=loads,
            bridge=BridgeConfig(bridge_type=BridgeType.SIMPLE, spans=[33.3, 33.4, 33.3]),
        ),
        DesignConfig(
            project_name="案4: 3径間ゲルバー桁 (30+40+30m)",
            code=code,
            environment=EnvironmentClass.NORMAL,
            material=mat30,
            factors=SafetyFactors.for_code(code),
            section=make_box(2900.0, [9, 9], [9, 9, 9], t_top=280.0),
            loads=loads,
            bridge=BridgeConfig(
                bridge_type=BridgeType.GERBER,
                spans=[30.0, 40.0, 30.0],
                gerber_hinges=[(1, 8.0), (1, 32.0)],
            ),
        ),
        DesignConfig(
            project_name="案5: 3径間ラーメン橋 (30+40+30m)",
            code=code,
            environment=EnvironmentClass.NORMAL,
            material=mat30,
            factors=SafetyFactors.for_code(code),
            section=make_box(2900.0, [9, 9], [10, 10, 10], t_top=280.0),
            loads=loads,
            bridge=BridgeConfig(
                bridge_type=BridgeType.RAHMEN,
                spans=[30.0, 40.0, 30.0],
                pier_height=10.0,
                pier_width=1000.0,
                pier_depth=1400.0,
                pier_base_fixed=True,
            ),
        ),
        DesignConfig(
            project_name="参考例題ベース: 11m T桁橋 (JSCE)",
            code=DesignCode.JSCE,
            environment=EnvironmentClass.NORMAL,
            material=MaterialConfig(fck=30.0, steel_grade="SD345", modular_ratio_n=7.14, gamma_rc=24.5, g_max=20.0),
            factors=SafetyFactors.for_code(DesignCode.JSCE),
            section=SectionConfig(
                section_type=SectionType.T,
                h=850.0,
                b_top=1000.0,
                t_top=200.0,
                b_w=430.0,
                bottom_rebar=RebarArrangement(bar_name="D35", layers=[5, 5], cover=40.0, vertical_clear_spacing=35.0),
                top_rebar=RebarArrangement(bar_name="D13", layers=[], cover=40.0),
                stirrup_bar="D13",
                stirrup_legs=2,
                stirrup_spacing=150.0,
            ),
            loads=loads,
            bridge=BridgeConfig(bridge_type=BridgeType.SIMPLE, spans=[11.0]),
        ),
    ]
    return [{"id": f"preset_{i}", "label": c.project_name, "config": config_to_dict(c)} for i, c in enumerate(cases)]


def get_factors_preset() -> Dict[str, Any]:
    return {
        "JRA": config_to_dict(DesignConfig(code=DesignCode.JRA))["factors"],
        "JSCE": config_to_dict(DesignConfig(code=DesignCode.JSCE))["factors"],
    }


def calculate_json(payload_json: str, include_mphi: bool = True) -> str:
    """Pyodide 呼び出し用エントリポイント (JSON文字列 -> JSON文字列)"""
    d = json.loads(payload_json)
    cfg = config_from_dict(d)
    res = run_and_serialize(cfg, include_mphi=include_mphi)
    return json.dumps(res, ensure_ascii=False)


def compare_configs_json(configs_json: str) -> str:
    """Pyodide 呼び出し用一括計算エントリポイント"""
    arr = json.loads(configs_json)
    results = [run_and_serialize(config_from_dict(cd), include_mphi=False) for cd in arr]
    return json.dumps({"results": results}, ensure_ascii=False)
