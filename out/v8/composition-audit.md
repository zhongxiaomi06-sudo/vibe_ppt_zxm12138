# 秘语 0.8 进入真实稿件后，构图变了多少

2026 年 12 月 20 日，复核已封存的[六题 24 稿明细](delivery/all-24.csv)和 12 份候选记录。未重新生成、打分或调整作品。本页单独存放，原实验包未变动。

## 结论

十二次启用秘语的调用都只交出一个版本。八次选中局部修正，四次沿用原稿，其中三次仍需人工检查。**零次选中新构图**。这里验证的是接收模型既有 HTML 稿后的重排，不能用另外 30 组结构化排版练习的表现替代。

五道主实验题中，Kimi 加秘语为 80.2 分，低于独立 Codex 的 91.8 分。两者 11.6 分的差距分别来自可读性 4.4、需求契合 3.2、原创表达 2.2、完成度 1.8。独立生成的 Codex 加秘语均分 92.6，单独留出的出版物题却从独立组 95 分变为处理组 87 分。各组起点不同，分差无法归因给秘语。

把每份处理稿与它自己的原稿比较，AI 盲评在六组 Kimi 中四次偏好修正稿，两次无偏好。六组 Codex 均无偏好，其中三份最终像素与原稿相同。这支持部分 Kimi 稿的局部修正有帮助，尚不能证明高档模型同样受益。评审未包含真人或付费客户。

## 候选去向

按[构图命名](../../src/miyu/quality_layout.py#L282)与[实际渲染过程](../../src/miyu/quality_surface.py#L122)，只计 columns、stack 两类新构图及其 repair 后续变体。每格的“初排 + 修正”均可点开原始记录核对。B 为 Kimi 加秘语，D 为 Codex 加秘语。

|题目|B 初排 + 修正|B 交付|D 初排 + 修正|D 交付|
|---|---:|---|---:|---|
|社媒|[0 + 0](verified/inside/private/social/B/proof/report.json)|局部修正|[2 + 4](verified/inside/private/social/D/proof/report.json)|原稿|
|银行研讨会|[0 + 0](verified/inside/private/webinar/B/proof/report.json)|局部修正|[6 + 1](verified/inside/private/webinar/D/proof/report.json)|原稿，待查|
|咖啡店标识|[4 + 0](verified/inside/private/identity/B/proof/report.json)|局部修正|[0 + 0](verified/inside/private/identity/D/proof/report.json)|原稿，待查|
|航空|[4 + 0](verified/outside/private/air/B/proof/report.json)|局部修正|[4 + 1](verified/outside/private/air/D/proof/report.json)|局部修正|
|市集|[0 + 0](verified/outside/private/market/B/proof/report.json)|原稿，待查|[5 + 0](verified/outside/private/market/D/proof/report.json)|局部修正|
|留出题，出版物|[4 + 1](extra/evidence/private/publications/B/proof/report.json)|局部修正|[0 + 0](extra/evidence/private/publications/D/proof/report.json)|局部修正|

七次调用产生 29 个初排和 7 个后续变体。五次没有此类候选进入渲染记录，现有记录不能还原每个搜索分支被放弃的具体原因。36 个候选分属七份原稿，不能当作 36 次独立委托。主实验 31 个，留出题 5 个，分别有 0 个和 0 个通过全部硬检查。

|触发项目|主实验|留出题|原稿中没有这类问题的候选数|
|---|---:|---:|---:|
|对比度|24|4|5|
|文字溢出|21|5|26|
|元素相撞|18|1|19|

同一个候选可触发多项，不能直接相加。另有遮挡 4 份、内容缺失 2 份、越界 1 份。记录显示 27 份候选出现原稿没有的溢出或相撞。对比度告警虽然多，其中 23 份的原稿也有同类问题，不能全部算成重排新造成的问题。检查器可能误报，实验保留了候选指标和原稿与选稿的图像，没有为所有落选稿保留完整画面。

以银行研讨会 D 为例，原稿仅在 n4 有一项对比度告警。前两个横向分栏方案都在 n1、n2、n7、n8、n9 新增溢出，并各有一处相撞。[筛选器](../../src/miyu/quality_repair.py#L214)在审美排序前就排除这些候选。只改评分权重无法使它们通过。

## 最值得优先验证的一件事

让语义构图在模型输出完整 HTML 之前参与，保留文字层级、必须相邻的内容与锁定图形，先用目标字体实测换行，再交给排版器分配空间。对同一份内容直接对照当前后处理路径。保持硬检查，分别记录能否提供第二种有效构图、同稿盲评偏好和客户验收。先看银行研讨会和双封面，再用从未参与优化的新需求检验。此建议尚未实施。
