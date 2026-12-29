# 公共制作流程

从[视频类型](../../SKILL.md#按视频类型选择)确定内容和素材处理方式。这里只列跨类型的制作顺序、前审和工具。根据交付范围使用相关环节，局部修订从受影响的环节开始。

## 制作前的项目约定

- 初始化或首次生成旁白时先[选择配音方式](../tools/local-tts.md#首次选择配音模型)。沿用已有配置，未配置时可选「不下载，使用系统默认语音」。只用已有音轨或做无声内容时跳过。等待选择期间可以继续取材、写稿和分镜。
- 制作过程放在 `work/<项目>/`，交付物放在 `outputs/<项目>/` 的对应版本。授权参考声和私有模型只从本项目或用户指定位置读取。保存初始要求、后续修改和实际使用的提示词。每次调用生成工具前执行 [record-prompt](../tools/production.md#调用时保存提示词)，换比例、重绘和重试分别登记。
- 简记受众与语气、交付范围、开场与片尾、已认可的参考和版本、保留项、疑问及验证方式。分别记录字形、构图、材质、背景、镜头和运动等参考。用户认可其中一项时保留对应细节。累积更新约定，已有决定无需重问。
- 完整项目从开工起登记[交付清单](../tools/delivery-check.md)。沿用原项目的范围和已有成果。预览获确认前只登记海报和发布文案需求，明确要求先看海报或单独委托时按本次要求执行。

## 流程节点

| 顺序 | 环节 | 交给下一步的内容 |
|---|---|---|
| 1 | [取材与内容理解](content.md) | 受众、主要问题、核心收益、提纲与素材依据 |
| 2 | [脚本](script.md) | 新编口播、原声保留区间或屏幕短句 |
| 3 | [分镜](storyboard.md) | 每段要表达的内容、画面对象、状态变化和触发点 |
| 4 | [声音](voice.md) | 原声剪辑母版或授权配音、最终音轨与检查记录 |
| 5 | [字幕与时间对齐](captions.md) | 真实词时间、字幕与动作落点 |
| 6 | [画面与图解](visuals.md) | 真实演示、角色、流程、比较或图表 |
| 7 | [动画与样片](animation.md) | 连续动作、转场与实渲样片，修订后扩展全片 |
| 8 | [互动片尾](outro.md) | 与本期声音一致的结尾画面和动作 |
| 9 | [HTML 前审](#html-前审) | 可播放的预览、自查结果和版本记录 |
| 10 | [海报](poster.md)与[发布文案](publishing-copy.md) | 按确认内容制作所需比例海报、标题、正文、链接和话题 |
| 11 | [检查与交付](delivery.md) | 清单内的成果、文件入口与实际检查记录 |

新编讲解需要互动片尾时，在录制整轨前就把片尾写入脚本。保留原声时用[原片与剪辑区间](../routes/recorded.md#默认精剪边界)安排镜头。无口播时按画面、音乐或音效确定节奏，跳过语音生成和词时间对齐。无声样片明确说明范围。

## HTML 前审

新制完整视频在渲染前读取前审设置。优先级依次为本次明确要求（如「这期跳过 HTML，直接出视频」）、本期 `project.json`、本机 `private/production-preferences.json`、技能默认值。两个文件使用同一个顶层字段 `html_review`，可填 `required` 或 `skip`。长期希望直接出视频时，在本机偏好文件写入 `{"html_review": "skip"}`。运行 `python scripts/production.py review-mode PROJECT/project.json` 查询生效值，显式指令可用 `--html-review required|skip` 传入。

- **`required`（默认）**。按所选类型生成预览。有口播时使用最终声音和对齐后的时间轴。检查画面、接点、声音与报告，修完再送审。记录用户确认的原话、版本和路径，沿用同版素材与时间轴导出 MP4。画面或声音改动后重新生成预览并复查变更。只要 HTML 或修改预览时，交付本版可播放的入口即可。
- **`skip`**。按本期范围直接制作与渲染，验证音画同步、字幕和实际输出。可在提炼内容后先展示代表海报，发布文案按稳定后的内容起草。

默认小龙项目用 [`production.py review`](../tools/production.md#浏览器前审) 并检查 `self-check/`。城市片用 [city-review](../tools/city-production.md)，录屏按[录屏前审](../tools/recorded-video.md#录屏前审)选入口，播客按[播客时间轴](../tools/podcast-highlights.md#校验与导出)预览。标准时间轴与自编 Remotion 画面共用[公共播放器](../tools/production.md#浏览器前审)，居中显示原画幅，控件和字幕导航放在下方。

同一项目复用前审根目录，每次成功构建占用新的 vN 编号，相同内容可通过硬链接共享。保留历史平铺预览，交付时使用命令返回的具体版本链接。

## 正式交付与归档

- 有旁白的自媒体完整项目确认前审并要求出片时，用 [`promote-delivery`](../tools/delivery-check.md#将已确认的前审转为正式发布交付) 建立正式清单，按 `self_media_narrated` 补齐成片、音轨、稿件、字幕、三比例海报、发布文案和说明。前审后的「生成海报和视频」可直接启动正式交付。独立单项或明确缩小范围时，按[单项清单](../tools/delivery-check.md#单项清单)使用 `custom`。
- 优先复用合适海报，每个缺失且尚未生成的所需比例默认只生成一次，遵守[停止条件](poster.md#生成次数与停止条件)。按[交付检查](delivery.md)核对实际文件，发布需有明确授权。
- 只有用户明确要求 ZIP 时才打包指定版本。要求[归档](archiving.md)时，按版本核实离线 HTML 和视频的保留范围。

## 工具接口

| 任务 | 技术说明 | 当前边界 |
|---|---|---|
| 默认小龙项目、预览与正式渲染 | [production.md](../tools/production.md) | 默认 comic 主题；hero/steps/demo/stage/cta；渲染前自动检查；16:9 |
| 积木、气泡、Bot、聚焦与字幕等动效模块 | [animation-modules.md](../tools/animation-modules.md) | 接入同一小龙入口，`cue` 词定时；16:9 |
| 产品面板汇聚、节点拖放、关系图与报告生成 | [business-effects.md](../tools/business-effects.md) | 六类效果与八种新转场；支持无角色 studio 预设 |
| 3D 掌机、像素风、机械按键与图卡 | [宣传片动效](../tools/promo-motion.md) | 按图层组合、校验和生成无声 HTML |
| 其他可执行复用能力 | [reuse-map.md](../tools/reuse-map.md) | 已有脚本与当前自动化边界 |
| 按项目归档交付产物 | [项目归档](archiving.md) | `production.py archive` 依清单去重、校验后清理 |
| 原声同步剪辑 | [recorded-video.md](../tools/recorded-video.md) | 脚本按单源 EDL 执行，多源先整理母版 |
| 本地合成 | [local-tts.md](../tools/local-tts.md) | 本机默认朗读、NeuTTS 或千问，按需准备 |
| 实录信息层 | [remotion.md](../tools/remotion.md) | overlays，16:9／4:3／3:4 |
| 比较、流程、数据与状态 | [editorial-scenes.md](../tools/editorial-scenes.md) | scenes，16:9 |
| 对象连续变化与空间迁移 | [shared-motion.md](../tools/shared-motion.md) | 独立 Python API，含转场与空间接口 |
| 等距装置图解 | [anatomy-video.md](../tools/anatomy-video.md) | 自编确定性 SVG 场景 |
| 简单图片讲义 | [timeline.md](../tools/timeline.md) | 独立重排的图片与连续声音 |
| 声音问题修订 | [audio-repair.md](../tools/audio-repair.md) | 按任务追加检查，不自动滤波或判定听感 |

Pillow 六类编辑式布局的可运行示例见 [布局接口](../../assets/editorial-motion/README.md)。不同工具的 JSON 接口不能混用，也没有全部集成到默认命令。

## 更换自己的偏好

单期选择留在本期记录。长期默认改对应环节的“可替换偏好”，新增能力见[扩展说明](../extensions.md)。角色和色板见[角色](../styles/character.md)与[配色](../styles/colors.md)，视频和海报可以独立配色。

小龙系列默认用[漫画积木风](../styles/comic-bricks.md)。`production.py init` 默认采用 `comic` 预设，复用公共版式、动效和转场，按主题选择背景色、高亮和素材。更换风格时保留已认可的其他内容。更换声音或调整时间后，重新对齐字幕、口型与动作。
