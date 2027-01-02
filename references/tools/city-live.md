# 城市漫游的单文件 HTML

从[城市人文片](../routes/city-story.md)准备口播、地图和模型。`routeCamera: roam` 的新三维片默认交一份 HTML。点播放看完整行程，点城市全景可以转动视角、选区县、看地标，再回到刚才的进度。

前审沿用标准 HTML 播放器的样式和时间线组件。画面下方常驻进度、音量、全屏和地点按钮，字幕导航默认展开。点任意一句可跳到该句的首个可见帧。切换三维渲染方式时保留这些控件和逐句定位。

### 区域切换

单文件前审在地点按钮下列出全市和各区县。选区时暂停，在原画幅内显示地形，点其他区县可以连续切换。点「返回影片」恢复原进度和播放状态。有讲解落点的区县可点「听这段」直接播放。地区名称和顺序跟随本期边界文件，入口无需静帧区县图。

在计划的 `map: region` 镜头中可用 `district` 指定本期区县边界的 `id`，用 `label` 写画面标题。构建时按实际地形数据查找区域，缺少对应边界会报错。实时设置的 `districtStories` 按相同编号关联资料和 `frame`，可以用 `endFrame` 标明讲解结束帧（不含），播放期间自动高亮该区县。修改旁白时根据新字幕时间重算帧号。

## 制作和交付

完整片生成后，`城市前审核对.json` 的 `quality` 会列出站点首尾句、近景、区县入口及待复看的项目。检查文件完整性后，再按[本版沿途核对](city-quality.md#按本版沿途核对)完成 `city-quality --handoff`。前审版可以继续打开排查问题。试镜和节选按其实际范围检查。

在技能根目录执行。计划沿用[口播、模型与路线](city-production.md)的写法，包含三维地形开场、三维街区和独立模型。无需为此另跑试逛、Cycles、整片渲染或视频核对。

```sh
python scripts/production.py city-review 本期/本期.json --check-only
python scripts/production.py city-review 本期/本期.json --output-dir 本期/前审
python scripts/production.py check-delivery 本期/前审/v1/delivery.json
```

编号取本次命令返回的版本。顶层 `前审/index.html` 负责选最新版。`配套文件/播放与试听` 中的城市全景和全市地图也会跳到最新版。**单独复制 `前审/vN/index.html`，可直接改为城市名。** 它内含声音、字幕、地图、三维模型、材质和播放器。旁边的文稿、字幕、来源、核对记录可单独阅读。只有带外部引用的旧版本仍需要 `共享资源`，不能据新版本的依赖情况删除旧文件。

使用支持 WebGL 2、gzip 解压和本地音频的现代浏览器打开。播放不需要网络，资料链接在读者点击时另行访问。用显卡和内存有限的设备测试大模型，记录实测设备和文件大小。浏览器模拟竖屏只能核对布局和手势。

## 从离线版取回模型

需要复用自有或已授权作品的几何时，选编号版的单文件 HTML。用[模型提取工具](../../scripts/city_extract.py)读取内嵌资源，命令不执行页面脚本，也不依赖原工程。输出目录须为新目录。

```sh
python scripts/production.py city-extract-models 本期/前审/v2/index.html --output-dir 本期/取回模型
```

- `模型索引.json` 的 `files` 给出各 GLB 的大小与 SHA-256。`scene` 指街区，若有车船运动，同时写出对应的 `traffic.json`。换街区后按新场景的坐标[重建车船路径](city-traffic.md)。
- `models` 按特写模型列出首次出镜的机位与署名，`views` 保留各次出镜的帧号和机位。把选中的条目复制到[编排稿](city-start.md)时，修改相对路径，重新核对来源、授权、尺寸及机位。初始授权状态为 `unverified`。
- 取回的是播放版网格和内嵌材质。经过压缩的模型可能与建模原件有精度差异。原始参数、分层文件和生成代码无法由此还原。跨城制作优先按本城资料[生成构件](city-production.md#按尺寸生成地标)。

## 从单文件导出成片

只在用户要视频时执行。确定交付的编号版，先核对同目录的 `delivery.json`。使用当前技能的[实时播放器](../../assets/city-story/live-player.js)读取该版内嵌的模型、时间轴和声音。[导出器](../../scripts/city_export.py)逐帧绘制到 1920 × 1080，叠加标题、双语字幕和片尾，封装 H.264、AAC 和章节。播放控件留在原 HTML 里。导出不会改写前审，也不用生成每个镜头的 MP4。

需要已有的 Node 运行环境、ego-browser、WebGL 2、WebCodecs 的 H.264 编码和 FFmpeg。先在工作目录试一段包含运镜、字幕和切镜的短片。例中区间单位为秒，含起点、不含终点，按源帧率取帧。

```sh
python scripts/production.py city-export 本期/前审/v2/index.html --start 9 --end 21 --output 本期/短样.mp4
python scripts/production.py city-flicker 本期/短样.mp4 --timeline 本期/短样.timeline.json --output 本期/短样检查.json
```

同帧对照构图、字形、光照和细节，再正常播放听换气和切点。导出使用当前渲染代码，历史版本的字体和材质可能有差异。短样确认后去掉时间区间，用新路径出整片。视频和同名时间轴都禁止覆盖。时间轴保存原 HTML 和 MP4 校验值，短样的剪辑点从零重新计数。

```sh
python scripts/production.py city-export 本期/前审/v2/index.html --output 本期/正式交付/v2/正片.mp4
python scripts/production.py city-flicker 本期/正式交付/v2/正片.mp4 --timeline 本期/正式交付/v2/正片.timeline.json
```

[闪动检查](../../scripts/city_flicker.py)针对恒定帧率视频，连续比较相邻三帧，标出突然变化又恢复的局部亮暗块。可用 `--start` 和 `--end` 缩小范围。提供时间轴会跳过跨切点的比较，也可重复用 `--cut` 指定新镜头首帧。帧号从零开始，方框坐标对应报告中的检测图尺寸。回到原片看候选帧和前后画面，短样帧号加上时间轴的 `first` 对应原片帧号。没有候选仍需检查色闪、连续抖动、切镜和音画同步。

书刊、匾额或招牌闪动时，先查是否有重合面。按[印刷板](city-production.md#按尺寸生成地标)做单层正面，近景相机收紧深度范围。修复后按同一帧号和原镜头速度复看。只做 HTML 时直接在原片上用 `#frame-帧号` 前后查验。

旧项目依赖外部视频、静帧区县图或 Cycles 逐帧画面时，保留原依赖并用 [预渲染成片流程](city-production.md#连续修订与成片)。

## 本期设置

基础三维计划可直接用。在计划顶层增补 `realtime` 对象或指向设置 JSON 文件。设置里的相对路径均从**本期计划文件所在目录**起算，地形元数据内的网格和图像路径从它自己的目录起算。未配置的可选字段直接省略。下例假设已导出与路线配准的街区模型。

```json
{
  "realtime": {
    "scene": "街区.glb",
    "compact": true,
    "guide": "导览内容.html",
    "script": "口播稿.txt",
    "references": "资料来源.md"
  }
}
```

- **场景和比例。** `scene` 优先于原路线中的 `city_glb`。两者都没有时，制作工具用原街区生成器导出 GLB。坐标采用路线的本地单位，Y 向上。街区和近景要核对比例、方位和基点。近远景可在 GLB 节点 extras 写 `minCameraDistance` 或 `maxCameraDistance`，给同一实体设置互补区间。地标的尺度依据、测绘范围和补绘范围留在本期。
- **镜头。** `vistas` 每项含 `label`、`pose`，可加 `dusk` 和 `focus`。机位依次是观察中心 XYZ、方位角、俯角、距离。角度为弧度，距离为正。`arrivals` 对应各站互动落点，`landings` 对应片中自动寻路镜头的落点，可用 `null` 保留原机位。`onsite` 以实物镜头序号为键，值为与该实物近景首帧配准的街区镜头序号。先核对实体和角度，再用这个配准关系把近景放回街区。
- **站点与索引。** `shortNames` 是沿途站名，`details` 是各站可点开的实物镜头序号，缺项填 `null`。`viewpoints` 把镜头序号映射到菜单名称。`chapters` 的每项为 `[起始秒, 标题]`，按时间递增。所有站点、镜头和帧号从 0 开始。
- **三种尺度。** 默认的全国图和区县图共用高程数据、投影位置和配色规则。全国地图的 `atlas.base` 覆盖东经 72 至 136 度、北纬 3 至 55 度。`atlas.focus` 提供局部细节，`atlas.bounds` 为西南东北经纬度，按经纬度等距铺图。市域和远郊分别用 `terrain`、`suburb` 指向地形 JSON。高程网格和底色按 Web Mercator 对齐，西北为原点，向东向南递增。`grid` 为含边界的 uint16 小端米制高程，`gw`、`gh` 为列、行数。`texture` 为 JPEG 或 PNG，`bounds` 使用经纬度。`world_x`、`world_z` 为西北角，`world_width`、`world_height` 为投影宽高，`world_y_scale` 将米换为场景单位。用 `datum` 校正远郊高程基准。
- **区县。** 精细市域地形搭配 `outline` 的市界环数组及 `districts` 的区县数组。每区需 `id`、`name`、标名点 `point` 和边界环数组 `paths`，点均为经纬度对。`districtStories` 按区县 ID 关联 `title`、`body`、`source` 和 HTTPS `url`，可加 `frame` 跳入片中对应内容。避免把籍贯、出生地、任职地和地方传说混为一谈。
- **主城光影。** `sky.day`、`sky.night` 指向全景天空贴图。`waterLevel` 为江面高度，局部湖面用 `waters` 的 `x,z,radius,level` 标出。`shadow` 与街区范围严格对齐。RGB 依次为环境透过率、日光透过率、按 `20 × B − 1` 还原的遮挡高度。`glow` 为同范围地面灯光强度。`lights` 为交错的 5 个 float32，依次是 XYZ、强度、色温混合值。`nightMaterials` 按材质名指定线性 RGB 和发光强度。修改建筑、地面或植被后重新核对阴影。
- **车船。** 从道路和航道中心线[生成往返轨迹](city-traffic.md)，用 `_FLOW` 绑定运动顶点。`traffic` 指向包含 `maxId`、`actors` 和 `paths` 的 JSON。运动顶点使用 GLB 标量属性 `_FLOW`，0 代表静止，其余编号从 1 连续排列。每个物体需 `id,path,origin,yaw,offset`，其中 `path` 是路径序号，`origin` 为原中心 XYZ，`offset` 为秒。船只可加 `body: "ship"` 和场景单位的 `length` 生成尾波。路径含 `duration` 和 `knots`，每个节点按秒、XYZ、连续偏航角、两个方向的地面坡度排列，时间从 0 递增至周期终点。核对闭环、桥洞净空和车轮接地。
- **导览。** `guide` 读取静态 HTML 片段，可内嵌样式、SVG 图标和 JPEG、PNG、WebP 数据。支持页内锚点和 HTTPS 资料链接。脚本、外置图片、外置样式和媒体标签会在制作时被拒绝。`credit` 用于解释取材与精度，`references` 和 `script` 提供配套原文。要让读者在单文件里查资料，须把出处和链接写入导览。

## 实播核对

1. 在空目录只放这一份 HTML，直接打开。核验首帧、原声、字幕、跳播、回拖、浏览器控制台与结尾。播放时不应请求本地同级文件或远程素材。`城市前审核对.json` 记录规模，`delivery.json` 记录文件校验值，两者都不能代替观看。
2. 分别打开 `#overview`、`#city`、`#district-0`、`#route-0` 和有效的 `#model-镜头序号`。选择区县、切日夜、转动、捏合缩放、复位、返回影片。有导览时检查 `#guide`、人物跳转和出处。手机竖屏地名应能点中，两指只旋转时倍率应保持。
3. 用 `#frame-帧号` 对齐修改前后的同一秒。重点看进城第一眼、近景接地、地标方向和街区密度，沿水岸转动验证倒影。原始资料缺失的细节明示估算或复原。只在本期保留原素材和对比图。
4. 检查开头和末尾的音画切点。在播放中切换全景，再回影片，应从离开处继续。导览跳到给定时刻由点击触发，直接打开深链接时保留暂停，方便核对。
5. 关闭页面再打开，立刻点播放，检查进主城时的画面。播放器在开场地图下预先绘制一次街区，首次点播放可能短暂等待。准备期间取消、跳到别的章节或切去全景，原播放请求应当失效。不要只测显卡已载入全部贴图的第二遍。
6. 全天空贴图用等距柱状投影，检查左右边缘的颜色衔接。白天和傍晚分别绕一圈，留意天空是否有跟随镜头移动的细竖线。水平方向循环采样，垂直方向保留上下边缘。接缝处按最短角度差计算纹理采样范围。

[制作入口](../../scripts/city_live.py)调用[资源分块与去重](../../scripts/city_live_assets.py)及可选的[模型压缩](../../scripts/city_live_glb.py)。[实时播放器](../../assets/city-story/live-player.js)按音频时钟驱动[地图](../../assets/city-story/live-terrain.mjs)、[日夜光照](../../assets/city-story/live-light.mjs)、[交通](../../assets/city-story/live-flow.mjs)和[互动导览](../../assets/city-story/live-guide.mjs)。
