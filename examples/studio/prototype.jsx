    if (workspaceMode === 'generating') {
      timer = window.setInterval(() => {
        setProgress((value) => {
          const next = Math.min(value + 9, 100)
          if (next >= 100) {
            window.clearInterval(timer)
            setWorkspaceMode('done')
                    <h3>人工智能发展史</h3>
