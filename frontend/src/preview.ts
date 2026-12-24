import { getCurrentScope, onScopeDispose, reactive, watch, type Ref } from 'vue'
import type { ask } from './bridge.ts'
import type { Device, Snapshot } from './inventory.ts'

type Opened = { session: number; hasSub: boolean }

export function usePreview(data: Readonly<Ref<Snapshot>>, selected: Device[], request: typeof ask) {
  const initial = selected.length ? selected : data.value.demo ? data.value.devices : []
  const state = reactive({
    quad: initial.length !== 1,
    active: 0,
    slots: Array.from({ length: 4 }, (_, i) => ({
      device: initial[i]?.id || 0,
      playing: !!initial[i] && data.value.demo,
      pending: false,
      session: 0,
      sub: false,
      hasSub: data.value.demo,
      revision: 0,
      ready: false,
      error: '',
    })),
    get current() {
      return this.slots[this.active]
    },
  })
  function release(session: number) {
    if (session)
      void request('previewClose', { session }).catch(() => {
        state.current.error = '预览连接未能正常关闭，请退出并重新启动镜港。'
      })
  }
  function stop(index: number, reason = '') {
    const slot = state.slots[index]
    release(slot.session)
    slot.revision++
    slot.session = 0
    slot.ready = slot.pending = slot.playing = slot.sub = false
    slot.hasSub = data.value.demo
    slot.error = reason
  }
  function stopAll() {
    state.slots.forEach((_, i) => stop(i))
  }
  function choose(id: number) {
    stop(state.active)
    state.current.device = id
    if (id && data.value.demo) state.current.playing = true
  }
  function layout(quad: boolean) {
    if (!quad)
      state.slots.forEach((_, i) => {
        if (i !== state.active) stop(i)
      })
    state.quad = quad
  }
  async function play() {
    const slot = state.current
    const device = data.value.devices.find((d) => d.id === slot.device)
    if (!device || slot.pending || slot.playing) return
    slot.error = ''
    if (data.value.demo) {
      slot.playing = true
      return
    }
    if (!device.https) {
      slot.error = '仅支持 HTTPS 设备。请先在台账核对协议和端口。'
      return
    }
    slot.pending = true
    const revision = ++slot.revision
    try {
      const result = await request<Opened | null>('previewOpen', {
        project: data.value.project,
        device: device.id,
        demo: false,
        ip: device.ip,
        port: device.port,
        https: true,
        confirmed: true,
      })
      if (!result) return
      if (revision !== slot.revision) return release(result.session)
      slot.session = result.session
      slot.hasSub = result.hasSub
      slot.playing = true
    } catch (e) {
      if (revision === slot.revision) slot.error = e instanceof Error ? e.message : '打开预览失败。'
    } finally {
      if (revision === slot.revision) slot.pending = false
    }
  }
  function switchStream() {
    const slot = state.current
    if (!slot.playing || !slot.hasSub || (!slot.ready && !data.value.demo)) return
    slot.sub = !slot.sub
    slot.ready = false
    slot.revision++
  }
  watch([() => data.value.project, () => data.value.demo], stopAll, { flush: 'sync' })
  for (const [i, slot] of state.slots.entries()) {
    watch(
      () => {
        const row = data.value.devices.find((d) => d.id === slot.device)
        return row && [row.id, row.ip, row.port, row.https].join(' ')
      },
      (next, prev) => {
        if (prev && (slot.playing || slot.pending)) stop(i, '设备连接已改变，请重新选择。')
        if (!next) slot.device = 0
      },
      { flush: 'sync' },
    )
  }
  if (getCurrentScope()) onScopeDispose(stopAll)
  return Object.assign(state, { play, choose, stop, stopAll, layout, switchStream })
}
