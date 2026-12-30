# 001 实施记录

## 选择
Python 3.11+ 的可安装库，uv 锁定运行环境。原型归档在 legacy/frontend。CLI 与 Skill 都调用本地库。用户可由宿主执行规划，也可按需启用本机 Ollama。轻量文件存档承担单机持久化。没有新增 Web 界面、后台数据库、队列服务或默认远端模型。

## 执行路径
1. [原工程核对](../../docs/history/README.md) 后建立 [规范](spec.md)、[研究](research.md) 和 [数据契约](data-model.md)。
2. 输入、模型规划、文稿存档、原生编译分开实现。材料由 sources 模块按片段读取，compose 按原文划分，agent 请求结构化计划，models 校验。正文、页与来源使用稳定标识。
3. render 调用 canvas 和 typography 生成原生对象。立即重新打开，检查后原子替换。preview 使用独立用户配置运行 Impress。scripts/audit.py 独立复核渲染结果。
4. Project 持有历史与文件锁。jobs 保存运行快照并允许重新执行。CLI 把编辑限制在指定页面，提交前做版面检查。调用接口见 [SDK](contracts/sdk.md)。
5. [验收](../../docs/acceptance.md) 验证模型、进程重开、单页隔离、独立安装、三类真实输入和二次编辑。最初失败项和修正证据均保留。

## 一致性检查
FR1 对应 T002、T007，FR2 对应 T003，FR3 对应 T004，FR4 对应 T006，FR5 对应 T005、T008，FR6 对应 T001、T008。范围内六项均有实现和验证记录。无需修改原工程、联网生成或启用收费服务。以首版 Demo 为本轮边界，远期能力单列于验收文档。
