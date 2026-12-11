# Poster 3D Explode Skill (`poster-3d-explode`)

**零视频模型扣费 · 确定性 60fps · 像素级归正对齐的「海报 3D 爆炸穿梭大片」双路开源 Agent Skill（v1.0）**

无需把海报丢进 AI 视频模型抽盲盒（告别文字变乱码、人物五官崩坏、高昂视频积分消耗），只需把拆好图层的海报交给本 Skill，纯本地确定性 3D 视锥引擎即可自动完成**底边残边巡检修补、透明通道连通块切碎小贴纸、视锥深度反比对齐、五幕 60fps 空间运镜与免版权 120 BPM Y2K 卡点节拍合成**，一键直出 `1080×1350 @ 60fps` 裸眼 3D 杂志大片！

完美适配 **Antigravity / Codex / Claude Code / WorkBuddy / Cursor**，也可脱离 Agent 直接作为独立命令行工具运行。

---

## 核心特性（为什么不用 AI 图生视频，而用视锥代码引擎？）

1. **像素级死图伪装 & 丝滑吸合（Frustum Depth Scale Compensation）**  
   在透视距离 $P = 1600\text{px}$ 的 3D 空间里，深度为 $z$ 的图层会被透视投影放大 $\frac{P}{P - z}$ 倍。引擎对每一层围绕画布中心施加精确反比补偿 $\text{scale}(z) = \frac{P - z}{P}$：
   - 开头 `0.0–0.8s` 与片尾归正时（`rotX = 0, rotY = 0, camZ = 0`），所有图层 **0 像素误差**严丝合缝贴合，观众以为只是一张静态平面海报；
   - `0.8s` 重拍落下的瞬间，镜头以 `33.8°` 大偏航角弹性切入，层间真实深度差瞬间爆出剧烈裸眼 3D 视差与动态高度光学阴影（硬锁 `|rotY| ≤ 34.2°` 杜绝露纸片薄边穿帮）。
2. **透明通道连通块自动切碎（Alpha Connected Components Splitting）**  
   拆层工具单次通常只拆出 4～5 层，把手机、耳机、徽章、拍立得粘在同一张贴纸层上。`scripts/split_layers.py` 自动执行 8-邻域连通域分割与 3px 柔边互斥归属，把互不重叠的贴纸切成独立漂浮切片，自动赋予错落 Z 轴偏移、呼吸相位与微倾角，并智能锁定中下方核心道具为微距对焦主角（`heroProp`），推近时自动对后景人物与底板施加光学景深虚化（DOF Bokeh）。
3. **底边残边自动巡检（Duplicate Footer Bar Auto-Heal）**  
   针对拆层模型偶发在背景层底边残留深色条码框（与前景 UI 层底栏重叠产生 3D 侧转双层重影）的痛点，内置自动行扫描与镜像纹理余弦羽化修复，不污染原图即可自动擦净双层底边。
4. **免版权 120 BPM Y2K 卡点节拍合成（`synth_y2k_beat.py`）**  
   100% 纯 Python + `numpy` 程序化生成 48kHz 立体声 Fender Rhodes 电钢琴 + Funky Bass + UKG/House 鼓组，并在 `0.80s` 爆炸 Sub-Drop、`4.75s` 微距风铃、`8.50s / 12.40s / 16.30s` 四海报横甩接力 Whoosh+Pop、`21.18s` 磁吸落锁处毫秒级咬合，`-15 LUFS` 响度直出，全平台发布零版权风险。

---

## 目录结构

```text
poster-3d-explode-skill/
├── SKILL.md                                        # Agent 自动加载的双路标准执行规程
├── README.md                                       # GitHub 开源仓库说明文档
├── 先读我.md                                        # 零代码新手 3 分钟安装与上手指南
├── LICENSE                                         # MIT 开源协议 (Awei AI Workshop)
├── scripts/
│   ├── run_pipeline.py                             # 双路一键总控入口（含 --layers-dir / --gflow-auto / --selftest）
│   ├── split_layers.py                             # 智能层序映射 + 底边残边自动巡检 + 透明连通块切碎贴纸
│   ├── render_poster_3d.mjs                        # 零 npm 依赖 CDP 无头 60fps 3D 视锥渲染器 + 音轨混流
│   └── synth_y2k_beat.py                           # 免版权 120 BPM Y2K City-Pop / Future-Funk 卡点音乐合成器
└── 粉丝跟做提示词/
    ├── 00_把日常自拍变成Y2K杂志海报提示词.txt       # 把日常自拍/商品图一键改成带清晰白边贴纸的 Y2K 杂志海报
    ├── 01_GoogleFlow拆图层提示词.txt                # 中英双语精准提层词 + 豆包国产平替拆层话术
    ├── 02_一句话装Skill并合成60帧大片.txt            # 复制即用的 AI 唤醒与一键合片提示词
    └── 03_自定义节奏与换音乐微调.txt                 # 换自有音乐、改 BPM、改画幅比例微调提示词
```

---

## 3 步快速开始（Quick Start）

### 第 1 步：确认基础环境（零 `npm install`）

需本机已安装：
- **Python 3.9+**（安装图像与数值计算库：`pip install numpy pillow`）
- **Node.js 18+**（推荐 v20 / v22，仅用内置标准库，无需安装任何 npm 包）
- **FFmpeg**（命令行可执行 `ffmpeg` 与 `ffprobe`）
- **Chrome / Chromium / Edge**（自动识别 macOS / Windows / Linux 常见安装路径及 Playwright 缓存；也可设 `CHROME_PATH`）

先跑一条 **约 1 分钟零素材冒烟自检** 验证整套管线：

```bash
python3 scripts/run_pipeline.py --selftest --out ./output/selftest_preview.mp4
```

### 第 2 步：把海报拆成透明图层放进 `./layers`

在 [Google Flow (`flow.google.com`)](https://flow.google.com) 的 **Nano Banana 3 图像编辑器**中点 **Layer Decomposition（一键提取图层）**（或使用国内 **豆包抠主体 + 消除笔补背景**，详见 `粉丝跟做提示词/01_GoogleFlow拆图层提示词.txt`），保持原始画布尺寸不裁切，按如下目录放入 `./layers/`（推荐 4 张海报串联 21.8 秒完整画廊横甩接力，1～8 张均可自适应）：

```text
layers/
├── poster_01/
│   ├── L0_bg.png               # 纯背景层（也直接支持 Flow 原生 layer_00_background.jpg）
│   ├── L2_subject.png          # 居中人物/核心主体层
│   ├── L3_title_ui.png         # 顶部大字标题 + 底部信息栏 UI 层
│   └── L4_front_stickers.png   # 前景装饰贴纸层（多个互不相连的贴纸会自动切碎独立起飞！）
├── poster_02/ ...
├── poster_03/ ...
└── poster_04/ ...
```

### 第 3 步：一行命令合成 60fps 裸眼 3D 爆炸大片

```bash
python3 scripts/run_pipeline.py \
  --layers-dir ./layers \
  --out ./output/poster_3d_60fps.mp4 \
  --bgm auto
```

作为 Agent Skill 安装也很简单：将整个文件夹复制到 `~/.gemini/antigravity/skills/poster-3d-explode`、`~/.codex/skills/poster-3d-explode`、`~/.claude/skills/poster-3d-explode` 或项目 `.agents/skills/poster-3d-explode`，然后直接对 AI 说：**「用海报3D爆炸 Skill 把 layers 里的海报做成 60 帧大片」** 即可。

---

## 常见 3 个坑排雷（避开这 3 点一次稳过）

1. **坑 ①：抠图软件自动把四周透明区域裁掉了，导致拼回去人物/贴纸错位变大**  
   - **原因**：部分手机修图工具导出透明 PNG 时会默认「紧贴主体裁切画布」，丢失了该元素在整张海报里的原始坐标。  
   - **排雷**：导出每一层时**务必保持与原海报一模一样的画布宽高**（例如原图是 `1536×2048`，每一层透明 PNG 也必须是 `1536×2048`），引擎会自动提取精确包围盒并在 `0.0s` 实现 0 像素误差贴合。
2. **坑 ②：海报底边有一条深色条形码底栏，3D 侧转时出现「一前一后两条底栏」重影**  
   - **原因**：前景 `L3_title_ui` 提走了底栏，但背景 `L0_bg` 没擦干净还留着一条底栏残影。  
   - **排雷**：`split_layers.py` 已内置**底边残边自动巡检**，发现前景与背景同时存在通栏底条时会自动镜像修补背景底边；若背景中央还有人物大面积残影，直接复制 `01_GoogleFlow拆图层提示词.txt` 第一条 `L0_bg` 补底提示词跑一张干净底板替换即可。
3. **坑 ③：前景好几个小贴纸像一块铁板一样粘在一起飞，没有错落漂浮感**  
   - **原因**：原海报排版时两个贴纸的白边互相叠压连成了一个连通块。  
   - **排雷**：生海报或排贴纸时，让各个白边贴纸之间**留出至少 3～5 像素的透明间隙**（或拆成 `L3b_side_stickers.png` 与 `L4_front_stickers.png` 两层），连通块算法就能把每张小贴纸单独切开、错落呼吸漂浮！

---

## 进阶：搭配 `gflow-cli` 一行命令无头全自动拆层

如果你是终端极客玩家，本机已配置好可选的 `gflow` 命令行工具（Google Flow CLI，需有效 Google AI 订阅会话），连网页都不用开——直接把 4 张扁平海报原图放进 `./posters/`，执行 `--gflow-auto`：

```bash
python3 scripts/run_pipeline.py \
  --gflow-auto ./posters \
  --out ./output/poster_3d_60fps.mp4 \
  --bgm auto
```

引擎会自动完成：
1. 检测本机 `gflow` 可执行程序（若未安装则友好提示改用网页拆层，**零强制依赖**）；
2. 顺序调用 `gflow image layers` 无头提取全画布透明图层（消耗 `0` Veo 视频积分）；
3. 基于空间 Alpha 覆盖率几何特征（全幅不透明底板 / 中心高占比人像 / 顶部横幅标题 UI / 四周散落贴纸）智能映射为标准 `L0_bg` ～ `L4_front_stickers`，彻底解决自动拆层层序随机漂移问题；
4. 无缝接力底边巡检、贴纸切碎、120 BPM 卡点配乐与 60fps 渲染输出。

---

## 开源协议

MIT License © 2026 Awei AI Workshop
