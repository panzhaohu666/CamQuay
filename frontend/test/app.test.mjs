import test from 'node:test'
import assert from 'node:assert/strict'
import { createServer } from 'vite'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'

test('本地项目顶部和空台账不再提供演示入口，保留主题、备份和录入操作', async () => {
  const server = await createServer({
    server: { middlewareMode: true, hmr: false, watch: null },
    appType: 'custom',
    optimizeDeps: { noDiscovery: true, include: [] },
  })
  // Render the actual initial view without mounting WebView2 or opening a project.
  const previousWindow = globalThis.window
  globalThis.window = {}
  try {
    const { default: App } = await server.ssrLoadModule('/src/App.vue')
    const html = await renderToString(createSSRApp(App))
    const header = html.match(/<header[^>]*>.*?<\/header>/s)[0]
    assert.match(header, /本地项目/)
    assert.match(header, /深色模式/)
    assert.match(header, /项目备份/)
    assert.match(html, /添加第一台设备/)
    assert.match(html, /保存模板/)
    assert.match(html, /添加设备/)
    assert.doesNotMatch(html, /体验演示|模拟设备体验|退出演示|进入演示模式/)
  } finally {
    if (previousWindow === undefined) delete globalThis.window
    else globalThis.window = previousWindow
    await server.close()
  }
})
