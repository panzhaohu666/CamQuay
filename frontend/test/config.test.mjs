import test from 'node:test'
import assert from 'node:assert/strict'
import { ref, computed, effectScope } from 'vue'
import { useConfig } from '../src/config.ts'

function response(status, id = 1) {
  return {
    status,
    before: '前值',
    after: '新值',
    detail: '测试结果',
    ...(status === 'ready' ? { ticket: String(id).padStart(32, '0') } : {}),
  }
}
function setup(t, { count = 3, demo = true, reply } = {}) {
  const data = ref({
    project: 4,
    demo,
    devices: Array.from({ length: count }, (_, i) => ({
      id: i + 1,
      name: '东门 ' + (i + 1),
      ip: '192.0.2.' + (i + 1),
      port: 443,
      https: true,
    })),
  })
  const chosen = ref(data.value.devices.map((d) => d.id))
  const selected = computed(() => data.value.devices.filter((row) => chosen.value.includes(row.id)))
  const calls = [],
    locks = []
  const scope = effectScope()
  t.after(() => scope.stop())
  const ui = scope.run(() =>
    useConfig(
      data,
      selected,
      async (action, payload) => {
        calls.push({ action, payload })
        return reply
          ? reply(action, payload)
          : response(action === 'configInspect' ? 'ready' : 'verified', payload.device)
      },
      (busy) => locks.push(busy),
    ),
  )
  return { ui, calls, locks, data, chosen, scope }
}

test('逐台预检台账名，二次确认后才使用各自的票据，已执行不可重发', async (t) => {
  const { ui, calls, locks } = setup(t)
  await ui.confirm()
  assert.equal(calls.length, 0)
  await ui.inspect()
  assert.deepEqual(
    calls.map((c) => c.action),
    ['configInspect', 'configInspect', 'configInspect'],
  )
  assert.deepEqual(calls[1].payload, {
    project: 4,
    demo: true,
    device: 2,
    ip: '192.0.2.2',
    port: 443,
    https: true,
    confirmed: true,
    kind: 'name',
    value: '东门 2',
  })
  assert.equal(ui.canApply, true)
  ui.review()
  ui.cancel()
  await ui.confirm()
  assert.equal(calls.length, 3)
  ui.review()
  await ui.confirm()
  assert.deepEqual(
    calls.slice(3).map((c) => c.payload.ticket),
    [
      '00000000000000000000000000000001',
      '00000000000000000000000000000002',
      '00000000000000000000000000000003',
    ],
  )
  assert.equal(ui.verified, true)
  ui.review()
  await ui.confirm()
  assert.equal(calls.length, 6)
  assert.equal(locks.at(-1), false)
})

test('正式项目限 HTTPS，预检和最终写入均要求明确确认', async (t) => {
  const { ui, calls, data } = setup(t, { demo: false, count: 1 })
  await ui.inspect()
  assert.equal(calls.length, 0)
  data.value.devices[0].https = false
  ui.authorized = true
  await ui.inspect()
  assert.equal(calls.length, 0)
  data.value.devices[0].https = true
  ui.authorized = true
  await ui.inspect()
  ui.review()
  await ui.confirm()
  assert.equal(calls.length, 1)
  ui.accepted = true
  await ui.confirm()
  assert.equal(calls[1].action, 'configApply')
})

test('拒绝空名单、超限名单及不合规参数，允许边界值和 UTC', async (t) => {
  for (const count of [0, 21]) {
    const { ui, calls } = setup(t, { count })
    await ui.inspect()
    assert.equal(calls.length, 0)
  }
  const { ui, calls } = setup(t, { count: 1 })
  ui.kind = 'osd'
  for (const s of [' ', 'a\nb', '南'.repeat(65)]) {
    ui.osd = s
    await ui.inspect()
    assert.equal(calls.length, 0)
  }
  ui.osd = '南'.repeat(64)
  await ui.inspect()
  assert.equal(calls[0].payload.value, ui.osd)
  ui.kind = 'bitrate'
  for (const b of ['0', '063', '63', '6e2', '65.4', '65537']) {
    ui.bitrate = b
    await ui.inspect()
    assert.equal(calls.length, 1)
  }
  for (const b of ['64', '65536']) {
    ui.bitrate = b
    await ui.inspect()
  }
  ui.kind = 'time'
  await ui.inspect()
  assert.deepEqual(
    calls.slice(1).map((c) => c.payload.value),
    ['64', '65536', 'utc'],
  )
})

test('设备名称和 OSD 禁止控制、格式和换行字符，叠加值去除首尾空格后按码点限长', async (t) => {
  const { ui, data, calls } = setup(t, { count: 1 })
  for (const char of ['\t', '\u200d', '\u202e', '\u2028', '\u2029', '\ufeff']) {
    ui.kind = 'name'
    data.value.devices[0].name = char + '东门'
    await ui.inspect()
    ui.kind = 'osd'
    ui.osd = char + '东门'
    await ui.inspect()
  }
  assert.equal(calls.length, 0)
  data.value.devices[0].name = '东门'
  ui.osd = '  ' + '𠮷'.repeat(64) + '  '
  await ui.inspect()
  ui.review()
  await ui.confirm()
  assert.deepEqual(
    calls.map((call) => call.payload.value),
    ['𠮷'.repeat(64), '𠮷'.repeat(64)],
  )
})

test('任一参数、名单、地址、模式或项目变更时撤销已打开的执行确认', async (t) => {
  for (const change of [
    ({ ui }) => (ui.osd = '新内容'),
    ({ chosen }) => chosen.value.pop(),
    ({ data }) => (data.value.devices[0].ip = '192.0.2.99'),
    ({ data }) => data.value.project++,
    ({ data }) => (data.value.demo = false),
  ]) {
    const fixture = setup(t)
    const { ui, calls } = fixture
    ui.kind = 'osd'
    ui.osd = '入口'
    await ui.inspect()
    ui.review()
    change(fixture)
    await ui.confirm()
    assert.equal(ui.reviewing, false)
    assert.equal(ui.canApply, false)
    assert.equal(calls.length, 3)
  }
})

test('超过五分钟即使确认框已打开也必须重新预检', async (t) => {
  t.mock.timers.enable({ apis: ['Date', 'setTimeout'] })
  const { ui, calls } = setup(t)
  await ui.inspect()
  ui.review()
  t.mock.timers.tick(300001)
  await ui.confirm()
  assert.equal(ui.canApply, false)
  assert.equal(calls.length, 3)
})

test('无需变更的设备不会写入，执行中取消、失败或结果未知会停止后续', async (t) => {
  for (const state of [null, 'failed', 'uncertain']) {
    const { ui, calls } = setup(t, {
      count: 4,
      reply: (a, p) => {
        if (a === 'configInspect') return response(p.device === 2 ? 'unchanged' : 'ready', p.device)
        return p.device === 1 ? response('verified') : state && response(state)
      },
    })
    await ui.inspect()
    ui.review()
    await ui.confirm()
    assert.deepEqual(
      calls.slice(4).map((c) => c.payload.device),
      [1, 3],
    )
    assert.equal(ui.verified, false)
    assert.equal(ui.rows[0].status, 'verified')
    assert.equal(ui.canApply, false)
  }
})

test('取消预检、拒绝请求和缺票据不允许写入，不显示未知异常原文', async (t) => {
  for (const reply of [
    () => null,
    () => {
      throw new Error('私密信息')
    },
    () => ({ ...response('ready'), ticket: '' }),
    () => ({ ...response('ready'), ticket: 'bad' }),
    () => undefined,
  ]) {
    const { ui, calls } = setup(t, { reply })
    await ui.inspect()
    assert.equal(ui.canApply, false)
    assert.ok(calls.every((c) => c.action === 'configInspect'))
    assert.doesNotMatch(JSON.stringify(ui.rows), /私密信息/)
  }
})

test('预检按串行执行，不接受重入，用户停止后只完成在途请求', async (t) => {
  let resolve
  const { ui, calls, locks } = setup(t, { reply: () => new Promise((r) => (resolve = r)) })
  const pending = ui.inspect()
  await ui.inspect()
  assert.deepEqual(locks, [true])
  assert.equal(calls.length, 1)
  ui.stop()
  resolve(response('ready'))
  await pending
  assert.equal(calls.length, 1)
  assert.equal(ui.canApply, false)
  assert.deepEqual(locks, [true, false])
})

test('项目切换和页面卸载后丢弃在途请求，不发送后续设备', async (t) => {
  for (const leave of [(f) => f.scope.stop(), (f) => f.data.value.project++]) {
    let resolve
    const f = setup(t, { reply: () => new Promise((r) => (resolve = r)) })
    const pending = f.ui.inspect()
    leave(f)
    resolve(response('ready'))
    await pending
    assert.equal(f.calls.length, 1)
    assert.equal(f.ui.canApply, false)
    assert.ok(f.ui.rows.every((row) => row.status !== 'ready'))
  }
})

test('卸载处于确认步骤的页面会撤销执行并解除工作区互斥', async (t) => {
  const { ui, calls, scope, locks } = setup(t)
  await ui.inspect()
  ui.review()
  scope.stop()
  await ui.confirm()
  assert.equal(locks.at(-1), false)
  assert.equal(calls.length, 3)
})

test('NTP 模式的预检失败停止后续，不允许应用先前已预检的设备', async (t) => {
  const { ui, calls } = setup(t, {
    reply: (_, p) =>
      p.device === 2 ? { ...response('failed'), detail: 'NTP 模式' } : response('ready', p.device),
  })
  ui.kind = 'time'
  await ui.inspect()
  ui.review()
  await ui.confirm()
  assert.equal(calls.length, 2)
  assert.equal(ui.rows[1].detail, 'NTP 模式')
  assert.equal(ui.canApply, false)
  assert.equal(ui.rows[2].status, 'skipped')
})
