"""
材料特性モジュール (コンクリート・鉄筋)
道路橋示方書 III コンクリート橋・コンクリート部材編 および コンクリート標準示方書 に対応。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple
import math


@dataclass(frozen=True)
class RebarSpec:
    """異形棒鋼の規格 (JIS G 3112)"""
    name: str
    nominal_dia: float      # 公称直径 (mm)
    area: float             # 公称断面積 (mm^2)
    perimeter: float        # 公称周長 (mm)
    unit_mass: float        # 単位質量 (kg/m)


# 異形棒鋼規格表 (JIS G 3112)
REBAR_TABLE: Dict[str, RebarSpec] = {
    "D6":  RebarSpec("D6",   6.35,   31.67,  20.0,  0.249),
    "D10": RebarSpec("D10",  9.53,   71.33,  30.0,  0.560),
    "D13": RebarSpec("D13", 12.70,  126.70,  40.0,  0.995),
    "D16": RebarSpec("D16", 15.90,  198.60,  50.0,  1.560),
    "D19": RebarSpec("D19", 19.10,  286.50,  60.0,  2.250),
    "D22": RebarSpec("D22", 22.20,  387.10,  70.0,  3.040),
    "D25": RebarSpec("D25", 25.40,  506.70,  80.0,  3.980),
    "D29": RebarSpec("D29", 28.60,  642.40,  90.0,  5.040),
    "D32": RebarSpec("D32", 31.80,  794.20, 100.0,  6.230),
    "D35": RebarSpec("D35", 34.90,  956.60, 110.0,  7.510),
    "D38": RebarSpec("D38", 38.10, 1140.00, 120.0,  8.950),
    "D41": RebarSpec("D41", 41.30, 1340.00, 130.0, 10.500),
    "D51": RebarSpec("D51", 50.80, 2027.00, 160.0, 15.900),
}

# 鉄筋の標準降伏点強度 (N/mm^2)
STEEL_GRADE_FYK: Dict[str, float] = {
    "SD295A": 295.0,
    "SD295B": 295.0,
    "SD345":  345.0,
    "SD390":  390.0,
    "SD490":  490.0,
}

# 道路橋示方書 III編 表-2.2.2 コンクリートのヤング係数 Ec (N/mm^2)
_JRA_EC_TABLE: Tuple[Tuple[float, float], ...] = (
    (18.0, 22000.0),
    (21.0, 23500.0),
    (24.0, 25000.0),
    (27.0, 26500.0),
    (30.0, 28000.0),
    (40.0, 31000.0),
    (50.0, 33000.0),
    (60.0, 35000.0),
)

# 道路橋示方書 III編 表-9.3.2 コンクリートが負担する平均せん断応力度 τc (N/mm^2)
_JRA_TAUC_TABLE: Tuple[Tuple[float, float], ...] = (
    (21.0, 0.33),
    (24.0, 0.35),
    (27.0, 0.36),
    (30.0, 0.38),
    (40.0, 0.42),
    (50.0, 0.45),
    (60.0, 0.48),
)

# 道路橋示方書 III編 許容曲げ圧縮応力度 σca (N/mm^2) (永続作用支配状況 / 旧常時)
# 概ね f'ck / 3
_JRA_SIGMA_CA_TABLE: Tuple[Tuple[float, float], ...] = (
    (21.0,  7.0),
    (24.0,  8.0),
    (27.0,  9.0),
    (30.0, 10.0),
    (40.0, 13.0),
    (50.0, 16.0),
    (60.0, 19.0),
)

# 道路橋示方書 III編 鉄筋の許容引張応力度 σsa (N/mm^2) (一般環境・床版以外)
_JRA_SIGMA_SA_TABLE: Dict[str, float] = {
    "SD295A": 160.0,
    "SD295B": 160.0,
    "SD345":  180.0,
    "SD390":  180.0,
    "SD490":  180.0,
}


def interp_table(table: Tuple[Tuple[float, float], ...], x: float) -> float:
    """単調増加テーブルの線形補間 (範囲外は端値でクランプ)"""
    if x <= table[0][0]:
        return table[0][1]
    if x >= table[-1][0]:
        return table[-1][1]
    for i in range(len(table) - 1):
        x0, y0 = table[i]
        x1, y1 = table[i + 1]
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            return y0 + t * (y1 - y0)
    return table[-1][1]


def get_rebar(name: str) -> RebarSpec:
    """呼び名(例: 'D32')から異形棒鋼規格を取得"""
    key = name.upper().strip()
    if key not in REBAR_TABLE:
        raise ValueError(f"未定義の鉄筋呼び名です: {name}. 利用可能: {list(REBAR_TABLE.keys())}")
    return REBAR_TABLE[key]


def concrete_ec_jra(fck: float) -> float:
    """道路橋示方書 III編 コンクリートのヤング係数 Ec (N/mm^2)"""
    return interp_table(_JRA_EC_TABLE, fck)


def concrete_tauc_jra(fck: float) -> float:
    """道路橋示方書 III編 コンクリート負担平均せん断応力度 τc (N/mm^2)"""
    return interp_table(_JRA_TAUC_TABLE, fck)


def concrete_sigma_ca_jra(fck: float) -> float:
    """道路橋示方書 III編 コンクリートの許容曲げ圧縮応力度 σca (N/mm^2)"""
    return interp_table(_JRA_SIGMA_CA_TABLE, fck)


def steel_sigma_sa_jra(grade: str, fyk: float) -> float:
    """道路橋示方書 III編 鉄筋の許容引張応力度 σsa (N/mm^2) (一般環境・床版以外)"""
    key = grade.upper().strip()
    if key in _JRA_SIGMA_SA_TABLE:
        return _JRA_SIGMA_SA_TABLE[key]
    return min(0.6 * fyk, 180.0)


def concrete_stress_uls(
    eps: float,
    fck: float,
    gamma_c: float = 1.0,
    code: str = "JRA",
    eps_0: float = 0.002,
    eps_cu: float | None = None,
) -> float:
    """
    終局限界状態(限界状態3)におけるコンクリートの応力-ひずみ関係 (圧縮を正, N/mm^2)

    - JRA (道路橋示方書 III編):
        σc_max = 0.85 * f'ck / gamma_c  (H29道示の抵抗計算では通常 gamma_c=1.0, 抵抗係数φbを耐力に乗じる)
        0 <= ε <= 0.002: σ = σc_max * (ε/0.002) * (2 - ε/0.002)
        0.002 < ε <= 0.0035: σ = σc_max
    - JSCE (コンクリート標準示方書):
        f'cd = f'ck / gamma_c (通常 gamma_c=1.3)
        k1 = min(1.0 - 0.003 * f'ck, 0.85)
        σc_max = k1 * f'cd
        ε'cu = min((155 - f'ck) / 30000, 0.0035)
    """
    if eps <= 0.0:
        return 0.0

    code_u = code.upper()
    if code_u == "JSCE":
        fcd = fck / gamma_c
        k1 = min(1.0 - 0.003 * fck, 0.85)
        sigma_max = k1 * fcd
        cu = eps_cu if eps_cu is not None else min((155.0 - fck) / 30000.0, 0.0035)
    else:
        # JRA
        sigma_max = 0.85 * (fck / gamma_c)
        cu = eps_cu if eps_cu is not None else 0.0035

    if eps > cu * 1.0001:
        # 終局ひずみを超過しても数値計算上はプラトー維持（呼び出し側でε_c <= ε_cuを制約）
        return sigma_max
    if eps <= eps_0:
        r = eps / eps_0
        return sigma_max * r * (2.0 - r)
    return sigma_max


def steel_stress_uls(
    eps: float,
    fyk: float,
    es: float = 200000.0,
    gamma_s: float = 1.0,
) -> float:
    """
    鉄筋の完全弾塑性応力-ひずみ関係 (圧縮正・引張負, N/mm^2)
    """
    fyd = fyk / gamma_s
    s = es * eps
    if s > fyd:
        return fyd
    if s < -fyd:
        return -fyd
    return s


def concrete_eps_cu(fck: float, code: str = "JRA") -> float:
    """コンクリートの終局圧縮ひずみ ε'cu"""
    if code.upper() == "JSCE":
        return min((155.0 - fck) / 30000.0, 0.0035)
    return 0.0035


def concrete_k1_beta(fck: float, code: str = "JRA") -> Tuple[float, float]:
    """等価応力ブロック係数 (k1, beta)"""
    if code.upper() == "JSCE":
        k1 = min(1.0 - 0.003 * fck, 0.85)
        ecu = concrete_eps_cu(fck, "JSCE")
        beta = 0.52 + 80.0 * ecu
        return k1, beta
    # JRA (放物線-直線曲線 0.002/0.0035 の等価矩形ブロック相当: k1=0.85, beta=0.80)
    return 0.85, 0.80


def concrete_tensile_strength(fck: float) -> float:
    """コンクリートの引張強度特性値 ftk (N/mm^2) : 0.23 * f'ck^(2/3)"""
    return 0.23 * (fck ** (2.0 / 3.0))


def concrete_bond_strength(fck: float, gamma_c: float = 1.3, code: str = "JRA") -> float:
    """設計付着強度 (N/mm^2)"""
    if code.upper() == "JSCE":
        fbok = min(0.28 * (fck ** (2.0 / 3.0)), 4.2)
        return min(fbok / gamma_c, 3.2)
    # JRA III編 許容付着応力度 τoa (異形鉄筋・一般部: 概ね 1.4~2.0 N/mm^2, 終局時は 0.28*f'ck^(2/3))
    fbok = min(0.28 * (fck ** (2.0 / 3.0)), 4.2)
    return min(fbok / max(gamma_c, 1.0), 3.2)
