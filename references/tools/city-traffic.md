# 让街区里的车船沿路往返

街区 GLB 已有车船模型时，用[轨迹工具](../../scripts/city_traffic.py)从道路或航道中心线生成双向路径。工具会给拐点加圆弧，让车船在两端减速掉头，按距离计算时间。播放、回拖和跳转都用[实时播放器](city-live.md)的同一时钟。

## 准备道路和模型

从项目中的道路实测点或街区网格取点。用街区坐标，Y 向上，先把模型变换烘焙到顶点。道路取路面高度，船只取水线高度。中心线的两个端点要选在有掉头空间、远离主镜头的位置。

把下面的示例替换为本期尺寸，存成 `本期/routes.json`。

```json
{
  "paths": [
    {"points": [[0,0,0], [60,1,0], [60,1,-50]], "lane": 2, "speed": 6},
    {"points": [[-100,1,30], [100,1,30]], "lane": 20, "speed": 3}
  ],
  "actors": [
    {"id": 1, "path": 0, "origin": [0,0,2], "yaw": 1.57079633},
    {"id": 2, "path": 1, "origin": [-100,1,50], "yaw": 0, "body": "ship", "length": 12}
  ]
}
```

- `points` 只给单程中心线，至少两个点。顺着点序靠右行，另一侧返回。航道全程等高。
- `lane` 是中心线到单侧行驶线的距离，也是端部掉头半径。长度都用场景单位，`speed` 是每秒行进的场景单位数。
- `id` 对应 GLB 顶点属性 `_FLOW`，从 1 连续编号。`path` 是从 0 开始的路径序号。可用 `offset` 指定起步时刻，单位秒。省略时按同路模型的排列顺序均分一圈时间。
- `origin` 是模型原本的轮底中心或水线中心。`yaw` 是模型原本绕 +Y 的偏航弧度。汽车和公交车以 +Z 为车头，船以 +X 为船头。`body` 默认 `car`，也可填 `bus` 或 `ship`。船需给出 `length` 供尾波使用，车船分用不同路径。

## 绑定运动顶点

用[建模工具](../../scripts/city_geometry.py)的 `glb_bytes(..., flow_ranges=...)` 按部件绑定，在生成索引前记录每个物体的 `(编号, 起点, 终点)`。范围按 `Mesh.positions` 的顶点计数，包含起点、不含终点。以下例子从技能根目录运行，用两个方块核对上面两条路径的比例和朝向。正式场景换成本期车身和船体网格。

```sh
PYTHONPATH=scripts python - <<'PY'
from pathlib import Path
from city_geometry import Mesh, glb_bytes

mesh = Mesh().box((0, .75, 2), (4, 1.5, 1.8))
split = len(mesh.positions)
mesh.box((-100, 1.5, 50), (12, 1, 3))
ranges = {"船车": [(1, 0, split), (2, split, len(mesh.positions))]}
data = glb_bytes("轨迹样例", {"船车": (mesh, "#ad7353")}, flow_ranges=ranges)
Path("本期/轨迹样例.glb").write_bytes(data)
PY
```

同一物体的车窗、轮胎和车身沿用同一编号。工具会检查重叠范围和跨物体的三角形，分开合并不同物体的顶点，写入 float32 的 `_FLOW` 标量属性。同批次的静止顶点自动填 0。未绑定的部件保持原样。

## 生成与核对

```sh
python scripts/city_traffic.py 本期/routes.json --output 本期/traffic.json
```

把 `realtime.scene` 指向带 `_FLOW` 的街区 GLB，`realtime.traffic` 填相对本期计划的 `traffic.json`，再生成[单文件 HTML](city-live.md#制作和交付)。Python 建模脚本也可以直接调用 `build_traffic(recipe)` 得到同样的数据。

近看坡道、弯心和掉头点，跨过循环终点反复跳播。坡度从中心线高程推算，未检测模型碰撞和路面横坡。实景中仍要核对轮胎接地、对向车距、桥洞净空、船尾波朝向和静止车辆占道。发现穿插时调整取点、车距或车船数量。
