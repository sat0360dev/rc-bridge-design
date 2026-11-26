"""
付着・定着・鉄筋加工細目モジュール
基本定着長 ld、圧縮定着長、標準フック、曲げ内半径を道路橋示方書 / コンクリート標準示方書に基づき算定する。
"""

from __future__ import annotations

from dataclasses import dataclass
from .config import DesignCode, DesignConfig
from .materials import concrete_bond_strength, get_rebar
from .section import RCSection


@dataclass
class AnchorageResult:
    """主鉄筋およびスターラップの定着・フック諸元"""
    main_bar: str
    main_bar_dia_mm: float
    f_bod_mpa: float               # 設計付着強度 (N/mm^2)
    kc: float                      # 横補強筋効果パラメータ kc
    alpha_confine: float           # 横補強筋による低減係数 α
    basic_dev_length_ld_mm: float  # 基本定着長 ld (mm)
    comp_dev_length_mm: float      # 圧縮定着長 (フック無し 15φ, mm)
    comp_dev_with_hook_mm: float   # 圧縮定着長 (フック有り 10φ, mm)
    main_hook_radius_mm: float     # 主鉄筋フック曲げ内半径 (mm)
    main_hook_ext_mm: float        # 主鉄筋半円形フック直線延長 (4φかつ60mm以上, mm)
    stirrup_bar: str
    stirrup_hook_radius_mm: float  # スターラップ直角フック曲げ内半径 (mm)
    stirrup_hook_ext_mm: float     # スターラップ直角フック直線延長 (12φ以上, mm)


def calc_anchorage(cfg: DesignConfig, section: RCSection) -> AnchorageResult:
    """主鉄筋(下側基準)およびスターラップの定着長・フック寸法を算定"""
    factors = cfg.factors
    assert factors is not None
    mat = cfg.material
    fck = mat.fck
    fyk = mat.resolved_fyk()
    fyd = fyk / factors.gamma_s

    layers = section.bottom_layers() or section.top_layers()
    if layers:
        bar_name = layers[0].bar_name
        phi = layers[0].bar_dia
        clear_h = layers[0].clear_h_spacing
        cover_main = section.cfg.bottom_rebar.cover + section.stirrup_spec.nominal_dia
    else:
        spec = get_rebar("D25")
        bar_name = spec.name
        phi = spec.nominal_dia
        clear_h = 50.0
        cover_main = 50.0

    # 設計付着強度
    gamma_c_bond = factors.gamma_c if cfg.code == DesignCode.JSCE else 1.3
    f_bod = concrete_bond_strength(fck, gamma_c=gamma_c_bond, code=cfg.code.value)

    # 横方向鉄筋(スターラップ)の効果係数 α (JSCE 6.4 / 道示参考)
    c_eff = min(cover_main, 0.5 * max(clear_h, 0.0))
    at_one_leg = section.stirrup_spec.area
    s_st = section.cfg.stirrup_spacing
    kc = (c_eff / phi) + (15.0 * at_one_leg) / (s_st * phi)
    if kc <= 1.0:
        alpha = 1.0
    elif kc <= 1.5:
        alpha = 0.9
    elif kc <= 2.0:
        alpha = 0.8
    elif kc <= 2.5:
        alpha = 0.7
    else:
        alpha = 0.6

    if cfg.code == DesignCode.JSCE:
        ld = max(alpha * (fyd / (4.0 * f_bod)) * phi, 20.0 * phi)
    else:
        # 道路橋示方書 III編: 基本定着長 (概ね 35φ~40φ または α*fyd/(4*fbod)*φ の安全側)
        ld_formula = alpha * (fyd / (4.0 * f_bod)) * phi
        ld = max(ld_formula, 35.0 * phi)

    # 標準フック曲げ内半径 (参考資料 p.39 表 / 道示 III編)
    grade = mat.steel_grade.upper()
    if grade in ("SD390",):
        r_main_mult = 3.0
    elif grade in ("SD490",):
        r_main_mult = 3.5
    else:
        r_main_mult = 2.5

    st_grade = mat.stirrup_grade.upper()
    if st_grade == "SD390":
        r_st_mult = 2.5
    elif st_grade == "SD490":
        r_st_mult = 3.0
    else:
        r_st_mult = 2.0

    st_dia = section.stirrup_spec.nominal_dia
    return AnchorageResult(
        main_bar=bar_name,
        main_bar_dia_mm=phi,
        f_bod_mpa=f_bod,
        kc=kc,
        alpha_confine=alpha,
        basic_dev_length_ld_mm=ld,
        comp_dev_length_mm=15.0 * phi,
        comp_dev_with_hook_mm=10.0 * phi,
        main_hook_radius_mm=r_main_mult * phi,
        main_hook_ext_mm=max(4.0 * phi, 60.0),
        stirrup_bar=section.stirrup_spec.name,
        stirrup_hook_radius_mm=r_st_mult * st_dia,
        stirrup_hook_ext_mm=12.0 * st_dia,
    )
