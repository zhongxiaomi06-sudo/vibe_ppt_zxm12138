# 从离线站点提取建模参考

命令仅接受可信的本地站点。原页面和依赖保持不变，所有输出都是对初始场景的派生快照。无需启动服务，不访问实验提交记录，不调用模型。

```sh
node scripts/extract_scene.cjs SITE_FOLDER FRESH_OUTPUT_FOLDER
node --test tests/js/extract_scene.cjs
```

依赖为 Three.js r160、Playwright 及其已安装的 Chromium。优先使用 `experiments/latin-ui/node_modules`，也支持 `out/v7/vendor/node_modules`。输出父目录须存在，目标目录须在输入树外且尚未创建。若有场景无法转换或复读，命令会非零退出，已写出的 JSON、贴图和错误报告保留供排查，重试使用新的目录。

## 输出

- `report.json` 记录输入 SHA-256、1440×900 CSS 像素视口、页面错误与被拦截请求计数、每个场景的统计及转换限制。浏览器内容安全策略提前阻止的请求不一定触发路由计数。
- `scene.json` 可用 Three.js r160 的 `ObjectLoader.parseAsync()` 加载。JSON 保留隐藏节点，共享几何以实际属性缓冲保存，避免参数化构造器覆盖作者对顶点的修改。
- `scene.glb` 为标准交换格式，适合在建模工具中继续加工。导出后将磁盘上的实际字节交给 `GLTFLoader.parseAsync()`，能成功读取并找到网格、线或点时记录 `glb.readable`。这项测试不等同于在目标建模软件中逐项验证。
- `scene-textures/001.png` 等文件来自网格、线、点和精灵材质直接引用的 HTML Canvas。按 Canvas 实例去重，报告中的 `maps` 关联 JSON 里的纹理 UUID，`slots` 标明材质槽。保留源图像素方向，UV 变换和重复次数仍在场景数据中。若无此类贴图，工具不会创建图片或补画纹理。
- 同一页面若有多个仍存活的非空场景，按可见网格数、总网格数降序处理，其余文件以 `scene-2`、`scene-3` 等命名。并列时顺序可能变化。主场景按此规则推定，可能包含辅助场景，需结合统计判断。

## 统计口径

| 字段 | 解释 |
| --- | --- |
| `stats.meshes` | 原场景 Mesh 节点总数，含隐藏对象和投影承接网格。一个家具可能有多个网格 |
| `stats.visibleMeshes` | 网格及祖先节点处于 visible 状态，至少一个材质处于 visible 状态。未推断摄像机视野、透明度和遮挡 |
| `stats.instances` | 按 InstancedMesh.count 展开后的总实例量，常规网格计为一件，含隐藏节点 |
| `stats.geometries`、`stats.materials` | 按引用去重的几何体和材质数量 |
| `stats.textures`、`stats.canvases` | 材质直接引用的独立纹理对象与 HTML Canvas 图像数量。不同纹理可能共享同一张图 |
| `glb.meshes`、`glb.materials`、`glb.images` | GLB 复读后的网格节点数、材质定义数和图像定义数。多材质几何可能在加载时拆分 |
| `glb.limitations`、`warnings` | 转换时遇到的特殊材质、隐藏或仅接收阴影的表面、精灵及部分导出器告警 |

## 只读边界

工具使用独立的离线 Chromium 上下文和精确路径白名单，仅模拟返回站点的 `index.html`、`three.min.js` 与可选 `miyu.js`。三者必须是普通文件。禁用服务工作线程、下载和 WebSocket 网络连接。页面加载后等待字体就绪及两个动画帧，通过 CDP `Runtime.queryObjects` 查询全局 `THREE.Scene` 的活实例。工具不改写页面、不触发按钮、不重新布置模型。另一个隔离上下文仅加载本地同版本 Three.js 模块、官方导出器、加载器及其依赖。

这套约束限于本地可信页面。离线执行仍会消耗 CPU、GPU 和内存。不要用于任意不可信脚本。动态时钟、随机种子和延迟加载可能使快照不同于此前的截图。未被场景材质引用的贴图库、GLSL 自定义 uniform、OffscreenCanvas 和受跨域限制的图像不属于 PNG 提取范围。

GLB 仅保留可导出的可见节点，排除纯阴影承接网格及全部材质不可见的节点。它不复现网页交互、CSS、相机控制器、任意着色器、环境和阴影效果。不同材质模型可能近似转换，混合可见性的多材质节点不按面再次筛选。需要原始外观时以站点渲染为准。
