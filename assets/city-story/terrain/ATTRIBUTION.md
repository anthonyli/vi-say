# 全国三维开场的地形素材

`national-terrain-data.js` 是生成文件，以 base64 内嵌两份数据，供预览和成片共用：

- `demBase64`：东经 72°–136°、北纬 3°–55° 的高程网格，641×521，每格 0.1°，小端 16 位整数，单位米（负值已置 0）。
- `terrainImage`：同一范围的着色地形图（WebP，2560×2080，已按国界做透明遮罩，并画有省界线）。

两者由 Mapzen Terrain Tiles（AWS Open Data，Terrarium 格式，第 5 级）生成，国界和省界来自 DataV.GeoAtlas。
使用时须在成片的来源说明中署名。Mapzen 地形数据所含的各国数据提供方署名见 https://github.com/tilezen/joerd/blob/master/docs/attribution.md 。

素材与具体城市无关，所有城市片共用。

数据最初由石河子期的 `work/shihezi-20261127/低空地图/地形.py` 生成（高程缩成 641×521，贴图转 WebP），当前仓库只保留生成后的模块。
