"""
一貫設計計算ランナーモジュール
設計設定(DesignConfig)を受け取り、
1. 断面・構造細目照査
2. 2D骨組FEM構造解析 (ULS/SLS断面力・たわみ)
3. 終局曲げ照査 (正曲げ・負曲げ、ファイバー法＋等価応力ブロック法)
4. せん断照査 (斜め圧縮破壊・コンクリート＋スターラップ耐力・構造細目)
5. 使用限界状態照査 (弾性応力度・曲げひび割れ幅・活荷重たわみ)
6. 付着・定着諸元の算定
を一括実行し、DesignResult として返す。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .anchorage import AnchorageResult, calc_anchorage
from .bending import (
    BendingCheckResult,
    calc_ultimate_moment_fiber,
    calc_ultimate_moment_stress_block,
)
from .config import CheckScope, DesignConfig
from .section import DetailingCheckItem, RCSection
from .serviceability import (
    DeflectionCheckResult,
    ElasticStressResult,
    calc_elastic_stress_and_crack,
    check_deflection,
)
from .shear import ShearCheckResult, check_shear
from .structural_analysis import StructuralAnalysisResult, analyze_bridge


@dataclass
class DesignResult:
    """一貫設計計算の全結果"""
    config: DesignConfig
    section_midspan: RCSection
    section_support: RCSection
    detailing_checks: List[DetailingCheckItem]
    analysis: StructuralAnalysisResult

    # 終局曲げ照査 (ファイバー法を主とし、等価応力ブロック法も検算用に保持)
    bending_pos_fiber: BendingCheckResult
    bending_pos_block: BendingCheckResult
    bending_neg_fiber: Optional[BendingCheckResult]
    bending_neg_block: Optional[BendingCheckResult]

    # せん断照査
    shear_check: ShearCheckResult

    # 使用限界状態照査 (限界状態1)
    sls_pos: ElasticStressResult
    sls_neg: Optional[ElasticStressResult]
    deflection_check: DeflectionCheckResult

    # 付着・定着
    anchorage: AnchorageResult

    # 総合判定
    check_scope: CheckScope
    ok_bending_uls: bool
    ok_detailing: bool
    ok_shear: bool
    ok_sls: bool
    ok_all: bool


def run_design(cfg: DesignConfig) -> DesignResult:
    """設計計算を一括実行する"""
    sec_mid = RCSection(cfg.section)
    if cfg.bridge.variable_depth and cfg.bridge.h_support is not None:
        sec_sup = sec_mid.with_height(cfg.bridge.h_support)
    else:
        sec_sup = sec_mid

    # 1. 構造細目照査
    detailing = sec_mid.check_detailing(cfg.material, cfg.code, cfg.environment)

    # 2. 構造解析 (2D FEM)
    analysis = analyze_bridge(cfg, sec_mid)

    # 3. 終局曲げ照査
    b_pos_fiber = calc_ultimate_moment_fiber(cfg, sec_mid, analysis.max_pos_moment_uls, positive=True)
    b_pos_block = calc_ultimate_moment_stress_block(cfg, sec_mid, analysis.max_pos_moment_uls, positive=True)

    has_neg_moment = abs(analysis.max_neg_moment_uls) > 1e-3
    if has_neg_moment:
        b_neg_fiber = calc_ultimate_moment_fiber(cfg, sec_sup, analysis.max_neg_moment_uls, positive=False)
        b_neg_block = calc_ultimate_moment_stress_block(cfg, sec_sup, analysis.max_neg_moment_uls, positive=False)
    else:
        b_neg_fiber = None
        b_neg_block = None

    # 4. せん断照査 (最大せん断力位置: 支点付近なので sec_sup を使用)
    # 負曲げが生じる連続桁等では上側鉄筋が引張側になるため、安全側または支点側配筋で判定
    shear_pos_zone = not has_neg_moment
    shear_res = check_shear(cfg, sec_sup, analysis.max_shear_uls, positive_moment_zone=shear_pos_zone)

    # 5. 使用限界状態 (限界状態1)
    sls_pos = calc_elastic_stress_and_crack(cfg, sec_mid, analysis.max_pos_moment_sls, positive=True)
    if abs(analysis.max_neg_moment_sls) > 1e-3:
        sls_neg = calc_elastic_stress_and_crack(cfg, sec_sup, analysis.max_neg_moment_sls, positive=False)
    else:
        sls_neg = None

    defl_res = check_deflection(
        cfg,
        analysis.max_span_m,
        analysis.max_deflection_live_mm,
        analysis.max_deflection_sls_mm,
    )

    # 6. 付着・定着
    anch = calc_anchorage(cfg, sec_mid)

    ok_bend = (
        (b_pos_fiber.ok and b_pos_fiber.pt_ok)
        and ((b_neg_fiber.ok and b_neg_fiber.pt_ok) if b_neg_fiber is not None else True)
    )
    ok_det = all(item.ok for item in detailing)
    ok_sls = sls_pos.ok and (sls_neg.ok if sls_neg is not None else True) and defl_res.ok
    if cfg.check_scope == CheckScope.BENDING_ONLY:
        ok_all = ok_bend and ok_det
    else:
        ok_all = ok_bend and ok_det and shear_res.ok and ok_sls

    return DesignResult(
        config=cfg,
        section_midspan=sec_mid,
        section_support=sec_sup,
        detailing_checks=detailing,
        analysis=analysis,
        bending_pos_fiber=b_pos_fiber,
        bending_pos_block=b_pos_block,
        bending_neg_fiber=b_neg_fiber,
        bending_neg_block=b_neg_block,
        shear_check=shear_res,
        sls_pos=sls_pos,
        sls_neg=sls_neg,
        deflection_check=defl_res,
        anchorage=anch,
        check_scope=cfg.check_scope,
        ok_bending_uls=ok_bend,
        ok_detailing=ok_det,
        ok_shear=shear_res.ok,
        ok_sls=ok_sls,
        ok_all=ok_all,
    )
