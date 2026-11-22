"""
【存档说明】颜色构成规范 v1.4.0 起，本模块不再用于判定主导行（classify 不被调用），
只提供 CIECAM16 换算、感知色相刻度与物体色理论极限（max_M）。原文件名 Orfate_CIECAM16_regions_v3.py。

五行选区模型 v3
================
输入  CIE XYZ（0-100，D65）
输出  五行属性 + CIECAM16 感知坐标

色彩空间 : CIECAM16，Hellwig & Fairchild (2022) 修正
白点     : D65        适应亮度 L_A = 60      背景 Y_b = 20      环境 : Average
覆盖范围 : 物体色极限内的全部颜色，无色域限制

判定顺序（互斥且完备，任一颜色有且只有一个归属）
  1. 彩量低于包络上界        → 明度高于分界归「金」，低于归「水」
  2. 其余按色相归属，四条分界随明度、彩量变化

依赖 : colour-science
"""
from __future__ import annotations
import json
import os
import numpy as np
import colour
from colour.appearance import CAM_Specification_Hellwig2022 as _Spec

__all__ = ["WuxingModel", "ELEMENTS", "REFERENCE_POINT_SCHEMA"]

ELEMENTS = ("金", "水", "土", "木", "火")

REFERENCE_POINT_SCHEMA = """
标准色点写在参数文件的 reference_points 字段里，结构如下：

  "reference_points": {
    "金": [{"J": 88.0, "M": 4.0, "H": 120.0, "label": "可选名称"}],
    "水": [...], "土": [...], "木": [...], "火": [...]
  }

规则：
  · 坐标一律用感知坐标 J / M / H，不用 XYZ。它们与选区规则同一坐标系，
    改观察条件时标准点不动，动的是材料——这正是期望行为。
  · 每个属性是一个数组，可以放多个点。将来若改成"标准轴"或"核心区"，
    格式不必变，只是点数变多。
  · 可选字段 XYZ 由 WuxingModel.fill_reference_XYZ() 自动填写，仅供预览工具
    画三维标记用，不是数据来源，任何时候都可以从 J/M/H 重新生成。
"""
_PARAM_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "params", "cam16_regions_v3.json")


class WuxingModel:
    def __init__(self, params: dict | str | None = None):
        if params is None:
            params = _PARAM_FILE
        if isinstance(params, str):
            with open(params, encoding="utf-8") as f:
                params = json.load(f)
        self.raw = params
        vc = params["viewing_conditions"]
        self.XYZ_w = np.asarray(vc["XYZ_w"], float)
        self.L_A = float(vc["L_A"])
        self.Y_b = float(vc["Y_b"])
        self.surround = colour.VIEWING_CONDITIONS_CIECAM02[vc["surround"]]

        e = params["envelope"]
        self.Jn, self.Mfloor = float(e["Jn"]), float(e["Mfloor"])
        self.Mg, self.pw = float(e["Mg"]), float(e["pw"])
        self.Mw, self.pb = float(e["Mw"]), float(e["pb"])

        h = params["hue_boundaries"]
        self.keys = ["H_fe", "H_ew", "H_wv", "H_vf"]
        self.base = {k: float(h["base"][k]) for k in self.keys}
        self.layers = np.asarray(h["chroma_layers"], float)
        self.smooth = bool(h.get("smooth", True))
        self.pts = {k: [np.asarray([[p["J"], p["dH"]] for p in layer], float)
                        for layer in h["points"][k]] for k in self.keys}
        self._M_over_C = self._calc_M_over_C()
        self._build_h_table()

    def _calc_M_over_C(self):
        """彩量 / 彩度 的比值（= F_L**0.25），逆运算必须用彩度。"""
        sp = colour.XYZ_to_Hellwig2022(np.array([[30.0, 25.0, 12.0]]),
                                       self.XYZ_w, self.L_A, self.Y_b, self.surround)
        return float(np.atleast_1d(np.asarray(sp.M))[0]
                     / np.atleast_1d(np.asarray(sp.C))[0])

    # ---------- 色相角 h <-> 感知色相刻度 H ----------
    def _build_h_table(self):
        hs = np.linspace(0.0, 360.0, 3601)
        XYZ = colour.Hellwig2022_to_XYZ(
            _Spec(J=np.full_like(hs, 50.0), C=np.full_like(hs, 25.0), h=hs),
            self.XYZ_w, self.L_A, self.Y_b, self.surround)
        sp = colour.XYZ_to_Hellwig2022(XYZ, self.XYZ_w, self.L_A, self.Y_b, self.surround)
        self._h_grid, self._H_grid = hs, np.unwrap(np.asarray(sp.H), period=400.0)

    def h_to_H(self, h):
        return np.interp(np.asarray(h, float) % 360.0, self._h_grid, self._H_grid) % 400.0

    # ---------- 边界曲面 ----------
    @staticmethod
    def _off_at_J(pts: np.ndarray, J, smooth: bool):
        J = np.atleast_1d(np.asarray(J, float))
        Jp, dH = pts[:, 0], pts[:, 1]
        out = np.full(J.shape, np.nan)
        out[J <= Jp[0]] = dH[0]
        out[J >= Jp[-1]] = dH[-1]
        for i in range(1, len(Jp)):
            m = (J > Jp[i - 1]) & (J <= Jp[i])
            if not m.any():
                continue
            t = (J[m] - Jp[i - 1]) / max(Jp[i] - Jp[i - 1], 1e-6)
            if smooth:
                t = t * t * (3 - 2 * t)
            out[m] = dH[i - 1] * (1 - t) + dH[i] * t
        assert not np.isnan(out).any(), "明度插值有未覆盖区间"
        return out

    def _layer_off(self, key, J, M):
        L, P = self.layers, self.pts[key]
        J, M = np.atleast_1d(J).astype(float), np.atleast_1d(M).astype(float)
        out = np.full(J.shape, np.nan)
        lo = M <= L[0]
        out[lo] = self._off_at_J(P[0], J[lo], self.smooth)
        hi = M >= L[-1]
        out[hi] = self._off_at_J(P[-1], J[hi], self.smooth)
        for i in range(1, len(L)):
            m = (M > L[i - 1]) & (M <= L[i])
            if not m.any():
                continue
            t = (M[m] - L[i - 1]) / (L[i] - L[i - 1])
            out[m] = (self._off_at_J(P[i - 1], J[m], self.smooth) * (1 - t)
                      + self._off_at_J(P[i], J[m], self.smooth) * t)
        assert not np.isnan(out).any(), "彩量插值有未覆盖区间"
        return out

    def boundaries(self, J, M):
        """返回四条分界在 (明度, 彩量) 处的感知色相位置，已保证严格递增。"""
        b = np.stack([self.base[k] + self._layer_off(k, J, M) for k in self.keys])
        for i in range(1, 4):
            b[i] = np.maximum(b[i], b[i - 1] + 0.5)
        return b

    def envelope(self, J):
        """无明显色彩倾向的彩量上界。"""
        J = np.atleast_1d(np.asarray(J, float))
        up = np.maximum((J - self.Jn) / (100.0 - self.Jn), 0.0) ** self.pw * self.Mg
        dn = np.maximum((self.Jn - J) / self.Jn, 0.0) ** self.pb * self.Mw
        return np.maximum(self.Mfloor, np.where(J >= self.Jn, up, dn))

    # ---------- 主接口 ----------
    # ---------- 物体色极限（惰性构建） ----------
    def _limit_table(self):
        if getattr(self, "_LIM", None) is not None:
            return
        cmfs = colour.MSDS_CMFS["CIE 1931 2 Degree Standard Observer"].copy().align(
            colour.SpectralShape(360, 780, 2))
        ill = colour.SDS_ILLUMINANTS["D65"].copy().align(cmfs.shape)
        n = len(cmfs.wavelengths)
        k = 100.0 / np.sum(cmfs.values[:, 1] * ill.values)
        E = cmfs.values * ill.values[:, None] * k
        cum = np.vstack([np.zeros(3), np.cumsum(E, axis=0)])
        I, W = np.meshgrid(np.arange(n), np.arange(1, n), indexing="ij")
        I, W = I.ravel(), W.ravel(); Jx = I + W
        s = np.where((Jx <= n)[:, None], cum[np.minimum(Jx, n)] - cum[I],
                     (cum[n] - cum[I]) + (cum[np.maximum(Jx - n, 0)] - cum[0]))
        X = np.vstack([s, cum[n] - s])
        X = X[(X[:, 1] > 0.02) & (X[:, 1] < 99.98)]
        sp = colour.XYZ_to_Hellwig2022(X, self.XYZ_w, self.L_A, self.Y_b, self.surround)
        oJ = np.asarray(sp.J_HK); oM = np.asarray(sp.M); oH = self.h_to_H(np.asarray(sp.h))
        self._HB = np.linspace(0, 400, 81); self._JB = np.linspace(0, 108, 55)
        L = np.zeros((len(self._HB), len(self._JB)))
        hi = np.clip(np.round(np.interp(oH, self._HB, np.arange(len(self._HB)))).astype(int),
                     0, len(self._HB) - 1)
        ji = np.clip(np.round(np.interp(oJ, self._JB, np.arange(len(self._JB)))).astype(int),
                     0, len(self._JB) - 1)
        np.maximum.at(L, (hi, ji), oM)
        L[0] = np.maximum(L[0], L[-1]); L[-1] = L[0]
        for _ in range(3):
            nb = np.maximum(np.roll(L, 1, 0), np.roll(L, -1, 0))
            nb = np.maximum(nb, np.maximum(np.roll(L, 1, 1), np.roll(L, -1, 1)))
            L = np.where(L <= 0, nb * 0.97, L)
        self._LIM = L

    def max_M(self, H, J):
        """给定感知色相与明度，表面色在物理上能达到的最大彩量。"""
        self._limit_table()
        L, HB, JB = self._LIM, self._HB, self._JB
        fh = np.interp(np.asarray(H, float) % 400, HB, np.arange(len(HB)))
        fj = np.interp(np.clip(np.asarray(J, float), 0, 108), JB, np.arange(len(JB)))
        a0 = np.floor(fh).astype(int); a1 = np.minimum(a0 + 1, len(HB) - 1); ta = fh - a0
        b0 = np.floor(fj).astype(int); b1 = np.minimum(b0 + 1, len(JB) - 1); tb = fj - b0
        return (L[a0, b0] * (1 - ta) * (1 - tb) + L[a1, b0] * ta * (1 - tb) +
                L[a0, b1] * (1 - ta) * tb + L[a1, b1] * ta * tb)

    # ---------- 主接口 ----------
    def from_XYZ(self, XYZ, check_gamut=True):
        """XYZ(0-100) -> dict(element, index, J, M, H, in_gamut)

        XYZ 必须是有限数；含 NaN 或 inf 会直接报错，因为那只可能来自
        测色环节出问题，静默给出归属比报错危险得多。
        in_gamut 为 False 表示该颜色超出表面色在此光源下的物理极限，
        通常意味着测量或校正有误。
        """
        XYZ = np.atleast_2d(np.asarray(XYZ, float))
        if XYZ.ndim != 2 or XYZ.shape[-1] != 3:
            raise ValueError(f"XYZ 形状应为 (n, 3)，收到 {XYZ.shape}")
        bad = ~np.isfinite(XYZ).all(axis=1)
        if bad.any():
            raise ValueError(f"第 {np.flatnonzero(bad)[:5].tolist()} 等 {int(bad.sum())} 行"
                             f"含非有限值（NaN / inf），请检查测色与色卡校正环节")
        sp = colour.XYZ_to_Hellwig2022(XYZ, self.XYZ_w, self.L_A, self.Y_b, self.surround)
        J = np.atleast_1d(np.asarray(sp.J_HK, float))
        M = np.atleast_1d(np.asarray(sp.M, float))
        H = self.h_to_H(np.atleast_1d(np.asarray(sp.h, float)))
        if not (np.isfinite(J).all() and np.isfinite(M).all() and np.isfinite(H).all()):
            raise ValueError("色貌换算结果含非有限值，输入的 XYZ 很可能不是合法的颜色")
        idx = self.classify(J, M, H)
        out = {"element": np.array(ELEMENTS, dtype=object)[idx],
               "index": idx, "J": J, "M": M, "H": H}
        if check_gamut:
            out["in_gamut"] = (M <= self.max_M(H, J) + 1e-6) & (J >= -1e-6) & (J <= 108.0)
        return out

    def classify(self, J, M, H):
        """(明度, 彩量, 感知色相) -> 0金 1水 2土 3木 4火"""
        J = np.atleast_1d(np.asarray(J, float))
        M = np.atleast_1d(np.asarray(M, float))
        H = np.atleast_1d(np.asarray(H, float)) % 400.0
        out = np.full(J.shape, 4, dtype=np.int8)

        neutral = M <= self.envelope(J)
        out[neutral] = np.where(J[neutral] >= self.Jn, 0, 1)

        rest = ~neutral
        if rest.any():
            a, b, c, d = self.boundaries(J[rest], M[rest])
            h = H[rest]
            r = np.full(h.shape, 4, dtype=np.int8)
            r[(h >= a) & (h < b)] = 2
            r[(h >= b) & (h < c)] = 3
            r[(h >= c) & (h < d)] = 1
            out[rest] = r
        return out


    # ---------- 标准色点 ----------
    def to_XYZ(self, J, M, H):
        """感知坐标 -> XYZ(0-100)，与 from_XYZ 互为逆运算。"""
        J = np.atleast_1d(np.asarray(J, float))
        M = np.atleast_1d(np.asarray(M, float))
        H = np.atleast_1d(np.asarray(H, float))
        Hu = np.asarray(H, float) % 400.0
        lo, hi = self._H_grid[0], self._H_grid[-1]
        while np.any(Hu < lo):
            Hu = np.where(Hu < lo, Hu + 400.0, Hu)
        Hu = np.where(Hu > hi, Hu - 400.0, Hu)
        h = np.interp(Hu, self._H_grid, self._h_grid) % 360.0
        return colour.Hellwig2022_to_XYZ(
            _Spec(J_HK=J, C=M / self._M_over_C, h=h),
            self.XYZ_w, self.L_A, self.Y_b, self.surround)

    def fill_reference_XYZ(self, params: dict | None = None) -> dict:
        """为 reference_points 中的每个点补上 XYZ 字段（供预览工具画标记）。"""
        params = params if params is not None else self.raw
        refs = params.get("reference_points")
        if not refs:
            return params
        for el, arr in refs.items():
            for pt in arr:
                xyz = self.to_XYZ(pt["J"], pt["M"], pt["H"])
                pt["XYZ"] = [round(float(v), 4) for v in np.atleast_2d(xyz)[0]]
        return params

    def check_reference_points(self, params: dict | None = None) -> list[str]:
        """检查每个标准色点是否落在它自己的选区内，返回问题列表。"""
        params = params if params is not None else self.raw
        refs = params.get("reference_points") or {}
        msgs = []
        for el, arr in refs.items():
            if el not in ELEMENTS:
                msgs.append(f"未知属性名：{el}")
                continue
            for pt in arr:
                got = ELEMENTS[int(self.classify(pt["J"], pt["M"], pt["H"])[0])]
                if got != el:
                    msgs.append(f"{el} 的标准点 {pt.get('label','')} "
                                f"(明度{pt['J']} 彩量{pt['M']} 色相{pt['H']}) 实际落在「{got}」区内")
        return msgs


if __name__ == "__main__":
    m = WuxingModel()
    print("五行选区模型 v3 已载入")
    print("四条分界在彩量 28 上随明度的位置")
    for J in [0, 20, 40, 60, 80, 100]:
        a, b, c, d = m.boundaries(np.array([float(J)]), np.array([28.0]))
        print(f"  明度{J:>4}  火/土 {a[0]:6.1f}  土/木 {b[0]:6.1f}"
              f"  木/水 {c[0]:6.1f}  水/火 {d[0]:6.1f}")
