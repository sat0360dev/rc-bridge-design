"""
せん断設計・照査モジュール
道路橋示方書 III編 (Sc + Ss, 斜め圧縮上限) および コンクリート標準示方書 (Vcd + Vsd, Vwcd) に対応。
必要スターラップ間隔・最小補強筋比・最大間隔の構造細目も自動照査する。
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from .config import DesignCode, DesignConfig
from .materials import concrete_tauc_jra, get_rebar, interp_table
from .section import RCSection

# 道路橋示方書 III編 寸法効果係数 ce (d [mm] -> ce)
_JRA_CE_TABLE = (
    (1000.0, 1.0),
    (3000.0, 0.7),
    (5000.0, 0.6),
    (10000.0, 0.5),
)

# 道路橋示方書 III編 引張鉄筋比係数 cpt (pt [%] -> cpt)
_JRA_CPT_TABLE = (
    (0.2, 0.9),
    (0.3, 1.0),
    (0.5, 1.2),
    (1.0, 1.5),
    (1.5, 1.5),
)

# 道路橋示方書 III編 斜め圧縮破壊に対する上限平均せん断応力度 τ_umax (f'ck -> N/mm^2)
_JRA_TAU_UMAX_TABLE = (
    (21.0, 3.6),
    (24.0, 4.0),
    (27.0, 4.3),
    (30.0, 4.6),
    (40.0, 5.5),
    (50.0, 6.2),
    (60.0, 6.8),
)


@dataclass
class ShearCheckResult:
    """せん断耐力およびスターラップ配筋の照査結果"""
    code: str
    v_d_kn: float                   # 設計作用せん断力 |Vd| (kN)
    v_design_demand_kn: float       # γi * |Vd| (kN)
    v_cd_kn: float                  # コンクリート負担設計せん断耐力 Vcd (または φs*Sc) (kN)
    v_sd_kn: float                  # せん断補強鉄筋負担設計せん断耐力 Vsd (または φs*Ss) (kN)
    v_ud_kn: float                  # 合計設計せん断耐力 Vcd + Vsd (kN)
    v_wcd_kn: float                 # 斜め圧縮破壊耐力上限 Vwcd (または φs*Su,max) (kN)
    shear_ratio: float              # γi * |Vd| / Vud (<= 1.0 でOK)
    web_crush_ratio: float          # γi * |Vd| / Vwcd (<= 1.0 でOK)
    stirrup_required_by_calc: bool  # 計算上せん断補強鉄筋が必要か
    stirrup_bar: str
    stirrup_legs: int
    stirrup_spacing_mm: float       # 設定スターラップ間隔 (mm)
    req_spacing_by_strength_mm: float  # 耐力上の必要最大間隔 (mm, 不要時は inf)
    max_spacing_by_detail_mm: float    # 構造細目上の最大間隔 (mm)
    pw_actual: float                # スターラップ比 Aw / (bw * s)
    pw_min: float                   # 最小スターラップ比 (JRA: 0.0020, JSCE: 0.0015)
    ok_strength: bool
    ok_web_crush: bool
    ok_detailing: bool
    ok: bool


def check_shear(
    cfg: DesignConfig,
    section: RCSection,
    v_d_kn: float,
    positive_moment_zone: bool = True,
) -> ShearCheckResult:
    """
    指定断面・作用せん断力 v_d_kn (kN) に対するせん断照査を実施する。
    """
    factors = cfg.factors
    assert factors is not None
    mat = cfg.material
    fck = mat.fck
    fwyk = mat.resolved_fwyk()
    bw = section.b_web_total

    if positive_moment_zone:
        d = section.effective_depth_positive()
        as_tens = section.total_bottom_steel_area()
    else:
        d = section.effective_depth_negative()
        as_tens = section.total_top_steel_area()

    st_spec = get_rebar(section.cfg.stirrup_bar)
    aw = section.cfg.stirrup_legs * st_spec.area  # mm^2
    s = section.cfg.stirrup_spacing               # mm
    theta_rad = math.radians(section.cfg.stirrup_angle_deg)
    sin_cos = math.sin(theta_rad) + math.cos(theta_rad)
    z = d / 1.15

    v_abs = abs(v_d_kn)
    v_demand = factors.gamma_i * v_abs

    if cfg.code == DesignCode.JSCE:
        fcd = fck / factors.gamma_c
        fwyd = fwyk / factors.gamma_s
        gb_c = factors.gamma_b_shear     # 通常 1.3
        gb_s = 1.15                      # JSCE せん断補強筋の部材係数

        # 斜め圧縮破壊耐力 Vwcd
        fwcd = min(1.25 * math.sqrt(fcd), 7.8)
        v_wcd_kn = (fwcd * bw * d / gb_c) * 1e-3

        # コンクリート負担分 Vcd
        beta_d = min((1000.0 / d) ** 0.25, 1.5)
        pv = as_tens / (bw * d) if (bw * d) > 0 else 0.0
        beta_p = min((100.0 * pv) ** (1.0 / 3.0), 1.5) if pv > 0 else 0.0
        beta_n = 1.0
        fvcd = min(0.20 * (fcd ** (1.0 / 3.0)), 0.72)
        v_cd_kn = (beta_d * beta_p * beta_n * fvcd * bw * d / gb_c) * 1e-3

        # スターラップ負担分 Vsd
        v_sd_kn = (aw * fwyd * sin_cos / s * z / gb_s) * 1e-3
        v_ud_kn = v_cd_kn + v_sd_kn

        # 必要間隔
        v_s_req = v_demand - v_cd_kn
        if v_s_req > 0.0:
            s_req_strength = (aw * fwyd * sin_cos * z / gb_s) / (v_s_req * 1000.0)
        else:
            s_req_strength = float("inf")

        pw_min = 0.0015
    else:
        # JRA (道路橋示方書 III編)
        phi_s = factors.phi_s
        ce = interp_table(_JRA_CE_TABLE, d)
        pt_pct = (100.0 * as_tens / (bw * d)) if (bw * d) > 0 else 0.0
        cpt = interp_table(_JRA_CPT_TABLE, pt_pct)
        cc = 1.0
        tau_c = concrete_tauc_jra(fck)
        sc_kn = (cc * ce * cpt * tau_c * bw * d) * 1e-3

        fwyd = fwyk / factors.gamma_s
        ss_kn = (aw * fwyd * z * sin_cos / s) * 1e-3

        tau_umax = interp_table(_JRA_TAU_UMAX_TABLE, fck)
        su_max_kn = (tau_umax * bw * d) * 1e-3

        v_cd_kn = phi_s * sc_kn
        v_sd_kn = phi_s * ss_kn
        v_ud_kn = v_cd_kn + v_sd_kn
        v_wcd_kn = phi_s * su_max_kn

        v_s_req = v_demand - v_cd_kn
        if v_s_req > 0.0:
            s_req_strength = (phi_s * aw * fwyd * z * sin_cos) / (v_s_req * 1000.0)
        else:
            s_req_strength = float("inf")

        pw_min = 0.0020

    stirrup_req = v_demand > v_cd_kn
    if stirrup_req:
        max_s_detail = min(0.5 * d, 300.0)
    else:
        max_s_detail = min(0.75 * d, 400.0)

    pw_actual = aw / (bw * s) if (bw * s) > 0 else 0.0
    s_max_by_pw = aw / (pw_min * bw) if (pw_min * bw) > 0 else float("inf")
    max_s_detail_all = min(max_s_detail, s_max_by_pw)

    shear_ratio = (v_demand / v_ud_kn) if v_ud_kn > 1e-9 else float("inf")
    web_crush_ratio = (v_demand / v_wcd_kn) if v_wcd_kn > 1e-9 else float("inf")

    ok_strength = shear_ratio <= 1.0 + 1e-9
    ok_web_crush = web_crush_ratio <= 1.0 + 1e-9
    ok_detailing = (s <= max_s_detail_all + 1e-6) and (pw_actual >= pw_min - 1e-9)

    return ShearCheckResult(
        code=cfg.code.value,
        v_d_kn=v_abs,
        v_design_demand_kn=v_demand,
        v_cd_kn=v_cd_kn,
        v_sd_kn=v_sd_kn,
        v_ud_kn=v_ud_kn,
        v_wcd_kn=v_wcd_kn,
        shear_ratio=shear_ratio,
        web_crush_ratio=web_crush_ratio,
        stirrup_required_by_calc=stirrup_req,
        stirrup_bar=section.cfg.stirrup_bar,
        stirrup_legs=section.cfg.stirrup_legs,
        stirrup_spacing_mm=s,
        req_spacing_by_strength_mm=s_req_strength,
        max_spacing_by_detail_mm=max_s_detail_all,
        pw_actual=pw_actual,
        pw_min=pw_min,
        ok_strength=ok_strength,
        ok_web_crush=ok_web_crush,
        ok_detailing=ok_detailing,
        ok=(ok_strength and ok_web_crush and ok_detailing),
    )
