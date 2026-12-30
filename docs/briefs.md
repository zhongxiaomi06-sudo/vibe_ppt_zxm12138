# 从内容直接生成可编辑 PPTX

宿主只传标题、每页的观点和证据编号。排版知识、字体度量、候选构图、原生图表与检查在本地执行。需要向模型介绍接口时，只传 `miyu.briefs.BRIEF_HELP` 和允许使用的数据编号即可。

## 接入示例

下面的数据是测试用的合成样本。真实项目应由宿主从已确认的资料中读取。将文案和数据分开，模型无需复述数值。

```python
from pathlib import Path
from miyu.briefs import compile_brief

intent = {
    "title": "两组变化量",
    "instruction": "技术报告",
    "pages": [
        {"title": "读数方向不同", "chart": "observations", "notes": "先看零点。"},
        {"title": "如何复核", "items": ["确认单位", "复查原始读数"]},
    ],
}
if set(intent) - {"title", "instruction", "pages"}:
    raise ValueError("模型只能提交内容，不得提交证据表或检查配置")

evidence = {
    "observations": {
        "name": "变化量（个）",
        "source": "合成样本",
        "labels": ["甲组", "乙组"],
        "values": [-3.5, 7],
    },
}
result = compile_brief({**intent, "evidence": evidence}, Path("out/observations.pptx"))
print(result)
```

## 输入

| 字段 | 约定 |
|---|---|
| `title` 和 `pages` | 总标题最多 96 字。按数组顺序排 1 至 40 张内页，另加 1 张封面 |
| `instruction` | 可选风格关键词，由既有本地词表解析，如技术、纪实、财经、杂志 |
| 各页 `title` | 必填，最多 96 字。另可传 `body`、`notes`、`source`、`url` |
| `items` | 可选 2 至 4 个短语或 `{"label":"…","text":"…"}`，可与正文配合 |
| `chart` | 引用 `evidence` 的键，键由英文字母、数字、下划线或短横线组成。图表页禁填 `items` 和独立出处 |
| `evidence` | 宿主注入。每项含名称和单位 `name`、出处 `source`、2 至 10 个唯一分类 `labels` 及对应的有限数值 `values`。分类名最多 10 字。可附不含凭据的 HTTP(S) `url` |
| `proof` | 默认关闭。设为 `true` 后由本机 LibreOffice 渲染并复查。未安装或复查出错时不交付 |

## 结果与边界

返回值只含文件路径 `pptx`、含封面页数 `pages` 和待核对项 `warnings`。已存在的输出路径会触发 `FileExistsError`。无效输入或容纳不下的内容触发 `ValueError`，渲染失败触发 `PreviewError`。提交前只使用临时文件，不保留中间图稿。

编译器使用现有排版规则，根据文字实宽、信息关系和图表规模选出候选，检查投影区域、重复布局与部分数字表述。若有可替代的构图，最多再编译一轮，按硬错误、可读性和重复程度择优。讲者备注保留来源信息，链接不会被访问。图表以原生对象和内嵌工作簿交付，重新打开文件核对系列名称、分类顺序和数值。

默认检查基于 PPTX 中的对象和几何关系。开启 `proof` 后还会检查真实渲染结果，临时 PDF 不随文件交付。接口无法独立核实来源真实性或保证所有软件的字体与渲染一致。调用方负责提供正确的数据表及可信路径，并在交给 SDK 前限制模型可写字段。
