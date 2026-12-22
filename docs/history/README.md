# VibePPT 历史与保护记录

核对时间为 2026-12-19。操作均在新克隆的 VibePPT-SDK 中进行。原目录只读，未 fetch、切换、暂存、清理或写入。

| 版本 | 核实结果 | 处理 |
| --- | --- | --- |
| [GitHub master](https://github.com/zhongxiaomi06-sudo/vibe_ppt_zxm12138/commit/fb9441f42730986667506185574c35a5d5ffba0a) | 默认分支 HEAD 为 fb9441f42730986667506185574c35a5d5ffba0a，提交时间 2026-07-17 18:25:41 UTC | 从该 SHA 创建本地 001-miyu-sdk。git ls-remote、gh repo view、gh api branches 和 commits/HEAD 交叉核对。 |
| [gh-pages](https://github.com/zhongxiaomi06-sudo/vibe_ppt_zxm12138/tree/gh-pages) | 698e2d01070ae438458f34944b6bef1b66604e5e，五项静态发布产物 | 保留远端跟踪分支，没有改动或部署。核对时无其他分支和标签。 |
| GitHub代码审查/repositories/vibe_ppt_zxm12138 | 浅克隆，master 与默认分支 HEAD 相同，16 个跟踪项，工作树干净 | 旧版源码、资源和构建文件逐字节归入 [legacy/frontend](../../legacy/frontend/)，原 .gitignore 继续在根目录生效。 |
| Documents/trae_projects/vibe_ppt_zxm12138 | [d01cac49ad28794305a8adffee95dbf0a896a98e](https://github.com/zhongxiaomi06-sudo/vibe_ppt_zxm12138/commit/d01cac49ad28794305a8adffee95dbf0a896a98e)，与 master 之间只多一条 Vite base 配置 | 四个已跟踪文件新增 14 行删除 11 行。保留 [补丁](trae.patch) 和 [未跟踪主题](theme.css)。两张未跟踪飞书二维码仅留原处，不读取内容、复制或打包。 |
| Documents/trae_projects/vibe_ppt | 空目录，无 Git | 未更改。 |
| a-igent/.tmp/vibe-hands-on | 基于 fb9441f 的本地新手录屏、引导接入与站点 | 复核体验说明和启动入口，录制到输入主题，缺少真实文稿。未把引导录制器引入生成库。 |

补丁包含网页标题、包名、秘语品牌与模板文案、预览服务器 allowedHosts 调整。未启用宽泛的主机访问配置。补丁针对 d01cac4，已在 Trae 目录执行只检查不落盘的 git apply --check --reverse。补丁 SHA-256 为 `abdcf7e268ad09dc12b1abf7e5cea9d3d3188499931f9b8fe5a4b4f9cccb82ed`，与原工程 git diff --binary HEAD 输出一致。主题为 `161e12007cc18ce362ddd666a00574715da39550a3c8d56699f23c41cba91a72`。

## 原实现复盘

检查了 App.jsx、两份 CSS、main.jsx、入口 HTML、ESLint 与 Vite 配置、包清单及 README，盘点了锁文件、图标和图片。另读简历仓库内 GitHub代码审查/补充审查报告/vibe_ppt_zxm12138.md、工作报告/narrative-prototypes.md 的第三章。针对相关工程查到 maoe/tools/make_pptx.py，它是项目专用的固定页脚本。未发现另一套可接管的通用文稿引擎或独立产品规格。

App 用 useState 存页面、文本和主题。选择模板及手工创作都把工作区切到 generating，定时器每 700 毫秒推进 9 点，随后宣称生成十页。实际缩略图固定五个，标题、图表、协作者和历史是静态内容。文本框与命令搜索可交互，导出、保存、语音和多人状态没有相应数据通路。保留秘语名称和紫色方向，在新引擎里重设前景、纸色和深色背景以适配投影。旧版目录只用于比对，不是 SDK 运行入口。

新副本使用已获同意的 GitHub Spec Kit Codex 集成。初始化后 Git 状态仅新增 .agents 和 .specify，旧工程文件无变化。之后才归档前端。没有改动全局个人偏好、远端、生产库或 GitHub Pages。
