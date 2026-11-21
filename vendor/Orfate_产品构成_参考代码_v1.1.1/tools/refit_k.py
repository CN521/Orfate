"""重现冻结参数（颜色构成规范 v1.4.0 步骤 2、4、8）
输出：修正系数拟合、k_min、白黑顶点明度、半程强度、饱和度上限。仅用于复核；正常使用直接读 params/。
运行：python tools/refit_k.py
"""
import os, sys, json, warnings
warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np, colour
from colour.volume.pointer_gamut import DATA_POINTER_GAMUT_VOLUME as PD, CCS_ILLUMINANT_POINTER_GAMUT as CC
from orfate_composition.cam16_regions_v3 import WuxingModel
from orfate_composition.color import ColorModel

m = WuxingModel()
d = np.asarray(PD, float)
XYZ_C = colour.Lab_to_XYZ(colour.LCHab_to_Lab(d), CC)
XYZ_D = colour.chromatic_adaptation(XYZ_C, colour.xy_to_XYZ(CC), m.XYZ_w / 100, method="Von Kries", transform="CAT02") * 100
o = m.from_XYZ(XYZ_D, check_gamut=False)
J, M, H = o["J"], o["M"], o["H"]
r = M / m.max_M(H, J); hid = (d[:, 2] / 10).astype(int)
Jlo, Jhi = float(J.min()), float(J.max())

def basis(H, J, F, P):
    x = 2 * np.pi * np.asarray(H) / 400; z = (np.clip(J, Jlo, Jhi) - 50) / 50; cols = []
    for f in range(F + 1):
        for h in ([np.ones_like(x)] if f == 0 else [np.cos(f * x), np.sin(f * x)]):
            for p in range(P + 1): cols.append(h * z ** p)
    return np.stack(cols, -1)

best = None
for F in range(1, 8):
    for P in range(1, 5):
        err = 0
        for g in np.unique(hid):
            tr = hid != g
            c, *_ = np.linalg.lstsq(basis(H[tr], J[tr], F, P), r[tr], rcond=None)
            err += np.sum((basis(H[~tr], J[~tr], F, P) @ c - r[~tr]) ** 2)
        e = np.sqrt(err / len(r))
        if best is None or e < best[0]: best = (e, F, P)
_, F, P = best
coef, *_ = np.linalg.lstsq(basis(H, J, F, P), r, rcond=None)
Hg, Jg = np.meshgrid(np.linspace(0, 400, 401), np.linspace(Jlo, Jhi, 200))
kmin = float((basis(Hg.ravel(), Jg.ravel(), F, P) @ coef).min())
kf = {"F_色相阶数": F, "P_明度阶数": P, "J_min": Jlo, "J_max": Jhi, "k_min": kmin, "coef": coef.tolist()}
print(f"交叉验证误差 {best[0]:.4f}，色相 {F} 阶、明度 {P} 阶，k_min {kmin:.4f}")
cm = ColorModel(kfit=kf)
JW = float(m.from_XYZ(m.XYZ_w * 0.90)["J"][0]); JK = float(m.from_XYZ(m.XYZ_w * 0.05)["J"][0])
ss = []
for h in np.arange(0, 400, 2.0):
    Jc, Mc = cm.vertex(h); ss.append(cm.appearance(m.to_XYZ(Jc, Mc, h)[0])[3])
print(f"J_W {JW:.4f}  J_K {JK:.4f}  半程强度 {0.5 * np.mean(ss):.4f}  饱和度上限 {max(ss):.4f}")
