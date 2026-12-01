"""
設計変数・設定データクラスモジュール
課題文で固定されている条件（橋長100m、圧縮縁幅1000mm、上載荷重52kN/m、単位体積重量24.5kN/m^3等）も含め、
すべてのパラメータを外部から自由に変更できるように定義する。
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Dict, List, Optional, Tuple
import json

from .materials import (
    STEEL_GRADE_FYK,
    concrete_ec_jra,
    concrete_sigma_ca_jra,
    steel_sigma_sa_jra,
)


class DesignCode(str, Enum):
    """準拠設計基準"""
    JRA = "JRA"    # 道路橋示方書 III コンクリート橋・コンクリート部材編 (H29部分係数法ベース)
    JSCE = "JSCE"  # コンクリート標準示方書 (課題文参考資料準拠)


class BridgeType(str, Enum):
    """橋梁構造形式"""
    SIMPLE = "SIMPLE"          # 単径間または多径間単純桁 (案1, 案3)
    CONTINUOUS = "CONTINUOUS"  # 多径間連続桁 (案2)
    GERBER = "GERBER"          # 多径間ゲルバー桁 (案4)
    RAHMEN = "RAHMEN"          # 多径間ラーメン橋 (案5)


class SectionType(str, Enum):
    """主桁断面形状"""
    RECT = "RECT"  # 矩形断面
    T = "T"        # T形断面
    I = "I"        # I形断面
    BOX = "BOX"    # 箱形(中空)断面


class EnvironmentClass(str, Enum):
    """環境区分 (かぶり・許容ひび割れ幅用)"""
    NORMAL = "NORMAL"        # 一般環境 (wa = 0.005c)
    CORROSIVE = "CORROSIVE"  # 腐食性環境 (wa = 0.004c)
    SEVERE = "SEVERE"        # 特に厳しい腐食性環境 (wa = 0.0035c)


class CheckScope(str, Enum):
    """照査範囲の設定"""
    ALL = "ALL"                    # 全項目照査: 終局曲げ + 構造細目 + せん断 + 使用限界状態
    BENDING_ONLY = "BENDING_ONLY"  # 曲げ主体: 終局曲げ + 軸方向鉄筋の構造細目のみで合否判定 (せん断・SLSは参考表示)


@dataclass
class MaterialConfig:
    """材料特性の設定"""
    fck: float = 24.0                       # コンクリート設計基準強度 f'ck (N/mm^2)
    steel_grade: str = "SD345"              # 鉄筋鋼種 (SD295A, SD345, SD390等)
    fyk: Optional[float] = None             # 鉄筋降伏強度 (N/mm^2), Noneならsteel_gradeから自動設定
    stirrup_grade: str = "SD345"            # スターラップ鋼種
    fwyk: Optional[float] = None            # スターラップ降伏強度 (N/mm^2)
    es: float = 200000.0                    # 鉄筋ヤング係数 Es (N/mm^2)
    ec: Optional[float] = None              # コンクリートヤング係数 Ec (N/mm^2), Noneなら自動算出
    modular_ratio_n: Optional[float] = None # 弾性計算用ヤング係数比 n=Es/Ec (Noneなら自動: JRAは15.0, JSCEはEs/Ec)
    gamma_rc: float = 24.5                  # 鉄筋コンクリートの単位体積重量 (kN/m^3) ※道示では24.5 or 25.0
    g_max: float = 20.0                     # 粗骨材の最大寸法 Gmax (mm)
    eps_csd: float = 150e-6                 # 乾燥収縮・クリープひずみ ε'csd (ひび割れ幅算定用)
    sigma_ca: Optional[float] = None        # 許容曲げ圧縮応力度 (N/mm^2), Noneなら自動
    sigma_sa: Optional[float] = None        # 許容鉄筋引張応力度 (N/mm^2), Noneなら自動

    def resolved_fyk(self) -> float:
        if self.fyk is not None:
            return self.fyk
        return STEEL_GRADE_FYK.get(self.steel_grade.upper(), 345.0)

    def resolved_fwyk(self) -> float:
        if self.fwyk is not None:
            return self.fwyk
        return STEEL_GRADE_FYK.get(self.stirrup_grade.upper(), self.resolved_fyk())

    def resolved_ec(self) -> float:
        if self.ec is not None:
            return self.ec
        return concrete_ec_jra(self.fck)

    def resolved_n(self, code: DesignCode = DesignCode.JRA) -> float:
        if self.modular_ratio_n is not None:
            return self.modular_ratio_n
        if code == DesignCode.JRA:
            return 15.0  # 道路橋示方書 III編 RC部材の慣用ヤング係数比 n=15
        return self.es / self.resolved_ec()

    def resolved_sigma_ca(self) -> float:
        if self.sigma_ca is not None:
            return self.sigma_ca
        return concrete_sigma_ca_jra(self.fck)

    def resolved_sigma_sa(self) -> float:
        if self.sigma_sa is not None:
            return self.sigma_sa
        return steel_sigma_sa_jra(self.steel_grade, self.resolved_fyk())


@dataclass
class SafetyFactors:
    """
    部分係数・安全係数の設定 (すべて変更可能)
    JRA(道路橋示方書 H29部分係数法) と JSCE(コンクリート標準示方書) の双方に対応。
    """
    # 材料係数
    gamma_c: float = 1.0          # コンクリート材料係数 (JRA抵抗算定: 1.0, JSCE: 1.3)
    gamma_s: float = 1.0          # 鉄筋材料係数 (JRA: 1.0, JSCE: 1.0 or 1.05)

    # 部材係数 / 抵抗係数
    gamma_b_bending: float = 1.0  # 曲げ部材係数 (JSCE: 1.1~1.15, JRAではphi_bを使用)
    gamma_b_shear: float = 1.0    # せん断部材係数 (JSCE: 1.3 or 1.15, JRAではphi_sを使用)
    phi_b: float = 0.90           # JRA 曲げ抵抗係数 φb (道路橋示方書 H29 III編 永続/変動作用支配状況: 例 0.90)
    phi_s: float = 0.85           # JRA せん断抵抗係数 φs (道路橋示方書 H29 III編: 例 0.85)

    # 荷重係数 (終局限界状態 / 限界状態3)
    gamma_fd1: float = 1.10       # 死荷重(自重)係数 (JRA変動支配: 1.05~1.10, JSCE: 1.0)
    gamma_fd2: float = 1.10       # 死荷重(舗装・付属物等)係数
    gamma_fl: float = 1.30        # 活荷重・上載荷重係数 (JRA変動支配: 1.30~1.70, JSCE: 1.2)

    # 荷重係数 (使用限界状態 / 限界状態1)
    gamma_fd1_sls: float = 1.0
    gamma_fd2_sls: float = 1.0
    gamma_fl_sls: float = 1.0     # JSCEひび割れ検討では0.5を乗じる場合あり

    # 構造解析係数・構造物係数
    gamma_a: float = 1.0          # 構造解析係数 γa (JRA: 1.0, JSCE: 1.0~1.1)
    gamma_i: float = 1.0          # 構造物係数/調査・重要度係数 γi (JRA: 1.0, JSCE: 1.0~1.2)

    @classmethod
    def for_code(cls, code: DesignCode) -> "SafetyFactors":
        """設計基準に応じた標準的な安全係数プリセットを返す"""
        if code == DesignCode.JSCE:
            return cls(
                gamma_c=1.3,
                gamma_s=1.0,
                gamma_b_bending=1.15,
                gamma_b_shear=1.30,
                phi_b=1.0,
                phi_s=1.0,
                gamma_fd1=1.0,
                gamma_fd2=1.0,
                gamma_fl=1.2,
                gamma_fd1_sls=1.0,
                gamma_fd2_sls=1.0,
                gamma_fl_sls=0.5,  # 参考資料 p.31: wd = γfd*wdk + 0.5*γfe*wlr
                gamma_a=1.0,
                gamma_i=1.1,
            )
        # JRA (道路橋示方書 H29 III編 変動作用支配状況・限界状態3の標準例)
        return cls(
            gamma_c=1.0,
            gamma_s=1.0,
            gamma_b_bending=1.0,
            gamma_b_shear=1.0,
            phi_b=0.90,
            phi_s=0.85,
            gamma_fd1=1.10,
            gamma_fd2=1.10,
            gamma_fl=1.30,
            gamma_fd1_sls=1.0,
            gamma_fd2_sls=1.0,
            gamma_fl_sls=1.0,
            gamma_a=1.0,
            gamma_i=1.0,
        )


@dataclass
class RebarArrangement:
    """
    引張側または圧縮側の軸方向鉄筋配置
    layers: 各段の本数リスト (外縁側から内側へ, 例: [5, 5] は1段目5本・2段目5本の計10本)
    """
    bar_name: str = "D32"
    layers: List[int] = field(default_factory=lambda: [5, 5])
    cover: float = 40.0                 # スターラップ外縁までのかぶり (mm)
    vertical_clear_spacing: Optional[float] = None  # 鉛直あき (mm), Noneなら鉄筋径と規定値の最大値を自動設定


@dataclass
class SectionConfig:
    """
    主桁断面形状・配筋の設定 (単位: mm)
    RECT / T / I / BOX すべてに対応し、圧縮縁幅を含め全寸法が変更可能。
    """
    section_type: SectionType = SectionType.T
    h: float = 2000.0                   # 桁高 h (mm)
    b_top: float = 1000.0               # 上フランジ幅 b (矩形の場合は断面幅) (mm)
    t_top: float = 250.0                # 上フランジ厚 t_top (T, I, BOXで使用) (mm)
    b_w: float = 450.0                  # ウェブ総幅 bw (BOXの場合は n_webs * t_web が優先、または自動整合) (mm)
    b_bot: float = 1000.0               # 下フランジ幅 (I, BOXで使用) (mm)
    t_bot: float = 250.0                # 下フランジ厚 (I, BOXで使用) (mm)
    n_webs: int = 2                     # 箱形断面(BOX)のウェブ本数 (通常2)
    t_web: float = 225.0                # 箱形断面(BOX)の1枚あたりウェブ厚 (mm)

    # 鉄筋配置
    bottom_rebar: RebarArrangement = field(
        default_factory=lambda: RebarArrangement(bar_name="D32", layers=[5, 5], cover=40.0)
    )
    top_rebar: RebarArrangement = field(
        default_factory=lambda: RebarArrangement(bar_name="D32", layers=[5, 5], cover=40.0)
    )
    stirrup_bar: str = "D13"            # スターラップ径
    stirrup_legs: int = 2               # スターラップ本数(組数, 例: 2本組=2, BOX2ウェブなら4)
    stirrup_spacing: float = 200.0      # スターラップ間隔 (mm)
    stirrup_angle_deg: float = 90.0     # スターラップ角度 (度, 通常90度)


@dataclass
class LoadConfig:
    """荷重条件の設定"""
    include_self_weight: bool = True    # 桁自重を断面面積から自動算定して載荷するか
    w_dead_extra: float = 0.0           # 舗装・高欄・床版等の付加死荷重 (kN/m)
    w_live_uniform: float = 52.0        # 一様分布上載荷重/活荷重 (kN/m) ※課題文デフォルト52kN/m
    # 道路橋示方書 L荷重(等分布p1+p2)を模擬した移動載荷を行う場合のオプション
    use_moving_live_load: bool = False  # Trueの場合、径間ごとの載荷パターン(市松載荷等)+部分載荷で包絡線を算定
    p1_load: float = 0.0                # L荷重の主荷重 p1 (kN/m)
    p1_length: float = 10.0             # p1の載荷長 D (m) (B活荷重曲げ: 10m)
    p2_load: float = 0.0                # L荷重の従荷重 p2 (kN/m)
    impact_factor: float = 0.0          # 衝撃係数 i (活荷重に (1 + i) を乗じる)
    horizontal_load_kn: float = 0.0     # ラーメン橋等の水平荷重 (kN, 桁左端に作用)


@dataclass
class BridgeConfig:
    """橋梁構造系・スパン割・変断面の設定"""
    bridge_type: BridgeType = BridgeType.CONTINUOUS
    spans: List[float] = field(default_factory=lambda: [30.0, 40.0, 30.0])  # 各径間の支間長 (m)
    # ゲルバー桁(GERBER)の場合のヒンジ位置: (径間インデックス0始まり, その径間左端からの距離[m]) のリスト
    gerber_hinges: List[Tuple[int, float]] = field(default_factory=list)
    # ラーメン橋(RAHMEN)の場合の橋脚設定
    pier_height: float = 10.0           # 中間橋脚高さ (m)
    pier_width: float = 1000.0          # 橋脚断面幅 (mm)
    pier_depth: float = 1200.0          # 橋脚橋軸方向厚さ (mm)
    pier_base_fixed: bool = True        # 橋脚下端を固定(True)かピン(False)か
    # 変断面(ハンチ)設定: Trueの場合、中間支点上の桁高を h_support に線形変化させる
    variable_depth: bool = False
    h_support: Optional[float] = None   # 中間支点上の桁高 (mm)
    haunch_ratio: float = 0.25          # 支間に対するハンチ区間の割合 (例: 0.25 -> 両端25%でテーパー)
    elements_per_span: int = 20         # 1径間あたりのFEM要素分割数
    deflection_limit_ratio: float = 600.0  # たわみ制限 L / deflection_limit_ratio (道示目安: L/600等)


@dataclass
class DesignConfig:
    """設計計算全体の統合設定"""
    project_name: str = "RC桁橋 設計計算"
    code: DesignCode = DesignCode.JRA
    environment: EnvironmentClass = EnvironmentClass.NORMAL
    check_scope: CheckScope = CheckScope.ALL
    material: MaterialConfig = field(default_factory=MaterialConfig)
    factors: Optional[SafetyFactors] = None
    section: SectionConfig = field(default_factory=SectionConfig)
    loads: LoadConfig = field(default_factory=LoadConfig)
    bridge: BridgeConfig = field(default_factory=BridgeConfig)
    fiber_divisions: int = 100          # ファイバー法のコンクリート分割数

    def __post_init__(self) -> None:
        if self.factors is None:
            self.factors = SafetyFactors.for_code(self.code)

    def to_json(self, path: str) -> None:
        """設定をJSONファイルに保存"""
        data = asdict(self)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
