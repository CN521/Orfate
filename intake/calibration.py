from io import BytesIO

import numpy as np
from PIL import Image

from app.algorithms.composition_adapter import color_model


def decode_raw(path):
    import rawpy

    try:
        with rawpy.imread(str(path)) as source:
            frame = source.postprocess(
                gamma=(1, 1),
                output_bps=16,
                output_color=rawpy.ColorSpace.raw,
                use_camera_wb=True,
                use_auto_wb=False,
                no_auto_bright=True,
            )
    except rawpy.LibRawError as error:
        raise ValueError("无法解码该 RAW 文件。") from error
    if frame.ndim != 3 or frame.shape[2] != 3:
        raise ValueError("RAW 解码结果须为三通道。")
    return frame


def area_mean(frame, rect):
    height, width = frame.shape[:2]
    x, y, w, h = rect
    if not (
        0 <= x < 1 and 0 <= y < 1 and 0 < w and 0 < h and x + w <= 1 and y + h <= 1
    ):
        raise ValueError("区域超出图片。")
    patch = frame[
        round(y * height) : round((y + h) * height),
        round(x * width) : round((x + w) * width),
    ]
    if min(patch.shape[:2]) < 4 or np.mean(np.any(patch >= 65520, axis=2)) > 0.01:
        raise ValueError("选区过小或过曝，请重新选取。")
    return patch.reshape(-1, 3).mean(axis=0) / 65535


def fit_chart(observed, reference, threshold):
    rgb = np.asarray(observed, dtype=float)
    xyz = np.asarray(reference, dtype=float)
    if (
        rgb.shape != xyz.shape
        or rgb.ndim != 2
        or rgb.shape[1] != 3
        or len(rgb) < 12
        or not np.isfinite(rgb).all()
        or not np.isfinite(xyz).all()
        or np.any(rgb < 0)
        or np.any(xyz < 0)
        or not np.any(xyz)
    ):
        raise ValueError("请提供至少 12 个不同色块及其 XYZ 参考值。")
    matrix = solve(rgb, xyz)
    model = color_model()
    errors = []
    for i in range(len(rgb)):
        mask = np.arange(len(rgb)) != i
        predicted = rgb[i] @ solve(rgb[mask], xyz[mask])
        if np.any(predicted < 0):
            raise ValueError("色卡拟合产生负 XYZ，请核对色块与参考值。")
        errors.append(float(np.linalg.norm(model.ucs(predicted) - model.ucs(xyz[i]))))
    worst = max(errors)
    if not np.isfinite(worst) or worst > threshold:
        raise ValueError(
            f"色卡拟合误差 {worst:.2f} 超过阈值 {threshold:g}，请重拍或核对选区。"
        )
    return matrix, worst


def solve(rgb, xyz):
    matrix, _, rank, singular = np.linalg.lstsq(rgb, xyz, rcond=None)
    if rank != 3 or singular[-1] < singular[0] / 100:
        raise ValueError("色卡 RGB 分布不足，无法稳定拟合。")
    return matrix


def reference_preview(frame):
    display = np.clip(frame.astype(np.float32) / 65535, 0, 1)
    image = Image.fromarray(np.uint8(display ** (1 / 2.2) * 255))
    image.thumbnail((640, 640))
    buffer = BytesIO()
    image.save(buffer, "JPEG", quality=84)
    return buffer.getvalue()
