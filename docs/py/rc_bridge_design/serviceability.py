"""
使用限界状態 (限界状態1) 照査モジュール
- ひび割れ無視/考慮の弾性断面応力度計算 (任意断面 RECT/T/I/BOX・正負曲げ対応)
  - コンクリート圧縮縁応力度 σc <= σca
  - 引張鉄筋応力度 σs <= σsa
- 曲げひび割れ幅照査 w <= wa (コンクリート標準示方書 / 道路橋示方書)
- 活荷重たわみ照査 δL <= L / limit_ratio
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple
import math

from .config import DesignCode, DesignConfig, EnvironmentClass
from .section import RCSection
from .bending import _transformed_section_data


@dataclass
class ElasticStressResult:
    """弾性応力度および曲げひび割れ幅の照査結果"""
    direction: str
    m_sls_knm: float
    neutral_axis_x_mm: float
    i_cr_mm4: float
    sigma_c_mpa: float
    sigma_ca_mpa: float
    ok_sigma_c: bool
    sigma_s_mpa: float
    sigma_sa_mpa: float
    ok_sigma_s: bool
    crack_width_mm: float
    allowable_crack_width_mm: float
    ok_crack: bool
    ok: bool


@dataclass
class DeflectionCheckResult:
    """たわみ照査結果"""
    max_span_m: float
    delta_live_mm: float
    delta_sls_mm: float
    limit_ratio: float
    delta_limit_mm: float
    ratio: float
    ok: bool


def calc_elastic_stress_and_crack(
    cfg: DesignConfig,
    section: RCSection,
    m_sls_knm: float,
    positive: bool = True,
) -> ElasticStressResult:
    """
    任意断面の引張側コンクリートを無視したひび割れ弾性断面計算を行い、
    σc, σs および曲げひび割れ幅 w を算定・照査する。
    """
    mat = cfg.material
    n_mod = mat.resolved_n(cfg.code)
    es = mat.es
    fck = mat.fck
    h = section.h
    comp_strips, bars, d_eff, _ = _transformed_section_data(section, positive)

    # 鉄筋がない場合のフォールバック
    if not bars or abs(m_sls_knm) < 1e-9:
        wa = _allowable_crack_width(section, positive, cfg.environment)
        return ElasticStressResult(
            direction="正曲げ (下側引張)" if positive else "負曲げ (上側引張)",
            m_sls_knm=abs(m_sls_knm),
            neutral_axis_x_mm=0.0,
            i_cr_mm4=section.inertia_gross_mm4(),
            sigma_c_mpa=0.0,
            sigma_ca_mpa=mat.resolved_sigma_ca(),
            ok_sigma_c=True,
            sigma_s_mpa=0.0,
            sigma_sa_mpa=mat.resolved_sigma_sa(),
            ok_sigma_s=True,
            crack_width_mm=0.0,
            allowable_crack_width_mm=wa,
            ok_crack=True,
            ok=True,
        )

    def first_moment_about_x(x: float) -> float:
        """中立軸 x 回りの換算断面一次モーメント (圧縮正・引張負)"""
        s_c = 0.0
        for y0, y1, w in comp_strips:
            if y0 >= x:
                break
            yy1 = min(y1, x)
            dh = yy1 - y0
            if dh > 0:
                ym = 0.5 * (y0 + yy1)
                s_c += w * dh * (x - ym)
        s_s = 0.0
        for y_s, a_s, _ in bars:
            # 圧縮鉄筋は (n-1), 引張鉄筋は n
            coef = (n_mod - 1.0) if y_s < x else n_mod
            s_s += coef * a_s * (x - y_s)
        return s_c + s_s

    x_lo, x_hi = 1e-4, h
    for _ in range(70):
        xm = 0.5 * (x_lo + x_hi)
        if first_moment_about_x(xm) > 0.0:
            x_hi = xm
        else:
            x_lo = xm
    x_sol = 0.5 * (x_lo + x_hi)

    # ひび割れ換算断面二次モーメント I_cr (mm^4)
    i_cr = 0.0
    for y0, y1, w in comp_strips:
        if y0 >= x_sol:
            break
        yy1 = min(y1, x_sol)
        dh = yy1 - y0
        if dh > 0:
            ym = 0.5 * (y0 + yy1)
            i_cr += w * (dh ** 3) / 12.0 + (w * dh) * ((x_sol - ym) ** 2)
    for y_s, a_s, _ in bars:
        coef = (n_mod - 1.0) if y_s < x_sol else n_mod
        i_cr += coef * a_s * ((x_sol - y_s) ** 2)

    m_nmm = abs(m_sls_knm) * 1e6
    sigma_c = (m_nmm * x_sol / i_cr) if i_cr > 1e-9 else 0.0

    # 最外縁引張鉄筋位置での応力度および引張鉄筋図心応力度
    tens_bars = [b for b in bars if b[2]]
    y_s_outer = max(b[0] for b in tens_bars) if tens_bars else d_eff
    sigma_s_outer = (n_mod * m_nmm * max(0.0, y_s_outer - x_sol) / i_cr) if i_cr > 1e-9 else 0.0
    sigma_s_centroid = (n_mod * m_nmm * max(0.0, d_eff - x_sol) / i_cr) if i_cr > 1e-9 else 0.0

    sigma_ca = mat.resolved_sigma_ca()
    sigma_sa = mat.resolved_sigma_sa()
    ok_sc = sigma_c <= sigma_ca + 1e-6
    ok_ss = sigma_s_outer <= sigma_sa + 1e-6

    # 曲げひび割れ幅 w の算定 (JSCE式 / 道路橋示方書 共通ベース)
    # w = 1.1 * k1 * k2 * k3 * {4*c + 0.7*(cs - phi)} * (sigma_se / Es + eps_csd)
    layers = section.bottom_layers() if positive else section.top_layers()
    arr = section.cfg.bottom_rebar if positive else section.cfg.top_rebar
    c_main = arr.cover + section.stirrup_spec.nominal_dia  # 主鉄筋かぶり (mm)
    n_layers = max(1, len(layers))
    phi_bar = layers[0].bar_dia if layers else 25.0
    cs_center = layers[0].center_h_spacing if layers else 100.0
    clear_h = max(0.0, cs_center - phi_bar)

    k1 = 1.0  # 異形鉄筋
    factors = cfg.factors
    assert factors is not None
    fcd_ref = fck / factors.gamma_c if cfg.code == DesignCode.JSCE else fck
    k2 = 15.0 / (fcd_ref + 20.0) + 0.7
    k3 = 5.0 * (n_layers + 2.0) / (7.0 * n_layers + 8.0)

    w_mm = 1.1 * k1 * k2 * k3 * (4.0 * c_main + 0.7 * clear_h) * (sigma_s_centroid / es + mat.eps_csd)
    wa_mm = _allowable_crack_width(section, positive, cfg.environment)
    ok_crack = w_mm <= wa_mm + 1e-6

    return ElasticStressResult(
        direction="正曲げ (下側引張)" if positive else "負曲げ (上側引張)",
        m_sls_knm=abs(m_sls_knm),
        neutral_axis_x_mm=x_sol,
        i_cr_mm4=i_cr,
        sigma_c_mpa=sigma_c,
        sigma_ca_mpa=sigma_ca,
        ok_sigma_c=ok_sc,
        sigma_s_mpa=sigma_s_outer,
        sigma_sa_mpa=sigma_sa,
        ok_sigma_s=ok_ss,
        crack_width_mm=w_mm,
        allowable_crack_width_mm=wa_mm,
        ok_crack=ok_crack,
        ok=(ok_sc and ok_ss and ok_crack),
    )


def _allowable_crack_width(
    section: RCSection,
    positive: bool,
    env: EnvironmentClass,
) -> float:
    arr = section.cfg.bottom_rebar if positive else section.cfg.top_rebar
    c_main = arr.cover + section.stirrup_spec.nominal_dia
    if env == EnvironmentClass.NORMAL:
        return 0.005 * c_main
    if env == EnvironmentClass.CORROSIVE:
        return 0.004 * c_main
    return 0.0035 * c_main


def check_deflection(
    cfg: DesignConfig,
    max_span_m: float,
    delta_live_mm: float,
    delta_sls_mm: float,
) -> DeflectionCheckResult:
    """活荷重たわみの照査 (δL <= L / deflection_limit_ratio)"""
    limit_ratio = cfg.bridge.deflection_limit_ratio
    delta_limit = (max_span_m * 1000.0) / limit_ratio
    ratio = delta_live_mm / delta_limit if delta_limit > 1e-9 else 0.0
    return DeflectionCheckResult(
        max_span_m=max_span_m,
        delta_live_mm=delta_live_mm,
        delta_sls_mm=delta_sls_mm,
        limit_ratio=limit_ratio,
        delta_limit_mm=delta_limit,
        ratio=ratio,
        ok=(delta_live_mm <= delta_limit + 1e-6),
    )
