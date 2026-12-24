import { computed, getCurrentScope, onScopeDispose, reactive, ref, watch, type Ref } from 'vue'
import type { Device, Snapshot } from './inventory.ts'
import type { ask } from './bridge.ts'

export type ConfigKind = 'name' | 'time' | 'osd' | 'bitrate'
type Result = {
  status: 'ready' | 'unchanged' | 'verified' | 'failed' | 'uncertain'
  before: string
  after: string
  detail: string
  ticket?: string
}
type Row = {
  device: Device
  status: Result['status'] | 'waiting' | 'running' | 'skipped'
  before: string
  plan: string
  actual: string
  detail: string
}
export const statusLabels = {
  waiting: '待预检',
  running: '处理中',
  ready: '待写入',
  unchanged: '无需修改',
  verified: '已验证',
  failed: '失败',
  uncertain: '待核实',
  skipped: '已跳过',
}
function validText(value: string, limit: number) {
  const text = value.trim()
  return !!text && Array.from(text).length <= limit && !/[\p{Cf}\p{Cc}\u2028\u2029]/u.test(value)
}
export function useConfig(
  snapshot: Readonly<Ref<Snapshot>>,
  selected: Readonly<Ref<Device[]>>,
  request: typeof ask,
  notify: (value: boolean) => void,
) {
  const kind = ref<ConfigKind>('name'),
    osd = ref(''),
    bitrate = ref('2048')
  const authorized = ref(false),
    accepted = ref(false),
    reviewing = ref(false)
  const phase = ref<'' | 'inspect' | 'apply'>('')
  const stopped = ref(false),
    message = ref('')
  const results = ref<Row[]>([])
  const busy = computed(() => !!phase.value || reviewing.value)
  const tickets = new Map<number, string>()
  let generation = 0
  let expires = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  const targets = computed(() =>
    selected.value.map(({ id, name, ip, port, https }) => ({
      project: snapshot.value.project,
      demo: snapshot.value.demo,
      device: id,
      ip,
      port,
      https,
      confirmed: true,
      kind: kind.value,
      value: { name, time: 'utc', osd: osd.value.trim(), bitrate: bitrate.value }[kind.value],
    })),
  )
  const problem = computed(() => {
    const devices = selected.value
    if (!devices.length || devices.length > 20) return '每批需选择 1 至 20 台设备，请返回台账调整。'
    if (!snapshot.value.demo && devices.some((d) => !d.https))
      return '正式设备必须使用 HTTPS，请先在台账核对协议和端口。'
    const current = new Map(snapshot.value.devices.map((d) => [d.id, d]))
    for (const device of devices) {
      const row = current.get(device.id)
      if (
        !row ||
        row.ip !== device.ip ||
        row.port !== device.port ||
        row.https !== device.https ||
        row.name !== device.name
      )
        return '设备名单已变化，请重新选择。'
      current.delete(device.id)
    }
    if (kind.value === 'name' && devices.some((d) => !validText(d.name, 80)))
      return '台账名称需为 1 至 80 个字符的单行文本，请检查不可见字符。'
    if (kind.value === 'osd' && !validText(osd.value, 64))
      return '请输入 1 至 64 个字符的单行纯文本。'
    if (
      kind.value === 'bitrate' &&
      (!/^[1-9]\d{1,4}$/.test(bitrate.value) || +bitrate.value < 64 || +bitrate.value > 65536)
    )
      return '码率必须是 64 至 65536 之间的整数，单位为 kbps。'
    return ''
  })
  const rows = computed<Row[]>(() =>
    results.value.length
      ? results.value
      : selected.value.slice(0, 20).map((device, i) => ({
          device,
          status: 'waiting',
          before: '',
          plan: kind.value === 'time' ? '本机 UTC' : targets.value[i].value,
          actual: '',
          detail: '',
        })),
  )
  const ready = computed(() => results.value.filter((row) => row.status === 'ready'))
  const verified = computed(
    () =>
      !phase.value &&
      results.value.some((row) => row.status === 'verified') &&
      results.value.every((row) => row.status === 'verified' || row.status === 'unchanged'),
  )
  const canInspect = computed(
    () => !busy.value && !problem.value && (snapshot.value.demo || authorized.value),
  )
  const canApply = computed(
    () =>
      !phase.value &&
      !problem.value &&
      ready.value.length > 0 &&
      results.value.every((row) => row.status === 'unchanged' || row.status === 'ready'),
  )
  const canConfirm = computed(
    () => reviewing.value && canApply.value && (snapshot.value.demo || accepted.value),
  )
  function cancel() {
    reviewing.value = false
    accepted.value = false
  }
  function clearTickets() {
    clearTimeout(timer)
    tickets.clear()
    expires = 0
  }
  function reset() {
    generation++
    clearTickets()
    cancel()
    authorized.value = false
    stopped.value = false
    message.value = ''
    results.value = []
  }
  // Reading fresh status or history must not invalidate a plan. Only the
  // device identity, selected scope and configuration parameters matter.
  watch(
    () =>
      JSON.stringify([
        snapshot.value.project,
        snapshot.value.demo,
        kind.value,
        osd.value,
        bitrate.value,
        targets.value,
        problem.value,
        selected.value.map((d) => d.name),
      ]),
    reset,
    { flush: 'sync' },
  )
  watch(busy, notify, { flush: 'sync' })
  if (getCurrentScope())
    onScopeDispose(() => {
      const wasBusy = busy.value
      reset()
      if (wasBusy) notify(false)
    })
  function expire() {
    clearTickets()
    cancel()
    for (const row of ready.value) {
      row.status = 'skipped'
      row.detail = '预检已过期'
    }
    message.value = '首台预检已超过 5 分钟，请重新预检。'
  }
  function review() {
    if (!canApply.value || busy.value) return
    if (Date.now() >= expires) return expire()
    accepted.value = false
    reviewing.value = true
  }
  function stop() {
    if (phase.value) stopped.value = true
  }
  async function inspect() {
    if (!canInspect.value) return
    reset()
    results.value = rows.value
    return run(false)
  }
  async function confirm() {
    if (!canConfirm.value) return
    if (Date.now() >= expires) return expire()
    clearTimeout(timer)
    return run(true)
  }
  async function run(apply: boolean) {
    const round = generation
    phase.value = apply ? 'apply' : 'inspect'
    cancel()
    message.value = ''
    const batch = targets.value
    let reason = ''
    try {
      for (const [i, row] of results.value.entries()) {
        if (row.status === 'unchanged') continue
        if (stopped.value) {
          reason = '已停止后续操作。'
          break
        }
        if (apply && Date.now() >= expires) {
          reason = '预检已过期。'
          break
        }
        const target = batch[i]
        const ticket = tickets.get(target.device)
        if (apply && !ticket) {
          reason = '请重新预检。'
          break
        }
        tickets.delete(target.device)
        row.status = 'running'
        let result: Result | null
        try {
          result = await request<Result | null>(
            apply ? 'configApply' : 'configInspect',
            apply ? { ...target, ticket } : target,
          )
        } catch {
          // Never render native transport errors which may contain sensitive input.
          result = {
            status: apply ? 'uncertain' : 'failed',
            before: row.before,
            after: '',
            detail: apply ? '未收到可靠的回读结果，请人工核查。' : '预检未完成，请核对连接与权限。',
          }
        }
        if (round !== generation) return
        if (result === null) {
          row.status = 'skipped'
          row.detail = '已取消授权'
          reason = '已取消后续操作。'
          break
        }
        if (
          !result ||
          ![
            'failed',
            'uncertain',
            ...(apply ? ['verified', 'unchanged'] : ['ready', 'unchanged']),
          ].includes(result.status) ||
          typeof result.before !== 'string' ||
          typeof result.after !== 'string' ||
          typeof result.detail !== 'string' ||
          (result.status === 'ready' &&
            (typeof result.ticket !== 'string' || !/^[0-9a-f]{32}$/.test(result.ticket)))
        ) {
          row.status = apply ? 'uncertain' : 'failed'
          row.detail = '响应不完整，请重新核对设备状态。'
          reason = '已停止后续操作。'
          break
        }
        row.before = result.before
        row.status = result.status
        row.detail = result.detail
        if (apply) row.actual = result.after
        else if (result.status === 'ready' || result.status === 'unchanged') row.plan = result.after
        if (result.status === 'ready' && result.ticket) {
          tickets.set(target.device, result.ticket)
          if (!expires) expires = Date.now() + 300000
        }
        if (result.status === 'failed' || result.status === 'uncertain') {
          reason = apply ? '写入或回读异常，已停止后续操作。' : '预检未通过，未写入任何设备。'
          break
        }
      }
      if (reason) {
        for (const row of results.value) {
          if (row.status === 'waiting' || row.status === 'ready') {
            row.detail = row.status === 'ready' ? '已预检，未写入' : '未执行预检'
            row.status = 'skipped'
          }
        }
        message.value =
          reason + (apply ? '已执行的更改不会自动回滚，请逐台核查。' : '请核对后重新预检。')
      } else if (!apply && tickets.size) {
        if (Date.now() >= expires) expire()
        else timer = setTimeout(expire, expires - Date.now())
      } else if (!apply) message.value = '当前配置与计划一致，无需写入。'
    } finally {
      if (apply || reason) clearTickets()
      phase.value = ''
    }
  }
  return reactive({
    kind,
    osd,
    bitrate,
    authorized,
    accepted,
    reviewing,
    phase,
    busy,
    stopped,
    message,
    problem,
    rows,
    ready,
    verified,
    canInspect,
    canApply,
    canConfirm,
    inspect,
    review,
    cancel,
    confirm,
    stop,
  })
}
