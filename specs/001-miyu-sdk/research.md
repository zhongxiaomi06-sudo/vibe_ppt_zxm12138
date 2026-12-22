# 从一句需求到一份可修改的演示稿

研究日期为 2026-12-19。对比根据官方说明和开源代码，未登录竞品、上传材料或做付费跑分。时间和质量数据只对应本机实测。

## 产品判断

| 参考 | 可复用的方法 | 在秘语中的落点 |
| --- | --- | --- |
| [Gamma API](https://developers.gamma.app/reference/common-feature-requests) | 用户可从 API 或 MCP 发起生成、编辑和导出，再查任务结果 | 分开保留任务快照和已接受的项目。支持重试和已完成任务复用。 |
| [Google Notebook / NotebookLM 的资料成稿流程](https://support.google.com/gemininotebook/answer/16757456?hl=en) | 允许选择资料、受众、语言和大纲，并提示可能存在事实及视觉错误 | 页持有来源 ID，单页改写再传资料。保真要求高时允许直接提交逐字稿。 |
| [Canva 的编辑事务](https://www.canva.dev/docs/apps/mcp/tools/start-editing-transaction/) 和 [数据填充](https://www.canva.dev/docs/apps/mcp/tools/autofill-design/) | 将操作、提交和已有字段分离 | 先在副本生成局部变更，再检查版式，最后提交。图表数值来自 CSV 或宿主指定的数据。 |
| [PowerPoint Copilot 的品牌模板](https://support.microsoft.com/en-us/powerpoint/copilot/keep-your-presentation-on-brand-with-copilot) | 通过不同类型样页、布局、对象和品牌要素保持一致性 | 内容角色决定版式，主题只控制可复用的视觉属性。首版不导入企业母版。 |
| [PPTAgent](https://github.com/icip-cas/PPTAgent/blob/main/skills/pptagent/README.md) 和 [Presenton](https://github.com/presenton/presenton) | 让宿主承担研究编排，暴露实际可调用的生成能力 | Skill 只负责路由，库和 CLI 共享契约。当前用进程边界隔离，无常驻服务器与额外登录。 |

## 技术路线

| 方案 | 内容、视觉与交互 | 编辑、成本和兼容 |
| --- | --- | --- |
| HTML/CSS、[Slidev](https://sli.dev/guide/exporting)、[Marp](https://github.com/marp-team/marp-cli#experimental-generate-editable-pptx---pptx-editable) | 排版自由，浏览器预览快，适合互动与代码演示 | 转成静态文件会失去交互。可编辑转换涉及浏览器或办公软件和字体映射，需另做一致性检查。 |
| 单页 SVG 或整图 | 图形组合灵活，适合不可分割的插画。整图文字难校验 | 每次局部修改可能触发整图生成，转成图片后失去文字、数据、备注的对象语义。允许配图作为独立媒体。 |
| 模型直接写绘制代码 | 每页自由度高，宿主可写复杂数据推导和新组件 | 执行未知内容的成本及权限边界难控。示例作者可以写 Python 调用 SDK，资料与本地模型返回值均只作数据解析。 |
| [PptxGenJS](https://github.com/gitbrent/PptxGenJS) 与 [python-pptx](https://python-pptx.readthedocs.io/en/latest/) | 两种原生路线都适合独立图文与图表。选择后者以便生成后重新读入、改写与检查 | 本机无需运行浏览器。文字、图表和形状可编辑，字体替代仍需真渲染检查。其他语言可启动 CLI。 |
| 结构化文稿与 [Ollama 约束输出](https://docs.ollama.com/capabilities/structured-outputs) | 可限制页数、来源、标题和修改范围。模型选表达方式，宿主仍需审事实 | 单次写作或改写只请求一次 chat，额外检查本地模型类型。版式、导出、撤销、纯排版均不消耗模型推理。 |

首版采用稳定页 ID 与版本化文稿。调用者可检查提纲、改稿和导出，模型不会写坐标、运行代码或替换工作簿。增加多个自治 Agent 会放大本地小模型的串行延时和材料复制成本，本次未引入。外部 Agent 可并行准备不同内容，再由宿主合并到同一 Deck。

## 视觉判断

按演讲用途区分开场、观点、并列、比较、步骤、证据图表、图片细读和收束。将 [中文排版要求](https://www.w3.org/TR/clreq/) 中的行首标点、标点与文字关系作为断行参考。标题优先平衡两行，正文保留作者换行，数字和常见单位尽量同行。大于可用面积时降至该角色的最小字号，再失败就指出页和字段。没有自动删除文字。

颜色强调具体信息。数据讲稿只强调回升那一年。科普讲稿显式标注影子坐标，用可调整的原图裁切放大细节。没有指定照片时，封面使用一组原生椭圆，未调用生图服务。几何图案会重复，后续应根据不同题材提供更多构图策略。

在 [LibreOffice Impress](https://help.libreoffice.org/latest/en-US/text/shared/guide/convertfilters.html) 中直接打开导出的 PPTX 再转 PDF，避免维护双重坐标系统。结构校验无法发现缺字，另用 PDF 文字区域、亮度差、元素边界、原生图表及工作簿交叉检查，加上人工逐页观察。后续最值得投入的是把每条事实和具体原文区间绑定，让修改者看到新增或改动的主张以及依据。
