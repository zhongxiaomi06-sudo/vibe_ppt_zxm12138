# 秘语设计引擎 · 3D 取景与核验

`space.js` 在已有 HTML 页面中运行。页面需提前载入本地 Three.js r160 的普通脚本，导出全局 `THREE`。运行时不会请求模型、访问外部素材、加载服饰道具或为页面选择主题。所有网格、配色、贴图和相机朝向可以由作者控制。

## 最小接入

```html
<div id="view" style="height:50vh"></div>
<script src="three.min.js"></script>
<script src="space.js"></script>
<script>
  const s = Miyu.space({mount: "#view"})
  const model = s.group()
  const tx = s.texture(128, 128, (context, w, h) => {
    context.fillStyle = "#888"
    context.fillRect(0, 0, w, h)
  })
  s.box(2, 1, 1, s.mat({map:tx}), 0, 0, 0, model)
  s.fit(model)
  console.log(s.report())
</script>
```

- `mount` 支持 CSS 选择器、现有画布或容器元素。默认全屏挂载到 `document.body`。自定义容器需要设置可测量的宽高，预置画布需用 CSS 约束宽高。画布外部的菜单、侧栏应预留独立空间。
- 默认 `eye: [1, .7, 1]` 和 `fov: 42`。Y 轴向上，eye 指从焦点看向相机的非零方向。实际距离由 `fit()` 计算。默认启用中性半球光、平行光、阴影。可设 `lights: false` 或 `shadows: false`。
- `group(x,y,z,parent)`、`box(w,h,d,m,x,y,z,parent)`、`cyl(rTop,rBottom,h,m,x,y,z,parent)` 和 `ball(r,m,x,y,z,parent)` 返回已加入场景的原生对象。尺寸需为有限正数，圆柱可有一个端面半径为零。位置参数默认 0，父级默认 `s.scene`。
- 材质 `m` 支持颜色、已有 Three.js 材质、贴图或 `s.mat({...})` 生成的标准材质。相同基本颜色和相同尺寸几何体会共享资源。修改单个对象的共享材质或几何体前应先克隆。
- `s.texture(w,h,paint)` 同步绘制 Canvas，返回 sRGB CanvasTexture。也可传入已有的 `s.texture(canvas)`。新建画布单边不超 GPU 限制，总面积不超 16 Mi 像素。按浏览器同源要求，`s.png(tx)` 从可读 Canvas 贴图返回 PNG 数据 URL，调用方自行决定如何保存。
- `s.contact(0.2)` 可选添加投影承接平面。位置随下一次 `fit()` 调整，承接面不参与取景。需启用阴影和能投射阴影的灯光。
- `fit(object = s.scene, margin = 1.12)` 重新计算范围并绘制。对象应位于当前场景内并包含可见几何体。余量最小为 1。编组、姿态或尺寸变化后重新调用。修改顶点数据后先更新原生几何体包围盒。
- 已取景后可单指或鼠标拖拽旋转、滚轮和双指缩放、双击复位。聚焦画布后支持方向键、加减号、Home。程序调用 `s.reset()` 回到初始角度并重新测量。窗口和容器尺寸变化会自动触发重新取景，保留主动缩放。
- 可直接使用 `s.scene`、`s.camera`、`s.renderer`。普通材质或灯光变动后调用 `s.render()`。没有常驻动画循环。页面不再使用时调用 `s.dispose()`，直接创建或克隆的 Three.js 外部资源由调用方管理。

## 如何判断结果

`s.report()` 按当前投影重新测量所选对象及其可见子树，`Miyu.space.reports()` 列出当前页面仍注册的全部空间。报告包含视口 CSS 像素宽高、网格、三角形、纹理与材质计数、世界轴向范围 `bounds`、投影占宽高比例 `coverage`、缩放倍数及 `clipped`。

相机沿初始或交互方向观察自动求得的包围中心。对每个网格的局部包围盒八角做世界变换，逐角解水平和垂直视锥约束，以最严格的距离下限定位相机。近远裁切面随所选对象的包围范围调整。缩放可越过初始安全框。

`clipped` 是至少一个包围角越出视锥的对象数。曲面、凹面和实例合并包围盒可能出现保守警告。主动放大时越界属于可预期状态。报告问题还包括空场景、尚未取景、零尺寸视口和 WebGL 上下文丢失。三角形计数按几何数据估算，未扣除背面、材质隐藏区与 drawRange。这里不检测网格互相遮挡、穿插、透明层级、着色器顶点位移或 DOM 覆盖，也不判断审美、历史准确性或交互业务含义。

## 验证

安装 Three.js r160 和 Playwright Chromium 后运行 `node --test tests/js/space.cjs`。测试覆盖渲染、尺寸拒绝、纹理、资源释放、容器变宽变窄、非原点变换、鼠标旋转、滚轮、双击、真实双点触控事件、实例网格和键盘复位。软件 WebGL 的结果不能代替目标移动设备实测。
