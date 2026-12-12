# 项目归档

用户要求归档时使用 `production.py archive`。仅整理交付目录、生成分享包或查看已有档案时，不执行清理。先确认项目、版本和保留范围，等该项目的写入任务结束。

## 盘点与选择

在制作项目根目录执行。若技能独立安装，把示例中的 `scripts/production.py` 换成技能内脚本的绝对路径。也可在 `archive` 后、子命令前指定 `--root <制作项目根目录>`。以下用 `demo` 代表项目名。

```sh
python scripts/production.py archive init demo --output .cache/archive/demo.json
python scripts/production.py archive schema
```

`init` 默认盘点同名的 `work/demo`、`outputs/demo`。历史日期有依据时传 `--date YYYY-MM-DD`，无法核实时传 `--unknown-date`。用户已明确认可某一成片时，同时传 `--approved-video` 指向盘点内的原视频和 `--approval-quote` 记录原话。仅认可预览、海报或创意时不要绑定整片。实际发布状态另凭平台记录填写。

根据盘点和 `schema` 填清单。每个归档项目使用独立清单。

- `summary` 简述版本、认可范围与已知发布状态。未发布或被否决的历史版本单列，不能用成片生成时间推断发布时间。
- `files` 保留约定成品、独立音轨、海报、稿件、字幕、发布文案和必要交付资料。旧 ZIP 先检查全部成员，用 `member` 取出独有成品。不要把样片、抽帧或试音误选为正式产物。
- 保留预填的实际提示词和调用记录。混合日志仅提取原文、用途、版本与参考角色，注明恢复来源和缺失部分。确实没用提示词时用 `init --no-prompts-reason` 说明原因。仅早于记录机制的项目使用 `--legacy`。
- `resources` 转存仍需复用的授权参考声、字体和模型。`discard` 只列已核对的制作过程或副本。不要把整个工作目录、会话或私有资料放入交付包。
- `packages` 默认留空。只有用户明确要求 ZIP 时才列出要打包的文件。旧目录已有 ZIP 也不自动重建。包内说明仅列所收文件，完整索引和用户确认原话保留在归档根目录。

## 同版 HTML 和视频如何取舍

逐个版本核对。优先保留可离线播放的完整 HTML。清理前按归档后的目录结构，断开外网并脱离原工作目录，实测开头、跳播、片尾、声音与字幕，核对本版改动。验证通过后，可以省去该版单独导出的整片 MP4，在 `summary` 记录依据。没有同版 HTML、只有片段或未验证时，保留成片。HTML 播放依赖的 MP4 也必须保留。已用 `--approved-video` 绑定的成片仍按 `video` 保存原文件和确认凭据。

在 `files` 中将入口和每个依赖都标为 `preview`。入口的目标名须为 `index.html`，依赖放在入口所在目录或其子目录中。保留后缀和播放器引用的相对路径。即使内容相同，工具也会保留每个指定的 `preview` 路径。旧 ZIP 逐项指定 `member`。以下为清单片段。

```json
[
  {"source":"outputs/demo/v2/index.html","to":"预览/v2/index.html","kind":"preview"},
  {"source":"outputs/demo/v2/player.js","to":"预览/v2/player.js","kind":"preview"},
  {"source":"outputs/demo/v2/media/narration.wav","to":"预览/v2/media/narration.wav","kind":"preview"}
]
```

遇到软链接时，先核对真实文件、版本和哈希。将已核实的普通文件单独暂存到独立的 `work/<项目名>` 目录，通过 `init --source` 明确选择暂存目录。工具拒绝盘点含软链接的目录。暂存目录的清理范围不含原目录和外部链接目标。原录屏可能含原声或未经遮挡的画面，即使播放时静音或打码，也只在本地私有档案保留，勿放入分享包。

## 核对后执行

```sh
python scripts/production.py archive plan .cache/archive/demo.json --output .cache/archive/demo.plan.json
```

先看计划中的目标、保留项、重复项、资源去向和丢弃范围。仅要求审阅计划时停在这里。清单有变就重新生成计划。确认范围与委托一致后执行下列命令，`run` 会在复制、重建包和校验后清理已盘点的源文件。

```sh
python scripts/production.py archive run .cache/archive/demo.plan.json
```

结果位于 `archive/<日期>/<项目>/`。用 `python scripts/production.py archive verify <归档目录>` 只读复核。复制中断且源文件未变时可用同一计划重试。发现文件变化、同名档案冲突或恢复凭据丢失时先核对，保留现有档案和未清理的源文件。
