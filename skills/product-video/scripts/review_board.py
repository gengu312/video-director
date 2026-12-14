"""Generate a self-contained offline HTML review board for frame-accurate box annotations."""

import argparse
from fractions import Fraction
import http.server
import json
import mimetypes
import os
from pathlib import Path
import shutil
import subprocess
import sys
from urllib.parse import quote

from timeline import load_timeline


def probe_video(video):
    """Read video metadata via ffprobe when available."""
    if not shutil.which("ffprobe"):
        return {}
    raw = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate,nb_frames,duration",
        "-show_entries", "format=duration",
        "-of", "json", str(video)
    ], timeout=30)
    parsed = json.loads(raw)
    streams = parsed.get("streams") or []
    stream = streams[0] if streams else {}
    rate = stream.get("avg_frame_rate") or "0/1"
    fps = float(Fraction(rate)) if "/" in rate and rate.split("/")[1] != "0" else 0.0
    duration = stream.get("duration") or (parsed.get("format") or {}).get("duration")
    return {
        "width": int(stream["width"]) if stream.get("width") else None,
        "height": int(stream["height"]) if stream.get("height") else None,
        "fps": round(fps, 6) if fps > 0 else None,
        "duration": float(duration) if duration else None,
        "frames": int(stream["nb_frames"]) if str(stream.get("nb_frames", "")).isdigit() else None,
    }


def safe_json_for_script(data):
    """Serialize JSON safely for inline HTML <script> embedding."""
    return (json.dumps(data, ensure_ascii=False, allow_nan=False)
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
            .replace("&", "\\u0026")
            .replace("\u2028", "\\u2028")
            .replace("\u2029", "\\u2029"))


HTML_TEMPLATE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Video Director 审片台</title>
<style>
:root{--bg:#0d1016;--panel:#151a23;--card:#1b2230;--line:#283244;--text:#e6ecf5;--muted:#8d9ab0;--accent:#4f8cff;--danger:#ff5566;--warn:#f5a623;--ok:#34c77b}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:13px/1.5 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;height:100vh;display:flex;flex-direction:column;overflow:hidden}
header{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:10px 16px;background:var(--panel);border-bottom:1px solid var(--line);flex-shrink:0}
header .brand{display:flex;align-items:center;gap:10px;font-weight:600;font-size:14px}
header .badge{font-size:11px;color:var(--muted);background:var(--card);border:1px solid var(--line);border-radius:999px;padding:2px 8px;font-weight:400}
header .actions{display:flex;gap:8px;flex-wrap:wrap}
button,select,input,textarea{font:inherit;color:var(--text);background:var(--card);border:1px solid var(--line);border-radius:6px;padding:6px 10px}
button{cursor:pointer;transition:background .15s,border-color .15s}
button:hover{background:#232c3d;border-color:#3a4a66}
button.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:500}
button.primary:hover{background:#3c7bf0}
button.danger{color:#ff8a96;border-color:#532630}
button.small{padding:4px 8px;font-size:12px}
main{display:grid;grid-template-columns:minmax(0,1fr) 360px;flex:1;min-height:0}
.stage-col{display:flex;flex-direction:column;min-height:0;border-right:1px solid var(--line)}
.viewport{position:relative;flex:1;min-height:0;display:flex;align-items:center;justify-content:center;background:#05070b;overflow:hidden;user-select:none}
video{max-width:100%;max-height:100%;display:block;background:#000}
canvas#overlay{position:absolute;inset:0;width:100%;height:100%;cursor:crosshair}
.empty-video{position:absolute;inset:0;display:none;flex-direction:column;align-items:center;justify-content:center;gap:10px;background:rgba(5,7,11,.88);text-align:center;padding:24px}
.empty-video.show{display:flex}
.hud{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 14px;background:var(--panel);border-top:1px solid var(--line);flex-wrap:wrap}
.hud-group{display:flex;align-items:center;gap:6px;flex-wrap:wrap}
.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px}
.pill{background:var(--card);border:1px solid var(--line);border-radius:6px;padding:3px 8px;color:var(--text)}
.pill.shot{border-color:#35528a;color:#9cc0ff}
.caption-bar{padding:6px 14px;background:#111621;border-top:1px solid var(--line);color:#cbd5e6;min-height:31px;display:flex;align-items:center;gap:10px;font-size:12px}
.caption-bar .label{color:var(--muted);flex-shrink:0}
.timeline-wrap{padding:10px 14px 12px;background:var(--panel);border-top:1px solid var(--line);flex-shrink:0}
.scrubber-wrap{position:relative;height:22px;display:flex;align-items:center}
input[type=range].scrubber{width:100%;margin:0;padding:0;accent-color:var(--accent);background:transparent;border:none}
.marker-layer{position:absolute;left:0;right:0;top:0;bottom:0;pointer-events:none}
.marker-dot{position:absolute;top:2px;width:8px;height:8px;border-radius:50%;transform:translateX(-50%);background:var(--warn);border:1px solid #000}
.marker-dot.blocker{background:var(--danger)}
.shots-track{display:flex;height:26px;gap:2px;margin-top:6px;border-radius:6px;overflow:hidden;background:#0a0d13}
.shot-seg{display:flex;align-items:center;justify-content:center;padding:0 6px;font-size:11px;color:#b8c6dd;background:#1d2738;cursor:pointer;overflow:hidden;white-space:nowrap;text-overflow:ellipsis;border:1px solid transparent}
.shot-seg:hover{background:#27354d}
.shot-seg.active{background:#24437a;border-color:var(--accent);color:#fff;font-weight:600}
.sidebar{display:flex;flex-direction:column;min-height:0;background:var(--panel)}
.composer{padding:12px;border-bottom:1px solid var(--line);display:flex;flex-direction:column;gap:8px}
.composer .row{display:flex;gap:8px;align-items:center}
.composer .row>*{flex:1}
.composer textarea{width:100%;min-height:66px;resize:vertical}
.box-hint{font-size:12px;color:var(--muted);display:flex;justify-content:space-between;align-items:center;gap:8px}
.notes-head{display:flex;align-items:center;justify-content:space-between;padding:10px 12px 6px;font-weight:600;font-size:12px;color:var(--muted)}
.notes-list{flex:1;overflow:auto;padding:6px 12px 14px;display:flex;flex-direction:column;gap:8px}
.note-card{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:9px 10px;cursor:pointer;display:flex;flex-direction:column;gap:5px}
.note-card:hover{border-color:#3b4d6d}
.note-card.active{border-color:var(--accent);background:#1d283b}
.note-meta{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:11px;color:var(--muted)}
.tag{display:inline-block;padding:1px 6px;border-radius:4px;font-size:11px;border:1px solid var(--line)}
.tag.blocker{background:rgba(255,85,102,.15);border-color:rgba(255,85,102,.45);color:#ff8a96}
.tag.suggestion{background:rgba(245,166,35,.14);border-color:rgba(245,166,35,.4);color:#ffd07d}
.note-text{font-size:12.5px;white-space:pre-wrap;word-break:break-word}
.note-foot{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:11px;color:var(--muted)}
.toast{position:fixed;bottom:18px;left:50%;transform:translateX(-50%);background:#1c2a42;border:1px solid var(--accent);color:#fff;padding:8px 14px;border-radius:8px;opacity:0;pointer-events:none;transition:opacity .2s;z-index:20}
.toast.show{opacity:1}
.shortcut-tip{font-size:11px;color:var(--muted);padding:6px 12px;border-top:1px solid var(--line)}
@media (max-width:960px){main{grid-template-columns:1fr;grid-template-rows:55vh 1fr}.stage-col{border-right:none;border-bottom:1px solid var(--line)}}
</style>
</head>
<body>
<header>
  <div class="brand">
    <span>Video Director 审片台</span>
    <span class="badge mono" id="metaBadge"></span>
  </div>
  <div class="actions">
    <input type="file" id="videoPicker" accept="video/*" hidden>
    <input type="file" id="importPicker" accept="application/json,.json" hidden>
    <button class="small" id="btnPickVideo">更换本地视频</button>
    <button class="small" id="btnImport">导入返工单</button>
    <button class="small" id="btnDownload">下载 rework.json</button>
    <button class="small primary" id="btnCopyPrompt">复制 AI 返工指令</button>
  </div>
</header>
<main>
  <section class="stage-col">
    <div class="viewport" id="viewport">
      <video id="video" playsinline preload="metadata"></video>
      <canvas id="overlay"></canvas>
      <div class="empty-video" id="emptyVideo">
        <div>未自动加载视频文件（可能是移动了 HTML 位置或浏览器限制）。</div>
        <button class="primary" id="btnPickVideoOverlay">选择本地视频文件</button>
      </div>
    </div>
    <div class="caption-bar">
      <span class="label">当前事件</span>
      <span id="eventReadout">无时间轴事件</span>
    </div>
    <div class="hud">
      <div class="hud-group">
        <button class="small" id="btnPlay">播放 / 暂停</button>
        <button class="small" id="btnPrev10">-10帧</button>
        <button class="small" id="btnPrev1">-1帧</button>
        <button class="small" id="btnNext1">+1帧</button>
        <button class="small" id="btnNext10">+10帧</button>
        <select id="speedSelect" class="small" aria-label="播放倍速">
          <option value="0.5">0.5x</option>
          <option value="1" selected>1.0x</option>
          <option value="1.5">1.5x</option>
          <option value="2">2.0x</option>
        </select>
      </div>
      <div class="hud-group mono">
        <span class="pill" id="timeReadout">00:00.000</span>
        <span class="pill" id="frameReadout">F 0</span>
        <span class="pill shot" id="shotReadout">未绑定镜头</span>
      </div>
    </div>
    <div class="timeline-wrap">
      <div class="scrubber-wrap">
        <input type="range" class="scrubber" id="scrubber" min="0" max="1" step="0.001" value="0">
        <div class="marker-layer" id="markerLayer"></div>
      </div>
      <div class="shots-track" id="shotsTrack"></div>
    </div>
  </section>
  <aside class="sidebar">
    <form class="composer" id="noteForm">
      <div class="box-hint">
        <span id="boxStatus">在视频画面上拖动可画红框，或直接写当前帧批注</span>
        <button type="button" class="small" id="btnClearBox">清框</button>
      </div>
      <div class="row">
        <select id="categoryInput" aria-label="问题分类">
          <option value="visual">视觉 / 排版</option>
          <option value="text">文字 / 字幕</option>
          <option value="pacing">节奏 / 运镜</option>
          <option value="audio">声音 / 对齐</option>
          <option value="defect">穿帮 / 遮挡</option>
        </select>
        <select id="severityInput" aria-label="严重程度">
          <option value="blocker">阻断（必改）</option>
          <option value="suggestion" selected>建议（优化）</option>
        </select>
      </div>
      <textarea id="commentInput" placeholder="例如：这里副标题字号太小，手机上看清吃力，建议放大到 42px 并右移避开主体"></textarea>
      <div class="row">
        <button type="submit" class="primary">添加批注（当前帧）</button>
      </div>
    </form>
    <div class="notes-head">
      <span id="notesCount">批注清单 (0)</span>
      <button type="button" class="small danger" id="btnClearAll">清空</button>
    </div>
    <div class="notes-list" id="notesList"></div>
    <div class="shortcut-tip">快捷键：空格 播放/暂停 · ←/→ 单帧步进 · Shift+←/→ 10帧 · 画面拖框即定位 · Esc 清框</div>
  </aside>
</main>
<div class="toast" id="toast"></div>
<script>
const CONFIG = __CONFIG_JSON__;
const video = document.getElementById("video");
const canvas = document.getElementById("overlay");
const ctx = canvas.getContext("2d");
const scrubber = document.getElementById("scrubber");
const markerLayer = document.getElementById("markerLayer");
const shotsTrack = document.getElementById("shotsTrack");
const notesList = document.getElementById("notesList");
const emptyVideo = document.getElementById("emptyVideo");

const state = {
  fps: CONFIG.fps || 30,
  draftBox: null,
  drawing: false,
  startPt: null,
  selectedId: null,
  notes: []
};
const STORAGE_KEY = "vd_review_board_v1:" + (CONFIG.storageKey || "default");

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.remove("show"), 2200);
}

function fmtTime(sec) {
  if (!Number.isFinite(sec) || sec < 0) sec = 0;
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  const ms = Math.round((sec - Math.floor(sec)) * 1000);
  return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0") + "." + String(ms).padStart(3, "0");
}

function currentFrame() {
  return Math.max(0, Math.round((video.currentTime || 0) * state.fps));
}

function findShot(frame) {
  const shots = (CONFIG.timeline && CONFIG.timeline.shots) || [];
  for (const s of shots) {
    if (frame >= s.start && frame < s.end) return s;
  }
  if (shots.length && frame >= shots[shots.length - 1].end) return shots[shots.length - 1];
  return null;
}

function activeEvents(frame) {
  const events = (CONFIG.timeline && CONFIG.timeline.events) || [];
  const caps = [];
  const near = [];
  for (const ev of events) {
    if (ev.type === "caption" && frame >= ev.frame && frame < ev.end) {
      caps.push(ev.text);
    } else if (Math.abs(ev.frame - frame) <= Math.max(2, Math.round(state.fps * 0.1))) {
      near.push(ev.name ? `${ev.type}:${ev.name}` : ev.type);
    }
  }
  const parts = [];
  if (caps.length) parts.push("字幕「" + caps.join(" / ") + "」");
  if (near.length) parts.push("标记[" + near.join(", ") + "]");
  return parts.length ? parts.join(" · ") : "无事件";
}

function videoRect() {
  const cw = canvas.width, ch = canvas.height;
  const vw = video.videoWidth || CONFIG.width || 16;
  const vh = video.videoHeight || CONFIG.height || 9;
  const scale = Math.min(cw / vw, ch / vh);
  const rw = vw * scale, rh = vh * scale;
  return { x: (cw - rw) / 2, y: (ch - rh) / 2, w: rw, h: rh, vw, vh };
}

function resizeCanvas() {
  const rect = canvas.getBoundingClientRect();
  canvas.width = Math.max(1, Math.round(rect.width));
  canvas.height = Math.max(1, Math.round(rect.height));
  drawOverlay();
}

function drawBox(box, color, label) {
  const r = videoRect();
  const x = r.x + box.x * r.w;
  const y = r.y + box.y * r.h;
  const w = box.w * r.w;
  const h = box.h * r.h;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 2.5;
  ctx.fillStyle = color === "#ff5566" ? "rgba(255,85,102,0.14)" : "rgba(79,140,255,0.14)";
  ctx.fillRect(x, y, w, h);
  ctx.strokeRect(x, y, w, h);
  if (label) {
    ctx.font = "12px -apple-system,sans-serif";
    const tw = ctx.measureText(label).width + 10;
    const ly = y > 22 ? y - 20 : y + 4;
    ctx.fillStyle = color;
    ctx.fillRect(x, ly, tw, 18);
    ctx.fillStyle = "#fff";
    ctx.fillText(label, x + 5, ly + 13);
  }
  ctx.restore();
}

function drawOverlay() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  const frame = currentFrame();
  for (const n of state.notes) {
    if (!n.box) continue;
    const isSel = n.id === state.selectedId;
    if (isSel || Math.abs(n.frame - frame) <= 1) {
      const color = n.severity === "blocker" ? "#ff5566" : "#f5a623";
      drawBox(n.box, isSel ? "#4f8cff" : color, "#" + n.seq);
    }
  }
  if (state.draftBox) {
    drawBox(state.draftBox, "#ff5566", "新框选");
  }
}

function updateBoxStatus() {
  const el = document.getElementById("boxStatus");
  if (!state.draftBox) {
    el.textContent = "在视频画面上拖动可画红框，或直接写当前帧批注";
  } else {
    const b = state.draftBox;
    el.textContent = `已框选 x=${b.x} y=${b.y} w=${b.w} h=${b.h}`;
  }
}

function saveLocal() {
  try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state.notes)); } catch (_) {}
}

function loadLocal() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      if (Array.isArray(parsed)) state.notes = parsed;
    }
  } catch (_) {}
}

function renumber() {
  state.notes.sort((a, b) => a.frame - b.frame || a.id.localeCompare(b.id));
  state.notes.forEach((n, idx) => { n.seq = idx + 1; });
}

function renderMarkers() {
  markerLayer.textContent = "";
  const dur = video.duration || CONFIG.duration || ((CONFIG.timeline && CONFIG.timeline.durationFrames) ? CONFIG.timeline.durationFrames / state.fps : 0);
  if (!dur) return;
  for (const n of state.notes) {
    const dot = document.createElement("span");
    dot.className = "marker-dot" + (n.severity === "blocker" ? " blocker" : "");
    dot.style.left = Math.min(100, Math.max(0, (n.timeSec / dur) * 100)) + "%";
    markerLayer.appendChild(dot);
  }
}

function renderShots() {
  shotsTrack.textContent = "";
  const shots = (CONFIG.timeline && CONFIG.timeline.shots) || [];
  if (!shots.length) {
    shotsTrack.style.display = "none";
    return;
  }
  shotsTrack.style.display = "flex";
  const total = CONFIG.timeline.durationFrames || shots[shots.length - 1].end;
  const frame = currentFrame();
  for (const s of shots) {
    const seg = document.createElement("div");
    seg.className = "shot-seg" + (frame >= s.start && frame < s.end ? " active" : "");
    seg.style.flexGrow = String(Math.max(1, s.end - s.start));
    seg.style.flexBasis = ((s.end - s.start) / total * 100).toFixed(2) + "%";
    seg.textContent = s.id;
    seg.title = `${s.id}: F${s.start}-F${s.end} (${(s.start / state.fps).toFixed(2)}s-${(s.end / state.fps).toFixed(2)}s)`;
    seg.addEventListener("click", () => {
      video.pause();
      video.currentTime = s.start / state.fps + 0.0001;
      syncHud();
    });
    shotsTrack.appendChild(seg);
  }
}

const CAT_LABELS = { visual: "视觉/排版", text: "文字/字幕", pacing: "节奏/运镜", audio: "声音/对齐", defect: "穿帮/遮挡" };

function renderNotes() {
  renumber();
  document.getElementById("notesCount").textContent = `批注清单 (${state.notes.length})`;
  notesList.textContent = "";
  for (const n of state.notes) {
    const card = document.createElement("div");
    card.className = "note-card" + (n.id === state.selectedId ? " active" : "");
    const meta = document.createElement("div");
    meta.className = "note-meta";
    const left = document.createElement("span");
    left.className = "mono";
    left.textContent = `#${n.seq} · ${fmtTime(n.timeSec)} · F${n.frame}` + (n.shotId ? ` · ${n.shotId}` : "");
    const tag = document.createElement("span");
    tag.className = "tag " + n.severity;
    tag.textContent = n.severity === "blocker" ? "阻断" : "建议";
    meta.append(left, tag);

    const body = document.createElement("div");
    body.className = "note-text";
    body.textContent = n.comment;

    const foot = document.createElement("div");
    foot.className = "note-foot";
    const info = document.createElement("span");
    info.textContent = (CAT_LABELS[n.category] || n.category) + (n.box ? ` · 框(${n.box.x},${n.box.y},${n.box.w},${n.box.h})` : " · 整帧");
    const del = document.createElement("button");
    del.type = "button";
    del.className = "small danger";
    del.textContent = "删除";
    del.addEventListener("click", (e) => {
      e.stopPropagation();
      state.notes = state.notes.filter((x) => x.id !== n.id);
      if (state.selectedId === n.id) state.selectedId = null;
      saveLocal();
      renderNotes();
      renderMarkers();
      drawOverlay();
    });
    foot.append(info, del);
    card.append(meta, body, foot);
    card.addEventListener("click", () => {
      state.selectedId = n.id;
      video.pause();
      video.currentTime = n.timeSec;
      syncHud();
      renderNotes();
    });
    notesList.appendChild(card);
  }
  renderMarkers();
}

function syncHud() {
  const t = video.currentTime || 0;
  const f = currentFrame();
  const s = findShot(f);
  document.getElementById("timeReadout").textContent = fmtTime(t);
  document.getElementById("frameReadout").textContent = "F " + f;
  document.getElementById("shotReadout").textContent = s ? "镜头: " + s.id : "未绑定镜头";
  document.getElementById("eventReadout").textContent = activeEvents(f);
  if (Number.isFinite(video.duration) && video.duration > 0) {
    scrubber.max = String(video.duration);
    scrubber.value = String(t);
  }
  renderShots();
  drawOverlay();
}

function stepFrames(delta) {
  video.pause();
  const target = Math.max(0, Math.min(video.duration || 1e9, (currentFrame() + delta) / state.fps + 0.0001));
  video.currentTime = target;
  syncHud();
}

function buildPayload() {
  renumber();
  const affectedShots = Array.from(new Set(state.notes.map((n) => n.shotId).filter(Boolean)));
  return {
    schema: "video-director.rework.v1",
    video: CONFIG.videoName,
    fps: state.fps,
    width: video.videoWidth || CONFIG.width || null,
    height: video.videoHeight || CONFIG.height || null,
    affectedShots,
    annotations: state.notes.map((n) => ({
      seq: n.seq,
      shotId: n.shotId,
      frame: n.frame,
      timeSec: n.timeSec,
      category: n.category,
      severity: n.severity,
      comment: n.comment,
      box: n.box,
      pixelBox: n.pixelBox || null
    }))
  };
}

function buildPromptText() {
  const payload = buildPayload();
  const lines = [
    `请根据以下审片台批注修改视频（${payload.video}），优先只改动受影响的镜头${payload.affectedShots.length ? "（" + payload.affectedShots.join(", ") + "）" : ""}，并用 render_segments.py 局部重渲验证：`,
    ""
  ];
  for (const a of payload.annotations) {
    const loc = a.box ? `区域[x=${a.box.x}, y=${a.box.y}, w=${a.box.w}, h=${a.box.h}]` : "整帧";
    const shot = a.shotId ? `镜头 ${a.shotId}` : "未分镜";
    lines.push(`${a.seq}. [${a.severity === "blocker" ? "阻断" : "建议"}][${CAT_LABELS[a.category] || a.category}] ${shot} · ${fmtTime(a.timeSec)} (F${a.frame}) · ${loc}：${a.comment}`);
  }
  lines.push("", "```json", JSON.stringify(payload, null, 2), "```");
  return lines.join("\\n");
}

function toNormalizedPoint(evt) {
  const rect = canvas.getBoundingClientRect();
  const cx = evt.clientX - rect.left;
  const cy = evt.clientY - rect.top;
  const vr = videoRect();
  const nx = Math.max(0, Math.min(1, (cx - vr.x) / vr.w));
  const ny = Math.max(0, Math.min(1, (cy - vr.y) / vr.h));
  return { x: nx, y: ny };
}

canvas.addEventListener("mousedown", (e) => {
  if (e.button !== 0) return;
  video.pause();
  state.drawing = true;
  state.startPt = toNormalizedPoint(e);
  state.draftBox = null;
  drawOverlay();
});

window.addEventListener("mousemove", (e) => {
  if (!state.drawing || !state.startPt) return;
  const pt = toNormalizedPoint(e);
  const x = Math.min(state.startPt.x, pt.x);
  const y = Math.min(state.startPt.y, pt.y);
  const w = Math.abs(pt.x - state.startPt.x);
  const h = Math.abs(pt.y - state.startPt.y);
  if (w > 0.01 && h > 0.01) {
    state.draftBox = {
      x: Number(x.toFixed(4)),
      y: Number(y.toFixed(4)),
      w: Number(w.toFixed(4)),
      h: Number(h.toFixed(4))
    };
  }
  updateBoxStatus();
  drawOverlay();
});

window.addEventListener("mouseup", () => {
  if (!state.drawing) return;
  state.drawing = false;
  state.startPt = null;
  updateBoxStatus();
  drawOverlay();
  if (state.draftBox) document.getElementById("commentInput").focus();
});

document.getElementById("btnClearBox").addEventListener("click", () => {
  state.draftBox = null;
  updateBoxStatus();
  drawOverlay();
});

document.getElementById("noteForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const comment = document.getElementById("commentInput").value.trim();
  if (!comment) {
    toast("请先填写批注内容");
    return;
  }
  const f = currentFrame();
  const shot = findShot(f);
  const vw = video.videoWidth || CONFIG.width || 0;
  const vh = video.videoHeight || CONFIG.height || 0;
  const box = state.draftBox ? { ...state.draftBox } : null;
  const pixelBox = (box && vw && vh) ? {
    x: Math.round(box.x * vw), y: Math.round(box.y * vh),
    w: Math.round(box.w * vw), h: Math.round(box.h * vh)
  } : null;
  const item = {
    id: String(Date.now()) + "-" + Math.random().toString(16).slice(2, 6),
    seq: state.notes.length + 1,
    shotId: shot ? shot.id : null,
    frame: f,
    timeSec: Number((f / state.fps).toFixed(3)),
    category: document.getElementById("categoryInput").value,
    severity: document.getElementById("severityInput").value,
    comment,
    box,
    pixelBox
  };
  state.notes.push(item);
  state.selectedId = item.id;
  state.draftBox = null;
  document.getElementById("commentInput").value = "";
  updateBoxStatus();
  saveLocal();
  renderNotes();
  drawOverlay();
  toast("已添加批注 #" + item.seq);
});

document.getElementById("btnPlay").addEventListener("click", () => {
  if (video.paused) video.play().catch(() => {}); else video.pause();
});
document.getElementById("btnPrev10").addEventListener("click", () => stepFrames(-10));
document.getElementById("btnPrev1").addEventListener("click", () => stepFrames(-1));
document.getElementById("btnNext1").addEventListener("click", () => stepFrames(1));
document.getElementById("btnNext10").addEventListener("click", () => stepFrames(10));
document.getElementById("speedSelect").addEventListener("change", (e) => {
  video.playbackRate = Number(e.target.value) || 1;
});
scrubber.addEventListener("input", () => {
  video.pause();
  video.currentTime = Number(scrubber.value) || 0;
  syncHud();
});

document.getElementById("btnClearAll").addEventListener("click", () => {
  if (!state.notes.length) return;
  state.notes = [];
  state.selectedId = null;
  saveLocal();
  renderNotes();
  drawOverlay();
  toast("已清空批注");
});

document.getElementById("btnDownload").addEventListener("click", () => {
  const blob = new Blob([JSON.stringify(buildPayload(), null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = "rework.json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  toast("已下载 rework.json");
});

document.getElementById("btnCopyPrompt").addEventListener("click", async () => {
  const text = buildPromptText();
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制 AI 返工指令");
  } catch (_) {
    const area = document.createElement("textarea");
    area.value = text;
    document.body.appendChild(area);
    area.select();
    document.execCommand("copy");
    area.remove();
    toast("已复制 AI 返工指令");
  }
});

function pickVideo() { document.getElementById("videoPicker").click(); }
document.getElementById("btnPickVideo").addEventListener("click", pickVideo);
document.getElementById("btnPickVideoOverlay").addEventListener("click", pickVideo);
document.getElementById("videoPicker").addEventListener("change", (e) => {
  const file = e.target.files && e.target.files[0];
  if (!file) return;
  video.src = URL.createObjectURL(file);
  emptyVideo.classList.remove("show");
  toast("已载入本地视频: " + file.name);
});

document.getElementById("btnImport").addEventListener("click", () => {
  document.getElementById("importPicker").click();
});
document.getElementById("importPicker").addEventListener("change", async (e) => {
  const file = e.target.files && e.target.files[0];
  if (!file) return;
  try {
    const parsed = JSON.parse(await file.text());
    const list = Array.isArray(parsed.annotations) ? parsed.annotations : [];
    state.notes = list.map((a, idx) => ({
      id: "imp-" + idx + "-" + Date.now(),
      seq: idx + 1,
      shotId: a.shotId || null,
      frame: Number(a.frame) || 0,
      timeSec: Number(a.timeSec) || 0,
      category: a.category || "visual",
      severity: a.severity === "blocker" ? "blocker" : "suggestion",
      comment: String(a.comment || ""),
      box: a.box || null,
      pixelBox: a.pixelBox || null
    }));
    saveLocal();
    renderNotes();
    drawOverlay();
    toast(`已导入 ${state.notes.length} 条批注`);
  } catch (_) {
    toast("无法解析返工单 JSON");
  }
});

window.addEventListener("keydown", (e) => {
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
  if (e.code === "Space") { e.preventDefault(); document.getElementById("btnPlay").click(); }
  else if (e.code === "ArrowLeft") { e.preventDefault(); stepFrames(e.shiftKey ? -10 : -1); }
  else if (e.code === "ArrowRight") { e.preventDefault(); stepFrames(e.shiftKey ? 10 : 1); }
  else if (e.code === "Escape") { state.draftBox = null; updateBoxStatus(); drawOverlay(); }
});

video.addEventListener("loadedmetadata", () => {
  emptyVideo.classList.remove("show");
  resizeCanvas();
  syncHud();
});
video.addEventListener("timeupdate", syncHud);
video.addEventListener("seeked", syncHud);
video.addEventListener("error", () => emptyVideo.classList.add("show"));
window.addEventListener("resize", resizeCanvas);

function init() {
  const badgeParts = [CONFIG.videoName];
  if (CONFIG.width && CONFIG.height) badgeParts.push(`${CONFIG.width}×${CONFIG.height}`);
  badgeParts.push(`${state.fps} fps`);
  document.getElementById("metaBadge").textContent = badgeParts.join(" · ");
  loadLocal();
  if (CONFIG.videoSrc) video.src = CONFIG.videoSrc;
  else emptyVideo.classList.add("show");
  renderShots();
  renderNotes();
  resizeCanvas();
  syncHud();
}
init();
</script>
</body>
</html>
"""


def build_html(video, output, timeline_path=None, video_src=None):
    video = video.resolve(strict=True)
    if not video.is_file():
        raise ValueError("视频路径必须是已有文件")
    output = output.parent.resolve() / output.name
    if output.suffix.lower() != ".html" or output.is_symlink():
        raise ValueError("请指定安全的 .html 输出路径")
    if output == video:
        raise ValueError("输出路径不能与视频文件相同")

    timeline = load_timeline(timeline_path) if timeline_path else None
    meta = probe_video(video)
    fps = (timeline["fps"] if timeline else None) or meta.get("fps") or 30
    rel_video = video_src if video_src is not None else quote(
        os.path.relpath(video, output.parent).replace("\\", "/"), safe="/")
    config = {
        "videoName": video.name,
        "videoSrc": rel_video,
        "fps": fps,
        "width": meta.get("width"),
        "height": meta.get("height"),
        "duration": meta.get("duration"),
        "storageKey": f"{video.name}:{video.stat().st_size}",
        "timeline": timeline,
    }
    return HTML_TEMPLATE.replace("__CONFIG_JSON__", safe_json_for_script(config))


def serve_board(video, html_text, port):
    video = video.resolve(strict=True)
    mime = mimetypes.guess_type(video.name)[0] or "video/mp4"
    html_bytes = html_text.encode("utf-8")
    size = video.stat().st_size

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html_bytes)))
                self.end_headers()
                self.wfile.write(html_bytes)
                return
            if self.path == "/video":
                rng = self.headers.get("Range")
                start, end = 0, size - 1
                status = 200
                if rng and rng.startswith("bytes="):
                    part = rng[6:].split(",")[0].strip()
                    a, b = part.split("-", 1)
                    if a:
                        start = max(0, int(a))
                    if b:
                        end = min(size - 1, int(b))
                    if start > end or start >= size:
                        self.send_error(416)
                        return
                    status = 206
                length = end - start + 1
                self.send_response(status)
                self.send_header("Content-Type", mime)
                self.send_header("Accept-Ranges", "bytes")
                if status == 206:
                    self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                self.send_header("Content-Length", str(length))
                self.end_headers()
                with video.open("rb") as stream:
                    stream.seek(start)
                    remaining = length
                    while remaining > 0:
                        chunk = stream.read(min(262144, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
                return
            self.send_error(404)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
    actual_port = server.server_address[1]
    print(f"审片台已启动: http://127.0.0.1:{actual_port}/ （仅暴露当前审片页与指定视频，按 Ctrl+C 停止）", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main():
    parser = argparse.ArgumentParser(description="生成离线单文件视频画框审片台，可选本地只读预览服务")
    parser.add_argument("video", type=Path, help="本地成片视频路径")
    parser.add_argument("-o", "--output", type=Path, help="输出的离线 HTML 审片台路径")
    parser.add_argument("--timeline", type=Path, help="可选时间轴 JSON，用于显示镜头分区与事件")
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖已有 HTML 文件")
    parser.add_argument("--serve", action="store_true", help="仅在本机 127.0.0.1 启动临时只读审片服务")
    parser.add_argument("--port", type=int, default=0, help="--serve 使用的本地端口（默认随机空闲端口）")
    args = parser.parse_args()

    if not args.output and not args.serve:
        parser.error("请至少指定 -o/--output 生成离线审片台，或使用 --serve 本地预览")

    if args.output:
        out = args.output.parent.resolve() / args.output.name
        if out.exists() and (not out.is_file() or not args.overwrite):
            raise ValueError("输出文件已存在，请更换路径或加 --overwrite")
        html = build_html(args.video, out, args.timeline)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(html, encoding="utf-8")
        print(out)

    if args.serve:
        serve_html = build_html(args.video, Path("review_board.html"), args.timeline, video_src="/video")
        serve_board(args.video, serve_html, args.port)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit(f"Review board failed: {error}") from error
