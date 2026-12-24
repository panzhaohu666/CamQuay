import { computed, getCurrentScope, onScopeDispose, reactive, ref, watch, type Ref } from 'vue'
import type { ask } from './bridge.ts'
import type { Device, Snapshot } from './inventory.ts'

type Proposal = Pick<Device, 'id' | 'name' | 'ip'> & { next: string; conflict: string }
type Outcome = {
  status: 'ready' | 'verified' | 'failed' | 'uncertain'
  before: string
  after: string
  detail: string
}
type Reply = Outcome & { ticket?: string; snapshot?: Snapshot }

function subnet(ip: string, prefix: number) {
  if (!Number.isInteger(prefix) || prefix < 8 || prefix > 30) return null
  const parts = ip.split('.')
  if (parts.length !== 4 || parts.some((part) => !/^(0|[1-9]\d{0,2})$/.test(part) || +part > 255))
    return null
  const first = +parts[0]
  if (first === 0 || first === 127 || first >= 224 || (first === 169 && +parts[1] === 254))
    return null
  const address = parts.reduce((sum, part) => sum * 256 + Number(part), 0)
  const size = 2 ** (32 - prefix)
  const host = address % size
  return host === 0 || host === size - 1 ? null : Math.floor(address / size)
}

export function useNetwork(
  data: Ref<Snapshot>,
  selected: Readonly<Ref<Device[]>>,
  active: Readonly<Ref<boolean>>,
  monitoring: Readonly<Ref<boolean>>,
  request: typeof ask,
  applyResults: (snapshot: Snapshot) => void,
) {
  const start = ref('192.168.1.101'),
    prefix = ref(24),
    proposal = ref<Proposal[]>([])
  const result = ref<Outcome>(),
    phase = ref<'' | 'plan' | 'inspect' | 'apply'>('')
  const authorized = ref(false),
    reserved = ref(false),
    reviewing = ref(false),
    error = ref('')
  const busy = computed(() => !!phase.value || reviewing.value)
  const target = computed(() => {
    const device = selected.value[0]
    if (!active.value || !device || selected.value.length !== 1) return
    return {
      project: data.value.project,
      device: device.id,
      ip: device.ip,
      port: device.port,
      https: device.https,
      demo: data.value.demo,
      confirmed: true,
      next: start.value,
      prefix: prefix.value,
    }
  })
  const problem = computed(() => {
    const t = target.value
    if (!t) return '仅单选设备可申请变更。'
    if (monitoring.value) return '请先停止定时监测，再预检新地址。'
    if (!t.demo && !t.https) return '正式设备仅支持 HTTPS，请先核对台账中的协议和端口。'
    const row = proposal.value[0]
    if (!row) return '请先生成地址预览。'
    if (
      proposal.value.length !== 1 ||
      row.id !== t.device ||
      row.ip !== t.ip ||
      row.next !== t.next
    )
      return '设备或地址已变化，请重新生成预览。'
    if (t.next === t.ip) return '新地址必须与原地址不同。'
    if (row.conflict !== '' || data.value.devices.some((d) => d.ip === t.next))
      return '新地址已被台账占用，请更换。'
    if (t.ip.startsWith('169.254.') || t.next.startsWith('169.254.'))
      return '不支持 169.254 网段的链路本地地址。'
    const original = subnet(t.ip, t.prefix)
    if (original === null || original !== subnet(t.next, t.prefix))
      return '新旧地址必须是同一子网内的有效主机地址。'
    return ''
  })
  const canInspect = computed(
    () => !busy.value && !problem.value && (data.value.demo || authorized.value),
  )
  const canApply = computed(
    () => !phase.value && !problem.value && result.value?.status === 'ready',
  )
  const canConfirm = computed(
    () => reviewing.value && canApply.value && (data.value.demo || reserved.value),
  )
  let generation = 0,
    ticket = '',
    expires = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  function cancel() {
    reviewing.value = false
    reserved.value = false
  }
  function invalidate() {
    generation++
    clearTimeout(timer)
    ticket = ''
    expires = 0
    cancel()
    result.value = undefined
    error.value = ''
    authorized.value = false
  }
  function clear() {
    invalidate()
    proposal.value = []
  }
  watch(
    [active, () => data.value.demo, () => data.value.project],
    () => {
      clear()
      start.value = data.value.demo ? '192.0.2.150' : '192.168.1.101'
      prefix.value = 24
    },
    { flush: 'sync' },
  )
  watch(
    [
      start,
      prefix,
      () =>
        active.value
          ? JSON.stringify(
              selected.value.map(({ id, ip, port, https, name }) => [id, ip, port, https, name]),
            )
          : '',
    ],
    clear,
    { flush: 'sync' },
  )
  watch(monitoring, invalidate, { flush: 'sync' })
  if (getCurrentScope()) onScopeDispose(clear)

  async function plan() {
    if (!active.value || busy.value || !selected.value.length) return
    clear()
    const round = generation
    phase.value = 'plan'
    try {
      const rows = await request<Proposal[]>('plan', {
        ids: selected.value.map((row) => row.id),
        start: start.value,
        prefix: prefix.value,
      })
      if (round === generation) proposal.value = rows
    } catch (e) {
      if (round === generation)
        error.value = e instanceof Error ? e.message : '地址预览失败，请核对输入。'
    } finally {
      phase.value = ''
    }
  }
  function expire() {
    invalidate()
    error.value = '预检已过期，请重新预检。'
  }
  function review() {
    if (!canApply.value || busy.value) return
    if (Date.now() >= expires) return expire()
    reviewing.value = true
  }
  function inspect() {
    if (canInspect.value) return send(false)
  }
  function confirm() {
    if (!canConfirm.value || !ticket) return
    if (Date.now() >= expires) return expire()
    return send(true)
  }
  async function send(write: boolean) {
    const t = target.value!
    const payload = write ? { ...t, ticket, reserved: true } : t
    phase.value = write ? 'apply' : 'inspect'
    invalidate()
    const round = generation
    const unknown: Outcome = {
      status: write ? 'uncertain' : 'failed',
      before: t.ip,
      after: '',
      detail: write
        ? '未能确认变更结果，请人工核对新旧地址。'
        : '预检未完成，请核对设备连接及授权。',
    }
    try {
      let reply: Reply | null
      try {
        reply = await request<Reply | null>(write ? 'networkApply' : 'networkInspect', payload)
      } catch {
        // Transport failures may include native error details. Never echo them.
        reply = unknown
      }
      if (round !== generation) return
      if (reply === null) {
        error.value = '已取消授权，未发出本次请求。'
        return
      }
      if (!reply || typeof reply.detail !== 'string') {
        result.value = unknown
        return
      }
      const { status, before, after, detail, snapshot } = reply
      if (status === 'failed' || status === 'uncertain') {
        result.value = { status, before: t.ip, after: '', detail }
        return
      }
      if (before !== t.ip || after !== t.next) {
        result.value = unknown
        return
      }
      if (
        !write &&
        status === 'ready' &&
        typeof reply.ticket === 'string' &&
        /^[0-9a-f]{32}$/.test(reply.ticket)
      ) {
        ticket = reply.ticket
        expires = Date.now() + 300000
        timer = setTimeout(expire, 300000)
      } else if (
        write &&
        status === 'verified' &&
        snapshot?.project === t.project &&
        snapshot.demo === t.demo &&
        Array.isArray(snapshot.projects) &&
        Array.isArray(snapshot.devices) &&
        snapshot.devices.some(
          (row) =>
            row.id === t.device &&
            row.ip === t.next &&
            row.port === t.port &&
            row.https === t.https,
        )
      ) {
        // Updating the address invalidates the old plan. Retain only the completed outcome.
        applyResults(snapshot)
      } else {
        result.value = unknown
        return
      }
      result.value = { status, before, after, detail }
    } finally {
      phase.value = ''
    }
  }
  return reactive({
    start,
    prefix,
    proposal,
    result,
    authorized,
    reserved,
    reviewing,
    error,
    phase,
    busy,
    problem,
    canInspect,
    canApply,
    canConfirm,
    plan,
    inspect,
    review,
    cancel,
    confirm,
  })
}
