# 按镜头渲染 Remotion

使用 Python 3.9+、Node、FFmpeg 和 ffprobe。项目需已装好本地 `node_modules/.bin/remotion`、匹配的浏览器和依赖。脚本不调用 `npx`，不安装依赖。Remotion 自身可能下载浏览器或访问远程资源。只运行可信项目，使用可信素材，项目代码和配置会以当前用户权限执行。

在仓库根目录操作。直接使用 `examples/timeline.json`。示例 `Films.jsx` 的 `Dune` 为 1600×900、30 fps、210 帧。下方仅演示最小结构。

```json
{
  "fps": 30,
  "durationFrames": 210,
  "shots": [
    {"id": "intro", "start": 0, "end": 90, "props": {}},
    {"id": "end", "start": 90, "end": 210, "props": {}}
  ],
  "events": [{"frame": 0, "type": "beat"}]
}
```

```bash
mkdir -p examples/out
python3 skills/product-video/scripts/timeline.py examples/timeline.json \
  --srt examples/out/dune.srt --clicks examples/out/markers.wav
render_dune() {
  python3 skills/product-video/scripts/render_segments.py \
    --project examples --entry Films.jsx --composition Dune \
    --timeline examples/timeline.json "$@"
}
render_dune --mode preview --max-seconds 3 --output examples/out/trial.mp4
render_dune --mode preview --audio examples/out/markers.wav --output examples/out/preview.mp4
render_dune --mode final --output examples/out/final.mp4
```

超过 45 秒的长片建议先用 `--max-seconds 30` 试渲前段（或用 `--shots intro,finish` 只导出指定镜头），确认节奏与字号后再跑全片。试渲过的镜头与全片共用同一份缓存键，直接 `reuse` 不重复渲染。非连续的 `--shots` 子集不支持直接混入整片 `--audio`。

`motion` 提供动画起点，`voice` 标记实际旁白起点，`beat` 和 `sfx` 标记节拍及音效，`caption` 需要 `end`、`text`。事件按全片帧号排序，同一帧可有多条。示例中 `tagline`、`notes` 控制文字显现。移动关键字时同时调整对应画面、字幕和声音标记；改配音后按实际字级时间重算，脚本不会自动识别旁白。`--clicks` 只生成对拍提示音，正式版请替换为实际混音。SRT 是外挂字幕。使用新的输出路径，避免覆盖旧的字幕和声音。

- 若有配音字级时间戳（JSON 或 SRT），可在分镜草稿里给镜头和事件写 `atWord`（可选 `occurrence`、`offsetSec`），用 `python3 scripts/timeline.py draft.json --words words.json --auto-captions --out timeline.json` 编译为精确帧时间轴，改词重配音后无需重算帧号。
- `--entry` 相对项目根目录解析，解析符号链接后必须仍在项目内。其余相对路径从命令运行目录解析。使用单独的 `.mp4` 输出路径。重新生成同名文件加 `--overwrite`，通过检查后才替换原文件。拒绝输出到符号链接或缓存内。
- 默认 `preview` 为半尺寸、H.264 CRF 28，`final` 为原尺寸、CRF 18。确保缩放后的宽高为偶数。项目注册的帧率和时长应与时间轴一致，所有镜头保持相同画幅与编码参数。
- 镜头按顺序连续覆盖全片，`end` 排他。第一段渲染全片第 0–89 帧，第二段从 90 开始。`useCurrentFrame()` 沿用全片时间。每段传入该镜头的 `props`，保留键 `cues` 由脚本填入该段事件数组，`frame` 仍是全片帧号。第 90 帧节拍只给第二段，跨段 `caption` 字幕会传给所有与它重叠的镜头。Dune 可用 `brand`、`line` 测试文案变化，响应事件需要组件自行读取 `cues`。
- 分段一律静音。需要声音时加 `--audio mix.wav`，提供从第 0 帧开始的整片混音。FFmpeg 直接拼接视频，取独立音频第一条音轨编码为 AAC，短则补静音，长则截到片尾。交付前听查结尾。组件内音频不会保留。

## 断点续渲和缓存

中断后重跑原命令，`reuse` 表示复用，`render` 表示重渲。每段通过 ffprobe 检查后独立写入项目的 `.render-segments/`，复用前核对 SHA-256。建议把该目录排除在版本控制和交付包之外。缓存包含可还原画面的片段，使用支持硬链接的本地文件系统，不与不可信用户共享，避免并发改动同一项目。停止所有渲染后可删除该目录释放空间。

只改一个镜头的 `props`、编号、区间或段内事件，受影响的段会重渲。更换独立音轨只需重新合成。全片帧率、时长、模式、入口、合成 ID、项目代码或公共资源变化会使整组缓存失效。时间轴和独立音轨须作为独立输入，避免组件直接导入它们。

脚本按内容扫描项目内常见代码、配置、锁文件、`.env*`、`src/` 和 `public/`，跳过 `.git/`、`node_modules/`（单独检查 CLI 入口和版本清单）、`out/`、`dist/`、`build/`、`__pycache__/`、缓存和目录符号链接。无关配置变化也可能触发整片重渲。外部依赖、系统字体、浏览器、环境变量、远端素材、未扫描的文件和跨镜头状态无法可靠追踪。此类变化后用 `--refresh` 强制重渲。保证动画可由帧号和输入独立重现，跨段转场需要的状态应显式传给两段。
