# 城市三维漫游与有声前审

从技能根目录运行命令。修改技能时用临时目录验证，制作某期时才把结果写入该期项目。

## 在已有口播中补学校或企业产品

已有稿件需要局部增补时，把核实的事实放进 JSON 数组，按原段落定位。

```json
[{"kind":"school","after":"从现有口播稿复制的完整段落。","text":"与这个地点相关的一句学校介绍。","source":"校史馆藏说明或原始资料链接"}]
```

`kind` 还可以是 `product`。在 `text` 里写明当地企业、产品与本段的联系。`source` 随项目留作溯源。没有合适的补充可跳过此步骤，或使用空数组。

```sh
python scripts/production.py city-supplement 口播稿.md 补充.json --output 含补充的口播稿.md
```

脚本按清单顺序将新文字插在原段后。定位缺失或含糊时报告具体段落。输出使用新文件，原稿的标题、段落次序、方言和换行都保留。

## 配音前核对完整稿

```sh
python scripts/production.py city-plan 城市名 --output-dir 本期
python scripts/production.py city-check-script 本期/本期.json 本期/分句口播.json
```

有作者提供的真实经历时，建项加 `--memory`。填入本城的资料、原句与来源。字段以[建项脚本](../../scripts/city_plan.py)的输出为准，题材与时序由[口播检查](../../scripts/city_editorial.py)和[三维编排](../../scripts/city_roam.py)核对。史料是否可靠、经历能否公开、故事是否讲清由制作者判断。

## 用实际旁白生成有声前审

```sh
python scripts/production.py city-review 本期/本期.json --check-only
python scripts/production.py city-review 本期/本期.json --output-dir 本期/前审
```

打开生成的 `vN/index.html` 看影片和三维漫游。配音、双语字幕及本期实物模型使用相同的分句编号。地形与路线见[三维路线](#三维路线离线全景与图片转场)。续改和出片见[连续修订与成片](#连续修订与成片)。

## 地图配置

地图资料见 [map_config](../../scripts/city_production.py)。使用同一坐标系的全国和区县 GeoJSON，足迹按首次讲述顺序登记。本期城市使用已核实的中英文名与坐标。

全国地图使用[银蓝星空地图](../../assets/city-story/starlight.jsx)。[底图生成器](../../scripts/city_starlight.py)按本期市界、`places` 和路线站点取景，自动避让标题、指北针和字幕。星光落点在市域范围内按固定种子生成，表示装饰性灯光。全城图标注地点方位，街区移动再按路网展示。城市英文名可填 `current.nameEn`，站点英文名可填 `stops[].labelEn`，用已核实的名称，缺省时只显示中文。

[地图编排](../../scripts/city_production.py)从系列足迹旁的同名 `.geojson` 或本期 `regions` 按 `properties.adcode` 读取历站的市界。本期口播提到的地方和行政范围要与实际年代相符。平台发布状态单独记录。

## 字幕导出与逐句试听

城市片的中英文字幕按意群分条。每条从起始帧同时完整显示中文和英文，到下一条按对齐时间切换。前审和成片共用这一显示方式。城名标注可以按旁白单独切换。

城市前审复用[字幕工具](../../scripts/city_captions.py)。单独导出时运行：

```sh
python scripts/city_captions.py aligned.json --audio final.wav --output subtitles --term 待复核地名
```

`--term` 可重复，省略时只导出两份 SRT。试听页按相对路径引用 WAV，随项目保存。

## 三维路线、离线全景与图片转场

[路线编译器](../../scripts/city_roam.py)把街区、沿路跟拍、实物近景和轮廓衔接编入同一部影片。[离线播放器](../../assets/city-story/roam-view.js)负责交互。片中自动走完全程，HTML 还可以停下来转动模型，返回原处继续播放。

建项时用 `--streets` 读入本地 [GeoJSON 街区](../../scripts/city_geodata.py)，或用 `--city-glb` 接入已配准的街区。数据字段和高程选项见 `city-plan --help`。有 Blender 时，[导出器](../../scripts/city_blender.py)同时保留街区、路线和相机工程。地标实物保留独立模型。

### 历史版本兼容

已确认的定比例底图、气泡图和旧镜头可沿用原路线配置。

- 每张照片保留轻运动，覆盖 `cover` 和 `contain`。到站展开气泡，离站收起。同站换图保留旧画面并提前加载新画面，默认交替使用波形擦入、柔边擦入和拱形擦入。用镜头字段 `photo_transition` 指定 `city-wave`、`city-arch`、`feather` 或 `dissolve`。普通城市片也检查不同图片之间的硬切。HTML 生成时实际拖动播放进度，检查图片加载、运动和柔和接点的双层显示。
- 旧版 `routeCamera: "stable"`，城内各站共用同一底图和比例尺，换站时平移并持续显示起讫站和市域小图。有路网时沿路径绘制，无连通路径时标明地点方位示意。选用旧版飞行与站间全景时，在路线模型设置 `routeCamera: "cinematic"`。单站明确配置的全景、街区三维或已确认镜头继续按该站配置播放。
- 单改字幕、配音或照片时，沿用已确认的街区底图、比例尺和路线含义。在路线模型的 `streetMap` 填本期已配准的北向街图 `image`（PNG 或 JPEG）、Web Mercator 瓦片层级 `zoom`、左上角瓦片坐标 `x/y`、每瓦片像素 `tile`、每图像像素对应的画面像素 `scale`。底图须覆盖每一站和路线上全部折点。仅确认地点时设 `locationsOnly: true`，以虚线连接站点；沿线补充的地点用 `labels: [{label, lon, lat}]`。三维全景采用独立地形纹理。验收时在原版和新版跳到相同时间，比对底图、起讫站和比例尺。 同一城市在同一交付目录续版时，构建会继承上一版登记的街图及配准参数。旧版缺配准记录时从原计划恢复。完整城市口播也会检查整篇英文是否缺少句末标点。

- 某站的建筑特写或镜头已经确认时，可在该站设置 `approved_view`，以 `from`、`stop`、`hop` 分别指向该站出发帧 JPEG、到站帧 JPEG 和整段飞行 MP4（相对于路线模型清单）。飞行片长度覆盖该站的 `flightSeconds`。脚本逐字节复用三份素材。换城市时按当地实测轮廓和影像制作；登记卫星底图、楼高和地标模型的来源，明确估算与形制示意。

## 连续修订与成片

每座城市使用自己的前审根目录，同一期的修订始终传入这个目录。

| 位置 | 用途 |
| --- | --- |
| `index.html` | 打开最新版。需要指定版本时，打开 `v1/index.html`、`v2/index.html` 等固定入口。 |
| `共享资源/` | 本期各版共用照片、旁白和地图镜头。各版的 `media` 使用相对链接，同名文件内容变化时仍保留旧版对应的素材。整期迁移时一起移动前审根目录。 |
| `配套文件/` | 按实际产物建立「播放与试听」「字幕与文稿」「资料与核对」「技术文件」四类入口，均指向最新版。 |
| `分享包/` | 仅在用户当次明确要求 ZIP 分享包时使用。为指定版本单独运行 `production.py city-share 本期/前审/vN --output 本期/前审/分享包/城市名-vN-离线播放.zip` 按该版清单和哈希写入实际文件并展开共享链接；按[城市片修订与交接](../routes/city-story.md#城市片修订与交接)独立解压实播。 |

标准城市播放器运行 `city-review` 时自动分类。自编城市 HTML 使用 `python scripts/production.py publish-preview 已完成的预览目录 --city --output-dir 本期/前审`。给最新版补入口播稿或来源说明后，运行 `python scripts/production.py organize-city-preview 本期/前审` 刷新分类入口，沿用原版本号。已有编号版本若各自保存一份媒体，可运行 `python scripts/production.py share-preview-media 本期/前审`，工具逐文件核对大小和哈希后再换成共享链接。

出片和复核都指向用户选定的编号版本。以下命令以第二版为例。

```sh
python scripts/production.py city-render 本期/前审/v2 --output-dir 本期/正式交付
python scripts/production.py city-verify 本期/前审/v2 本期/正式交付/v2/城市正片-v2.mp4
```

进入[正式交付](delivery-check.md)时，`promote-delivery` 读取该版 `三维漫游/delivery.json`，自动关联已核对的 MP4。海报、文案和交付说明随本期补齐。

## 城市海报用本地实物作参照

三比例各走一次 `production.py city-poster 当期项目 封面取材.json --ratio 16x9`（另两个值为 `4x3`、`3x4`）。把返回的 `prompt`、`referenced_image_paths` 原样交给 ImageGen。脚本会在调用前保存正文、用途和参考图角色。将返回的 `generation` 随海报写入交付清单对应的 `poster_*` 角色；正式检查复核两类图片、原文与哈希。每个比例选一张已认可的同栏目排版参考，另配当期地点实物参考，缩成手机缩略图后核对轮廓、物件、城市名和栏目名。

```json
{
  "city":"本期城市名",
  "style":{"16x9":"参考/系列横版.png","4x3":"参考/系列四三.png","3x4":"参考/系列竖版.png"},
  "place":{"name":"本城地点的专名","visual":"能据以辨认的外形、材质、空间关系","source":"当地原始资料","image":"参考/本城实景.jpg"},
  "detail":{"name":"片中出现的当地物件或食物","visual":"器型、做法或纹饰细节","source":"本期取材出处","image":"参考/本地物件.jpg"}
}
```

这两项共同说明这座城市：旧窑拱与瓷器、沿江楼阁与本地吃食都是已用过的构图思路。下一期重新取材。第二件物品可以仅使用有出处的文字细节。海报仍按三种画幅各自构图，生成与核对记录随本期保留。

平台专版的文字范围由本期 `forbidden_mentions` 补充。实景、模型贴图和海报中已经入画的人像和题字须看图核对。

区县联读可用计划的 `district_atlas` 设置 Web Mercator 底图 `image`、经纬度范围 `bounds`（西南东北）、`credit`、结束的 `until` 句和有序 `entries`。每项用 `cue`、区划 `name` 和 `detail`，可配带地点说明及署名的实景图片。全域三维模型按完整区县范围采集高程，地形 `surface: "contour"` 可直接搭配已配准的银蓝等高线纹理。全景镜头启用时，路线计划 `municipal_overview: true` 将目标区县绘入全域图，`road_legs` 可引用已与站点对齐的实测公路线形（站点序号至模型坐标折线的映射）。
