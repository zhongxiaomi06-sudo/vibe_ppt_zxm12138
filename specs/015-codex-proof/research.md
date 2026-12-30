旧 review-ui 只支持三个静态文件、两个首屏和画布拖动。旧 surface.js 使用矩形碰撞，无法证明控件能接收事件。保留这些接口及旧结果。采用字体与布局稳定后多点命中测试、文本 Range 对祖先裁剪区、DOM 状态断言与像素截图。现有 make surface、make slides 继续构建，proof 统一检查。
