# 城市三维漫游与有声前审

只给城市名时优先按[独立建项与编排](city-start.md)操作。下文是手动建项和已有项目的精调参考。`city-plan` 默认从空足迹开始，显式传 `--series 系列目录` 才读取旧版足迹、共用地形与镜头参照。从技能根目录运行下列命令。修改技能时用临时目录验证，制作某期时才把结果写入该期项目。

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

新建计划带 `series_standard: "immersive-v1"`，由[系列检查](../../scripts/city_series.py)贯穿口播、前审和封存。完整片保留 `scope: "full"`、`map_mode: "3d"` 与路线的 `routeCamera: "roam"`。配音前先定好三件实物、全景、首站和能从全景进入的本城场景。旧计划可继续复现。专题和节选按用户实际指定的范围设置 `topic`、`excerpt`。

完整漫游的 `coverage` 每项登记 `source`、口播起句 `cue`、可选末句 `through` 和能在旁白中找到的细节 `detail`。以下六项另有必填原文。区间从首次 `map: local` 起，到 `ending.cue` 之前。名称和细节分开填。检查稿件时逐一对照口播，带声音构建时在 `spoken_on_route` 记录对应镜头。看过画面后再确认镜头确实拍到了所讲细节。

| 题材键 | 另填的原文 | 细节选什么 |
|---|---|---|
| 历史事件 | `name` 事件、`era` 时间 | 后果或留下的痕迹 |
| 吃 | `name` 地方小吃 | 做法或吃法 |
| 学校 | `name` 大学或高校全名 | 一件当地校史或贡献 |
| 人物与文艺 | `name` 代表人物、`relation` 人物与当地的关系 | 具体事迹或作品 |
| 展馆与展品 | `name` 博物馆或博物院全名、`exhibit` 馆藏名 | 展品上看得见的特征 |
| 地方诗文 | `name` 诗人、`work` 篇名、`quote` 原句 | 作者、作品与地点的联系 |

高校、博物馆或诗作查无合适材料时，在该项的 `alternative` 说明查过什么和替代依据，按实际名称填写，保留出处、作品或藏品原文和细节。

## 按参考片调整换气

新完整片的 `city-review --check-only` 与有声构建自动核对 `audio.pacing`。普通话默认 `pacing: {"target":4.78,"pause":0.46}`，对应含换气的每秒字数与换气中位秒数。字速超过参照 8%、至少测得三次换气但中位长度不足参照的八成，或 15 秒以上完全测不到换气时，先回听再继续。以 10 毫秒为一窗，均方根比第 95 百分位低 24 dB、持续至少 180 毫秒才计停顿，长留白单列。配乐版用 `--voice-only` 建项，用纯旁白绑定字幕。用户另定节奏时按实际参照改两项。

先比较两条干声。计算中文口播字数时计入数字，去掉标点与空格，时长包括自然停顿，剔除音乐和片尾。若句间过密，使用绑定字幕的单声道 16 位 PCM 原声。下例中 `4.78` 是每秒字数，按本期参考调整。已达到目标或需要加快时，跳过这一步。

```sh
python scripts/city_pacing.py 本期/旁白.wav 本期/对齐字幕.json --output 本期/调整换气 --target 4.78
```

[换气脚本](../../scripts/city_pacing.py)需要 NumPy。保留分句标点和逐字时间，录音分组明确时可用 `--group-ends` 列出各组末句 ID。脚本只在实际低能量区与语句边界吻合处插入停顿，按句内、逗号、句号和段落分配长度。原始发音保持原速，输出新目录中的旁白、对齐字幕与逐样本停顿清单。复听开头、连读专名、章节交界和末句，沿同一时间轴重排镜头和片尾。把计划的 `audio` 与 `captions` 同时指向新版本。已有配乐时先用新干声重做终混，保留 `voice_only` 对应关系。

## 用实际旁白生成有声前审

```sh
python scripts/production.py city-review 本期/本期.json --check-only
python scripts/production.py city-review 本期/本期.json --tour-preview 本期/互动试逛
python scripts/production.py city-review 本期/本期.json --output-dir 本期/前审
```

新三维漫游用第一条预检，再用第三条直接生成[单文件有声 HTML](city-live.md)。浏览器按旁白时间实时画地图、模型和片尾。这个过程不生成分镜视频和整片 MP4。将编号目录里的 `index.html` 单独复制到空目录，改成城市名实播。顶层 `index.html` 只负责定位最新版。

第二条只在需要提前看模型时使用。[静音试逛](../../scripts/city_tour.py)指定新目录，不占前审版号。新计划打开后先看[主城俯瞰](#进城全景和特色场景)，拖动转向，滚轮或双指缩放。试逛页用 `index.html?frame=整数帧号`，有声单文件用 `index.html#frame-整数帧号`。

有声版用 `#overview` 看主城，`#city` 看区县，`#route-站号` 看沿途，`#model-镜头序号` 看实物。序号从 0 开始。不同机位可指向同一模型。检查一次上一站、下一站、切换日夜和返回影片。

实时单文件可[直接出片](city-live.md#从单文件导出成片)。需要沿用逐镜预渲染时，再在第三条命令后加 `--bake-video`。这条兼容路径沿用静音试逛和逐镜预渲染，先检查可用空间，再按试帧估算缓存与用时，另留成片和交换空间。视频版会依赖共享资源。需要保留的旧版本和链接不要清理。

打开生成的 `vN/index.html` 看影片和三维漫游。配音、双语字幕及本期实物模型使用相同的分句编号。地形与路线见[三维路线](#三维路线离线全景与图片转场)。续改和出片见[连续修订与成片](#连续修订与成片)。

## 地图配置

地图资料见 [map_config](../../scripts/city_production.py)。使用同一坐标系的全国和区县 GeoJSON，足迹按首次讲述顺序登记。本期城市使用已核实的中英文名与坐标。

新建漫游默认用 [立体地形与金色飞弧](../../assets/city-story/relief-flight.jsx)（`intro_style: "relief"`）。填好上一站和本城坐标。首次没有上一站时，画面从外侧引入飞弧，只标本城。可选 `flight.cue` 指定地图内的出发句，`flight.seriesTitle`、`flight.seal`（最多四字）、`flight.originEn` 分别指定栏目名、印文和出发地英文名。本城及站点英文名用 `current.nameEn` 和 `stops[].labelEn`。新完整片明确改用外部片头或星空时，在 `intro_override` 记下本期要求。旧漫游可显式指定 `intro_style: "starlight"` 沿用[星空地图](../../assets/city-story/starlight.jsx)。

星空地图上不同坐标的站点共用简称 `shortLabel` 时，改用完整站名 `label` 分别标注。全名仍重名时，请给各站设置可区分的名称。重访同一坐标保留行程顺序，地图只画一个站点标记。

在 `match_cut` 依次配置三件不同的本地 GLB、名称、机位与口播句 `shape_1`、`shape_2`、`shape_3`。留足全国地图至少三秒，三句依次在下一镜之前开始。按 1280 × 720 计算，飞弧两端是 (100,460) 和 (1180,460)，弧顶在 (640,232)。第一件实物从这个轮廓开始。另两个接点写在 `match_arcs`，每项为 `[半宽, 弧顶纵坐标, 两端纵坐标]`，水平中心都是 640。用模型和相机对齐实物轮廓，[轮廓检测](../../assets/city-story/flight-geometry.mjs)取加字前的首尾帧，检查结果见 `运镜.json` 的 `contour`。没有分句锚点的旧计划仍按原帧长倒推。

[圆缘机位工具](../../scripts/city_arc_fit.py)按模型半径和圆心位置拟合一个机位，填入 `poses` 的起点或终点。例如 `python scripts/city_arc_fit.py --plane xz --radius .32 --level .12 --pitch 1.5` 俯看圆心在 (0, .12, 0) 的水平圆缘，可加 `--yaw`，角度用弧度。正视圆心在 (0, 0, .12) 的竖直圆缘时改用 `--plane xy --level .12`，省去两角。默认对齐全国飞弧，接下一件实物时给两边同一组 `--arc 半宽 弧顶纵坐标 两端纵坐标`。拟合只计算几何，遮挡和边缘对比度仍用实渲帧核对。

[地图编排](../../scripts/city_production.py)从系列足迹旁的同名 `.geojson` 或本期 `regions` 按 `properties.adcode` 读取历站的市界。本期口播提到的地方和行政范围要与实际年代相符。平台发布状态单独记录。

## 字幕导出与逐句试听

城市片的中英文字幕按意群分条。每条从起始帧同时完整显示中文和英文，到下一条按对齐时间切换。前审和成片共用这一显示方式。城名标注可以按旁白单独切换。

城市前审复用[字幕工具](../../scripts/city_captions.py)。单独导出时运行：

```sh
python scripts/city_captions.py aligned.json --audio final.wav --output subtitles --term 待复核地名
```

`--term` 可重复，省略时只导出两份 SRT。试听页按相对路径引用 WAV，随项目保存。

## 三维路线、离线全景与图片转场

[路线编译器](../../scripts/city_roam.py)把街区、沿路跟拍、实物近景和轮廓衔接编入同一部影片。[单文件播放器](../../assets/city-story/live-player.js)按音轨走完全程，可以随时转动模型、回到原处继续播放。旧预渲染版使用[原播放器](../../assets/city-story/roam-view.js)。

完整漫游默认 `allow_stills: false`。口播预检和实际构建均检查独立的 `image` 镜头。实时单文件用地形和模型镜头，可以内嵌纹理与图文导览。若明确要求沿用旧版外部素材，改走 `--bake-video` 路径，按实际需要在计划中设 `allow_stills: true` 或 `allow_video: true`。

### 进城全景和特色场景

`city-plan` 在三件实物切换之后、首站 `map: local` 之前放一镜 `{"cue":"region","map":"region","role":"overview"}`。这一镜用本期 `street.glb` 俯瞰主城。[相机](../../assets/city-story/roam-camera.mjs)按站点密集的城区取景，避免远郊单站把主城缩得过小。只写 `map: region` 的旧镜头仍显示区县。

若片中正上方的切换栏挡住了塔尖、匾额或山脊，可在 `路线模型.json` 里加 `"film_view_switch": false`。影片保留地名、路线和字幕，互动全景仍可切换视角。省略此项时沿用原有画面。

单独建了远景模型时，在同一镜保留 `cue` 和 `role`，将 `map` 换成 `model` 指向本期 GLB，登记 `label`、`credit` 和使用依据，填写首尾 `poses`。全片只设一镜进城全景。远景模型须与街区共用原点、朝向与比例尺。需要从俯瞰连续下降时，把全景的末机位原样填作相邻街区的首机位。两镜都写明 `poses`，核对昼夜和建筑轮廓。机位吻合时，影片在街区镜头开头短暂叠化，最长约一秒。机位字段见[街区建模](#街区建模与-blender-抽帧)。

新完整片须在进城后的一处独立地标或叙事场景的 `model` 镜头里设置 `featured_view`。本镜或前一镜的旁白要点到入口名，简称可在 `featured_view.mention` 填旁白原文。入口名为 1 至 10 字，播放器自动加“走进”。下面的数值仅示意机位格式，需按实际模型调整。

```json
{
  "featured_view": {
    "label": "老街",
    "poses": [[0, 4, 0, -0.3, 0.5, 32], [0, 1.6, 0, 0.1, 0.2, 12]]
  }
}
```

两处机位控制互动场景的起点和终点，沿用原镜头时长和模型动画，影片保留自身运镜。全景与片头轮廓镜头不设置此入口。单文件版检查 `index.html#overview` 能看到主城、环绕和区县入口，用 `#feature-镜头序号` 看已配置的特色场景。旧版静音试逛仍用 `#feature`。从有声影片中段点“城市全景”，换站后点“返回影片”，核对回到离开影片时的帧。

### 街区建模与 Blender 抽帧

- 建项用 `--streets` 读入本地 [GeoJSON 街区](../../scripts/city_geodata.py)，提供高程和数据出处。建筑取高度或楼层，保留中庭。标为 `natural=tree` 和 `highway=street_lamp` 的点分别放置树与路灯。[街区生成器](../../assets/city-story/street-mesh.mjs)按 `metresPerUnit` 换算尺寸，对近处补足屋顶、设备和植被层次。山墙按真实坡度做压顶，另用整面砖纹防止斜边截出半扇窗。局部补出百叶风口和挑檐，保留院落开口。屋顶形式、窗格和材质属示意。
- 在路线模型的 `street_models` 数组逐件登记地标。每件含 `label`、`model`（相对路线文件的自包含 GLB）、`xz`（地形内坐标）、`scale`（模型单位换算为地形单位的正倍率）、`yaw`（弧度）、`credit`、`rights` 和 `evidence`。底部原点贴地，先清掉占据该位置的占位楼。使用 `--city-glb` 时直接在外部场景里放好地标。
- 沿路飞行保留站点和路径。切入已配准的局部镜头可用 `map: local` 和 `role: street-detail`。用 `poses` 给出首尾，用 `moves` 中的 `cue` 和 `pose` 将转弯、抬升和推进对准讲述。机位按目标 x、y、z、方位角、俯仰角、距离排列，角度用弧度。
- 有 Blender 时，[导出器](../../scripts/city_blender.py)保留打包的市区运镜工程。按街区镜头切换日夜，玻璃、瓦面、树冠和路灯分别处理，重开工程校验光照和相机。用下面的命令从本版工程实渲，帧号取自同版 `运镜.json` 的 `cameras` 首列，从 0 计数。选日夜、最近地标、最高俯瞰和最急转弯处。工程只含街区运镜，独立实物、字幕和片头在播放器另查。样帧保存在本期制作目录，另取空目录复检。

```sh
python scripts/city_blender.py check "$edition/市区运镜.blend" \
  --width 960 --samples 8 --output-dir "$work/抽帧"
```

默认从同目录的运镜和镜头节奏中选出日夜最近处、相对目标最高处及同镜内视线转动最快的一帧，自动去重。加 `--frames 120 250` 可改用本期指定帧号。

### 按尺寸生成地标

[city-model](../../scripts/city_model.py) 用一份参数生成两种精度的自包含 GLB。先运行 `python scripts/production.py city-model --help` 查看可用类型。示例尺寸只供试做。选择与本城实物相符的构件，按当期资料修改参数，再生成模型。配置和结果都放在本期项目，保留原文件，改版时换文件名。

```sh
work=本期
python scripts/production.py city-model --example hip_hall > "$work/models/hall.json"
# 校正尺寸、开间和材质色后再生成两版
python scripts/production.py city-model "$work/models/hall.json" --output "$work/models/hall-street.glb"
python scripts/production.py city-model "$work/models/hall.json" --detail close --output "$work/models/hall-close.glb"
```

- [单层四坡厅堂](../../scripts/city_hall.py) 用 `hip_hall`。檐口总面宽、进深为 `width`、`depth`，柱心到檐边为 `overhang`。正面开间 `bays` 取奇数以便居中设门，侧面为 `side_bays`。由柱距布置窗格和台阶。[屋面](../../scripts/city_roof.py)的起翘、弯曲和瓦垄间距用 `lift`、`curvature`、`tile_spacing`。模型顶高包括脊饰，比 `eave + rise` 高 0.18 米。多层和其他屋顶形制要按实物另建。
- [圆弧石券](../../scripts/city_arch.py) 用 `stone_arch`。按内弧量净跨 `span`、矢高 `rise` 和起拱标高 `spring`。进深为 `depth`，径向厚度为 `thickness`，奇数 `blocks` 控制近景券石数。构件只含券环，桥台、墙体和地面另建。
- [提篮拱桥](../../scripts/city_bridge.py) 用 `arch_bridge`。桥面沿 X 轴，单跨长 `span` 乘跨数 `spans` 得到总长。填桥面宽 `width`、墩底至路面的高度 `deck_height`、路面至拱顶的高度 `rise` 和每跨每侧的吊杆数 `hangers`。从桥头看双拱内倾，再从侧面核对拱顶、吊杆和桥墩。
- [双柱石牌坊](../../scripts/city_gate.py) 用 `stone_gate`。填两柱内侧间距 `span`、柱宽 `post` 和含柱头的通高 `height`。近景增加卷草浮雕。正面匾额可按下文用 `artwork` 嵌图，宽高约为 `0.56 × span` 和 `1.03 × post`。
- [退台玻璃塔楼](../../scripts/city_tower.py) 用 `glass_tower`。在 `dimensions.tiers` 从下往上填写 1 至 8 段，每段给外宽 `width`、进深 `depth`、层数 `storeys` 和层高 `floor_height`，各段居中且宽深不能向上增加。总高按各段层数乘层高求和。用 `dimensions.bay` 指定幕墙目标分格宽，实际按整列等分。街景和近景共用窗格与退台位置，近景加实体竖梃、层间横梁和冠部线脚。用俯视核对退台，再从街面看窗格与楼层能否对齐。
- [双轮缘摩天轮](../../scripts/city_wheel.py) 用 `ferris_wheel`。量轮轴到轿厢吊点的半径 `radius`、轿厢直径 `cabin_diameter`、最低处厢底距地面高度 `clearance`，填轿厢数 `cabins`。`phase_deg` 从正上方顺时针计度，生成静态姿态，轿厢始终竖直。近景补轮缘桁架和窗框。
- [多层石塔](../../scripts/city_kit_pagoda.py) 用 `stone_pagoda`。从地面量到塔刹尖的总高填 `height`，台基外接圆直径填 `diameter`。按实物设层数 `storeys`（1 至 13）、边数 `sides`（4 至 12 的偶数）、顶层与首层塔身直径比 `taper`（0.5 至 1）和栏杆开关 `balustrade`。塔门朝 +Z。灰石砌缝贴图随模型嵌入，按取材调整 `colors.Masonry`、`Eaves` 和 `Spire`。先从斜上方数层和转角，再降到街口看塔门和挑檐。逐帧查檐下穿面、塔刹出框和字幕遮挡。
- [带圈足的青花瓷碗](../../scripts/city_kit_bowl.py) 用 `porcelain_bowl`。碗口朝 +Y，口沿外径填 `diameter`，从圈足底面到口沿的总高填 `height`，胎厚填 `wall`。釉色与茶汤可用 `colors.Porcelain`、`colors.Tea` 调整，`tea: false` 留空碗。用当地食物时另做内容物。先俯视碗口，再斜落看釉纹和圈足。转过背面检查青花接缝，沿桌沿检查接地、茶面与内壁相接处。

- [收褶面点](../../scripts/city_kit_bun.py) 用 `pleated_bun`。按实物填最宽处直径 `diameter`、总高 `height` 和褶数 `pleats`（6 至 24）。先俯看收口，再用相同尺寸另建一份 `flipped: true`，切到翻面后的焦底。做蒸点设 `pan_fried: false`。两面都能落在桌上，默认近景从俯视转到斜侧，可沿桌沿检查接触和褶纹。

- [双头渡船](../../scripts/city_ferry.py) 用 `ferry`，船头朝 +X，水线中心在原点。按船长 `length`、船宽 `width`、水线至甲板高 `deck_height`、水线处相对甲板的宽度收分 `taper`（0.04 至 0.28）建模。可调栏高 `rail_height`、驾驶室长度 `cabin_length`、驾驶室所在侧 `cabin_side`（1 为 +Z，−1 为 −Z）及每侧护舷数 `fenders`。静态模型含两端跳板。要沿航道行驶，在街区建模脚本中将 `ferry_meshes` 的各部件绑定至[同一个运动编号](city-traffic.md#绑定运动顶点)，指定 `body: "ship"`，用场景单位填写船长。

以上构件的尺寸都用米，Y 向上，除单独标明的朝向和基点外，正面朝 +Z，基点在底部投影中心。默认 `street` 放在路线的 `street_models`，`close` 放在独立镜头的 `model`，镜头 `landmark` 对应地标的 `label`。用同一基点和朝向衔接。按实际地形换算 `scale`，参见[地标校高](#建筑近景与-cycles)。生成结果给出字节数、三角面数和模型顶高，实物高度另查依据。

书刊、木刻板和路牌可用[单面印刷板](../../scripts/city_panel.py)。先运行 `python scripts/production.py city-model --example printed_panel`，把输出保存为本期的 `panel.json`。在 `dimensions` 中按米填画面宽 `width`、画面高 `height` 和板厚 `thickness`。平放时印刷面朝 +Y，图上边朝 −Z。竖牌用 `upright: true`，印刷面朝 +Z，图上边朝 +Y。

在 JSON 顶层加 `"artwork": "cover.png"`，路径相对配置文件。PNG 或 JPEG 会按原字节嵌入 GLB，先转正图案、核对授权并清除敏感元数据。保留 `colors.Print` 的白色可避免偏色。省略图案可先试尺寸。运行 `python scripts/production.py city-model panel.json --detail close --output panel.glb` 生成带倒角的近景版，默认街景版为直边。

自建模型时也让图案和底色共用一个面，直接给该面赋 UV，四角与侧壁接合。移除图案下面多余的盖板，避免近乎重叠的两层在推近时交替闪现。用最终机位连播，核对字向、边缘和底色。

制作前看 `city-review --check-only` 返回的 `roam.source_glbs`。按内容去重后的文件数和总字节数是 `unique_files`、`unique_bytes`，`largest` 列出最大的五个源模型。若 `generated_street_excluded` 为真且未另配 `realtime.scene`，街区还要生成。这里只统计原路线的输入模型，最终单文件大小另查。大模型先核对重复网格、远处瓦垄和贴图分辨率，按同一机位复测画面与体积。

扩展构件时，优先使用[通用几何与导出](../../scripts/city_geometry.py)。新增类型在 `city_model.MODELS` 登记参数示例、生成函数和颜色表，保留 `Landmark` 根节点及可选的部件名。运行仓库的 `scripts/tests/test_city_model.py` 测试，所有登记的示例都会用两个景别生成并检查尺度和文件大小。再为本期改进补一个使用不同尺寸的测试，避免把单期特征固化在生成器里。

### 屋面和拱券

先对照立面和斜侧面的资料认清形制。等坡四面屋顶和圆弧券可用[建筑轮廓工具](../../scripts/city_architecture.py)。单位为米，Y 向上。以下尺寸只用于演示。

```python
from scripts.city_architecture import CircularArch, HipRoof

roof = HipRoof(width=12, depth=8, eave=6, rise=2.1, lift=.32, curvature=.54)
hip = [roof.point(0, 1, i / 16) for i in range(17)]
assert hip == [roof.point(1, -1, i / 16) for i in range(17)]
tile = roof.tile_run(side=0, along=4.7, steps=8)

arch = CircularArch(span=6, rise=2.2, spring=1.6)
inner = [arch.point(i / 24) for i in range(25)]
outer = [arch.point(i / 24, offset=.34) for i in range(25)]
```

屋面宽和深量到檐口两端，正脊长为二者之差。`eave` 是檐口中点标高，`rise` 从这里量到正脊，`lift` 控制檐角起翘，`curvature` 从 0 到 1 逐渐加大坡面弯曲。四面从 +Z 开始依次朝 +X、−Z、−X。`point` 的后两个参数分别从 −1 到 1 横穿坡面，从 0 到 1 走向屋脊。相邻两坡用相同的上坡分段数，收成一个顶点处用三角面。瓦垄起点 `along` 从檐口中点沿檐边量，向上保持平行，到斜脊就收住。在斜侧面逆光检查四角是否露缝。

拱券用净跨、矢高、起拱标高确定内弧。不要把从桥底或水面量起的孔高当成矢高。将内外两弧对应的点连成券石正面，再用 `z` 指定进深。拍人车穿门或船过桥时，按导出的动画逐帧检查最突出物件与通道的距离。模型内的距离仅用于检查穿插，和史料尺寸分开写。

### 砖石和铺地

用[建筑材质工具](../../scripts/city_materials.py)给自建 GLB 做可平铺的砖墙、石材、木料或路面。下面的尺寸为演示值。按本期实物或可靠的比例参照调整，注明推算部分。在仓库或独立技能的根目录运行。

```python
from scripts.city_materials import masonry_maps, timber_maps

wall = masonry_maps(
    module_m=(.42, .12), grid=(10, 24), color=(122, 115, 106),
    mortar=(143, 133, 118), joint_m=.011, relief_m=.006,
    roughness=.81, stagger=True, pixels=(768, 512), seed=72,
)
u, v = wall.repeats(8.4, 2.88)
beam = timber_maps(repeat_m=(2.4, .42), color=(143, 87, 52), rings=32, knots=2, seed=19)
```

每块的宽、高含灰缝。这里一张图覆盖 4.2 × 2.88 米，8.4 米宽的墙沿水平方向重复两次。相邻墙段的 UV 延续上段的终点，切开门窗后两边仍要对缝。错缝铺砌用偶数行，整齐排列用 `stagger=False`。

木纹的 U 轴顺着梁、柱或窗棂的长边，V 轴沿横截面。上例的木料每 2.4 米重复一次，宽 42 厘米里有 32 道纹理。相邻木板分别取起点，避免木节排成一行。柱脚、梁头、门框转角要换方向，木料端面另画。远景出现跳纹时先降低条数或增大纹理分辨率。

三个数组均为 RGB 字节。把 `wall.color` 作为 sRGB 底色，将 `wall.normal` 和 `wall.metallic_roughness` 作为线性数据内嵌。后者的绿通道是粗糙度，蓝通道是金属度。用同一套 UV 和重复采样。自绘浮雕可用 `normals_from_height(高度数组, (覆盖宽度, 覆盖高度))`，所有尺寸以米计。门窗凹进、翘起的瓦头和台阶另建实体。从侧面试光，在成片分辨率复查接缝、反光和移动时的闪烁。

### 街上的人和摊位

先给门、柜台、台阶和行人统一米制。用[街道人物](../../assets/city-story/pedestrian.mjs)做中远景，给每人独立的名字、衣着和姿态。站立等候用 `wait`，看手机用 `look`，招呼客人用 `serve`，坐着吃饭用 `dine`，走路用 `walk`。人放进场景后复核鞋底、坐面、碗筷和台面的接触。近距离拍脸和动作时另做精细模型。

下面在项目建模脚本中使用 Three.js、GLTFExporter 和已有的 `scene`。从上面链接的模块导入 `pedestrian`，从[街面距离检查](../../assets/city-story/street-clearance.mjs)导入 `streetClearances`。用父节点设置路线起点和朝向。模型沿局部 +Z 行走，Y 轴向上。

```js
const gait = { step: 0.52, period: 1.08, phase: 0.25 };
const duration = 6, fps = 24, scale = 0.98;
const actor = { name: 'Guest1', x: -1, z: -3, yaw: 0.1 };
const { root, tracks } = pedestrian(THREE, { name: actor.name, role: 'walk', gait, duration, fps });
const path = new THREE.Group();
path.position.set(actor.x, 0, actor.z);
path.rotation.y = actor.yaw;
path.scale.setScalar(scale);
path.add(root);
scene.add(path);
const distances = streetClearances({
  duration,
  people: [{ ...actor, speed: 2 * gait.step * scale / gait.period }],
  fixtures: [{ name: 'Cart1', x: 1, z: 0, yaw: 0.2, width: 1.8, depth: 0.9 }],
});
console.log(distances[0]);
const animations = [new THREE.AnimationClip('Street', -1, tracks)];
const glb = await new GLTFExporter().parseAsync(scene, { binary: true, animations });
```

多人同场时把所有人的轨道放进同一条动画，导出时保留各关节节点。每个步态周期走两步，`step` 为单步米数，`period` 为周期秒数，`phase` 为起始相位。动画应覆盖整段运镜。按实际帧率采样。Cycles 首张对应 Blender 第 1 帧，互动模型按同一时刻取姿态。拖到末尾再倒回，检查鞋底和人物位置是否一致。

人物握工具时，让工具带着手走。将工具原点设在握柄中间，把肩和握点都换到人物根节点的局部坐标。在每个关键帧用同一模块的 `armAt(THREE, shoulder, grip, side)` 求解。前两个位置用 `THREE.Vector3`，负 X 一侧的 `upper0`、`lower0` 用 `side = -1`，另一侧用 `1`。将返回的 `upper` 和 `lower` 分别写入两节手臂的四元数，`elbow` 写入前臂位置。相邻四元数点积为负时将后一组四个分量同时取反。工作台太远时调整站位。导回 Blender 后逐帧核对肘部接缝和掌心与手柄的距离，留意工具另一端是否真正接触工作面。

距离检查按世界坐标计算匀速直线上的最近时刻，包含两帧之间。静止的人速度为零。物件宽、深为施加缩放后的全长，朝向用弧度。返回 `seconds` 和 `metres`，按距离从近到远列出两人的轴线间距或轴线到物件边缘的距离。转弯时分段计算。在最近时刻复查肩宽、手臂和遮挡，尤其留意桌旁的坐姿与招牌下的净高。

### 建筑近景与 Cycles

遇到檐下全黑或远景和主体挤在一起时，可在镜头的 `cycles` 里加 `"sky_strength": 1.3, "haze_start": 120, "haze_end": 850`。前者用 Blender 的世界背景节点控制环境补光，取值 0 到 20。后两项按相机到物体的距离设置空气透视，单位和场景一致，米制模型直接填米。近端从零起，远端必须更远。两项同时填写或同时省略。互动全景沿用该模型的空气透视距离，换镜头时优先用当前设置。天空材质命名为 `sky`，避免天空本身再次着色。先看近处的砖缝、树叶镂空和远处楼群，再决定强度。旧计划省略新参数时保留原光照。

新完整片将至少一栋本地建筑放回街区，为它安排有尺度依据的独立模型近景，填写起止 `poses`。近景的 `landmark` 填 `street_models` 中对应的地标名，同模型或镜头名已含地标名时可省略。外接 `city_glb` 时填写该建筑名。优先用 `height_check` 校高，查不到尺寸时用 `scale_note` 说明依据和示意范围。实时 HTML 直接渲染模型。只有启用视频预渲染时，才要求 Cycles 建筑近景至少 1920 像素宽。低分辨率试镜可用 `--cycles-proof`。

1. 用同一份地标几何制作街区版与近景版，保留朝向与落地基点。近景 GLB 按米建模，Y 轴向上，地面在 Y=0。对有可靠尺寸的建筑，在 `street_models` 条目和独立镜头内分别填 `"height_check": {"node": "MainHall", "height_m": 18.2, "tolerance_m": 0.15}`。示例数字随建筑替换。[校高](../../scripts/city_scale.py)读取当前场景、父子变换与实际引用的顶点。选择唯一的静态主体节点。省略节点名会量整个场景，含树木或天空的模型应指定节点。街区还会乘上 `scale` 和 `metresPerUnit`。用 `--check-only` 查看 `roam.height_checks`，再对照资料核查檐高、楼层、面宽和比例。
2. 街区的 `map: local` 镜头用两组 `poses`，下一镜为独立 GLB 且已给起止机位。要对接同一立面，在前一镜填 `"join_next": {"label": "正殿", "origin": [0, 0, 0]}`。`label` 对应唯一的街区地标，`origin` 是该地标基点在下一镜中的位置。编译器按街区偏航角、倍率与地面高程反推前一镜末帧，保留起点及中途机位。用 `roam.site_joins` 对照交接位置。对接 Cycles 近景时，保留街区跟随机位约 0.36 秒，逐渐过渡到同机位的近景光照。额外旋转应先统一到两份模型上。
3. [街道材质](../../assets/city-story/street-surfaces.mjs)将屋面、砖缝、玻璃、透光窗、车道和树叶纹理内嵌到市区 GLB。用 `city-plan --streets` 新建的地形数据默认启用 `streetscape: true`，补绘示意性人行道、墙脚铺地和停放车辆。墙脚铺地选择街区近处的规整外墙，避开水岸和已划出留空范围的地标。[墙面遮蔽](../../assets/city-story/street-occlusion.mjs)按近处建筑的高度、朝向和间距估计外墙可见的天空范围。写入第二组纹理坐标，单独控制环境光。Blender 物理渲染依靠实际几何遮挡计算。现场已有精确模型时可设为 `false`。用地标条目的 `clearance_m` 留出入口周边半径，单位为米。[生成器](../../assets/city-story/street-curb.mjs)避开已知建筑、树、路口和水面。从空中推到平视，沿着门槛、墙脚和屋脊观察。近处地面若被低分辨率底图糊成一片，按道路边线和邻房位置补齐石板、排水、院墙或树池，保留出入口。在取材说明标注补绘。自制地标的点光源、聚光灯节点或发光材质可用 glTF 的 `extras.nightOnly: true`，在街区的日景关闭发光，夜景恢复原值。
4. 独立 GLB 镜头用 `outdoor: true` 打开室外阴影。水平水面可加 `water_y` 表示模型中的水面高度，水面单独成网格，材质名含 `water`、`水面`、`河水` 或 `江水`。实时预览用[镜像相机](../../assets/city-story/water-pass.mjs)和裁切面计算倒影，Cycles 使用模型本身的材质与光照。逐帧检查遮挡、波纹与运动物体的影子。
5. 另做 Cycles 试镜或视频预渲染时，在独立 GLB 镜头上填写下面的配置。明确给出起止 `poses`，可用 `moves` 增加中途机位。该选项仅用于独立模型，全市、街区飞行和开头对弧另走各自的渲染流程。

```json
{
  "cycles": {
    "width": 1920,
    "samples": 8,
    "light_scale": 1,
    "exposure": 0.4,
    "soft_radius": 0.25
  }
}
```

先用本期真实帧号试渲。初排机位可减小画幅，锁定镜头后用成片原生分辨率复查。命令需要本地 Blender 或环境变量 `BLENDER_BIN`，试片输出目录须为新路径。

```sh
python scripts/production.py city-review "$plan/本期.json" --check-only
python scripts/production.py city-review "$plan/本期.json" --cycles-proof "$work/建筑样帧"
```

`frames.json` 记录各镜头的首帧、中点、转折和尾帧，按全片从 0 计数。先检查光向、檐下暗部、贴地、玻璃反光和运动连续性，再做正常有声前审。夜景同看试帧、全景和字幕版的门口行人及台阶。影片只在底部 28% 逐渐加深底色，夜景比白天更浅，互动全景不加底部遮罩。原始帧清楚而字幕版太暗时，先检查[画面叠层](../../assets/city-story/roam-stage.js)，避免提亮整栋建筑。`width` 为 16 的倍数，画幅 16:9，`samples` 为每像素采样数。低采样可先看机位，细纹闪动或暗部噪点应增加采样并复检。点光源和聚光灯的能量、柔光半径用 `light_scale`、`soft_radius` 校准，整幅明暗用 `exposure` 调整。

[渲染器](../../scripts/city_cycles.py)在 CPU 上用 Cycles 渲染。[逐帧缓存](../../assets/city-story/cycles.mjs)在本期计划旁的 `.cycles/<key>/` 内，保留镜头相机轨迹、内嵌资源的 `scene.blend`、JPEG 和逐帧校验值。工程第 1 帧对应镜头首帧。模型、轨迹、帧率、渲染脚本、Blender 程序时间、昼夜或参数变化会重算缓存键。中断后原命令重跑，校验通过的帧会复用。试渲不创建新前审版本。只有明确选择 `--bake-video` 的构建逐帧合成画面和文字层。默认单文件在浏览器中直接绘制 GLB。制作缓存不进技能分发包。

每镜按缺帧量与已渲 JPEG 大小[估算空间和耗时](../../assets/city-story/cycles-process.mjs)，没有样帧时按分辨率估算。缓存所在磁盘额外留 512 MiB，合成和交换空间另算。首帧、运行中约每半分钟和批次结束会报告进度。重跑检查帧尺寸、哈希以及工程校验值，旧工程缺少校验值或损坏时会保留副本再重建。前审封存前用 `运镜.json` 逐镜检查模型、片段、帧数和实际渲染方式，结果见 `城市前审核对.json` 的 `roam.rendered`。

### 片尾运镜

每条 `ending.credits` 用全角空格分隔类别和出处。`ending.credit_cues` 按相同顺序引用有相机运动的正文镜头。选与署名相关的机位。单文件播放器复用三维模型，按署名时段重走相机轨迹，隐藏原注释。检查第一帧、交接和结束处，字行不要挡住地标。旧预渲染版复用已拍帧并叠化。

保存旧式预渲染版时，编译器把本次临时目录内独有的成品移入同一磁盘上的前审资源池，避免合成结束时再占用一份模型和视频的空间。同内容的文件按校验值复用。已有硬链接的输入另存副本，保证继续编辑原文件不会改动旧版。手写预览和工程目录仍保留原文件。

### 同帧对照

实时版直接在两份独立 HTML 后加相同的 `#frame-帧号`，分别核对同一机位，再连播切点前后。帧率不同时按秒换算。换过口播的片子按同一句话定位。

已有两版预渲染片时，用[对照工具](../../scripts/city_compare.py)从同城、同帧率的有声前审中取出共同的三维镜头。两个输入都指向明确的 `vN` 目录，结果放在两个版本目录以外。

```sh
python scripts/production.py city-compare "$older" "$newer" --output "$work/建筑动态对照.html"
```

默认抽取新版建筑、室外景和交接点。也可加 `--frames 120 450` 指定全片帧号，按 0 起算。同一对镜头只取第一个指定位置，从重合范围的起点到终点循环。打开[对照页](../../assets/city-story/compare.html)后可按空格播放、用方向键逐帧看轮廓或灯光跳动。旁白不同的版本会提示时间线差异，先检查两边是否拍到同一对象。

选“进入三维场景”，可从对照页的当前帧进入对应版本。检查建筑时用鼠标拖动旋转，指向门窗或檐角滚轮放大。手机用单指转动，双指捏合或平移。模型细看时，[交互相机](../../assets/city-story/roam-view.js)会拾取指针下的表面，将该点保持在缩放中心。点“复位”回到原机位，再点“返回影片”核对时间。

工具核对两份时间线和所选视频的校验值。页面静音，使用相对路径直接读取原片。保留本机两版前审和共享资源的相对位置。交付前回到有声播放器，核对旁白、字幕及切镜。

### 与系列参考片逐景对照

跨城比较时，按飞弧、实物转场、进城全景、街巷、地标近景和校园等共同题材配对。两片各取自己的时间码，尽量匹配景别。先用相同显示尺寸看，再以原速连播落地前后几秒。检查屋檐有无穿插、物件比例、光影方向、远近层次和运动连续性。对照页单独保存在工作目录，影片里保留连续三维画面。

本地系列资料有 `镜头参照.json` 时，建项自动登记 `series_reference`。例如 `{"edition":"../参考/v2/三维漫游","shots":{"实物1":2,"地标近景":8,"学校":16}}`。路径相对该配置，数字为参考片 `shots` 从零起算的序号。可填实物1 至实物3、进城全景、沿街落地、地标近景、特色场景或取材表的题材键。预渲染版前审完成后，工具按镜头角色和题材时间段提出配对，在计划旁写 `系列对照/vN.html` 和同名 JSON。核实是否同景别，缺项或配对不准时改工作目录里的 JSON，另存对照页。

```sh
python scripts/production.py city-compare "$reference" "$newer" --pairs "$work/镜头配对.json" --output "$work/系列复看.html"
```

配对文件是数组，例如 `[{"label":"地标近景","reference":8,"current":12}]`。可使用封存的 `vN` 或 `vN/三维漫游`。两侧按镜头内进度联动，支持不同帧率及变速片段。只选有视频的三维镜头。地图飞弧、实时场景等回各自原版播放器看，逐项写下差距和改后的结果。自动配对不代表画质验收。

对照页的时间码可以直接链接到[播放器](../../assets/remotion/src/preview.jsx)的 `index.html#frame-整数帧号`，取该片从零起算的帧号。旧参考片没有逐帧入口时保留原版，注明时间码和播放入口。调整旁白后用新时间轴重取画面，抽查手机和桌面跳转后的声音、字幕与当前画面。只在复看后记录具体改进和仍有差距的地方。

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
| `共享资源/` | 仅旧版和指定预渲染版依赖。保留这些版本的 `media` 相对链接。单文件版的地图、旁白和模型在 HTML 内。 |
| `配套文件/` | 按实际产物建立「播放与试听」「字幕与文稿」「资料与核对」「技术文件」四类入口，均指向最新版。 |
| `分享包/` | 仅在用户当次明确要求 ZIP 分享包时使用。为指定版本单独运行 `production.py city-share 本期/前审/vN --output 本期/前审/分享包/城市名-vN-离线播放.zip` 按该版清单和哈希写入实际文件并展开共享链接；按[城市片修订与交接](../routes/city-story.md#城市片修订与交接)独立解压实播。 |

标准城市播放器运行 `city-review` 时自动分类。自编城市 HTML 使用 `python scripts/production.py publish-preview 已完成的预览目录 --city --output-dir 本期/前审`。给最新版补入口播稿或来源说明后，运行 `python scripts/production.py organize-city-preview 本期/前审` 刷新分类入口，沿用原版本号。已有编号版本若各自保存一份媒体，可运行 `python scripts/production.py share-preview-media 本期/前审`，工具逐文件核对大小和哈希后再换成共享链接。

分享时，后补的口播稿、来源说明等文件须实际位于所选 `vN` 内，指向其他版本的链接会被拒绝。仅 `media/` 下列入本版清单且哈希匹配的素材可通过共享目录或版本视图引用本期的 `共享资源/`。

下列命令仅适用于明确需要视频且已使用 `--bake-video` 生成的编号版。实时单文件请用 [city-export](city-live.md#从单文件导出成片)。以下命令以第二版为例。

```sh
python scripts/production.py city-render 本期/前审/v2 --output-dir 本期/正式交付
python scripts/production.py city-verify 本期/前审/v2 本期/正式交付/v2/城市正片-v2.mp4
```

[三维成片分段](../../assets/city-story/render-parts.mjs)每 720 帧保存一段，输出根目录的 `.city-render-vN` 只存本次渲染缓存。中断后用相同版本和输出目录重跑。工具核对封存清单、运行环境、参数、帧区间、哈希和实际解码帧数，复用合格段。开工和完成每段时检查剩余空间。成功交付后清理该次缓存。

声音检查将母带和成片音轨解码后，每四分之一秒核对一次相似度和响度。首句对照首个有效区间的起点，末句对照最后一个有效区间的终点。末尾不足一个区间时只算双方都解码到的部分，片尾留白不计作有效人声。

进入[正式交付](delivery-check.md)时，`promote-delivery` 读取该版 `三维漫游/delivery.json`，自动关联已核对的 MP4。海报、文案和交付说明随本期补齐。

调整换气后复用同帧率、从头播放的无声三维片段时，镜头的 `sourceFrames` 填原视频实际帧数，`last - first` 表示新时间轴上的帧数。播放器和成片按两者之比播放画面，旁白保持原速。`city-render` 和 `city-verify` 先核对源视频解码帧数，再按新时间轴逐帧比对。镜头内第 `j` 帧从零起算，对应源帧 `floor(j × sourceFrames / (last - first))`。按新节奏重新渲染的镜头省略 `sourceFrames`，逐帧一一对应。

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

自动连线时，站点接入最近的可通行路段，包括长路段中部。离路段超过 60 个模型坐标单位或两站路网不连通时，不生成道路路线。使用 `streetFlight` 前请核对站点和路网，必要时提供实测 `road_legs`。
