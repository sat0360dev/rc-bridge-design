"""
曲げ耐力・曲げ照査モジュール
- ファイバー法 (分割法) による任意断面(矩形・T・I・箱形)・複鉄筋・正負曲げの終局曲げモーメント Mu 算定
- 等価応力ブロック法による終局曲げモーメント算定 (検算・参考資料照合用)
- 曲げモーメント-曲率 (M-φ) 関係の算定
- 引張鉄筋比・つり合い鉄筋比の照査
道路橋示方書 (JRA) および コンクリート標準示方書 (JSCE) に対応。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple
import math
import numpy as np

from .config import DesignCode, DesignConfig
from .materials import (
    concrete_eps_cu,
    concrete_k1_beta,
    concrete_stress_uls,
    steel_stress_uls,
)
from .section import RCSection


@dataclass
class BendingCheckResult:
    """正曲げまたは負曲げに対する終局曲げ照査結果"""
    direction: str                # "正曲げ (下側引張)" or "負曲げ (上側引張)"
    method: str                   # "Fiber" or "StressBlock"
    m_d_knm: float                # 設計作用曲げモーメント |Md| (kN*m)
    m_u_knm: float                # 終局曲げモーメント Mu (係数適用前, kN*m)
    m_ud_knm: float               # 設計曲げ耐力 Mud (φb or 1/γb 適用後, kN*m)
    ratio: float                  # 照査値 γi * |Md| / Mud (<= 1.0 でOK)
    ok: bool
    neutral_axis_x_mm: float      # 圧縮縁からの中立軸深さ x (mm)
    effective_depth_d_mm: float   # 有効高さ d (mm)
    tensile_steel_area_mm2: float # 引張側鉄筋断面積 As (mm^2)
    tensile_steel_strain: float   # 最外引張鉄筋のひずみ (負が引張)
    tensile_steel_yielded: bool   # 引張鉄筋が降伏しているか
    pt: float                     # 引張鉄筋比 As / (bw * d)
    ptb: float                    # つり合い鉄筋比 (pb + pf)
    pt_ok: bool                   # 0.003 <= pt <= 0.75*ptb の判定
    pb: float = 0.0               # 矩形ウェブ相当のつり合い鉄筋比
    pf: float = 0.0               # 圧縮フランジ寄与分の等価鉄筋比


def _calc_reinforcement_ratios(
    section: RCSection,
    comp_strips: List[Tuple[float, float, float]],
    as_tens: float,
    d_eff: float,
    fck: float,
    fcd: float,
    fyd: float,
    es: float,
    eps_cu: float,
    k1: float,
    beta: float,
) -> Tuple[float, float, float, float, bool]:
    """T形・箱形等の任意圧縮フランジ断面に対する pt, pb, pf, ptb, pt_ok を算定"""
    bw = section.b_web_total
    if bw <= 0.0 or d_eff <= 0.0 or fyd <= 0.0:
        return 0.0, 0.0, 0.0, 0.0, False
    pt = as_tens / (bw * d_eff)
    alpha_b = min(0.88 - 0.004 * fck, 0.68)
    xb_ratio = eps_cu / (eps_cu + fyd / es)
    pb = alpha_b * xb_ratio * (fcd / fyd)

    pf = 0.0
    if len(comp_strips) >= 2 and comp_strips[0][2] > bw:
        t_comp = comp_strips[0][1] - comp_strips[0][0]
        t_eff = min(t_comp, beta * xb_ratio * d_eff)
        pf = (k1 * fcd * (comp_strips[0][2] - bw) * t_eff) / (fyd * bw * d_eff)

    ptb = pb + pf
    pt_ok = (pt >= 0.003) and (pt <= 0.75 * ptb)
    return pt, pb, pf, ptb, pt_ok


def _transformed_section_data(section: RCSection, positive: bool):
    """
    正曲げ(上縁圧縮)または負曲げ(下縁圧縮)に対し、
    圧縮縁を y=0 とした座標系でのコンクリート幅関数と鉄筋リストを返す。
    """
    h = section.h
    strips = section.concrete_strips()
    rebar_layers = section.all_rebar_layers()

    if positive:
        comp_strips = strips
        bars = [(l.y_from_top, l.area, l.side == "bottom") for l in rebar_layers]
        d_eff = section.effective_depth_positive()
        as_tens = section.total_bottom_steel_area()
    else:
        # 上下反転: y_new = h - y_old
        comp_strips = [(h - y1, h - y0, w) for (y0, y1, w) in reversed(strips)]
        bars = [(h - l.y_from_top, l.area, l.side == "top") for l in rebar_layers]
        d_eff = section.effective_depth_negative()
        as_tens = section.total_top_steel_area()

    return comp_strips, bars, d_eff, as_tens


def _width_from_strips(strips: List[Tuple[float, float, float]], y: float) -> float:
    for y0, y1, w in strips:
        if y0 - 1e-9 <= y <= y1 + 1e-9:
            return w
    return 0.0


def calc_ultimate_moment_fiber(
    cfg: DesignConfig,
    section: RCSection,
    m_d_knm: float,
    positive: bool = True,
    n_axial_kn: float = 0.0,
) -> BendingCheckResult:
    """
    ファイバー法 (分割法) による終局曲げモーメント算定と照査。
    """
    factors = cfg.factors
    assert factors is not None
    mat = cfg.material
    code_str = cfg.code.value
    fck = mat.fck
    fyk = mat.resolved_fyk()
    es = mat.es
    gamma_c = factors.gamma_c
    gamma_s = factors.gamma_s
    eps_cu = concrete_eps_cu(fck, code_str)

    h = section.h
    n_div = max(40, cfg.fiber_divisions)
    dy = h / n_div
    comp_strips, bars, d_eff, as_tens = _transformed_section_data(section, positive)

    # コンクリートファイバー中心座標と面積
    y_fibers = np.array([(i + 0.5) * dy for i in range(n_div)], dtype=float)
    a_fibers = np.array([_width_from_strips(comp_strips, float(y)) * dy for y in y_fibers], dtype=float)
    y_ref = 0.5 * h  # モーメント基準軸 (N=0では結果不変; N!=0では図心とする)
    if abs(n_axial_kn) > 1e-9:
        y_ref = float(np.sum(a_fibers * y_fibers) / np.sum(a_fibers))

    n_target_n = n_axial_kn * 1000.0  # kN -> N

    def axial_force(x: float) -> float:
        nc = 0.0
        for y, a in zip(y_fibers, a_fibers):
            if y < x:
                eps = eps_cu * (x - y) / x
                nc += concrete_stress_uls(eps, fck, gamma_c, code_str, eps_cu=eps_cu) * a
        ns = 0.0
        for y_s, a_s, _ in bars:
            eps = eps_cu * (x - y_s) / x
            ns += steel_stress_uls(eps, fyk, es, gamma_s) * a_s
        return nc + ns

    # 二分法で N(x) = n_target_n となる中立軸 x を探索
    x_lo = 1e-3
    x_hi = h
    f_lo = axial_force(x_lo) - n_target_n
    f_hi = axial_force(x_hi) - n_target_n
    # 軸圧縮力が大きい場合に上限を拡張
    while f_hi < 0.0 and x_hi < 20.0 * h:
        x_hi *= 2.0
        f_hi = axial_force(x_hi) - n_target_n

    if f_lo * f_hi > 0.0:
        # 鉄筋なし等で解が端にある場合
        x_sol = x_lo if abs(f_lo) < abs(f_hi) else x_hi
    else:
        for _ in range(80):
            x_mid = 0.5 * (x_lo + x_hi)
            f_mid = axial_force(x_mid) - n_target_n
            if abs(f_mid) < 1e-3 or (x_hi - x_lo) < 1e-6:
                x_sol = x_mid
                break
            if f_lo * f_mid <= 0.0:
                x_hi = x_mid
                f_hi = f_mid
            else:
                x_lo = x_mid
                f_lo = f_mid
        else:
            x_sol = 0.5 * (x_lo + x_hi)

    # 終局曲げモーメント Mu (N*mm -> kN*m)
    m_uc = 0.0
    for y, a in zip(y_fibers, a_fibers):
        if y < x_sol:
            eps = eps_cu * (x_sol - y) / x_sol
            sig = concrete_stress_uls(eps, fck, gamma_c, code_str, eps_cu=eps_cu)
            m_uc += sig * a * (y_ref - y)

    m_us = 0.0
    eps_s_outer = 0.0
    max_y_tens = 0.0
    for y_s, a_s, is_tens in bars:
        eps = eps_cu * (x_sol - y_s) / x_sol
        sig = steel_stress_uls(eps, fyk, es, gamma_s)
        m_us += sig * a_s * (y_ref - y_s)
        if is_tens and y_s > max_y_tens:
            max_y_tens = y_s
            eps_s_outer = eps

    m_u_knm = max(0.0, (m_uc + m_us) * 1e-6)

    # 設計曲げ耐力 Mud
    if cfg.code == DesignCode.JRA:
        m_ud_knm = factors.phi_b * m_u_knm
    else:
        m_ud_knm = m_u_knm / factors.gamma_b_bending

    md_abs = abs(m_d_knm)
    ratio = (factors.gamma_i * md_abs / m_ud_knm) if m_ud_knm > 1e-9 else float("inf")

    # 鉄筋比・つり合い鉄筋比チェック
    fyd = fyk / gamma_s
    fcd = fck / gamma_c
    eps_y = fyd / es
    k1, beta = concrete_k1_beta(fck, code_str)
    pt, pb, pf, ptb, pt_ok = _calc_reinforcement_ratios(
        section, comp_strips, as_tens, d_eff, fck, fcd, fyd, es, eps_cu, k1, beta
    )

    return BendingCheckResult(
        direction="正曲げ (下側引張)" if positive else "負曲げ (上側引張)",
        method="Fiber",
        m_d_knm=md_abs,
        m_u_knm=m_u_knm,
        m_ud_knm=m_ud_knm,
        ratio=ratio,
        ok=(ratio <= 1.0 + 1e-9),
        neutral_axis_x_mm=x_sol,
        effective_depth_d_mm=d_eff,
        tensile_steel_area_mm2=as_tens,
        tensile_steel_strain=eps_s_outer,
        tensile_steel_yielded=(abs(eps_s_outer) >= eps_y * 0.999),
        pt=pt,
        ptb=ptb,
        pt_ok=pt_ok,
        pb=pb,
        pf=pf,
    )


def calc_ultimate_moment_stress_block(
    cfg: DesignConfig,
    section: RCSection,
    m_d_knm: float,
    positive: bool = True,
    include_compression_steel: bool = False,
) -> BendingCheckResult:
    """
    等価応力ブロック法による終局曲げモーメント算定 (任意ストリップ断面対応)。
    参考資料 (p.15-20) との照合・手計算検算用。
    """
    factors = cfg.factors
    assert factors is not None
    mat = cfg.material
    code_str = cfg.code.value
    fck = mat.fck
    fyk = mat.resolved_fyk()
    es = mat.es
    fcd = fck / factors.gamma_c
    fyd = fyk / factors.gamma_s
    k1, beta = concrete_k1_beta(fck, code_str)
    eps_cu = concrete_eps_cu(fck, code_str)
    sigma_block = k1 * fcd

    comp_strips, bars, d_eff, as_tens = _transformed_section_data(section, positive)
    h = section.h

    def concrete_block_force_and_moment(a_depth: float) -> Tuple[float, float]:
        """圧縮縁から深さ a = βx までのコンクリート圧縮合力 C (N) と圧縮縁回りモーメント M_edge (N*mm)"""
        c_force = 0.0
        m_edge = 0.0
        for y0, y1, w in comp_strips:
            if y0 >= a_depth:
                break
            yy1 = min(y1, a_depth)
            dh = yy1 - y0
            if dh > 0:
                df = sigma_block * w * dh
                c_force += df
                m_edge += df * 0.5 * (y0 + yy1)
        return c_force, m_edge

    def net_axial(x: float) -> float:
        a_depth = min(beta * x, h)
        c_force, _ = concrete_block_force_and_moment(a_depth)
        s_force = 0.0
        for y_s, a_s, is_tens in bars:
            if is_tens:
                # 通常の等価応力ブロック法では引張鉄筋降伏を仮定（またはひずみで判定）
                eps = eps_cu * (x - y_s) / x
                s_force += steel_stress_uls(eps, fyk, es, factors.gamma_s) * a_s
            elif include_compression_steel:
                eps = eps_cu * (x - y_s) / x
                s_force += steel_stress_uls(eps, fyk, es, factors.gamma_s) * a_s
        return c_force + s_force

    x_lo, x_hi = 1e-3, h
    for _ in range(80):
        x_mid = 0.5 * (x_lo + x_hi)
        if net_axial(x_mid) > 0.0:
            x_hi = x_mid
        else:
            x_lo = x_mid
    x_sol = 0.5 * (x_lo + x_hi)

    a_depth = min(beta * x_sol, h)
    c_force, m_edge = concrete_block_force_and_moment(a_depth)
    yc = (m_edge / c_force) if c_force > 1e-9 else 0.0

    # 引張側鉄筋図心からのモーメント (単鉄筋なら C*(d - yc) と一致)
    m_u_nmm = c_force * (d_eff - yc)
    if include_compression_steel:
        for y_s, a_s, is_tens in bars:
            if not is_tens:
                eps = eps_cu * (x_sol - y_s) / x_sol
                sig = steel_stress_uls(eps, fyk, es, factors.gamma_s)
                m_u_nmm += sig * a_s * (d_eff - y_s)

    m_u_knm = max(0.0, m_u_nmm * 1e-6)
    if cfg.code == DesignCode.JRA:
        m_ud_knm = factors.phi_b * m_u_knm
    else:
        m_ud_knm = m_u_knm / factors.gamma_b_bending

    md_abs = abs(m_d_knm)
    ratio = (factors.gamma_i * md_abs / m_ud_knm) if m_ud_knm > 1e-9 else float("inf")

    eps_y = fyd / es
    eps_s_outer = eps_cu * (x_sol - d_eff) / x_sol
    pt, pb, pf, ptb, pt_ok = _calc_reinforcement_ratios(
        section, comp_strips, as_tens, d_eff, fck, fcd, fyd, es, eps_cu, k1, beta
    )

    return BendingCheckResult(
        direction="正曲げ (下側引張)" if positive else "負曲げ (上側引張)",
        method="StressBlock",
        m_d_knm=md_abs,
        m_u_knm=m_u_knm,
        m_ud_knm=m_ud_knm,
        ratio=ratio,
        ok=(ratio <= 1.0 + 1e-9),
        neutral_axis_x_mm=x_sol,
        effective_depth_d_mm=d_eff,
        tensile_steel_area_mm2=as_tens,
        tensile_steel_strain=eps_s_outer,
        tensile_steel_yielded=(abs(eps_s_outer) >= eps_y * 0.999),
        pt=pt,
        ptb=ptb,
        pt_ok=pt_ok,
        pb=pb,
        pf=pf,
    )


def calc_moment_curvature(
    cfg: DesignConfig,
    section: RCSection,
    positive: bool = True,
    n_points: int = 35,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    ファイバー法による曲げモーメント-曲率 (M-φ) 関係を算定する。
    戻り値: (phi [1/m], M [kN*m])
    """
    factors = cfg.factors
    assert factors is not None
    mat = cfg.material
    code_str = cfg.code.value
    fck = mat.fck
    fyk = mat.resolved_fyk()
    es = mat.es
    eps_cu = concrete_eps_cu(fck, code_str)

    h = section.h
    n_div = max(40, cfg.fiber_divisions)
    dy = h / n_div
    comp_strips, bars, _, _ = _transformed_section_data(section, positive)
    y_fibers = np.array([(i + 0.5) * dy for i in range(n_div)], dtype=float)
    a_fibers = np.array([_width_from_strips(comp_strips, float(y)) * dy for y in y_fibers], dtype=float)
    y_ref = 0.5 * h

    eps_list = np.linspace(0.00005, eps_cu, n_points)
    phis = [0.0]
    moms = [0.0]

    for ec_top in eps_list:
        def axial_force(x: float) -> float:
            nc = 0.0
            for y, a in zip(y_fibers, a_fibers):
                if y < x:
                    eps = ec_top * (x - y) / x
                    nc += concrete_stress_uls(eps, fck, factors.gamma_c, code_str, eps_cu=eps_cu) * a
            ns = 0.0
            for y_s, a_s, _ in bars:
                eps = ec_top * (x - y_s) / x
                ns += steel_stress_uls(eps, fyk, es, factors.gamma_s) * a_s
            return nc + ns

        x_lo, x_hi = 1e-3, h
        for _ in range(60):
            xm = 0.5 * (x_lo + x_hi)
            if axial_force(xm) > 0.0:
                x_hi = xm
            else:
                x_lo = xm
        x_sol = 0.5 * (x_lo + x_hi)

        m_tot = 0.0
        for y, a in zip(y_fibers, a_fibers):
            if y < x_sol:
                eps = ec_top * (x_sol - y) / x_sol
                m_tot += concrete_stress_uls(eps, fck, factors.gamma_c, code_str, eps_cu=eps_cu) * a * (y_ref - y)
        for y_s, a_s, _ in bars:
            eps = ec_top * (x_sol - y_s) / x_sol
            m_tot += steel_stress_uls(eps, fyk, es, factors.gamma_s) * a_s * (y_ref - y_s)

        phi_per_m = (ec_top / x_sol) * 1000.0  # 1/mm -> 1/m
        phis.append(phi_per_m)
        moms.append(max(0.0, m_tot * 1e-6))

    return np.array(phis, dtype=float), np.array(moms, dtype=float)
