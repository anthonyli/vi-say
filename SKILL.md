---
name: vi-say
description: 将城市名、GitHub 项目、官网、文章、播客访谈、已录视频或知识主题制作成视频与三比例海报。城市介绍支持资料核实、城市性格叙事、文化美食与历史发展。支持 HTML 前审、授权本地配音、原声剪辑、图解与动画。
license: Apache-2.0
metadata:
  author: Anthony Li
  version: "0.0.17"
---

# vi-say：把内容讲给你看

名称取 Visual + Say。适用于项目分享、产品介绍、文章解读、播客精华、已录视频剪辑、知识科普和实战复盘。当次品牌、参考、角色和已认可素材优先。

## 先选路线，再按节点读文档

先读 [workflow.md](references/workflow.md) 选择场景，再只读当前节点的文档；不要每次加载全部工具说明。

| 路线 | 固定入口 | 要点 |
|---|---|---|
| 城市介绍／城市人文片 | [城市介绍路线](references/routes/city-story.md) | 完整片沿一条路线讲城市生活、文化来历和当代发展。配音前用 `city-check-script` 核对各题材原句，`city-review` 用实际声画复核，逐版交有声 HTML。完整城市片默认使用三维全国开场和本地三维路线，城名标注随口播单个替换，中英字幕按意群整条同时出现。使用 [route3d 与 city-render](references/tools/city-production.md#三维路线离线全景与图片转场)，城市封面用同页 city-poster 录入本城实景与物件。专题按指定范围 |
| 小龙讲解（GitHub、产品、知识） | `production.py init` → `review`（HTML 前审＋自查）→ `render`，见 [production.md](references/tools/production.md) | 默认 comic 漫画积木主题，不另写渲染工程 |
| 播客／访谈精华 | [播客精华路线](references/tools/podcast-highlights.md) | 静音原画铺满画幅，新旁白讲重点，标签与气泡在讲到时出现 |
| 有原始讲解的录屏精剪 | `prepare_recording.py` → HTML 前审 → `production.py render-recorded-edit`，见 [原声录屏剪辑](references/tools/recorded-video.md) | 原片顺序、原声、原速、原画幅；只剪冗余口头禅等，叠普通字幕和必要关键词气泡，保留真实操作连续性 |
| 无声录屏素材制作 | [录屏分流](references/tools/recorded-video.md#先区分原声成片与录屏素材) → 脚本、按需配音、连续视频编排 → 公共 HTML 播放器；自编工程用 `production.py publish-preview` 保存版本 | 演示缺少讲解时可适当补 TTS，优先使用当前视频音色；真实操作保持连续 |
| 录屏漫画增强（明确选择漫画风时） | `assets/remotion/render-recorded.mjs`，见 [漫画录屏](references/tools/remotion.md#完整录屏的漫画积木路线) | 新配音、字幕或关键词气泡本身不代表选择漫画风 |
| 企业产品片 | `--preset studio`，见 [产品演示动效](references/tools/business-effects.md) | 可隐藏角色；先用 `production.py catalog` 查实际模块 |

### 完整城市片的人物与诗文

- **地方诗文**要在途经相关区县时读出原句，给出作者或文献出处、篇名，以及作品与当地的关系。画面标明实景拍摄地点，留到整句读完。
- **历史人物**要讲明人物和此地的关系，再讲一件有出处的事或作品。籍贯、任职地与事件发生地分别核实。
- 核稿与有声前审分别检查 `地方诗文` 和 `人物与文艺`。两项都须能定位到实际口播与来源。查无可靠古诗时，按[城市介绍路线](references/routes/city-story.md#查证与取材)选当地可核实的歌谣、散文或题刻。

用户用单期作品举例改技能时，只更新技能及相关测试。

先区分有原始讲解的录屏与无声素材。有讲解时精剪优先于题材和系列风格路由：即使内容是 GitHub 项目，或要求字幕、关键词气泡，也不自动转成重新编剧的讲解片。连续视频是画面底层，禁止用抽帧、冻结画面、截图拼接或模拟点击替代实际操作；源画面的人头与光标默认保留。无声录屏可以作为素材写稿、配音、编排，不受原声精剪的“不新增讲解”限制；有声片中的短暂无声操作不算无声素材。录屏默认使用清晰简洁的普通字幕；气泡是提示形式，不代表漫画风，见 [录屏分流与精剪边界](references/tools/recorded-video.md)。

单期产品、台词、事实数字、来源和发布状态放项目资料；小龙固定开场与角色素材属于系列配置。新写脚本的 GitHub 项目介绍默认核对当期 Star 数，采集真实产品截图用于成片，口播前 3–5 秒先给出具体问题或收益；这些要求不强加给已有录屏精剪，见 [内容](references/stages/content.md#github-项目介绍默认项)、[脚本](references/stages/script.md) 与 [画面](references/stages/visuals.md#真实产品截图)。其他可执行能力见 [代码复用地图](references/tools/reuse-map.md)。

| 流程节点 | 独立文档 | 可以调整什么 |
|---|---|---|
| 1. 理解与提炼 | [content.md](references/stages/content.md) | 受众、选题角度、内容范围 |
| 2. 完整脚本 | [script.md](references/stages/script.md) | 表达口吻、叙事结构、传播目标 |
| 3. 分镜 | [storyboard.md](references/stages/storyboard.md) | 解释方式、镜头组织、阅读顺序 |
| 4. 声音 | [voice.md](references/stages/voice.md) | 原声／配音、语言、授权音色、节奏 |
| 5. 字幕与语义时间 | [captions.md](references/stages/captions.md) | 显示方式、字体、强调、位置 |
| 6. 画面与图解 | [visuals.md](references/stages/visuals.md) | 视觉风格、流程图、比较、操作演示 |
| 7. 动画与样片 | [animation.md](references/stages/animation.md) | 动作、转场组合、新增效果 |
| 8. 互动片尾 | [outro.md](references/stages/outro.md) | 文案、行动、图标和布局 |
| 9. HTML 前审 | [workflow.md](references/workflow.md#html-前审) | 统一播放器布局：原画幅居中、下方播放控件、默认展开的逐句字幕导航 |
| 10. 海报与发布文案 | [poster.md](references/stages/poster.md)、[publishing-copy.md](references/stages/publishing-copy.md) | 海报构图与纯文本 `发布文案.txt` |
| 11. 检查与交付 | [delivery.md](references/stages/delivery.md) | 交付组合、实际检查记录 |

- 新制完整视频默认先做 [HTML 前审](references/workflow.md#html-前审)。用户确认预览、进入完整发布交付时，先用 `production.py promote-delivery` 将前审清单转为正式清单，再渲染 MP4、核对三比例发布海报与发布文案，并对正式清单运行 `check-delivery`。已有同范围正式清单的局部修改沿用 `revise-delivery`。明确要求先看海报、仅制作海报或跳过 HTML 时，按对应约定执行。
- 新城市沿用青蓝等高线地图风格。市域全景显示区县分界和地名，选中区块和进城粒子用薄荷青。市区步行沿实测路网跟拍，镜头能看清道路两侧的建筑。片头已经落到实景时，接住同一地点再推进叙事。全域介绍逐区、县、市讲当地特点，区划图配对应地点的实拍或有来源的实物照片，画面注明具体地点、物件或取景方式。电影片尾的出处整组向上滚动。实景照片保留原色。修订从用户认可的具体版本起步。只看 HTML 时交有声入口；获准成片后，从同版前审导出并交齐约定产物。见[城市片修订与交接](references/routes/city-story.md#城市片修订与交接)。
- 所有城市片沿用同一套前审目录。顶层 `index.html` 打开最新版，`v1/`、`v2/` 等保留各版，媒体放 `共享资源/`。日常修订只交本地有声 HTML。只有用户当次明确要求分享包时，才为指定版本生成一次离线 ZIP，放入 `分享包/`。`配套文件/` 下按「播放与试听」「字幕与文稿」「资料与核对」「技术文件」归类。换城市、换委托人或自编播放器时均适用。
- 同一期 HTML 修订持续使用同一输出根目录，脚本分配 v1、v2…，各版通过目录链接读取前审根目录唯一的 `共享资源/`。同名素材换内容时保留各版对应文件。交付具体版本；抽帧和自查短片留在制作目录。自编播放器同样用 [publish-preview](references/tools/city-production.md#连续修订与成片)。
- 片尾在最终声音与时间轴里一起编排，不是最后另拼一段声音。

## 小龙系列的固定做法

- **风格**：[漫画积木风](references/styles/comic-bricks.md)：小龙、粗描边分镜、对话气泡、网点与硬阴影，每个重点是一块积木。五种场景的版式、字号、动效和转场都由代码固定，HTML 前审和 MP4 共用同一组件；每期只改内容、`tone` 背景色、`highlight` 标题高亮和素材。旧玻璃/灰绿方向只留给历史项目，所有效果在 comic 主题下自动画成漫画样式。Bot 造型见 [Bot 样式](references/styles/bots.md)。
- **动效**：从公共库选择：气泡、积木、爆炸贴纸、呼吸卡片（逐条出现、讲完收起）、聚光灯、手绘圈注、打字机、印章、逐条打勾；任意效果都可设 `exit` 收起和 `breathe` 呼吸。动作时间写 `"cue": "口播里的词"`，编译时从最终 WAV 的对齐结果换算，不手填秒数。对动效不满意，就改 `comic-motion.mjs` 的公共参数，见 [动画模块](references/tools/animation-modules.md#跟着口播出现用词代替秒数)。
- **转场**：comic 主题只在 8 种漫画转场里选，片尾入场固定；其他主题的 35 种轮换见 [GL 转场](references/tools/gl-transitions.md)。
- **开场、声音、字幕**：固定开场见 [脚本](references/stages/script.md#小龙系列固定开场)，女声选择见 [声音](references/stages/voice.md#小龙系列的声音选择)，中英双语字幕、中文去标点、关键词高亮见 [字幕](references/stages/captions.md#中文口播的显示标点与关键词)。
- **改配置**：色板读 [色板](references/styles/colors.md)，角色或口型读 [角色](references/styles/character.md)，新增动画或场景读 [extensions.md](references/extensions.md)。配置只用已实现字段；新效果要同时落地画面、校验和实际样片。

## 质量底线

- `compile`、`render` 和 `preview-html` 渲染前自动运行 [检查](references/tools/production.md#渲染前检查)：缺字幕或高亮、片尾没声音、口播长静音、字幕漏句、海报进视频、小龙没用 comic，都会直接报错。例外要在 `project.json` 的 `preflight.allow` 里写明用户原话。字幕时间用 `align_captions.py --cues` 从 ASR 结果生成，不手写对齐脚本。
- 事实和效果依据本期资料与真实素材；模拟界面、对话和图解明确标示意。
- 有原始讲解的录屏默认保留原声、原速，剪辑音画同步；无声录屏可作为配音制作的素材。新声音使用获授权的当前参考，默认 1.0 速，平稳连贯；术语短测和最终整轨听审分开做，未听审的只交付明确标注的候选，规则见 [声音](references/stages/voice.md)。
- 字幕、口型与动画都用最终声音的可靠时间；改稿或换音轨后重新对齐，动作时长不随整段等比例拉伸。
- 静态画面、连续运动、音画语义与听感分别检查；自动校验不等于审美或听感通过，没实际检查就标明未检查。
- 制作、候选和听审状态写进文件名、交付说明与检查记录，不烧录到画面；只有用户明确要求才显示。
- 默认小龙与编辑式场景为 16:9，其他比例需要对应实现；三比例海报分别独立构图。

## 交付、归档与分发

- 完整项目开工就建 [交付清单](references/tools/delivery-check.md)。局部修订先用 `production.py revise-delivery` 继承原清单并锁定不变产物。完整自媒体片在回复前运行 `production.py check-delivery <正式清单> --handoff`，补齐报出的缺项，按[交付节点](references/stages/delivery.md)核对质量，并在同一条回复给出成片、三比例海报和可复制的发布文案。单项委托按原清单运行 `check-delivery`。文件齐全、视听认可、实际发布分开记录。录屏增强与局部修订不缩小原项目的交付范围；发布海报和文案独立交付，不替换视频片头。
- 从技能根目录调用脚本。`private/` 只存用户私有模型、音色参考及必要配置；试音、旁白、缓存、日志写入 `work/<项目>/`，成品写入 `outputs/<项目>/`（根目录只放项目目录）。私有音色配置只从当前制作项目读取，不自动查其他项目。本地配音模型默认放当前项目的 `private/models/`，用户指定共享路径时不重复下载；Remotion 共用 `.cache/remotion/`。
- 每期从第一条制作要求开始留原文。写稿、分镜、配图、海报、视频生成和返修，每次调用前用 `production.py record-prompt` 保存到当期项目的 `提示词/`，将返回的 `prompt` 原样提交给工具。原文、用途和参考图角色的用法见[制作命令](references/tools/production.md#调用时保存提示词)。本地配音脚本自动保存每次送入模型的正文。
- 归档用 `production.py archive`，按 [归档工具](references/tools/archiving.md) 填清单执行，只保存成品和实际提示词。
- 分发用 `production.py pack outputs/vi-say/vi-say.skill`，排除测试、缓存、产物、私人声音、模型与密钥；全局安装副本不会随源码编辑自动更新。

本技能的原创代码与文档作者为 Anthony Li，采用 [Apache-2.0 许可证](LICENSE)，版权声明见 [NOTICE](NOTICE)。分发包须携带这两个文件；第三方依赖与素材保留各自许可及声明。
