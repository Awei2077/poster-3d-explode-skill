#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
run_pipeline.py — 海报 3D 爆炸穿梭大片 · 双路兼容一键总控入口 (v1.1)

串联流程：
  [可选 Step 0] --gflow-auto: 自动检测本机 gflow-cli，无头调用 Nano Banana 3 一键拆图层并智能映射标准层名
  [Step 1]      split_layers.py: 底边残边自动巡检 + 透明通道连通块切碎小贴纸 -> layers_manifest.json
  [Step 2]      synth_y2k_beat.py: 程序化合成免版权 120 BPM Y2K City-Pop/Future-Funk 动感卡点节拍
  [Step 3]      render_poster_3d.mjs: 视锥深度反比对齐 + 五幕 60fps 空间运镜 + -15 LUFS 混流 -> MP4

支持四种输入模式：
  1. 默认主路（零门槛 · 所有人可用）：--layers-dir <拆好图层的文件夹>（支持 Google Flow 网页拆层导出 / 豆包抠图补底）
  2. 进阶极客全自动路：--gflow-auto <原始扁平海报文件夹或单图>（自动检测 gflow CLI 顺序拆层并接力合片）
  3. 扁平海报快速预演路：--demo-from-flat <扁平海报文件夹或单图>（无需拆层，本地粗拆预演空间运镜）
  4. 零素材冒烟自检路：--selftest（纯代码生成含 5 个独立贴纸的多层测试海报并输出 60fps 样片）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, List, Optional

SCRIPTS_DIR = Path(__file__).resolve().parent
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp")


def check_python_imaging_deps() -> None:
    missing = []
    try:
        import numpy  # noqa: F401
    except ImportError:
        missing.append("numpy")
    try:
        import PIL  # noqa: F401
    except ImportError:
        missing.append("pillow")
    if missing:
        pkgs = " ".join(missing)
        raise SystemExit(
            f"[环境提示] 当前 Python ({sys.executable}) 缺少图像处理依赖: {', '.join(missing)}\n"
            f"请先执行以下命令安装后再运行：\n"
            f"  {sys.executable} -m pip install {pkgs}"
        )


def natural_sort_key(p: Path) -> List[Any]:
    parts = re.split(r"(\d+)", p.name.lower())
    return [int(x) if x.isdigit() else x for x in parts]


def resolve_gflow_binary() -> Optional[str]:
    """检测本机是否安装了可选的 gflow-cli（零硬编码用户名，兼容 PATH 与 ~/.local/bin）。"""
    env_bin = os.environ.get("GFLOW_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    found = shutil.which("gflow")
    if found:
        return found
    candidates = [
        Path.home() / ".local" / "bin" / "gflow",
        Path.home() / "bin" / "gflow",
    ]
    if sys.platform == "win32":
        candidates.append(Path.home() / ".local" / "bin" / "gflow.exe")
    for c in candidates:
        if c.is_file():
            return str(c)
    return None


def map_raw_gflow_layers_to_standard(raw_dir: Path, dst_poster_dir: Path) -> List[Path]:
    """
    将 `gflow image layers` 输出的原始图层 (layer_00_background.jpg, layer_01_fg1.png...)
    按 Alpha 空间几何分布智能映射并标准化保存为 L0_bg.png / L2_subject.png / L3_title_ui.png / L4_front_stickers.png。
    """
    import numpy as np
    from PIL import Image

    raw_files = sorted(
        [
            f
            for f in raw_dir.iterdir()
            if f.is_file() and f.suffix.lower() in IMAGE_EXTS and not f.name.startswith(".")
        ],
        key=natural_sort_key,
    )
    if not raw_files:
        raise RuntimeError(f"gflow 拆层输出目录为空: {raw_dir}")

    if dst_poster_dir.exists():
        shutil.rmtree(dst_poster_dir)
    dst_poster_dir.mkdir(parents=True, exist_ok=True)

    # 加载各层 Alpha 统计，智能分拣角色
    entries = []
    for idx, fp in enumerate(raw_files):
        with Image.open(fp) as im:
            rgba = im.convert("RGBA")
            arr = np.array(rgba, dtype=np.uint8)
        alpha = arr[:, :, 3]
        h, w = alpha.shape
        solid = alpha > 32
        opaque_cov = float((alpha >= 248).mean())
        cov = float(solid.mean())
        top_cov = float(solid[: int(h * 0.24), :].mean())
        mid_center_cov = float(
            solid[int(h * 0.25) : int(h * 0.85), int(w * 0.25) : int(w * 0.75)].mean()
        )
        bot_cov = float(solid[int(h * 0.92) :, :].mean())
        entries.append(
            {
                "idx": idx,
                "path": fp,
                "arr": arr,
                "opaque_cov": opaque_cov,
                "cov": cov,
                "top_cov": top_cov,
                "mid_center_cov": mid_center_cov,
                "bot_cov": bot_cov,
            }
        )

    remaining = list(range(len(entries)))
    written: List[Path] = []

    # 1. L0_bg.png
    bg_cands = [
        i
        for i in remaining
        if "background" in entries[i]["path"].stem.lower()
        or entries[i]["opaque_cov"] >= 0.96
        or (i == 0 and entries[i]["cov"] >= 0.90)
    ]
    if bg_cands:
        bi = bg_cands[0]
        out_p = dst_poster_dir / "L0_bg.png"
        Image.fromarray(entries[bi]["arr"], mode="RGBA").save(out_p)
        written.append(out_p)
        remaining.remove(bi)

    # 2. L2_subject.png
    subj_cands = [
        i for i in remaining if entries[i]["mid_center_cov"] >= 0.42 and entries[i]["cov"] >= 0.18
    ]
    if subj_cands:
        si = max(subj_cands, key=lambda i: entries[i]["mid_center_cov"])
        out_p = dst_poster_dir / "L2_subject.png"
        Image.fromarray(entries[si]["arr"], mode="RGBA").save(out_p)
        written.append(out_p)
        remaining.remove(si)

    # 3. L3_title_ui.png
    title_cands = [
        i
        for i in remaining
        if entries[i]["top_cov"] >= 0.25 and entries[i]["mid_center_cov"] <= 0.22
    ]
    if title_cands:
        ti = max(title_cands, key=lambda i: entries[i]["top_cov"] + 0.25 * entries[i]["bot_cov"])
        out_p = dst_poster_dir / "L3_title_ui.png"
        Image.fromarray(entries[ti]["arr"], mode="RGBA").save(out_p)
        written.append(out_p)
        remaining.remove(ti)

    # 4. 其余前景贴纸层 -> L3b_side_stickers.png / L4_front_stickers.png
    for rank, ri in enumerate(remaining):
        if len(remaining) == 1:
            name = "L4_front_stickers.png"
        elif rank == len(remaining) - 1:
            name = "L4_front_stickers.png"
        elif rank == 0:
            name = "L3b_side_stickers.png"
        else:
            name = f"L3c_extra_stickers_{rank:02d}.png"
        out_p = dst_poster_dir / name
        Image.fromarray(entries[ri]["arr"], mode="RGBA").save(out_p)
        written.append(out_p)

    return written


def run_gflow_auto_decompose(
    posters_input: Path,
    staged_layers_root: Path,
    gflow_project: str = "",
    gflow_profile: str = "",
    gflow_prompt: str = "",
) -> Path:
    """检测本机 gflow-cli 并顺序执行无头拆层 + 智能层序映射。"""
    gflow_bin = resolve_gflow_binary()
    if not gflow_bin:
        print(
            "\n[提示] 本机未检测到 `gflow` 命令行工具（`gflow-cli` 属于可选极客彩蛋，非强制依赖）。\n"
            "你可以任选以下零门槛方式继续：\n"
            "  方式 A（推荐 · 网页一键拆层）：打开 https://flow.google.com 使用 Nano Banana 3 图像编辑器的拆图层功能，\n"
            "          或使用国内「豆包抠图 + 消除笔补背景」，将导出图层放入 ./layers/poster_01..04/，\n"
            "          然后运行：python3 scripts/run_pipeline.py --layers-dir ./layers --out ./output/poster_3d_60fps.mp4\n"
            "  方式 B（无拆层快速预演）：直接用扁平海报预演空间运镜：\n"
            f"          python3 scripts/run_pipeline.py --demo-from-flat \"{posters_input}\" --out ./output/demo_preview.mp4\n",
            file=sys.stderr,
        )
        raise SystemExit(2)

    if not posters_input.exists():
        raise SystemExit(f"找不到 --gflow-auto 指定的海报路径: {posters_input}")

    poster_files: List[Path] = []
    if posters_input.is_file():
        poster_files = [posters_input]
    elif posters_input.is_dir():
        poster_files = sorted(
            [
                f
                for f in posters_input.iterdir()
                if f.is_file() and f.suffix.lower() in IMAGE_EXTS and not f.name.startswith(".")
            ],
            key=natural_sort_key,
        )
    if not poster_files:
        raise SystemExit(f"未在 {posters_input} 中找到任何 PNG/JPG/WebP 海报原图")

    staged_layers_root.mkdir(parents=True, exist_ok=True)
    raw_root = staged_layers_root / "_gflow_raw"
    raw_root.mkdir(parents=True, exist_ok=True)

    print(f"==> [0/3] 检测到 gflow ({gflow_bin})，开始对 {len(poster_files)} 张海报执行 Nano Banana 3 全自动拆层...")
    for idx, pfile in enumerate(poster_files):
        poster_id = f"poster_{idx + 1:02d}"
        raw_dir = raw_root / poster_id
        if raw_dir.exists():
            shutil.rmtree(raw_dir)
        raw_dir.mkdir(parents=True, exist_ok=True)

        cmd = [gflow_bin, "image", "layers", str(pfile), "--out-dir", str(raw_dir)]
        if gflow_project:
            cmd.extend(["--project", gflow_project])
        if gflow_profile:
            cmd.extend(["--profile", gflow_profile])
        if gflow_prompt:
            cmd.extend(["--prompt", gflow_prompt])

        print(f"    -> [{idx + 1}/{len(poster_files)}] gflow image layers {pfile.name} ...")
        subprocess.run(cmd, check=True)
        mapped = map_raw_gflow_layers_to_standard(raw_dir, staged_layers_root / poster_id)
        mapped_names = ", ".join(m.name for m in mapped)
        print(f"       智能层序映射完成: {poster_id} -> [{mapped_names}]")

    return staged_layers_root


def auto_detect_layers_dir(cwd: Path) -> Optional[Path]:
    for candidate_name in ("layers", "02_layers", "02_NanoBanana3拆层素材"):
        cand = cwd / candidate_name
        if cand.is_dir():
            return cand
    return None


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="海报 3D 爆炸穿梭大片 · 双路兼容一键总控入口")
    p.add_argument(
        "--layers-dir",
        type=str,
        default="",
        help="【默认主路】已拆好图层的目录（支持 Google Flow 网页拆层导出 / 豆包抠图补底，内含 poster_01..04/）",
    )
    p.add_argument(
        "--gflow-auto",
        type=str,
        default="",
        help="【进阶极客路】输入原始扁平海报目录或单图，自动检测本机 gflow-cli 无头拆层并智能映射接力渲染",
    )
    p.add_argument("--gflow-project", type=str, default="", help="可选：传给 gflow image layers 的 --project ID")
    p.add_argument("--gflow-profile", type=str, default="", help="可选：传给 gflow image layers 的 --profile 名称")
    p.add_argument("--gflow-prompt", type=str, default="", help="可选：传给 gflow image layers 的拆层提示词")
    p.add_argument(
        "--demo-from-flat",
        type=str,
        default="",
        help="【预演兜底路】输入扁平海报目录或单张海报路径，本地自动粗拆层并预演 3D 空间运镜",
    )
    p.add_argument(
        "--selftest",
        action="store_true",
        help="【冒烟自检路】零外部素材自动生成含 5 个独立贴纸的多层测试海报并渲染 60fps 样片",
    )
    p.add_argument(
        "--selftest-posters",
        type=int,
        default=1,
        help="配合 --selftest 生成的海报数量（默认 1 张跑 4s 冒烟；传 4 可跑完整 21.8s 四海报接力）",
    )
    p.add_argument(
        "--out",
        type=str,
        default="",
        help="输出 MP4 视频路径（默认输出到当前目录 ./output/poster_3d_60fps.mp4）",
    )
    p.add_argument(
        "--build-dir",
        type=str,
        default="",
        help="中间构建缓存目录（默认位于输出视频同级的 _build/ 下，保持 Skill 目录干净只读）",
    )
    p.add_argument(
        "--manifest",
        type=str,
        default="",
        help="中间产物 layers_manifest.json 输出路径",
    )
    p.add_argument("--width", type=int, default=1080, help="输出视频宽度 (默认 1080)")
    p.add_argument("--height", type=int, default=1350, help="输出视频高度 (默认 1350)")
    p.add_argument("--fps", type=int, default=60, help="输出视频帧率 (默认 60)")
    p.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="强制覆盖总时长秒数（0 表示自动：4张=21.8s，单张=8.5s，--selftest 单张=4.0s）",
    )
    p.add_argument("--dsf", type=int, default=1, help="渲染超采样倍率 1 或 2 (默认 1)")
    p.add_argument(
        "--compare",
        type=str,
        default="",
        help="可选：传入参考对标 MP4 路径，额外输出 1920x1080 左右并排对比视频",
    )
    p.add_argument(
        "--compare-out",
        type=str,
        default="",
        help="可选：并排对比视频输出路径",
    )
    p.add_argument(
        "--keyframes",
        type=str,
        default="",
        help="可选：顺带导出的精确时码 PNG 静帧（逗号分隔，如 0.0,1.5,2.8）",
    )
    p.add_argument(
        "--keyframes-dir",
        type=str,
        default="",
        help="可选：静帧保存目录",
    )
    p.add_argument(
        "--split-layers",
        type=str,
        default="",
        help="额外强制执行透明连通块切碎的图层文件名（逗号分隔）",
    )
    p.add_argument(
        "--no-heal-bottom",
        action="store_true",
        help="关闭背景层底边重复残条自动巡检修补",
    )
    p.add_argument(
        "--bgm",
        type=str,
        default="auto",
        help="配乐模式：默认 'auto' 自动合成免版权 120BPM Y2K 电子节拍并精准卡点混流；传自定义 WAV/MP3 路径可换音乐；传 'none' 输出纯画面静音版",
    )
    p.add_argument(
        "--bpm",
        type=float,
        default=120.0,
        help="配合 --bgm auto 的节拍 BPM（默认 120）",
    )
    return p.parse_args()


def main() -> int:
    args = parse_args()
    cwd = Path.cwd()

    # 若指定 --gflow-auto 但未装 gflow，无需先卡在其他依赖上，第一时间输出友好网页拆层指引
    if args.gflow_auto and not resolve_gflow_binary():
        run_gflow_auto_decompose(Path(args.gflow_auto), cwd)

    check_python_imaging_deps()
    if not shutil.which("ffmpeg"):
        raise SystemExit("[环境提示] 未在 PATH 中检测到 ffmpeg，请先安装 FFmpeg（例如 macOS: brew install ffmpeg）")

    split_script = SCRIPTS_DIR / "split_layers.py"
    synth_bgm_script = SCRIPTS_DIR / "synth_y2k_beat.py"
    render_script = SCRIPTS_DIR / "render_poster_3d.mjs"

    default_out_name = "selftest_preview.mp4" if args.selftest else "poster_3d_60fps.mp4"
    out_video = Path(args.out).resolve() if args.out else (cwd / "output" / default_out_name).resolve()
    out_video.parent.mkdir(parents=True, exist_ok=True)

    build_dir = Path(args.build_dir).resolve() if args.build_dir else (out_video.parent / "_build")
    build_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = Path(args.manifest).resolve() if args.manifest else (build_dir / "layers_manifest.json")
    assets_dir = manifest_path.parent / "_prepared_layers"

    if args.selftest:
        duration = args.duration if args.duration > 0 else (21.8 if args.selftest_posters >= 4 else 4.0)
        selftest_raw_dir = build_dir / "_selftest_raw_layers"
        split_cmd = [
            sys.executable,
            str(split_script),
            "--generate-selftest",
            str(selftest_raw_dir),
            "--selftest-posters",
            str(args.selftest_posters),
            "--out-manifest",
            str(manifest_path),
            "--out-assets-dir",
            str(assets_dir),
            "--width",
            str(args.width),
            "--height",
            str(args.height),
        ]
    elif args.gflow_auto:
        duration = args.duration
        staged_gflow_layers = run_gflow_auto_decompose(
            posters_input=Path(args.gflow_auto).resolve(),
            staged_layers_root=build_dir / "_gflow_layers",
            gflow_project=args.gflow_project,
            gflow_profile=args.gflow_profile,
            gflow_prompt=args.gflow_prompt,
        )
        split_cmd = [
            sys.executable,
            str(split_script),
            "--layers-dir",
            str(staged_gflow_layers),
            "--out-manifest",
            str(manifest_path),
            "--out-assets-dir",
            str(assets_dir),
            "--width",
            str(args.width),
            "--height",
            str(args.height),
        ]
    elif args.demo_from_flat:
        duration = args.duration
        split_cmd = [
            sys.executable,
            str(split_script),
            "--demo-from-flat",
            str(Path(args.demo_from_flat).resolve()),
            "--out-manifest",
            str(manifest_path),
            "--out-assets-dir",
            str(assets_dir),
            "--width",
            str(args.width),
            "--height",
            str(args.height),
        ]
    else:
        if args.layers_dir:
            layers_dir = Path(args.layers_dir).resolve()
        else:
            detected = auto_detect_layers_dir(cwd)
            if not detected:
                raise SystemExit(
                    "未指定输入参数，且在当前目录未检测到 ./layers 拆层文件夹。\n"
                    "快速用法：\n"
                    "  1. 已有拆好的图层：python3 scripts/run_pipeline.py --layers-dir ./layers --out ./output/poster_3d_60fps.mp4\n"
                    "  2. 无素材一键冒烟自检：python3 scripts/run_pipeline.py --selftest --out ./output/selftest_preview.mp4\n"
                    "  3. 扁平海报快速预演：python3 scripts/run_pipeline.py --demo-from-flat ./posters --out ./output/demo.mp4\n"
                    "  4. 极客 gflow 自动拆层：python3 scripts/run_pipeline.py --gflow-auto ./posters --out ./output/poster_3d_60fps.mp4"
                )
            layers_dir = detected
        duration = args.duration
        split_cmd = [
            sys.executable,
            str(split_script),
            "--layers-dir",
            str(layers_dir),
            "--out-manifest",
            str(manifest_path),
            "--out-assets-dir",
            str(assets_dir),
            "--width",
            str(args.width),
            "--height",
            str(args.height),
        ]

    if args.split_layers:
        split_cmd.extend(["--split-layers", args.split_layers])
    if args.no_heal_bottom:
        split_cmd.append("--no-heal-bottom")

    print("==> [1/3] 运行底边巡检、图层智能映射与透明连通块切碎 (split_layers.py)...")
    subprocess.run(split_cmd, check=True)

    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    poster_count = max(1, int(manifest_data.get("posterCount") or len(manifest_data.get("posters") or [])))
    effective_dur = (
        duration
        if duration > 0
        else (21.8 if poster_count >= 4 else (8.5 if poster_count == 1 else poster_count * 5.5))
    )

    bgm_arg = args.bgm.strip()
    resolved_bgm_path = ""
    if bgm_arg and bgm_arg.lower() not in ("none", "off", "silent", "false"):
        if bgm_arg.lower() == "auto":
            auto_wav = build_dir / f"y2k_beat_{int(round(args.bpm))}bpm_{effective_dur:.1f}s.wav"
            print(
                f"==> [2/3] 自动合成免版权 {args.bpm:.0f} BPM Y2K City-Pop/Future-Funk 卡点节拍 (synth_y2k_beat.py)..."
            )
            subprocess.run(
                [
                    sys.executable,
                    str(synth_bgm_script),
                    "--out",
                    str(auto_wav),
                    "--duration",
                    f"{effective_dur:.3f}",
                    "--bpm",
                    f"{args.bpm:.2f}",
                    "--posters",
                    str(poster_count),
                ],
                check=True,
            )
            resolved_bgm_path = str(auto_wav)
        else:
            cand = Path(bgm_arg).resolve()
            if not cand.exists():
                raise SystemExit(f"找不到 --bgm 指定的音频文件: {cand}")
            resolved_bgm_path = str(cand)
    else:
        print("==> [2/3] 已设为静音模式（输出无音轨纯画面版本；传 --bgm auto 可自动合成卡点节拍）")

    node_bin = shutil.which("node")
    if not node_bin:
        raise SystemExit("未在 PATH 中找到 node 可执行文件，请先安装 Node.js (v18+)")

    render_cmd = [
        node_bin,
        str(render_script),
        "--manifest",
        str(manifest_path),
        "--out",
        str(out_video),
        "--fps",
        str(args.fps),
        "--width",
        str(args.width),
        "--height",
        str(args.height),
        "--dsf",
        str(args.dsf),
    ]
    if duration > 0:
        render_cmd.extend(["--duration", str(duration)])
    if resolved_bgm_path:
        render_cmd.extend(["--bgm", resolved_bgm_path])
    if args.compare:
        render_cmd.extend(["--compare", str(Path(args.compare).resolve())])
    if args.compare_out:
        render_cmd.extend(["--compare-out", str(Path(args.compare_out).resolve())])
    if args.keyframes:
        render_cmd.extend(["--keyframes", args.keyframes])
    if args.keyframes_dir:
        render_cmd.extend(["--keyframes-dir", str(Path(args.keyframes_dir).resolve())])

    print("==> [3/3] 运行确定性 60fps 3D 视锥空间渲染与音画混流 (render_poster_3d.mjs)...")
    subprocess.run(render_cmd, check=True)

    print(f"==> [ALL DONE] 60fps 海报 3D 爆炸大片已输出: {out_video}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
