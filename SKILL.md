---
name: vi-say
description: 制作或修订城市人文片、GitHub 项目与产品介绍、文章解读、知识动画和播客精华，精剪原声录屏或为无声素材配音。支持有声 HTML 前审、字幕、三比例海报、视频发布文案及 vi-say 项目归档。
license: Apache-2.0
metadata:
  author: Anthony Li
  version: "0.0.17"
---

# vi-say

先看用户要交付什么、已有哪版素材。完整制作从[共用流程](references/workflow.md)选择路线，按当前阶段读取文档。只改一项时直接进入对应节点，沿用用户认可的版本和未改动的产物。

## 选择入口

| 任务 | 从哪里开始 |
|---|---|
| 剪已有录屏、加字幕或气泡 | 先听原片。按[录屏分流](references/tools/recorded-video.md)保留原声和连续操作，讲解间的静音操作也要保留。无声素材可另写稿配音。 |
| 城市介绍或城市片续作 | 按[城市路线](references/routes/city-story.md)核实当地史料与实景。配音前核稿，修订交付具体版本的有声 HTML。 |
| GitHub、产品、文章或知识讲解 | 从[取材](references/stages/content.md)和[脚本](references/stages/script.md)开始。新编 GitHub 介绍核对当日 Star，使用可取得的真实界面，前 3–5 秒点出问题或收益。小龙系列走[默认制作命令](references/tools/production.md)。 |
| 播客或访谈精华 | 按[播客路线](references/tools/podcast-highlights.md)保留原画和来源，另写解说。 |
| 单项制作、修订或归档 | 直达[声音](references/stages/voice.md)、[字幕](references/stages/captions.md)、[海报](references/stages/poster.md)、[发布文案](references/stages/publishing-copy.md)、[交付修订](references/tools/delivery-check.md)或[项目归档](references/tools/archiving.md)。 |

## 从开工到交付

- 脚本路径相对本技能目录。单期资料、[实际提示词](references/tools/production.md#调用时保存提示词)和成品留在当前制作项目。新配音只用获授权的声音。改稿或换声后，按最终音轨重新对齐字幕、口型和动作。
- 完整项目开工时登记[交付清单](references/tools/delivery-check.md)。按[前审设置](references/workflow.md#html-前审)默认先交可播放的 HTML，确认当前版本后再出成片和配套物。用户明确跳过前审或只要预览时按其范围执行。
- 正式自媒体交付运行 `python scripts/production.py check-delivery <正式清单> --handoff`。按[验收项目](references/stages/delivery.md)说明实际看过、听过和未检查的部分，内部状态默认留在交付说明中。
- 交付和归档默认提供文件或目录入口，只有用户明确要求 ZIP 时才创建或重建压缩包。归档优先保留已验证可离线播放的同版 HTML 和依赖，没有完整同版 HTML 的视频保留原文件。
- 按本期证据区分作者经历、用户对具体版本的认可和实际平台发布。发布须有明确授权，只有完成发布并取得凭据后才标记已发布。
