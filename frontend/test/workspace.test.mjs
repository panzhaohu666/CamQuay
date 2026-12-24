import test from 'node:test'
import assert from 'node:assert/strict'
import { nextTick } from 'vue'

// Stand in for the native WebView2 message transport only.
const replies = []
const requests = []
let receive
globalThis.window = {
  setTimeout: (fn, ms) => setTimeout(fn, ms).unref(),
  clearTimeout,
  chrome: {
    webview: {
      addEventListener(_, listener) {
        receive = listener
      },
      postMessage({ id, action, payload }) {
        requests.push({ action, payload })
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

function inventory({ demo = false, https = true } = {}) {
  const row = {
    id: 7,
    name: '园区入口',
    ip: '192.0.2.7',
    port: https ? 8443 : 80,
    https,
    model: 'CQ-300',
    serial: 'DEMO-7',
    firmware: '3.0',
    group: '东区',
    status: 'unknown',
    detail: '',
    checked: '',
  }
  return {
    project: 4,
    projects: [{ id: 4, name: '示例' }],
    demo,
    devices: [row, { ...row, name: '门厅', id: 8, ip: '192.0.2.8' }],
  }
}

test('登录读取只传递核对过的单台地址，刷新结果时保留其他勾选和筛选', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.zone.value = '东区'
  await nextTick()
  ui.ids.value = [8]
  ui.previewLogin(ui.data.value.devices[0])
  assert.equal(ui.modal.value, 'login')
  const next = inventory()
  Object.assign(next.devices[0], {
    status: 'online',
    model: 'CQ-500',
    checked: '2026-12-24 12:00:00',
  })
  replies.push({ ok: true, data: next })
  await ui.accept()
  assert.deepEqual(requests.at(-1), {
    action: 'login',
    payload: {
      project: 4,
      device: 7,
      ip: '192.0.2.7',
      port: 8443,
      https: true,
      demo: false,
      confirmed: true,
    },
  })
  assert.equal(ui.loginDevice.value.model, 'CQ-500')
  assert.equal(ui.loginDone.value, true)
  assert.deepEqual(ui.ids.value, [8])
  assert.equal(ui.zone.value, '东区')
  const count = requests.length
  await ui.accept()
  assert.equal(requests.length, count)
})
test('HTTP 正式设备只引导编辑，保持原始协议和端口', async () => {
  const ui = workspace()
  ui.data.value = inventory({ https: false })
  const count = requests.length
  ui.previewLogin(ui.data.value.devices[0])
  await ui.accept()
  assert.equal(requests.length, count)
  assert.equal(ui.modal.value, 'edit')
  assert.equal(ui.edit.value.https, false)
  assert.equal(ui.edit.value.port, 80)
})
test('原生窗口取消不覆盖设备、不生成读取结果，切换项目清空预览', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.previewLogin(ui.data.value.devices[0])
  replies.push({ ok: true, data: null })
  await ui.accept()
  assert.deepEqual(ui.data.value, inventory())
  assert.equal(ui.loginDone.value, false)
  assert.equal(ui.busy.value, '')
  replies.push({ ok: true, data: { ...inventory(), project: 9, devices: [] } })
  await ui.mutate('state', { project: 9 })
  assert.equal(ui.modal.value, '')
  assert.equal(ui.loginDevice.value, undefined)
})
test('演示模式模拟读取时带有演示标记，返回诊断消息可查看', async () => {
  const ui = workspace()
  ui.data.value = inventory({ demo: true, https: false })
  ui.previewLogin(ui.data.value.devices[0])
  const next = inventory({ demo: true, https: false })
  Object.assign(next.devices[0], { status: 'error', detail: '模拟诊断' })
  replies.push({ ok: true, data: next })
  await ui.accept()
  assert.equal(requests.at(-1).payload.demo, true)
  assert.equal(ui.loginDone.value, true)
  assert.equal(ui.loginDevice.value.detail, '模拟诊断')
  replies.push({ ok: true, data: [{ id: 12, time: '刚刚', results: next.devices }] })
  ui.navigate('history')
  await settle()
  assert.equal(ui.modal.value, '')
  assert.equal(ui.loginDevice.value, undefined)
  assert.equal(ui.tasks.value[0].id, 12)
})
test('状态变化后仍显示读取结果，空白尾页退回有效页', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.status.value = 'unknown'
  ui.size.value = 1
  await nextTick()
  ui.index.value = 2
  ui.ids.value = [7, 8]
  ui.previewLogin(ui.visible.value[0])
  const next = inventory()
  Object.assign(next.devices[1], { status: 'offline', detail: '设备超时' })
  replies.push({ ok: true, data: next })
  await ui.accept()
  assert.equal(ui.loginDevice.value.id, 8)
  assert.equal(ui.loginDevice.value.detail, '设备超时')
  assert.equal(ui.index.value, 1)
  assert.deepEqual(ui.ids.value, [7])
})

test('整组操作按项目全组确认，不受台账搜索和勾选的影响', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.query.value = '门厅'
  await nextTick()
  ui.ids.value = [8]
  ui.show('regroup')
  ui.field.value = '南区'
  const next = inventory()
  for (const row of next.devices) row.group = '南区'
  replies.push({ ok: true, data: next })
  await ui.accept()
  assert.deepEqual(requests.at(-1), {
    action: 'regroup',
    payload: {
      project: 4,
      demo: false,
      confirmed: true,
      source: '东区',
      destination: '南区',
      count: 2,
    },
  })
  assert.deepEqual(ui.groups.value, ['南区'])
  assert.ok(ui.toast.value)
  ui.navigate('video')
  assert.equal(ui.toast.value, '')
})

test('从发现结果添加后保留候选列表页面，避免重复发现', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.navigate('discover')
  ui.editor({ ip: '192.0.2.9', port: 443, https: true })
  ui.edit.value.name = '新设备'
  const next = inventory()
  next.devices.push({ ...next.devices[0], ...ui.edit.value, id: 9 })
  replies.push({ ok: true, data: next })
  await ui.accept()
  assert.equal(ui.page.value, 'discover')
  assert.equal(ui.modal.value, '')
  assert.equal(ui.data.value.devices.at(-1).ip, '192.0.2.9')
})

test('后台刷新保留筛选和固定名单，移除不再匹配的勾选，确认框与发现期间暂停', async (t) => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.status.value = 'unknown'
  ui.size.value = 1
  await nextTick()
  ui.index.value = 2
  ui.ids.value = [7, 8]
  ui.navigate('monitor')
  assert.ok(ui.monitor)
  t.after(() => ui.monitor.reset())
  ui.monitor.preview()
  const next = inventory()
  next.devices[1].status = 'offline'
  replies.push({ ok: true, data: next })
  const pending = ui.monitor.confirm()
  assert.equal(ui.locked.value, true)
  await pending
  assert.equal(ui.locked.value, false)
  assert.equal(ui.index.value, 1)
  assert.deepEqual(ui.ids.value, [7])
  assert.equal(ui.status.value, 'unknown')
  assert.equal(ui.monitor.rows.length, 2)
  const n = requests.length
  ui.show('export')
  await ui.monitor.refresh()
  ui.show('')
  ui.discovering.value = true
  await ui.monitor.refresh()
  assert.equal(requests.length, n)
  assert.equal(ui.monitor.active, true)
})
