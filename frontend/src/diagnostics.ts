import { reactive, readonly, watch, type ComputedRef } from 'vue'
import metadata from '../package.json' with { type: 'json' }
import type { ask } from './bridge.ts'

export const appVersion = metadata.version
const keys = ['system', 'runtime', 'frontend', 'webview', 'engine'] as const
type Check = {
  key: (typeof keys)[number]
  name: string
  ok: boolean
  detail: string
  advice: string
}
type Report = { version: string; checks: Check[] }

function valid(report: Report) {
  return (
    report?.version === appVersion &&
    Array.isArray(report.checks) &&
    report.checks.length === keys.length &&
    report.checks.every(
      (check, i) =>
        check?.key === keys[i] &&
        typeof check.ok === 'boolean' &&
        typeof check.name === 'string' &&
        check.name.trim() &&
        typeof check.detail === 'string' &&
        check.detail.trim() &&
        typeof check.advice === 'string' &&
        (check.ok || check.advice.trim()),
    )
  )
}

export function useDiagnostics(
  active: ComputedRef<boolean>,
  blocked: () => boolean,
  request: typeof ask,
) {
  const state = reactive({
    report: undefined as Report | undefined,
    busy: false,
    exported: false,
    error: '',
    round: 0,
  })
  let generation = 0
  watch(
    active,
    (open) => {
      generation++
      state.report = undefined
      state.round = 0
      state.error = ''
      state.exported = false
      if (open) void load()
    },
    { flush: 'sync' },
  )

  async function load() {
    if (!active.value || blocked() || state.busy) return
    const scope = generation
    state.busy = true
    state.error = ''
    state.report = undefined
    state.exported = false
    try {
      const result = await request<Report>('diagnostics', {})
      if (scope !== generation) return
      if (!valid(result)) {
        state.error = '自检结果不完整或版本不匹配，请核对安装包后重新检查。'
        return
      }
      state.report = result
      state.round++
    } catch {
      if (scope === generation) state.error = '无法完成自检，请重试或运行独立自检。'
    } finally {
      state.busy = false
    }
  }

  async function exportReport() {
    if (!active.value || blocked() || state.busy || !state.report) return
    const scope = generation
    state.busy = true
    state.error = ''
    state.exported = false
    try {
      const result = await request<true | null>('diagnosticsExport', {})
      if (scope !== generation || result === null) return
      if (result === true) state.exported = true
      else state.error = '未确认导出结果，请核对保存位置。'
    } catch {
      if (scope === generation) state.error = '自检报告未能导出，请使用新文件名并核对目录写入权限。'
    } finally {
      state.busy = false
    }
  }
  return readonly(Object.assign(state, { load, exportReport }))
}
