// Discovery state is scoped to one project and one local interface.
import { computed, reactive, ref, watch, type Ref } from 'vue'
import type { ask } from './bridge.ts'
import type { Device, Snapshot } from './inventory.ts'

type Adapter = { name: string; ip: string; prefix: number }
type Candidate = Pick<Device, 'ip' | 'port' | 'https'>

export function useDiscovery(
  snapshot: Readonly<Ref<Snapshot>>,
  request: typeof ask,
  notify: (busy: boolean) => void,
) {
  const adapters = ref<Adapter[]>([])
  const ip = ref('')
  const mode = ref<'probe' | 'hello'>('probe')
  const confirmed = ref(false)
  const waiting = ref<'' | 'interfaces' | 'discover'>('')
  const complete = ref(false)
  const error = ref('')
  const results = ref<Candidate[]>([])
  const busy = computed(() => !!waiting.value)
  const chosen = computed(() => adapters.value.find((a) => a.ip === ip.value))
  const canStart = computed(() => !busy.value && !!chosen.value && confirmed.value)
  const rows = computed(() => {
    const saved = new Map(snapshot.value.devices.map((d) => [d.ip, d.name]))
    return results.value.map(({ ip, https, port }) => ({
      target: { ip, https, port },
      existing: saved.get(ip),
    }))
  })
  let generation = 0
  function clear() {
    results.value = []
    complete.value = false
    confirmed.value = false
    error.value = ''
  }
  function reset() {
    generation++
    adapters.value = []
    ip.value = ''
    clear()
    if (busy.value) {
      waiting.value = ''
      notify(false)
    }
  }
  watch([ip, mode], clear, { flush: 'sync' })
  watch([() => snapshot.value.project, () => snapshot.value.demo], reset, { flush: 'sync' })

  async function run<T>(
    action: 'interfaces' | 'discover',
    payload: object,
    accept: (result: T[]) => void,
  ) {
    if (busy.value) return
    const round = ++generation
    clear()
    waiting.value = action
    notify(true)
    let timer: ReturnType<typeof setTimeout> | undefined
    try {
      const response = await Promise.race([
        request<T[]>(action, payload),
        new Promise<never>((_, reject) => {
          timer = setTimeout(() => reject(new Error('等待服务响应超时，请刷新网卡后重试。')), 16000)
        }),
      ])
      if (round !== generation) return
      if (!Array.isArray(response)) throw new Error('返回的数据格式异常，请重试。')
      accept(response)
    } catch (e) {
      if (round === generation) error.value = e instanceof Error ? e.message : '操作失败，请重试。'
    } finally {
      clearTimeout(timer)
      if (round === generation) {
        waiting.value = ''
        notify(false)
      }
    }
  }
  function load() {
    if (busy.value) return
    adapters.value = []
    ip.value = ''
    const { demo } = snapshot.value
    return run<Adapter>('interfaces', { demo }, (list) => {
      adapters.value = list
      if (demo && list.length) ip.value = list[0].ip
    })
  }
  function start() {
    if (!canStart.value || !chosen.value) return
    const { demo, project } = snapshot.value
    const payload = {
      demo,
      project,
      confirmed: true,
      ip: ip.value,
      prefix: chosen.value.prefix,
      mode: mode.value,
    }
    return run<Candidate>('discover', payload, (list) => {
      if (ip.value !== payload.ip || mode.value !== payload.mode) return
      results.value = list
      complete.value = true
    })
  }
  return reactive({
    adapters,
    ip,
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
