---
name: poster-3d-explode
description: >
  零视频模型扣费、确定性 60fps 的「海报 3D 爆炸穿梭大片（Poster 3D Explode）」双路开源制作 Skill。
  默认主路接收拆好图层的海报文件夹（支持 Google Flow 网页端 Nano Banana 3 一键拆图层导出，或国内豆包抠主体+消除笔补背景），
  自动执行底边残边巡检修补、透明通道连通块切碎独立小贴纸、透视视锥深度反比对齐、60fps 五幕空间运镜（含前景主道具微距光学景深与多海报 3D 画廊横甩接力）
  及免版权 120 BPM Y2K 动感卡点节拍合成；进阶极客路可选搭配 gflow-cli 一行命令无头全自动拆层出片。
  触发词：「海报3D爆炸」「海报3D爆炸大片」「用海报3D爆炸Skill」「海报拆层3D动画」「3D拼贴海报大片」「poster 3d explode」「3d poster parallax」「magazine collage 3d」。
---

# 海报 3D 爆炸穿梭大片（Poster 3D Explode）全自动制作 Skill · v1.0

本 Skill 引导 AI Agent 将 **1～8 张平面潮流杂志/拼贴海报**（推荐 **4 张** 串联 `21.8 秒 · 1080×1350 @ 60fps` 黄金节奏），在不消耗任何 AI 视频生成积分、绝不把文字跑成乱码的前提下，通过纯本地确定性 3D 视锥引擎一键渲染为音画卡点的裸眼 3D 爆炸穿梭大片。

---

## 一、环境前置检查（首次执行前静默核对）

1. **`python3`**：仅需安装 `numpy` 与 `Pillow`（缺失时执行 `pip install numpy pillow`）；
2. **`node`（v18+，推荐 v20/v22）**：脚本使用 Node.js 原生内置模块驱动 CDP 逐帧渲染，**零 `npm install`、零 `node_modules`**；
3. **`ffmpeg` 与 `ffprobe`**：用于无损管道编码 `60fps H.264` 与 `-15 LUFS` 立体声卡点音轨混流；
4. **本地浏览器内核**：自动探测本机 Google Chrome / Chromium / Microsoft Edge / Playwright `chrome-headless-shell`（也可通过环境变量 `CHROME_PATH` 指定）。

> 路径约定：记本 Skill 所在目录为 `<SKILL_DIR>`，用户当前工作目录为 `<WORKDIR>`。所有构建临时文件默认落在输出视频同级的 `_build/` 下，保持 `<SKILL_DIR>` 干净只读。

---

## 二、快速冒烟自检（用户手头还没图时，约 1 分钟验证整套环境）

若用户想先看效果或检查本机渲染链路，直接运行内置合成多层海报自检（自动生成带精密对齐网格、人物主体、标题与 5 个独立彩色贴纸的测试层 + 120 BPM 卡点音乐）：

```bash
python3 "<SKILL_DIR>/scripts/run_pipeline.py" \
  --selftest \
  --out ./output/selftest_preview.mp4 \
  --bgm auto
```
> 提示：加 `--selftest-posters 4` 可直接生成一套完整的 `21.8 秒` 四海报 3D 画廊横甩接力演示大片！

---

## 三、默认主路（零门槛 · 所有人可用）：丢入拆层文件夹一键出片

### STEP 1：准备拆好图层的海报目录（Google Flow 网页端 / 豆包国产平替皆可）

引导用户准备 1～4 张平面海报（推荐带多个白边装饰贴纸的 Y2K 杂志拼贴海报，4 张接力视觉冲击力最强），任选一种零代码方式拆出图层：

- **首选路线（Google Flow 网页端 · Nano Banana 3 零视频积分）**：
  1. 打开 `https://flow.google.com` 上传原海报，点开 **Edit（图像编辑器）**；
  2. 点击 **Layer Decomposition / 提取图层** 一键拆层，直接把各层导出为**原始画布同尺寸**的透明底 PNG（背景层可为 PNG 或 JPG）；
  3. 若自动拆层把个别贴纸粘在人物上、或背景底边有轻微残影，可直接使用 `<SKILL_DIR>/粉丝跟做提示词/01_GoogleFlow拆图层提示词.txt` 中的中英双语精准提层词补提单层。
- **国内零门槛平替路线（豆包 + 醒图/Photopea）**：
  1. **背景层 `L0_bg.png`**：用豆包「AI 改图 / 消除笔」抹除人物、大字与全部贴纸，补全干净底纹；
  2. **主体层 `L2_subject.png`**：用豆包/醒图「智能抠人像」导出**不裁切画布原尺寸**的透明 PNG；
  3. **标题层 `L3_title_ui.png` 与前景贴纸层 `L4_front_stickers.png`**：用豆包纯绿幕提层或 Photopea 魔棒按原坐标分出透明 PNG（所有独立小贴纸只需放在同一张 `L4_front_stickers.png` 里，保持贴纸间透明间隙，引擎会自动把它们切成独立漂浮切片！）。

将导出的图层放入 `<WORKDIR>/layers/`（单张海报可直接放图层文件；多张海报按 `poster_01/` ～ `poster_04/` 分文件夹）：

```text
layers/
├── poster_01/
│   ├── L0_bg.png               # 纯背景层（也直接兼容 Flow 原始命名 layer_00_background.jpg）
│   ├── L1_back.png             # 可选：后景拍立得/衬纸层
│   ├── L2_subject.png          # 居中人物/核心主体层（也兼容 layer_01_fg1.png）
│   ├── L3_title_ui.png         # 顶部大字标题 + 底部条码 UI 层
│   └── L4_front_stickers.png   # 前景多贴纸层（自动按透明连通块切碎成独立漂浮贴纸！）
├── poster_02/ ...
├── poster_03/ ...
└── poster_04/ ...
```

> **唯一铁律**：导出的所有图层必须**保持与原海报 100% 相同的画布宽高（不要自动裁掉四周透明边）**，这样回贴 3D 视锥空间时才能实现 0 像素误差严丝合缝吸合！

### STEP 2：一行命令全自动巡检、切碎贴纸、配卡点音乐并渲染 60fps 成片

```bash
python3 "<SKILL_DIR>/scripts/run_pipeline.py" \
  --layers-dir ./layers \
  --out ./output/poster_3d_60fps.mp4 \
  --bgm auto
```

执行过程中，`run_pipeline.py` 会自动串联完成五大核心工序：
1. **智能层序识别 + 底边残边自动巡检（`split_layers.py`）**：
   - 即使文件是未改名的 `layer_00_background.jpg, layer_01_fg1.png...`，也会按空间 Alpha 分布自动归位「背景 / 主体 / 标题UI / 贴纸」，绝不会误把大标题切成碎字母；
   - 自动检测前景层是否已含通栏底边条码框且 `L0_bg` 底边是否残留深色重复横条，一旦发现自动镜像延展上方干净纹理并余弦羽化无缝修补，消除 3D 侧转双层底栏重影。
2. **透明通道连通块自动切碎**：
   - 对贴纸层执行 8-邻域连通域分割 + 3px 抗锯齿柔边互斥归属，把互不重叠的小贴纸切成独立 PNG 切片，赋予错落 Z 深度、呼吸相位与微倾角，并智能锁定中下方核心道具为 `heroProp`。
3. **免版权 120 BPM Y2K 卡点节拍合成（`synth_y2k_beat.py`）**：
   - 纯 Python + `numpy` 合成 48kHz 立体声 Fender Rhodes 电钢琴 + Funky Bass + 鼓组，并在 `0.80s` 爆炸瞬间（Sub-Drop）、`4.75s` 微距推近（水晶风铃）、`8.50s / 12.40s / 16.30s` 横甩接力（立体声扫掠 Whoosh + 落地 Pop）、`21.18s` 归正吸合（磁吸落锁和弦）精准打点。
4. **透视视锥深度反比对齐 + 60fps 五幕空间运镜（`render_poster_3d.mjs`）**：
   - 对深度 $z$ 的图层施加 $\text{scale}(z) = \frac{P - z}{P}$ 视锥反比补偿：正交 `0°` 时像素级 100% 还原静态平面海报；斜切扫掠（硬锁 `|rotY| ≤ 34.2°` 防露纸片薄边）瞬间爆出真 3D 视差与动态高度投影，微距段自动对后景施加光学景深虚化（DOF Bokeh）。
5. **响度校准无损混流**：
   - 自动按 `-15.0 LUFS` 恒定增益混流 AAC 192kbps 音轨，保留爆炸点动态瞬态，片尾 `0.8s` 自然余韵淡出。

### STEP 3：成片质检与交付

渲染完成后，可加 `--keyframes 0.0,1.5,5.8,21.6 --keyframes-dir ./output/qa_frames`（单张海报 8.5s 可用 `0.0,1.5,5.8,8.4`）或用 `ffmpeg` 抽帧快速核对 4 个关键点：
- `0.0s` 首帧：所有图层严丝合缝贴合，看起来完全像一张高清静态平面海报，零错位、零阴影溢出；
- `1.5s` 爆炸帧：约 `33°` 大角度斜切，人物、标题与切碎的独立小贴纸分出鲜明前后景深与柔和立体投影，底边无双层残影；
- `5.8s` 微距帧：镜头精准推近前景核心主道具（刀锋级锐利），后景人物与底板呈现自然光学柔焦虚化；
- 末帧定格：最后一张海报啪地吸合归正为超清平面海报，音乐余韵柔和收尾。

---

## 四、进阶彩蛋路：搭配 `gflow-cli` 一行命令无头全自动拆层出片

如果用户是已安装并登录 **`gflow-cli`**（Google Flow 命令行工具，需 Google AI 订阅账号）的极客玩家，无需手动打开网页导出图层——直接把原始扁平海报 `poster_01.png ~ poster_04.png` 放进 `./posters/`，一行命令全自动跑完「Nano Banana 3 云端无头拆层 → 智能层序映射 → 底边巡检 → 60fps 3D 爆炸合片」：

```bash
python3 "<SKILL_DIR>/scripts/run_pipeline.py" \
  --gflow-auto ./posters \
  --out ./output/poster_3d_60fps.mp4 \
  --bgm auto
```

- **可选参数**：支持透传 `--gflow-project <project_id>`、`--gflow-profile <profile>`、`--gflow-prompt "<自定义拆层引导词>"`。
- **零强制依赖保护**：如果用户本机未安装 `gflow`，脚本绝不会报晦涩崩溃栈，而是自动打印清晰的「Google Flow 网页拆层 / 豆包平替 / `--demo-from-flat` 本地预演」三选一引导。

---

## 五、常用个性化参数速查（换音乐 / 改节奏 / 改画幅 / 扁平预演）

| 用户需求 | 对应命令参数 |
| :--- | :--- |
| **换成用户自己的卡点音乐** | `--bgm ./my_music.mp3`（自动按 `-15 LUFS` 校准响度并在片尾 `0.8s` 柔和淡出） |
| **加快/放慢自动合成节拍速度** | `--bgm auto --bpm 128`（默认 `120` BPM） |
| **只要纯画面不要音乐（后期进剪映配乐）** | `--bgm none` |
| **改成 9:16 竖屏全屏或 3:4 小红书画幅** | `--width 1080 --height 1920` 或 `--width 1080 --height 1440`（默认 `1080×1350` 4:5 杂志画幅） |
| **开启 2 倍超采样极致锐度渲染** | `--dsf 2`（先按 2x 分辨率光栅化再 Lanczos 下采样回目标尺寸，文字边缘更锐利） |
| **还没拆图层，想拿单张/多张普通海报先预演** | `--demo-from-flat ./posters --out ./output/demo_preview.mp4` |
| **自定义成片总时长（秒）** | `--duration 12.0`（不传时按海报张数自动适配：1 张 8.5s、4 张 21.8s） |
| **强制把某个自定义图层也按连通块切碎** | `--split-layers L3_badges.png` |
