# 秘语设计引擎 · HTML 平面检查

加载本地普通脚本 `surface.js`。在初次字体就绪和窗口大小改变后，脚本自动检查文档。只有显式授权的元素能被更改。仅做测量时，在载入前设置 `window.MIYU_PASSIVE = true`。后续插入文字、切换语言或显隐内容后由调用方手动复检。

```html
<button data-hit="32"><span style="display:block;max-width:6rem" data-fit="12">原文</span></button>
```

- `data-fit="12"` 允许在文字容器内减少字号至 12 CSS px。建议标在有宽高约束的块级元素上。保留原始文案，不改色、不截断、不改变布局方式。
- `data-hit="32"` 允许在按钮过小时增加最小宽高至 32 CSS px。若会出现新遮挡等可测问题，保留原状。
- `Miyu.audit()` 只读返回可序列化的 `{version, viewport, checked, issues, changes}`。目标为 DOM 标识，不收集文本。使用 `issues` 核查，`changes` 列出当前设置的行内属性及其前后值。
- `Miyu.repair()` 以作者原有 CSS 为起点重算一次，复查新问题后提交。调用 `Miyu.undo()` 撤回当前更改并暂停自动应用，直至显式再次调用 `repair()`。撤销时避免覆盖后来写入的不同属性值。
- `Miyu.texture(w,h,(ctx,w,h)=>{…})` 在独立画布同步绘制并返回 HTMLCanvasElement，可传给 THREE.CanvasTexture 或调用 `toDataURL('image/png')`。每边限 8192 px，面积限 16 Mi 像素，跨域像素读取受浏览器约束。

## 判断边界

检查 HTML 盒子的可见文字溢出、横向视口越界、可见控件的目标尺寸与矩形相交。默认 24 CSS px 是提示线。纯色文字和可追溯的不透明纯色背景按相对亮度检测，普通字提示线 4.5，大字 3。复杂背景、混合效果等不确定样式计入 unknownContrast。提示线用于排查，不构成无障碍认证。栅格图形、SVG、伪元素、WebGL、Shadow DOM、iframe 以及滚动或动画的中间态不作全面分析，图层遮挡仍需看实际渲染。

程序默认不会移动作者对象，也不会替换设计。最多自动尝试 16 个已授权且存在相应问题的元素。DOM 规模超出检查上限时报告 `limit` 并停止修复。实际浏览器测试使用 `node --test tests/js/surface*.cjs`，需安装 Playwright 和 Chromium。
