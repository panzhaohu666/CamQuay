// Each discovery request stays on one explicitly selected local interface.
import { computed, reactive, ref, watch, type Ref } from 'vue'
import type { ask } from './bridge.ts'
import type { Device, Snapshot } from './inventory.ts'
import { ipv4Number, ipv4Text } from './ipv4.ts'

type Adapter = { name: string; ip: string; prefix: number }
type Candidate = Pick<Device, 'ip' | 'port' | 'https'>
type Interval = { start: string; end: string }
type RangeRow = Interval & { ip: string; id: number }
type Scope = Pick<Adapter, 'ip' | 'prefix'> & { ranges?: Interval[] }
export const maxRanges = 8

function bounds(adapter: Adapter) {
  const local = ipv4Number(adapter.ip)!
  const size = 2 ** (32 - adapter.prefix)
  const first = local - (local % size)
  return { local, first, last: first + size - 1 }
}

function validateRange(row: RangeRow, adapter?: Adapter) {
  if (!adapter) return '请选择接入该网段的本机网卡。'
  const { local, first, last } = bounds(adapter)
  const start = ipv4Number(row.start)
  const end = ipv4Number(row.end)
  if (!row.start || !row.end) return '请填写起始 IP 和结束 IP。'
  if (start === null || end === null) return '请填写完整的 IPv4 地址，每段为 0 至 255。'
  if (start > end) return '结束 IP 不能小于起始 IP。'
  if (start < first || end > last)
    return `请切换网卡，或将范围设在 ${ipv4Text(first)} 至 ${ipv4Text(last)} 内。`
  for (const value of [start, end]) {
    const octet = value >>> 24
    if (value !== first && value !== last && (octet === 0 || octet === 127 || octet >= 224))
      return '起止 IP 不能使用保留地址或组播地址。'
  }
  const lo = Math.max(start, first + 1)
  const hi = Math.min(end, last - 1)
  if (lo > hi || (lo === hi && lo === local)) return '请至少包含一个本机以外的可用设备地址。'
  return ''
}

export function useDiscovery(
  snapshot: Readonly<Ref<Snapshot>>,
  request: typeof ask,
  notify: (busy: boolean) => void,
) {
  const adapters = ref<Adapter[]>([])
  const ip = ref('')
  const ranges = ref<RangeRow[]>([])
  let nextId = 0
  const step = ref(0)
  const mode = ref<'probe' | 'hello'>('probe')
  const confirmed = ref(false)
  const waiting = ref<'' | 'interfaces' | 'discover'>('')
  const complete = ref(false)
  const error = ref('')
  const results = ref<Candidate[]>([])
  const busy = computed(() => !!waiting.value)
  const adapterFor = (address: string) => adapters.value.find((a) => a.ip === address)
  const chosen = computed(() => adapterFor(ip.value))
  const custom = computed(() => ranges.value.length > 0)
  const scopeError = computed(() => {
    for (const [index, row] of ranges.value.entries()) {
      const message = validateRange(row, adapterFor(row.ip))
      if (message) return `第 ${index + 1} 段：${message}`
    }
    return ''
  })
  const scopes = computed<Scope[]>(() => {
    if (!custom.value) return chosen.value ? [{ ip: ip.value, prefix: chosen.value.prefix }] : []
    if (scopeError.value || ranges.value.length > maxRanges) return []
    const grouped = new Map<string, Interval[]>()
    for (const { ip, start, end } of ranges.value) {
      if (!grouped.has(ip)) grouped.set(ip, [])
      grouped.get(ip)!.push({ start, end })
    }
    return Array.from(grouped, ([ip, ranges]) => ({ ip, prefix: adapterFor(ip)!.prefix, ranges }))
  })
  const canStart = computed(() => !busy.value && !!scopes.value.length && confirmed.value)
  function setCustom(enabled: boolean) {
    if (busy.value) return
    ranges.value = []
    if (enabled) addRange()
  }
  function addRange() {
    if (busy.value || ranges.value.length >= maxRanges) return
    const address = ranges.value.at(-1)?.ip ?? ip.value
    ranges.value.push({ ip: address, start: '', end: '', id: ++nextId })
  }
  function removeRange(index: number) {
    if (!busy.value && ranges.value.length > 1) ranges.value.splice(index, 1)
  }
  function rangeHint(ip: string) {
    const adapter = adapterFor(ip)
    if (!adapter) return { start: '起始 IP', end: '结束 IP' }
    const { first, last } = bounds(adapter)
    return { start: ipv4Text(first + 1), end: ipv4Text(last - 1) }
  }
  const rows = computed(() => {
    const saved = new Map(snapshot.value.devices.map((d) => [d.ip, d.name]))
    return results.value.map(({ ip, https, port }) => ({
      target: { ip, https, port },
      existing: saved.get(ip),
    }))
  })
  let generation = 0
  function clear() {
    step.value = 0
    results.value = []
    complete.value = false
    confirmed.value = false
    error.value = ''
  }
  function reset() {
    generation++
    adapters.value = []
    ranges.value = []
    ip.value = ''
    clear()
    if (busy.value) {
      waiting.value = ''
      notify(false)
    }
  }
  watch([ip, mode, ranges], clear, { flush: 'sync', deep: true })
  watch([() => snapshot.value.project, () => snapshot.value.demo], reset, { flush: 'sync' })

  async function run<T>(
    action: 'interfaces' | 'discover',
    payloads: { demo: boolean; ip?: string }[],
    accept: (result: T[]) => void,
  ) {
    if (busy.value) return
    const round = ++generation
    clear()
    waiting.value = action
    notify(true)
    try {
      for (const [index, payload] of payloads.entries()) {
        step.value = index + 1
        let timer: ReturnType<typeof setTimeout> | undefined
        try {
          const response = await Promise.race([
            request<T[]>(action, payload),
            new Promise<never>((_, reject) => {
              timer = setTimeout(
                () => reject(new Error('等待服务响应超时，请刷新网卡后重试。')),
                16000,
              )
            }),
          ])
          if (round !== generation || !step.value) return
          if (!Array.isArray(response)) throw new Error('返回的数据格式异常，请重试。')
          accept(response)
        } finally {
          clearTimeout(timer)
        }
      }
      if (action === 'discover') complete.value = true
    } catch (e) {
      if (round !== generation || !step.value) return
      const detail = e instanceof Error ? e.message : '操作失败，请重试。'
      error.value =
        payloads.length > 1
          ? `已在第 ${step.value}/${payloads.length} 张网卡（${payloads[step.value - 1].ip}）停止：${detail}`
          : detail
    } finally {
      if (round === generation) {
        waiting.value = ''
        notify(false)
      }
    }
  }
  function load() {
    if (busy.value) return
    ranges.value = []
    adapters.value = []
    ip.value = ''
    const { demo } = snapshot.value
    return run<Adapter>('interfaces', [{ demo }], (list) => {
      adapters.value = list
      if (demo && list.length) ip.value = list[0].ip
    })
  }
  function start() {
    if (!canStart.value) return
    const { demo, project } = snapshot.value
    const payloads = scopes.value.map((scope) => ({
      demo,
      project,
      confirmed: true,
      mode: mode.value,
      ...scope,
    }))
    const found = new Map<string, Candidate>()
    return run<Candidate>('discover', payloads, (list) => {
      for (const item of list) {
        if (!found.has(item.ip) || item.https) found.set(item.ip, item)
      }
      results.value = [...found.values()]
    })
  }
  return reactive({
    adapters,
    ip,
    custom,
    ranges,
    scopes,
    scopeError,
    step,
    setCustom,
    addRange,
    removeRange,
    rangeHint,
    mode,
    confirmed,
    waiting,
    busy,
    chosen,
    canStart,
    rows,
    complete,
    error,
    reset,
    load,
    start,
  })
}
