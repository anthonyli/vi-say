# 跨路线交付清单

用于完整视频项目的最后交付，包括自编 Three.js/Remotion 工程；不改变渲染器的 schema，不把“文件齐全”混同视听验收。单独委托一段文案、单张海报或样片时，按[单项清单](#单项清单)检查。

## 从制作开始维护

从 `assets/acceptance/delivery.template.json` 复制到 `work/<项目>/delivery.json`。完整自媒体有旁白项目默认交付 video、audio、script、captions、poster_16x9、poster_4x3、poster_3x4、publishing_copy、delivery_note。先列范围，文件完成后填写实际路径和 SHA256。只有用户明确不需要或任务本就不适用时才填 omissions 的 reason 与 basis；不能因尚未做完而省略。已有授权和偏好直接沿用，不新增一次审批。

复用已确认海报时填写旧版文件的真实路径与哈希，不为凑齐清单再次生图。旧清单允许合集时，核实文件实际包含各项内容。新制中文发布稿单独交付。最终回复同时提供视频和配套入口。跨版本引用在交付说明列清楚。只有用户明确要求 ZIP 时才打包，包内须包含约定的实际文件。

## 开场与片尾的文本漏项

模板含小龙系列默认开场和留言、关注、点赞的 `text_requirements`。其他系列按项目约定替换或删除这些文本项；用户明确省略时记录依据，不强加小龙。每项指定 role 和 any_of（至少出现一个文本）；可对 script 或 captions 做相同检查，别拿发布稿里的三连替代视频脚本。此检查仅证明稿件含文字，最终声音是否读出、字幕是否出现、画面是否有对应引导仍按互动片尾节点实际核对。

## 执行

### 将已确认的前审转为正式发布交付

这一步适用于已确认前审并要求正式交付的有旁白自媒体项目。独立单项直接按[单项清单](#单项清单)核验。

```sh
python scripts/production.py promote-delivery outputs/episode/前审/v1/delivery.json \
  work/episode/release/delivery.json --request '用户确认预览并要求生成成片的原话'
python scripts/production.py check-delivery work/episode/release/delivery.json --handoff
```

共用预览入口 `review`、`preview-html` 和 `publish-preview` 随每个编号版本生成 `delivery.json`，记录 HTML 入口、存在的播放器和时间轴，以及本版 media/ 下每份素材的路径与哈希。已有专用清单时沿用。交接时指向用户看过的具体版本。老项目前审缺少清单时，可用实际文件和哈希补建，注明补录时间与范围。

`promote-delivery` 创建新清单并保留基线哈希。正式清单采用 `self_media_narrated`，自动列入三张海报与发布文案，同时保留前审的附加交付项。命令只登记范围和已有文件，缺项先留空。制作完成后填写实际路径、哈希和海报生成记录，再检查同一份正式清单。

已有 MP4 默认按哈希复用。如果它只是 MP4 样片，追加 `--change video` 为正式成片留出空位。WebM 等前审代理可以用于单项前审，转正式清单时会自动留空视频项。正式检查要求 `video` 指向 `.mp4` 文件，核对容器标识并用 FFmpeg 读取视频流的首个数据包。把 WebM 改名为 MP4 仍会被拦截。此项检查不判断画质或整片可播放性。

其他获准重做的既有交付项也可用 `--change` 指定。已填文件须通过原有校验，仍未填写的制作项可以随清单转入下一阶段。正式交付重新核对前审中暂缓的标准项目，符合当次约定的免责项继续用 `omissions` 记明理由和依据。

### 核验交付文件

```sh
python scripts/production.py check-delivery work/episode/delivery.json \
  --output work/episode/delivery-check.json
```

可独立运行 `scripts/check_delivery.py`；海报尺寸检查依赖 Pillow，统一入口另需已有生产环境依赖。清单中的相对路径以清单目录解析。图像检查允许比例相对误差2%。

`--output` 使用独立的报告路径。与当前清单、修订基线、交付产物或检查所用的提示词、参考素材和录屏文件指向同一文件时，命令以 2 退出。

- 0：范围内文件非空、SHA256匹配、海报可读且比例匹配；**不表示质量通过或已经发布**。
- 1：缺文件、文件已变化、比例错误等不完整状态。已授权的缺项继续补齐；可先提供预览，但说明缺什么，不能称完整交付。
- 2：清单格式、输入或运行错误。

### 单项清单

独立单项或明确缩小范围时使用 `profile=custom`。设置非空的 `required`、`scope_reason` 和 `scope_basis`。其中 `scope_basis.kind` 取 `standalone_artifact` 或 `explicit_partial_request`，`scope_basis.request` 写实际请求原话。字段记录来源，检查器无法认证原话真实性。

按本次委托填写 `artifacts`。检查器会核对 `required` 和 `artifacts` 中的所有项。用完整模板新建单项清单时，移除无关的空项和不适用的 `text_requirements`。例如只要横竖两版宣传片时，`required` 可写 `["video_16x9", "video_9x16"]`，在 `artifacts` 下分别写入两份文件的路径和 SHA256。直接运行 `check-delivery`，跳过 `promote-delivery`，不加 `--handoff`。

### 完整自媒体交付

已有录屏、自编工程或本次只修视频都不改变原完整项目的交付范围。保留 `self_media_narrated`，复用已完成的产物，只补齐或替换受影响项。该配置固定检查完整角色，漏列 `artifacts` 仍会报错。用户明确要求 ZIP 时再增加对应角色。重渲、换字幕或补文案后核实变更并更新哈希，避免自动刷新旧哈希掩盖内容变化。

完整有旁白自媒体项目交付回复使用 `--handoff`。成功时列出可点击的文件入口及独立 TXT 发布稿全文，缺少发布稿、海报或其他范围内的文件时输出具体错误并以非零状态退出。`--output` 仍保存机器可读报告。回复引用发布稿本身，用户要可复制文案时一并贴出标题、正文和话题。

各类型的最终交付都要主动运行 `check-delivery`。它不会拦截外部渲染脚本。视听质量按[交付检查](../common/delivery.md)和适用的 `check_acceptance.py` 核验。

## 海报与片头

发布海报（poster_16x9/poster_4x3/poster_3x4）与视频片头（可选intro_frame）分开登记。片头截图不能冒充三比例海报，海报生成也不授权改视频。[交付模板](../../assets/acceptance/delivery.template.json)和 `promote-delivery` 新建或补齐的发布稿使用 `titled-zh-text`，按[发布文案示例](../common/publishing-copy.md#交付格式)保存为独立的 `发布文案.txt`。复用已有旧稿时保留原格式。

发布海报的 `artifact` 另带 `generation={method:"imagegen",prompt:{path,sha256},references:[{path,sha256}]}`。按实际调用结果填写。检查器只验证提示词与参考图的路径和哈希，生成来源、构图和生成次数按[海报规范](../common/poster.md)核对。脚本草稿不占正式海报角色，重复检查不触发重新生图。

## 录屏交付

使用双语录屏导出计划时在清单中登记 `recorded_edit`，值为[原声录屏计划](recorded-video.md#双语成片与有声片尾)路径。检查读取最终 MP4（`video`）和双语 SRT（`captions`），核对 MP4 的可解码帧数、时间戳和有声区间，同时检查引入与播放的先后、原字幕区间、收束句及有声互动。后续修订继续保留 `recorded_edit`。

漫画完整录屏使用 `recorded_story`（相对清单的时间轴路径）接入 `check_recorded_story.py`，交付检查同时核对封面、字幕高亮输入、完整原片覆盖和实际WAV内部长静音。不能以仅文件齐全代替这些检查；本检查仍不认证视听质量。

漫画录屏交付检查现会校验真实源视频帧数/时长、时间轴WAV与交付WAV一致，并从最终MP4抽取音轨检查首尾及中间长静音。音轨文字与听感、画面是否实际高亮、海报是否由某工具生成仍需相应证据与目视/听审；不能将元数据检查表述为自动质量认证。原产物发生变化会报哈希错误，先辨明修改来源，不自动重算旧清单来消除错误。

## 局部修订的可执行保护

在修改产物之前执行 `python scripts/production.py revise-delivery BASELINE.json REVISION.json --change poster_3x4 --change publishing_copy --request '本次用户原话'`。脚本先检查基线，再继承完整交付范围；未列在 `--change` 中的产物用原哈希锁定。`check-delivery REVISION.json` 会拦住改动视频、删除未授权角色、偷换范围或修改基线等情况，即使重新填写了新视频哈希也不能通过。输出清单拒绝覆盖。角色列表和原话是可审查输入，脚本不能认证人是否准确转述用户；基线文件须保留，不能事后改写。
