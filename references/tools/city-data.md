# 从城市名准备地图和街区

在制作项目中运行。下文的 `$VI_SAY` 是包含 `SKILL.md` 的技能目录，`$CITY` 是用户给出的城市名。首次制作无需已有作品、个人足迹或参考模型。

```sh
python "$VI_SAY/scripts/production.py" city-start "$CITY" --output-dir work/本期
```

[建项工具](../../scripts/city_start.py)会准备全国地图、市界、区县、分区地形、街区模型所需的路网与高程，并从一条连通道路选两个试镜点。先读 `取材单.json`，核实地标、入口和路线，再按[城市人文片](../routes/city-story.md)取材编排。地点名单只提供线索。加 `--scout` 会调用系统朗读生成街区短样，适合核对机位和区县切换。

## 选对城市和街区

- 自动查找中国行政区划索引里的地级市、直辖市、港澳特别行政区和可匹配的区县。重名时按候选项补上省市全称或用 `--adcode` 传六位编码。英文地名核实后用 `--name-en`。没有下级边界时只显示本行政单元。
- 默认以行政中心附近为起点，半径 1600 米。行政地图与街区坐标可能相差数百米。老街偏离中心、建筑轮廓太少或没有连通道路时，选取真实街口的 WGS84 经纬度，按**先经度、后纬度**传 `--center`。半径可选 200 至 3500 米。道路在边缘裁切，跨边界或不完整的多边形会略过。查询超时先缩小范围。
- 查看 `取材单.json` 的 `counts` 和 `illustrative`，区分采集到的街区与补绘。缺失楼高、补建街坊、树木、铺地和灯光均为示意。加 `--no-infill` 可关闭建项时的沿街补绘，仍须注明其他估算项。

```sh
python "$VI_SAY/scripts/production.py" city-start "$CITY" --center "$LON" "$LAT" --radius 900 --output-dir work/街口
```

## 来源、缓存与复用

- [DataV.GeoAtlas](https://datav.aliyun.com/portal/school/atlas/area_selector) 提供[地名和界线](../../scripts/city_atlas.py)。来源页标明数据更新于 2021 年 5 月，仅供学习交流。正式发布前核实区划时效和授权，必要时改用获准资料。
- [街区采集](../../scripts/city_streets.py)通过 Overpass 查询道路、建筑、植被、水面及候选地点。保留 © OpenStreetMap contributors 和 [ODbL 许可说明](https://www.openstreetmap.org/copyright)。[地形高程](../../scripts/city_atlas_dem.py)来自 [Mapzen Terrain Tiles](https://registry.opendata.aws/terrain-tiles/)，保留[数据提供方署名](https://github.com/tilezen/joerd/blob/master/docs/attribution.md)。详情见本期 `地图来源.json` 和 `街区资料/街区来源.json`。
- 首次采集需联网。默认缓存在制作项目的 `.cache/city-public/`，可用 `--cache` 另选本期输出目录之外的位置。相同查询复用校验过的文件。用相同城市、中心、半径和缓存，加 `--offline` 在**新目录**重建，缺项或校验失败时会提示。联网补齐后重试。该选项只控制地理数据采集，预览工具和语音环境须另外备好。

## 公开源不可用或已有本地资料

```sh
python "$VI_SAY/scripts/production.py" city-plan "$CITY" --output-dir work/本地版 \
  --streets 街区.geojson --dem 街区高程.json --attribution "$CREDIT"
```

用 `$CREDIT` 写明来源和署名。街区 GeoJSON 至少包含带 `highway` 的道路和带 `building` 的闭合建筑轮廓。高程 JSON 用 `bounds=[西,南,东,北]` 覆盖整个街区，`gw` 列、`gh` 行，`dem` 按 Web Mercator 从西北角开始逐行向东、向南排列，单位米。省略 `--dem` 只得到平面示意。

本地导入只建立工程和街区。按[地图配置](city-production.md#地图配置)补本城编码、坐标、省份、全国与区县 GeoJSON，并在 `路线模型.json` 里核对实际站点。要登记下一期飞行起点，还需准备同编码的 `市界.geojson`。境外城市需根据当地数据另做相应的开场地图和区划适配。
