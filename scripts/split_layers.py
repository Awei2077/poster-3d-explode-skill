#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
split_layers.py — 海报 3D 爆炸大片 · 图层智能映射、底边残边自动巡检与透明连通块切碎引擎 (v1.1)

核心能力：
1. 正式拆层模式 (--layers-dir <layers_root>):
   - 兼容标准命名 (L0_bg.png, L1_back.png, L2_subject.png, L3_title_ui.png, L4_front_stickers.png)
   - 同时支持 Google Flow 网页直出 / gflow-cli 原始命名 (layer_00_background.jpg, layer_01_fg1.png...)
     或豆包导出的任意序号 PNG/JPG/WebP，基于空间 Alpha 几何分布自动识别「背景 / 居中主体 / 顶部标题UI / 前景贴纸」！
2. 底边残边自动巡检 (Duplicate Footer Bar Auto-Heal):
   - 当检测到前景标题/UI层已包含通栏底边条码框，而背景层 L0_bg 底边仍残留未擦净的深色横条时，
     自动镜像延展上方干净渐变/网格纹理并余弦羽化无缝修补，彻底消除 3D 侧转时的双层底栏重影。
3. 透明通道连通块自动切碎 (Alpha Connected Components Splitting):
   - 对前景贴纸层自动执行 8-邻域连通域分割 + 半透明抗锯齿柔边互斥归属，把同一张图层上互不重叠的贴纸切成独立漂浮切片，
     自动分配确定性微 Z 轴错落偏移、呼吸相位与微倾角，并智能锁定中下方核心道具为微距对焦主角 (heroProp)。
4. 零门槛预演与自检模式 (--demo-from-flat / --generate-selftest):
   - 无拆层素材时也能用单张扁平海报或纯代码合成多层测试海报一键跑通端到端 60fps 冒烟验证。

依赖：仅需 Python 3 + Pillow (PIL) + numpy。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import deque
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DEFAULT_CANVAS_W = 1080
DEFAULT_CANVAS_H = 1350
DEFAULT_PERSPECTIVE = 1600.0
IMAGE_EXTS = (".png", ".webp", ".jpg", ".jpeg")

# 标准图层角色的默认 Z 轴基准深度（像素，正数朝向摄像机，负数远离摄像机）
# 配合渲染器 scale=(P-z)/P 严格视锥深度反比补偿，确保正交归正态 100% 像素级零错位贴合
ROLE_DEFAULT_Z = {
    "bg": -270.0,
    "back": -135.0,
    "subject": 0.0,
    "title": 150.0,
    "side_stickers": 205.0,
    "stickers": 250.0,
}

SWIFT_VISION_MASK_SCRIPT = r"""
import Foundation
import Vision
import AppKit
import CoreImage

guard CommandLine.arguments.count >= 3 else {
    fputs("Usage: vision_mask <input_img> <output_mask_png>\n", stderr)
    exit(2)
}
let inURL = URL(fileURLWithPath: CommandLine.arguments[1])
let outURL = URL(fileURLWithPath: CommandLine.arguments[2])

guard let ciInput = CIImage(contentsOf: inURL) else {
    fputs("Failed to load input image\n", stderr)
    exit(3)
}

if #available(macOS 14.0, *) {
    let request = VNGenerateForegroundInstanceMaskRequest()
    let handler = VNImageRequestHandler(ciImage: ciInput, options: [:])
    do {
        try handler.perform([request])
        guard let obs = request.results?.first else {
            fputs("No foreground mask observation\n", stderr)
            exit(4)
        }
        let maskPixelBuffer = try obs.generateScaledMaskForImage(forInstances: obs.allInstances, from: handler)
        let maskCI = CIImage(cvPixelBuffer: maskPixelBuffer)
        let ctx = CIContext()
        guard let cgImg = ctx.createCGImage(maskCI, from: maskCI.extent) else {
            fputs("Failed to create CGImage\n", stderr)
            exit(5)
        }
        let rep = NSBitmapImageRep(cgImage: cgImg)
        guard let pngData = rep.representation(using: .png, properties: [:]) else {
            fputs("Failed to encode PNG\n", stderr)
            exit(6)
        }
        try pngData.write(to: outURL)
        exit(0)
    } catch {
        fputs("Vision error: \(error)\n", stderr)
        exit(7)
    }
} else {
    fputs("macOS 14+ required\n", stderr)
    exit(8)
}
"""


def deterministic_unit(seed_str: str) -> float:
    """返回 [0.0, 1.0) 的确定性浮点数，保证每次运行完全可复现。"""
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    val = int.from_bytes(digest[:8], "big")
    return (val % 10_000_000) / 10_000_000.0


def natural_sort_key(p: Path) -> List[Any]:
    parts = re.split(r"(\d+)", p.name.lower())
    return [int(x) if x.isdigit() else x for x in parts]


def match_explicit_layer_role(filename: str) -> Optional[Tuple[str, float, bool]]:
    """若文件名带有明确角色语义标签（如 L0_bg / L2_subject / L3_title / L4_stickers），直接精准命中。"""
    stem = Path(filename).stem.lower()
    explicit_split = ("split=true" in stem) or ("_split" in stem) or ("split-" in stem)

    if any(k in stem for k in ("l0", "_bg", "bg_", "background", "backdrop", "canvas")):
        return "bg", ROLE_DEFAULT_Z["bg"], explicit_split
    if any(k in stem for k in ("l3b", "mid_sticker", "side_sticker")):
        return "stickers", ROLE_DEFAULT_Z["side_stickers"], True
    if any(k in stem for k in ("l4", "sticker", "stickers", "props", "badges", "decals", "float")):
        return "stickers", ROLE_DEFAULT_Z["stickers"], True
    if any(k in stem for k in ("l3", "title", "logo", "headline", "header", "text", "typo")):
        return "title", ROLE_DEFAULT_Z["title"], explicit_split
    if any(k in stem for k in ("l2", "subject", "person", "hero", "model", "character", "main", "portrait")):
        return "subject", ROLE_DEFAULT_Z["subject"], explicit_split
    if any(k in stem for k in ("l1", "back", "mid", "collage", "paper", "frame", "grid")):
        return "back", ROLE_DEFAULT_Z["back"], explicit_split
    return None


def classify_poster_layers(
    png_files: List[Path],
    rgba_list: List[np.ndarray],
) -> List[Tuple[str, float, bool]]:
    """
    智能混合层序映射器：
    - 已按规范命名的图层直接采用显式角色；
    - 对未命名/原始自动拆层输出（如 layer_01_fg1.png..layer_04_fg4.png 或 1.png..4.png），
      自动根据 Alpha 空间几何特征识别 背景(bg) / 居中人物主体(subject) / 顶部标题与底栏UI(title) / 前景散落贴纸(stickers)，
      避免自动拆层顺序浮动导致大标题被误切碎或主体层级颠倒。
    """
    total = len(png_files)
    assigned: List[Optional[Tuple[str, float, bool]]] = [
        match_explicit_layer_role(p.name) for p in png_files
    ]
    unresolved = [i for i, r in enumerate(assigned) if r is None]
    if not unresolved:
        return [r for r in assigned if r is not None]

    has_bg = any(r is not None and r[0] == "bg" for r in assigned)
    has_subject = any(r is not None and r[0] == "subject" for r in assigned)
    has_title = any(r is not None and r[0] == "title" for r in assigned)

    stats: Dict[int, Dict[str, float]] = {}
    for i in unresolved:
        alpha = rgba_list[i][:, :, 3]
        h, w = alpha.shape
        solid = alpha > 32
        opaque = alpha >= 248
        cov = float(solid.mean())
        opaque_cov = float(opaque.mean())
        top_cov = float(solid[: int(h * 0.24), :].mean())
        mid_center_cov = float(
            solid[int(h * 0.25) : int(h * 0.85), int(w * 0.25) : int(w * 0.75)].mean()
        )
        bot_cov = float(solid[int(h * 0.92) :, :].mean())
        stats[i] = {
            "cov": cov,
            "opaque_cov": opaque_cov,
            "top_cov": top_cov,
            "mid_center_cov": mid_center_cov,
            "bot_cov": bot_cov,
        }

    # 1. 识别纯背景层 (L0_bg)
    if not has_bg:
        bg_candidates = [
            i for i in unresolved if stats[i]["opaque_cov"] >= 0.96 or (i == 0 and stats[i]["cov"] >= 0.90)
        ]
        if bg_candidates:
            bg_idx = bg_candidates[0]
            assigned[bg_idx] = ("bg", ROLE_DEFAULT_Z["bg"], False)
            unresolved.remove(bg_idx)

    # 2. 识别居中核心主体层 (L2_subject)
    if not has_subject and unresolved:
        subj_candidates = [
            i for i in unresolved if stats[i]["mid_center_cov"] >= 0.42 and stats[i]["cov"] >= 0.18
        ]
        if subj_candidates:
            subj_idx = max(subj_candidates, key=lambda i: stats[i]["mid_center_cov"])
            assigned[subj_idx] = ("subject", ROLE_DEFAULT_Z["subject"], False)
            unresolved.remove(subj_idx)
        elif total == 2 and len(unresolved) == 1:
            only_idx = unresolved.pop(0)
            assigned[only_idx] = ("subject", 80.0, False)

    # 3. 识别顶部大字排版 + 底部条码栏 UI 层 (L3_title_ui) —— 保持整层不切碎单字母
    if not has_title and unresolved:
        title_candidates = [
            i
            for i in unresolved
            if stats[i]["top_cov"] >= 0.25 and stats[i]["mid_center_cov"] <= 0.22
        ]
        if title_candidates:
            title_idx = max(
                title_candidates,
                key=lambda i: stats[i]["top_cov"] + 0.25 * stats[i]["bot_cov"],
            )
            assigned[title_idx] = ("title", ROLE_DEFAULT_Z["title"], False)
            unresolved.remove(title_idx)

    # 4. 其余未命名透明前景层自动归为错落贴纸层（自动执行连通块切碎）
    rem_count = len(unresolved)
    for rank, i in enumerate(unresolved):
        if rem_count == 1:
            z_val = ROLE_DEFAULT_Z["stickers"]
        else:
            z_val = round(
                ROLE_DEFAULT_Z["side_stickers"]
                + (ROLE_DEFAULT_Z["stickers"] - ROLE_DEFAULT_Z["side_stickers"])
                * (rank / max(1, rem_count - 1)),
                2,
            )
        assigned[i] = ("stickers", z_val, True)

    return [r if r is not None else ("stickers", ROLE_DEFAULT_Z["stickers"], True) for r in assigned]


def inspect_and_heal_duplicate_bottom_bar(
    poster_id: str,
    rgba_list: List[np.ndarray],
    roles: List[Tuple[str, float, bool]],
) -> bool:
    """
    底边残边自动巡检与无缝修补：
    当非背景/非主体的前景层（如 L3_title_ui）底部 8% 已经带有左右贯通的通栏底边条码框，
    而背景层 L0_bg 底部 8% 仍残留显著异色的深色横条时，自动向上取干净背景纹理镜像延展+余弦羽化修复。
    仅修改内存中的 L0_bg 副本并写入 _prepared_layers，绝不污染用户原始输入图片。
    """
    bg_indices = [i for i, (role, _, _) in enumerate(roles) if role == "bg"]
    if not bg_indices:
        return False

    bg_idx = bg_indices[0]
    bg_rgba = rgba_list[bg_idx]
    h, w, _ = bg_rgba.shape
    if h < 200 or w < 200:
        return False

    bot_band_y0 = int(h * 0.92)
    fg_has_full_footer = False
    for i, (role, _, _) in enumerate(roles):
        if i == bg_idx or role == "subject":
            continue
        fg_bot_alpha = rgba_list[i][bot_band_y0:, :, 3] > 40
        left_cov = float(fg_bot_alpha[:, : int(w * 0.22)].mean())
        right_cov = float(fg_bot_alpha[:, int(w * 0.78) :].mean())
        overall_cov = float(fg_bot_alpha.mean())
        if left_cov >= 0.28 and right_cov >= 0.28 and overall_cov >= 0.35:
            fg_has_full_footer = True
            break

    if not fg_has_full_footer:
        return False

    # 对比 L0_bg 在 [82%..89%] 的干净参考带与 [90%..100%] 逐行颜色跳变
    ref_y0, ref_y1 = int(h * 0.82), int(h * 0.89)
    ref_strip = bg_rgba[ref_y0:ref_y1, :, :3].astype(np.float32)
    ref_col_mean = ref_strip.mean(axis=0)  # (W, 3)

    scan_y0 = int(h * 0.90)
    scan_rgb = bg_rgba[scan_y0:, :, :3].astype(np.float32)  # (H_scan, W, 3)
    pixel_dist = np.linalg.norm(scan_rgb - ref_col_mean[None, :, :], axis=2)  # (H_scan, W)
    row_changed_frac = (pixel_dist > 52.0).mean(axis=1)
    row_mean_dist = pixel_dist.mean(axis=1)

    bad_rows = np.where((row_changed_frac >= 0.68) & (row_mean_dist >= 55.0))[0]
    if len(bad_rows) == 0:
        return False

    y_cut = max(int(h * 0.89), scan_y0 + int(bad_rows[0]) - 3)
    fill_h = h - y_cut
    src_y1 = max(2, y_cut - 2)
    src_y0 = max(0, src_y1 - max(fill_h + 12, 32))
    clean_patch = bg_rgba[src_y0:src_y1, :, :3].copy()
    if clean_patch.shape[0] < 8:
        return False

    # 垂直镜像翻转干净渐变与右侧方格纸纹理，保持亮度与线条自然连续无接缝
    mirrored = clean_patch[::-1, :, :]
    if mirrored.shape[0] < fill_h:
        reps = (fill_h // mirrored.shape[0]) + 2
        mirrored = np.tile(mirrored, (reps, 1, 1))
    replacement = mirrored[:fill_h, :, :].astype(np.float32)

    healed = bg_rgba.copy()
    feather = min(8, fill_h, y_cut - src_y0)
    if feather > 1:
        orig_slice = healed[y_cut : y_cut + feather, :, :3].astype(np.float32)
        w_curve = (0.5 - 0.5 * np.cos(np.pi * np.linspace(0.0, 1.0, feather, dtype=np.float32)))[:, None, None]
        replacement[:feather] = orig_slice * (1.0 - w_curve) + replacement[:feather] * w_curve

    healed[y_cut:, :, :3] = np.clip(np.round(replacement), 0, 255).astype(np.uint8)
    healed[y_cut:, :, 3] = 255
    rgba_list[bg_idx] = healed
    print(
        f"[split_layers] 自动巡检修复: {poster_id} 背景层底边检测到重复残条 (y={y_cut}..{h})，已无缝补全纹理消除双层重影"
    )
    return True


def binary_dilate(mask: np.ndarray, radius: int) -> np.ndarray:
    """纯 numpy 二值膨胀（桥接贴纸自身的细微描边裂隙，不粘连远距离独立贴纸）。"""
    if radius <= 0:
        return mask
    h, w = mask.shape
    padded = np.pad(mask, radius, mode="constant", constant_values=False)
    out = np.zeros_like(mask, dtype=bool)
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            if dx * dx + dy * dy <= radius * radius + 1:
                out |= padded[radius + dy : radius + dy + h, radius + dx : radius + dx + w]
    return out


def connected_components_8(
    alpha: np.ndarray,
    alpha_threshold: int = 32,
    dilate_radius: int = 0,
    min_area: int = 160,
) -> List[Dict[str, Any]]:
    """
    纯 numpy + 双端队列 8-邻域连通域分割。
    - 当 dilate_radius == 0 时在精确网格上分割，避免相邻贴纸柔边阴影粘连，
      随后对邻近 3px 内的半透明抗锯齿外沿做互斥邻域归属（零串色、保柔边）；
    - 当 dilate_radius > 0 时在降采样网格上做膨胀桥接，兼容有微裂隙的贴纸描边。
    """
    h, w = alpha.shape
    solid = alpha >= alpha_threshold
    if not np.any(solid):
        return []

    if dilate_radius <= 0:
        step = 1 if max(h, w) <= 1600 else 2
        pad_h = (step - (h % step)) % step
        pad_w = (step - (w % step)) % step
        solid_pad = (
            np.pad(solid, ((0, pad_h), (0, pad_w)), mode="constant", constant_values=False)
            if (pad_h or pad_w)
            else solid
        )
        sh, sw = solid_pad.shape[0] // step, solid_pad.shape[1] // step
        coarse_dilated = (
            solid_pad if step == 1 else solid_pad.reshape(sh, step, sw, step).any(axis=(1, 3))
        )
    else:
        step = 2 if max(h, w) <= 1600 else 3
        pad_h = (step - (h % step)) % step
        pad_w = (step - (w % step)) % step
        solid_pad = (
            np.pad(solid, ((0, pad_h), (0, pad_w)), mode="constant", constant_values=False)
            if (pad_h or pad_w)
            else solid
        )
        sh, sw = solid_pad.shape[0] // step, solid_pad.shape[1] // step
        coarse = solid_pad.reshape(sh, step, sw, step).any(axis=(1, 3))
        coarse_r = max(1, round(dilate_radius / step))
        coarse_dilated = binary_dilate(coarse, coarse_r)

    labels = np.zeros((sh, sw), dtype=np.int32)
    ys, xs = np.nonzero(coarse_dilated)
    cur_label = 0
    comp_boxes_coarse: List[Tuple[int, int, int, int, int]] = []
    neighbors = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]

    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if labels[sy, sx] != 0:
            continue
        cur_label += 1
        labels[sy, sx] = cur_label
        q = deque([(sy, sx)])
        min_x = max_x = sx
        min_y = max_y = sy

        while q:
            cy, cx = q.popleft()
            if cx < min_x:
                min_x = cx
            if cx > max_x:
                max_x = cx
            if cy < min_y:
                min_y = cy
            if cy > max_y:
                max_y = cy

            for dy, dx in neighbors:
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < sh and 0 <= nx < sw and coarse_dilated[ny, nx] and labels[ny, nx] == 0:
                    labels[ny, nx] = cur_label
                    q.append((ny, nx))

        comp_boxes_coarse.append((cur_label, min_x, min_y, max_x, max_y))

    if dilate_radius <= 0 and cur_label > 0:
        soft_pad = (
            np.pad(alpha > 0, ((0, pad_h), (0, pad_w)), mode="constant", constant_values=False)
            if (pad_h or pad_w)
            else (alpha > 0)
        )
        soft_coarse = soft_pad if step == 1 else soft_pad.reshape(sh, step, sw, step).any(axis=(1, 3))
        for _ in range(3 if step == 1 else 2):
            unassigned_soft = soft_coarse & (labels == 0)
            if not np.any(unassigned_soft):
                break
            grown = labels.copy()
            for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]:
                shifted = np.zeros_like(labels)
                y_src = slice(max(0, -dy), sh - max(0, dy))
                x_src = slice(max(0, -dx), sw - max(0, dx))
                y_dst = slice(max(0, dy), sh - max(0, -dy))
                x_dst = slice(max(0, dx), sw - max(0, -dx))
                shifted[y_dst, x_dst] = labels[y_src, x_src]
                take = (grown == 0) & unassigned_soft & (shifted > 0)
                grown[take] = shifted[take]
            labels = grown

        refreshed_boxes: List[Tuple[int, int, int, int, int]] = []
        for comp_id, cx0, cy0, cx1, cy1 in comp_boxes_coarse:
            ex0 = max(0, cx0 - 4)
            ey0 = max(0, cy0 - 4)
            ex1 = min(sw - 1, cx1 + 4)
            ey1 = min(sh - 1, cy1 + 4)
            sub_l = labels[ey0 : ey1 + 1, ex0 : ex1 + 1]
            ry, rx = np.nonzero(sub_l == comp_id)
            if len(rx) == 0:
                continue
            refreshed_boxes.append(
                (comp_id, ex0 + int(rx.min()), ey0 + int(ry.min()), ex0 + int(rx.max()), ey0 + int(ry.max()))
            )
        comp_boxes_coarse = refreshed_boxes

    results: List[Dict[str, Any]] = []
    for comp_id, cx0, cy0, cx1, cy1 in comp_boxes_coarse:
        x0 = max(0, cx0 * step - step)
        y0 = max(0, cy0 * step - step)
        x1 = min(w, (cx1 + 1) * step + step)
        y1 = min(h, (cy1 + 1) * step + step)

        sub_labels = np.repeat(
            np.repeat(labels[cy0 : cy1 + 1, cx0 : cx1 + 1], step, axis=0), step, axis=1
        )
        ly0 = cy0 * step
        lx0 = cx0 * step
        rel_y0 = y0 - ly0
        rel_x0 = x0 - lx0

        full_mask_win = np.zeros((y1 - y0, x1 - x0), dtype=bool)
        src_y0 = max(0, -rel_y0)
        src_x0 = max(0, -rel_x0)
        dst_y0 = max(0, rel_y0)
        dst_x0 = max(0, rel_x0)
        copy_h = min(sub_labels.shape[0] - dst_y0, (y1 - y0) - src_y0)
        copy_w = min(sub_labels.shape[1] - dst_x0, (x1 - x0) - src_x0)
        if copy_h <= 0 or copy_w <= 0:
            continue

        full_mask_win[src_y0 : src_y0 + copy_h, src_x0 : src_x0 + copy_w] = (
            sub_labels[dst_y0 : dst_y0 + copy_h, dst_x0 : dst_x0 + copy_w] == comp_id
        )

        sub_alpha = alpha[y0:y1, x0:x1]
        exact_mask = full_mask_win & (sub_alpha > 0)
        solid_area = int(np.count_nonzero(full_mask_win & (sub_alpha >= alpha_threshold)))
        if solid_area < min_area or not np.any(exact_mask):
            continue

        ey, ex = np.nonzero(exact_mask)
        bx0 = x0 + int(ex.min())
        by0 = y0 + int(ey.min())
        bx1 = x0 + int(ex.max()) + 1
        by1 = y0 + int(ey.max()) + 1

        cropped_mask = exact_mask[by0 - y0 : by1 - y0, bx0 - x0 : bx1 - x0]
        results.append(
            {
                "x": bx0,
                "y": by0,
                "w": bx1 - bx0,
                "h": by1 - by0,
                "area": solid_area,
                "mask": cropped_mask,
            }
        )

    results.sort(key=lambda item: (round(item["y"] / 40.0), item["x"]))
    return results


def fit_rgba_to_canvas(im: Image.Image, target_w: int, target_h: int) -> Image.Image:
    im = im.convert("RGBA")
    if im.size == (target_w, target_h):
        return im
    return im.resize((target_w, target_h), Image.Resampling.LANCZOS)


def non_transparent_bbox(rgba_arr: np.ndarray, pad: int = 2) -> Optional[Tuple[int, int, int, int]]:
    alpha = rgba_arr[:, :, 3]
    ys, xs = np.nonzero(alpha > 0)
    if len(xs) == 0:
        return None
    h, w = alpha.shape
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(w, int(xs.max()) + 1 + pad)
    y1 = min(h, int(ys.max()) + 1 + pad)
    return x0, y0, x1 - x0, y1 - y0


def process_poster_layers_dir(
    poster_id: str,
    poster_dir: Path,
    out_assets_dir: Path,
    canvas_w: int,
    canvas_h: int,
    alpha_threshold: int = 32,
    dilate_radius: int = 0,
    min_sticker_area: int = 160,
    force_split_names: Optional[List[str]] = None,
    heal_bottom: bool = True,
) -> Dict[str, Any]:
    """扫描单个 poster_XX 目录下的所有图像图层，执行智能角色识别、底边巡检、贴纸切碎与元数据组装。"""
    img_files = sorted(
        [
            p
            for p in poster_dir.iterdir()
            if p.is_file()
            and p.suffix.lower() in IMAGE_EXTS
            and not p.name.startswith(".")
            and "_slices" not in p.name
        ],
        key=natural_sort_key,
    )
    if not img_files:
        raise FileNotFoundError(f"海报目录中未找到有效图层文件 (支持 PNG/WebP/JPG): {poster_dir}")

    poster_out_dir = out_assets_dir / poster_id
    poster_out_dir.mkdir(parents=True, exist_ok=True)

    rgba_list: List[np.ndarray] = []
    for img_path in img_files:
        with Image.open(img_path) as raw_im:
            im = fit_rgba_to_canvas(raw_im, canvas_w, canvas_h)
            rgba_list.append(np.array(im, dtype=np.uint8))

    roles = classify_poster_layers(img_files, rgba_list)
    bottom_healed = False
    if heal_bottom:
        bottom_healed = inspect_and_heal_duplicate_bottom_bar(poster_id, rgba_list, roles)

    force_set = {s.strip().lower() for s in (force_split_names or []) if s.strip()}
    layers_meta: List[Dict[str, Any]] = []
    sticker_candidates_for_hero: List[Tuple[float, int]] = []

    for idx, img_path in enumerate(img_files):
        role, base_z, auto_split = roles[idx]
        if img_path.name.lower() in force_set or img_path.stem.lower() in force_set:
            auto_split = True

        rgba = rgba_list[idx]
        if role != "bg":
            # 清理极微弱半透明噪点 (alpha <= 8)，防止无形杂点撑大包围盒或触发脏投影
            dust_mask = rgba[:, :, 3] <= 8
            if np.any(dust_mask):
                rgba = rgba.copy()
                rgba[dust_mask] = 0

        if auto_split:
            comps = connected_components_8(
                rgba[:, :, 3],
                alpha_threshold=alpha_threshold,
                dilate_radius=dilate_radius,
                min_area=min_sticker_area,
            )
        else:
            comps = []

        if auto_split and len(comps) >= 1:
            slices_dir = poster_out_dir / f"{img_path.stem}_slices"
            if slices_dir.exists():
                shutil.rmtree(slices_dir)
            slices_dir.mkdir(parents=True, exist_ok=True)

            areas_sorted = sorted([c["area"] for c in comps], reverse=True)

            for s_idx, comp in enumerate(comps):
                x, y, w, h = comp["x"], comp["y"], comp["w"], comp["h"]
                mask = comp["mask"]
                sub_rgba = rgba[y : y + h, x : x + w].copy()
                sub_rgba[~mask] = 0

                slice_name = f"sticker_{s_idx + 1:02d}.png"
                slice_path = slices_dir / slice_name
                Image.fromarray(sub_rgba, mode="RGBA").save(slice_path, optimize=False)

                seed_key = f"{poster_id}:{img_path.stem}:{s_idx}:{x}:{y}:{w}:{h}"
                u1 = deterministic_unit(seed_key + ":z")
                u2 = deterministic_unit(seed_key + ":phase")
                u3 = deterministic_unit(seed_key + ":tilt")
                u4 = deterministic_unit(seed_key + ":amp")

                area_rank = areas_sorted.index(comp["area"])
                hero_boost = 36.0 if area_rank == 0 else (16.0 if area_rank == 1 else 0.0)
                z_jitter = round((u1 * 108.0 - 34.0) + hero_boost, 2)
                final_z = round(base_z + z_jitter, 2)
                float_phase = round(u2 * math.tau, 4)
                float_amp_z = round(11.0 + u4 * 15.0, 2)
                tilt_deg = round((u3 - 0.5) * 11.5, 2)

                cx_norm = round((x + w * 0.5) / canvas_w, 4)
                cy_norm = round((y + h * 0.5) / canvas_h, 4)

                layer_entry = {
                    "id": f"{poster_id}_{img_path.stem}_s{s_idx + 1:02d}",
                    "name": f"{img_path.stem}#sticker_{s_idx + 1:02d}",
                    "role": "sticker",
                    "parentLayer": img_path.name,
                    "isSplitSlice": True,
                    "sliceIndex": s_idx + 1,
                    "sliceCount": len(comps),
                    "imagePath": str(slice_path.resolve()),
                    "bbox": {"x": x, "y": y, "w": w, "h": h},
                    "centerNorm": {"x": cx_norm, "y": cy_norm},
                    "areaPx": comp["area"],
                    "baseZ": base_z,
                    "zJitter": z_jitter,
                    "z": final_z,
                    "floatPhase": float_phase,
                    "floatAmpZ": float_amp_z,
                    "tiltDeg": tilt_deg,
                    "castShadow": True,
                }
                layers_meta.append(layer_entry)

                # 评选微距景深特写主道具 (heroProp)：优先锁定海报中下方前景核心道具
                aspect = max(w / max(1.0, float(h)), h / max(1.0, float(w)))
                lower_focus = 0.45 + 0.95 * max(0.0, min(1.0, (cy_norm - 0.34) / 0.46))
                right_anchor = 1.32 if cx_norm >= 0.50 else 0.86
                compact_prop = 1.18 if aspect <= 1.68 else (0.72 if w < h else 0.76)
                front_layer_w = 1.18 if base_z >= ROLE_DEFAULT_Z["stickers"] else 0.96
                hero_score = (comp["area"] ** 0.75) * lower_focus * right_anchor * compact_prop * front_layer_w
                sticker_candidates_for_hero.append((hero_score, len(layers_meta) - 1))
        else:
            if role == "bg":
                x, y, w, h = 0, 0, canvas_w, canvas_h
                out_png = poster_out_dir / f"{idx:02d}_{img_path.stem}.png"
                Image.fromarray(rgba, mode="RGBA").save(out_png, optimize=False)
            else:
                bb = non_transparent_bbox(rgba, pad=2)
                if bb is None:
                    continue
                x, y, w, h = bb
                out_png = poster_out_dir / f"{idx:02d}_{img_path.stem}.png"
                Image.fromarray(rgba[y : y + h, x : x + w], mode="RGBA").save(out_png, optimize=False)

            seed_key = f"{poster_id}:{img_path.stem}:{idx}"
            float_phase = round(deterministic_unit(seed_key + ":phase") * math.tau, 4)
            cx_norm = round((x + w * 0.5) / canvas_w, 4)
            cy_norm = round((y + h * 0.5) / canvas_h, 4)

            layers_meta.append(
                {
                    "id": f"{poster_id}_{idx:02d}_{img_path.stem}",
                    "name": img_path.stem,
                    "role": role,
                    "parentLayer": img_path.name,
                    "isSplitSlice": False,
                    "imagePath": str(out_png.resolve()),
                    "bbox": {"x": x, "y": y, "w": w, "h": h},
                    "centerNorm": {"x": cx_norm, "y": cy_norm},
                    "areaPx": int(w * h),
                    "baseZ": base_z,
                    "zJitter": 0.0,
                    "z": base_z,
                    "floatPhase": float_phase,
                    "floatAmpZ": 0.0 if role == "bg" else (6.5 if role == "subject" else 10.5),
                    "tiltDeg": 0.0,
                    "castShadow": role != "bg",
                }
            )

    hero_target: Dict[str, Any] = {
        "layerId": "",
        "xNorm": 0.62,
        "yNorm": 0.62,
        "z": ROLE_DEFAULT_Z["stickers"],
    }
    if sticker_candidates_for_hero:
        sticker_candidates_for_hero.sort(key=lambda t: t[0], reverse=True)
        best_idx = sticker_candidates_for_hero[0][1]
        layers_meta[best_idx]["isHeroProp"] = True
        max_sticker_z = max(l["z"] for l in layers_meta)
        layers_meta[best_idx]["z"] = round(
            min(365.0, max(layers_meta[best_idx]["z"], max_sticker_z + 24.0)), 2
        )
        layers_meta[best_idx]["zJitter"] = round(
            layers_meta[best_idx]["z"] - layers_meta[best_idx]["baseZ"], 2
        )
        hb = layers_meta[best_idx]["bbox"]
        focus_x_norm = layers_meta[best_idx]["centerNorm"]["x"]
        focus_y_norm = layers_meta[best_idx]["centerNorm"]["y"]
        if hb["h"] > canvas_h * 0.36 and (hb["y"] + hb["h"]) > canvas_h * 0.82:
            focus_y_norm = round(min(0.88, (hb["y"] + hb["h"] * 0.72) / canvas_h), 4)
        hero_target = {
            "layerId": layers_meta[best_idx]["id"],
            "xNorm": focus_x_norm,
            "yNorm": focus_y_norm,
            "z": layers_meta[best_idx]["z"],
            "bbox": hb,
        }
    else:
        non_bg = [l for l in layers_meta if l["role"] != "bg"]
        if non_bg:
            top_l = max(non_bg, key=lambda l: l["z"])
            top_l["isHeroProp"] = True
            hero_target = {
                "layerId": top_l["id"],
                "xNorm": top_l["centerNorm"]["x"],
                "yNorm": top_l["centerNorm"]["y"],
                "z": top_l["z"],
                "bbox": top_l["bbox"],
            }

    layers_meta.sort(key=lambda l: (l["z"], 0 if l["role"] == "bg" else 1))

    bg_color_hex = "#CFE4F7"
    bg_layers = [l for l in layers_meta if l["role"] == "bg"]
    if bg_layers:
        with Image.open(bg_layers[0]["imagePath"]) as bg_raw:
            bg_im = bg_raw.convert("RGB").resize((16, 16))
            arr = np.array(bg_im, dtype=np.float32)
            mean_rgb = arr.mean(axis=(0, 1)).astype(int)
            bg_color_hex = f"#{mean_rgb[0]:02X}{mean_rgb[1]:02X}{mean_rgb[2]:02X}"

    return {
        "posterId": poster_id,
        "sourceDir": str(poster_dir.resolve()),
        "width": canvas_w,
        "height": canvas_h,
        "ambientColor": bg_color_hex,
        "bottomBarAutoHealed": bottom_healed,
        "layerCount": len(layers_meta),
        "splitStickerCount": sum(1 for l in layers_meta if l.get("isSplitSlice")),
        "heroProp": hero_target,
        "layers": layers_meta,
    }


def try_macos_vision_foreground_mask(flat_img_path: Path, target_w: int, target_h: int) -> Optional[np.ndarray]:
    """macOS 14+ 可选加速：调用系统原生 Vision VNGenerateForegroundInstanceMaskRequest 提取前景主体掩码。"""
    if sys.platform != "darwin" or not shutil.which("swift"):
        return None
    with tempfile.TemporaryDirectory(prefix="poster3d_vision_") as td:
        swift_file = Path(td) / "vision_mask.swift"
        mask_png = Path(td) / "mask.png"
        swift_file.write_text(SWIFT_VISION_MASK_SCRIPT, encoding="utf-8")
        try:
            proc = subprocess.run(
                ["swift", str(swift_file), str(flat_img_path), str(mask_png)],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=35,
            )
        except Exception:
            return None
        if proc.returncode != 0 or not mask_png.exists():
            return None
        with Image.open(mask_png) as raw_m:
            mask_im = raw_m.convert("L").resize((target_w, target_h), Image.Resampling.BILINEAR)
            return np.array(mask_im, dtype=np.uint8)


def decompose_flat_poster_to_layers(
    flat_path: Path,
    out_layer_dir: Path,
    canvas_w: int,
    canvas_h: int,
) -> None:
    """
    本地扁平海报快速预演模式：
    将单张平面海报 PNG/JPG 拆为 5 张标准演示图层 (L0_bg..L4_stickers)，供尚未拆层时先行验证 3D 空间运镜。
    """
    out_layer_dir.mkdir(parents=True, exist_ok=True)
    with Image.open(flat_path) as raw_im:
        im = fit_rgba_to_canvas(raw_im, canvas_w, canvas_h)
    rgba = np.array(im, dtype=np.uint8)

    bg_blur = im.convert("RGB").filter(ImageFilter.GaussianBlur(radius=36)).convert("RGBA")
    bg_blur.save(out_layer_dir / "L0_bg.png")

    mask_arr = try_macos_vision_foreground_mask(flat_path, canvas_w, canvas_h)
    if mask_arr is None or int(np.count_nonzero(mask_arr > 40)) < int(canvas_w * canvas_h * 0.04):
        yy, xx = np.ogrid[:canvas_h, :canvas_w]
        nx = (xx - canvas_w * 0.5) / (canvas_w * 0.30)
        ny = (yy - canvas_h * 0.56) / (canvas_h * 0.34)
        dist = np.sqrt(nx * nx + ny * ny)
        mask_arr = np.clip((1.12 - dist) * 255.0 / 0.25, 0, 255).astype(np.uint8)

    subj_rgba = rgba.copy()
    title_cut_y = int(canvas_h * 0.21)
    subj_alpha = mask_arr.copy()
    subj_alpha[: int(title_cut_y * 0.75), :] = 0
    subj_rgba[:, :, 3] = subj_alpha
    Image.fromarray(subj_rgba, mode="RGBA").save(out_layer_dir / "L2_subject.png")

    back_im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(back_im)
    pad_x, pad_y = int(canvas_w * 0.08), int(canvas_h * 0.14)
    bd.rounded_rectangle(
        [pad_x, pad_y, canvas_w - pad_x, canvas_h - int(canvas_h * 0.09)],
        radius=24,
        outline=(255, 255, 255, 210),
        width=6,
    )
    back_im.save(out_layer_dir / "L1_back.png")

    title_rgba = np.zeros_like(rgba)
    title_crop = rgba[:title_cut_y, :].copy()
    corner_rgb = rgba[8:28, 8:28, :3].astype(np.float32).mean(axis=(0, 1))
    diff = np.linalg.norm(title_crop[:, :, :3].astype(np.float32) - corner_rgb[None, None, :], axis=2)
    t_alpha = np.clip((diff - 26.0) * 6.0, 0, 255).astype(np.uint8)
    title_crop[:, :, 3] = t_alpha
    title_rgba[:title_cut_y, :] = title_crop
    Image.fromarray(title_rgba, mode="RGBA").save(out_layer_dir / "L3_title.png")

    stickers_im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    boxes = [
        (int(canvas_w * 0.64), int(canvas_h * 0.56), int(canvas_w * 0.27), int(canvas_h * 0.25)),
        (int(canvas_w * 0.06), int(canvas_h * 0.44), int(canvas_w * 0.21), int(canvas_h * 0.18)),
        (int(canvas_w * 0.14), int(canvas_h * 0.78), int(canvas_w * 0.25), int(canvas_h * 0.11)),
        (int(canvas_w * 0.76), int(canvas_h * 0.34), int(canvas_w * 0.16), int(canvas_h * 0.14)),
        (int(canvas_w * 0.08), int(canvas_h * 0.66), int(canvas_w * 0.15), int(canvas_h * 0.09)),
    ]
    for bx, by, bw, bh in boxes:
        patch = im.crop((bx, by, bx + bw, bh + by)).convert("RGBA")
        patch_mask = Image.new("L", (bw, bh), 0)
        pmd = ImageDraw.Draw(patch_mask)
        pmd.rounded_rectangle([6, 6, bw - 6, bh - 6], radius=22, fill=255)
        border = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
        brd = ImageDraw.Draw(border)
        brd.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=26, fill=(255, 255, 255, 245))
        border.paste(patch, (0, 0), patch_mask)
        stickers_im.paste(border, (bx, by), border)

    stickers_im.save(out_layer_dir / "L4_stickers.png")


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """跨平台字体加载（兼容 macOS / Linux / Windows，找不到时自动退回 Pillow 内置默认字体）。"""
    win_dir = os.environ.get("WINDIR", r"C:\Windows")
    candidates = [
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "/System/Library/Fonts/Supplemental/Impact.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNS.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
        os.path.join(win_dir, "Fonts", "arialbd.ttf"),
        os.path.join(win_dir, "Fonts", "segoeuib.ttf"),
    ]
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def generate_synthetic_test_posters(
    out_raw_layers_dir: Path,
    poster_count: int = 1,
    canvas_w: int = DEFAULT_CANVAS_W,
    canvas_h: int = DEFAULT_CANVAS_H,
) -> Path:
    """生成带精密对齐网格、居中立体人物、顶部标题和 5 个独立彩色贴纸的合成多层测试海报（供 --selftest 零素材冒烟自检）。"""
    palettes = [
        {
            "title": "NOVA.26",
            "sub": "PLAY LOUD · 01",
            "bg_top": (208, 231, 252),
            "bg_bot": (166, 206, 244),
            "accent": (45, 92, 198),
            "hair": (68, 42, 38),
            "shirt": (235, 152, 192),
            "prop": (52, 82, 178),
        },
        {
            "title": "PLAY IT",
            "sub": "TAPE DECK · 02",
            "bg_top": (206, 240, 232),
            "bg_bot": (156, 214, 204),
            "accent": (26, 132, 112),
            "hair": (32, 36, 44),
            "shirt": (134, 212, 190),
            "prop": (74, 188, 162),
        },
        {
            "title": "POCKET",
            "sub": "PRESS START · 03",
            "bg_top": (252, 224, 212),
            "bg_bot": (242, 184, 168),
            "accent": (214, 82, 58),
            "hair": (198, 96, 68),
            "shirt": (250, 166, 138),
            "prop": (232, 92, 74),
        },
        {
            "title": "FLASH!",
            "sub": "STUDIO 3D · 04",
            "bg_top": (222, 228, 248),
            "bg_bot": (182, 194, 236),
            "accent": (74, 88, 168),
            "hair": (164, 148, 166),
            "shirt": (186, 196, 236),
            "prop": (116, 128, 198),
        },
    ]

    font_huge = _load_font(138)
    font_mid = _load_font(42)
    font_small = _load_font(24)
    font_tiny = _load_font(18)

    for idx in range(poster_count):
        pal = palettes[idx % len(palettes)]
        pdir = out_raw_layers_dir / f"poster_{idx + 1:02d}"
        if pdir.exists():
            shutil.rmtree(pdir)
        pdir.mkdir(parents=True, exist_ok=True)

        # --- L0_bg.png ---
        yy = np.linspace(0.0, 1.0, canvas_h, dtype=np.float32)[:, None]
        top_c = np.array(pal["bg_top"], dtype=np.float32)[None, None, :]
        bot_c = np.array(pal["bg_bot"], dtype=np.float32)[None, None, :]
        grad = np.clip(top_c * (1.0 - yy[:, :, None]) + bot_c * yy[:, :, None], 0, 255).astype(np.uint8)
        grad_rgb = np.broadcast_to(grad, (canvas_h, canvas_w, 3)).copy()
        bg_im = Image.fromarray(grad_rgb, mode="RGB").convert("RGBA")
        d0 = ImageDraw.Draw(bg_im)
        for gx in range(0, canvas_w, 60):
            d0.line([(gx, 0), (gx, canvas_h)], fill=(255, 255, 255, 70), width=1)
        for gy in range(0, canvas_h, 60):
            d0.line([(0, gy), (canvas_w, gy)], fill=(255, 255, 255, 70), width=1)
        d0.rectangle([0, canvas_h - 64, canvas_w, canvas_h], fill=(20, 38, 72, 255))
        d0.text(
            (36, canvas_h - 46),
            f"SINCE 2026   AWEI AI WORKSHOP   POSTER #{idx + 1:02d}",
            fill=(255, 255, 255, 240),
            font=font_small,
        )
        for bx in range(canvas_w - 190, canvas_w - 36, 10):
            bw = 5 if ((bx // 10) % 2 == 0) else 2
            d0.rectangle([bx, canvas_h - 48, bx + bw, canvas_h - 16], fill=(255, 255, 255, 245))
        bg_im.save(pdir / "L0_bg.png")

        # --- L1_back.png ---
        back_im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        d1 = ImageDraw.Draw(back_im)
        d1.rounded_rectangle(
            [540, 260, 1010, 980],
            radius=18,
            fill=(250, 252, 255, 235),
            outline=(180, 204, 232, 255),
            width=4,
        )
        for gx in range(570, 1000, 36):
            d1.line([(gx, 275), (gx, 965)], fill=(195, 216, 240, 180), width=2)
        for gy in range(290, 965, 36):
            d1.line([(555, gy), (995, gy)], fill=(195, 216, 240, 180), width=2)
        d1.rounded_rectangle([64, 300, 245, 336], radius=16, fill=(24, 42, 78, 245))
        d1.text((82, 305), f"MEMBER 0{idx + 1}", fill=(255, 255, 255, 255), font=font_small)
        d1.text((64, 355), pal["sub"], fill=(20, 38, 74, 255), font=font_mid)
        back_im.save(pdir / "L1_back.png")

        # --- L2_subject.png ---
        subj_im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        d2 = ImageDraw.Draw(subj_im)
        d2.rounded_rectangle(
            [240, 930, 830, 1286],
            radius=165,
            fill=(*pal["shirt"], 255),
            outline=(255, 255, 255, 240),
            width=8,
        )
        d2.ellipse([395, 885, 675, 1020], fill=(92, 162, 226, 255))
        d2.ellipse([255, 370, 815, 975], fill=(*pal["hair"], 255))
        d2.rounded_rectangle(
            [345, 480, 725, 935],
            radius=165,
            fill=(252, 224, 206, 255),
            outline=(230, 188, 168, 255),
            width=4,
        )
        d2.pieslice([285, 365, 785, 735], start=185, end=355, fill=(*pal["hair"], 255))
        d2.rounded_rectangle(
            [350, 625, 515, 735],
            radius=34,
            fill=(255, 255, 255, 70),
            outline=(90, 110, 145, 240),
            width=8,
        )
        d2.rounded_rectangle(
            [555, 625, 720, 735],
            radius=34,
            fill=(255, 255, 255, 70),
            outline=(90, 110, 145, 240),
            width=8,
        )
        d2.line([(515, 675), (555, 675)], fill=(90, 110, 145, 240), width=8)
        for ex in (432, 637):
            d2.ellipse([ex - 26, 656, ex + 26, 708], fill=(34, 28, 32, 255))
            d2.ellipse([ex - 11, 664, ex + 3, 678], fill=(255, 255, 255, 255))
        d2.ellipse([365, 742, 445, 790], fill=(246, 152, 168, 125))
        d2.ellipse([625, 742, 705, 790], fill=(246, 152, 168, 125))
        d2.rounded_rectangle([485, 825, 585, 862], radius=18, fill=(232, 92, 118, 255))
        subj_im.save(pdir / "L2_subject.png")

        # --- L3_title.png ---
        title_im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        d3 = ImageDraw.Draw(title_im)
        d3.rounded_rectangle(
            [76, 68, 1004, 268],
            radius=68,
            fill=(255, 255, 255, 245),
            outline=(*pal["accent"], 255),
            width=10,
        )
        d3.rounded_rectangle([94, 86, 986, 250], radius=54, fill=(232, 240, 252, 255))
        d3.text((145, 92), pal["title"], fill=(*pal["accent"], 255), font=font_huge)
        title_im.save(pdir / "L3_title.png")

        # --- L4_stickers.png（5 个互不重叠的独立彩色贴纸，自动测试连通域切碎）---
        st_im = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
        ds = ImageDraw.Draw(st_im)

        ds.rounded_rectangle([715, 790, 975, 1195], radius=48, fill=(255, 255, 255, 255))
        ds.rounded_rectangle([731, 806, 959, 1179], radius=38, fill=(*pal["prop"], 255))
        ds.rounded_rectangle([762, 845, 928, 975], radius=18, fill=(238, 248, 255, 255))
        ds.text((786, 892), "3D HERO", fill=(22, 34, 68, 255), font=font_small)
        for r in range(3):
            for c in range(3):
                kx = 766 + c * 56
                ky = 1005 + r * 48
                ds.rounded_rectangle([kx, ky, kx + 42, ky + 34], radius=10, fill=(255, 255, 255, 225))

        ds.rounded_rectangle(
            [58, 560, 272, 820], radius=18, fill=(255, 255, 255, 255), outline=(36, 52, 88, 255), width=5
        )
        ds.rectangle([78, 582, 252, 756], fill=(122, 186, 242, 255))
        ds.ellipse([125, 618, 205, 712], fill=(255, 214, 102, 255))
        ds.text((92, 770), "SNAP 01", fill=(28, 40, 70, 255), font=font_small)

        ds.rounded_rectangle(
            [140, 1065, 435, 1205],
            radius=20,
            fill=(255, 255, 255, 255),
            outline=(36, 52, 88, 255),
            width=5,
        )
        ds.text((164, 1082), "RELEASE SCHEDULE", fill=(220, 72, 92, 255), font=font_tiny)
        ds.rounded_rectangle([164, 1116, 278, 1182], radius=12, fill=(236, 242, 252, 255))
        ds.text((186, 1134), "03.10", fill=(22, 36, 68, 255), font=font_small)
        ds.rounded_rectangle([296, 1116, 410, 1182], radius=12, fill=(22, 36, 68, 255))
        ds.text((318, 1134), "03.24", fill=(255, 255, 255, 255), font=font_small)

        ds.ellipse([315, 425, 405, 505], fill=(255, 255, 255, 255))
        ds.ellipse([395, 425, 485, 505], fill=(255, 255, 255, 255))
        ds.ellipse([327, 437, 393, 493], fill=(252, 146, 182, 255))
        ds.ellipse([407, 437, 473, 493], fill=(252, 146, 182, 255))
        ds.ellipse([382, 448, 418, 484], fill=(228, 86, 134, 255))

        ds.rounded_rectangle(
            [765, 575, 965, 675], radius=36, fill=(255, 255, 255, 255), outline=(28, 42, 78, 255), width=6
        )
        ds.text((796, 608), "CALL ME!", fill=(28, 42, 78, 255), font=font_small)

        st_im.save(pdir / "L4_stickers.png")

    return out_raw_layers_dir


def discover_poster_dirs(layers_root: Path) -> List[Tuple[str, Path]]:
    """支持 poster_01..04 子目录，或者单张海报直接把所有图层文件放在同一目录下。"""
    if not layers_root.exists():
        return []
    subdirs = sorted(
        [
            d
            for d in layers_root.iterdir()
            if d.is_dir() and not d.name.startswith(".") and not d.name.startswith("_")
        ],
        key=natural_sort_key,
    )
    valid_subdirs: List[Tuple[str, Path]] = []
    for d in subdirs:
        has_img = any(f.is_file() and f.suffix.lower() in IMAGE_EXTS for f in d.iterdir())
        if has_img:
            valid_subdirs.append((d.name, d))
    if valid_subdirs:
        return valid_subdirs

    direct_imgs = [f for f in layers_root.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTS]
    if direct_imgs:
        return [("poster_01", layers_root)]
    return []


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="海报 3D 爆炸大片 · 图层智能映射、底边巡检与透明连通域切碎器")
    p.add_argument(
        "--layers-dir",
        type=str,
        default="",
        help="拆层素材根目录（如 ./layers，内含 poster_01..04/ 或单张海报的多张图层）",
    )
    p.add_argument(
        "--demo-from-flat",
        type=str,
        default="",
        help="本地预演兜底模式：输入扁平海报 PNG/JPG 目录或单张图片，自动粗拆层并输出 manifest",
    )
    p.add_argument(
        "--generate-selftest",
        type=str,
        default="",
        help="在指定目录生成合成多层透明测试海报（含 5 个独立贴纸）并执行拆层切碎",
    )
    p.add_argument(
        "--selftest-posters",
        type=int,
        default=1,
        help="配合 --generate-selftest 生成的海报张数（默认 1，设为 4 可预演完整 21.8s 四海报接力）",
    )
    p.add_argument(
        "--out-manifest",
        type=str,
        required=True,
        help="输出的 layers_manifest.json 路径",
    )
    p.add_argument(
        "--out-assets-dir",
        type=str,
        default="",
        help="切碎后的独立贴纸与标准化图层输出目录（默认在 manifest 同级 _prepared_layers/）",
    )
    p.add_argument("--width", type=int, default=DEFAULT_CANVAS_W, help="目标海报画布宽度 (默认 1080)")
    p.add_argument("--height", type=int, default=DEFAULT_CANVAS_H, help="目标海报画布高度 (默认 1350)")
    p.add_argument("--perspective", type=float, default=DEFAULT_PERSPECTIVE, help="3D 视锥透视距离 px (默认 1600)")
    p.add_argument("--alpha-threshold", type=int, default=32, help="连通域判定有效像素的 Alpha 阈值 (默认 32)")
    p.add_argument("--dilate-radius", type=int, default=0, help="连通域膨胀桥接半径 px (默认 0=精确零粘连分割)")
    p.add_argument("--min-area", type=int, default=160, help="过滤微小噪点的最小贴纸面积 px^2 (默认 160)")
    p.add_argument(
        "--split-layers",
        type=str,
        default="",
        help="额外强制执行连通域切碎的图层文件名（逗号分隔，如 L4_stickers.png,L3_badges.png）",
    )
    p.add_argument(
        "--no-heal-bottom",
        action="store_true",
        help="关闭背景层底边重复残条自动巡检修补",
    )
    return p


def main() -> int:
    args = build_arg_parser().parse_args()
    out_manifest = Path(args.out_manifest).resolve()
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    out_assets_dir = (
        Path(args.out_assets_dir).resolve()
        if args.out_assets_dir
        else (out_manifest.parent / "_prepared_layers")
    )
    out_assets_dir.mkdir(parents=True, exist_ok=True)

    mode = "formal_layers"
    working_layers_root: Optional[Path] = None

    if args.generate_selftest:
        mode = "synthetic_selftest"
        raw_dir = Path(args.generate_selftest).resolve()
        generate_synthetic_test_posters(
            raw_dir,
            poster_count=max(1, min(8, args.selftest_posters)),
            canvas_w=args.width,
            canvas_h=args.height,
        )
        working_layers_root = raw_dir

    elif args.demo_from_flat:
        mode = "demo_from_flat"
        flat_input = Path(args.demo_from_flat).resolve()
        staged_flat_layers = out_assets_dir / "_flat_decomposed_raw"
        if staged_flat_layers.exists():
            shutil.rmtree(staged_flat_layers)
        staged_flat_layers.mkdir(parents=True, exist_ok=True)

        flat_files: List[Path] = []
        if flat_input.is_file():
            flat_files = [flat_input]
        elif flat_input.is_dir():
            flat_files = sorted(
                [
                    f
                    for f in flat_input.iterdir()
                    if f.is_file()
                    and f.suffix.lower() in IMAGE_EXTS
                    and not f.name.startswith(".")
                ],
                key=natural_sort_key,
            )

        if flat_files:
            for idx, fp in enumerate(flat_files[:8]):
                p_id = f"poster_{idx + 1:02d}"
                decompose_flat_poster_to_layers(fp, staged_flat_layers / p_id, args.width, args.height)
        else:
            mode = "demo_synthetic_fallback"
            generate_synthetic_test_posters(
                staged_flat_layers,
                poster_count=4,
                canvas_w=args.width,
                canvas_h=args.height,
            )
        working_layers_root = staged_flat_layers

    elif args.layers_dir:
        working_layers_root = Path(args.layers_dir).resolve()
    else:
        raise SystemExit("请指定 --layers-dir、--demo-from-flat 或 --generate-selftest 之一")

    poster_dirs = discover_poster_dirs(working_layers_root)
    if not poster_dirs:
        raise SystemExit(f"未在 {working_layers_root} 下发现有效的海报图层目录（如 poster_01/*.png）")

    force_split_names = [s for s in args.split_layers.split(",") if s.strip()]
    posters_manifest: List[Dict[str, Any]] = []

    for idx, (raw_name, pdir) in enumerate(poster_dirs):
        poster_id = f"poster_{idx + 1:02d}"
        p_meta = process_poster_layers_dir(
            poster_id=poster_id,
            poster_dir=pdir,
            out_assets_dir=out_assets_dir,
            canvas_w=args.width,
            canvas_h=args.height,
            alpha_threshold=args.alpha_threshold,
            dilate_radius=args.dilate_radius,
            min_sticker_area=args.min_area,
            force_split_names=force_split_names,
            heal_bottom=not args.no_heal_bottom,
        )
        p_meta["originalFolderName"] = raw_name
        posters_manifest.append(p_meta)

    manifest = {
        "schemaVersion": "1.1.0",
        "generator": "poster-3d-explode/scripts/split_layers.py",
        "mode": mode,
        "canvas": {
            "width": args.width,
            "height": args.height,
            "perspective": args.perspective,
        },
        "posterCount": len(posters_manifest),
        "posters": posters_manifest,
    }

    out_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    total_layers = sum(p["layerCount"] for p in posters_manifest)
    total_stickers = sum(p["splitStickerCount"] for p in posters_manifest)
    healed_count = sum(1 for p in posters_manifest if p.get("bottomBarAutoHealed"))
    print(
        f"[split_layers] OK mode={mode} posters={len(posters_manifest)} "
        f"total_layers={total_layers} split_stickers={total_stickers} "
        f"bottom_healed={healed_count} -> {out_manifest}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
