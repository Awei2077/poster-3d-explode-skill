#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
synth_y2k_beat.py — 免版权 120 BPM Y2K City-Pop / Future-Funk 动感电子节拍合成器 (v1.1)

设计目标：
- 100% 纯 Python 标准库 + numpy 程序化合成（48kHz 立体声 WAV，零版权风险、零外部音频依赖）
- 温暖清脆的高质感音色（绝不使用刺耳锯齿波或廉价方波蜂鸣器）：
  1. 温暖电钢琴铺底 (Fender Rhodes FM Tine + 双声道微合唱 + Kick 侧链呼吸律动)
  2. 扎实有弹性的 Punchy Kick + 清脆分层 Clap + 丝滑金属感 Hi-Hat 律动
  3. 圆润浑厚的正弦泛音 Funky Sub-Bass 与清透星星钟琴点缀 (带立体声附点回声)
  4. 精准咬合运镜时刻表的空间音效卡点：
     - 0.80s 3D 爆炸瞬间：干净有力的 Sub-Drop 低频下潜 + 开阔立体声展开气浪
     - 4.75s 微距推近主道具：柔焦光学风铃泛音过渡 + 温暖低通呼吸感
     - 8.50s / 12.40s / 16.30s 四海报横甩接力：立体声声像扫掠清脆切镜 Whoosh + 落地弹性 Pop
     - 21.18s 末帧啪地归正吸合：清脆磁吸落锁和弦 + 片尾最后 0.8s 自然余韵淡出
"""

from __future__ import annotations

import argparse
import math
import wave
from pathlib import Path
from typing import List, Tuple

import numpy as np

SAMPLE_RATE = 48000
DEFAULT_BPM = 120.0
DEFAULT_DURATION = 21.8


def midi_to_hz(midi_note: float) -> float:
    return 440.0 * (2.0 ** ((midi_note - 69.0) / 12.0))


def one_pole_lowpass(sig: np.ndarray, cutoff_hz: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    """频域平滑巴特沃斯响应低通滤波，零相位失真、速度快且绝无振铃毛刺。"""
    n = sig.shape[0]
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    h = 1.0 / np.sqrt(1.0 + (freqs / max(20.0, cutoff_hz)) ** 6)
    if sig.ndim == 1:
        return np.fft.irfft(np.fft.rfft(sig) * h, n=n).astype(np.float32)
    out = np.empty_like(sig, dtype=np.float32)
    for ch in range(sig.shape[1]):
        out[:, ch] = np.fft.irfft(np.fft.rfft(sig[:, ch]) * h, n=n)
    return out


def bandpass_fft(sig: np.ndarray, lo_hz: float, hi_hz: float, order: int = 4, sr: int = SAMPLE_RATE) -> np.ndarray:
    n = sig.shape[0]
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    safe_f = np.maximum(freqs, 1e-3)
    hp = 1.0 / np.sqrt(1.0 + (max(10.0, lo_hz) / safe_f) ** (2 * order))
    lp = 1.0 / np.sqrt(1.0 + (freqs / max(lo_hz + 50.0, hi_hz)) ** (2 * order))
    mask = hp * lp
    mask[0] = 0.0
    if sig.ndim == 1:
        return np.fft.irfft(np.fft.rfft(sig) * mask, n=n).astype(np.float32)
    out = np.empty_like(sig, dtype=np.float32)
    for ch in range(sig.shape[1]):
        out[:, ch] = np.fft.irfft(np.fft.rfft(sig[:, ch]) * mask, n=n)
    return out


def add_clip(mix: np.ndarray, clip: np.ndarray, start_sec: float, gain_l: float = 1.0, gain_r: float = 1.0) -> None:
    """将单声道或立体声片段安全混音叠加到立体声总轨 mix (N, 2) 上。"""
    if start_sec >= mix.shape[0] / SAMPLE_RATE:
        return
    idx0 = int(round(start_sec * SAMPLE_RATE))
    src_off = 0
    if idx0 < 0:
        src_off = -idx0
        idx0 = 0
    length = min(clip.shape[0] - src_off, mix.shape[0] - idx0)
    if length <= 0:
        return
    seg = clip[src_off : src_off + length]
    if seg.ndim == 1:
        mix[idx0 : idx0 + length, 0] += seg * gain_l
        mix[idx0 : idx0 + length, 1] += seg * gain_r
    else:
        mix[idx0 : idx0 + length, 0] += seg[:, 0] * gain_l
        mix[idx0 : idx0 + length, 1] += seg[:, 1] * gain_r


def synth_kick(sr: int = SAMPLE_RATE, punch: float = 1.0) -> np.ndarray:
    """温暖扎实、绝不轰头的 Y2K House/UKG Punchy Kick。"""
    dur = 0.24
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    f_inst = 48.0 + 118.0 * np.exp(-t / 0.026)
    phase = 2.0 * np.pi * np.cumsum(f_inst) / sr
    env = np.exp(-t / 0.105) * np.minimum(1.0, t / 0.0022)
    tail_fade = np.clip((dur - t) / 0.035, 0.0, 1.0)
    body = np.sin(phase) * env * tail_fade
    click = 0.22 * np.sin(2.0 * np.pi * (880.0 * np.exp(-t / 0.008)) * t) * np.exp(-t / 0.007)
    return np.tanh((body + click) * (1.28 * punch)).astype(np.float32)


def synth_sub_drop(sr: int = SAMPLE_RATE) -> np.ndarray:
    """t=0.80s 3D 爆炸瞬间的干净低频下潜 Drop + 丝滑立体声空气展开感。"""
    dur = 0.92
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    f_sub = 39.0 + 69.0 * np.exp(-t / 0.16)
    phase = 2.0 * np.pi * np.cumsum(f_sub) / sr
    sub_env = np.minimum(1.0, t / 0.006) * np.exp(-t / 0.42) * np.clip((dur - t) / 0.08, 0.0, 1.0)
    sub = np.tanh(np.sin(phase) * 1.25) * sub_env * 0.72

    rng = np.random.default_rng(20261210)
    noise_l = bandpass_fft(rng.standard_normal(n).astype(np.float32), 520.0, 3400.0, order=3, sr=sr)
    noise_r = bandpass_fft(rng.standard_normal(n).astype(np.float32), 580.0, 3600.0, order=3, sr=sr)
    air_env = np.minimum(1.0, t / 0.028) * np.exp(-t / 0.22)
    chime = np.zeros(n, dtype=np.float32)
    for m_note, g in [(77, 0.10), (81, 0.09), (84, 0.08), (88, 0.07)]:
        f0 = midi_to_hz(m_note)
        chime += g * np.sin(2.0 * np.pi * f0 * t) * np.minimum(1.0, t / 0.005) * np.exp(-t / 0.28)

    out = np.zeros((n, 2), dtype=np.float32)
    out[:, 0] = sub + noise_l * air_env * 0.20 + chime * 0.95
    out[:, 1] = sub + noise_r * air_env * 0.20 + chime * 1.05
    return out


def synth_clap(rng: np.random.Generator, sr: int = SAMPLE_RATE) -> np.ndarray:
    """清脆干净的 Y2K Studio Clap / Rim-Snare（三连微错位掌声 + 温暖木腔）。"""
    dur = 0.18
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    raw_l = bandpass_fft(rng.standard_normal(n).astype(np.float32), 950.0, 4400.0, order=3, sr=sr)
    raw_r = bandpass_fft(rng.standard_normal(n).astype(np.float32), 1020.0, 4600.0, order=3, sr=sr)

    env = np.zeros(n, dtype=np.float32)
    for delay_s, amp, decay in [(0.000, 0.65, 0.011), (0.009, 0.78, 0.013), (0.019, 1.00, 0.048)]:
        dt = np.maximum(0.0, t - delay_s)
        mask = (t >= delay_s).astype(np.float32)
        env += mask * amp * np.minimum(1.0, dt / 0.0015) * np.exp(-dt / decay)

    wood = 0.28 * np.sin(2.0 * np.pi * (215.0 * np.exp(-t / 0.03)) * t) * np.minimum(1.0, t / 0.0015) * np.exp(-t / 0.028)
    out = np.zeros((n, 2), dtype=np.float32)
    out[:, 0] = raw_l * env * 0.42 + wood
    out[:, 1] = raw_r * env * 0.42 + wood
    return out


def synth_hihat(rng: np.random.Generator, is_open: bool = False, sr: int = SAMPLE_RATE) -> np.ndarray:
    """丝滑清脆、不扎耳的高频金属砂锤/踩镲。"""
    dur = 0.19 if is_open else 0.065
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    nz = bandpass_fft(rng.standard_normal(n).astype(np.float32), 6200.0, 12200.0, order=4, sr=sr)
    shimmer = (
        0.12 * np.sin(2.0 * np.pi * 6840.0 * t)
        + 0.09 * np.sin(2.0 * np.pi * 8370.0 * t)
        + 0.07 * np.sin(2.0 * np.pi * 10120.0 * t)
    )
    decay = 0.075 if is_open else 0.017
    env = np.minimum(1.0, t / 0.0018) * np.exp(-t / decay) * np.clip((dur - t) / 0.012, 0.0, 1.0)
    return ((nz * 0.52 + shimmer * 0.25) * env).astype(np.float32)


def synth_rhodes_chord(midi_notes: List[int], dur_sec: float, sr: int = SAMPLE_RATE) -> np.ndarray:
    """温暖丝滑的 Y2K City-Pop Fender Rhodes 电钢琴立体声和弦。"""
    n = int(round(sr * dur_sec))
    t = np.arange(n, dtype=np.float32) / sr
    left = np.zeros(n, dtype=np.float32)
    right = np.zeros(n, dtype=np.float32)

    amp_env = np.minimum(1.0, t / 0.014) * (0.68 * np.exp(-t / 1.65) + 0.32 * np.exp(-t / 0.45))
    rel_fade = np.clip((dur_sec - t) / 0.065, 0.0, 1.0)
    amp_env *= rel_fade

    for idx, m_note in enumerate(midi_notes):
        f_base = midi_to_hz(m_note)
        f_l = f_base * (2.0 ** (-3.2 / 1200.0))
        f_r = f_base * (2.0 ** (+3.2 / 1200.0))
        note_scale = 0.85 / max(1.0, math.sqrt(len(midi_notes))) * (0.95 ** idx)

        tine_mod = 0.65 * np.exp(-t / 0.048) * np.sin(2.0 * np.pi * (f_base * 7.0) * t)
        warm_h2 = 0.18 * np.exp(-t / 0.35) * np.sin(2.0 * np.pi * (f_base * 2.0) * t)

        voice_l = np.sin(2.0 * np.pi * f_l * t + tine_mod) + warm_h2
        voice_r = np.sin(2.0 * np.pi * f_r * t + tine_mod) + warm_h2
        left += voice_l * note_scale
        right += voice_r * note_scale

    pan_lfo = 0.14 * np.sin(2.0 * np.pi * 3.8 * t)
    out = np.zeros((n, 2), dtype=np.float32)
    out[:, 0] = left * amp_env * (1.0 + pan_lfo)
    out[:, 1] = right * amp_env * (1.0 - pan_lfo)
    return out


def synth_funky_bass_note(midi_note: int, dur_sec: float, velocity: float = 1.0, sr: int = SAMPLE_RATE) -> np.ndarray:
    """圆润有弹性的 Y2K Future-Funk 合成器贝斯。"""
    n = int(round(sr * dur_sec))
    t = np.arange(n, dtype=np.float32) / sr
    f0 = midi_to_hz(midi_note)
    f_curve = f0 * (1.0 + 0.035 * np.exp(-t / 0.012))
    ph = 2.0 * np.pi * np.cumsum(f_curve) / sr

    env = np.minimum(1.0, t / 0.005) * np.exp(-t / max(0.14, dur_sec * 0.85))
    env *= np.clip((dur_sec - t) / 0.022, 0.0, 1.0)

    sig = (
        1.00 * np.sin(ph)
        + 0.36 * np.sin(2.0 * ph) * np.exp(-t / 0.11)
        + 0.11 * np.sin(3.0 * ph) * np.exp(-t / 0.055)
    )
    return (np.tanh(sig * 1.18) * env * velocity * 0.55).astype(np.float32)


def synth_crystal_bell(midi_note: int, dur_sec: float = 0.42, sr: int = SAMPLE_RATE) -> np.ndarray:
    """清透梦幻的 Y2K 像素风铃/水晶钟琴点缀音。"""
    n = int(round(sr * dur_sec))
    t = np.arange(n, dtype=np.float32) / sr
    f0 = midi_to_hz(midi_note)
    env = np.minimum(1.0, t / 0.003) * np.exp(-t / 0.16) * np.clip((dur_sec - t) / 0.03, 0.0, 1.0)
    tone = (
        0.76 * np.sin(2.0 * np.pi * f0 * t + 0.35 * np.exp(-t / 0.03) * np.sin(2.0 * np.pi * f0 * 3.0 * t))
        + 0.24 * np.sin(2.0 * np.pi * (f0 * 2.0) * t) * np.exp(-t / 0.09)
    )
    return (tone * env).astype(np.float32)


def synth_whip_whoosh(rng: np.random.Generator, dur_sec: float = 0.72, pan_dir: int = 1, sr: int = SAMPLE_RATE) -> np.ndarray:
    """清脆干净的 3D 甩镜切镜 Whoosh + 落地轻盈弹性 Pop（立体声动态声像扫掠）。"""
    n = int(round(sr * dur_sec))
    t = np.arange(n, dtype=np.float32) / sr
    u = t / max(1e-4, dur_sec)

    nz_mid = bandpass_fft(rng.standard_normal(n).astype(np.float32), 380.0, 1450.0, order=3, sr=sr)
    nz_hi = bandpass_fft(rng.standard_normal(n).astype(np.float32), 1200.0, 4200.0, order=3, sr=sr)

    bell_mid = np.sin(np.pi * np.clip(u, 0.0, 1.0)) ** 1.8
    bell_hi = np.exp(-((u - 0.52) / 0.19) ** 2)

    f_air = 65.0 + 75.0 * bell_hi
    ph_air = 2.0 * np.pi * np.cumsum(f_air) / sr
    low_swoosh = np.sin(ph_air) * bell_mid * 0.22

    pan = np.clip(0.5 + 0.42 * pan_dir * (2.0 * u - 1.0), 0.05, 0.95)
    mono = nz_mid * bell_mid * 0.24 + nz_hi * bell_hi * 0.28 + low_swoosh

    out = np.zeros((n, 2), dtype=np.float32)
    out[:, 0] = mono * np.sqrt(1.0 - pan)
    out[:, 1] = mono * np.sqrt(pan)

    pop_t0 = dur_sec * 0.90
    dt = np.maximum(0.0, t - pop_t0)
    pop_mask = (t >= pop_t0).astype(np.float32)
    f_pop = 320.0 + 460.0 * (1.0 - np.exp(-dt / 0.012))
    ph_pop = 2.0 * np.pi * np.cumsum(f_pop * pop_mask) / sr
    pop_sig = pop_mask * np.sin(ph_pop) * np.minimum(1.0, dt / 0.002) * np.exp(-dt / 0.032) * 0.22
    out[:, 0] += pop_sig
    out[:, 1] += pop_sig
    return out


def synth_snap_lock(sr: int = SAMPLE_RATE) -> np.ndarray:
    """末帧归正啪地吸合定格音效：干净利落的磁吸落锁轻响 + 温暖 Fmaj9 收尾泛音。"""
    dur = 0.85
    n = int(sr * dur)
    t = np.arange(n, dtype=np.float32) / sr
    f_click = 92.0 + 420.0 * np.exp(-t / 0.010)
    ph = 2.0 * np.pi * np.cumsum(f_click) / sr
    click = np.sin(ph) * np.minimum(1.0, t / 0.0018) * np.exp(-t / 0.045) * 0.35

    chord = synth_rhodes_chord([65, 69, 72, 76, 79], dur_sec=dur, sr=sr) * 0.48
    chord[:, 0] += click
    chord[:, 1] += click
    return chord


def synthesize_y2k_bgm(
    duration_sec: float = DEFAULT_DURATION,
    bpm: float = DEFAULT_BPM,
    poster_count: int = 4,
    sr: int = SAMPLE_RATE,
) -> np.ndarray:
    """生成完整立体声 Y2K City-Pop / Future-Funk 节拍音轨 (shape=(N, 2), float32 in [-1, 1])。"""
    total_n = int(round(duration_sec * sr))
    rng = np.random.default_rng(20270310)

    beat = 60.0 / bpm
    step16 = beat * 0.25
    bar_dur = beat * 4.0

    if poster_count <= 1 or duration_sec <= 6.0:
        s = duration_sec / 4.0
        t_drop = 0.45 * s
        t_macro = 2.05 * s
        t_snap = max(t_drop + 0.5, 3.35 * s)
        whip_times: List[float] = []
    else:
        scale_t = duration_sec / 21.8
        t_drop = 0.80 * scale_t
        t_macro = 4.75 * scale_t
        t_relay_start = 8.50 * scale_t
        t_relay_end = 20.20 * scale_t
        steps = max(1, poster_count - 1)
        step_span = (t_relay_end - t_relay_start) / steps
        whip_times = [t_relay_start + i * step_span for i in range(steps)]
        t_snap = 21.18 * scale_t

    drums_bus = np.zeros((total_n, 2), dtype=np.float32)
    music_bus = np.zeros((total_n, 2), dtype=np.float32)
    fx_bus = np.zeros((total_n, 2), dtype=np.float32)
    sidechain_triggers: List[float] = []

    kick_main = synth_kick(sr=sr, punch=1.0)
    kick_ghost = synth_kick(sr=sr, punch=0.62)
    clap_sample = synth_clap(rng, sr=sr)
    hat_closed = synth_hihat(rng, is_open=False, sr=sr)
    hat_open = synth_hihat(rng, is_open=True, sr=sr)

    if t_drop > 0.22:
        intro_chord = synth_rhodes_chord([65, 69, 72, 76, 79], dur_sec=t_drop + 0.12, sr=sr)
        intro_chord = one_pole_lowpass(intro_chord, cutoff_hz=2100.0, sr=sr)
        n_intro = intro_chord.shape[0]
        swell = np.linspace(0.32, 0.88, n_intro, dtype=np.float32)[:, None]
        add_clip(music_bus, intro_chord * swell, 0.0, 0.42, 0.42)

        riser_notes = [72, 76, 79, 81, 84]
        for i, mn in enumerate(riser_notes):
            tn = t_drop * (0.18 + 0.72 * (i / len(riser_notes)))
            bell = synth_crystal_bell(mn, dur_sec=0.34, sr=sr)
            pan = 0.3 + 0.4 * (i / max(1, len(riser_notes) - 1))
            add_clip(fx_bus, bell, tn, 0.16 * (1.2 - pan), 0.16 * (0.4 + pan))

    add_clip(fx_bus, synth_sub_drop(sr=sr), t_drop, 0.85, 0.85)

    progression: List[Tuple[List[int], List[Tuple[float, int, float]], List[Tuple[float, int]]]] = [
        (
            [65, 69, 72, 76, 79],
            [(0.0, 41, 0.72), (0.75, 41, 0.22), (1.5, 53, 0.45), (2.0, 41, 0.72), (3.0, 48, 0.48), (3.5, 45, 0.45)],
            [(0.5, 84), (1.5, 81), (2.75, 79), (3.5, 84)],
        ),
        (
            [64, 67, 71, 74, 78],
            [(0.0, 40, 0.72), (1.0, 47, 0.45), (1.5, 52, 0.45), (2.0, 40, 0.72), (2.75, 40, 0.22), (3.25, 43, 0.65)],
            [(0.5, 83), (1.75, 79), (2.5, 76), (3.5, 83)],
        ),
        (
            [62, 65, 69, 72, 76],
            [(0.0, 38, 0.72), (0.75, 38, 0.22), (1.5, 50, 0.45), (2.0, 38, 0.72), (3.0, 45, 0.45), (3.5, 48, 0.45)],
            [(0.5, 81), (1.5, 77), (2.75, 81), (3.5, 84)],
        ),
        (
            [62, 65, 69, 71, 76],
            [(0.0, 43, 0.72), (1.0, 50, 0.45), (1.5, 55, 0.45), (2.0, 36, 0.72), (3.0, 48, 0.45), (3.5, 43, 0.45)],
            [(0.5, 79), (1.5, 83), (2.5, 84), (3.25, 88)],
        ),
    ]

    groove_end = min(duration_sec - 0.35, t_snap)
    bar_idx = 0
    while True:
        bar_t0 = t_drop + bar_idx * bar_dur
        if bar_t0 >= groove_end - 0.08:
            break
        chord_notes, bass_pat, bell_pat = progression[bar_idx % len(progression)]

        for half in (0.0, 2.0 * beat):
            th = bar_t0 + half
            if th < groove_end - 0.12:
                cdur = min(2.05 * beat, groove_end - th + 0.08)
                rc = synth_rhodes_chord(chord_notes, dur_sec=cdur, sr=sr)
                add_clip(music_bus, rc, th, 0.48, 0.48)

        for b_off, b_midi, b_dur_beats in bass_pat:
            tb = bar_t0 + b_off * beat
            if tb < groove_end - 0.06:
                bn = synth_funky_bass_note(b_midi, dur_sec=min(b_dur_beats * beat, groove_end - tb), sr=sr)
                add_clip(music_bus, bn, tb, 0.78, 0.78)

        for c_off, c_midi in bell_pat:
            tc = bar_t0 + c_off * beat
            if tc < groove_end - 0.06:
                cb = synth_crystal_bell(c_midi, dur_sec=0.38, sr=sr)
                add_clip(music_bus, cb, tc, 0.15, 0.12)
                add_clip(music_bus, cb, tc + 0.75 * beat, 0.05, 0.10)
                add_clip(music_bus, cb, tc + 1.50 * beat, 0.06, 0.03)

        kick_beats = [(0.0, True), (1.0, True), (1.75, False), (2.0, True), (3.0, True)]
        if bar_idx % 2 == 1:
            kick_beats.append((3.5, False))
        for kb, is_strong in kick_beats:
            tk = bar_t0 + kb * beat
            if tk < groove_end - 0.04:
                add_clip(drums_bus, kick_main if is_strong else kick_ghost, tk, 0.76, 0.76)
                if is_strong:
                    sidechain_triggers.append(tk)

        for cb_beat in (1.0, 3.0):
            tcl = bar_t0 + cb_beat * beat
            if tcl < groove_end - 0.04:
                add_clip(drums_bus, clap_sample, tcl, 0.64, 0.64)

        for s16 in range(16):
            swing = 0.014 if (s16 % 2 == 1) else 0.0
            thh = bar_t0 + s16 * step16 + swing
            if thh >= groove_end - 0.03:
                continue
            if s16 % 4 == 2:
                add_clip(drums_bus, hat_open, thh, 0.34, 0.38)
            elif s16 % 2 == 0 or s16 in (7, 15):
                vel = 0.26 if (s16 % 2 == 0) else 0.16
                add_clip(drums_bus, hat_closed, thh, vel * 1.06, vel * 0.94)

        bar_idx += 1

    if t_macro < duration_sec - 0.6:
        for i, mn in enumerate([79, 84, 88, 91]):
            bell = synth_crystal_bell(mn, dur_sec=0.52, sr=sr)
            add_clip(fx_bus, bell, t_macro + i * 0.065, 0.13, 0.16)

    whip_dur = 0.74 if duration_sec >= 12.0 else 0.45
    for w_idx, tw in enumerate(whip_times):
        pan_dir = 1 if (w_idx % 2 == 0) else -1
        whoosh = synth_whip_whoosh(rng, dur_sec=whip_dur, pan_dir=pan_dir, sr=sr)
        add_clip(fx_bus, whoosh, tw, 0.92, 0.92)

    if t_snap < duration_sec - 0.15:
        add_clip(fx_bus, synth_snap_lock(sr=sr), t_snap, 0.78, 0.78)

    sc_env = np.ones(total_n, dtype=np.float32)
    duck_len = int(0.19 * sr)
    dt_sc = np.arange(duck_len, dtype=np.float32) / sr
    duck_curve = 1.0 - 0.40 * np.minimum(1.0, dt_sc / 0.008) * (0.5 + 0.5 * np.cos(np.pi * dt_sc / 0.19))
    for tk in sidechain_triggers:
        i0 = int(round(tk * sr))
        if 0 <= i0 < total_n:
            l_sc = min(duck_len, total_n - i0)
            sc_env[i0 : i0 + l_sc] = np.minimum(sc_env[i0 : i0 + l_sc], duck_curve[:l_sc])

    music_bus *= sc_env[:, None]

    music_bus = one_pole_lowpass(music_bus, cutoff_hz=11800.0, sr=sr)
    master = drums_bus * 0.92 + music_bus * 0.88 + fx_bus * 0.90
    master = np.tanh(master * 0.92)

    fade_in_n = min(total_n, int(0.008 * sr))
    if fade_in_n > 1:
        master[:fade_in_n] *= np.linspace(0.0, 1.0, fade_in_n, dtype=np.float32)[:, None]

    fade_out_sec = min(0.80, duration_sec * 0.25)
    fade_out_n = min(total_n, int(round(fade_out_sec * sr)))
    if fade_out_n > 1:
        u_fo = np.linspace(0.0, 1.0, fade_out_n, dtype=np.float32)
        fo_curve = 0.5 * (1.0 + np.cos(np.pi * u_fo))
        master[-fade_out_n:] *= fo_curve[:, None]

    rms = float(np.sqrt(np.mean(master ** 2)) + 1e-9)
    target_rms = 10.0 ** (-15.5 / 20.0)
    gain = target_rms / rms
    master *= gain
    peak = float(np.max(np.abs(master)) + 1e-9)
    if peak > 0.84:
        master = np.tanh(master / 0.84) * 0.84

    return master.astype(np.float32)


def write_wav_16bit(out_path: Path, stereo_sig: np.ndarray, sr: int = SAMPLE_RATE) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pcm = np.clip(np.round(stereo_sig * 32767.0), -32767, 32767).astype("<i2")
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="免版权 120 BPM Y2K City-Pop / Future-Funk 动感电子节拍合成器")
    p.add_argument("--out", type=str, required=True, help="输出立体声 WAV 路径")
    p.add_argument("--duration", type=float, default=DEFAULT_DURATION, help="总时长秒数 (默认 21.8)")
    p.add_argument("--bpm", type=float, default=DEFAULT_BPM, help="节拍速度 BPM (默认 120)")
    p.add_argument("--posters", type=int, default=4, help="配合运镜卡点的海报张数 (默认 4)")
    p.add_argument("--sr", type=int, default=SAMPLE_RATE, help="采样率 Hz (默认 48000)")
    return p.parse_args()


def main() -> int:
    args = parse_args()
    out_wav = Path(args.out).resolve()
    stereo = synthesize_y2k_bgm(
        duration_sec=args.duration,
        bpm=args.bpm,
        poster_count=max(1, args.posters),
        sr=args.sr,
    )
    write_wav_16bit(out_wav, stereo, sr=args.sr)
    peak_db = 20.0 * math.log10(float(np.max(np.abs(stereo))) + 1e-9)
    rms_db = 20.0 * math.log10(float(np.sqrt(np.mean(stereo ** 2))) + 1e-9)
    print(
        f"[synth_y2k_beat] OK {args.duration:.2f}s @ {args.bpm:.0f}BPM ({args.sr}Hz stereo) "
        f"peak={peak_db:.2f}dBFS rms={rms_db:.2f}dBFS -> {out_wav}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
