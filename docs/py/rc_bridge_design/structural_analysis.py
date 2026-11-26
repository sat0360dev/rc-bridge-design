"""
2D骨組有限要素法 (FEM) 構造解析モジュール
- 単純桁 (単径間・多径間)
- 多径間連続桁
- ゲルバー桁 (内部ヒンジ対応)
- 多径間ラーメン橋 (橋脚剛結・水平荷重対応)
- 変断面 (ハンチ) 桁および自重自動算定
- 一様活荷重 / 道路橋示方書 L荷重 (p1+p2 移動載荷・市松載荷包絡線) に対応。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
import itertools
import math
import numpy as np

from .config import BridgeConfig, BridgeType, DesignConfig, LoadConfig
from .section import RCSection


@dataclass
class Node2D:
    id: int
    x: float               # m
    z: float               # m
    fix_x: bool = False
    fix_z: bool = False
    fix_r: bool = False


@dataclass
class FrameElement2D:
    id: int
    node_i: int
    node_j: int
    e_kpa: float           # ヤング係数 E (kN/m^2)
    area_m2: float         # 断面積 A (m^2)
    inertia_m4: float      # 断面二次モーメント I (m^4)
    hinge_i: bool = False  # 始端ピン結合 (ゲルバーヒンジ等)
    hinge_j: bool = False  # 終端ピン結合
    is_girder: bool = True
    span_index: int = 0
    section_h_mm: float = 0.0
    self_weight_kn_m: float = 0.0


@dataclass
class LoadCaseResult:
    """単一荷重ケースの解析結果"""
    name: str
    x_m: np.ndarray        # 主桁座標 (m)
    moment_knm: np.ndarray # 曲げモーメント M (kN*m, 下側引張が正)
    shear_kn: np.ndarray   # せん断力 V (kN)
    axial_kn: np.ndarray   # 軸力 N (kN, 圧縮が正)
    deflection_mm: np.ndarray  # 鉛直たわみ δ (mm, 下向きが正)
    reactions: Dict[int, Tuple[float, float, float]]  # node_id -> (Rx, Rz, Rm)


@dataclass
class StructuralAnalysisResult:
    """構造解析の統合結果 (ULS/SLSの設計断面力・包絡線・たわみ)"""
    x_m: np.ndarray
    h_mm: np.ndarray

    # 終局限界状態 (ULS / 限界状態3) 設計断面力 (γa 考慮済み)
    m_uls_max: np.ndarray  # 正曲げ最大包絡線 (kN*m)
    m_uls_min: np.ndarray  # 負曲げ最小包絡線 (kN*m)
    v_uls_max: np.ndarray  # せん断力最大包絡線 (kN)
    v_uls_min: np.ndarray  # せん断力最小包絡線 (kN)

    # 使用限界状態 (SLS / 限界状態1) 設計断面力
    m_sls_max: np.ndarray
    m_sls_min: np.ndarray
    v_sls_max: np.ndarray
    v_sls_min: np.ndarray

    # 活荷重によるたわみ (mm) および全荷重たわみ (mm)
    deflection_live_mm: np.ndarray
    deflection_sls_mm: np.ndarray

    # 主要最大値サマリー
    max_pos_moment_uls: float
    max_pos_moment_x: float
    max_neg_moment_uls: float
    max_neg_moment_x: float
    max_shear_uls: float
    max_shear_x: float

    max_pos_moment_sls: float
    max_neg_moment_sls: float
    max_deflection_live_mm: float
    max_deflection_sls_mm: float
    max_span_m: float

    # 個別荷重ケース結果 (死荷重自重, 付加死荷重, 活荷重代表ケース)
    dead_self_result: LoadCaseResult
    dead_extra_result: LoadCaseResult
    live_base_result: LoadCaseResult

    # 自重統計
    total_concrete_volume_m3: float
    avg_self_weight_kn_m: float
    support_positions_m: List[float]


class Frame2DSolver:
    """2次元骨組 直接剛性法ソルバー"""

    def __init__(self, nodes: List[Node2D], elements: List[FrameElement2D]) -> None:
        self.nodes = nodes
        self.elements = elements
        self.n_dof = 3 * len(nodes)

    @staticmethod
    def _local_stiffness(el: FrameElement2D, length: float) -> np.ndarray:
        E, A, I, L = el.e_kpa, el.area_m2, el.inertia_m4, length
        EA_L = E * A / L
        EI = E * I

        k = np.zeros((6, 6), dtype=float)
        # 軸方向
        k[0, 0] = EA_L
        k[0, 3] = -EA_L
        k[3, 0] = -EA_L
        k[3, 3] = EA_L

        if not el.hinge_i and not el.hinge_j:
            c1 = 12.0 * EI / (L ** 3)
            c2 = 6.0 * EI / (L ** 2)
            c3 = 4.0 * EI / L
            c4 = 2.0 * EI / L
            k[1, 1] = c1;  k[1, 2] = c2;  k[1, 4] = -c1; k[1, 5] = c2
            k[2, 1] = c2;  k[2, 2] = c3;  k[2, 4] = -c2; k[2, 5] = c4
            k[4, 1] = -c1; k[4, 2] = -c2; k[4, 4] = c1;  k[4, 5] = -c2
            k[5, 1] = c2;  k[5, 2] = c4;  k[5, 4] = -c2; k[5, 5] = c3
        elif el.hinge_i and not el.hinge_j:
            c1 = 3.0 * EI / (L ** 3)
            c2 = 3.0 * EI / (L ** 2)
            c3 = 3.0 * EI / L
            k[1, 1] = c1;  k[1, 4] = -c1; k[1, 5] = c2
            k[4, 1] = -c1; k[4, 4] = c1;  k[4, 5] = -c2
            k[5, 1] = c2;  k[5, 4] = -c2; k[5, 5] = c3
        elif not el.hinge_i and el.hinge_j:
            c1 = 3.0 * EI / (L ** 3)
            c2 = 3.0 * EI / (L ** 2)
            c3 = 3.0 * EI / L
            k[1, 1] = c1;  k[1, 2] = c2;  k[1, 4] = -c1
            k[2, 1] = c2;  k[2, 2] = c3;  k[2, 4] = -c2
            k[4, 1] = -c1; k[4, 2] = -c2; k[4, 4] = c1
        else:
            # 両端ピン (トラス要素相当)
            pass
        return k

    @staticmethod
    def _equiv_nodal_load_uniform(el: FrameElement2D, length: float, q_local_z: float) -> np.ndarray:
        """局所z'方向の等分布荷重 q_local_z (kN/m) に対する等価節点荷重ベクトル"""
        L = length
        q = q_local_z
        if not el.hinge_i and not el.hinge_j:
            return np.array([0.0, q * L / 2.0, q * L * L / 12.0, 0.0, q * L / 2.0, -q * L * L / 12.0])
        if el.hinge_i and not el.hinge_j:
            return np.array([0.0, 3.0 * q * L / 8.0, 0.0, 0.0, 5.0 * q * L / 8.0, -q * L * L / 8.0])
        if not el.hinge_i and el.hinge_j:
            return np.array([0.0, 5.0 * q * L / 8.0, q * L * L / 8.0, 0.0, 3.0 * q * L / 8.0, 0.0])
        return np.array([0.0, q * L / 2.0, 0.0, 0.0, q * L / 2.0, 0.0])

    def _transform_matrix(self, el: FrameElement2D) -> Tuple[np.ndarray, float]:
        ni = self.nodes[el.node_i]
        nj = self.nodes[el.node_j]
        dx = nj.x - ni.x
        dz = nj.z - ni.z
        L = math.hypot(dx, dz)
        c = dx / L
        s = dz / L
        T = np.array([
            [ c, s, 0,  0, 0, 0],
            [-s, c, 0,  0, 0, 0],
            [ 0, 0, 1,  0, 0, 0],
            [ 0, 0, 0,  c, s, 0],
            [ 0, 0, 0, -s, c, 0],
            [ 0, 0, 0,  0, 0, 1],
        ], dtype=float)
        return T, L

    def solve(
        self,
        name: str,
        elem_q_z: Dict[int, float],
        nodal_forces: Optional[Dict[int, Tuple[float, float, float]]] = None,
        stations_per_elem: int = 3,
    ) -> LoadCaseResult:
        """
        elem_q_z: element_id -> 局所z'方向等分布荷重 (kN/m, 下向き荷重は負)
        nodal_forces: node_id -> (Fx, Fz, M)
        """
        K = np.zeros((self.n_dof, self.n_dof), dtype=float)
        F = np.zeros(self.n_dof, dtype=float)

        if nodal_forces:
            for nid, (fx, fz, fm) in nodal_forces.items():
                F[3 * nid] += fx
                F[3 * nid + 1] += fz
                F[3 * nid + 2] += fm

        elem_cache = []
        for el in self.elements:
            T, L = self._transform_matrix(el)
            k_loc = self._local_stiffness(el, L)
            k_glob = T.T @ k_loc @ T
            q_z = elem_q_z.get(el.id, 0.0)
            feq_loc = self._equiv_nodal_load_uniform(el, L, q_z)
            feq_glob = T.T @ feq_loc

            dofs = [
                3 * el.node_i, 3 * el.node_i + 1, 3 * el.node_i + 2,
                3 * el.node_j, 3 * el.node_j + 1, 3 * el.node_j + 2,
            ]
            for a in range(6):
                F[dofs[a]] += feq_glob[a]
                for b in range(6):
                    K[dofs[a], dofs[b]] += k_glob[a, b]
            elem_cache.append((el, T, L, k_loc, feq_loc, q_z, dofs))

        fixed_dofs = []
        for n in self.nodes:
            if n.fix_x:
                fixed_dofs.append(3 * n.id)
            if n.fix_z:
                fixed_dofs.append(3 * n.id + 1)
            if n.fix_r:
                fixed_dofs.append(3 * n.id + 2)
        fixed_set = set(fixed_dofs)
        free_dofs = [d for d in range(self.n_dof) if d not in fixed_set]

        u = np.zeros(self.n_dof, dtype=float)
        if free_dofs:
            K_ff = K[np.ix_(free_dofs, free_dofs)]
            F_f = F[free_dofs]
            u[free_dofs] = np.linalg.solve(K_ff, F_f)

        R_all = K @ u - F
        reactions: Dict[int, Tuple[float, float, float]] = {}
        for n in self.nodes:
            if n.fix_x or n.fix_z or n.fix_r:
                reactions[n.id] = (
                    float(R_all[3 * n.id]),
                    float(R_all[3 * n.id + 1]),
                    float(R_all[3 * n.id + 2]),
                )

        # 主桁要素の断面力とたわみを抽出
        xs: List[float] = []
        ms: List[float] = []
        vs: List[float] = []
        ns: List[float] = []
        ds: List[float] = []

        for el, T, L, k_loc, feq_loc, q_z, dofs in elem_cache:
            if not el.is_girder:
                continue
            u_glob = u[dofs]
            u_loc = T @ u_glob
            f_end = k_loc @ u_loc - feq_loc
            N_i, V_i, M_i = f_end[0], f_end[1], f_end[2]

            ni = self.nodes[el.node_i]
            # エルミート補間による要素内たわみ (下向きを正とするので -u_z)
            uz_i, th_i = u_loc[1], u_loc[2]
            uz_j, th_j = u_loc[4], u_loc[5]

            s_vals = np.linspace(0.0, L, stations_per_elem)
            for s in s_vals:
                xi = s / L
                M_s = -M_i + V_i * s + 0.5 * q_z * (s ** 2)
                V_s = V_i + q_z * s
                N_s = -N_i  # 圧縮正

                h1 = 1.0 - 3.0 * xi ** 2 + 2.0 * xi ** 3
                h2 = L * (xi - 2.0 * xi ** 2 + xi ** 3)
                h3 = 3.0 * xi ** 2 - 2.0 * xi ** 3
                h4 = L * (-xi ** 2 + xi ** 3)
                uz_s = h1 * uz_i + h2 * th_i + h3 * uz_j + h4 * th_j
                if not el.hinge_i and not el.hinge_j and el.inertia_m4 > 0:
                    # 固定端等分布荷重による局所たわみ補正
                    uz_s += (q_z * (L ** 4) / (24.0 * el.e_kpa * el.inertia_m4)) * (xi ** 2) * ((1.0 - xi) ** 2)

                xs.append(ni.x + s)
                ms.append(M_s)
                vs.append(V_s)
                ns.append(N_s)
                ds.append(-uz_s * 1000.0)  # m -> mm, 下向き正

        return LoadCaseResult(
            name=name,
            x_m=np.array(xs, dtype=float),
            moment_knm=np.array(ms, dtype=float),
            shear_kn=np.array(vs, dtype=float),
            axial_kn=np.array(ns, dtype=float),
            deflection_mm=np.array(ds, dtype=float),
            reactions=reactions,
        )


def _girder_height_at(
    x_in_span: float,
    span_len: float,
    span_idx: int,
    n_spans: int,
    base_h: float,
    bridge_cfg: BridgeConfig,
) -> float:
    """変断面(ハンチ)を考慮したスパン内位置の桁高 h (mm)"""
    if not bridge_cfg.variable_depth or bridge_cfg.h_support is None:
        return base_h
    h_sup = bridge_cfg.h_support
    hr = max(0.0, min(0.5, bridge_cfg.haunch_ratio))
    if hr <= 0.0:
        return base_h

    haunch_len = hr * span_len
    has_left_int_support = span_idx > 0
    has_right_int_support = span_idx < n_spans - 1

    # 3径間等の中間支点側のみハンチを付ける（単径間の場合は両端）
    if n_spans == 1:
        has_left_int_support = True
        has_right_int_support = True

    if has_left_int_support and x_in_span < haunch_len:
        t = x_in_span / haunch_len
        return h_sup + (base_h - h_sup) * t
    if has_right_int_support and (span_len - x_in_span) < haunch_len:
        t = (span_len - x_in_span) / haunch_len
        return h_sup + (base_h - h_sup) * t
    return base_h


def build_bridge_model(
    cfg: DesignConfig,
    section: RCSection,
) -> Tuple[List[Node2D], List[FrameElement2D], List[float], np.ndarray]:
    """
    BridgeConfig に基づき 2D骨組モデル (節点・要素) を自動生成する。
    """
    bcfg = cfg.bridge
    spans = bcfg.spans
    n_spans = len(spans)
    ec_kpa = cfg.material.resolved_ec() * 1000.0  # N/mm^2 -> kN/m^2
    gamma_rc = cfg.material.gamma_rc

    nodes: List[Node2D] = []
    elements: List[FrameElement2D] = []
    support_positions: List[float] = [0.0]
    cum_x = 0.0
    for s in spans:
        cum_x += s
        support_positions.append(cum_x)

    # ゲルバーヒンジ位置の決定
    hinges_by_span: Dict[int, List[float]] = {i: [] for i in range(n_spans)}
    if bcfg.bridge_type == BridgeType.GERBER:
        if bcfg.gerber_hinges:
            for sp_idx, pos in bcfg.gerber_hinges:
                if 0 <= sp_idx < n_spans and 0.0 < pos < spans[sp_idx]:
                    hinges_by_span[sp_idx].append(pos)
        elif n_spans >= 3:
            # デフォルト: 中央径間の両端20%位置に2ヒンジ (3径間ゲルバーの標準)
            mid = n_spans // 2
            hinges_by_span[mid] = [0.2 * spans[mid], 0.8 * spans[mid]]
        elif n_spans == 2:
            hinges_by_span[1] = [0.2 * spans[1]]

    def add_node(x: float, z: float, fix_x: bool = False, fix_z: bool = False, fix_r: bool = False) -> int:
        nid = len(nodes)
        nodes.append(Node2D(nid, x, z, fix_x, fix_z, fix_r))
        return nid

    if bcfg.bridge_type == BridgeType.SIMPLE:
        # 各径間を独立した単純桁として生成 (案1, 案3)
        x_start = 0.0
        for sp_idx, L in enumerate(spans):
            n_el = max(4, bcfg.elements_per_span)
            xs = np.linspace(0.0, L, n_el + 1)
            span_nids = []
            for k, xl in enumerate(xs):
                fix_x = (k == 0)
                fix_z = (k == 0 or k == n_el)
                span_nids.append(add_node(x_start + float(xl), 0.0, fix_x=fix_x, fix_z=fix_z))
            for k in range(n_el):
                xm = 0.5 * (xs[k] + xs[k + 1])
                h_loc = _girder_height_at(float(xm), L, sp_idx, n_spans, section.h, bcfg)
                sec_loc = section.with_height(h_loc) if abs(h_loc - section.h) > 1e-6 else section
                elements.append(
                    FrameElement2D(
                        id=len(elements),
                        node_i=span_nids[k],
                        node_j=span_nids[k + 1],
                        e_kpa=ec_kpa,
                        area_m2=sec_loc.area_m2(),
                        inertia_m4=sec_loc.inertia_gross_m4(),
                        is_girder=True,
                        span_index=sp_idx,
                        section_h_mm=h_loc,
                        self_weight_kn_m=sec_loc.self_weight_kn_per_m(gamma_rc),
                    )
                )
            x_start += L
    else:
        # 連続桁 (CONTINUOUS) / ゲルバー桁 (GERBER) / ラーメン橋 (RAHMEN)
        x_start = 0.0
        prev_nid: Optional[int] = None
        int_support_nids: List[int] = []

        for sp_idx, L in enumerate(spans):
            n_el = max(4, bcfg.elements_per_span)
            base_pts = list(np.linspace(0.0, L, n_el + 1))
            # ヒンジ位置を必ず節点に含める
            hinge_pts = sorted(hinges_by_span.get(sp_idx, []))
            all_pts = sorted(set(round(float(p), 6) for p in base_pts + hinge_pts))

            span_nids: List[int] = []
            for k, xl in enumerate(all_pts):
                if k == 0 and prev_nid is not None:
                    span_nids.append(prev_nid)
                    continue
                is_left_end = (sp_idx == 0 and k == 0)
                is_right_end = (sp_idx == n_spans - 1 and k == len(all_pts) - 1)
                is_int_sup = (k == len(all_pts) - 1 and sp_idx < n_spans - 1)

                fix_x = is_left_end
                if bcfg.bridge_type == BridgeType.RAHMEN:
                    # ラーメン橋: 両端は支承(左ピン・右ローラー)、中間支点は橋脚剛結なので直接鉛直拘束しない
                    fix_z = is_left_end or is_right_end
                else:
                    fix_z = is_left_end or is_right_end or is_int_sup

                nid = add_node(x_start + xl, 0.0, fix_x=fix_x, fix_z=fix_z)
                span_nids.append(nid)
                if is_int_sup:
                    int_support_nids.append(nid)

            for k in range(len(all_pts) - 1):
                x0, x1 = all_pts[k], all_pts[k + 1]
                xm = 0.5 * (x0 + x1)
                h_loc = _girder_height_at(xm, L, sp_idx, n_spans, section.h, bcfg)
                sec_loc = section.with_height(h_loc) if abs(h_loc - section.h) > 1e-6 else section

                # ヒンジ位置と一致する節点の右側要素始端に内部ヒンジを付与
                is_hinge_start = any(abs(x0 - hp) < 1e-4 for hp in hinge_pts)
                elements.append(
                    FrameElement2D(
                        id=len(elements),
                        node_i=span_nids[k],
                        node_j=span_nids[k + 1],
                        e_kpa=ec_kpa,
                        area_m2=sec_loc.area_m2(),
                        inertia_m4=sec_loc.inertia_gross_m4(),
                        hinge_i=is_hinge_start,
                        hinge_j=False,
                        is_girder=True,
                        span_index=sp_idx,
                        section_h_mm=h_loc,
                        self_weight_kn_m=sec_loc.self_weight_kn_per_m(gamma_rc),
                    )
                )

            prev_nid = span_nids[-1]
            x_start += L

        # ラーメン橋の中間橋脚要素を追加
        if bcfg.bridge_type == BridgeType.RAHMEN:
            b_p = bcfg.pier_width * 1e-3
            d_p = bcfg.pier_depth * 1e-3
            area_p = b_p * d_p
            inertia_p = b_p * (d_p ** 3) / 12.0
            for sup_nid in int_support_nids:
                top_node = nodes[sup_nid]
                base_nid = add_node(
                    top_node.x,
                    -bcfg.pier_height,
                    fix_x=True,
                    fix_z=True,
                    fix_r=bcfg.pier_base_fixed,
                )
                elements.append(
                    FrameElement2D(
                        id=len(elements),
                        node_i=base_nid,
                        node_j=sup_nid,
                        e_kpa=ec_kpa,
                        area_m2=area_p,
                        inertia_m4=inertia_p,
                        is_girder=False,
                        span_index=-1,
                        section_h_mm=bcfg.pier_depth,
                        self_weight_kn_m=0.0,
                    )
                )

    # 主桁各ステーションの桁高配列を作成 (stations_per_elem=3 に合わせる)
    hs: List[float] = []
    for el in elements:
        if el.is_girder:
            hs.extend([el.section_h_mm] * 3)

    return nodes, elements, support_positions, np.array(hs, dtype=float)


def analyze_bridge(cfg: DesignConfig, section: RCSection) -> StructuralAnalysisResult:
    """
    橋梁モデルを構築し、死荷重・活荷重(および移動載荷/水平荷重)の構造解析を行い、
    ULS(限界状態3)およびSLS(限界状態1)の設計断面力・包絡線・たわみを算定する。
    """
    nodes, elements, support_positions, h_arr = build_bridge_model(cfg, section)
    solver = Frame2DSolver(nodes, elements)
    lcfg = cfg.loads
    factors = cfg.factors
    assert factors is not None

    girder_els = [el for el in elements if el.is_girder]
    total_vol = 0.0
    total_len = 0.0
    for el in girder_els:
        ni, nj = nodes[el.node_i], nodes[el.node_j]
        L = math.hypot(nj.x - ni.x, nj.z - ni.z)
        total_vol += el.area_m2 * L
        total_len += L
    avg_w_self = (total_vol * cfg.material.gamma_rc) / max(total_len, 1e-9)

    # 1. 自重ケース (DL1)
    q_self = {
        el.id: (-el.self_weight_kn_m if lcfg.include_self_weight else 0.0)
        for el in girder_els
    }
    res_d1 = solver.solve("DL1_SelfWeight", q_self)

    # 2. 付加死荷重ケース (DL2)
    q_d2 = {el.id: -lcfg.w_dead_extra for el in girder_els}
    res_d2 = solver.solve("DL2_ExtraDead", q_d2)

    # 3. 活荷重ケース群 (LL)
    imp = 1.0 + lcfg.impact_factor
    live_cases: List[LoadCaseResult] = []

    # 3a. 全径間一様載荷 (ベースケース)
    w_live_base = (lcfg.w_live_uniform + lcfg.p2_load) * imp
    q_live_full = {el.id: -w_live_base for el in girder_els}
    res_live_base = solver.solve("LL_FullUniform", q_live_full)
    live_cases.append(res_live_base)

    # 3b. 移動載荷 / 市松載荷 (use_moving_live_load=True の場合)
    if lcfg.use_moving_live_load:
        n_spans = len(cfg.bridge.spans)
        # 径間ごとの全組み合わせ (2^n - 1 パターン、径間数が多い場合は最大32パターン)
        if n_spans > 1 and n_spans <= 5:
            for bits in itertools.product([0, 1], repeat=n_spans):
                if sum(bits) == 0 or sum(bits) == n_spans:
                    continue
                q_pat = {
                    el.id: (-w_live_base if bits[el.span_index] == 1 else 0.0)
                    for el in girder_els
                }
                live_cases.append(solver.solve(f"LL_Pattern_{bits}", q_pat))

        # L荷重の主荷重 p1 (載荷長 p1_length) を橋長に沿って移動載荷
        if lcfg.p1_load > 0.0 and lcfg.p1_length > 0.0:
            step = max(2.0, total_len / 20.0)
            pos = 0.0
            while pos <= total_len - lcfg.p1_length + 1e-6:
                x_a = pos
                x_b = pos + lcfg.p1_length
                q_patch: Dict[int, float] = {}
                for el in girder_els:
                    xm = 0.5 * (nodes[el.node_i].x + nodes[el.node_j].x)
                    extra = lcfg.p1_load * imp if (x_a <= xm <= x_b) else 0.0
                    q_patch[el.id] = -(w_live_base + extra)
                live_cases.append(solver.solve(f"LL_P1_{pos:.1f}", q_patch))
                pos += step

    # 4. 水平荷重ケース (任意)
    res_h: Optional[LoadCaseResult] = None
    if abs(lcfg.horizontal_load_kn) > 1e-9:
        res_h = solver.solve("Horizontal", {}, nodal_forces={0: (lcfg.horizontal_load_kn, 0.0, 0.0)})

    # 包絡線の合成 (ULS & SLS)
    ga = factors.gamma_a
    m_dead_uls = ga * (factors.gamma_fd1 * res_d1.moment_knm + factors.gamma_fd2 * res_d2.moment_knm)
    v_dead_uls = ga * (factors.gamma_fd1 * res_d1.shear_kn + factors.gamma_fd2 * res_d2.shear_kn)

    m_dead_sls = factors.gamma_fd1_sls * res_d1.moment_knm + factors.gamma_fd2_sls * res_d2.moment_knm
    v_dead_sls = factors.gamma_fd1_sls * res_d1.shear_kn + factors.gamma_fd2_sls * res_d2.shear_kn
    d_dead_sls = factors.gamma_fd1_sls * res_d1.deflection_mm + factors.gamma_fd2_sls * res_d2.deflection_mm

    m_h = res_h.moment_knm if res_h is not None else np.zeros_like(m_dead_uls)
    v_h = res_h.shear_kn if res_h is not None else np.zeros_like(v_dead_uls)

    m_uls_stack = np.vstack([
        m_dead_uls + ga * factors.gamma_fl * lc.moment_knm + ga * m_h
        for lc in live_cases
    ])
    v_uls_stack = np.vstack([
        v_dead_uls + ga * factors.gamma_fl * lc.shear_kn + ga * v_h
        for lc in live_cases
    ])

    m_sls_stack = np.vstack([
        m_dead_sls + factors.gamma_fl_sls * lc.moment_knm
        for lc in live_cases
    ])
    v_sls_stack = np.vstack([
        v_dead_sls + factors.gamma_fl_sls * lc.shear_kn
        for lc in live_cases
    ])
    d_live_stack = np.vstack([lc.deflection_mm for lc in live_cases])
    d_sls_stack = np.vstack([d_dead_sls + factors.gamma_fl_sls * lc.deflection_mm for lc in live_cases])

    m_uls_max = np.max(m_uls_stack, axis=0)
    m_uls_min = np.min(m_uls_stack, axis=0)
    v_uls_max = np.max(v_uls_stack, axis=0)
    v_uls_min = np.min(v_uls_stack, axis=0)

    m_sls_max = np.max(m_sls_stack, axis=0)
    m_sls_min = np.min(m_sls_stack, axis=0)
    v_sls_max = np.max(v_sls_stack, axis=0)
    v_sls_min = np.min(v_sls_stack, axis=0)

    d_live_max = np.max(d_live_stack, axis=0)
    d_sls_max = np.max(d_sls_stack, axis=0)

    x_m = res_d1.x_m
    idx_pos = int(np.argmax(m_uls_max))
    idx_neg = int(np.argmin(m_uls_min))
    v_abs = np.maximum(np.abs(v_uls_max), np.abs(v_uls_min))
    idx_v = int(np.argmax(v_abs))

    return StructuralAnalysisResult(
        x_m=x_m,
        h_mm=h_arr,
        m_uls_max=m_uls_max,
        m_uls_min=m_uls_min,
        v_uls_max=v_uls_max,
        v_uls_min=v_uls_min,
        m_sls_max=m_sls_max,
        m_sls_min=m_sls_min,
        v_sls_max=v_sls_max,
        v_sls_min=v_sls_min,
        deflection_live_mm=d_live_max,
        deflection_sls_mm=d_sls_max,
        max_pos_moment_uls=float(max(0.0, m_uls_max[idx_pos])),
        max_pos_moment_x=float(x_m[idx_pos]),
        max_neg_moment_uls=float(min(0.0, m_uls_min[idx_neg])),
        max_neg_moment_x=float(x_m[idx_neg]),
        max_shear_uls=float(v_abs[idx_v]),
        max_shear_x=float(x_m[idx_v]),
        max_pos_moment_sls=float(max(0.0, float(np.max(m_sls_max)))),
        max_neg_moment_sls=float(min(0.0, float(np.min(m_sls_min)))),
        max_deflection_live_mm=float(np.max(d_live_max)),
        max_deflection_sls_mm=float(np.max(d_sls_max)),
        max_span_m=float(max(cfg.bridge.spans)),
        dead_self_result=res_d1,
        dead_extra_result=res_d2,
        live_base_result=res_live_base,
        total_concrete_volume_m3=total_vol,
        avg_self_weight_kn_m=avg_w_self,
        support_positions_m=support_positions,
    )
