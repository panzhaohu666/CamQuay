import test from 'node:test'
import assert from 'node:assert/strict'
import { nextTick } from 'vue'
import metadata from '../package.json' with { type: 'json' }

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
test('只在正式库备份对话框内明确确认后发出请求，取消无副作用', async () => {
  const ui = workspace()
  const start = requests.length
  ui.data.value = inventory({ demo: true })
  ui.show('backup')
  assert.equal(ui.modal.value, '')
  await ui.manageBackup('backup')
  ui.data.value = inventory()
  ui.show('backup')
  await ui.manageBackup('backup')
  assert.equal(requests.length, start)
  ui.backupConsent.value = true
  replies.push({ ok: true, data: null })
  await ui.manageBackup('backup')
  assert.equal(ui.backupResult.value, undefined)
  assert.deepEqual(requests.at(-1), {
    action: 'backup',
    payload: { project: 4, demo: false, confirmed: true },
  })
  const counts = { projects: 2, devices: 13, batches: 5, bytes: 40960 }
  replies.push({ ok: true, data: counts })
  const saving = ui.manageBackup('backup')
  await ui.manageBackup('verifyBackup')
  await saving
  assert.equal(requests.length, start + 2)
  assert.equal(ui.backupResult.value?.devices, 13)
  assert.equal(ui.data.value.devices.length, 2)
  ui.show('')
  assert.equal(ui.backupConsent.value, false)
  assert.equal(ui.backupResult.value, undefined)
})

test('校验备份不传路径，拒绝损坏统计和迟到的校验结果', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.show('backup')
  replies.push({ ok: true, data: { projects: 1, devices: -1, batches: 3, bytes: 1 } })
  await ui.manageBackup('verifyBackup')
  assert.equal(ui.backupResult.value, undefined)
  assert.ok(ui.error.value)
  assert.deepEqual(requests.at(-1), {
    action: 'verifyBackup',
    payload: { project: 4, demo: false, confirmed: true },
  })
  replies.push({ ok: true, data: { projects: 2, devices: 5, batches: 3, bytes: 40960 } })
  const result = ui.manageBackup('verifyBackup')
  ui.data.value = inventory({ demo: true })
  await result
  assert.equal(ui.backupResult.value, undefined)
})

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

const ticket = '1234567890abcdef1234567890abcdef'
function networkFixture(t, options = { demo: true }) {
  const ui = workspace()
  ui.data.value = inventory(options)
  ui.ids.value = [7]
  ui.navigate('plan')
  const net = ui.network
  assert.ok(net, '网络配置工作区已连接')
  t.after(() => {
    ui.monitor.reset()
    ui.page.value = 'inventory'
  })
  const first = { id: 7, name: '园区入口', ip: '192.0.2.7', next: '192.0.2.150', conflict: '' }
  const ready = { status: 'ready', before: first.ip, after: first.next, ticket, detail: '预检成功' }
  const snapshot = inventory(options)
  snapshot.devices[0].ip = first.next
  const verified = {
    status: 'verified',
    before: first.ip,
    after: first.next,
    detail: '已验证',
    snapshot,
  }
  async function preview(rows = [first]) {
    replies.push({ ok: true, data: rows })
    await net.plan()
  }
  async function inspect() {
    replies.push({ ok: true, data: ready })
    await net.inspect()
  }
  return { ui, net, preview, inspect, first, ready, verified }
}
test('网络配置保留按台账顺序连续规划，无预览或多选时无法预检', async (t) => {
  const { ui, net, preview, first } = networkFixture(t)
  assert.equal(net.start, '192.0.2.150')
  assert.equal(net.prefix, 24)
  assert.equal(net.canInspect, false)
  ui.ids.value = [8, 7]
  const n = requests.length
  await preview([
    first,
    { ...first, id: 8, name: '门厅', ip: '192.0.2.8', next: '192.0.2.151', conflict: '占用' },
  ])
  await net.inspect()
  assert.deepEqual(requests.slice(n), [
    { action: 'plan', payload: { ids: [7, 8], start: '192.0.2.150', prefix: 24 } },
  ])
  assert.equal(net.proposal[1].conflict, '占用')
  assert.equal(net.canInspect, false)
})
test('单台预检绑定完整地址，确认与写入期间锁定导航，验证通过后才采用新台账', async (t) => {
  const { ui, net, preview, inspect, verified } = networkFixture(t)
  await preview()
  const payload = {
    project: 4,
    device: 7,
    ip: '192.0.2.7',
    port: 8443,
    https: true,
    demo: true,
    confirmed: true,
    next: '192.0.2.150',
    prefix: 24,
  }
  const pending = inspect()
  assert.equal(ui.locked.value, true)
  ui.navigate('inventory')
  assert.equal(ui.page.value, 'plan')
  await pending
  assert.deepEqual(requests.at(-1), { action: 'networkInspect', payload })
  assert.equal(ui.data.value.devices[0].ip, '192.0.2.7')
  await net.confirm()
  assert.equal(requests.at(-1).action, 'networkInspect')
  net.review()
  assert.equal(ui.locked.value, true)
  net.cancel()
  assert.equal(ui.locked.value, false)
  net.review()
  replies.push({ ok: true, data: verified })
  const write = net.confirm()
  assert.equal(ui.locked.value, true)
  await write
  await nextTick()
  assert.deepEqual(requests.at(-1), {
    action: 'networkApply',
    payload: { ...payload, ticket, reserved: true },
  })
  assert.equal(ui.data.value.devices[0].ip, '192.0.2.150')
  assert.equal(net.result.status, 'verified')
  assert.equal(net.result.before, '192.0.2.7')
  assert.equal(net.result.after, '192.0.2.150')
  assert.equal(ui.locked.value, false)
  assert.equal(net.canApply, false)
})
test('正式预检要求 HTTPS 与授权，写入前需另行确认新地址已预留', async (t) => {
  const { ui, net, preview, inspect, verified } = networkFixture(t, { demo: false, https: false })
  net.start = '192.0.2.150'
  await preview()
  net.authorized = true
  assert.equal(net.canInspect, false)
  ui.data.value.devices[0].https = true
  await preview()
  assert.equal(net.canInspect, false)
  net.authorized = true
  await inspect()
  net.review()
  await net.confirm()
  assert.equal(requests.at(-1).action, 'networkInspect')
  net.reserved = true
  verified.snapshot.devices[0].https = true
  replies.push({ ok: true, data: verified })
  await net.confirm()
  assert.equal(requests.at(-1).action, 'networkApply')
})
test('拒绝台账冲突、原地址、跨子网、网络/广播和非法主机地址；监测期间不能预检', async (t) => {
  const { ui, net, preview, first } = networkFixture(t)
  for (const next of [
    '192.0.2.7',
    '192.0.2.8',
    '192.0.3.1',
    '192.0.2.0',
    '192.0.2.255',
    '192.0.2.01',
    '192.0.2.999',
  ]) {
    net.start = next
    await preview([{ ...first, next }])
    assert.equal(net.canInspect, false, next)
  }
  net.start = first.next
  await preview([{ ...first, conflict: '已占用' }])
  assert.equal(net.canInspect, false)
  ui.monitor.active = true
  await preview()
  assert.equal(net.canInspect, false)
  ui.monitor.active = false
  await preview()
  assert.equal(net.canInspect, true)
})
test('地址、前缀、勾选或项目变化以及离开页面均使原确认失效', async (t) => {
  for (const change of [
    ({ net }) => (net.start = '192.0.2.152'),
    ({ net }) => (net.prefix = 23),
    ({ ui }) => (ui.ids.value = [8]),
    ({ ui }) => ui.data.value.project++,
    ({ ui }) => ui.data.value.devices[0].port++,
    ({ ui }) => (ui.data.value.demo = false),
    ({ ui }) => {
      ui.navigate('inventory')
      ui.navigate('plan')
    },
  ]) {
    const f = networkFixture(t)
    await f.preview()
    await f.inspect()
    change(f)
    f.net.review()
    await f.net.confirm()
    assert.equal(f.net.canApply, false)
    assert.equal(requests.at(-1).action, 'networkInspect')
  }
})
test('同一子网的链路本地地址也不允许预检，原址和新址分别校验', async (t) => {
  const { ui, net, preview, first } = networkFixture(t)
  net.prefix = 8
  for (const [ip, next] of [
    ['169.254.2.7', '169.253.2.8'],
    ['169.253.2.7', '169.254.2.8'],
  ]) {
    ui.data.value.devices[0].ip = ip
    net.start = next
    await preview([{ ...first, ip, next }])
    assert.equal(net.canInspect, false)
  }
})
test('网络预检五分钟过期后撤销写入弹窗', async (t) => {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'] })
  const { ui, net, preview, inspect } = networkFixture(t)
  await preview()
  await inspect()
  net.review()
  t.mock.timers.tick(300001)
  await net.confirm()
  assert.equal(ui.locked.value, false)
  assert.equal(net.canApply, false)
  assert.equal(requests.at(-1).action, 'networkInspect')
})
test('取消、拒绝、未核实或错误台账回包均不更新、不重试、不泄漏错误原文', async (t) => {
  for (const failure of [
    'cancel',
    'failed',
    'uncertain',
    'wrongAddress',
    'wrongProject',
    'reject',
  ]) {
    const { ui, net, preview, inspect, verified } = networkFixture(t)
    await preview()
    await inspect()
    net.review()
    if (failure === 'wrongAddress') verified.snapshot.devices[0].ip = '192.0.2.155'
    if (failure === 'wrongProject') verified.snapshot.project = 8
    if (failure === 'failed' || failure === 'uncertain') verified.status = failure
    replies.push(
      failure === 'reject'
        ? { ok: false, error: '私密信息' }
        : { ok: true, data: failure === 'cancel' ? null : verified },
    )
    const n = requests.length
    await net.confirm()
    net.review()
    await net.confirm()
    assert.equal(requests.length, n + 1)
    assert.equal(ui.data.value.devices[0].ip, '192.0.2.7')
    assert.notEqual(net.result?.status, 'verified')
    assert.doesNotMatch(JSON.stringify(net.result || {}), /私密信息/)
    assert.equal(net.canApply, false)
  }
})

function acceptanceReply(ui, baseline = 'none') {
  const rows = ui.reportRows.value.map(({ id, name, ip, group, status, checked }) => ({
    id,
    name,
    ip,
    group,
    status,
    checked,
    health: 'review',
    reasons: ['未检查'],
    advice: ['检查设备'],
    comparison: baseline === 'none' ? 'none' : 'same',
  }))
  return {
    token: (baseline === 'none' ? 'a' : 'b').repeat(32),
    project: ui.data.value.project,
    demo: ui.data.value.demo,
    generated: '2026-12-24 12:30:00',
    whole: rows.length === ui.data.value.devices.length,
    baseline,
    rows,
    differences: [],
    missing: [],
  }
}

test('进入智能交付时离线分析勾选或筛选结果，互斥操作，保留台账导出范围', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.ids.value = [8]
  replies.push({ ok: true, data: acceptanceReply(ui) })
  const n = requests.length
  ui.navigate('report')
  assert.equal(ui.locked.value, true)
  ui.navigate('inventory')
  ui.show('project')
  ui.output('csv')
  ui.acceptance.load('file')
  assert.equal(ui.page.value, 'report')
  assert.equal(ui.modal.value, '')
  await settle()
  assert.deepEqual(requests.slice(n), [
    { action: 'acceptance', payload: { project: 4, demo: false, ids: [8], baseline: 'none' } },
  ])
  assert.equal(ui.acceptance.report.whole, false)
  assert.equal(ui.locked.value, false)
  await ui.acceptance.load('demo')
  assert.equal(requests.length, n + 1)
  replies.push({ ok: true, data: 1 })
  const exported = ui.output('csv')
  ui.acceptance.exportReport()
  await exported
  assert.deepEqual(requests.at(-1), { action: 'export', payload: { format: 'csv', ids: [8] } })
  ui.navigate('inventory')
  assert.equal(ui.acceptance.report, undefined)
  ui.query.value = '入口'
  await nextTick()
  replies.push({ ok: true, data: acceptanceReply(ui) })
  ui.navigate('report')
  await settle()
  assert.deepEqual(requests.at(-1).payload.ids, [7])
  ui.navigate('inventory')
  ui.query.value = '不存在'
  await nextTick()
  ui.navigate('report')
  await settle()
  assert.equal(requests.length, n + 3)
  assert.equal(ui.acceptance.report, undefined)
})

test('演示基准展示字段差异，取消保留报告，验收导出仅使用当次凭据，清除后重算', async () => {
  const ui = workspace()
  ui.data.value = inventory({ demo: true })
  const review = ui.acceptance
  replies.push({ ok: true, data: acceptanceReply(ui) })
  ui.navigate('report')
  await settle()
  const demo = acceptanceReply(ui, 'demo')
  const row = demo.rows[0]
  row.comparison = 'changed'
  demo.differences.push({
    name: row.name,
    ip: row.ip,
    field: '设备名称',
    before: '东门',
    after: row.name,
  })
  demo.missing.push({ name: '旧设备', ip: '192.0.2.50' })
  replies.push({ ok: true, data: demo })
  await review.load('demo')
  assert.equal(requests.at(-1).payload.baseline, 'demo')
  assert.equal(review.report.differences[0].before, '东门')
  assert.equal(review.report.missing.length, 1)
  assert.equal(review.report.token, undefined)
  replies.push({ ok: true, data: null }, { ok: true, data: null }, { ok: true, data: 2 })
  await review.load('file')
  assert.equal(review.report.baseline, 'demo')
  await review.exportReport()
  assert.equal(review.exported, false)
  const save = review.exportReport()
  assert.equal(ui.locked.value, true)
  await save
  assert.deepEqual(requests.at(-1), {
    action: 'acceptanceExport',
    payload: { demo: true, project: 4, token: demo.token },
  })
  assert.equal(review.exported, true)
  replies.push({ ok: true, data: acceptanceReply(ui) })
  await review.load('none')
  assert.equal(review.report.baseline, 'none')
  assert.equal(review.exported, false)
  assert.equal(review.report.differences.length, 0)
})

test('智能交付暂停定时监测，离开后复用原监测名单', async (t) => {
  const ui = workspace()
  t.after(() => ui.monitor.stop())
  ui.data.value = inventory()
  ui.ids.value = [7]
  ui.monitor.preview()
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.confirm()
  replies.push({ ok: true, data: acceptanceReply(ui) })
  ui.navigate('report')
  await settle()
  await ui.monitor.refresh()
  assert.equal(ui.monitor.active, true)
  assert.equal(ui.monitorPaused.value, true)
  assert.equal(requests.at(-1).action, 'acceptance')
  ui.navigate('inventory')
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.refresh()
  assert.equal(requests.at(-1).action, 'refresh')
  assert.equal(ui.monitor.rounds, 2)
})

test('项目、模式、设备信息或名单发生变化后，迟到的分析结果和旧凭据均失效', async () => {
  for (const change of [
    (ui) => ui.data.value.project++,
    (ui) => (ui.data.value.demo = true),
    (ui) => (ui.data.value.devices[0].checked = '刚刚'),
    (ui) => (ui.ids.value = [7]),
    (ui) => (ui.page.value = 'inventory'),
  ]) {
    const ui = workspace()
    ui.data.value = inventory()
    replies.push({ ok: true, data: acceptanceReply(ui) })
    ui.navigate('report')
    const n = requests.length
    change(ui)
    await settle()
    await ui.acceptance.exportReport()
    assert.equal(ui.acceptance.report, undefined)
    assert.equal(requests.length, n)
    assert.equal(ui.locked.value, false)
  }
})

test('拒绝范围错误、凭据异常及损坏的分析结果，导出错误不泄漏本机路径', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  const review = ui.acceptance
  ui.navigate('report')
  await settle()
  for (const change of [
    (x) => (x.token = 'broken'),
    (x) => x.project++,
    (x) => (x.demo = true),
    (x) => (x.baseline = 'file'),
    (x) => (x.whole = false),
    (x) => (x.rows[0].health = 'other'),
    (x) => (x.rows[0].ip = '192.0.2.66'),
    (x) => (x.rows[0].reasons = null),
    (x) => (x.rows[0].id = 8),
    (x) => x.rows.reverse(),
    (x) => (x.differences = [{}]),
    (x) => (x.missing = [{}]),
  ]) {
    const result = acceptanceReply(ui)
    change(result)
    replies.push({ ok: true, data: result })
    await review.load('none')
    assert.equal(review.report, undefined)
    assert.ok(review.error)
  }
  for (const reply of [
    { ok: false, error: '私密路径' },
    { ok: true, data: 1 },
  ]) {
    replies.push({ ok: true, data: acceptanceReply(ui, 'file') }, reply)
    await review.load('file')
    await review.exportReport()
    assert.equal(review.exported, false)
    assert.equal(review.report, undefined)
    assert.ok(review.error)
    assert.doesNotMatch(review.error, /私密路径/)
  }
})

function adaptersReply(ui, disabled = '') {
  const { project, demo, devices } = ui.data.value
  const profiles = ['hikvision', 'dahua', 'uniview', 'generic'].map((key) => ({
    key,
    name: key,
    enabled: key !== disabled,
    description: '设备接入建议',
  }))
  return {
    project,
    demo,
    profiles,
    rows: devices
      .map(({ id }, i) => {
        const key = profiles[i % 3].key
        return {
          id,
          brand: key,
          advice: '核对服务',
          key: key === disabled ? 'generic' : key,
          source: key === disabled ? 'disabled' : demo ? 'demo' : i % 3 ? 'model' : 'reported',
        }
      })
      .reverse(),
  }
}

test('品牌页分析全项目，按设备 ID 关联，过滤结果带回台账并替换原勾选', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.query.value = '门厅'
  ui.zone.value = '东区'
  ui.status.value = 'unknown'
  await nextTick()
  ui.ids.value = [8]
  const origin = JSON.stringify(ui.data.value)
  replies.push({ ok: true, data: adaptersReply(ui) })
  ui.navigate('adapters')
  assert.deepEqual(requests.at(-1), { action: 'adapters', payload: { project: 4, demo: false } })
  await settle()
  const a = ui.adapters
  assert.deepEqual(
    a.filtered.map((r) => r.device.id),
    [7, 8],
  )
  assert.equal(a.filtered[0].brand, 'hikvision')
  assert.deepEqual(
    a.profiles.map((p) => p.count),
    [1, 1, 0, 0],
  )
  a.query = 'cq-3'
  a.source = 'reported'
  assert.equal(a.filtered.length, 1)
  a.profile = 'dahua'
  ui.selectAdapters()
  assert.equal(ui.page.value, 'adapters')
  assert.deepEqual(ui.ids.value, [8])
  a.source = ''
  a.query = '192.0.2.8'
  assert.equal(a.filtered[0].device.name, '门厅')
  a.query = '园区'
  a.profile = 'hikvision'
  ui.selectAdapters()
  await nextTick()
  assert.equal(ui.page.value, 'inventory')
  assert.equal(ui.query.value + ui.zone.value + ui.status.value, '')
  assert.deepEqual(ui.ids.value, [7])
  assert.equal(ui.filtered.value.length, 2)
  assert.equal(a.filtered.length, 0)
  assert.equal(JSON.stringify(ui.data.value), origin)
})

test('品牌开关只发规则键与项目，互斥并回读全量结果，通用规则不允许停用', async () => {
  const ui = workspace()
  ui.data.value = inventory({ demo: true })
  const a = ui.adapters
  replies.push({ ok: true, data: adaptersReply(ui) })
  ui.navigate('adapters')
  assert.equal(ui.locked.value, true)
  ui.navigate('inventory')
  assert.equal(ui.page.value, 'adapters')
  await settle()
  const n = requests.length
  await a.toggle('generic')
  await a.toggle('invalid')
  assert.equal(requests.length, n)
  replies.push({ ok: true, data: { ...adaptersReply(ui, 'hikvision'), snapshot: { devices: [] } } })
  const result = a.toggle('hikvision')
  assert.equal(ui.locked.value, true)
  ui.show('project')
  ui.selectAdapters()
  assert.equal(ui.modal.value, '')
  assert.equal(ui.page.value, 'adapters')
  await a.toggle('dahua')
  await result
  assert.equal(requests.length, n + 1)
  assert.deepEqual(requests.at(-1), {
    action: 'setAdapter',
    payload: { project: 4, demo: true, key: 'hikvision', enabled: false },
  })
  assert.deepEqual(
    a.profiles.map((p) => p.count),
    [0, 1, 0, 1],
  )
  assert.equal(a.filtered[0].source, 'disabled')
  assert.equal(ui.data.value.devices.length, 2)
  assert.equal('snapshot' in a.result, false)
  replies.push({ ok: true, data: adaptersReply(ui) })
  await a.toggle('hikvision')
  assert.equal(requests.at(-1).payload.enabled, true)
  assert.equal(a.filtered[0].source, 'demo')
  assert.equal(ui.locked.value, false)
})

test('项目、名单、模式或页面改变后忽略迟到的适配结果', async () => {
  for (const change of [
    (ui) => ui.data.value.project++,
    (ui) => {
      ui.data.value.demo = true
    },
    (ui) => {
      ui.data.value.devices[0].model = '修改'
    },
    (ui) => {
      ui.page.value = 'history'
    },
  ]) {
    const ui = workspace()
    ui.data.value = inventory()
    replies.push({ ok: true, data: adaptersReply(ui) })
    ui.navigate('adapters')
    change(ui)
    await settle()
    assert.equal(ui.adapters.filtered.length, 0)
    assert.equal(ui.locked.value, false)
  }
})

test('拒绝不完整、品牌范围不符或设备重复的适配结果，失败不回显原始错误', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  replies.push({ ok: false, error: '敏感路径' })
  ui.navigate('adapters')
  await settle()
  const a = ui.adapters
  assert.ok(a.error)
  assert.doesNotMatch(a.error, /敏感路径/)
  for (const change of [
    (x) => x.project++,
    (x) => {
      x.demo = true
    },
    (x) => x.rows.pop(),
    (x) => x.profiles.pop(),
    (x) => {
      x.profiles[3].enabled = false
    },
    (x) => {
      x.profiles[0].enabled = false
    },
    (x) => {
      x.profiles[0].key = 'generic'
    },
    (x) => {
      x.rows[0].source = 'other'
    },
    (x) => {
      x.rows[0].id = x.rows[1].id
    },
    (x) => {
      x.rows[0].id = 42
    },
    (x) => {
      x.rows[0].advice = null
    },
    (x) => {
      x.rows[0].key = 'other'
    },
  ]) {
    const result = adaptersReply(ui)
    change(result)
    replies.push({ ok: true, data: result })
    await a.load()
    assert.equal(a.filtered.length, 0)
    assert.ok(a.error)
  }
  replies.push({ ok: true, data: adaptersReply(ui) }, { ok: true, data: adaptersReply(ui) })
  await a.load()
  await a.toggle('dahua')
  assert.ok(a.error)
  assert.equal(a.filtered.length, 0)
  ui.data.value.devices = []
  replies.push({ ok: true, data: adaptersReply(ui) })
  await a.load()
  assert.equal(a.error, '')
  assert.equal(a.profiles.length, 4)
  assert.equal(a.filtered.length, 0)
  ui.selectAdapters()
  assert.equal(ui.page.value, 'adapters')
})

test('品牌页暂停监测，离开后恢复原定时名单', async (t) => {
  const ui = workspace()
  t.after(() => ui.monitor.stop())
  ui.data.value = inventory()
  ui.ids.value = [7]
  ui.monitor.preview()
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.confirm()
  replies.push({ ok: true, data: adaptersReply(ui) })
  ui.navigate('adapters')
  await settle()
  await ui.monitor.refresh()
  assert.equal(ui.monitor.active, true)
  assert.equal(ui.monitorPaused.value, true)
  assert.equal(requests.at(-1).action, 'adapters')
  ui.navigate('inventory')
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.refresh()
  assert.equal(requests.at(-1).action, 'refresh')
  assert.equal(ui.monitor.rounds, 2)
})

function diagnosticReply() {
  return {
    version: metadata.version,
    checks: ['system', 'runtime', 'frontend', 'webview', 'engine'].map((key) => ({
      key,
      name: '组件 ' + key,
      ok: true,
      detail: '已通过',
      advice: '',
    })),
  }
}

test('运行自检只检查本机，空台账也能打开，复查可显示失败建议', async () => {
  const ui = workspace()
  const d = ui.diagnostics
  replies.push({ ok: true, data: diagnosticReply() })
  ui.navigate('diagnostics')
  assert.deepEqual(requests.at(-1), { action: 'diagnostics', payload: {} })
  assert.equal(ui.locked.value, true)
  ui.navigate('video')
  ui.show('project')
  assert.equal(ui.page.value, 'diagnostics')
  assert.equal(ui.modal.value, '')
  await settle()
  assert.equal(d.report.checks.length, 5)
  assert.equal(d.round, 1)
  assert.equal(ui.locked.value, false)
  const report = diagnosticReply()
  Object.assign(report.checks[3], {
    ok: false,
    detail: '运行库无法加载',
    advice: '请修复 WebView2。',
  })
  replies.push({ ok: true, data: report })
  const start = requests.length
  const checking = d.load()
  assert.equal(d.report, undefined)
  await d.load()
  await d.exportReport()
  await checking
  assert.equal(requests.length, start + 1)
  assert.deepEqual(d.report, report)
  assert.equal(d.round, 2)
})

test('导出自检只发空参数，取消、失败和重新检查时清除成功提示', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.ids.value = [7]
  const d = ui.diagnostics
  replies.push(
    { ok: true, data: diagnosticReply() },
    { ok: true, data: true },
    { ok: true, data: null },
  )
  ui.navigate('diagnostics')
  await settle()
  const start = requests.length
  const exporting = d.exportReport()
  assert.equal(ui.locked.value, true)
  const duplicate = d.exportReport()
  const recheck = d.load()
  ui.navigate('inventory')
  await Promise.all([exporting, duplicate, recheck])
  assert.equal(ui.page.value, 'diagnostics')
  assert.equal(requests.length, start + 1)
  assert.deepEqual(requests.at(-1), { action: 'diagnosticsExport', payload: {} })
  assert.equal(d.exported, true)
  await d.exportReport()
  assert.equal(d.exported, false)
  assert.equal(d.error, '')
  for (const reply of [
    { ok: false, error: '敏感路径' },
    { ok: true, data: false },
    { ok: true, data: '敏感路径' },
  ]) {
    replies.push(reply)
    await d.exportReport()
    assert.equal(d.exported, false)
    assert.ok(d.error)
    assert.doesNotMatch(d.error, /敏感路径/)
    assert.ok(d.report)
  }
  replies.push({ ok: true, data: true }, { ok: true, data: diagnosticReply() })
  await d.exportReport()
  assert.equal(d.exported, true)
  assert.equal(d.error, '')
  await d.load()
  assert.equal(d.exported, false)
  assert.deepEqual(ui.ids.value, [7])
})

test('运行自检拒绝版本、顺序、键、详情或状态错误，不导出无效结果', async () => {
  const ui = workspace()
  const d = ui.diagnostics
  replies.push({ ok: false, error: '敏感路径' })
  ui.navigate('diagnostics')
  await settle()
  assert.ok(d.error)
  assert.doesNotMatch(d.error, /敏感路径/)
  for (const change of [
    (r) => {
      r.version = '0.8.0'
    },
    (r) => r.checks.pop(),
    (r) => r.checks.reverse(),
    (r) => {
      r.checks[1].key = 'system'
    },
    (r) => {
      r.checks[0].name = ' '
    },
    (r) => {
      r.checks[0].detail = null
    },
    (r) => {
      r.checks[0].ok = 1
    },
    (r) => {
      r.checks[0].ok = false
    },
    (r) => {
      r.checks[0].advice = {}
    },
    (r) => {
      r.checks[0] = null
    },
  ]) {
    const report = diagnosticReply()
    change(report)
    replies.push({ ok: true, data: report })
    await d.load()
    assert.ok(d.error)
    assert.equal(d.report, undefined)
    const n = requests.length
    await d.exportReport()
    assert.equal(requests.length, n)
  }
})

test('离开运行自检后清空结果，迟到的检查和导出响应不能覆盖新页面', async () => {
  const ui = workspace()
  const d = ui.diagnostics
  replies.push(
    { ok: true, data: diagnosticReply() },
    { ok: true, data: diagnosticReply() },
    { ok: true, data: true },
  )
  ui.navigate('diagnostics')
  ui.page.value = 'inventory'
  await settle()
  assert.equal(d.report, undefined)
  ui.navigate('diagnostics')
  await settle()
  assert.equal(d.round, 1)
  const result = d.exportReport()
  ui.page.value = 'inventory'
  await result
  assert.equal(d.report, undefined)
  assert.equal(d.exported, false)
  assert.equal(ui.locked.value, false)
  const n = requests.length
  await d.load()
  await d.exportReport()
  assert.equal(requests.length, n)
})

test('运行自检暂停监测，离开后恢复原定时名单', async (t) => {
  const ui = workspace()
  t.after(() => ui.monitor.stop())
  ui.data.value = inventory()
  ui.ids.value = [7]
  ui.monitor.preview()
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.confirm()
  replies.push({ ok: true, data: diagnosticReply() })
  ui.navigate('diagnostics')
  await settle()
  await ui.monitor.refresh()
  assert.equal(ui.monitorPaused.value, true)
  assert.deepEqual(requests.at(-1), { action: 'diagnostics', payload: {} })
  ui.navigate('inventory')
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.refresh()
  assert.equal(requests.at(-1).action, 'refresh')
  assert.equal(ui.monitor.rounds, 2)
})

const storageDefaults = { days: 30, margin: 10, diskTB: 12 }
const groupDefaults = { channels: 1, kbps: 4096, hours: 24 }
const storageToken = 'b'.repeat(32)
function storageReply(ui) {
  const { project, demo } = ui.data.value
  const { days, margin, diskTB, groups } = ui.storage.settings
  const lines = groups.map((g) => {
    const streams = g.count * g.channels
    const dailyGB = (streams * g.kbps * g.hours * 3600) / 8e6
    return { ...g, streams, dailyGB, rawTB: (dailyGB * days) / 1000 }
  })
  const sum = (key) => lines.reduce((n, line) => n + line[key], 0)
  const rawTB = sum('rawTB')
  const requiredTB = rawTB * (1 + margin / 100)
  return {
    project,
    demo,
    days,
    margin,
    diskTB,
    token: storageToken,
    groups: lines.reverse(),
    count: sum('count'),
    streams: sum('streams'),
    dailyGB: sum('dailyGB'),
    rawTB,
    requiredTB,
    disks: Math.ceil(requiredTB / diskTB),
  }
}
function beginStorage(ui) {
  const reply = { ok: true }
  replies.push(reply)
  ui.navigate('storage')
  reply.data = storageReply(ui)
}

test('录像存储按勾选优先、否则全部筛选自动估算，支持空组和同名组，空范围不请求', async () => {
  const ui = workspace()
  const n = requests.length
  ui.navigate('storage')
  await ui.storage.load()
  assert.equal(requests.length, n)
  ui.navigate('inventory')
  ui.data.value = inventory({ demo: true })
  ui.data.value.devices[0].group = ''
  ui.data.value.devices[1].group = '未分组'
  ui.data.value.devices.push(
    { ...ui.data.value.devices[0], id: 9 },
    { ...ui.data.value.devices[0], id: 10, name: '无关', model: '其他' },
  )
  ui.query.value = 'CQ-300'
  ui.ids.value = [8]
  const s = ui.storage
  beginStorage(ui)
  assert.deepEqual(requests.at(-1), {
    action: 'storage',
    payload: {
      project: 4,
      demo: true,
      ids: [8],
      ...storageDefaults,
      groups: [{ group: '未分组', count: 1, ...groupDefaults }],
    },
  })
  assert.equal(ui.locked.value, true)
  ui.navigate('history')
  ui.show('help')
  assert.equal(ui.page.value, 'storage')
  assert.equal(ui.modal.value, '')
  await settle()
  assert.equal(s.report.count, 1)
  assert.equal('token' in s.report, false)
  ui.navigate('inventory')
  ui.ids.value = []
  ui.size.value = 1
  beginStorage(ui)
  assert.deepEqual(requests.at(-1).payload.ids, [7, 8, 9])
  await settle()
  assert.deepEqual(
    s.report.groups.map((g) => [g.group, g.count]),
    [
      ['', 2],
      ['未分组', 1],
    ],
  )
  assert.equal(s.report.disks, 1)
  assert.equal(s.report.streams, 3)
})

test('录像存储逐项校验整数范围，支持统一分组参数、恢复默认和极小容量', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.data.value.devices[1].group = '西区'
  beginStorage(ui)
  await settle()
  const s = ui.storage
  const options = s.settings
  const n = requests.length
  for (const [key, low, high] of [
    ['days', 1, 365],
    ['margin', 0, 50],
    ['diskTB', 1, 100],
    ['channels', 1, 64],
    ['hours', 1, 24],
    ['kbps', 64, 65536],
  ]) {
    const obj = key in storageDefaults ? options : options.groups[0]
    for (const value of [low - 1, high + 1, low + 0.5, '', String(low), NaN]) {
      obj[key] = value
      assert.ok(s.invalid)
      assert.equal(s.report, undefined)
      await s.load()
      await s.exportReport()
    }
    obj[key] = high
    assert.equal(s.invalid, '')
    obj[key] = low
    assert.equal(s.invalid, '')
  }
  assert.equal(requests.length, n)
  s.applyFirst()
  assert.deepEqual(options.groups[1], { group: '西区', count: 1, channels: 1, hours: 1, kbps: 64 })
  s.preset(42)
  assert.equal(options.groups[1].kbps, 64)
  for (const kbps of [2048, 4096, 8192]) {
    s.preset(kbps)
    assert.deepEqual(
      options.groups.map((g) => [g.kbps, g.hours]),
      [
        [kbps, 1],
        [kbps, 1],
      ],
    )
  }
  options.groups[0].kbps = 64
  s.applyFirst()
  replies.push({ ok: true, data: storageReply(ui) })
  await s.load()
  assert.equal(s.report.disks, 1)
  assert.ok(s.report.rawTB > 0 && s.report.rawTB < 0.001)
  s.reset()
  assert.equal(s.report, undefined)
  assert.deepEqual(options, {
    ...storageDefaults,
    groups: ['东区', '西区'].map((group) => ({ group, count: 1, ...groupDefaults })),
  })
})

test('录像存储参数一经编辑立即作废，导出仅传当次凭据且可取消，导出数量不符须重新计算', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  beginStorage(ui)
  await settle()
  const s = ui.storage
  const n = requests.length
  s.settings.days = 45
  s.settings.days = 30
  await s.exportReport()
  assert.equal(requests.length, n)
  s.settings.groups[0].hours = 12
  replies.push(
    { ok: true, data: storageReply(ui) },
    { ok: true, data: null },
    { ok: true, data: 2 },
    { ok: true, data: 1 },
  )
  const pending = s.load()
  await Promise.all([s.load(), s.exportReport(), pending])
  assert.equal(requests.length, n + 1)
  assert.equal(requests.at(-1).payload.groups[0].hours, 12)
  const saving = s.exportReport()
  ui.navigate('inventory')
  assert.equal(ui.page.value, 'storage')
  await Promise.all([s.exportReport(), s.load(), saving])
  assert.equal(requests.length, n + 2)
  assert.deepEqual(requests.at(-1), {
    action: 'storageExport',
    payload: { project: 4, demo: false, token: storageToken },
  })
  assert.equal(s.exported, false)
  assert.ok(s.report)
  await s.exportReport()
  assert.equal(s.exported, true)
  await s.exportReport()
  assert.equal(s.report, undefined)
  assert.ok(s.error)
  assert.equal(s.exported, false)
})

test('录像存储丢弃范围、分组、参数、项目、模式或页面变化后的迟到结果', async () => {
  for (const change of [
    (ui) => ui.data.value.project++,
    (ui) => {
      ui.data.value.demo = true
    },
    (ui) => {
      ui.ids.value = [7]
    },
    (ui) => {
      ui.data.value.devices[0].group = '北区'
    },
    (ui) => ui.storage.settings.days++,
    (ui) => ui.storage.settings.groups[0].channels++,
    (ui) => {
      ui.page.value = 'inventory'
    },
  ]) {
    const ui = workspace()
    ui.data.value = inventory()
    beginStorage(ui)
    change(ui)
    await settle()
    assert.equal(ui.storage.report, undefined)
    assert.equal(ui.locked.value, false)
    const n = requests.length
    await ui.storage.exportReport()
    assert.equal(requests.length, n)
  }
})

test('录像存储拒绝凭据、分组、范围、容量或盘数错误，失败不回显敏感内容', async () => {
  const ui = workspace()
  ui.data.value = inventory()
  ui.data.value.devices[1].group = '西区'
  const s = ui.storage
  replies.push({ ok: false, error: '敏感路径' })
  ui.navigate('storage')
  await settle()
  assert.ok(s.error)
  assert.doesNotMatch(s.error, /敏感路径/)
  for (const change of [
    (r) => r.project++,
    (r) => {
      r.demo = true
    },
    (r) => {
      r.token = '错误'
    },
    (r) => r.days++,
    (r) => r.diskTB++,
    (r) => r.margin++,
    (r) => r.groups.pop(),
    (r) => {
      r.groups[1].group = r.groups[0].group
    },
    (r) => r.groups[1].count++,
    (r) => r.groups[0].hours--,
    (r) => r.groups[1].streams++,
    (r) => {
      r.groups[1].dailyGB = null
    },
    (r) => r.count++,
    (r) => r.streams++,
    (r) => {
      r.disks = 1.5
    },
    (r) => {
      r.rawTB = -1
    },
    (r) => {
      r.requiredTB = NaN
    },
    (r) => r.groups[0].dailyGB++,
    (r) => r.groups[0].rawTB++,
    (r) => r.requiredTB++,
  ]) {
    const data = storageReply(ui)
    change(data)
    replies.push({ ok: true, data })
    await s.load()
    assert.equal(s.report, undefined)
    assert.ok(s.error)
  }
  replies.push({ ok: true, data: storageReply(ui) }, { ok: false, error: '敏感路径' })
  await s.load()
  await s.exportReport()
  assert.equal(s.report, undefined)
  assert.ok(s.error)
  assert.doesNotMatch(s.error, /敏感路径/)
})

test('录像存储暂停监测，离开恢复固定名单并清掉参数和导出资格', async (t) => {
  const ui = workspace()
  t.after(() => ui.monitor.stop())
  ui.data.value = inventory()
  ui.ids.value = [7]
  ui.monitor.preview()
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.confirm()
  beginStorage(ui)
  await settle()
  await ui.monitor.refresh()
  assert.equal(ui.monitorPaused.value, true)
  assert.equal(requests.at(-1).action, 'storage')
  ui.storage.settings.days = 55
  ui.navigate('inventory')
  replies.push({ ok: true, data: inventory() })
  await ui.monitor.refresh()
  assert.equal(requests.at(-1).action, 'refresh')
  assert.equal(ui.monitor.rounds, 2)
  beginStorage(ui)
  await settle()
  assert.equal(ui.storage.settings.days, 30)
  replies.push({ ok: true, data: 1 })
  const result = ui.storage.exportReport()
  ui.page.value = 'inventory'
  await result
  assert.equal(ui.storage.exported, false)
  assert.equal(ui.storage.report, undefined)
})
