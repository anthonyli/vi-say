# 宣传片动效

从[可运行样例](../../assets/production/promo/demo.json)挑选需要的镜头，复制到本期项目，换图、文字、数字和时间。19 秒样例的前 8 秒是像素风与 3D 掌机，第 8 秒起是图标、机械按键与滚动图卡。样例图仅演示动作。发布用的素材、数据和文案取自本期。

## 生成无声 HTML

在 Skill 根目录运行。第一条只检查参数和本地图片路径，第二条使用现有 Remotion 环境构建预览。检查图片解码、文字、遮挡和动作需要打开播放器。

```sh
node assets/remotion/promo.mjs assets/production/promo/demo.json --validate-only
node assets/remotion/promo.mjs assets/production/promo/demo.json work/demo/review
```

使用命令返回的实际版本目录。样例可直接打开 `index.html`。大图放在 `media/` 中，保留整个预览目录及共享资源，用本地服务器检查贴图和跳播。

```sh
node assets/remotion/preview-server.mjs work/demo/review/v1 8765
```

需要导出视频时，沿用同一版预览和[宣传片组件](../../assets/remotion/src/promo.jsx)。可追加 `--frames 65-94` 只检查掌机换屏。

```sh
node assets/remotion/render-preview.mjs work/demo/review/v1 outputs/demo/动效.mp4 --composition-entry assets/remotion/src/promo.jsx --mute
```

## 编排图层

- 顶层填写正偶数 `width`、`height`，正数 `fps` 和总秒数 `duration`，可选 `title`。示例用 1280×720、30 fps，竖版可先换成 720×1280 再检查构图。
- `images` 将图片名映射到相对 JSON 文件的本地路径，支持 PNG、JPEG、WebP 和自包含 SVG。各层引用图片名。使用掌机时需要 WebGL 2。
- `layers` 从底到顶绘制。每层填 `type`、全片起点 `start` 和持续秒数 `duration`，包含起点，不含终点。转场放在需要覆盖的镜头上方。用 `production.py catalog --json` 的 `promo` 项查找可用类型，和漫画场景的 `effects` 分开填写。
- 局部秒数等于 `(全片秒数 - start) × speed`。`speed` 默认 1。加快动作时，图层的起止时间保持不变。`at` 以局部秒数填写，范围为 0 到 `duration × speed` 之前。例子中两层都从第 0 秒开始，金币和指针在 1.15 秒同时触发。
- `x`、`y` 从左上角起按画宽、画高的比例填写，范围 0 到 1。`radius` 和字号 `size` 按画幅短边的比例填写。颜色用 `#RRGGBB`。

| 图层 | 可调参数与镜头用法 |
|---|---|
| `backdrop` | 用 `color` 铺底，可加 `toColor` 渐变。`image` 居中铺满，`zoom` 是整层结束时的放大倍数，随整层进度变化。 |
| `pop-text` | 单行 `text` 逐字弹入，可调 `y`、`size`、`color` 和描边 `outline`。 |
| `coin`、`pixel-cursor` | 金币旋转、点击扩散。两层共用 `x`、`y`、`at` 对准点击点。金币可调 `radius`，指针可调 `fromX`、`fromY`、`scale`。 |
| `handheld` | 3D 掌机带星空、转动和扫光。`screen`、`alternate` 指定前后两张屏幕图，`shell`、`accent` 调整机身配色。默认速度留 3.5 秒，屏内按 16:9 居中裁切，竖版推进时重点检查两侧。 |
| `sparkles`、`fireworks` | 星点可调 `count` 和 `color`。烟花可配 1 至 32 项 `bursts`，分别填 `at`、`x`、`y`、`radius`、`color`。爆开前留约半秒升空，之后留约 1.3 秒消散。 |
| `orbit` | `icons` 提供环绕图标名数组，省略时使用几何图标。`title` 支持两行，另可放 `subtitle` 和 `badge`。 |
| `selector` | 三个 `labels` 对应左、中、右键。`title`、`count`、`unit` 设置初始信息。`actions` 按时间递增，如 `[{"at":0.8,"key":0,"count":6}]`。`key` 为 0、1 或 2，依次驱动指针、按下回弹、旋钮和读数。 |
| `ticker` | `images` 为滚动图卡名数组，上下反向滚动。`values` 按时间递增，如 `[{"at":0,"count":12,"unit":"条路线"}]`，数字随切换弹入。 |

## 让切点对齐

下列时间均按默认速度。先只看切点前后半秒，再连播首尾。

- `pixel-reveal` 用 `image` 分行揭开下一张图，约 0.6 秒。下一镜沿用同一张图，检查揭开后是否跳位。
- `pixel-swipe` 在 `at` 附近划过错位色条，适合强调节拍，仍能看到下层画面。`glitch` 在 `at` 附近切片错移已经画好的图层。
- `slash` 斜切、`iris` 圆形开合，可指定 `color` 和 `icon`。分别从切点前 0.3 秒和 0.2 秒开始，持续约 0.6 秒和 0.5 秒。

在已有自编合成中可以直接复用[图层绘制与校验](../../assets/remotion/effects/promo-motion.mjs)。传入已解码的图片和 Three.js，按当前帧除以帧率调用 `draw(seconds)`，卸载时调用 `dispose()`。需要有声成片时将画面接入本期的音轨与字幕流程。
