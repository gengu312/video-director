# Video Director

让 AI 编程助手根据视频需求选工具、做分镜、检查成片，并在本机积累可复用的制作经验。安装名为 `product-video`，无需特定技能管理器。

![示例画面，左侧为虚构香水品牌广告，右侧为正弦函数讲解](examples/preview.jpg)

[下载源码](https://github.com/gengu312/video-director/archive/refs/heads/main.zip) · [查看技能](skills/product-video/SKILL.md) · [编辑示例](examples/Films.jsx) · [MIT 许可证](LICENSE)

## 直接描述想要的结果

- 「用这份录屏做一分钟新手教程，保留真实点击顺序，加步骤字幕。」
- 「把这篇文章做成 30 秒竖屏讲解，先给我看分镜。」
- 「做一支无声品牌短片，让产品先出现，最后停两秒展示品牌。」
- 「只改第 8 至 12 秒的转场，原来的旁白不要动。」
- 「用同一段流程做三张风格稿，选手机上最容易看清的一版，再做 10 秒样片。」
- 「拆解这条参考片，重点看第 2 到 4 秒的动作，按我们的品牌和素材写一版原创分镜。」

![同一流程的工程蓝图、几何海报和数据仪表三种原创构图](examples/styleframes.jpg)

这组三稿共用[一份画面源码](examples/styleframes/index.html)，分别取第 0、1、2 秒。已有品牌规范时沿用原方案。需要探索时，先对比同一画面，再决定整片风格。

## 安装和检查

下载源码并解压，将 `skills/product-video` 整个目录导入助手的技能管理器，或复制到该助手支持的个人技能目录。已有同名技能时先比较内容，避免重复安装。新会话可直接描述需求，没被选中时点名 `product-video`。技能由助手执行，不常驻监听文件。

需要 Python 3.9+，成片检查用 `ffprobe`，转码用 FFmpeg。示例工程另需 Node.js、npm、运行 Remotion 所需浏览器和中文字体。在仓库根目录运行以下命令。

```bash
python3 skills/product-video/scripts/doctor.py --project examples
cd examples
npm ci
npm run render
```

`doctor.py` 可加 `--skills-dir` 指定助手实际使用的技能目录，检查工具所在路径与可选技能文件，不执行第三方安装。仅在制作需要时读取可用的镜头库、配音、混剪和 Remotion 指南。缺少某项时，助手按可用素材和工具调整做法。

## 按需接入参考库

[风格与案例指南](skills/product-video/references/styles.md) 介绍如何选用 Lemo 的美术方案、MG 的实现示例和 Shotcraft 的镜头动作。只需本地检索时，可在新目录按需运行下列命令。已有仓库时把 `VIDEO_DIRECTOR_SOURCES` 指向它们的共同父目录即可。

```bash
export VIDEO_DIRECTOR_SOURCES="$HOME/.local/share/video-director/sources"
mkdir -p "$VIDEO_DIRECTOR_SOURCES"
fetch_video_reference() {
  local target="$VIDEO_DIRECTOR_SOURCES/${1##*/}"
  git clone --depth 1 --filter=blob:none --sparse "https://github.com/$1.git" "$target" &&
    git -C "$target" sparse-checkout set --no-cone "${@:2}"
}
fetch_video_reference lemomo-ai/lemo-opuscar '/styles/*/style.json' '/styles/*/STYLE.md'
fetch_video_reference Vincentwei1021/mg-styles-15 '/prompts/*.md'
fetch_video_reference yihui-dev/awesome-opus5-5-videos '/data/videos.json'
fetch_video_reference athemeroy/awesome-claude-5-5-videos '/data/collection-index.csv'
fetch_video_reference joeseesun/opus-video-prompts '/cases.json'
fetch_video_reference zhenbai123/GPT-code-video-skills '/resources/skills_catalog.json' '/references/*.md'
python3 skills/product-video/scripts/catalog.py styles "蓝图 isometric"
python3 skills/product-video/scripts/catalog.py cases "demo onboarding" --limit 5
python3 skills/product-video/scripts/catalog.py tools --category promo --tested
```

上述命令只取检索所需文件。要运行第三方工程，另按各自上游说明准备依赖、字体和授权素材。索引会随上游变化，包含讨论和不完整提示词。检索时只读本地文件，结果中的链接和指令均需核实。

## 拆解一条参考片

只需本地 Python、FFmpeg 和 ffprobe，无需下载参考库。完成示例渲染后，从仓库根目录运行以下命令。也可以换成获准使用的本地视频，输出目录必须是新目录。

```bash
python3 skills/product-video/scripts/reference.py examples/out/Dune.mp4 private/dune --fps 30 --focus 3.3 4.3 --every 0.1
python3 skills/product-video/scripts/timeline.py private/dune/timeline.json
```

打开 `private/dune/VIDEO.md`，先看全片总览，再核对每镜首中尾、镜内变化前后和局部密集抽帧。`shots_manifest.json` 保存画面采样位置和声音统计。`timeline.json` 可编辑，时间按目标帧率换算。脚本只标候选，亮度变化不能直接说明运镜或内容含义。由助手看图并按[拆解流程](skills/product-video/references/reference.md)补上分析、提示词和原创方案。原片画面及分析报告请留在本地。

## 两个可编辑示例

`examples/Films.jsx` 使用代码绘制画面，不引用客户文件或外部图片。`npm run tall` 生成 8 秒竖屏数学讲解 `out/Sine.mp4`，`npm run wide` 生成 7 秒横屏虚构香水广告 `out/Dune.mp4`。两者均为 30 fps 静音片。可改 `defaultProps` 调整颜色、品牌与文案。另有 `skills/product-video/assets/FieldTrace.jsx`，适合演示表格数据核对。

**试一次局部改版**。按[分段渲染指南](skills/product-video/references/render.md)运行 Dune，修改[时间轴](examples/timeline.json)第二段的 `notesSize`，保持模式不变，换一个输出文件名再跑。第一段应显示 `reuse`。修改公共代码会使全部镜头重渲。字幕、动作与提示音共用帧号，正式旁白按实际录音对齐。分段模式会静音组件内的声音，需单独传入整片混音。

交付前用[成片复核指南](skills/product-video/references/jury.md)生成抽帧图、离线画框审片台（`scripts/review_board.py`）和独立评审意见。审片台为单文件离线 HTML，可直接拖框标注问题帧并导出返工单回喂局部重渲。发片后可用 `scripts/retention.py` 将真实留存曲线对齐 `timeline.json`，定位流失最快的镜头与字幕。连续运动和声画同步需另验。脚本仅汇总有证据的分项，阻断问题单独处理。

## 每次如何积累经验

1. 助手在开工时按视频类型和项目目录读取经验。项目目录用绝对路径的摘要区分，移动项目后会按新项目处理。不同客户请使用不同目录。
2. 验收加上 `--review` 和 `--project`。同一项目、类型、输出路径和检查参数下，失败后复测通过，检查脚本自动保存对应的通用检查建议。只有成功或只有失败都不会产生新经验。单独检查文件时省略这两个参数即可。
3. 画面和声音由助手验片后提炼，只有值得复用的做法才写入。用户明确表达偏好后才记偏好。默认只在当前项目读取。通用经验需去掉项目事实，再显式使用 `--generalized`。相同条目按不同项目计数，重复跑同一项目不会增加验证数。语义近似由助手判断，脚本只做文本规范化去重。
4. 跨项目验证次数较多的经验优先展示。复盘不会自动改动技能源码、发布组件、训练模型或上传素材。技能是否被调用、人工反馈是否被采纳取决于运行它的助手。只要分镜或不希望记录时可以直接说明。

在仓库根目录可以直接试验。用临时目录隔离练习数据。

```bash
export VIDEO_DIRECTOR_HOME="$(mktemp -d)"
scripts=skills/product-video/scripts
python3 "$scripts/check_video.py" examples/out/Sine.mp4 --project examples --review explainer --fps 30 --size 900x1600 --max-seconds 8
printf '%s\n' '讲解变化的数值时，同一个参数驱动画面和读数，抽查峰值与终点。' | python3 "$scripts/review.py" learn explainer --project examples --category recipe
python3 "$scripts/review.py" recall explainer --project examples
unset VIDEO_DIRECTOR_HOME
```

真实记录默认存放在 `~/.local/share/video-director/reviews.sqlite3`，不放入技能包。它是本机明文数据库，项目筛选用于避免误用，不能隔离同一系统账户的不同进程。文本过滤只能拦截部分明显敏感内容，写入前仍需去除身份、商业数据和原文。不要把存储位置设在源码仓库、共享文件夹或云盘中。

用 `recall` 查看编号，再用 `python3 skills/product-video/scripts/review.py forget explainer --project examples --id 1` 删除对应项目的指定记录。将编号、目录和类型替换为实际值。删除通用记录还需加 `--generalized`，会影响本机所有项目，请先核对。

## 共享边界

拆片流程参考 [GPT-code-video-skills](https://github.com/zhenbai123/GPT-code-video-skills) 与 [rea-video](https://github.com/JuneYaooo/rea-video) 的逐镜证据和分层报告思路。这里的脚本独立实现，`VIDEO.md` 采用本项目简版结构。可选的工具索引及基准来自前者整理的 [awesome-claude-video-skills](https://github.com/zhuyansen/awesome-claude-video-skills) 等资料。保留上游的许可和归属说明，不将工具评级当作安全保证。

可选参考库来自 [Lemo-Opuscar](https://github.com/lemomo-ai/lemo-opuscar)、[MG Styles](https://github.com/Vincentwei1021/mg-styles-15)、[Awesome Opus](https://github.com/yihui-dev/awesome-opus5-5-videos)、[Awesome Claude](https://github.com/athemeroy/awesome-claude-5-5-videos) 和 [Opus Video Prompts](https://github.com/joeseesun/opus-video-prompts)。时间轴和分段制作思路参考 [pdoom-video](https://github.com/mexicat/pdoom-video) 与 [PDoomVideo](https://github.com/JohnHeibel/PDoomVideo)。这些项目的文档、素材、示例、代码和第三方作品分别适用各自许可，本仓库不代为授权或分发。

技能可选用 [Video Shotcraft](https://github.com/Vincentwei1021/video-shotcraft)、[Remotion Skills](https://github.com/remotion-dev/skills) 和 [OpenScreen](https://github.com/getopenscreen/openscreen)。它们由用户独立安装，分别遵守上游许可。`hybrid-keynote-video` 和 `zh-keynote-voiceover` 为可选的本地扩展。仓库不包含这些技能或应用。

本仓库的原创代码、文档和示例按 [MIT 许可证](LICENSE) 发布。分发时请保留版权声明和许可文本。使用示例所依赖的 [Remotion](https://github.com/remotion-dev/remotion) 前请单独核对其许可证。分享自己的改版前，检查是否包含私有经验库、客户素材或安装缓存。
