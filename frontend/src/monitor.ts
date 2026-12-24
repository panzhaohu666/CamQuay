import { getCurrentScope, onScopeDispose, reactive, watch, type ComputedRef, type Ref } from 'vue'
import type { ask } from './bridge.ts'
import type { Device, Snapshot, Status } from './inventory.ts'

type Change = Pick<Device, 'id' | 'name' | 'ip' | 'detail'> & {
  before: Status
  after: Status
  time: string
}
type Target = Pick<Device, 'id' | 'ip' | 'port' | 'https'>
function endpoint({ id, ip, port, https }: Target) {
  return { id, ip, port, https }
}
function resolveTargets(snapshot: Snapshot, targets: Target[]) {
  const devices = new Map(snapshot.devices.map((d) => [d.id, d]))
  const resolved: Device[] = []
  for (const target of targets) {
    const row = devices.get(target.id)
    if (!row || row.ip !== target.ip || row.https !== target.https || row.port !== target.port)
      return null
    resolved.push(row)
    devices.delete(target.id)
  }
  return resolved
}

export function useMonitor(
  data: Ref<Snapshot>,
  selected: ComputedRef<Device[]>,
  blocked: () => boolean,
  apply: (snapshot: Snapshot) => void,
  request: typeof ask,
) {
  const state = reactive({
    get current() {
      return selected.value
    },
    get projectName() {
      return data.value.projects.find((p) => p.id === data.value.project)?.name || ''
    },
    get demo() {
      return data.value.demo
    },
    active: false,
    running: false,
    interval: 60,
    remaining: 0,
    rounds: 0,
    done: 0,
    error: '',
    draft: [] as Device[],
    rows: [] as Device[],
    changes: [] as Change[],
  })
  let generation = 0
  let timer: ReturnType<typeof setInterval> | undefined
  function unschedule() {
    if (timer !== undefined) clearInterval(timer)
    timer = undefined
    state.remaining = 0
  }
  function stop() {
    state.active = false
    unschedule()
  }
  function cancel() {
    state.draft = []
  }
  function reset() {
    generation++
    stop()
    cancel()
    state.rows = []
    state.changes = []
    state.error = ''
    state.rounds = state.done = 0
  }
  function invalidate() {
    reset()
    state.error = '监测设备已移除或连接参数已改变，请重新核对名单。'
  }
  watch([() => data.value.project, () => data.value.demo], reset, { flush: 'sync' })
  watch(
    () => state.active && !resolveTargets(data.value, state.rows),
    (invalid) => {
      if (invalid) invalidate()
    },
    { flush: 'sync' },
  )
  if (getCurrentScope()) onScopeDispose(reset)
  function preview() {
    if (state.active || state.running || blocked()) return
    state.error = ''
    const list = selected.value
    if (!list.length || list.length > 100 || !resolveTargets(data.value, list)) {
      cancel()
      state.error = '请从本项目选择 1 至 100 台设备。'
      return
    }
    // Keep a copy independent of Vue's mutable inventory and checkbox selection.
    state.draft = list.map((row) => ({ ...row }))
  }
  function confirm() {
    if (!state.draft.length || state.active || state.running || blocked()) return
    if (!resolveTargets(data.value, state.draft)) return invalidate()
    const rows = state.draft
    reset()
    state.rows = rows
    state.active = true
    return refresh()
  }
  function schedule() {
    state.remaining = state.interval
    const due = Date.now() + state.interval * 1000
    timer = setInterval(() => {
      state.remaining = Math.max(0, Math.ceil((due - Date.now()) / 1000))
      if (!state.remaining && !blocked()) void refresh()
    }, 1000)
  }
  async function refresh() {
    if (!state.active || state.running || blocked()) return
    if (!resolveTargets(data.value, state.rows)) return invalidate()
    unschedule()
    const round = generation
    const { demo, project } = data.value
    const targets = state.rows.map(endpoint)
    state.running = true
    state.done = 0
    try {
      const reply = await request<Snapshot>(
        'refresh',
        { project, demo, targets, confirmed: true },
        (event) => {
          if (round === generation) state.done = event.done
        },
      )
      // A stop lets this round finish. Project switches invalidate even in-flight replies.
      if (round !== generation) return
      const next = resolveTargets(reply, targets)
      if (!next || reply.project !== project || reply.demo !== demo) return invalidate()
      const changes: Change[] = []
      next.forEach(({ id, name, ip, status, checked, detail }, i) => {
        const before = state.rows[i].status
        if (before !== 'unknown' && before !== status) {
          changes.push({ id, name, ip, before, after: status, time: checked, detail })
        }
      })
      apply(reply)
      state.rows = next.map((row) => ({ ...row }))
      if (changes.length) state.changes = [...changes, ...state.changes].slice(0, 100)
      state.rounds++
      state.done = targets.length
    } catch (error) {
      if (round !== generation) return
      stop()
      state.error = error instanceof Error ? error.message : '监测刷新失败，请重新核对设备。'
    } finally {
      state.running = false
      if (round === generation && state.active) schedule()
    }
  }
  return Object.assign(state, {
    preview,
    cancel,
    confirm,
    stop,
    reset,
    refresh,
  })
}
