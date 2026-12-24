import test from 'node:test'
import assert from 'node:assert/strict'
import { ref, nextTick } from 'vue'
import { usePreview } from '../src/preview.ts'

function setup(
  demo = false,
  selected = [],
  openResult = async () => ({ session: 11, hasSub: true }),
) {
  const devices = Array.from({ length: 6 }, (_, i) => ({
    id: i + 1,
    name: '入口' + i,
    ip: '192.0.2.' + (i + 11),
    port: 443,
    https: true,
  }))
  const data = ref({ project: 2, demo, devices })
  const calls = []
  const ui = usePreview(
    data,
    selected.map((i) => devices[i]),
    async (action, payload) => {
      calls.push({ action, payload })
      if (action === 'previewOpen') return openResult()
      return true
    },
  )
  return { ui, data, calls }
}

test('演示四路可切换主辅，单画面保留选中一路，离开后停止且无网络请求', async () => {
  const { ui, calls } = setup(true)
  assert.equal(ui.quad, true)
  assert.deepEqual(
    ui.slots.map((s) => s.device),
    [1, 2, 3, 4],
  )
  assert.equal(ui.slots.filter((s) => s.playing).length, 4)
  ui.active = 2
  ui.switchStream()
  assert.equal(ui.slots[2].sub, true)
  ui.layout(false)
  assert.equal(ui.current.device, 3)
  assert.equal(ui.current.sub, true)
  assert.equal(ui.slots.filter((s) => s.playing).length, 1)
  ui.stopAll()
  assert.equal(
    ui.slots.some((s) => s.playing),
    false,
  )
  assert.equal(calls.length, 0)
})

test('正式台账不自动播放，仅在明确操作后打开所选 HTTPS 设备，变更设备后释放', async () => {
  const { ui, data, calls } = setup(false, [2])
  assert.equal(ui.quad, false)
  assert.equal(ui.current.device, 3)
  assert.equal(calls.length, 0)
  await ui.play()
  assert.deepEqual(calls[0], {
    action: 'previewOpen',
    payload: {
      demo: false,
      project: 2,
      device: 3,
      ip: '192.0.2.13',
      port: 443,
      https: true,
      confirmed: true,
    },
  })
  assert.equal(ui.current.playing, true)
  ui.choose(5)
  assert.deepEqual(calls[1], { action: 'previewClose', payload: { session: 11 } })
  assert.equal(ui.current.playing, false)
  data.value.devices[4].https = false
  await ui.play()
  assert.match(ui.current.error, /HTTPS/)
  assert.equal(calls.length, 2)
})

test('取消原生授权、没有辅路径以及错误响应均不启动额外连接', async () => {
  const { ui, calls } = setup(false, [1], async () => null)
  await ui.play()
  assert.equal(ui.current.playing, false)
  assert.equal(ui.current.error, '')
  assert.equal(calls.length, 1)
  const other = setup(false, [0], async () => ({ session: 9, hasSub: false }))
  await other.ui.play()
  other.ui.switchStream()
  assert.equal(other.ui.current.sub, false)
  assert.equal(other.calls.length, 1)
  const failed = setup(false, [3], async () => {
    throw new Error('连接超时')
  })
  await failed.ui.play()
  assert.equal(failed.ui.current.error, '连接超时')
  assert.equal(failed.ui.current.playing, false)
})

test('切换项目时丢弃迟到的授权结果，关闭对应会话', async () => {
  let reply
  const { ui, calls, data } = setup(false, [0], () => new Promise((resolve) => (reply = resolve)))
  const pending = ui.play()
  data.value = { ...data.value, project: 3 }
  reply({ session: 15, hasSub: false })
  await pending
  assert.equal(ui.current.playing, false)
  assert.deepEqual(calls.at(-1), { action: 'previewClose', payload: { session: 15 } })
})

test('更新状态不重连，监看的端口发生变化则停止', async () => {
  const { ui, calls, data } = setup(false, [0])
  await ui.play()
  data.value.devices[0].status = 'offline'
  await nextTick()
  assert.equal(ui.current.playing, true)
  data.value.devices[0].port = 8443
  await nextTick()
  assert.equal(ui.current.playing, false)
  assert.equal(calls.at(-1).action, 'previewClose')
})
