"""颜色构成（颜色构成规范 v1.4.0）

输入：一个色号的若干测量样本（XYZ，0–100，D65）＋ 判定人填写的 1–3 层基本色
输出：颜色构成（五行，合计 100，全精度）及审计信息
"""
from __future__ import annotations
import json, math, os, warnings
import numpy as np
import colour
from .cam16_regions_v3 import WuxingModel

warnings.filterwarnings("ignore")
ELEMENTS = ("木", "火", "土", "金", "水")
BASIC_COLORS = ("红", "黄", "绿", "蓝", "白", "黑")
COLOR_TO_ELEMENT = {"红": "火", "黄": "土", "绿": "木", "蓝": "水", "白": "金", "黑": "水"}
_ANCHORS = [(0, "红"), (100, "黄"), (200, "绿"), (300, "蓝"), (400, "红")]
_PDIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "params")


class ColorModel:
    def __init__(self, kfit=None, params=None):
        self.cam = WuxingModel()                       # 只用其换算与理论极限
        self.kf = kfit or json.load(open(os.path.join(_PDIR, "kfit_v1.json"), encoding="utf-8"))
        self.p = params or json.load(open(os.path.join(_PDIR, "color_params_v1.json"), encoding="utf-8"))
        self.J_W, self.J_K = self.p["J_W"], self.p["J_K"]
        self._JG = np.linspace(0.5, 100, 400)
        self._vcache = {}

    # ---------- 步骤 1：色貌换算 ----------
    def appearance(self, XYZ):
        c = self.cam
        X = np.asarray(XYZ, float)
        if not np.isfinite(X).all():
            raise ValueError("XYZ 含非有限值，请检查测色与色卡校正环节")
        sp = colour.XYZ_to_Hellwig2022(X, c.XYZ_w, c.L_A, c.Y_b, c.surround)
        J = float(np.asarray(sp.J_HK)); M = float(np.asarray(sp.M)); s = float(np.asarray(sp.s))
        H = float(c.h_to_H(float(np.asarray(sp.h))))
        return J, M, H, s

    # ---------- 步骤 2：修正系数 ----------
    def k(self, H, J):
        F, P = self.kf["F_色相阶数"], self.kf["P_明度阶数"]
        x = 2 * np.pi * np.asarray(H, float) / 400
        z = (np.clip(J, self.kf["J_min"], self.kf["J_max"]) - 50) / 50
        cols = []
        for f in range(F + 1):
            for h in ([np.ones_like(x)] if f == 0 else [np.cos(f * x), np.sin(f * x)]):
                for p in range(P + 1):
                    cols.append(h * z ** p)
        return np.clip(np.stack(cols, -1) @ np.asarray(self.kf["coef"]), self.kf["k_min"], 1.0)

    # ---------- 步骤 3：纯色顶点 ----------
    def vertex(self, H):
        key = round(float(H) % 400, 3)
        if key not in self._vcache:
            Hs = np.full_like(self._JG, key)
            Mre = self.k(Hs, self._JG) * self.cam.max_M(Hs, self._JG)
            i = int(np.argmax(Mre))
            self._vcache[key] = (float(self._JG[i]), float(Mre[i]))
        return self._vcache[key]

    # ---------- 步骤 4–6：成分分析 ----------
    def components(self, XYZ):
        J, M, H, s = self.appearance(XYZ)
        s = min(max(s, 0.0), self.p["饱和度上限"]) if np.isfinite(s) else self.p["饱和度上限"]   # 保护规则
        Jc, Mc = self.vertex(H)
        c = min(M / Mc, 1.0)
        w = (J - Jc * c - self.J_K * (1 - c)) / (self.J_W - self.J_K)
        w = min(max(w, 0.0), 1 - c)
        b = 1 - c - w
        for (Ha, ca), (Hb, cb) in zip(_ANCHORS, _ANCHORS[1:]):
            if Ha <= H <= Hb:
                t = (H - Ha) / (Hb - Ha); break
        six = {k: 0.0 for k in BASIC_COLORS}
        six[ca] += c * (1 - t); six[cb] += c * t; six["白"] += w; six["黑"] += b
        hue_frac = {ca: 1 - t}; hue_frac[cb] = hue_frac.get(cb, 0) + t
        return dict(J=J, M=M, H=H, s=s, c=c, w=w, b=b, six=six, hue_frac=hue_frac)

    # ---------- 步骤 8：感知强度与 r ----------
    def strength(self, info, color):
        if color == "白":
            return max(0.0, 100 - math.hypot(self.J_W - info["J"], info["M"]))
        if color == "黑":
            return max(0.0, 100 - math.hypot(info["J"] - self.J_K, info["M"]))
        return info["s"] * info["hue_frac"].get(color, 0.0)

    def r_of(self, x):
        R, h = self.p["r上限"], self.p["半程强度"]
        return 1 + (R - 1) * x / (x + h)

    def ucs(self, XYZ):
        """CAM16-UCS 坐标（与本规范同一观察条件），用于色差大提醒"""
        c = self.cam
        sp = colour.XYZ_to_CAM16(np.asarray(XYZ, float), c.XYZ_w, c.L_A, c.Y_b, c.surround)
        return np.asarray(colour.JMh_CAM16_to_CAM16UCS(np.array([float(sp.J), float(sp.M), float(sp.h)])), float)

    # ---------- 全流程 ----------
    def composition(self, samples_XYZ, layers):
        if not 1 <= len(layers) <= 3 or any(c not in BASIC_COLORS for c in layers) or len(set(layers)) != len(layers):
            raise ValueError("层次须为 1–3 个不重复的基本色（红黄绿蓝白黑）")
        infos = [self.components(X) for X in samples_XYZ]
        six = {k: float(np.mean([i["six"][k] for i in infos])) * 100 for k in BASIC_COLORS}   # 多样本在成分层取平均
        flags, rs, prev = [], [], None
        for col in layers:
            x = float(np.mean([self.strength(i, col) for i in infos]))
            r = self.r_of(x)
            if prev is not None and r >= prev:                       # 逐层递减
                r = max(1.0, prev * (1 - 1e-9)) if prev > 1.0 else 1.0
                flags.append(f"逐层递减压低：{col}")
            rs.append({"层": col, "强度": x, "r": r}); prev = r
        amp = {d["层"]: d["r"] for d in rs}
        v = {e: 0.0 for e in ELEMENTS}
        for k_, val in six.items():                                  # 步骤 9：只放大被填写的成分
            v[COLOR_TO_ELEMENT[k_]] += val * amp.get(k_, 1.0)
        order = []
        for col in layers:
            e = COLOR_TO_ELEMENT[col]
            if e not in order: order.append(e)
        m = self.p["兜底领先量"] / 100 * 1.000001

        def lift(a, others):                                         # 步骤 10：在加权值上抬到刚好领先
            vo = max(v[e] for e in others)
            if v[a] > vo and (v[a] - vo) / sum(v.values()) * 100 >= self.p["兜底领先量"]:
                return False
            rest = sum(v.values()) - v[a]
            v[a] = (vo + m * rest) / (1 - m); return True
        for _ in range(50):
            ch = False
            if lift(order[0], [e for e in ELEMENTS if e != order[0]]):
                ch = True; flags.append(f"兜底：{order[0]}")
            for a, b in zip(order, order[1:]):
                if lift(a, [b]): ch = True; flags.append(f"兜底：{a}")
            if not ch: break
        T = sum(v.values())
        comp = {e: v[e] / T * 100 for e in ELEMENTS}
        if len(samples_XYZ) >= 2:                                    # 色差大提醒
            u = [self.ucs(X) for X in samples_XYZ]
            mu = np.mean(u, axis=0)
            if any(np.linalg.norm(x - mu) > self.p["色差大提醒"] for x in u):
                flags.append("色差大：请确认是否为同一种材料")
        raw = {e: 0.0 for e in ELEMENTS}
        for k_, val in six.items(): raw[COLOR_TO_ELEMENT[k_]] += val
        return dict(composition=comp, raw=raw, six=six, layers=rs, filled=order, flags=flags,
                    samples=[{k: i[k] for k in ("J", "M", "H", "s", "c", "w", "b")} for i in infos])
