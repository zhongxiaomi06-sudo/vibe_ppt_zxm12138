# 交换模型 v1

- Deck 包含 schema_version=1、title、theme、sources 和 slides。主题为 miyu、tide 或 ember，来源至多 64 项，页数 1 至 100。CLI 和库用同一份 Pydantic 定义。
- Source 的 id 与 label 标记原始片段。text 是文字，url 仅作引用。image 为纯 Base64 JPEG 或 PNG，chart 为一列名称、分类和值。原始材料可以包含文字与一种视觉信息。
- Slide 的 id 保持稳定。title、kicker、body、items、notes、refs 和 visual 描述演示内容。refs 是来源 ID 列表，visual 必须在其中。照片的 detail 指明归一化中心位置 x、y 及 zoom。chart 页的 highlight 必须是已有分类。禁止未声明字段。
- cover 可带照片，photo 和 chart 必须指定正确来源。focus 和 closing 直接展示主旨。compare 用两个 Item，steps 或 list 用二至四个。Item 为 label 及可选 text。notes 与来源标签写入演讲者备注。没有固定页数或模拟数据。
- .miyu 的格式标识为 miyu/1。快照共享一套资料，修订号、版本位置和历史在同一文件内原子替换。改写后建立新分支会舍弃待重做历史。上限为当前版本加二十条历史。文件内容摘要及文件锁用于检测过期写入。
- .job.json 的格式标识为 miyu-job/1。pending → running → ready 或 failed。进程异常退出后重新获得文件锁即可重跑，成功保存的文稿可复用。没有后台轮询、跨用户结果缓存或自动上云。
