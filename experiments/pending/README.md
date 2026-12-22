# 尚未接通的实验入口

这些文件记录了下一阶段需要满足的条件，当前安装的 `miyu` 不会加载它们。

| 草稿 | 进度 |
| --- | --- |
| [字体测试草稿](font_library_spec.py) | [扩展字库](../../src/miyu/vendor/typekit/library/)已带许可文件。测试描述的字体清单、搭配和缺字检查接口还未实现，未计入通过的测试。 |
| [命令行改动](proof-cli.patch) 与 [启动脚本草稿](miyu-proof.sh.txt) | 保留了 `proof` 的接口设计。调度模块尚未实现，此时套用补丁会导致其他命令也无法启动。 |

[前端示例](../../examples/codex-proof/site/index.html)在地址结尾加 `?broken=1` 可以复现窄屏超宽、顶部遮挡、弹窗截字和底部遮挡。对应的[回放步骤](../../examples/codex-proof/flow.json)、[浏览器测量函数](../../src/miyu/runtime/proof_dom.cjs)和 [PPT 检查模块](../../src/miyu/proof_slides.py)已经分开保存。跨尺寸自动回放、统一报告和外部应用接入尚待验证。

可用入口见[仓库首页](../../README.md)。
