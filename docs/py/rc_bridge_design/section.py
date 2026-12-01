"""
断面形状・配筋・構造細目モジュール
矩形(RECT)・T形(T)・I形(I)・箱形/中空(BOX)の任意断面に対応し、
断面二次モーメント・図心位置・有効高さ・水平/鉛直あき・かぶり等の構造細目を自動算定・照査する。
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import List, Tuple
import math

from .config import (
    DesignCode,
    EnvironmentClass,
    MaterialConfig,
    RebarArrangement,
    SectionConfig,
    SectionType,
)
from .materials import get_rebar


@dataclass(frozen=True)
class RebarLayerInfo:
    """1段分の軸方向鉄筋の幾何情報"""
    side: str               # "bottom" or "top"
    layer_index: int        # 0が最外縁側
    bar_name: str
    bar_dia: float          # 公称直径 (mm)
    count: int              # 本数
    area: float             # 合計断面積 (mm^2)
    y_from_top: float       # 上縁からの距離 (mm)
    available_width: float  # 配筋可能断面幅 (mm)
    clear_h_spacing: float  # 水平あき (mm)
    center_h_spacing: float # 中心間隔 (mm)
    zone: str = "flange"    # "flange" or "web"
    x_positions: Tuple[float, ...] = ()  # 断面中心基準の各鉄筋x座標 (mm)


@dataclass
class DetailingCheckItem:
    """構造細目の個別照査結果"""
    name: str
    actual: float
    limit: float
    unit: str
    operator: str           # ">=" or "<="
    ok: bool
    note: str = ""


class RCSection:
    """RC主桁断面オブジェクト"""

    def __init__(self, cfg: SectionConfig) -> None:
        self.cfg = cfg
        self.stirrup_spec = get_rebar(cfg.stirrup_bar)
        self._validate_geometry()

    def _validate_geometry(self) -> None:
        c = self.cfg
        if c.h <= 0 or c.b_top <= 0:
            raise ValueError("桁高 h および上縁幅 b_top は正の値である必要があります。")
        if c.section_type == SectionType.T:
            if c.t_top <= 0 or c.t_top >= c.h:
                raise ValueError("T形断面の上フランジ厚 t_top は 0 < t_top < h である必要があります。")
            if c.b_w <= 0:
                raise ValueError("T形断面のウェブ幅 b_w は正の値である必要があります。")
        elif c.section_type in (SectionType.I, SectionType.BOX):
            if c.t_top <= 0 or c.t_bot <= 0 or (c.t_top + c.t_bot) >= c.h:
                raise ValueError("I形/箱形断面の上下フランジ厚の和は桁高 h 未満である必要があります。")
            if c.section_type == SectionType.I and (c.b_w <= 0 or c.b_bot <= 0):
                raise ValueError("I形断面のウェブ幅 b_w・下フランジ幅 b_bot は正の値である必要があります。")
            if c.section_type == SectionType.BOX and (c.t_web <= 0 or c.n_webs < 1 or c.b_bot <= 0):
                raise ValueError("箱形断面のウェブ厚 t_web・ウェブ本数・下床版幅は正の値である必要があります。")

    @property
    def h(self) -> float:
        return self.cfg.h

    @property
    def b_web_total(self) -> float:
        """せん断計算等に用いるウェブ総幅 bw (mm)"""
        c = self.cfg
        if c.section_type == SectionType.RECT:
            return c.b_top
        if c.section_type == SectionType.BOX:
            return c.n_webs * c.t_web
        return c.b_w

    def concrete_strips(self) -> List[Tuple[float, float, float]]:
        """
        上縁 (y=0) から下縁 (y=h) までの水平矩形ストリップ [(y0, y1, width), ...] を返す。
        """
        c = self.cfg
        if c.section_type == SectionType.RECT:
            return [(0.0, c.h, c.b_top)]
        if c.section_type == SectionType.T:
            return [
                (0.0, c.t_top, c.b_top),
                (c.t_top, c.h, c.b_w),
            ]
        if c.section_type == SectionType.I:
            return [
                (0.0, c.t_top, c.b_top),
                (c.t_top, c.h - c.t_bot, c.b_w),
                (c.h - c.t_bot, c.h, c.b_bot),
            ]
        if c.section_type == SectionType.BOX:
            return [
                (0.0, c.t_top, c.b_top),
                (c.t_top, c.h - c.t_bot, c.n_webs * c.t_web),
                (c.h - c.t_bot, c.h, c.b_bot),
            ]
        raise ValueError(f"未対応の断面形状: {c.section_type}")

    def width_at(self, y_from_top: float) -> float:
        """上縁からの距離 y (mm) におけるコンクリート有効幅 (mm)"""
        for y0, y1, w in self.concrete_strips():
            if y0 - 1e-9 <= y_from_top <= y1 + 1e-9:
                return w
        return 0.0

    def area_mm2(self) -> float:
        """コンクリート全断面積 A (mm^2)"""
        return sum((y1 - y0) * w for y0, y1, w in self.concrete_strips())

    def area_m2(self) -> float:
        """コンクリート全断面積 A (m^2)"""
        return self.area_mm2() * 1e-6

    def centroid_y_from_top(self) -> float:
        """全断面図心の上縁からの距離 yG (mm)"""
        total_a = self.area_mm2()
        moment = sum((y1 - y0) * w * 0.5 * (y0 + y1) for y0, y1, w in self.concrete_strips())
        return moment / total_a

    def inertia_gross_mm4(self) -> float:
        """コンクリート全断面二次モーメント Ig (mm^4)"""
        yg = self.centroid_y_from_top()
        ig = 0.0
        for y0, y1, w in self.concrete_strips():
            dh = y1 - y0
            ym = 0.5 * (y0 + y1)
            ig += w * (dh ** 3) / 12.0 + (w * dh) * ((ym - yg) ** 2)
        return ig

    def inertia_gross_m4(self) -> float:
        """コンクリート全断面二次モーメント Ig (m^4)"""
        return self.inertia_gross_mm4() * 1e-12

    def self_weight_kn_per_m(self, gamma_rc: float = 24.5) -> float:
        """単位長さあたり自重 w_self (kN/m)"""
        return self.area_m2() * gamma_rc

    def with_height(self, new_h: float) -> "RCSection":
        """変断面(ハンチ)用に桁高 h のみを変更した新しい RCSection を生成"""
        new_cfg = replace(self.cfg, h=new_h)
        return RCSection(new_cfg)

    def _build_rebar_layers(self, arr: RebarArrangement, side: str) -> List[RebarLayerInfo]:
        """上下いずれかの鉄筋配置から各段の配置ゾーン・座標・あきを計算"""
        if not arr.layers or sum(arr.layers) == 0:
            return []
        spec = get_rebar(arr.bar_name)
        d_bar = spec.nominal_dia
        d_st = self.stirrup_spec.nominal_dia
        v_clear = (
            arr.vertical_clear_spacing
            if arr.vertical_clear_spacing is not None
            else max(20.0, d_bar)
        )

        c = self.cfg
        result: List[RebarLayerInfo] = []
        for idx, cnt in enumerate(arr.layers):
            if cnt <= 0:
                continue
            dist_from_edge = (
                arr.cover
                + d_st
                + 0.5 * d_bar
                + idx * (d_bar + v_clear)
            )
            y_top = dist_from_edge if side == "top" else (c.h - dist_from_edge)
            y_upper = y_top - 0.5 * d_bar
            y_lower = y_top + 0.5 * d_bar

            # 配置ゾーン判定 (flange / web) と配筋可能幅
            if c.section_type == SectionType.RECT:
                zone = "flange"
                avail_w = c.b_top
            elif c.section_type == SectionType.T:
                if side == "bottom":
                    zone = "web"
                    avail_w = c.b_w
                elif y_lower <= c.t_top + 1e-9:
                    zone = "flange"
                    avail_w = c.b_top
                else:
                    zone = "web"
                    avail_w = c.b_w
            elif c.section_type == SectionType.I:
                if side == "top":
                    if y_lower <= c.t_top + 1e-9:
                        zone = "flange"
                        avail_w = c.b_top
                    else:
                        zone = "web"
                        avail_w = c.b_w
                else:
                    if y_upper >= (c.h - c.t_bot) - 1e-9:
                        zone = "flange"
                        avail_w = c.b_bot
                    else:
                        zone = "web"
                        avail_w = c.b_w
            else:
                # SectionType.BOX
                if side == "top":
                    if y_lower <= c.t_top + 1e-9:
                        zone = "flange"
                        avail_w = c.b_top
                    else:
                        zone = "web"
                        avail_w = c.t_web
                else:
                    if y_upper >= (c.h - c.t_bot) - 1e-9:
                        zone = "flange"
                        avail_w = c.b_bot
                    else:
                        zone = "web"
                        avail_w = c.t_web

            if c.section_type == SectionType.BOX and zone == "web":
                n_w = c.n_webs
                if n_w == 1:
                    web_centers = [0.0]
                else:
                    left_c = -0.5 * c.b_bot + 0.5 * c.t_web
                    right_c = 0.5 * c.b_bot - 0.5 * c.t_web
                    web_centers = [
                        left_c + k * (right_c - left_c) / (n_w - 1)
                        for k in range(n_w)
                    ]

                base = cnt // n_w
                rem = cnt % n_w
                n_max = math.ceil(cnt / n_w)
                inner_w = c.t_web - 2.0 * (arr.cover + d_st)
                if n_max > 1:
                    clear_h = (inner_w - n_max * d_bar) / (n_max - 1)
                    center_h = clear_h + d_bar
                else:
                    clear_h = inner_w - d_bar
                    center_h = inner_w

                xs_list: List[float] = []
                for k, wc in enumerate(web_centers):
                    nk = base + (1 if k < rem else 0)
                    if nk <= 0:
                        continue
                    if nk == 1:
                        xs_list.append(wc)
                    else:
                        ch_k = (inner_w - nk * d_bar) / (nk - 1) + d_bar
                        span_k = (nk - 1) * ch_k
                        for i in range(nk):
                            xs_list.append(wc - 0.5 * span_k + i * ch_k)
                x_positions = tuple(xs_list)
            else:
                inner_w = avail_w - 2.0 * (arr.cover + d_st)
                if cnt > 1:
                    clear_h = (inner_w - cnt * d_bar) / (cnt - 1)
                    center_h = clear_h + d_bar
                    span_w = (cnt - 1) * center_h
                    x_positions = tuple(-0.5 * span_w + i * center_h for i in range(cnt))
                else:
                    clear_h = inner_w - d_bar
                    center_h = inner_w
                    x_positions = (0.0,)

            result.append(
                RebarLayerInfo(
                    side=side,
                    layer_index=idx,
                    bar_name=spec.name,
                    bar_dia=d_bar,
                    count=cnt,
                    area=cnt * spec.area,
                    y_from_top=y_top,
                    available_width=avail_w,
                    clear_h_spacing=clear_h,
                    center_h_spacing=center_h,
                    zone=zone,
                    x_positions=x_positions,
                )
            )
        return result

    def bottom_layers(self) -> List[RebarLayerInfo]:
        return self._build_rebar_layers(self.cfg.bottom_rebar, "bottom")

    def top_layers(self) -> List[RebarLayerInfo]:
        return self._build_rebar_layers(self.cfg.top_rebar, "top")

    def all_rebar_layers(self) -> List[RebarLayerInfo]:
        return self.top_layers() + self.bottom_layers()

    def total_bottom_steel_area(self) -> float:
        return sum(l.area for l in self.bottom_layers())

    def total_top_steel_area(self) -> float:
        return sum(l.area for l in self.top_layers())

    def effective_depth_positive(self) -> float:
        """正曲げ時の有効高さ d (上縁から下側引張鉄筋図心までの距離, mm)"""
        layers = self.bottom_layers()
        if not layers:
            return self.cfg.h - 60.0
        total_a = sum(l.area for l in layers)
        return sum(l.area * l.y_from_top for l in layers) / total_a

    def effective_depth_negative(self) -> float:
        """負曲げ時の有効高さ d (下縁から上側引張鉄筋図心までの距離, mm)"""
        layers = self.top_layers()
        if not layers:
            return self.cfg.h - 60.0
        total_a = sum(l.area for l in layers)
        y_from_top = sum(l.area * l.y_from_top for l in layers) / total_a
        return self.cfg.h - y_from_top

    def check_detailing(
        self,
        material: MaterialConfig,
        code: DesignCode = DesignCode.JRA,
        env: EnvironmentClass = EnvironmentClass.NORMAL,
    ) -> List[DetailingCheckItem]:
        """
        軸方向鉄筋および断面寸法の構造細目(かぶり・水平あき・鉛直あき・最小部材厚)を照査する。
        """
        items: List[DetailingCheckItem] = []
        g_max = material.g_max
        fck = material.fck

        # 1. 最小かぶり c_min (スターラップ外縁まで)
        if code == DesignCode.JSCE:
            c0 = 30.0 if env == EnvironmentClass.NORMAL else (40.0 if env == EnvironmentClass.CORROSIVE else 50.0)
            if fck <= 18.0:
                alpha_c = 1.2
            elif fck <= 34.0:
                alpha_c = 1.0
            else:
                alpha_c = 0.8
            c_min_env = alpha_c * c0
        else:
            # 道路橋示方書 III編 表-11.2.1 はり部材の最小かぶり目安 (一般35mm, 厳しい環境50mm等)
            c_min_env = 35.0 if env == EnvironmentClass.NORMAL else (45.0 if env == EnvironmentClass.CORROSIVE else 55.0)

        for side_label, arr, layers in [
            ("下側鉄筋", self.cfg.bottom_rebar, self.bottom_layers()),
            ("上側鉄筋", self.cfg.top_rebar, self.top_layers()),
        ]:
            if not layers:
                continue
            d_bar = layers[0].bar_dia
            c_req = max(c_min_env, d_bar)
            items.append(
                DetailingCheckItem(
                    name=f"{side_label} かぶり",
                    actual=arr.cover,
                    limit=c_req,
                    unit="mm",
                    operator=">=",
                    ok=arr.cover >= c_req - 1e-9,
                    note=f"環境規定 {c_min_env:.1f}mm および鉄筋径 {d_bar:.1f}mm 以上",
                )
            )

            # 水平あき
            if code == DesignCode.JRA:
                h_req = max(25.0, (4.0 / 3.0) * g_max, d_bar)
            else:
                h_req = max(20.0, (4.0 / 3.0) * g_max, d_bar)

            min_h_clear = min(l.clear_h_spacing for l in layers)
            items.append(
                DetailingCheckItem(
                    name=f"{side_label} 水平あき",
                    actual=min_h_clear,
                    limit=h_req,
                    unit="mm",
                    operator=">=",
                    ok=min_h_clear >= h_req - 1e-9,
                    note=f"max(規定値, 4/3*Gmax={4.0/3.0*g_max:.1f}, φ={d_bar:.1f})",
                )
            )

            # 鉛直あき (2段以上の場合)
            if len(layers) >= 2:
                v_actual = (
                    arr.vertical_clear_spacing
                    if arr.vertical_clear_spacing is not None
                    else max(20.0, d_bar)
                )
                v_req = max(20.0, d_bar)
                items.append(
                    DetailingCheckItem(
                        name=f"{side_label} 鉛直あき",
                        actual=v_actual,
                        limit=v_req,
                        unit="mm",
                        operator=">=",
                        ok=v_actual >= v_req - 1e-9,
                        note=f"20mm および φ={d_bar:.1f}mm 以上",
                    )
                )

            # フランジ内面側のかぶり (RECT と T形下側鉄筋は対象外)
            c_sec = self.cfg
            flange_layers = [l for l in layers if l.zone == "flange"]
            if flange_layers:
                if side_label == "上側鉄筋" and c_sec.section_type in (SectionType.T, SectionType.I, SectionType.BOX):
                    max_edge = max(l.y_from_top + 0.5 * l.bar_dia for l in flange_layers)
                    inner_clear = c_sec.t_top - max_edge
                    items.append(
                        DetailingCheckItem(
                            name="上側鉄筋 フランジ内面かぶり",
                            actual=inner_clear,
                            limit=c_req,
                            unit="mm",
                            operator=">=",
                            ok=inner_clear >= c_req - 1e-9,
                            note=f"上フランジ内面(t_top={c_sec.t_top:.0f}mm)までの純距離",
                        )
                    )
                elif side_label == "下側鉄筋" and c_sec.section_type in (SectionType.I, SectionType.BOX):
                    min_edge = min(l.y_from_top - 0.5 * l.bar_dia for l in flange_layers)
                    inner_clear = min_edge - (c_sec.h - c_sec.t_bot)
                    items.append(
                        DetailingCheckItem(
                            name="下側鉄筋 フランジ内面かぶり",
                            actual=inner_clear,
                            limit=c_req,
                            unit="mm",
                            operator=">=",
                            ok=inner_clear >= c_req - 1e-9,
                            note=f"下フランジ内面(t_bot={c_sec.t_bot:.0f}mm)までの純距離",
                        )
                    )

        # 2. 断面最小寸法・T桁有効幅制限
        min_dim_g = 5.0 * g_max
        c = self.cfg
        if c.section_type == SectionType.T:
            items.append(
                DetailingCheckItem(
                    name="上フランジ幅 b <= 4bw",
                    actual=c.b_top,
                    limit=4.0 * self.b_web_total,
                    unit="mm",
                    operator="<=",
                    ok=c.b_top <= 4.0 * self.b_web_total + 1e-9,
                    note="T形断面の突縁有効幅制限 (参考資料 p.11)",
                )
            )
        if c.section_type in (SectionType.T, SectionType.I, SectionType.BOX):
            t_req = max(80.0, min_dim_g)
            items.append(
                DetailingCheckItem(
                    name="上フランジ厚 t_top",
                    actual=c.t_top,
                    limit=t_req,
                    unit="mm",
                    operator=">=",
                    ok=c.t_top >= t_req - 1e-9,
                    note=f"80mm および 5*Gmax={min_dim_g:.0f}mm 以上",
                )
            )
            web_t = c.t_web if c.section_type == SectionType.BOX else c.b_w
            w_req = max(100.0, min_dim_g)
            items.append(
                DetailingCheckItem(
                    name="ウェブ厚 (単ウェブ)",
                    actual=web_t,
                    limit=w_req,
                    unit="mm",
                    operator=">=",
                    ok=web_t >= w_req - 1e-9,
                    note=f"100mm および 5*Gmax={min_dim_g:.0f}mm 以上",
                )
            )
        if c.section_type in (SectionType.I, SectionType.BOX):
            t_req = max(80.0, min_dim_g)
            items.append(
                DetailingCheckItem(
                    name="下フランジ厚 t_bot",
                    actual=c.t_bot,
                    limit=t_req,
                    unit="mm",
                    operator=">=",
                    ok=c.t_bot >= t_req - 1e-9,
                    note=f"80mm および 5*Gmax={min_dim_g:.0f}mm 以上",
                )
            )

        return items
