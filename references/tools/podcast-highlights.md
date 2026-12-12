# 播客精华时间轴与渲染

取材、转述、画面选择和播放检查见[播客路线](../routes/podcast.md)。

## 时间轴与工具

在项目制作目录编写 `timeline.json`，使用 16:9 布局和最终旁白 WAV。资源路径相对该文件。镜头和提示使用 `podcast.shots`、`podcast.highlights`，不能混用顶层 `image`、`video`、`scenes`、`cartoonScenes` 或其他叠加层。字幕填写最终旁白的[双语字幕](../common/captions.md)。

| 字段 | 规则 |
|---|---|
| `duration`、`start`、`end` | 成片秒数。每个镜头和气泡至少占一帧。 |
| `podcast.title`、`podcast.source` | 标题最多 60 字符，默认来源最多 96 字符。 |
| `shots[]` | 从 0 连续覆盖到 `duration`，无空隙或重叠。每段在本地 `image` 与 `video` 中选一种。镜头 `label` 最多 36 字符。 |
| `shots[].videoStart` | 当前视频文件内的入点秒数，默认 0。仅视频可用。 |
| `shots[].sourceTime`、`shots[].source` | 原节目时间码最多 24 字符，仅用于显示。使用预先截取的片段时仍填原节目时间码。其他来源逐镜写 `source` 覆盖默认署名，最多 96 字符。 |
| `highlights[]` | 至少一条，按出现时间排列，不重叠。必填 `label` 和 `text`，分别不超过 26 和 48 字符。可选 `detail` 最多 64 字符。 |

`podcast.calloutStyle` 取 `editorial`（默认，深色圆角、暖色标签、短淡入）或 `comic`（奶白气泡、深描边、硬阴影）。`highlights[].position` 可逐条指定 `top-left`、`top-right`、`bottom-left` 或 `bottom-right`，默认右上。新增样式在[气泡样式表](../../assets/remotion/podcast-callout-styles.mjs)维护，用同一时间轴核对 HTML 和 MP4。

```json
{
  "aspect": "16:9",
  "fps": 30,
  "duration": 8,
  "audio": "narration.wav",
  "podcast": {
    "title": "为什么示例值得先做",
    "source": "节目名 · 访谈片段",
    "calloutStyle": "editorial",
    "shots": [
      {"start": 0, "end": 5, "video": "media/guest-clip.mp4", "sourceTime": "12:04", "label": "节目原画"},
      {"start": 5, "end": 8, "image": "media/example.png", "source": "本片制作", "label": "示意"}
    ],
    "highlights": [
      {"start": 2, "end": 7, "label": "先解决问题", "text": "给用户一个能直接试的例子", "position": "top-right"}
    ]
  },
  "captions": [
    {"start": 2, "end": 5, "text": "先给用户一个能直接试的例子", "en": "Start with an example people can try."}
  ]
}
```

## 校验与导出

从技能根目录按[前审设置](../common/workflow.md#html-前审)执行。首条校验时间轴和本地素材。中间两条构建并启动预览，将 `v1` 换成实际返回的版本。末条导出 MP4 和配套字幕。

```sh
node assets/remotion/render.mjs PROJECT/timeline.json OUTPUT/episode.mp4 --validate-only
node assets/remotion/render.mjs PROJECT/timeline.json PROJECT/review --html-preview
node assets/remotion/preview-server.mjs PROJECT/review/v1 8765
node assets/remotion/render.mjs PROJECT/timeline.json OUTPUT/episode.mp4
```

正式配音输出在时间轴顶部的 `audioReview` 对象内填 `pronunciation` 与 `listening` 两个相对路径，按[真实听审记录](production.md#真实听审记录)绑定音轨。可用 HTML 播放做直接听审，缺少记录时沿用[未听审候选命令](production.md#底层有声小龙门禁)。
