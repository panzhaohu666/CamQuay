import test from 'node:test'
import assert from 'node:assert/strict'
import { nextTick } from 'vue'

// Stand in for the native WebView2 message transport only.
const replies = []
let receive
globalThis.window = {
  chrome: {
    webview: {
      addEventListener(_, listener) {
        receive = listener
      },
      postMessage({ id }) {
        const reply = replies.shift()
        queueMicrotask(() => receive({ data: { id, ...reply } }))
      },
    },
  },
}
const { workspace } = await import('../src/workspace.ts')
const settle = () => new Promise((r) => setImmediate(r))
test('新项目读取检查记录失败时不能显示上一个项目的记录', async () => {
  const ui = workspace()
  replies.push({ ok: true, data: [{ id: 1, time: '昨日', results: [] }] })
  ui.navigate('history')
  await settle()
  assert.equal(ui.tasks.value.length, 1)
  replies.push({
    ok: true,
    data: { project: 2, projects: [{ id: 2, name: '项目二' }], devices: [], demo: false },
  })
  await ui.mutate('state', { project: 2 })
  replies.push({ ok: false, error: '读取失败' })
  ui.navigate('history')
  await settle()
  assert.equal(ui.error.value, '读取失败')
  assert.equal(ui.tasks.value.length, 0)
})
test('分页保留勾选，切换筛选后清除勾选并重算报告范围', async () => {
  const ui = workspace()
  ui.data.value.devices = Array.from({ length: 26 }, (_, i) => ({
    id: i + 1,
    name: '设备' + i,
    ip: '192.0.2.' + (i + 1),
    group: i ? 'B' : 'A',
  }))
  ui.togglePage()
  ui.index.value = 2
  ui.togglePage()
  assert.equal(ui.selected.value.length, 26)
  ui.zone.value = 'A'
  await nextTick()
  assert.equal(ui.index.value, 1)
  assert.equal(ui.selected.value.length, 0)
  assert.equal(ui.reportRows.value.length, 1)
})
