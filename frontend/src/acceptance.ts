import { reactive, readonly, watch, type ComputedRef, type Ref } from 'vue'
import type { ask } from './bridge.ts'
import type { Device, Snapshot } from './inventory.ts'

type Baseline = 'none' | 'file' | 'demo'
type Identity = Pick<Device, 'name' | 'ip'>
type Assessment = Pick<Device, 'id' | 'name' | 'ip' | 'group' | 'status' | 'checked'> & {
  health: 'ok' | 'review' | 'issue'
  reasons: string[]
  advice: string[]
  comparison: 'none' | 'same' | 'changed' | 'unmatched' | 'ambiguous'
}
type Analysis = {
  project: number
  demo: boolean
  generated: string
  whole: boolean
  baseline: Baseline
  rows: Assessment[]
  differences: (Identity & { field: string; before: string; after: string })[]
  missing: Identity[]
}
type Reply = Analysis & { token: string }

function text(value: unknown) {
  return typeof value === 'string'
}
function identity(row: Identity) {
  return text(row.name) && text(row.ip)
}
function valid(result: Reply, snapshot: Snapshot, rows: Device[], baseline: Baseline) {
  const compared = baseline !== 'none'
  if (
    !text(result.token) ||
    !/^[0-9a-f]{32}$/.test(result.token) ||
    result.project !== snapshot.project ||
    result.demo !== snapshot.demo ||
    result.baseline !== baseline ||
    result.whole !== (rows.length === snapshot.devices.length) ||
    !text(result.generated) ||
    !result.generated ||
    !Array.isArray(result.rows) ||
    result.rows.length !== rows.length ||
    !Array.isArray(result.differences) ||
    !Array.isArray(result.missing) ||
    (!compared && result.differences.length) ||
    ((!compared || !result.whole) && result.missing.length)
  )
    return false
  const changed = new Map<string, string>()
  const ids = new Set<number>()
  for (const [i, row] of result.rows.entries()) {
    const device = rows[i]
    if (
      ids.has(row.id) ||
      row.id !== device.id ||
      row.name !== device.name ||
      row.ip !== device.ip ||
      row.group !== device.group ||
      row.status !== device.status ||
      row.checked !== device.checked ||
      !['ok', 'review', 'issue'].includes(row.health) ||
      !Array.isArray(row.reasons) ||
      !row.reasons.every(text) ||
      !Array.isArray(row.advice) ||
      !row.advice.every(text) ||
      (compared
        ? !['same', 'changed', 'unmatched', 'ambiguous'].includes(row.comparison)
        : row.comparison !== 'none')
    )
      return false
    ids.add(row.id)
    if (row.comparison === 'changed') changed.set(row.ip, row.name)
  }
  return (
    result.missing.every(identity) &&
    result.differences.every(
      (d) =>
        identity(d) &&
        changed.get(d.ip) === d.name &&
        text(d.field) &&
        d.field &&
        text(d.before) &&
        text(d.after),
    )
  )
}

export function useAcceptance(
  data: Ref<Snapshot>,
  rows: ComputedRef<Device[]>,
  active: ComputedRef<boolean>,
  blocked: () => boolean,
  request: typeof ask,
) {
  const state = reactive({
    busy: false,
    error: '',
    report: undefined as Analysis | undefined,
    exported: false,
  })
  let generation = 0
  let token = ''
  function clear(error = '') {
    token = ''
    state.report = undefined
    state.exported = false
    state.error = error
  }

  // A project-wide duplicate serial number can change even a single selected row's assessment.
  watch(
    () => (active.value ? [data.value, rows.value] : null),
    (scope, previous) => {
      generation++
      clear()
      if (scope && !previous) void load('none')
    },
    { deep: true, flush: 'sync' },
  )

  async function load(baseline: Baseline) {
    if (
      state.busy ||
      blocked() ||
      !active.value ||
      !rows.value.length ||
      !['none', 'file', 'demo'].includes(baseline) ||
      (baseline === 'demo' && !data.value.demo)
    )
      return
    const scope = generation
    const { project, demo } = data.value
    const ids = rows.value.map((d) => d.id)
    state.busy = true
    state.exported = false
    state.error = ''
    try {
      const result = await request<Reply | null>('acceptance', { project, demo, ids, baseline })
      if (scope !== generation || result === null) return
      if (!valid(result, data.value, rows.value, baseline)) {
        clear('分析结果与当前台账不符，请重新分析。')
        return
      }
      const { token: next, ...report } = result
      token = next
      state.report = report
    } catch {
      if (scope === generation)
        clear(
          baseline === 'file'
            ? '读取基准失败，请核对八列标准台账、端口、HTTPS、项目和数据来源。'
            : '分析失败，请核对当前台账后重试。',
        )
    } finally {
      state.busy = false
    }
  }

  async function exportReport() {
    if (state.busy || blocked() || !active.value || !state.report || !token) return
    const scope = generation
    const { project, demo } = data.value
    state.busy = true
    state.exported = false
    try {
      const count = await request<number | null>('acceptanceExport', { project, demo, token })
      if (scope !== generation || count === null) return
      if (count !== rows.value.length) clear('导出数量与分析范围不符，请重新分析。')
      else state.exported = true
    } catch {
      if (scope === generation) clear('验收报告未能导出，请核对保存位置并重新分析。')
    } finally {
      state.busy = false
    }
  }
  return readonly(Object.assign(state, { load, exportReport }))
}
