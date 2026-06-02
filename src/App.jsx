import { useEffect, useMemo, useState } from 'react'
import './App.css'

const themes = [
  { id: 'classic', name: '千问经典', primary: '#6C5CE7', soft: '#EFEAFF', surface: '#FFFFFF', page: '#F5F3FA', text: '#17152A', muted: '#6A6784', dark: false },
  { id: 'dark', name: '暗夜星辰', primary: '#A78BFA', soft: '#2A2546', surface: '#252540', page: '#181726', text: '#F5F4FF', muted: '#B6B2D4', dark: true },
  { id: 'ocean', name: '深海蓝境', primary: '#4ECDC4', soft: '#E6FBF8', surface: '#FFFFFF', page: '#F0F7F8', text: '#152B30', muted: '#557277', dark: false },
  { id: 'sakura', name: '樱花物语', primary: '#FF6B9D', soft: '#FFF0F5', surface: '#FFFFFF', page: '#FFF7FA', text: '#301824', muted: '#8A6274', dark: false },
  { id: 'forest', name: '森系自然', primary: '#40916C', soft: '#ECF7F1', surface: '#FFFFFF', page: '#F3F8F5', text: '#193327', muted: '#5E786C', dark: false },
  { id: 'sunset', name: '落日橘光', primary: '#FF8C42', soft: '#FFF1E8', surface: '#FFFFFF', page: '#FFF7F2', text: '#362114', muted: '#8D6A56', dark: false },
  { id: 'paper', name: '羊皮纸卷', primary: '#8B7355', soft: '#F6EFE7', surface: '#FDF9F2', page: '#F8F3EC', text: '#2E261F', muted: '#7C6C5F', dark: false },
  { id: 'neon', name: '幻彩霓虹', primary: '#E040FB', soft: '#291731', surface: '#241629', page: '#150D18', text: '#FFF0FF', muted: '#D0A8D8', dark: true },
  { id: 'pitch', name: '极致暗黑', primary: '#7C6FF7', soft: '#232038', surface: '#16151E', page: '#0C0B10', text: '#F8F7FF', muted: '#AAA8BE', dark: true },
  { id: 'ivory', name: '学术象牙', primary: '#5C6BC0', soft: '#EFF1FE', surface: '#FFFFFF', page: '#FBFBF4', text: '#20263B', muted: '#6B7183', dark: false },
  { id: 'business', name: '商务极简', primary: '#37474F', soft: '#EDF2F4', surface: '#FFFFFF', page: '#F6F8FB', text: '#1C252B', muted: '#6A7982', dark: false },
  { id: 'custom', name: '完全自定义', primary: '#8B5CF6', soft: '#F3EEFF', surface: '#FFFFFF', page: '#F7F2FF', text: '#1F1533', muted: '#6E6292', dark: false },
]

const wallpapers = [
  { id: 'aurora', name: '极光流雾', value: 'radial-gradient(circle at 20% 20%, rgba(167, 139, 250, 0.45), transparent 30%), radial-gradient(circle at 80% 0%, rgba(108, 92, 231, 0.35), transparent 28%), linear-gradient(180deg, rgba(255,255,255,0.95), rgba(245,243,250,0.9))' },
  { id: 'galaxy', name: '紫色星河', value: 'radial-gradient(circle at 50% 0%, rgba(160, 120, 255, 0.5), transparent 25%), radial-gradient(circle at 15% 30%, rgba(114, 88, 255, 0.25), transparent 18%), linear-gradient(180deg, #160F25, #2A1F4A 60%, #150E22)' },
  { id: 'mesh', name: '柔光网格', value: 'linear-gradient(135deg, rgba(255,255,255,0.94), rgba(245,243,250,0.92)), linear-gradient(90deg, rgba(108,92,231,0.08) 1px, transparent 1px), linear-gradient(rgba(108,92,231,0.08) 1px, transparent 1px)' },
  { id: 'paper', name: '设计纸感', value: 'linear-gradient(180deg, rgba(253,249,242,0.95), rgba(248,243,236,0.95)), radial-gradient(circle at 20% 10%, rgba(139,115,85,0.18), transparent 20%)' },
  { id: 'ocean', name: '蓝绿轻浪', value: 'radial-gradient(circle at 0% 10%, rgba(78,205,196,0.35), transparent 22%), radial-gradient(circle at 100% 30%, rgba(0,149,255,0.22), transparent 26%), linear-gradient(180deg, #F1FBFA, #EFF7FA)' },
  { id: 'night', name: '夜幕颗粒', value: 'radial-gradient(circle at 20% 20%, rgba(124,111,247,0.28), transparent 18%), linear-gradient(160deg, #151320, #201C31 60%, #13111D)' },
]

const quickScenes = [
  { title: '工作汇报', desc: '周报、月报、项目里程碑', tag: '商务' },
  { title: '学术答辩', desc: '论文结构、图表、结论页', tag: '学术' },
  { title: '创意提案', desc: '品牌故事、案例、视觉情绪板', tag: '创意' },
  { title: '数据分析', desc: '对比图、趋势图、结论摘要', tag: '图表' },
  { title: '毕业设计', desc: '研究背景、方法、成果展示', tag: '校园' },
  { title: '路演融资', desc: '商业模式、市场、增长策略', tag: '路演' },
]

const templates = [
  { name: '千问极简发布', type: '商务', pages: 12, hot: '2.3k', accent: 'linear-gradient(135deg, #6C5CE7, #A78BFA)' },
  { name: '夸克清透答辩', type: '学术', pages: 16, hot: '1.4k', accent: 'linear-gradient(135deg, #5C6BC0, #A5B4FC)' },
  { name: 'Vibe 创意提案', type: '创意', pages: 10, hot: '3.1k', accent: 'linear-gradient(135deg, #FF6B9D, #FFC2D7)' },
  { name: '深色数据大屏', type: '图表', pages: 8, hot: '964', accent: 'linear-gradient(135deg, #17152A, #6C5CE7)' },
  { name: '森系论文汇报', type: '学术', pages: 14, hot: '887', accent: 'linear-gradient(135deg, #40916C, #95D5B2)' },
  { name: '融资 Pitch Deck', type: '路演', pages: 11, hot: '1.7k', accent: 'linear-gradient(135deg, #FF8C42, #FFD6BA)' },
]

const historyList = [
  { title: '人工智能发展史', time: '今天 14:25', pages: 10, type: '学术' },
  { title: 'Qwen 品牌提案', time: '昨天 20:18', pages: 15, type: '创意' },
  { title: '校园项目路演', time: '本周三 09:40', pages: 12, type: '路演' },
  { title: '市场调研结论', time: '本周一 17:05', pages: 8, type: '商务' },
]

const commands = [
  { id: 'home', label: '回到首页', target: 'home' },
  { id: 'workspace', label: '打开语音工作台', target: 'workspace' },
  { id: 'templates', label: '查看模板库', target: 'templates' },
  { id: 'edit', label: '进入编辑模式', target: 'edit' },
  { id: 'collab', label: '打开多人协作', target: 'collab' },
  { id: 'history', label: '查看历史记录', target: 'history' },
  { id: 'settings', label: '打开设置', target: 'settings' },
]

function Mascot({ status = 'idle', compact = false }) {
  return (
    <div className={`mascot mascot-${status} ${compact ? 'mascot-compact' : ''}`}>
      <div className="mascot-glow" />
      <div className="mascot-hair">
        <span />
        <span />
        <span />
        <span />
        <span />
        <span />
        <span />
        <span />
        <span />
      </div>
      <div className="mascot-head">
        <div className="mascot-eyes">
          <span />
          <span />
        </div>
        <div className="mascot-mouth" />
        <div className="mascot-blush mascot-blush-left" />
        <div className="mascot-blush mascot-blush-right" />
      </div>
      <div className="mascot-body">
        <div className="mascot-badge">V</div>
      </div>
    </div>
  )
}

function App() {
  const [currentPage, setCurrentPage] = useState('home')
  const [creationMode, setCreationMode] = useState('voice')
  const [workspaceMode, setWorkspaceMode] = useState('idle')
  const [themeId, setThemeId] = useState('classic')
  const [wallpaperId, setWallpaperId] = useState('aurora')
  const [commandOpen, setCommandOpen] = useState(false)
  const [toolboxOpen, setToolboxOpen] = useState(false)
  const [assistantOpen, setAssistantOpen] = useState(true)
  const [commandQuery, setCommandQuery] = useState('')
  const [promptText, setPromptText] = useState('帮我做一个关于 AI 发展史的 PPT，风格简洁，10 页，包含时间线和对比图。')
  const [progress, setProgress] = useState(18)
  const [toast, setToast] = useState('V宝已准备好，你可以直接开始语音创作或文字创作。')

  const theme = themes.find((item) => item.id === themeId) ?? themes[0]
  const wallpaper = wallpapers.find((item) => item.id === wallpaperId) ?? wallpapers[0]

  const filteredCommands = useMemo(() => {
    const query = commandQuery.trim().toLowerCase()
    if (!query) return commands
    return commands.filter((item) => item.label.toLowerCase().includes(query))
  }, [commandQuery])

  useEffect(() => {
    const onKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setCommandOpen((value) => !value)
      }

      if (event.key === 'Escape') {
        setCommandOpen(false)
        setToolboxOpen(false)
      }
    }

    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  useEffect(() => {
    let timer

    if (workspaceMode === 'generating') {
      timer = window.setInterval(() => {
        setProgress((value) => {
          const next = Math.min(value + 9, 100)
          if (next >= 100) {
            window.clearInterval(timer)
            setWorkspaceMode('done')
            setToast('PPT 已生成完成，共 10 页，可继续编辑和微调。')
          }
          return next
        })
      }, 700)
    }

    return () => window.clearInterval(timer)
  }, [workspaceMode])

  useEffect(() => {
    if (!toast) return undefined
    const timer = window.setTimeout(() => setToast(''), 3600)
    return () => window.clearTimeout(timer)
  }, [toast])

  const mascotStatus =
    workspaceMode === 'generating' ? 'thinking' : workspaceMode === 'done' ? 'celebrate' : 'idle'

  const rootStyle = {
    '--accent': theme.primary,
    '--accent-soft': theme.soft,
    '--surface': theme.surface,
    '--page': theme.page,
    '--text-main': theme.text,
    '--text-muted': theme.muted,
    '--wallpaper': wallpaper.value,
  }

  const pageTabs = [
    { id: 'home', label: '首页' },
    { id: 'workspace', label: '工作台' },
    { id: 'templates', label: '模板' },
    { id: 'edit', label: '编辑' },
    { id: 'history', label: '历史' },
    { id: 'settings', label: '设置' },
  ]

  const openPage = (page) => {
    setCurrentPage(page)
    setCommandOpen(false)
    setToolboxOpen(false)
  }

  const openWorkspaceWithMode = (mode) => {
    setCreationMode(mode)
    setCurrentPage('workspace')
    setToast(mode === 'voice' ? '已切换到语音创作接口。' : '已切换到文字创作接口。')
  }

  const triggerGeneration = (mode = creationMode) => {
    setCreationMode(mode)
    setWorkspaceMode('generating')
    setProgress(18)
    setToast(mode === 'voice' ? 'V宝正在根据语音指令生成页面。' : 'V宝正在根据文字内容生成页面。')
  }

  const applyTemplate = (name) => {
    setCurrentPage('workspace')
    setCreationMode('text')
    setWorkspaceMode('generating')
    setProgress(24)
    setPromptText(`使用模板「${name}」，生成一份更具通义千问特色的 PPT。`)
    setToast(`已应用模板「${name}」，V宝正在生成页面。`)
  }

  return (
    <div className={`app-shell ${theme.dark ? 'is-dark' : ''}`} style={rootStyle}>
      <div className="wallpaper-layer" />
      <div className="wallpaper-mask" />

      <header className="topbar">
        <button type="button" className="brand" onClick={() => openPage('home')}>
          <Mascot compact status={mascotStatus} />
          <div>
            <strong>VibePPT</strong>
            <span>通义千问风格前端演示</span>
          </div>
        </button>

        <nav className="topbar-nav">
          {pageTabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              className={tab.id === currentPage ? 'tab-chip active' : 'tab-chip'}
              onClick={() => openPage(tab.id)}
            >
              {tab.label}
            </button>
          ))}
        </nav>

        <div className="topbar-actions">
          <button type="button" className="icon-btn" onClick={() => setCommandOpen(true)}>
            搜索
          </button>
          <button type="button" className="icon-btn" onClick={() => setToolboxOpen(true)}>
            工具
          </button>
          <button type="button" className="icon-btn" onClick={() => openPage('settings')}>
            主题
          </button>
        </div>
      </header>

      <main className="page-shell">
        {currentPage === 'home' && (
          <section className="page home-page">
            <div className="hero-panel glass">
              <div className="hero-copy">
                <h1>说出来，PPT 就出来了</h1>
                <p>
                  一个可本地运行、可继续修改的完整前端原型：包含首页、语音工作台、模板库、编辑态、协作页、历史记录与设置中心。
                </p>
                <div className="hero-actions">
                  <button type="button" className="primary-btn" onClick={() => openWorkspaceWithMode('voice')}>
                    开始语音创作
                  </button>
                  <button type="button" className="ghost-btn" onClick={() => openWorkspaceWithMode('text')}>
                    开始文字创作
                  </button>
                  <button type="button" className="ghost-btn" onClick={() => openPage('templates')}>
                    查看模板库
                  </button>
                </div>
              </div>

              <div className="hero-mascot">
                <Mascot status={mascotStatus} />
                <div className="speech-bubble">嘿，今天想做什么样的 PPT？</div>
              </div>
            </div>

            <div className="prompt-bar glass">
              <div className="prompt-icon">V</div>
              <div className="prompt-content">
                <div className="mode-switch">
                  <button
                    type="button"
                    className={creationMode === 'voice' ? 'segment active' : 'segment'}
                    onClick={() => setCreationMode('voice')}
                  >
                    语音创作
                  </button>
                  <button
                    type="button"
                    className={creationMode === 'text' ? 'segment active' : 'segment'}
                    onClick={() => setCreationMode('text')}
                  >
                    文字创作
                  </button>
                </div>
                <span className="prompt-label">{creationMode === 'voice' ? '语音创作接口' : '文字创作接口'}</span>
                {creationMode === 'voice' ? (
                  <input
                    value={promptText}
                    onChange={(event) => setPromptText(event.target.value)}
                    className="prompt-input"
                  />
                ) : (
                  <textarea
                    value={promptText}
                    onChange={(event) => setPromptText(event.target.value)}
                    className="prompt-textarea"
                    rows={3}
                  />
                )}
              </div>
              <button type="button" className="ghost-btn" onClick={() => openWorkspaceWithMode(creationMode)}>
                进入{creationMode === 'voice' ? '语音' : '文字'}工作台
              </button>
            </div>

            <section className="section-block quick-scenes">
              <div className="section-head">
                <h2>快捷场景</h2>
              </div>

              <div className="scene-grid">
                {quickScenes.map((scene) => (
                  <button
                    key={scene.title}
                    type="button"
                    className="scene-card"
                    onClick={() => {
                      setCreationMode('text')
                      setPromptText(`生成一份${scene.title}类型的 PPT，内容要${scene.desc}。`)
                      openWorkspaceWithMode('text')
                    }}
                  >
                    <span className="scene-badge">{scene.tag}</span>
                    <div className="scene-vbaodot" />
                    <strong>{scene.title}</strong>
                    <p>{scene.desc}</p>
                  </button>
                ))}
              </div>
            </section>

            <section className="section-block">
              <div className="section-head">
                <h2>最近编辑</h2>
              </div>

              <div className="history-grid">
                {historyList.slice(0, 3).map((item) => (
                  <article key={item.title} className="history-card">
                    <div className="history-thumb" />
                    <div className="history-meta">
                      <strong>{item.title}</strong>
                      <span>
                        {item.time} · {item.pages} 页 · {item.type}
                      </span>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          </section>
        )}

        {currentPage === 'workspace' && (
          <section className="page workspace-page">
            <div className="workspace-command glass">
              <div className="workspace-command-main">
                {creationMode === 'voice' && <div className="voice-dot" />}
                <div>
                  <strong>
                    {workspaceMode === 'generating'
                      ? 'AI 生成中'
                      : creationMode === 'voice'
                        ? '监听中'
                        : '文字输入中'}
                  </strong>
                  <p>{promptText}</p>
                </div>
              </div>

              <div className="workspace-command-actions">
                <div className="mode-switch">
                  <button
                    type="button"
                    className={creationMode === 'voice' ? 'segment active' : 'segment'}
                    onClick={() => setCreationMode('voice')}
                  >
                    语音接口
                  </button>
                  <button
                    type="button"
                    className={creationMode === 'text' ? 'segment active' : 'segment'}
                    onClick={() => setCreationMode('text')}
                  >
                    文字接口
                  </button>
                </div>
                <button type="button" className="ghost-btn" onClick={() => setWorkspaceMode('idle')}>
                  输入态
                </button>
                <button
                  type="button"
                  className="ghost-btn"
                  onClick={() => triggerGeneration(creationMode)}
                >
                  生成态
                </button>
                <button type="button" className="ghost-btn" onClick={() => setWorkspaceMode('done')}>
                  完成态
                </button>
              </div>
            </div>

            {creationMode === 'text' && (
              <div className="text-creation-panel glass">
                <div className="text-creation-head">
                  <strong>文字创作接口</strong>
                  <p>支持输入主题、页数、风格、重点内容，直接生成 PPT。</p>
                </div>
                <textarea
                  value={promptText}
                  onChange={(event) => setPromptText(event.target.value)}
                  className="workspace-textarea"
                  rows={5}
                />
                <div className="text-creation-actions">
                  <button type="button" className="primary-btn" onClick={() => triggerGeneration('text')}>
                    文字生成 PPT
                  </button>
                  <button type="button" className="ghost-btn" onClick={() => setPromptText('请生成一份 12 页的品牌提案 PPT，风格高级、极简、偏通义千问紫色体系。')}>
                    填充示例提示词
                  </button>
                </div>
              </div>
            )}

            <div className="workspace-body">
              <div className="canvas-panel">
                <div className="canvas-stage">
                  <div className="canvas-sheet">
                    <div className="sheet-header">
                      <span className="badge">VibePPT</span>
                      <span className="badge muted">Qwen Theme</span>
                    </div>
                    <h3>人工智能发展史</h3>
                    <p>从符号主义到大模型时代，梳理关键节点与代表性应用。</p>
                    <div className="sheet-grid">
                      <div className="chart-card">
                        <span>时间线</span>
                        <div className="chart-bars">
                          <i />
                          <i />
                          <i />
                          <i />
                        </div>
                      </div>
                      <div className="chart-card">
                        <span>能力对比</span>
                        <div className="chart-radar" />
                      </div>
                    </div>
                  </div>

                  {workspaceMode === 'generating' && (
                    <div className="canvas-overlay">
                      <Mascot compact status="thinking" />
                      <strong>V宝正在生成第 {Math.min(Math.floor(progress / 10) + 1, 10)} / 10 页</strong>
                      <p>正在根据你的语音内容匹配最佳布局、图表与配色。</p>
                    </div>
                  )}
                </div>

                <div className="thumb-strip">
                  {[1, 2, 3, 4, 5].map((item) => (
                    <button key={item} type="button" className={`thumb ${item === 1 ? 'active' : ''}`}>
                      <span>第 {item} 页</span>
                    </button>
                  ))}
                </div>

                <div className="quick-tags">
                  {['添加标题页', '插入图表', '切换模板', '改成深色', '增加案例页'].map((tag) => (
                    <button key={tag} type="button" className="tag-chip">
                      {tag}
                    </button>
                  ))}
                </div>
              </div>

              {assistantOpen && (
                <aside className="assistant-panel glass">
                  <div className="assistant-head">
                    <Mascot compact status={mascotStatus} />
                    <div>
                      <strong>V宝建议</strong>
                      <p>检测到你提到了时间线和对比图。</p>
                    </div>
                  </div>

                  <div className="assistant-card">
                    <span className="assistant-label">AI 理解</span>
                    <p>我将为你生成 10 页结构：封面、背景、关键节点、技术分支、代表产品、应用案例、数据对比、趋势判断、总结、答疑。</p>
                  </div>

                  <div className="assistant-card">
                    <span className="assistant-label">推荐主题</span>
                    <div className="mini-theme-list">
                      {themes.slice(0, 4).map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          className={`mini-theme ${themeId === item.id ? 'active' : ''}`}
                          onClick={() => setThemeId(item.id)}
                        >
                          <i style={{ background: item.primary }} />
                          {item.name}
                        </button>
                      ))}
                    </div>
                  </div>

                  <button type="button" className="primary-btn full" onClick={() => setAssistantOpen(false)}>
                    收起建议面板
                  </button>
                </aside>
              )}
            </div>
          </section>
        )}

        {currentPage === 'templates' && (
          <section className="page templates-page">
            <div className="section-head wide">
              <div>
                <h2>模板库</h2>
                <p>保留夸克的筛选效率，用千问紫和玻璃感做品牌强化。</p>
              </div>
              <div className="filter-row">
                {['全部', '学术', '商务', '创意', '图表', '路演'].map((tag) => (
                  <button key={tag} type="button" className="tag-chip">
                    {tag}
                  </button>
                ))}
              </div>
            </div>

            <div className="template-grid">
              {templates.map((item) => (
                <article key={item.name} className="template-card">
                  <div className="template-preview" style={{ background: item.accent }}>
                    <span>{item.type}</span>
                  </div>
                  <div className="template-meta">
                    <strong>{item.name}</strong>
                    <p>
                      {item.pages} 页 · 热度 {item.hot}
                    </p>
                  </div>
                  <button type="button" className="primary-btn full" onClick={() => applyTemplate(item.name)}>
                    使用此模板
                  </button>
                </article>
              ))}
            </div>
          </section>
        )}

        {currentPage === 'edit' && (
          <section className="page edit-page">
            <div className="floating-toolbar glass">
              {['预览', '撤销', '重做', '字体', '字号', '颜色', '对齐'].map((tool) => (
                <button key={tool} type="button" className="ghost-btn small">
                  {tool}
                </button>
              ))}
            </div>

            <div className="edit-layout">
              <aside className="side-list glass">
                {[1, 2, 3, 4, 5].map((item) => (
                  <button key={item} type="button" className={`slide-link ${item === 1 ? 'active' : ''}`}>
                    幻灯片 {item}
                  </button>
                ))}
              </aside>

              <div className="canvas-panel edit-canvas">
                <div className="canvas-stage">
                  <div className="canvas-sheet editable">
                    <div className="editable-box title-box">标题：人工智能发展史</div>
                    <div className="editable-box paragraph-box">正文：以技术演进、模型突破、产业应用为三条主线展开。</div>
                    <div className="editable-box chart-box">图表区域</div>
                  </div>
                </div>
              </div>

              <aside className="side-panel glass">
                <h3>属性面板</h3>
                <div className="property-group">
                  <label>字体</label>
                  <button type="button" className="ghost-btn full">
                    PingFang SC
                  </button>
                </div>
                <div className="property-group">
                  <label>字号</label>
                  <button type="button" className="ghost-btn full">
                    28px
                  </button>
                </div>
                <div className="property-group">
                  <label>颜色</label>
                  <div className="color-row">
                    {['#6C5CE7', '#1A1A2E', '#FF6B9D', '#4ECDC4'].map((color) => (
                      <button key={color} type="button" className="color-dot" style={{ background: color }} />
                    ))}
                  </div>
                </div>
              </aside>
            </div>
          </section>
        )}

        {currentPage === 'collab' && (
          <section className="page collab-page">
            <div className="section-head wide">
              <div>
                <h2>多人协作</h2>
                <p>支持协作者头像、评论、语音通话与版本历史。</p>
              </div>
              <div className="avatar-row">
                {['A', 'B', 'C'].map((item) => (
                  <span key={item} className="avatar-pill">
                    {item}
                  </span>
                ))}
              </div>
            </div>

            <div className="collab-layout">
              <div className="canvas-panel">
                <div className="canvas-stage">
                  <div className="canvas-sheet">
                    <h3>共享画布</h3>
                    <p>正在与 3 位协作者实时编辑同一份 PPT。</p>
                    <div className="presence-row">
                      <span className="presence-tag">A 正在编辑标题</span>
                      <span className="presence-tag">B 在第 3 页评论</span>
                      <span className="presence-tag">C 浏览历史版本</span>
                    </div>
                  </div>
                </div>
              </div>

              <aside className="assistant-panel glass">
                <h3>协作评论</h3>
                <div className="comment-card">
                  <strong>Alice</strong>
                  <p>建议把第 2 页的时间线加粗，并补一个代表模型案例。</p>
                </div>
                <div className="comment-card">
                  <strong>Bob</strong>
                  <p>第 5 页的数据对比可以改成深色图表，视觉更集中。</p>
                </div>
                <button type="button" className="primary-btn full">
                  生成分享链接
                </button>
              </aside>
            </div>
          </section>
        )}

        {currentPage === 'history' && (
          <section className="page history-page">
            <div className="section-head wide">
              <div>
                <h2>历史记录</h2>
                <p>支持时间筛选、继续编辑、复制与导出。</p>
              </div>
              <div className="filter-row">
                {['今天', '本周', '本月', '全部'].map((tag) => (
                  <button key={tag} type="button" className="tag-chip">
                    {tag}
                  </button>
                ))}
              </div>
            </div>

            <div className="history-list">
              {historyList.map((item) => (
                <article key={item.title} className="history-row glass">
                  <div className="history-thumb large" />
                  <div className="history-row-main">
                    <strong>{item.title}</strong>
                    <p>
                      {item.time} · {item.pages} 页 · {item.type}
                    </p>
                  </div>
                  <div className="history-actions">
                    <button type="button" className="ghost-btn small" onClick={() => openPage('edit')}>
                      继续编辑
                    </button>
                    <button type="button" className="ghost-btn small">
                      复制
                    </button>
                    <button type="button" className="ghost-btn small">
                      导出
                    </button>
                  </div>
                </article>
              ))}
            </div>
          </section>
        )}

        {currentPage === 'settings' && (
          <section className="page settings-page">
            <div className="section-head wide">
              <div>
                <h2>设置中心</h2>
                <p>主题、壁纸、语音偏好、AI 风格一站式配置。</p>
              </div>
            </div>

            <div className="settings-layout">
              <div className="settings-card glass">
                <h3>主题皮肤</h3>
                <div className="theme-grid">
                  {themes.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={`theme-card ${themeId === item.id ? 'active' : ''}`}
                      onClick={() => setThemeId(item.id)}
                    >
                      <span className="theme-swatch" style={{ background: item.primary }} />
                      <strong>{item.name}</strong>
                      <small>{item.dark ? '暗色模式' : '浅色模式'}</small>
                    </button>
                  ))}
                </div>
              </div>

              <div className="settings-card glass">
                <h3>壁纸背景</h3>
                <div className="wallpaper-grid">
                  {wallpapers.map((item) => (
                    <button
                      key={item.id}
                      type="button"
                      className={`wallpaper-card ${wallpaperId === item.id ? 'active' : ''}`}
                      style={{ background: item.value }}
                      onClick={() => setWallpaperId(item.id)}
                    >
                      <span>{item.name}</span>
                    </button>
                  ))}
                </div>
              </div>

              <div className="settings-card glass">
                <h3>AI 偏好</h3>
                <div className="preference-row">
                  <span>生成风格</span>
                  <div className="segmented">
                    {['简洁', '详细', '创意'].map((item) => (
                      <button key={item} type="button" className={item === '创意' ? 'segment active' : 'segment'}>
                        {item}
                      </button>
                    ))}
                  </div>
                </div>
                <div className="preference-row">
                  <span>默认页数</span>
                  <strong>10 页</strong>
                </div>
                <div className="preference-row">
                  <span>语音唤醒词</span>
                  <strong>你好，V宝</strong>
                </div>
              </div>
            </div>
          </section>
        )}
      </main>

      <footer className="bottombar glass">
        <div className="status-group">
          <span className="status-pill success">{creationMode === 'voice' ? '语音接口已连接' : '文字接口已启用'}</span>
          <span className="status-pill">AI: {workspaceMode === 'generating' ? `生成中 ${progress}%` : '空闲'}</span>
          <span className="status-pill">自动保存开启</span>
        </div>
        <div className="bottom-actions">
          <button type="button" className="ghost-btn small" onClick={() => openPage('collab')}>
            协作
          </button>
          <button type="button" className="ghost-btn small" onClick={() => setToolboxOpen(true)}>
            更多工具
          </button>
        </div>
      </footer>

      {commandOpen && (
        <div className="overlay" onClick={() => setCommandOpen(false)}>
          <div className="command-panel glass" onClick={(event) => event.stopPropagation()}>
            <div className="command-head">
              <strong>命令中心</strong>
              <span>Ctrl + K</span>
            </div>
            <input
              autoFocus
              className="command-input"
              placeholder="输入页面或动作，例如：模板、设置、工作台"
              value={commandQuery}
              onChange={(event) => setCommandQuery(event.target.value)}
            />
            <div className="command-list">
              {filteredCommands.map((item) => (
                <button key={item.id} type="button" className="command-item" onClick={() => openPage(item.target)}>
                  <span>{item.label}</span>
                  <small>{item.target}</small>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {toolboxOpen && (
        <div className="toolbox-sheet glass">
          <div className="sheet-handle" />
          <div className="toolbox-grid">
            {[
              { name: '模板库', action: () => openPage('templates') },
              { name: '历史记录', action: () => openPage('history') },
              { name: '协作共享', action: () => openPage('collab') },
              { name: '设置中心', action: () => openPage('settings') },
            ].map((item) => (
              <button key={item.name} type="button" className="toolbox-item" onClick={item.action}>
                {item.name}
              </button>
            ))}
          </div>
        </div>
      )}

      {toast && <div className="toast">{toast}</div>}
    </div>
  )
}

export default App
