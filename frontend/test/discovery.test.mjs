import test from 'node:test'
import assert from 'node:assert/strict'
import { ref } from 'vue'
import * as discovery from '../src/discovery.ts'

const adapters = [
  { name: '测试网卡一', ip: '192.0.2.1', prefix: 24 },
  { name: '测试网卡二', ip: '198.51.100.1', prefix: 24 },
]
const candidates = [
  { ip: '192.0.2.11', port: 80, https: false },
  { ip: '192.0.2.28', port: 8443, https: true },
]

function fixture({ demo = false, list = adapters, discover = () => candidates } = {}) {
  assert.equal(typeof discovery.useDiscovery, 'function')
  const snapshot = ref({ demo, project: 7, devices: [{ ip: '192.0.2.11', name: '东门' }] })
  const calls = []
  const busy = []
  const ui = discovery.useDiscovery(
    snapshot,
    async (action, payload) => {
      calls.push({ action, payload })
      return action === 'interfaces' ? list : discover()
    },
    (flag) => busy.push(flag),
  )
  return { ui, calls, busy, snapshot }
}
test('正式项目需要选择有效网卡并逐次确认，不能自动查询设备', async () => {
  const { ui, calls, busy } = fixture()
  await ui.load()
  assert.equal(ui.ip, '')
  await ui.start()
  ui.ip = '192.0.2.2'
  ui.confirmed = true
  await ui.start()
  ui.ip = adapters[0].ip
  assert.equal(ui.confirmed, false)
  await ui.start()
  assert.deepEqual(calls, [{ action: 'interfaces', payload: { demo: false } }])
  ui.confirmed = true
  await ui.start()
  assert.deepEqual(calls[1], {
    action: 'discover',
    payload: {
      demo: false,
      project: 7,
      confirmed: true,
      mode: 'probe',
      ip: '192.0.2.1',
      prefix: 24,
    },
  })
  await ui.start()
  assert.equal(calls.length, 2)
  assert.deepEqual(busy, [true, false, true, false])
})

test('演示默认第一张网卡，候选仅预览，不信任额外字段或覆盖既有条目', async () => {
  const { ui, calls, snapshot } = fixture({
    demo: true,
    discover: () => [candidates[0], { ...candidates[1], id: 44, name: '不应导入' }],
  })
  await ui.load()
  assert.equal(ui.ip, adapters[0].ip)
  ui.confirmed = true
  await ui.start()
  assert.equal(calls[1].payload.demo, true)
  assert.equal(ui.rows.length, 2)
  assert.equal(ui.rows[0].existing, '东门')
  assert.deepEqual(ui.rows[1].target, candidates[1])
  assert.equal(snapshot.value.devices.length, 1)
  assert.equal(calls.length, 2)
  snapshot.value.devices.push({ ...candidates[1], name: '西门' })
  assert.equal(ui.rows[1].existing, '西门')
})

test('切换模式和刷新网卡会撤销确认、清除旧结果，接收公告仅使用所选网卡', async () => {
  const { ui, calls } = fixture({ demo: true, discover: () => [] })
  await ui.load()
  ui.ip = adapters[1].ip
  ui.confirmed = true
  ui.mode = 'hello'
  assert.equal(ui.confirmed, false)
  ui.confirmed = true
  await ui.start()
  assert.equal(ui.complete, true)
  assert.equal(ui.rows.length, 0)
  assert.equal(calls[1].payload.mode, 'hello')
  assert.equal(calls[1].payload.ip, '198.51.100.1')
  ui.confirmed = true
  await ui.load()
  assert.equal(ui.complete, false)
  assert.equal(ui.confirmed, false)
})

test('没有网卡和后端请求失败时不保留旧结果，允许重试', async () => {
  const empty = fixture({ demo: true, list: [] })
  await empty.ui.load()
  empty.ui.confirmed = true
  await empty.ui.start()
  assert.equal(empty.calls.length, 1)
  let first = true
  const { ui } = fixture({
    demo: true,
    discover: () => {
      if (!first) throw new Error('网卡已断开')
      first = false
      return candidates
    },
  })
  await ui.load()
  ui.confirmed = true
  await ui.start()
  assert.equal(ui.rows.length, 2)
  ui.confirmed = true
  await ui.start()
  assert.equal(ui.error, '网卡已断开')
  assert.equal(ui.rows.length, 0)
  assert.equal(ui.busy, false)
  assert.equal(ui.complete, false)
})

test('拒绝重入，忽略切换项目后的迟到回复', async () => {
  let finish
  const { ui, calls, snapshot } = fixture({
    demo: true,
    discover: () =>
      new Promise((resolve) => {
        finish = resolve
      }),
  })
  await ui.load()
  ui.confirmed = true
  const first = ui.start()
  assert.equal(ui.busy, true)
  await ui.start()
  assert.equal(calls.length, 2)
  snapshot.value = { demo: false, project: 2, devices: [] }
  finish(candidates)
  await first
  assert.equal(ui.rows.length, 0)
  assert.equal(ui.complete, false)
  assert.equal(ui.confirmed, false)
})

test('等待超时后解除忙碌状态，迟到回复不覆盖状态', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] })
  let finish
  const { ui, busy } = fixture({
    demo: true,
    discover: () =>
      new Promise((resolve) => {
        finish = resolve
      }),
  })
  await ui.load()
  ui.confirmed = true
  const pending = ui.start()
  t.mock.timers.tick(30000)
  await pending
  finish(candidates)
  await Promise.resolve()
  assert.match(ui.error, /超时/)
  assert.equal(ui.rows.length, 0)
  assert.equal(ui.busy, false)
  assert.deepEqual(busy, [true, false, true, false])
})
