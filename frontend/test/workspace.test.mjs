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
