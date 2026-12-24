import { computed, reactive, toRefs, watch, type ComputedRef, type Ref } from 'vue'
import type { ask } from './bridge.ts'
import type { Snapshot } from './inventory.ts'

const keys = ['hikvision', 'dahua', 'uniview', 'generic'] as const
export const sourceLabels = {
  reported: '设备自报',
  model: '型号推断',
  conflict: '信息冲突',
  unknown: '未识别',
  disabled: '规则停用',
  demo: '演示数据',
}
type Key = (typeof keys)[number]
type Source = keyof typeof sourceLabels
type Profile = { key: Key; enabled: boolean; name: string; description: string }
type Match = { id: number; key: Key; source: Source; brand: string; advice: string }
type Reply = { project: number; demo: boolean; profiles: Profile[]; rows: Match[] }
type Toggle = Pick<Profile, 'key' | 'enabled'>

function valid(result: Reply, snapshot: Snapshot, change?: Toggle) {
  if (
    result.project !== snapshot.project ||
    result.demo !== snapshot.demo ||
    !Array.isArray(result.profiles) ||
    result.profiles.length !== keys.length ||
    !Array.isArray(result.rows) ||
    result.rows.length !== snapshot.devices.length
  )
    return false
  const profiles = new Map(result.profiles.map((p) => [p.key, p]))
  for (const key of keys) {
    const profile = profiles.get(key)
    if (
      !profile ||
      typeof profile.enabled !== 'boolean' ||
      typeof profile.name !== 'string' ||
      typeof profile.description !== 'string' ||
      (key === 'generic' && !profile.enabled) ||
      (key === change?.key && profile.enabled !== change.enabled)
    )
      return false
  }
  const ids = new Set(snapshot.devices.map((d) => d.id))
  return result.rows.every(
    (row) =>
      ids.delete(row.id) &&
      profiles.get(row.key)?.enabled &&
      typeof row.source === 'string' &&
      Object.hasOwn(sourceLabels, row.source) &&
      typeof row.brand === 'string' &&
      typeof row.advice === 'string',
  )
}

export function useAdapters(
  data: Ref<Snapshot>,
  active: ComputedRef<boolean>,
  blocked: () => boolean,
  request: typeof ask,
) {
  const state = reactive({
    query: '',
    source: '' as Source | '',
    profile: '' as Key | '',
    busy: false,
    error: '',
    result: undefined as Reply | undefined,
  })
  const profiles = computed(() => {
    if (!state.result) return []
    const { profiles, rows } = state.result
    return keys.map((key) => ({
      ...profiles.find((p) => p.key === key)!,
      count: rows.filter((r) => r.key === key).length,
    }))
  })
  const matches = computed(() => {
    if (!state.result) return []
    const byId = new Map(state.result.rows.map((row) => [row.id, row]))
    return data.value.devices.map((device) => ({ ...byId.get(device.id)!, device }))
  })
  const filtered = computed(() => {
    const term = state.query.trim().toLowerCase()
    return matches.value.filter(
      ({ key, source, brand, device }) =>
        (!state.profile || key === state.profile) &&
        (!state.source || source === state.source) &&
        (!term ||
          [device.name, device.ip, device.model, device.group, brand].some((v) =>
            v?.toLowerCase().includes(term),
          )),
    )
  })
  function reset() {
    state.query = ''
    state.source = ''
    state.profile = ''
  }
  let generation = 0
  watch(
    () => (active.value ? data.value : null),
    (snapshot, previous) => {
      generation++
      state.result = undefined
      state.error = ''
      reset()
      if (snapshot && !previous) void load()
    },
    { deep: true, flush: 'sync' },
  )

  async function refresh(change?: Toggle) {
    if (state.busy || blocked() || !active.value) return
    const scope = generation
    const { project, demo } = data.value
    state.busy = true
    state.error = ''
    try {
      const result = await request<Reply>(change ? 'setAdapter' : 'adapters', {
        project,
        demo,
        ...change,
      })
      if (scope !== generation) return
      if (valid(result, data.value, change)) {
        state.result = { project, demo, rows: result.rows, profiles: result.profiles }
      } else {
        state.result = undefined
        state.error = '适配结果与当前项目不符，请重新读取。'
      }
    } catch {
      if (scope === generation) {
        state.result = undefined
        state.error = '无法确认当前品牌规则，请重新读取。'
      }
    } finally {
      state.busy = false
    }
  }
  function load() {
    return refresh()
  }
  function toggle(key: Key) {
    const current = profiles.value.find((p) => p.key === key)
    if (current && key !== 'generic') return refresh({ key, enabled: !current.enabled })
  }
  return reactive({ ...toRefs(state), profiles, filtered, reset, load, toggle })
}
