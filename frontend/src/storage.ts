import { computed, reactive, toRefs, watch, type ComputedRef, type Ref } from 'vue'
import type { Device, Snapshot } from './inventory.ts'
import type { ask } from './bridge.ts'

const defaults = { days: 30, margin: 10, diskTB: 12 }
const groupDefaults = { channels: 1, kbps: 4096, hours: 24 }
export const bitrates = [2048, 4096, 8192]
type Group = typeof groupDefaults & { group: string; count: number }
type Settings = typeof defaults & { groups: Group[] }
type Totals = { count: number; streams: number; dailyGB: number; rawTB: number }
type Estimate = typeof defaults &
  Totals & {
    project: number
    demo: boolean
    groups: (Group & Totals)[]
    requiredTB: number
    disks: number
  }

function integer(n: number, low: number, high: number) {
  return Number.isInteger(n) && n >= low && n <= high
}

function groupError(g: Group) {
  if (!integer(g.channels, 1, 64)) return '每台通道数须为 1–64 的整数'
  if (!integer(g.kbps, 64, 65536)) return '单路平均码率须为 64–65536 的整数'
  if (!integer(g.hours, 1, 24)) return '每日录像时长须为 1–24 的整数'
  return ''
}

function grouped(rows: Device[]) {
  const counts = new Map<string, number>()
  for (const row of rows) counts.set(row.group, (counts.get(row.group) ?? 0) + 1)
  return Array.from(counts, ([group, count]) => ({ group, count, ...groupDefaults }))
}

function positive(value: number) {
  return Number.isFinite(value) && value > 0
}

function valid(
  result: Estimate & { token: string },
  snapshot: Snapshot,
  count: number,
  settings: Settings,
) {
  if (
    typeof result?.token !== 'string' ||
    !/^[0-9a-f]{32}$/.test(result.token) ||
    result.project !== snapshot.project ||
    result.demo !== snapshot.demo ||
    result.count !== count ||
    result.days !== settings.days ||
    result.margin !== settings.margin ||
    result.diskTB !== settings.diskTB ||
    !Array.isArray(result.groups) ||
    result.groups.length !== settings.groups.length ||
    !Number.isSafeInteger(result.disks) ||
    result.disks < 1 ||
    !positive(result.requiredTB) ||
    !positive(result.rawTB) ||
    !positive(result.dailyGB) ||
    result.requiredTB < result.rawTB
  )
    return false
  const expected = new Map(settings.groups.map((g) => [g.group, g]))
  let streams = 0,
    dailyGB = 0,
    rawTB = 0
  for (const g of result.groups) {
    const row = expected.get(g.group)
    if (
      !row ||
      g.count !== row.count ||
      g.channels !== row.channels ||
      g.kbps !== row.kbps ||
      g.hours !== row.hours ||
      g.streams !== row.count * row.channels ||
      !positive(g.dailyGB) ||
      !positive(g.rawTB)
    )
      return false
    expected.delete(g.group)
    streams += g.streams
    dailyGB += g.dailyGB
    rawTB += g.rawTB
  }
  // The engine rounds disk counts with integer arithmetic. Only compare displayed totals here.
  const near = (value: number, expected: number) =>
    Math.abs(value - expected) <= Math.abs(value) * 1e-9
  return (
    result.streams === streams &&
    near(result.dailyGB, dailyGB) &&
    near(result.rawTB, rawTB) &&
    near(result.requiredTB, result.rawTB * (1 + result.margin / 100))
  )
}

export function useStorage(
  data: Ref<Snapshot>,
  rows: ComputedRef<Device[]>,
  active: ComputedRef<boolean>,
  blocked: () => boolean,
  request: typeof ask,
) {
  const state = reactive({
    settings: { ...defaults, groups: [] } as Settings,
    busy: false,
    error: '',
    exported: false,
    report: undefined as Estimate | undefined,
  })
  const invalid = computed(() => {
    const { days, margin, diskTB, groups } = state.settings
    if (!integer(days, 1, 365)) return '留存天数须为 1–365 的整数'
    if (!integer(margin, 0, 50)) return '加算余量须为 0–50 的整数'
    if (!integer(diskTB, 1, 100)) return '单盘容量须为 1–100 的整数'
    for (const g of groups) {
      const error = groupError(g)
      if (error) return (g.group || '未分组') + ' · ' + error
    }
    return ''
  })
  let generation = 0
  let token = ''
  function clear(error = '') {
    generation++
    token = ''
    state.error = error
    state.report = undefined
    state.exported = false
  }
  watch(state.settings, () => clear(), { flush: 'sync' })
  watch(
    () =>
      active.value
        ? [data.value.project, data.value.demo, rows.value.map((r) => [r.id, r.group])]
        : null,
    (scope, previous) => {
      Object.assign(state.settings, defaults, { groups: scope ? grouped(rows.value) : [] })
      if (scope && !previous) void load()
    },
    { flush: 'sync', deep: true },
  )
  function disabled() {
    return !active.value || blocked() || state.busy || !rows.value.length
  }
  function reset() {
    if (disabled()) return
    Object.assign(state.settings, defaults, { groups: grouped(rows.value) })
  }
  function applyFirst() {
    if (disabled()) return
    const first = state.settings.groups[0]
    if (!first || groupError(first)) return
    const { channels, kbps, hours } = first
    state.settings.groups = state.settings.groups.map((g) => ({ ...g, channels, kbps, hours }))
  }
  function preset(kbps: number) {
    if (disabled() || !bitrates.includes(kbps)) return
    state.settings.groups = state.settings.groups.map((g) => ({ ...g, kbps }))
  }
  async function load() {
    if (disabled() || invalid.value) return
    clear()
    const scope = generation
    const { project, demo } = data.value
    const ids = rows.value.map((r) => r.id)
    state.busy = true
    try {
      const result = await request<Estimate & { token: string }>('storage', {
        project,
        demo,
        ids,
        ...state.settings,
      })
      if (scope !== generation) return
      if (!valid(result, data.value, ids.length, state.settings)) {
        clear('估算结果与当前参数或范围不符，请重新计算。')
        return
      }
      const { token: next, groups, ...estimate } = result
      const byGroup = new Map(groups.map((g) => [g.group, g]))
      token = next
      state.report = {
        ...estimate,
        groups: state.settings.groups.map((g) => byGroup.get(g.group)!),
      }
    } catch {
      if (scope === generation) clear('未能估算录像容量，请核对台账和参数后重试。')
    } finally {
      state.busy = false
    }
  }
  async function exportReport() {
    if (disabled() || !state.report || !token) return
    const { project, demo } = data.value
    const scope = generation
    state.busy = true
    state.exported = false
    try {
      const count = await request<number | null>('storageExport', { project, demo, token })
      if (scope !== generation || count === null) return
      if (count !== rows.value.length) clear('导出数量与估算范围不符，请重新计算。')
      else state.exported = true
    } catch {
      if (scope === generation) clear('估算表未能导出，请核对保存位置并重新计算。')
    } finally {
      state.busy = false
    }
  }
  return reactive({ ...toRefs(state), invalid, reset, applyFirst, preset, load, exportReport })
}
