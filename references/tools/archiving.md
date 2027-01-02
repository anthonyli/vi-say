# 归档清单与命令

按[项目归档](../common/archiving.md)确定保留范围，等该项目的写入任务结束。

## 盘点与选择

在制作项目根目录执行。若技能独立安装，把示例中的 `scripts/production.py` 换成技能内脚本的绝对路径。也可在 `archive` 后、子命令前指定 `--root <制作项目根目录>`。以下用 `demo` 代表项目名。

```sh
python scripts/production.py archive init demo --output .cache/archive/demo.json
python scripts/production.py archive schema
```

`init` 默认盘点同名的 `work/demo`、`outputs/demo`。有交付版本号时在上述命令加 `--version v7`，用实际交付号替换示例。历史日期有依据时传 `--date YYYY-MM-DD`，无法核实时传 `--unknown-date`。用户已明确认可某一成片时，同时传 `--approved-video` 指向盘点内的原视频和 `--approval-quote` 记录原话。仅认可预览、海报或创意时不要绑定整片。实际发布状态另凭平台记录填写。

指定 `--version v7` 时，单文件播放页在清单中填 `"to":"index.html"`，`kind` 填 `preview`，其余交付路径也从版本目录起算。计划自动把成品、替代视频的入口和交付包放到 `v7/`，已填的同版前缀不会重复。提示词保留在项目根的 `提示词/`，私有资源去向不变。校验项目根和 `v7/` 两份清单，作品总览、日期页和系列足迹都应能直接定位该版本。没有交付编号、或需要在同一项目保留多版时，省略该选项，按原结构显式列出路径。

根据盘点和 `schema` 填清单。每个归档项目使用独立清单。

- `summary` 简述版本、认可范围与已知发布状态。未发布或被否决的历史版本单列，不能用成片生成时间推断发布时间。
- `files` 保留约定成品、独立音轨、海报、稿件、字幕、发布文案和必要交付资料。旧 ZIP 先检查全部成员，用 `member` 取出独有成品。不要把样片、抽帧或试音误选为正式产物。
- 保留预填的实际提示词和调用记录。混合日志仅提取原文、用途、版本与参考角色，注明恢复来源和缺失部分。确实没用提示词时用 `init --no-prompts-reason` 说明原因。仅早于记录机制的项目使用 `--legacy`。
- `resources` 转存仍需复用的授权参考声、字体和模型。`discard` 只列已核对的制作过程或副本。不要把整个工作目录、会话或私有资料放入交付包。
- `packages` 默认留空。只有用户明确要求 ZIP 时才列出要打包的文件。旧目录已有 ZIP 也不自动重建。包内说明仅列所收文件，完整索引和用户确认原话保留在归档根目录。

## 同版 HTML 和视频如何取舍

按[版本保留规则](../common/archiving.md#选择保留版本)核验离线 HTML。省去独立成片时在 `summary` 记录验证依据。播放器依赖的 MP4 也登记为 `preview`。已用 `--approved-video` 绑定的成片仍按 `video` 保存原文件和确认凭据。

在 `files` 中将入口和每个依赖都标为 `preview`。入口的目标名须为 `index.html`，依赖放在入口所在目录或其子目录中。保留后缀和播放器引用的相对路径。即使内容相同，工具也会保留每个指定的 `preview` 路径。旧 ZIP 逐项指定 `member`。以下为清单片段。

```json
[
  {"source":"outputs/demo/v2/index.html","to":"预览/v2/index.html","kind":"preview"},
  {"source":"outputs/demo/v2/player.js","to":"预览/v2/player.js","kind":"preview"},
  {"source":"outputs/demo/v2/media/narration.wav","to":"预览/v2/media/narration.wav","kind":"preview"}
]
```

当交付首页直接引用整片时，先检查是否另有同版独立播放器。制作归档专用首页，将章节、资料和索引改为相对链接。在不含整片的副本中断网实测，确认同版能播到底后，在清单的 `html_replaces` 列出省去的独立整片、实际归档入口和核验记录。例如以下数组。

```json
[
  {"source":"outputs/demo/v2/final.mp4","entry":"预览/v2/index.html","verification":"同版断网试播通过，检查了开头、章节跳播、片尾、声音与字幕。"}
]
```

`source` 必须是已盘点的独立 MP4。保留上例的播放器和分段视频，省去的整片不再列入 `files` 或 `discard`。计划检查入口、HTML 中直接引用的本地 MP4、已选依赖和确认凭据，把整片哈希和核验依据写入归档说明。脚本动态加载的资源仍需实际试播核实。无法独立播放时保留播放器依赖。

HTML 声明了 `<base href>` 时，按第一个带 `href` 的 `base` 解析媒体路径。例如 `<base href="assets/">` 配合 `src="clip.mp4"`，需保留入口旁的 `assets/clip.mp4`。外部网址、绝对路径和超出预览目录的基准路径会阻止省去整片，请修正相对路径并重新断网试播。

## 暂存与原工程

交付源内部有软链接，或需要保留原工程时，先把核过版本与哈希的成品、依赖、提示词和调用记录作为普通文件放进独立暂存目录。例如使用 `work/demo-stage`，项目名仍用 `demo`。

```sh
python scripts/production.py archive init demo --source work/demo-stage --output .cache/archive/demo.json
```

`init` 将未选作交付源的同名实目录列入 `private_sources`。核对计划中的 `private_moves`，执行时原目录会在同一文件系统内移到 `private/archives/<日期>/<项目>/`，保留原来的相对层级。私有树内的链接须为同批转存目录之间或内部的有效相对链接。先处理跨目录依赖。原始录屏和其他私有材料只留本机，不进交付包。

若用户指定清掉本期工程和原片，优先直接盘点两个项目目录，将核对过的过程文件列入 `discard`。使用中转目录时，`omitted_mp4` 只影响正式归档，仍要检查 `private_moves` 中是否带着原片。归档校验和[城市建模复用检查](../common/archiving.md#选择保留版本)通过后，对照原计划核对转存文件和外部引用，仅在授权范围内清掉本期副本，另记实际留存结果。

根目录下的 `work/<项目>` 或 `outputs/<项目>` 本身是软链接时，工具只登记链接本身，不从目标取材。归档需要目标中的内容时，先独立核实并暂存。清理不修改链接目标。

## 核对后执行

```sh
python scripts/production.py archive plan .cache/archive/demo.json --output .cache/archive/demo.plan.json
```

先看计划中的目标、保留项、重复项、资源去向和丢弃范围。核对 `omitted_mp4`、`cleanup`、`private_moves` 和 `unlink`。仅要求审阅计划时停在这里。清单有变就重新生成计划。确认范围与委托一致后执行下列命令。

```sh
python scripts/production.py archive run .cache/archive/demo.plan.json
```

结果位于 `archive/<日期>/<项目>/`。`run` 校验归档和资源，转存并核验私有原件，按清单清理源文件和项目入口。首次完成前检查两处项目名均已消失，不留软链接。用 `python scripts/production.py archive verify <归档目录>` 只读复核。复制或清理中断且剩余源文件未变时可用同一计划重试。已完成的计划重跑不会删除后来同名的新任务。发现文件变化、同名档案冲突或恢复凭据丢失时先核对，保留现有档案和未清理的源文件。

清理前，工具在恢复凭据里记录源文件和目录的身份信息，包括暂存目录。若写入完成凭据失败，重试会核对这些信息。同一路径出现重新生成的文件时，即使内容相同也会停止清理。先保留新文件，核对归档和剩余源文件后再处理。
