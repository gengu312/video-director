# 成片复核

先按需求调用 `check_video.py`（可加 `--check-audio-level` 查空音轨与音画时长偏差、`--max-peak-db -0.5` 防爆音削波、`--check-faststart` 查 MP4 `moov` 在前秒开、`--max-freeze 3.5` 查长时间死帧、`--max-blank 0.35` 查意外黑屏、`--check-flicker` 查异常闪屏、`--timeline`/`--srt` 查字幕字数与语速过密），再看首尾、最密字幕和转场前后，检查声音及静音可读性。下列抽帧图只便于定位，无法证明运动流畅或声画同步。用原片连续播放或对齐事件复测。按时间点给出问题、影响、最小改动与复测方法。

```bash
python3 scripts/jury.py --sheet film.mp4 frames.jpg
python3 scripts/jury.py --score review.json
```

重要成片在具备授权和独立评审能力时，向未参与制作的评审者提供交付要求、脱敏成片、必要的片段和时间轴。仅允许读取，禁止改动、上传或代替验收。先核验第一轮问题再调整，有实质修改时再复核一次。两轮仍有阻断问题时交由用户判断。没有独立评审时明确说明是自检。

评审返回下列结构。各字段按上限分别给分，未观察或不适用的项保留 `null`。至少一项有实际证据才可计分。原始得分与已评上限同时展示，不用折算分掩盖缺项。脚本只检查格式和加权汇总，不推断审美质量。

```json
{
  "scores": {
    "visual": null, "story": null, "motion": null, "sync": null,
    "readability": null, "brand": null, "details": null
  },
  "blockers": [],
  "evidence": ""
}
```

视觉 20、信息叙事 20、运动 15、声画同步 15、可读性 15、品牌 10、细节 5。`evidence` 写可核查的时点和理由。隐私泄露、关键业务错误、未授权素材、无法播放或严重遮挡直接放入 `blockers`，任何总分都不能抵消。评审记录留在交付项目私有目录，不把客户内容写入通用复盘。

## 人工画框审片台（本地离线）

需要人工逐帧审片或精准指出画面局部问题时，生成单文件离线 HTML 审片台（零外部依赖、不常驻服务、留在项目私有目录）：

```bash
python3 scripts/review_board.py film.mp4 --timeline timeline.json -o private/review_board.html
```

直接在浏览器打开 `private/review_board.html`（若遇浏览器本地文件限制，可在页面点「选择本地视频」，或加 `--serve` 启动仅暴露当前审片页与视频的 `127.0.0.1` 临时只读预览）：

- 用空格播放/暂停、`←/→` 单帧步进、`Shift+←/→` 10 帧步进，点击下方镜头条快速跳转。
- 在别扭的一帧上直接拖框画红框并写批注，点「复制 AI 返工指令」或「下载 `rework.json`」。
- 将返工单交回助手，优先只修改 `affectedShots` 对应镜头代码，再用 `render_segments.py` 局部重渲。

## 发片后留存时间线复盘

成片发布并获得平台真实完播/留存曲线后，将时间点与留存百分比整理为 `.csv`（含 `second,retention` 列）或 `.json`，对齐当时工程的 `timeline.json`：

```bash
python3 scripts/retention.py private/retention.csv --timeline timeline.json --markdown private/retention_review.md
```

脚本按镜头计算起止留存、每秒流失速率并列出断崖跳出区间对应的 `shotId` 和字幕。确认真实原因后，将不含平台原文和客户信息的通用规律通过 `review.py learn ... --category retention` 写入私有经验库。
