# 城市片的局部补稿和有声前审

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

在计划 `coverage` 中用以下原样键名登记完整城市片的十四项内容。

`代表风景`、`吃`、`喝`、`游玩`、`特色区县与周边`、`城名沿革`、`人物与文艺`、`地方诗文`、`历史文化遗产`、`展馆与展品`、`学校`、`本地企业与产品`、`城市发展`、`政务与公共生活`。

每项填 `cue`（首句 ID）、可选 `through`（末句 ID）、`detail`（该区间实际说出的具体细节）、`source`（已核对的原文链接或书名、卷页）。同一故事可覆盖几项，各自指出对应的原句。把分句稿写成 `{"captions":[{"id":"ferry","text":"……"}]}`，此时无需音频或时码。运行：

```sh
python scripts/production.py city-check-script 本期.json 分句口播.json
```

默认 `scope: "full"`。用户指定专题时填 `topic`，单段试听或节选填 `excerpt`。历史完整片计划缺少题材记录时，用现有稿件补登记；原来交付的 HTML 可照常打开。自编视觉工程也沿用这份题材核对。工具检查出处字段、原句和时序；史料真伪、故事是否讲清及音色听感由制作者核对。

“地方诗文”的 `detail` 填实际念出的诗句，`source` 指向原作或可靠整理本。“人物与文艺”填对应人物或作品的口播和地方史料。两项都填写 `cue`，跨句时加 `through`。把必讲原句、人名和读出口的篇名放入 `required_mentions`。区县归属、实拍地点和古今关系在取材表与分镜中核对。

城名段的 `steps` 把每个阶段锚定到讲述它的句子。下面是字段示意，实际项目要用本城的称谓、年代及史料。只有一个名称时也能登记其来历。其他展品、工序、公共服务流程可用顶层 `reveals`，每组含 `title`、`items`、`through`，与城名项的步骤结构一致。

```json
{
  "城名沿革": {
    "cue": "old_county", "through": "later_prefecture",
    "detail": "这一时期两级辖区同时存在", "source": "本期所引地方志卷页",
    "steps": [
      {"cue":"old_county","mention":"旧县名","text":"早期 · 旧县名（县）"},
      {"cue":"later_prefecture","mention":"府名","text":"后期 · 府名辖旧县"}
    ]
  }
}
```

城名沿革默认按最终音轨的对齐字表定位 `mention`，只显示此刻说到的城名，下一名称接替上一项。旧字幕没有字表时按所在句起点切换。底部双语字幕按意群整条显示。

完整城市片先在地图段口播系列征集句“下一站想看哪座城？把地名留在评论里。”也接受南昌版“哪座城市”。本期有指定的不同问法时可用 `opening_invitation` 填入指定台词。配音前按首个实景的 cue 检查；以秒数指定切镜时，最终前审再按实际音轨核对位置。

完整片另填 `ending`，例如 `{"cue":"last_walk","credits":["摄影与影像　作者或机构","史料与展品　馆藏和档案来源"],"credit_cues":["street_photo","museum_photo"]}`。`cue` 指最后一段有声收束的首句；出处可在最后一句之后单独显示 4 秒，最多三行。城市系列默认使用电影式片尾，设置与署名一一对应的 `ending.credit_cues`，每项引用本片照片镜头的 cue；实景组间叠化，所有“类别　出处”整组随时间轴匀速自下向上滚动至最后一行离场，暂停和拖动与画面同步。每个实景或示意镜头的 `credit` 记作者、来源、许可及必要的加工说明，随前审导出详细文本，正式交付时一并收录。PCM16 WAV 会从实际采样检查片尾衔接，报告超过 1.2 秒的长停顿；已听查且确需留白的句间停顿可逐条记为 `ending.pauses: [{"after":"句子ID","reason":"这一处留白的实际用意"}]`。其他位深请另行试听。首尾整段仍要连播核对，包括措辞不同而意思重复的邀约。

## 用实际旁白生成有声前审

已有专门设计的工程可继续使用。制作本期/前审时，可将编排好的镜头交给公共播放器。下面是一个节选的分镜结构。每个镜头用 `start` 秒或最终字幕中的 `cue` ID 定位，第一个从 0 开始，下个镜头的起点就是上个镜头的终点。

```json
{
  "scope": "excerpt",
  "title": "分镜节选",
  "fps": 60,
  "audio": "旁白.wav",
  "captions": "已对齐字幕.json",
  "map": "本期地图.json",
  "shots": [
    {"start":0,"map":"intro"},
    {"cue":"street","video":"实拍/街道.mp4","offset":1.5,"label":"当地街名","credit":"作者 · 来源"},
    {"cue":"detail","image":"实拍/街道细节.jpg","transition":"dissolve","credit":"作者 · 来源"}
  ],
  "required_mentions":["本期必讲的专名"],
  "terms":["待听查的地名"]
}
```

```sh
python scripts/production.py city-review 本期.json --output-dir 本期/前审
```

路径相对于声明它的 JSON。字幕项含 `start/end/text/en`，分镜引用的字幕另加 `id`。时间用最终旁白的对齐秒数，完整片须附 `audio_sha256` 核对 WAV 并填写 `terms`。可选 `required_mentions` 核对最终中文字幕中的必讲名称，`terms` 生成逐句试听索引，两者均支持跨条匹配。名称出现后仍须核对讲述内容。

城市片画内字幕以暖金色标出关键词，沿用白字、描边与透明背景。中文默认匹配本期城名、站名和 `terms`。可在对齐字幕文档或单条字幕设置 `keywords` 和 `keywordsEn` 指定中英文词组；单条优先，空数组可关闭该行高亮。

实拍视频按原速播放、使用本期旁白。照片支持 `fit: "cover"` 缓推或 `"contain"` 保留全图。照片接点默认柔和叠化或柔边擦入；连续的原视频可按内容接剪，视频换章可从共享 GL 目录选择。用 `transition` 指定 `cut`、`dissolve`、`door`、`converge`、`slide`、`radial`、`wipe`、`flip` 或[共享目录](gl-transitions.md)中的任一种 `gl:名称`。GL 接点在制作机用前后镜头预渲成短片，随本地 HTML 分发；无需在观众设备上运行 shader。字幕、城名步骤与出处独立绘制。`label` 保留地点、年份及必要示意说明。

在一个章节的首镜可写 `section` 标明章节名，属于学校或企业产品补充的镜头可分别标为 `supplement: "school"`、`"product"`。播放器使用的实际时间会汇入 `镜头节奏.json`，可查看各章起止、连续补充片段和各类补充用时。选题人据此判断详略，各期按自己的内容取舍。

全国片头已经落到实景时，可让下一张照片使用 `presentation: "full-photo"` 延续落点。连续的全屏照片以叠化相接。旁白开始步行时，用 `map: "local"` 和 `presentation: "street-model"` 留足看清街道的时间。在目的站设置 `streetFlight: true`，镜头按路网拐弯，市域定位和航拍在角落出现。`streetScene: true` 在市区到站时省去行程小图。地点引线从地图落点伸向照片左边缘，照片展开至与其他站一致的图幅，离站前沿引线收回。全屏全景、区县联读和片尾接在收拢后。跨县转场若挤占上一站的实景，可在目的站设置 `panoramaDuringFlight: true`，让市域定位在下一段路线播放时出现在角落。核对实景完整展开后的停留时间，展开和收拢各占的时间要另计。区县联读的每个地点用 `image`、`photoLabel`、`credit` 登记对应照片、画面说明和出处。

使用同一预览根目录。双击命令返回的 `vN/index.html` 即可播放。目录还含媒体、两份 SRT、逐句试听页、素材与资料来源，以及 `城市前审核对.json`（题材时间、转场分布、片尾停顿）。下游使用已确认的同一组件导出视频：

```sh
python scripts/production.py city-render 本期/前审/v1 --output-dir 本期/正式交付
```

发布前按城市路线复核事实、听感和素材许可。

## 地图配置

首镜从第 0 秒使用 `map: "intro"`。地图配置提供 `country`、`districts` 文件路径（同坐标系 GeoJSON FeatureCollection，省要素含 `properties.adcode/name`）、`provinceId`、`footprints` 路径、本期 `current`（`id/name/coords`）及 `places`。用 `attribution` 登记地图来源。足迹按首次讲述顺序记录 `id/name/coords` 和对应作品，新城市追加，生成预览只读到本期。

首镜使用[银蓝星空地图](../../assets/city-story/starlight.jsx)。[底图生成器](../../scripts/city_starlight.py)按本期市界、`places` 和路线站点取景，自动避让标题、指北针和字幕。星光落点在市域范围内按固定种子生成，表示装饰性灯光。全城图标注地点方位，街区移动再按路网展示。城市英文名可填 `current.nameEn`，站点英文名可填 `stops[].labelEn`，用已核实的名称，缺省时只显示中文。

全国足迹和市域全景共用首镜时长，建议 8–10 秒。以照片粒子接首个实景时保留末段给照片展开。首镜短于 3 秒时只播放银蓝全国地图，避免文字和粒子一闪而过。使用已确认的 `intro_video` 时直接播放原开场。前审离线保存星空与市域图层，跳播和导出按相同帧绘制。

足迹中的历站从首帧填亮完整市域，飞线抵达时再点亮本期。按 `properties.adcode` 在全国省级底图（直辖市）和本期可选的 `regions` 中匹配；缺少的历站从足迹 JSON 旁的同名 `.geojson` 补入，例如 `足迹.json` 配 `足迹.geojson`。登记新一期时，把同坐标系的本市 Polygon 或 MultiPolygon 和来源一并留在系列市界文件中。只补此前已讲的城市，缺界会报出城市名和代码。取景随最近两站和本期市域调整。区县镜头写 `{"cue":"county","map":"local","focus":"已配置的区县名"}`，依分镜累积点位。`places` 各项含 `name/coords`，可用像素 `offset` 避让标签。预览与成片共用[地图组件](../../assets/city-story/city-map.js)，默认 60 帧/秒，可由分镜顶层 `fps` 指定。

```js
const drawMap = createCityMap(canvas, {country, districts, series, currentId, provinceId, places, regions});
drawMap({mode: 'intro', time: mediaTime - shot.start, duration: shot.end - shot.start});
// visible、focus 分别表示已出现的地名和本段讲到的地名。
drawMap({mode: 'local', time: mediaTime - shot.start, visible, focus});
```

## 字幕导出与逐句试听

城市片的中英文字幕按意群分条。每条从起始帧同时完整显示中文和英文，到下一条按对齐时间切换。前审和成片共用这一显示方式。城名标注可以按旁白单独切换。

城市前审复用[字幕工具](../../scripts/city_captions.py)。单独导出时运行：

```sh
python scripts/city_captions.py aligned.json --audio final.wav --output subtitles --term 待复核地名
```

`--term` 可重复，省略时只导出两份 SRT。试听页按相对路径引用 WAV，随项目保存。

## 三维路线、离线全景与图片转场

完整城市片默认使用三维。把当期模型清单放在计划旁的 `路线模型.json`，也可以用 `route3d` 指定路径。全国开场按本期足迹、市界自动生成透视三维地图，落点后按本期图片聚成粒子再显现实物。默认采样首张实景照片；第一站从视频或地图进入时，可用顶层 `particle_subject` 指向本期主题图片。已有带地势的本期三维开场影片可用顶层 `intro_video` 指定，时长须覆盖全国地图段。如果已确认的开场包含首站实景，在计划中设置 `intro_video_end` 为它在时间轴上的结束秒数。开场视频静音播放，全片共用最终旁白和字幕。用户明确选二维时设 `"map_mode":"2d"`。节选可以用 `"map_mode":"3d"` 走同一路线。开场根据足迹中的上一站和本期城市画飞线，到达后高亮；入城后依照旁白平移至各站。全景页可旋转、缩放、平移、点击地点、查看道路与建筑名，并随预览输出可复用的 `城市模型.glb`。模型数据、地名、城市中心、照片、地理底图、朋友的经历都来自本期。

```json
{
  "terrain":"地形.json", "texture":"底图.jpg", "annotations":"标注.json",
  "attribution":"本期实际采用的地形、底图、建筑来源与署名",
  "stops":[
    {"cue":"bridge","label":"实际桥名","lon":115.12,"lat":29.85,"range":125,"flightSeconds":2.0},
    {"cue":"tower","label":"实际塔名","lon":115.13,"lat":29.86,"range":75,"flightSeconds":1.2}
  ]
}
```

- 每站使用最终字幕的 `cue` 或镜头的 `start` 秒数，第一站从全国地图后的首镜开始。首镜需容纳飞行与照片展开。一个站内可有任意多个镜头，重复到访可再列一站。
- `terrain` 使用 Web Mercator 瓦片坐标。字段 `zoom,x,y,size` 分别是层级、左上角瓦片坐标及一块瓦片对应的模型单位。`w,h` 是地块宽深，正 x 向东、正 z 向南。PNG/JPEG 底图与这一范围对齐。`gw,gh,dem` 是从西北往东、逐行向南排列的高程网格。可指定 `baseElevation,verticalScale`。建筑用 `buildings:[[实测或标明估算的高度, [[x,z],…]],…]`，树木用 `trees:[[x,z],…]`。标注文件用 `roads:[{"name":"道路名","path":[[x,z],…]}]`、`landmarks:[{"name":"建筑名","xz":[x,z]}]`。使用已采集的本城公开轮廓和高程；缺少观测的数据在署名中标明示意。
- 市内地图、区县联读和互动全景沿用银蓝地形、白色文字与细亮线。配色见 [地形色表](../../assets/city-story/local-map-style.json)和[路线色表](../../assets/city-story/route-palette.js)。由当地高程生成等高线和明暗，地图纹理提供亮度细节。外接街图保留原文件及配准，仅在显示底图时统一色调。近邻站点可用 `regionLabel` 合并。实景照片保留原色。首站和山区各抽查一帧，确认地形连续、道路可辨，并排除带鉴权提示的占位图片。
- 每张照片保留轻运动，覆盖 `cover` 和 `contain`。到站展开气泡，离站收起。同站换图保留旧画面并提前加载新画面，默认交替使用波形擦入、柔边擦入和拱形擦入。用镜头字段 `photo_transition` 指定 `city-wave`、`city-arch`、`feather` 或 `dissolve`。普通城市片也检查不同图片之间的硬切。HTML 生成时实际拖动播放进度，检查图片加载、运动和柔和接点的双层显示。
- 默认 `routeCamera: "stable"`，城内各站共用同一底图和比例尺，换站时平移并持续显示起讫站和市域小图。有路网时沿路径绘制，无连通路径时标明地点方位示意。选用旧版飞行与站间全景时，在路线模型设置 `routeCamera: "cinematic"`。单站明确配置的全景、街区三维或已确认镜头继续按该站配置播放。
- 单改字幕、配音或照片时，沿用已确认的街区底图、比例尺和路线含义。在路线模型的 `streetMap` 填本期已配准的北向街图 `image`（PNG 或 JPEG）、Web Mercator 瓦片层级 `zoom`、左上角瓦片坐标 `x/y`、每瓦片像素 `tile`、每图像像素对应的画面像素 `scale`。底图须覆盖每一站和路线上全部折点。仅确认地点时设 `locationsOnly: true`，以虚线连接站点；沿线补充的地点用 `labels: [{label, lon, lat}]`。三维全景采用独立地形纹理。验收时在原版和新版跳到相同时间，比对底图、起讫站和比例尺。 同一城市在同一交付目录续版时，构建会继承上一版登记的街图及配准参数。旧版缺配准记录时从原计划恢复。完整城市口播也会检查整篇英文是否缺少句末标点。

- 城市内不画飞线：路线模型可加 `"network":"路网.json"`，内容为 `roads:[{"cls":"道路等级","brunnel":"bridge","path":[[x,z],…]}]`、可选 `residential` 与 `water:[[[x,z],…]]`（水域环，沿街补房时避开江面）。首站定位在起点。有连通路网的后续站点，在两站三维画面间展示实际路线、起讫点、沿途路名和估算路程。未指定 `flightSeconds` 时按路程和首镜可用时长分配；路线模型顶层 `routeSpeed` 大于 1 可加快后续路段，例如 `1.5`。该参数只改地图动画，旁白、字幕及首站时间锚点沿用原时间轴。站点离路超过约 60 个模型单位或不连通时，该段回退直线并仍贴地。有路网时，站点附近沿街补充的房屋属示意，须在 `attribution` 中说明。全景页提供「路线漫游」，沿同一组站点与路网在三维模型中行进。
- 某站的建筑特写或镜头已经确认时，可在该站设置 `approved_view`，以 `from`、`stop`、`hop` 分别指向该站出发帧 JPEG、到站帧 JPEG 和整段飞行 MP4（相对于路线模型清单）。飞行片长度覆盖该站的 `flightSeconds`。脚本逐字节复用三份素材。换城市时按当地实测轮廓和影像制作；登记卫星底图、楼高和地标模型的来源，明确估算与形制示意。
- 当期的必讲原句、开场约定和禁用表述可分别填 `required_mentions`、`opening_mentions`、`forbidden_mentions`。例如朋友希望出现的制作方式放在开头，在正文合适的地点带出朋友印象；不公开的人名和容易混淆的产品归属保存在项目约束。以原稿及对齐字幕两次核对。专名、年份用实际整句试听；最后一句完整收音后留出画面，再进出处卡。

## 连续修订与成片

每座城市使用自己的前审根目录，同一期的修订始终传入这个目录。

| 位置 | 用途 |
| --- | --- |
| `index.html` | 打开最新版。需要指定版本时，打开 `v1/index.html`、`v2/index.html` 等固定入口。 |
| `共享资源/` | 本期各版共用照片、旁白和地图镜头。各版的 `media` 使用相对链接，同名文件内容变化时仍保留旧版对应的素材。整期迁移时一起移动前审根目录。 |
| `配套文件/` | 按实际产物建立「播放与试听」「字幕与文稿」「资料与核对」「技术文件」四类入口，均指向最新版。 |
| `分享包/` | 仅在用户当次明确要求 ZIP 分享包时使用。为指定版本单独运行 `production.py city-share 本期/前审/vN --output 本期/前审/分享包/城市名-vN-离线播放.zip` 按该版清单和哈希写入实际文件并展开共享链接；按[城市片修订与交接](../routes/city-story.md#城市片修订与交接)独立解压实播。 |

标准城市播放器运行 `city-review` 时自动分类。自编城市 HTML 使用 `python scripts/production.py publish-preview 已完成的预览目录 --city --output-dir 本期/前审`。给最新版补入口播稿或来源说明后，运行 `python scripts/production.py organize-city-preview 本期/前审` 刷新分类入口，沿用原版本号。已有编号版本若各自保存一份媒体，可运行 `python scripts/production.py share-preview-media 本期/前审`，工具逐文件核对大小和哈希后再换成共享链接。

导出前验证本版播放器、已冻结的合成组件、媒体和依赖锁文件指纹；后续修改公共组件，仍使用该版合成代码。测试样片和抽帧放在制作目录，交付时提供实际确认版本。使用以下入口从城市预览合成一条完整视频，包含画内字幕与旁白。命令会扫描实际导出的图片接点后写入 `正式交付/v2/城市正片-v2.mp4`。

```sh
python scripts/production.py city-review 本期.json --output-dir 本期/前审
python scripts/production.py city-render 本期/前审/v2 --output-dir 本期/正式交付
```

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

制作平台专版时，先读本系列的发布约定，在当期分镜登记中英文需要删去的表述（`forbidden_mentions`）。在相关站点设置 `mapOnly: true`，并把该段分镜设为 `map: "local"`，即可只展示三维地点。脚本会拒绝混入该站的照片或视频，并检查实际播放器中的气泡。前审也检查站名、简称、路名、地标及当期和继承的街图标签。海报与实拍素材中已经入画的人像和题字须看图核对。

区县联读可用计划的 `district_atlas` 设置 Web Mercator 底图 `image`、经纬度范围 `bounds`（西南东北）、`credit`、结束的 `until` 句和有序 `entries`。每项用 `cue`、区划 `name` 和 `detail`，可配带地点说明及署名的实景图片。全域三维模型按完整区县范围采集高程，地形 `surface: "contour"` 可直接搭配已配准的银蓝等高线纹理。全景镜头启用时，路线计划 `municipal_overview: true` 将目标区县绘入全域图，`road_legs` 可引用已与站点对齐的实测公路线形（站点序号至模型坐标折线的映射）。
