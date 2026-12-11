#!/usr/bin/env node
/**
 * render_poster_3d.mjs — 海报 3D 爆炸穿梭大片 · 确定性 60fps 零扣费无头渲染器 (v1.1)
 *
 * 架构亮点：
 * 1. 零外部 npm 依赖：纯 Node.js 原生 http + WebSocket + child_process + fs，
 *    自动发现跨平台 Chrome / Chromium / Edge / Playwright 无头浏览器，通过 CDP 逐帧捕获直喂 ffmpeg libx264 60fps 编码。
 * 2. 核心数学铁律 (Frustum Depth Scale Compensation)：
 *    图层在 Z 轴偏移 z 时，围绕画布中心 (W/2, H/2) 自动施加反比缩放补偿：
 *      scale = (P - z) / P
 *    确保当摄像机归正 (rotX=0, rotY=0, camX=posterX, camY=0, camZ=0) 时，
 *    所有切碎图层在屏幕投影上 100% 像素级对齐原平面海报；斜切偏航瞬间爆出真 3D 透视视差！
 * 3. 五幕空间运镜（自适应 1～8 张海报；4 张默认 21.8s @ 60fps, 1080x1350）：
 *    - 阶段 A: 正交平面静止伪装帧（0° 倾角，Z 层精确反比补偿，100% 静态平面错觉）
 *    - 阶段 B: 弹性缓动爆发（Y 轴 -33°~+34°，硬锁 |rotY|<=35° 防露纸片薄边），独立切碎贴纸错落悬浮呼吸 + 动态光学投影
 *    - 阶段 C: 微距推近前景主道具 (heroProp)，动态光学景深虚化 (DOF Bokeh) 柔化后景人物与底板
 *    - 阶段 D: 多海报 3D 虚拟画廊疾速缓动横甩接力 (Whip-Pan Relay) 无缝穿梭
 *    - 阶段 E: 末张海报顺滑归正，所有图层啪地吸合定格成超清锐利平面海报
 * 4. 跨平台进程组强清，绝不残留任何后台无头浏览器进程。
 */

import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { spawn, spawnSync } from "node:child_process";

const DEFAULT_WIDTH = 1080;
const DEFAULT_HEIGHT = 1350;
const DEFAULT_FPS = 60;
const FRAME_TIMEOUT_MS = 30000;
const ORPHAN_PREFIX = "poster3d_headless_";

function isExecutableFile(p) {
  if (!p) return false;
  try {
    return fs.existsSync(p) && fs.statSync(p).isFile();
  } catch {
    return false;
  }
}

function findInCommandPath(names) {
  const checker = process.platform === "win32" ? "where" : "which";
  for (const name of names) {
    try {
      const res = spawnSync(checker, [name], { stdio: ["ignore", "pipe", "ignore"] });
      if (res.status === 0) {
        const lines = String(res.stdout || "")
          .split(/\r?\n/)
          .map((s) => s.trim())
          .filter(Boolean);
        for (const line of lines) {
          if (isExecutableFile(line)) return line;
        }
      }
    } catch {}
  }
  return "";
}

function scanBrowserCacheDirs(baseDir, maxDepth = 4) {
  const hits = [];
  const targetNames = new Set(
    process.platform === "win32"
      ? ["chrome-headless-shell.exe", "headless_shell.exe", "chrome.exe"]
      : ["chrome-headless-shell", "headless_shell", "Chromium", "Google Chrome", "chrome"]
  );

  function walk(dir, depth) {
    if (depth > maxDepth || !dir) return;
    let entries = [];
    try {
      entries = fs.readdirSync(dir, { withFileTypes: true });
    } catch {
      return;
    }
    // 优先新版本号目录
    entries.sort((a, b) => b.name.localeCompare(a.name));
    for (const ent of entries) {
      const full = path.join(dir, ent.name);
      if (ent.isFile() && targetNames.has(ent.name)) {
        hits.push(full);
      } else if (ent.isDirectory() && !ent.name.startsWith(".")) {
        walk(full, depth + 1);
      }
    }
  }

  walk(baseDir, 0);
  return hits;
}

function resolveHeadlessBrowser() {
  const home = os.homedir();
  const envCandidates = [
    process.env.CHROME_PATH,
    process.env.CHROME_HEADLESS_BIN,
    process.env.PUPPETEER_EXECUTABLE_PATH,
    process.env.BROWSER_PATH,
  ].filter(Boolean);

  for (const bin of envCandidates) {
    if (isExecutableFile(bin)) return bin;
  }

  // 1. 扫描 Playwright / Puppeteer / Remotion 常见本地浏览器缓存（优先 chrome-headless-shell 零弹窗零闪烁）
  const cacheRoots = [
    path.join(process.cwd(), ".remotion"),
    path.join(home, "Library", "Caches", "ms-playwright"),
    path.join(home, ".cache", "ms-playwright"),
    process.env.PLAYWRIGHT_BROWSERS_PATH || "",
    process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, "ms-playwright") : "",
    path.join(home, ".cache", "puppeteer"),
    path.join(home, ".local", "share", "chrome-headless-shell"),
  ].filter(Boolean);

  const cacheHits = [];
  for (const root of cacheRoots) {
    cacheHits.push(...scanBrowserCacheDirs(root, 5));
  }
  // 优先选用 headless-shell，再选常规 Chromium/Chrome
  const headlessHit = cacheHits.find((p) => path.basename(p).includes("headless"));
  if (headlessHit) return headlessHit;

  // 2. PATH 中的可执行浏览器
  const pathBin = findInCommandPath([
    "chrome-headless-shell",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
    "microsoft-edge",
    "msedge",
  ]);
  if (pathBin) return pathBin;

  if (cacheHits.length > 0) return cacheHits[0];

  // 3. macOS / Windows / Linux 标准桌面浏览器安装路径
  const osCandidates = [];
  if (process.platform === "darwin") {
    osCandidates.push(
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
      path.join(home, "Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
      "/Applications/Chromium.app/Contents/MacOS/Chromium",
      "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
      "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"
    );
  } else if (process.platform === "win32") {
    const pf = process.env.PROGRAMFILES || "C:\\Program Files";
    const pf86 = process.env["PROGRAMFILES(X86)"] || "C:\\Program Files (x86)";
    const localApp = process.env.LOCALAPPDATA || "";
    osCandidates.push(
      path.join(pf, "Google\\Chrome\\Application\\chrome.exe"),
      path.join(pf86, "Google\\Chrome\\Application\\chrome.exe"),
      localApp ? path.join(localApp, "Google\\Chrome\\Application\\chrome.exe") : "",
      path.join(pf, "Microsoft\\Edge\\Application\\msedge.exe"),
      path.join(pf86, "Microsoft\\Edge\\Application\\msedge.exe")
    );
  } else {
    osCandidates.push(
      "/usr/bin/google-chrome",
      "/usr/bin/google-chrome-stable",
      "/usr/bin/chromium",
      "/usr/bin/chromium-browser",
      "/snap/bin/chromium",
      "/usr/bin/microsoft-edge"
    );
  }

  for (const bin of osCandidates) {
    if (isExecutableFile(bin)) return bin;
  }

  throw new Error(
    "未检测到可用的 Chrome / Chromium / Edge 浏览器。请安装 Google Chrome，或运行 `npx playwright install chromium`，或设置环境变量 CHROME_PATH=/浏览器可执行文件路径"
  );
}

function parseArgs(argv) {
  const args = {
    manifest: "",
    outVideo: "",
    bgmPath: "",
    compareOrig: "",
    compareOut: "",
    fps: DEFAULT_FPS,
    width: 0,
    height: 0,
    duration: 0,
    dsf: 1,
    keyframes: "",
    keyframesDir: "",
  };

  for (let i = 2; i < argv.length; i++) {
    const k = argv[i];
    const next = () => {
      if (i + 1 >= argv.length) throw new Error(`参数缺少值: ${k}`);
      return argv[++i];
    };
    switch (k) {
      case "--manifest": args.manifest = next(); break;
      case "--out":
      case "--out-video": args.outVideo = next(); break;
      case "--bgm": args.bgmPath = next(); break;
      case "--compare": args.compareOrig = next(); break;
      case "--compare-out": args.compareOut = next(); break;
      case "--fps": args.fps = Number(next()) || DEFAULT_FPS; break;
      case "--width": args.width = Number(next()) || 0; break;
      case "--height": args.height = Number(next()) || 0; break;
      case "--duration": args.duration = Number(next()) || 0; break;
      case "--dsf": args.dsf = Math.max(1, Math.min(2, Number(next()) || 1)); break;
      case "--keyframes": args.keyframes = next(); break;
      case "--keyframes-dir": args.keyframesDir = next(); break;
      case "-h":
      case "--help":
        printHelp(0);
        break;
      default:
        throw new Error(`未知参数: ${k}`);
    }
  }

  if (!args.manifest) throw new Error("必须指定 --manifest <layers_manifest.json>");
  if (!args.outVideo) throw new Error("必须指定 --out <output.mp4>");
  return args;
}

function printHelp(code = 0) {
  console.log(`用法:
  node scripts/render_poster_3d.mjs \\
    --manifest ./_build/layers_manifest.json \\
    --out ./output/poster_3d_60fps.mp4 \\
    [--bgm ./_build/y2k_beat.wav] \\
    [--duration 21.8] [--fps 60] [--dsf 1] \\
    [--compare ./reference.mp4 --compare-out ./output/compare_1920x1080.mp4] \\
    [--keyframes 0.0,1.5,2.8 --keyframes-dir ./output/keyframes]
`);
  process.exit(code);
}

function killProcessGroup(proc, sig = "SIGKILL") {
  if (!proc || !proc.pid) return;
  if (process.platform === "win32") {
    try {
      spawnSync("taskkill", ["/PID", String(proc.pid), "/T", "/F"], { stdio: "ignore" });
    } catch {
      try { proc.kill(); } catch {}
    }
    return;
  }
  try {
    process.kill(-proc.pid, sig);
  } catch {
    try { proc.kill(sig); } catch {}
  }
}

function sweepStaleOrphans(prefix = ORPHAN_PREFIX, maxAgeSec = 900) {
  try {
    const tmp = os.tmpdir();
    const now = Date.now();
    for (const name of fs.readdirSync(tmp)) {
      if (!name.startsWith(prefix)) continue;
      const full = path.join(tmp, name);
      try {
        const st = fs.statSync(full);
        if (now - st.mtimeMs > maxAgeSec * 1000) {
          fs.rmSync(full, { recursive: true, force: true });
        }
      } catch {}
    }
  } catch {}
}

function withTimeout(promise, ms, label) {
  let timer = null;
  return Promise.race([
    promise,
    new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error(`${label} (超过 ${Math.round(ms / 1000)}s 超时)`)), ms);
    }),
  ]).finally(() => {
    if (timer) clearTimeout(timer);
  });
}

class CDPClient {
  constructor(wsUrl) {
    this.wsUrl = wsUrl;
    this.ws = null;
    this.nextId = 1;
    this.pending = new Map();
    this.listeners = new Map();
  }

  connect() {
    return new Promise((resolve, reject) => {
      const ws = new WebSocket(this.wsUrl);
      this.ws = ws;
      ws.addEventListener("open", () => resolve());
      ws.addEventListener("error", (e) => reject(e));
      ws.addEventListener("message", (evt) => {
        const msg = JSON.parse(typeof evt.data === "string" ? evt.data : evt.data.toString());
        if (msg.id && this.pending.has(msg.id)) {
          const { res, rej } = this.pending.get(msg.id);
          this.pending.delete(msg.id);
          if (msg.error) rej(new Error(`CDP ${msg.error.code}: ${msg.error.message}`));
          else res(msg.result || {});
        } else if (msg.method) {
          const fns = this.listeners.get(msg.method);
          if (fns) for (const fn of fns) fn(msg.params || {});
        }
      });
    });
  }

  send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = this.nextId++;
      this.pending.set(id, { res: resolve, rej: reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  onceEvent(method, timeoutMs = 15000) {
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        const set = this.listeners.get(method);
        if (set) set.delete(handler);
        reject(new Error(`等待 CDP 事件超时: ${method}`));
      }, timeoutMs);
      const handler = (params) => {
        clearTimeout(timer);
        const set = this.listeners.get(method);
        if (set) set.delete(handler);
        resolve(params);
      };
      if (!this.listeners.has(method)) this.listeners.set(method, new Set());
      this.listeners.get(method).add(handler);
    });
  }

  async evalJson(expression) {
    const out = await this.send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise: true,
    });
    if (out.exceptionDetails) {
      const desc = out.exceptionDetails.exception?.description || JSON.stringify(out.exceptionDetails);
      throw new Error(`页面渲染脚本异常: ${desc}`);
    }
    return out.result ? out.result.value : undefined;
  }

  async capturePng() {
    const res = await this.send("Page.captureScreenshot", {
      format: "png",
      fromSurface: true,
    });
    return Buffer.from(res.data, "base64");
  }

  close() {
    if (this.ws && this.ws.readyState <= 1) {
      try { this.ws.close(); } catch {}
    }
  }
}

function launchHeadlessShell(chromeBin, width, height, dsf, profileDir) {
  const baseName = path.basename(chromeBin).toLowerCase();
  const isHeadlessShell = baseName.includes("headless-shell") || baseName.includes("headless_shell");
  return new Promise((resolve, reject) => {
    const args = [
      ...(isHeadlessShell ? [] : ["--headless=new"]),
      "--remote-debugging-port=0",
      `--window-size=${width},${height}`,
      `--force-device-scale-factor=${dsf}`,
      "--hide-scrollbars",
      "--mute-audio",
      "--no-first-run",
      "--no-default-browser-check",
      "--disable-extensions",
      "--disable-background-networking",
      "--disable-sync",
      "--disable-gpu-sandbox",
      "--enable-gpu-rasterization",
      `--user-data-dir=${profileDir}`,
      "about:blank",
    ];

    const proc = spawn(chromeBin, args, {
      stdio: ["ignore", "pipe", "pipe"],
      detached: process.platform !== "win32",
      windowsHide: true,
    });
    let stderr = "";
    let settled = false;
    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        killProcessGroup(proc, "SIGKILL");
        reject(new Error(`启动无头浏览器超时: ${stderr.slice(-400)}`));
      }
    }, 15000);

    proc.on("error", (err) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        killProcessGroup(proc, "SIGKILL");
        reject(err);
      }
    });

    proc.stderr.on("data", (chunk) => {
      stderr += chunk.toString("utf-8");
      const m = stderr.match(/DevTools listening on (ws:\/\/127\.0\.0\.1:(\d+)\/[^\s]+)/);
      if (m && !settled) {
        settled = true;
        clearTimeout(timer);
        resolve({ proc, debugPort: Number(m[2]), wsUrl: m[1] });
      }
    });

    proc.on("exit", (code) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        killProcessGroup(proc, "SIGKILL");
        reject(new Error(`无头浏览器提前退出 (${code}): ${stderr.slice(-400)}`));
      }
    });
  });
}

function buildStageHtml(webManifest, width, height, durationSec) {
  return `<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: ${width}px;
    height: ${height}px;
    overflow: hidden;
    background: #CFE4F7;
    user-select: none;
    -webkit-font-smoothing: antialiased;
  }
  #viewport {
    position: relative;
    width: ${width}px;
    height: ${height}px;
    overflow: hidden;
  }
  #ambient-backdrop {
    position: absolute;
    inset: -120px;
    background: radial-gradient(circle at 50% 42%, var(--amb-light, #E8F2FC) 0%, var(--amb-base, #BCD7F0) 68%, var(--amb-deep, #9BBCE0) 100%);
    z-index: 0;
    pointer-events: none;
  }
  #scene3d {
    position: absolute;
    left: 0;
    top: 0;
    width: ${width}px;
    height: ${height}px;
    perspective: var(--persp, 1600px);
    perspective-origin: 50% 50%;
    z-index: 2;
    pointer-events: none;
  }
  #world {
    position: absolute;
    left: 0;
    top: 0;
    width: ${width}px;
    height: ${height}px;
    transform-style: preserve-3d;
    transform-origin: 50% 50% 0px;
    will-change: transform;
  }
  .poster-slot {
    position: absolute;
    left: 0;
    top: 0;
    width: ${width}px;
    height: ${height}px;
    transform-style: preserve-3d;
    transform-origin: 50% 50% 0px;
  }
  .poster-card-plate {
    position: absolute;
    left: 0;
    top: 0;
    width: ${width}px;
    height: ${height}px;
    border-radius: 0px;
    background: rgba(255, 255, 255, 0.92);
    box-shadow: 0 42px 95px rgba(18, 36, 68, 0.28);
    transform-origin: 50% 50% 0px;
    pointer-events: none;
  }
  .layer-wrap {
    position: absolute;
    left: 0;
    top: 0;
    width: ${width}px;
    height: ${height}px;
    transform-style: preserve-3d;
    transform-origin: 50% 50% 0px;
    pointer-events: none;
  }
  .layer-img {
    position: absolute;
    display: block;
    image-rendering: high-quality;
    transform-origin: 50% 50% 0px;
    will-change: transform, filter;
  }
  #whip-streak {
    position: absolute;
    inset: 0;
    pointer-events: none;
    opacity: 0;
    background: linear-gradient(90deg, rgba(255,255,255,0.0) 0%, rgba(255,255,255,0.22) 50%, rgba(255,255,255,0.0) 100%);
    z-index: 10;
  }
</style>
</head>
<body>
  <div id="viewport">
    <div id="ambient-backdrop"></div>
    <div id="scene3d">
      <div id="world"></div>
    </div>
    <div id="whip-streak"></div>
  </div>

<script>
const MANIFEST = ${JSON.stringify(webManifest)};
const W = ${width};
const H = ${height};
const TOTAL_DUR = ${durationSec};
const P = Number(MANIFEST.canvas?.perspective || 1600);
const GALLERY_SPACING_X = W * 1.56;
const MAX_YAW_DEG = 34.2;

document.getElementById("scene3d").style.setProperty("--persp", P + "px");

function clamp(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
function lerp(a, b, t) { return a + (b - a) * t; }

function smootherstep(t) {
  const x = clamp(t, 0, 1);
  return x * x * x * (x * (x * 6 - 15) + 10);
}
function easeOutBackCubic(t) {
  const x = clamp(t, 0, 1);
  const c1 = 1.48;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
}
function easeOutQuint(t) {
  const x = clamp(t, 0, 1);
  return 1 - Math.pow(1 - x, 5);
}
function easeInOutQuart(t) {
  const x = clamp(t, 0, 1);
  return x < 0.5 ? 8 * x * x * x * x : 1 - Math.pow(-2 * x + 2, 4) / 2;
}
function easeInOutQuint(t) {
  const x = clamp(t, 0, 1);
  return x < 0.5 ? 16 * x * x * x * x * x : 1 - Math.pow(-2 * x + 2, 5) / 2;
}
function segProgress(t, t0, t1) {
  if (t <= t0) return 0;
  if (t >= t1) return 1;
  return (t - t0) / Math.max(1e-5, t1 - t0);
}

function computeHeroMacroAim(hero, focusZ, camZTarget, rotYDeg, rotXDeg, screenOffX = 48, screenOffY = 18) {
  const fScale = (P - focusZ) / P;
  const localX = ((hero.xNorm ?? 0.78) - 0.5) * W * fScale;
  const localY = ((hero.yNorm ?? 0.78) - 0.5) * H * fScale;
  const ry = (rotYDeg * Math.PI) / 180;
  const rx = (rotXDeg * Math.PI) / 180;
  const effZ = focusZ * Math.cos(ry) + camZTarget;
  const mag = P / Math.max(380, P - effZ);
  const aimX = localX + (focusZ * Math.sin(ry) - screenOffX / mag) / Math.max(0.55, Math.cos(ry));
  const aimY = localY + (-focusZ * Math.sin(rx) - screenOffY / mag) / Math.max(0.55, Math.cos(rx));
  return { aimX, aimY };
}

function hexToRgb(hex) {
  const clean = String(hex || "#CFE4F7").replace("#", "");
  const num = parseInt(clean.length === 6 ? clean : "CFE4F7", 16);
  return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
}
function rgbToCss(rgb, mult = 1.0, add = 0) {
  const r = clamp(Math.round(rgb[0] * mult + add), 0, 255);
  const g = clamp(Math.round(rgb[1] * mult + add), 0, 255);
  const b = clamp(Math.round(rgb[2] * mult + add), 0, 255);
  return "rgb(" + r + "," + g + "," + b + ")";
}

const posterRecords = [];

window.initStage = async function() {
  const world = document.getElementById("world");
  world.innerHTML = "";
  const posters = MANIFEST.posters || [];

  posters.forEach((pMeta, pIdx) => {
    const slot = document.createElement("div");
    slot.className = "poster-slot";
    const slotX = pIdx * GALLERY_SPACING_X;
    slot.style.transform = \`translate3d(\${slotX}px, 0px, 0px)\`;

    const plate = document.createElement("div");
    plate.className = "poster-card-plate";
    slot.appendChild(plate);

    const layerDomList = [];
    (pMeta.layers || []).forEach((layer) => {
      const wrap = document.createElement("div");
      wrap.className = "layer-wrap";

      const img = document.createElement("img");
      img.className = "layer-img";
      img.src = layer.webUrl;
      img.style.left = layer.bbox.x + "px";
      img.style.top = layer.bbox.y + "px";
      img.style.width = layer.bbox.w + "px";
      img.style.height = layer.bbox.h + "px";

      wrap.appendChild(img);
      slot.appendChild(wrap);
      layerDomList.push({ meta: layer, wrap, img });
    });

    const bgLayer = (pMeta.layers || []).find((l) => l.role === "bg");
    const bgBaseZ = Number(bgLayer?.z ?? -270);
    world.appendChild(slot);
    posterRecords.push({
      index: pIdx,
      slotX,
      bgBaseZ,
      meta: pMeta,
      rgb: hexToRgb(pMeta.ambientColor),
      slotEl: slot,
      plateEl: plate,
      layers: layerDomList,
    });
  });

  const imgs = Array.from(document.querySelectorAll("img"));
  await Promise.all(imgs.map((im) => {
    if (im.complete && im.naturalWidth > 0) {
      return im.decode ? im.decode().catch(() => {}) : Promise.resolve();
    }
    return new Promise((res) => {
      im.onload = () => (im.decode ? im.decode().then(res, res) : res());
      im.onerror = () => res();
    });
  }));
  window.renderAt(0);
  return true;
};

function computeTimelineState(t) {
  const n = posterRecords.length;
  const hero0 = posterRecords[0]?.meta?.heroProp || { xNorm: 0.75, yNorm: 0.72, z: 220 };

  if (n === 1) {
    const s = TOTAL_DUR / 4.0;
    const tFlatEnd = 0.45 * s;
    const tExplodePeak = 1.55 * s;
    const tDofStart = 2.05 * s;
    const tDofPeak = 2.80 * s;
    const tSnapStart = 3.35 * s;
    const tEnd = TOTAL_DUR;

    let explode = 0;
    let rotY = 0;
    let rotX = 0;
    let rotZ = 0;
    let camX = 0;
    let camY = 0;
    let camZ = 0;
    let dofAmount = 0;
    let focusZ = 0;
    let floatWave = 0;

    if (t <= tFlatEnd) {
      explode = 1.0;
    } else if (t <= tDofStart) {
      const p = smootherstep(segProgress(t, tFlatEnd, tExplodePeak));
      const sweep = smootherstep(segProgress(t, tFlatEnd, tDofStart));
      explode = 1.0 + 0.08 * Math.sin(p * Math.PI);
      rotY = lerp(0, -31.5, p) + Math.sin(sweep * Math.PI) * 3.0;
      rotX = lerp(0, 9.5, p);
      rotZ = lerp(0, -4.5, p);
      camZ = lerp(0, -165, p);
      floatWave = p;
    } else if (t <= tSnapStart) {
      const pIn = smootherstep(segProgress(t, tDofStart, tDofPeak));
      explode = 1.05;
      const targetX = (hero0.xNorm - 0.5) * W * 0.58;
      const targetY = (hero0.yNorm - 0.5) * H * 0.58;
      camX = lerp(0, targetX, pIn);
      camY = lerp(0, targetY, pIn);
      camZ = lerp(-165, 430, pIn);
      rotY = lerp(-31.5, 22.0, pIn);
      rotX = lerp(9.5, -7.5, pIn);
      rotZ = lerp(-4.5, 3.0, pIn);
      dofAmount = pIn;
      focusZ = Number(hero0.z || 215);
      floatWave = 1.0;
    } else {
      const pOut = easeInOutQuart(segProgress(t, tSnapStart, tEnd - 0.08));
      const targetX = (hero0.xNorm - 0.5) * W * 0.58;
      const targetY = (hero0.yNorm - 0.5) * H * 0.58;
      explode = lerp(1.05, 0.0, pOut);
      camX = lerp(targetX, 0, pOut);
      camY = lerp(targetY, 0, pOut);
      camZ = lerp(430, 0, pOut);
      rotY = lerp(22.0, 0, pOut);
      rotX = lerp(-7.5, 0, pOut);
      rotZ = lerp(3.0, 0, pOut);
      dofAmount = lerp(1.0, 0.0, smootherstep(segProgress(t, tSnapStart, tSnapStart + 0.35 * s)));
      focusZ = Number(hero0.z || 215);
      floatWave = 1.0 - pOut;
    }

    rotY = clamp(rotY, -MAX_YAW_DEG, MAX_YAW_DEG);
    return {
      activeIdxFloat: 0,
      explodeByPoster: [explode],
      camX, camY, camZ,
      rotX, rotY, rotZ,
      dofAmount, focusZ,
      floatWave,
      whipStrength: 0,
    };
  }

  const scaleT = TOTAL_DUR / 21.8;
  const T = t / Math.max(1e-4, scaleT);

  const explodeArr = new Array(n).fill(0);
  let camX = 0, camY = 0, camZ = 0;
  let rotX = 0, rotY = 0, rotZ = 0;
  let dofAmount = 0;
  let focusZ = Number(hero0.z || 215);
  let floatWave = 0;
  let whipStrength = 0;
  let activeIdxFloat = 0;

  if (T <= 0.8) {
    explodeArr[0] = 1.0;
  } else if (T <= 4.75) {
    const pPop = easeOutBackCubic(segProgress(T, 0.8, 1.48));
    const pFastOpen = easeOutQuint(segProgress(T, 0.8, 1.56));
    const pSweep = smootherstep(segProgress(T, 1.50, 4.75));
    explodeArr[0] = 1.0 + 0.12 * pPop;
    if (T <= 1.56) {
      rotY = lerp(0, -33.2, pFastOpen);
    } else {
      rotY = lerp(-33.2, 33.8, pSweep);
    }
    rotX = T <= 2.15
      ? lerp(0, 10.8, easeOutQuint(segProgress(T, 0.8, 2.15)))
      : lerp(10.8, -11.2, smootherstep(segProgress(T, 2.15, 4.75)));
    rotZ = lerp(0, -6.6, pFastOpen) * (1 - pSweep) + lerp(0, 4.4, pSweep);
    camZ = lerp(0, -235, pFastOpen);
    floatWave = clamp(pFastOpen, 0, 1);
  } else if (T <= 8.5) {
    const pMacroIn = smootherstep(segProgress(T, 4.75, 5.82));
    const pHoldDrift = segProgress(T, 5.82, 7.65);
    const pReadyRelay = easeInOutQuart(segProgress(T, 7.65, 8.5));

    focusZ = Number(hero0.z || 320);
    const expNow = lerp(1.12, 0.96, pReadyRelay);
    explodeArr[0] = expNow;

    const macroRotY = 16.5 + Math.sin(pHoldDrift * Math.PI) * 5.2;
    const macroRotX = -5.5 + Math.cos(pHoldDrift * Math.PI) * 1.8;
    const macroCamZ = 515;
    const { aimX, aimY } = computeHeroMacroAim(hero0, focusZ * expNow, macroCamZ, macroRotY, macroRotX, 52, 16);

    camX = lerp(0, aimX, pMacroIn) * (1 - pReadyRelay * 0.78);
    camY = lerp(0, aimY, pMacroIn) * (1 - pReadyRelay * 0.78);
    camZ = lerp(-235, macroCamZ, pMacroIn);
    if (T > 7.65) camZ = lerp(macroCamZ, -225, pReadyRelay);

    rotY = lerp(33.8, macroRotY, pMacroIn);
    if (T > 7.65) rotY = lerp(macroRotY, -27.5, pReadyRelay);
    rotX = lerp(-11.2, macroRotX, pMacroIn);
    if (T > 7.65) rotX = lerp(macroRotX, -5.0, pReadyRelay);
    rotZ = lerp(4.4, 2.8, pMacroIn) * (1 - pReadyRelay);

    dofAmount = pMacroIn * (1 - pReadyRelay);
    floatWave = 1.0;
  } else if (T <= 20.2) {
    const relaySpan = 20.2 - 8.5;
    const steps = Math.max(1, n - 1);
    const stepDur = relaySpan / steps;
    const relT = T - 8.5;
    const segIdx = Math.min(steps - 1, Math.floor(relT / stepDur));
    const localT = (relT - segIdx * stepDur) / stepDur;

    const whipFrac = 0.19;
    const fromIdx = segIdx;
    const toIdx = Math.min(n - 1, segIdx + 1);
    const toHero = posterRecords[toIdx]?.meta?.heroProp || { xNorm: 0.80, yNorm: 0.80, z: 330 };

    if (localT < whipFrac) {
      const wp = easeInOutQuint(localT / whipFrac);
      activeIdxFloat = lerp(fromIdx, toIdx, wp);
      camX = activeIdxFloat * GALLERY_SPACING_X;
      const arc = Math.sin(wp * Math.PI);
      camZ = -225 - arc * 430;
      camY = arc * -42;
      const dirSign = (toIdx % 2 === 1) ? 1 : -1;
      rotY = lerp(-dirSign * 27.5, dirSign * 31.5, wp);
      rotX = lerp(-5.0, 9.5, wp);
      rotZ = arc * -7.2 * dirSign;
      explodeArr[fromIdx] = lerp(0.96, 0.45, wp);
      explodeArr[toIdx] = lerp(0.32, 1.06, wp);
      whipStrength = arc;
      floatWave = 1.0;
    } else {
      const sp = (localT - whipFrac) / (1 - whipFrac);
      activeIdxFloat = toIdx;
      const baseSlotX = toIdx * GALLERY_SPACING_X;
      const dirSign = (toIdx % 2 === 1) ? 1 : -1;

      const arrivalPop = easeOutBackCubic(clamp(sp / 0.24, 0, 1));
      const expNow = 1.0 + 0.11 * arrivalPop;
      explodeArr[toIdx] = expNow;

      const pushWindow = Math.sin(clamp((sp - 0.14) / 0.68, 0, 1) * Math.PI);
      const pushBell = pushWindow * pushWindow;
      focusZ = Number(toHero.z || 330);

      const sweepRotY = dirSign * lerp(32.5, -30.5, smootherstep(sp));
      const sweepRotX = lerp(9.8, -9.8, smootherstep(sp));
      const pushCamZ = lerp(-230, 310, pushBell);
      const { aimX, aimY } = computeHeroMacroAim(toHero, focusZ * expNow, 310, sweepRotY, sweepRotX, 45, 22);

      camX = baseSlotX + aimX * pushBell * 0.72;
      camY = aimY * pushBell * 0.72;
      camZ = pushCamZ;

      rotY = sweepRotY;
      rotX = sweepRotX;
      rotZ = dirSign * lerp(-5.2, 4.6, smootherstep(sp));

      dofAmount = pushBell * 0.72;
      floatWave = 1.0;
    }
  } else {
    const lastIdx = n - 1;
    const pSnap = easeInOutQuint(segProgress(T, 20.2, 21.26));
    activeIdxFloat = lastIdx;
    const baseSlotX = lastIdx * GALLERY_SPACING_X;
    const signEnd = (lastIdx % 2 === 1) ? -30.5 : 30.5;

    camX = baseSlotX;
    camY = 0;
    camZ = lerp(-230, 0, pSnap);
    rotY = lerp(signEnd, 0, pSnap);
    rotX = lerp(-9.8, 0, pSnap);
    rotZ = lerp(4.6, 0, pSnap);
    explodeArr[lastIdx] = lerp(1.11, 0.0, pSnap);
    dofAmount = 0;
    floatWave = 1.0 - pSnap;
  }

  rotY = clamp(rotY, -MAX_YAW_DEG, MAX_YAW_DEG);
  return {
    activeIdxFloat,
    explodeByPoster: explodeArr,
    camX, camY, camZ,
    rotX, rotY, rotZ,
    dofAmount, focusZ,
    floatWave,
    whipStrength,
  };
}

window.renderAt = function(tSec) {
  const st = computeTimelineState(tSec);

  const i0 = clamp(Math.floor(st.activeIdxFloat), 0, posterRecords.length - 1);
  const i1 = clamp(i0 + 1, 0, posterRecords.length - 1);
  const frac = st.activeIdxFloat - i0;
  const c0 = posterRecords[i0].rgb;
  const c1 = posterRecords[i1].rgb;
  const mixRgb = [
    lerp(c0[0], c1[0], frac),
    lerp(c0[1], c1[1], frac),
    lerp(c0[2], c1[2], frac),
  ];
  const ambEl = document.getElementById("ambient-backdrop");
  ambEl.style.setProperty("--amb-light", rgbToCss(mixRgb, 1.08, 18));
  ambEl.style.setProperty("--amb-base", rgbToCss(mixRgb, 0.96, 0));
  ambEl.style.setProperty("--amb-deep", rgbToCss(mixRgb, 0.80, -12));

  const world = document.getElementById("world");
  world.style.transformOrigin = \`\${W * 0.5 + st.camX}px \${H * 0.5 + st.camY}px 0px\`;
  world.style.transform =
    \`translate3d(\${-st.camX.toFixed(3)}px, \${-st.camY.toFixed(3)}px, \${st.camZ.toFixed(3)}px) \` +
    \`rotateX(\${st.rotX.toFixed(3)}deg) rotateY(\${st.rotY.toFixed(3)}deg) rotateZ(\${st.rotZ.toFixed(3)}deg)\`;

  const whipEl = document.getElementById("whip-streak");
  whipEl.style.opacity = (st.whipStrength * 0.65).toFixed(3);

  for (let pIdx = 0; pIdx < posterRecords.length; pIdx++) {
    const rec = posterRecords[pIdx];
    const distIdx = Math.abs(pIdx - st.activeIdxFloat);
    if (distIdx > 1.55) {
      rec.slotEl.style.display = "none";
      continue;
    }
    rec.slotEl.style.display = "block";

    const exp = st.explodeByPoster[pIdx] || 0;
    const camSpread = clamp(Math.hypot(st.rotX, st.rotY) / 13.0 + Math.abs(st.camZ) / 210.0, 0, 1);
    const bgZ = (rec.bgBaseZ || -270) * exp;
    const plateScale = (P - (bgZ - 6)) / P;
    rec.plateEl.style.opacity = clamp(camSpread * exp * 1.15, 0, 0.94).toFixed(3);
    rec.plateEl.style.transform = \`translate3d(0px, 0px, \${(bgZ - 6).toFixed(3)}px) scale(\${plateScale.toFixed(6)})\`;

    for (const item of rec.layers) {
      const m = item.meta;
      const phase = m.floatPhase || 0;
      const breathZ = st.floatWave * camSpread * exp * (m.floatAmpZ || 0) * Math.sin(tSec * 2.85 + phase);
      const zNow = (m.z || 0) * exp + breathZ;

      const frustumScale = (P - zNow) / P;
      item.wrap.style.transform = \`translate3d(0px, 0px, \${zNow.toFixed(3)}px) scale(\${frustumScale.toFixed(6)})\`;

      const driftAmp = m.isSplitSlice ? (st.floatWave * camSpread * exp) : 0;
      const driftX = driftAmp * 5.2 * Math.sin(tSec * 2.15 + phase * 1.3);
      const driftY = driftAmp * 6.4 * Math.cos(tSec * 2.45 + phase);
      const tiltNow = (m.tiltDeg || 0) * camSpread * (0.72 + 0.28 * Math.cos(tSec * 2.35 + phase));
      if (Math.abs(tiltNow) > 0.01 || Math.abs(driftX) > 0.05 || Math.abs(driftY) > 0.05) {
        item.img.style.transform = \`translate3d(\${driftX.toFixed(2)}px, \${driftY.toFixed(2)}px, 0px) rotateZ(\${tiltNow.toFixed(3)}deg)\`;
      } else {
        item.img.style.transform = "none";
      }

      const filters = [];
      if (st.dofAmount > 0.01 && Math.abs(pIdx - st.activeIdxFloat) < 0.45) {
        const zDist = Math.abs(zNow - st.focusZ * exp);
        const blurPx = clamp((zDist - 26) / 30.0, 0, 13.0) * st.dofAmount;
        if (blurPx > 0.18) {
          filters.push(\`blur(\${blurPx.toFixed(2)}px)\`);
        }
      }

      if (m.castShadow && camSpread > 0.02) {
        const elev = Math.max(0, zNow - bgZ);
        const stickerBoost = m.isSplitSlice ? 1.22 : 1.0;
        const shX = clamp((-st.rotY * 0.46) * (elev / 210) * stickerBoost, -36, 36);
        const shY = clamp((11 + st.rotX * 0.38) * (elev / 210) * stickerBoost, 3, 42);
        const shBlur = clamp(9 + (elev / 15), 6, 38) * camSpread;
        const shAlpha = clamp((m.isSplitSlice ? 0.31 : 0.25) * camSpread, 0, 0.33);
        filters.push(\`drop-shadow(\${shX.toFixed(1)}px \${shY.toFixed(1)}px \${shBlur.toFixed(1)}px rgba(14, 28, 60, \${shAlpha.toFixed(3)}))\`);
      }

      if (st.whipStrength > 0.08) {
        filters.push(\`blur(\${(st.whipStrength * 3.8).toFixed(2)}px)\`);
      }

      item.img.style.filter = filters.length > 0 ? filters.join(" ") : "none";
    }
  }

  return st;
};
</script>
</body>
</html>`;
}

function startLocalAssetServer(htmlContent, assetMap) {
  const mimeByExt = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
  };

  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      const urlPath = decodeURIComponent((req.url || "/").split("?")[0]);
      if (urlPath === "/" || urlPath === "/index.html") {
        res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" });
        res.end(htmlContent);
        return;
      }
      if (assetMap.has(urlPath)) {
        const filePath = assetMap.get(urlPath);
        if (fs.existsSync(filePath)) {
          const ext = path.extname(filePath).toLowerCase();
          res.writeHead(200, {
            "Content-Type": mimeByExt[ext] || "application/octet-stream",
            "Cache-Control": "no-store",
          });
          fs.createReadStream(filePath).pipe(res);
          return;
        }
      }
      res.writeHead(404);
      res.end("Not Found");
    });

    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      resolve({ server, port: server.address().port });
    });
  });
}

async function writeFrameToFfmpeg(ffmpegProc, pngBuf) {
  if (!ffmpegProc.stdin.write(pngBuf)) {
    await new Promise((resolve) => ffmpegProc.stdin.once("drain", resolve));
  }
}

function saveKeyframePng(pngBuf, outPath, width, height, dsf) {
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  if (dsf === 1) {
    fs.writeFileSync(outPath, pngBuf);
    return;
  }
  const res = spawnSync(
    "ffmpeg",
    [
      "-y",
      "-f", "image2pipe",
      "-vcodec", "png",
      "-i", "-",
      "-vf", `scale=${width}:${height}:flags=lanczos`,
      "-frames:v", "1",
      outPath,
    ],
    { input: pngBuf, stdio: ["pipe", "ignore", "pipe"] }
  );
  if (res.status !== 0) {
    throw new Error(`导出关键帧失败: ${outPath}`);
  }
}

function hasAudioStream(mediaPath) {
  const probe = spawnSync(
    "ffprobe",
    ["-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", mediaPath],
    { stdio: ["ignore", "pipe", "ignore"] }
  );
  return probe.status === 0 && String(probe.stdout || "").trim().length > 0;
}

function measureIntegratedLufs(audioPath, durationSec) {
  const probe = spawnSync(
    "ffmpeg",
    ["-nostats", "-t", durationSec.toFixed(3), "-i", audioPath, "-af", "ebur128=peak=true", "-f", "null", "-"],
    { stdio: ["ignore", "pipe", "pipe"] }
  );
  const log = `${probe.stdout ? probe.stdout.toString("utf-8") : ""}\n${probe.stderr ? probe.stderr.toString("utf-8") : ""}`;
  const matches = [...log.matchAll(/I:\s*(-?\d+(?:\.\d+)?)\s*LUFS/g)];
  if (matches.length > 0) {
    const val = Number(matches[matches.length - 1][1]);
    if (Number.isFinite(val) && val > -70 && val < 0) return val;
  }
  return null;
}

function muxAudioIntoVideo(silentVideoPath, bgmPath, outVideoPath, durationSec) {
  const tmpVideo = `${outVideoPath}.mux_tmp.mp4`;
  const fadeStart = Math.max(0, durationSec - 0.80).toFixed(3);
  const measuredLufs = measureIntegratedLufs(bgmPath, durationSec);
  const gainDb = measuredLufs !== null ? Math.max(-18, Math.min(18, -15.0 - measuredLufs)) : 0.0;
  const afChain = [
    `aresample=48000`,
    `volume=${gainDb.toFixed(2)}dB`,
    `afade=t=out:st=${fadeStart}:d=0.80`,
    `alimiter=limit=0.87:attack=3:release=40:level=false`,
    `apad=whole_dur=${durationSec.toFixed(3)}`,
  ].join(",");
  const res = spawnSync(
    "ffmpeg",
    [
      "-y",
      "-i", silentVideoPath,
      "-i", bgmPath,
      "-map", "0:v:0",
      "-map", "1:a:0",
      "-c:v", "copy",
      "-af", afChain,
      "-c:a", "aac",
      "-b:a", "192k",
      "-ar", "48000",
      "-t", durationSec.toFixed(3),
      "-movflags", "+faststart",
      tmpVideo,
    ],
    { stdio: ["ignore", "pipe", "pipe"] }
  );
  if (res.status !== 0) {
    const err = res.stderr ? res.stderr.toString("utf-8").slice(-500) : "";
    try { fs.rmSync(tmpVideo, { force: true }); } catch {}
    throw new Error(`混流 BGM 音轨失败: ${err}`);
  }
  fs.renameSync(tmpVideo, outVideoPath);
}

function renderSideBySideCompare(origMp4, replicaMp4, compareOutMp4, fps) {
  fs.mkdirSync(path.dirname(compareOutMp4), { recursive: true });
  const audioMap = hasAudioStream(replicaMp4) ? "1:a:0" : "0:a?";
  const filterComplex = [
    `color=c=#111216:s=1920x1080:r=${fps}[bg]`,
    `[0:v]fps=${fps},scale=768:960:flags=lanczos[left]`,
    `[1:v]fps=${fps},scale=768:960:flags=lanczos[right]`,
    `[bg][left]overlay=144:60:shortest=1[tmp]`,
    `[tmp][right]overlay=1008:60:shortest=1[outv]`,
  ].join(";");

  const ffArgs = [
    "-y",
    "-i", origMp4,
    "-i", replicaMp4,
    "-filter_complex", filterComplex,
    "-map", "[outv]",
    "-map", audioMap,
    "-c:v", "libx264",
    "-preset", "fast",
    "-crf", "17",
    "-pix_fmt", "yuv420p",
    "-c:a", "aac",
    "-b:a", "192k",
    "-shortest",
    "-movflags", "+faststart",
    compareOutMp4,
  ];

  const res = spawnSync("ffmpeg", ffArgs, { stdio: ["ignore", "pipe", "pipe"] });
  if (res.status !== 0) {
    const err = res.stderr ? res.stderr.toString("utf-8").slice(-500) : "";
    throw new Error(`合成 1920x1080 左右对比片失败: ${err}`);
  }
}

async function main() {
  const args = parseArgs(process.argv);
  const manifestPath = path.resolve(process.cwd(), args.manifest);
  if (!fs.existsSync(manifestPath)) {
    throw new Error(`找不到 manifest 文件: ${manifestPath}`);
  }
  const rawManifest = JSON.parse(fs.readFileSync(manifestPath, "utf-8"));
  const posters = rawManifest.posters || [];
  if (posters.length === 0) {
    throw new Error("manifest 中没有任何海报数据");
  }

  const width = args.width || Number(rawManifest.canvas?.width) || DEFAULT_WIDTH;
  const height = args.height || Number(rawManifest.canvas?.height) || DEFAULT_HEIGHT;
  const fps = args.fps || DEFAULT_FPS;
  const defaultDur = posters.length >= 4 ? 21.8 : (posters.length === 1 ? 8.5 : posters.length * 5.5);
  const durationSec = args.duration > 0 ? args.duration : defaultDur;
  const totalFrames = Math.max(1, Math.round(durationSec * fps));

  const outVideoPath = path.resolve(process.cwd(), args.outVideo);
  fs.mkdirSync(path.dirname(outVideoPath), { recursive: true });

  const keyframeSecs = args.keyframes
    ? args.keyframes.split(",").map((s) => Number(s.trim())).filter((n) => Number.isFinite(n) && n >= 0)
    : [];
  const keyframesDir = keyframeSecs.length > 0
    ? path.resolve(process.cwd(), args.keyframesDir || path.join(path.dirname(outVideoPath), "keyframes"))
    : "";

  const assetMap = new Map();
  let assetCounter = 0;
  const webManifest = JSON.parse(JSON.stringify(rawManifest));
  for (const p of webManifest.posters) {
    for (const layer of p.layers) {
      const absImg = path.isAbsolute(layer.imagePath)
        ? layer.imagePath
        : path.resolve(path.dirname(manifestPath), layer.imagePath);
      if (!fs.existsSync(absImg)) {
        throw new Error(`图层文件缺失: ${absImg}`);
      }
      const route = `/assets/img_${++assetCounter}${path.extname(absImg).toLowerCase() || ".png"}`;
      assetMap.set(route, absImg);
      layer.webUrl = route;
    }
  }

  const stageHtml = buildStageHtml(webManifest, width, height, durationSec);
  const chromeBin = resolveHeadlessBrowser();
  sweepStaleOrphans();
  const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), ORPHAN_PREFIX));

  let serverObj = null;
  let chromeObj = null;
  let cdp = null;
  let ffmpegProc = null;
  const tStart = Date.now();

  const cleanupAll = () => {
    if (cdp) {
      try { cdp.close(); } catch {}
      cdp = null;
    }
    if (ffmpegProc && ffmpegProc.pid && !ffmpegProc.killed) {
      try { ffmpegProc.kill("SIGKILL"); } catch {}
    }
    if (chromeObj && chromeObj.proc) {
      killProcessGroup(chromeObj.proc, "SIGKILL");
      chromeObj = null;
    }
    if (serverObj && serverObj.server) {
      try { serverObj.server.close(); } catch {}
      serverObj = null;
    }
    try { fs.rmSync(profileDir, { recursive: true, force: true }); } catch {}
  };

  const onSignal = () => {
    cleanupAll();
    process.exit(1);
  };
  process.on("SIGINT", onSignal);
  process.on("SIGTERM", onSignal);

  try {
    serverObj = await startLocalAssetServer(stageHtml, assetMap);
    chromeObj = await launchHeadlessShell(chromeBin, width, height, args.dsf, profileDir);

    let pageTarget = null;
    for (let i = 0; i < 30; i++) {
      const res = await fetch(`http://127.0.0.1:${chromeObj.debugPort}/json/list`);
      const list = await res.json();
      pageTarget = list.find((t) => t.type === "page" && t.webSocketDebuggerUrl);
      if (pageTarget) break;
      await new Promise((r) => setTimeout(r, 100));
    }
    if (!pageTarget) throw new Error("未获取到 DevTools Page Target");

    cdp = new CDPClient(pageTarget.webSocketDebuggerUrl);
    await cdp.connect();
    await cdp.send("Page.enable");
    await cdp.send("Runtime.enable");
    await cdp.send("Emulation.setDeviceMetricsOverride", {
      width,
      height,
      deviceScaleFactor: args.dsf,
      mobile: false,
    });

    const loaded = cdp.onceEvent("Page.loadEventFired", 15000);
    await cdp.send("Page.navigate", { url: `http://127.0.0.1:${serverObj.port}/index.html` });
    await loaded;

    await withTimeout(cdp.evalJson(`window.initStage()`), 20000, "舞台纹理预加载");

    const ffArgs = [
      "-y",
      "-f", "image2pipe",
      "-vcodec", "png",
      "-framerate", String(fps),
      "-i", "-",
    ];
    if (args.dsf > 1) {
      ffArgs.push("-vf", `scale=${width}:${height}:flags=lanczos`);
    }
    ffArgs.push(
      "-c:v", "libx264",
      "-preset", "fast",
      "-crf", "16",
      "-pix_fmt", "yuv420p",
      "-r", String(fps),
      "-movflags", "+faststart",
      "-an",
      outVideoPath
    );

    ffmpegProc = spawn("ffmpeg", ffArgs, { stdio: ["pipe", "ignore", "pipe"] });
    let ffErr = "";
    ffmpegProc.stderr.on("data", (d) => { ffErr += d.toString("utf-8"); });

    const savedKf = new Set();
    for (let f = 0; f < totalFrames; f++) {
      const sec = Number((f / fps).toFixed(6));
      await withTimeout(
        cdp.evalJson(`window.renderAt(${sec})`),
        FRAME_TIMEOUT_MS,
        `帧 #${f} (${sec}s) 状态推进`
      );
      const pngBuf = await withTimeout(
        cdp.capturePng(),
        FRAME_TIMEOUT_MS,
        `帧 #${f} (${sec}s) 画面捕获`
      );
      await withTimeout(
        writeFrameToFfmpeg(ffmpegProc, pngBuf),
        FRAME_TIMEOUT_MS,
        `帧 #${f} 管道写入`
      );

      for (const kt of keyframeSecs) {
        if (!savedKf.has(kt) && Math.abs(kt - sec) <= 0.5 / fps + 1e-5) {
          const kfOut = path.join(keyframesDir, `frame_${kt.toFixed(2)}s.png`);
          saveKeyframePng(pngBuf, kfOut, width, height, args.dsf);
          savedKf.add(kt);
        }
      }

      if (f > 0 && f % (fps * 2) === 0) {
        const elapsed = ((Date.now() - tStart) / 1000).toFixed(1);
        console.log(`[render_poster_3d] 进度 ${f}/${totalFrames} 帧 (${sec.toFixed(1)}s / ${durationSec}s) · 用时 ${elapsed}s`);
      }
    }

    for (const kt of keyframeSecs) {
      if (savedKf.has(kt)) continue;
      const clamped = Math.max(0, Math.min(durationSec, kt));
      await cdp.evalJson(`window.renderAt(${clamped})`);
      const pngBuf = await cdp.capturePng();
      const kfOut = path.join(keyframesDir, `frame_${kt.toFixed(2)}s.png`);
      saveKeyframePng(pngBuf, kfOut, width, height, args.dsf);
      savedKf.add(kt);
    }

    ffmpegProc.stdin.end();
    const exitCode = await new Promise((resolve) => ffmpegProc.on("close", resolve));
    if (exitCode !== 0) {
      throw new Error(`ffmpeg 压制失败 (code=${exitCode}): ${ffErr.slice(-500)}`);
    }
    ffmpegProc = null;

    cleanupAll();

    if (args.bgmPath) {
      const absBgm = path.resolve(process.cwd(), args.bgmPath);
      if (!fs.existsSync(absBgm)) {
        throw new Error(`找不到 --bgm 指定的音频文件: ${absBgm}`);
      }
      muxAudioIntoVideo(outVideoPath, absBgm, outVideoPath, durationSec);
      console.log(`[render_poster_3d] AUDIO MUXED (-15 LUFS, fade-out 0.8s) <- ${absBgm}`);
    }

    let comparePath = "";
    if (args.compareOrig) {
      const origMp4 = path.resolve(process.cwd(), args.compareOrig);
      if (!fs.existsSync(origMp4)) {
        throw new Error(`找不到 --compare 指定的参考片: ${origMp4}`);
      }
      const stem = path.basename(outVideoPath, path.extname(outVideoPath));
      comparePath = args.compareOut
        ? path.resolve(process.cwd(), args.compareOut)
        : path.join(path.dirname(outVideoPath), `${stem}_compare_1920x1080.mp4`);
      renderSideBySideCompare(origMp4, outVideoPath, comparePath, fps);
    }

    const totalSec = ((Date.now() - tStart) / 1000).toFixed(2);
    console.log(
      `[render_poster_3d] DONE frames=${totalFrames} (${width}x${height} @ ${fps}fps, ${durationSec}s) in ${totalSec}s -> ${outVideoPath}` +
      (comparePath ? `\n[render_poster_3d] COMPARE 1920x1080 -> ${comparePath}` : "")
    );
  } finally {
    cleanupAll();
  }
}

main().catch((err) => {
  console.error("[render_poster_3d] ERROR:", err.message || err);
  process.exit(1);
});
