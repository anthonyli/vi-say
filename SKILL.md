---
name: vi-say
description: 给出一个城市名即可制作三维城市介绍或家乡人文片。制作或修订 GitHub 项目介绍、产品演示、官网与品牌宣传片、文章解读、知识动画、案例复盘和播客精华，精剪原声录屏或为无声素材配音。支持首次配音模型选择、有声 HTML 前审、字幕、三比例海报、视频发布文案及 vi-say 项目归档。
license: Apache-2.0
metadata:
  author: Anthony Li
  version: "0.0.26"
---

# vi-say

先确定用户要交付什么、已有哪版素材。制作完整视频时，按下表选一个主类型，再按[公共流程](references/common/workflow.md)读取当前用到的环节。只做单项时直达[公共能力](#公共能力)，沿用当前版本和已认可的部分。

## 首次初始化

初始化 vi-say 或第一次生成配音时，先按[配音模型选择](references/tools/local-tts.md#首次选择配音模型)检查本地配置。已有选择就沿用。只做无声内容、保留原声或复用成品音轨时跳过。

尚未选择时，询问配音方式并说明下载大小。默认选中 **NeuTTS Mini 1**，也可选 **千问 Qwen3-TTS** 或 **不下载，使用系统默认语音**。等用户选择后只准备选中的模型。选择系统默认语音时，直接用本机朗读功能配音，无需录音或声音克隆。

## 按视频类型选择

| 视频类型 | 用户想看到什么 |
|---|---|
| [录屏精剪与素材配音](references/routes/recorded.md) | 剪现有视频、删口头禅、加提示，或给无声录屏配音。先看画面、听原片。 |
| [城市人文片](references/routes/city-story.md) | 只给城市名时，按[独立建项](references/tools/city-start.md)运行 `city-start`。按[带第一次来的人走进这座城](references/tools/city-quality.md)选路，先从高处认城，再落到街口，跟着当地人做一件事。把历史、人物、吃食和今天的生活讲成一路的见闻，讲清核心再收尾，不限定片长。按实物尺寸[建模](references/tools/city-production.md#按尺寸生成地标)，沿道路和航道[编排车船](references/tools/city-traffic.md)。用 `city-direct` 核对转场和旁白。完整片经 `city-quality` 逐站、逐区核对并实看实听后交[单文件有声 HTML](references/tools/city-live.md)。明确要视频时，从同一版 [HTML 导出正片并检查闪动](references/tools/city-live.md#从单文件导出成片)。 |
| [GitHub 项目介绍](references/routes/github.md) | 介绍开源项目的价值、用法与适用人群，展示真实界面，标明当日 Star 数。 |
| [产品演示与教程](references/routes/product.md) | 跟着真实界面完成一件事，看清操作与结果。 |
| [官网与品牌宣传片](references/routes/promotional.md) | 为主页、品牌或新品做短片，突出一个卖点和下一步行动，可无口播。可选[掌机、像素和机械按键动效](references/tools/promo-motion.md)。 |
| [播客与访谈精华](references/routes/podcast.md) | 引用节目原画，用新旁白串起重点。 |
| [文章与报告解读](references/routes/article.md) | 讲清原文的结论、证据和适用条件。 |
| [知识科普与原理动画](references/routes/knowledge.md) | 用例子和图解讲懂概念、因果或选择依据。 |
| [实战案例与复盘](references/routes/case-study.md) | 用过程记录还原起点、关键决定和实际变化。 |

按成片用途选类型。保留原声的剪辑优先按录屏精剪处理，即使内容来自 GitHub 或访谈。新编视频可以借用其他类型的取材方法。角色、画风和渲染工具另选，小龙系列见[制作命令](references/tools/production.md)。

## 公共能力

- 内容与画面可直达[取材](references/common/content.md)、[脚本](references/common/script.md)、[分镜](references/common/storyboard.md)、[画面与图解](references/common/visuals.md)、[动画](references/common/animation.md)和[片尾](references/common/outro.md)。
- 声音与发布素材可直达[配音与修音](references/common/voice.md)、[字幕与时间对齐](references/common/captions.md)、[海报](references/common/poster.md)和[发布文案](references/common/publishing-copy.md)。
- 预览和交付可直达[HTML 前审](references/common/workflow.md#html-前审)、[修订与交付](references/common/delivery.md)和[项目归档](references/common/archiving.md)。

## 制作与交付

- 脚本路径相对本技能目录。单期资料、[实际提示词](references/tools/production.md#调用时保存提示词)和成品留在制作项目。新配音只用授权声音，换声或改稿后按最终音轨重新对齐字幕、口型与动作。
- 完整项目开工时登记[交付清单](references/tools/delivery-check.md)。城市漫游默认交付单文件 HTML。其他类型默认先交可播放的 HTML，确认当前版本后再出成片和配套物。明确跳过前审或只要预览时按约定执行。
- 有旁白的自媒体正式交付运行 `python scripts/production.py check-delivery <正式清单> --handoff`。说明实际看过、听过和未检查的部分，内部状态留在交付说明。交付和归档默认提供文件或目录链接，只有用户明确要求 ZIP 时才打包。
- [归档](references/tools/archiving.md)沿用实际交付版本号，编号版用 `archive init --version vN`，单文件播放入口放在 `archive/<日期>/<项目>/vN/index.html`。同版离线 HTML 核验后省去重复整片 MP4。清理本项目在 `work/` 和 `outputs/` 下的入口，不留软链接。
- 按本期材料区分作者经历、用户对具体版本的认可和实际发布。发布须有明确授权，记录发布状态时注明依据。
