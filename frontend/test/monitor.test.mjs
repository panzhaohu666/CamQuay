import test from 'node:test'
import assert from 'node:assert/strict'
import { computed, ref } from 'vue'
import * as monitorModule from '../src/monitor.ts'

function setup(t, count = 2) {
  t.mock.timers.enable({ apis: ['Date', 'setInterval'] })
  const data = ref({
    project: 8,
    demo: true,
    projects: [{ id: 8, name: '测试' }],
    devices: Array.from({ length: count }, (_, i) => ({
      id: i + 1,
      name: '南门' + (i + 1),
      ip: '192.0.2.' + (i + 2),
      port: 443,
      https: true,
      status: i === 0 ? 'online' : 'unknown',
      checked: '',
      detail: '',
    })),
  })
  const selected = ref([...data.value.devices])
  const blocked = ref(false)
  const calls = []
  // Hold each reply until the test releases it, as a real long-running check would.
  function ask(action, payload, progress) {
    return new Promise((resolve, reject) => {
      calls.push({ action, payload, progress, resolve, reject })
    })
  }
  const monitor = monitorModule.useMonitor(
    data,
    computed(() => selected.value),
    () => blocked.value,
    (s) => (data.value = s),
    ask,
  )
  t.after(() => monitor.reset())
  const result = (statuses = ['online', 'online']) => ({
    ...data.value,
    devices: data.value.devices.map((row, i) => ({
      ...row,
      status: statuses[i],
      checked: '2026-12-24 13:02:03',
      detail: '示例',
    })),
  })
  return { data, selected, blocked, monitor, calls, result }
}
const settle = () => new Promise((r) => setImmediate(r))

test('台账勾选与项目模式在候选视图中实时更新', (t) => {
  const { monitor, selected, data } = setup(t)
  selected.value = [data.value.devices[1]]
  assert.equal(monitor.current.length, 1)
  assert.equal(monitor.current[0].name, '南门2')
  data.value.demo = false
  assert.equal(monitor.demo, false)
  data.value.projects[0].name = '新项目'
  assert.equal(monitor.projectName, '新项目')
})

test('手动预览和确认前不访问设备，取消预览不启动', async (t) => {
  const { monitor, calls } = setup(t)
  t.mock.timers.tick(120000)
  await monitor.confirm()
  monitor.preview()
  assert.equal(monitor.draft.length, 2)
  monitor.cancel()
  await monitor.confirm()
  assert.equal(monitor.active, false)
  assert.equal(calls.length, 0)
})

test('名单按确认时的连接固定，不重叠且按轮次结束时间倒计时', async (t) => {
  const { monitor, selected, calls, result } = setup(t)
  monitor.interval = 30
  monitor.preview()
  const first = monitor.confirm()
  assert.equal(monitor.running, true)
  assert.equal(calls[0].action, 'refresh')
  assert.deepEqual(calls[0].payload, {
    project: 8,
    demo: true,
    confirmed: true,
    targets: [
      { id: 1, ip: '192.0.2.2', port: 443, https: true },
      { id: 2, ip: '192.0.2.3', port: 443, https: true },
    ],
  })
  calls[0].progress({ done: 1, total: 2, name: '南门1' })
  assert.equal(monitor.done, 1)
  selected.value = []
  t.mock.timers.tick(65000)
  await monitor.refresh()
  assert.equal(calls.length, 1)
  calls[0].resolve(result(['offline', 'online']))
  await first
  assert.equal(monitor.changes.length, 1)
  assert.equal(monitor.changes[0].before, 'online')
  assert.equal(monitor.changes[0].after, 'offline')
  assert.equal(monitor.rounds, 1)
  t.mock.timers.tick(29000)
  assert.equal(monitor.remaining, 1)
  assert.equal(calls.length, 1)
  t.mock.timers.tick(1000)
  assert.deepEqual(calls[1].payload, calls[0].payload)
  calls[1].resolve(result(['offline', 'online']))
  await settle()
  assert.equal(monitor.changes.length, 1)
  assert.equal(monitor.rounds, 2)
  monitor.stop()
  t.mock.timers.tick(90000)
  assert.equal(calls.length, 2)
})

test('后台工作未结束则推迟刷新，停止后当前轮可以结束但不再调度', async (t) => {
  const { monitor, blocked, calls, result } = setup(t)
  monitor.preview()
  const first = monitor.confirm()
  calls[0].resolve(result())
  await first
  blocked.value = true
  t.mock.timers.tick(180000)
  assert.equal(calls.length, 1)
  blocked.value = false
  t.mock.timers.tick(1000)
  assert.equal(calls.length, 2)
  monitor.stop()
  assert.equal(monitor.active, false)
  assert.equal(monitor.running, true)
  calls[1].resolve(result(['online', 'offline']))
  await settle()
  assert.equal(monitor.running, false)
  assert.equal(monitor.rounds, 2)
  assert.equal(monitor.changes[0].id, 2)
  t.mock.timers.tick(300000)
  assert.equal(calls.length, 2)
})

test('切换项目或演示模式清空监测记录，丢弃旧项目在途回复', async (t) => {
  const { data, monitor, calls, result } = setup(t)
  monitor.preview()
  const first = monitor.confirm()
  const stale = result(['offline', 'error'])
  data.value = { ...data.value, project: 10 }
  calls[0].resolve(stale)
  await first
  assert.equal(data.value.project, 10)
  assert.equal(monitor.active, false)
  assert.equal(monitor.rounds, 0)
  assert.equal(monitor.changes.length, 0)
  monitor.preview()
  const next = monitor.confirm()
  calls[1].resolve(result(['offline', 'error']))
  await next
  assert.equal(monitor.changes.length, 1)
  data.value.demo = false
  assert.equal(monitor.changes.length, 0)
  assert.equal(monitor.active, false)
})

test('连接参数在确认前或刷新期间发生变化须重新核对', async (t) => {
  const { data, monitor, calls, result } = setup(t)
  monitor.preview()
  data.value.devices[0].port = 8443
  await monitor.confirm()
  assert.equal(calls.length, 0)
  monitor.preview()
  const first = monitor.confirm()
  calls[0].resolve(result())
  await first
  data.value.devices[0].https = false
  t.mock.timers.tick(120000)
  assert.equal(monitor.active, false)
  assert.ok(monitor.error)
  assert.equal(calls.length, 1)
})

test('不接受超过 100 台、未选设备、重复和非本项目名单', async (t) => {
  const { monitor, calls, selected } = setup(t, 101)
  const row = selected.value[0]
  for (const list of [selected.value, [], [row, row], [{ ...row, id: 102 }]]) {
    selected.value = list
    monitor.preview()
    await monitor.confirm()
    assert.equal(calls.length, 0)
    assert.equal(monitor.active, false)
  }
})

test('手动刷新失败暂停后续轮次，保留最后成功结果', async (t) => {
  const { monitor, calls, result } = setup(t)
  monitor.preview()
  const first = monitor.confirm()
  calls[0].resolve(result())
  await first
  const next = monitor.refresh()
  calls[1].reject(new Error('读取失败'))
  await next
  assert.equal(monitor.active, false)
  assert.equal(monitor.running, false)
  assert.equal(monitor.rounds, 1)
  assert.match(monitor.error, /读取失败/)
  t.mock.timers.tick(320000)
  assert.equal(calls.length, 2)
})
