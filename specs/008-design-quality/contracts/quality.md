# 统一契约
在 src/miyu/quality_types.py 定义不可变数据类 Box(x,y,w,h) 与属性 right,bottom,cx,cy,area。Node(id:str,role:str,box:Box,text:str="",group:str="",font:float=0,bold:bool=False,locked:bool=False,overflow:float=0,lines:int=0,color:str="",ink:tuple[Box,...]=(),align:str="left")。ink 是实际文字行盒绝对坐标，font 是 CSS 像素，color 为 #RRGGBB。Scene(width:int,height:int,nodes:tuple[Node,...])。角色 title, subtitle, body, label, metric, visual, step, meta, source, brand, decor, background。无坐标以零盒表示。
候选 Candidate(name:str,scene:Scene,reasons:tuple[str,...]=())。quality_layout.propose(scene,limit=12) 返回 list[Candidate] 不含原稿，仅改 box、font、align。quality_eval.evaluate(scene,image=None) 返回 dict，image 为实际 PIL RGB；hard 是 dict[str,int] 缺陷计数，score 为 0 到 100 越高越好，metrics 是详细分项，issues 为 list[dict] 至少含 kind 和 ids（节点 ID 列表）。规则不得读取题材关键词。

每次渲染产生私有 experience.json，保存原图、选图、观测问题、动作、局限、客户反馈状态与跨案例状态。引擎不读取整个历史。只有宿主以独立任务复核相同问题且未新增严重缺陷，才允许生成通用候选。跨案例汇总不复制源文件、文本、图片、客户标识、私有反馈或文件路径。客户偏好不随汇总自动生效。
