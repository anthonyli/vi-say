# 录屏母版、前审与成片导出

原声取舍、无声配音和接缝检查见[录屏路线](../routes/recorded.md)。下列命令从技能根目录运行，`SKILL_DIR` 指向该目录。

## EDL 与执行

`scripts/prepare_recording.py` 处理一份带真实音轨的源视频。多源须先整理成单源母版，另存各源的时间映射。路径相对 EDL 文件，`fps` 为 12–60 的整数，默认 30。示例秒数换成实际源片时间。

| 字段 | 规则 |
|---|---|
| `segments` | 按成片顺序列出保留区间，`in`、`out` 用源片秒数。用 `reason` 记录人工判断。 |
| `audio_tracks` | 按音轨顺序从 0 编号。默认只取 `[0]`，多音轨未指定时会提示。指定 `[1]` 取第二轨，`[0, 1]` 合并两条独立音轨。已有完整混音时只选混音轨，避免把人声或系统声叠加两遍。 |
| `edit_mode` | 默认 `source_preserving`，拒绝倒序、重叠和非 1 倍速。仅明确要求重排或变速时设为 `editorial`，在 `user_request` 记录原话。速度范围 0.85–1.25。 |
| `continuous_ranges` | 标明必须从入口动作连续展示到结果的源区间。即使选用 `editorial`，也禁止漏段、插入、重复、倒序或变速。 |
| `filler_cuts` | 可选。人工确认的冗余词切除区间，与保留区间不能重叠。 |

```json
{
  "source": "source.mp4",
  "fps": 30,
  "edit_mode": "source_preserving",
  "continuous_ranges": [{"in": 12, "out": 17, "reason": "打开结果并完成展示，保留连续操作"}],
  "filler_cuts": [{"in": 8.7, "out": 9.1, "text": "然后"}],
  "segments": [
    {"in": 1.2, "out": 8.6, "speed": 1, "reason": "保留完整开场"},
    {"in": 10.1, "out": 19.5, "speed": 1, "reason": "去掉重录，保留有效说明"}
  ]
}
```

```sh
python "$SKILL_DIR/scripts/prepare_recording.py" work/task/edit.json --output-dir work/task/edit-v1
```

输出 `master.mov`（H.264＋PCM）、`narration.wav`、`edit-map.json`，重做使用新目录。源时间四舍五入到项目帧。保留区间须有实际画面，超过源画面结尾时需调整 EDL，即使音频更长也会报错。各音轨按源时间戳对齐，晚于画面开始的声音保留开头的静音。拼接后统一处理音量，目标 -16 LUFS。工具检查解码帧数与采样数，映射文件记录所选音轨、保留段与连续区间对应的成片时间。编码和保调变速存在量化误差，按实际 WAV 对齐，另查峰值和听感。

合成时静音播放 `master.mov`，声音用同次处理的 `narration.wav`，有补录时用核对过的最终混音。保留应有的系统声。脚本无法发现漏标的动作或判断语义口误，自编工程也不受此处 EDL 校验保护，需按[连续性检查](../routes/recorded.md#连续性检查)复核。

## 录屏前审

标准 Remotion 时间轴和漫画录屏各有[浏览器前审命令](production.md#浏览器前审)。自编多源工程用 `buildHtmlPreview` 和 `compositionEntry` 生成公共播放器，将实际使用的本地媒体复制或硬链接到暂存目录的 `media/`。以下命令将已构建的预览保存到前审根目录的下一个版本。

```sh
python scripts/production.py publish-preview work/task/preview-stage --output-dir outputs/task/review
```

按实际返回的版本路径交付。自编工程要保留原画幅、帧率、气泡和遮罩，可在确认后用[同一组件导出](production.md#浏览器前审)的 `render-preview.mjs`。下方 `render-recorded-edit` 默认保留正文画幅，奇数宽高为兼容编码向上取偶。选用固定片尾模板时才等比缩放、居中补边到 1920×1080，竖屏需先确认适配效果。气泡须先用[动态信息层](remotion.md)合成到正文母版。

## 双语成片与有声片尾

默认省略 `outro`，正文母版与全片同长。加片尾时，正文母版包含收束句，结束帧就是转场起点。最终 WAV 覆盖全片，包含需要的补录、片尾口播及末尾停留。计划中的秒数采用**最终成片时间**。

| 字段 | 填写 |
| --- | --- |
| `schema_version`、`fps`、`duration` | 版本 1，项目帧率为 12–60 的整数，总时长精确到帧 |
| `captions` | 每条填写 `start`、`end`、`text`、`en`，时间有序且不重叠。中文一行最多 44 字符，英文一行，长句按意群拆分。跨片尾转场的正文字幕会持续显示到原定结束时间 |
| `keywords`、`keywordsEn` | 正文可选双语关键词。片尾默认高亮模板中的留言、关注、点赞及对应英文。每条字幕可分别覆盖中英文关键词，显式填 `[]` 关闭该语言的高亮 |
| `playback` | 按时间顺序列出不重叠的 `start`、`end`，布尔值 `embedded_captions` 为真时该区间不能叠加字幕。默认检查播放区间有声，原本无声的演示明确标 `"audible": false`。有引入时填写早于播放的 `intro:{start,end}` 并配双语字幕，引入仍需有声。无系统播放时填 `[]` |
| `outro.template` | `community-outro-v1`，文案和动作取自 [outro.json](../../assets/production/outro.json) |
| `outro.closing` | 收束句 `start`、`end`，可用 `text` 核对指定台词 |
| `outro.transition` | 帧边界上的 `start`、`end`、真实 GL 效果 `name` 和可选 `params`，积木片尾可用 `gl:GridFlip` |
| `outro.narration`、`outro.actions` | 片尾口播 `start/end`，依模板顺序提供实际词起点 `[{anchor,at}]`。末句后至少留 0.25 秒 |
| `voice` | 全部原声用 `{mode:"original"}` 或省略。补录用 `mode:"current_recording"`，提供 `reference_audio`、`excerpt:{source,start,end}`、`generation_reports`。明确要求其他授权音色时用 `authorized_alternative`，保留参考音频、合成报告与 `user_request`，省略 `excerpt` |

路径相对计划文件。补录样本可以由原录屏或同一录屏剪辑后的原声音轨抽取。按单人连续口播选段，附真实参考转写，调用 [本地配音](local-tts.md)。样本用单声道 PCM16，检查器复抽比对采样数据，并核对合成报告的参考哈希。

```sh
python scripts/production.py check-recorded-edit work/task/timeline.json --plan-only
python scripts/production.py render-recorded-edit work/task/timeline.json \
  --body work/task/body.mov --audio work/task/final-mix.wav \
  --output outputs/task/video.mp4 --srt outputs/task/captions.srt
python scripts/production.py check-recorded-edit work/task/timeline.json \
  --video outputs/task/video.mp4 --srt outputs/task/captions.srt
```

需要本地字体时用 `--font-name` 和 `--font-file`。导出时使用新的 MP4 和 SRT 路径。入口独立解码录屏和 Remotion 片尾再拼接，防止音轨长度掩盖正文视频中断。校验范围包括实际 MP4 的帧数、时间戳、音轨、有声区间及配套字幕。`check-recorded-edit` 通过时退出码为 0，成片验收失败为 1，参数或输入错误为 2。完整交付时在[清单](delivery-check.md)的 `recorded_edit` 字段登记计划路径。
