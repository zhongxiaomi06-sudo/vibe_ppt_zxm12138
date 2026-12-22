# Kimi Code 同题对照

本目录为可选实验。运行 run.py 会将公开任务提交给已登录的 Kimi Code，消耗该账户的额度。它不会自动运行，无需把私人资料放入此目录。执行前确认使用已授权的会员额度，禁用额外扣费。检测脚本只处理可信的本地网页。依赖安装见 [引擎说明](../../docs/design.md)。

在仓库环境中，两个独立进程分别运行下列命令。每次使用新目录。保留第一次生成，包括失败与告警。此次两个进程启动相差约 8 秒，运行时段重叠。工具按目标提供同一版 Three.js 及可选的秘语运行库。模型不能读取本机工程、另一组输出、网上资料或预览。它可以在同一会话中追加脚本，不能替换之前的字节。

```sh
uv run --frozen python experiments/latin-ui/run.py A out/new-pair/A
uv run --frozen python experiments/latin-ui/run.py B out/new-pair/B
uv run --frozen python experiments/latin-ui/check.py out/new-pair
```

检查命令验证作者输入、依赖、各次写入、原件、会话汇总和可用的自动截图、派生文件哈希。以服务器返回的 usage.record 求和，缓存和新输入分开。计时不含前置调研、依赖安装、事后浏览器测试或 GLB 导出。两组工具说明、缓存状态、模型随机性和并发服务负载会产生差异。只有各一份样本，无法推断平均节省额。

[提示](prompt.txt) · [来源](../../specs/007-design-runtime/research.md) · [观察](../../specs/007-design-runtime/verification.md)
