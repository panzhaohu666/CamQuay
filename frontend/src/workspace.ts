import { computed, ref, watch } from 'vue'
import { ask } from './bridge.ts'
import { useMonitor } from './monitor.ts'
import { useNetwork } from './network.ts'
import { useAcceptance } from './acceptance.ts'
import { useAdapters } from './adapters.ts'
import { useDiagnostics } from './diagnostics.ts'
import { useStorage } from './storage.ts'
import {
  filterRows,
  selectedRows,
  type Device,
  type Order,
  type Snapshot,
  type Status,
} from './inventory.ts'

export type Page =
  | 'inventory'
  | 'discover'
  | 'monitor'
  | 'video'
  | 'adapters'
  | 'config'
  | 'plan'
  | 'history'
  | 'storage'
  | 'report'
  | 'diagnostics'
type Dialog =
  | 'backup'
  | 'edit'
  | 'login'
  | 'group'
  | 'project'
  | 'demo'
  | 'remove'
  | 'check'
  | 'import'
  | 'regroup'
  | 'help'
  | 'export'
  | ''
type RecordRow = Pick<Device, 'id' | 'name' | 'ip' | 'detail' | 'status'>
type Task = { id: number; time: string; results: RecordRow[] }
type BackupCounts = { projects: number; devices: number; batches: number; bytes: number }
export const labels = { online: '在线', offline: '离线', error: '异常', unknown: '未检查' }
export function workspace() {
  const data = ref<Snapshot>({ demo: false, project: 1, projects: [], devices: [] })
  const page = ref<Page>('inventory'),
    modal = ref<Dialog>(''),
    busy = ref(''),
    error = ref(''),
    toast = ref('')
  const query = ref(''),
    zone = ref(''),
    status = ref<Status | ''>(''),
    ids = ref<number[]>([])
  const order = ref<Order>('id'),
    direction = ref(1),
    index = ref(1),
    size = ref(25)
  const field = ref(''),
    edit = ref<Partial<Device>>({}),
    incoming = ref<Partial<Device>[]>([])
  const source = ref('')
  const ungroup = ref(false)
  const discovering = ref(false)
  const configuring = ref(false)
  const loginDevice = ref<Device>()
  const loginDone = ref(false)
  const backupConsent = ref(false)
  const backupResult = ref<BackupCounts & { saved: boolean }>()
  const tasks = ref<Task[]>([]),
    taskIndex = ref(0)
  const progress = ref({ done: 0, total: 0, name: '' })
  const projectName = computed(
    () => data.value.projects.find((p) => p.id === data.value.project)?.name || '',
  )
  const groupSizes = computed(() => {
    const sizes = new Map<string, number>()
    for (const row of data.value.devices) sizes.set(row.group, (sizes.get(row.group) || 0) + 1)
    return sizes
  })
  const groups = computed(() => [...groupSizes.value.keys()].filter(Boolean).sort())
  const destination = computed(() => (ungroup.value ? '' : field.value.trim()))
  const canRegroup = computed(
    () =>
      groupSizes.value.has(source.value) &&
      source.value !== destination.value &&
      (ungroup.value || !!destination.value),
  )
  const filtered = computed(() =>
    filterRows(
      data.value.devices,
      query.value,
      zone.value,
      status.value,
      order.value,
      direction.value,
    ),
  )
  const selected = computed(() => selectedRows(filtered.value, ids.value))
  const pages = computed(() => Math.max(1, Math.ceil(filtered.value.length / size.value)))
  const visible = computed(() =>
    filtered.value.slice((index.value - 1) * size.value, index.value * size.value),
  )
  const selectedHere = computed(() => selectedRows(visible.value, ids.value).length)
  const reportRows = computed(() => (selected.value.length ? selected.value : filtered.value))
  const stats = computed(() => count(data.value.devices))
  const ready = computed(() => data.value.projects.length > 0)
  function applyResults(result: Snapshot) {
    data.value = result
    // A result can move a selected device outside the status or search filter.
    const kept = selected.value.map((row) => row.id)
    if (kept.length !== ids.value.length) ids.value = kept
    index.value = Math.min(index.value, pages.value)
  }
  const monitorPaused = computed(() =>
    ['config', 'report', 'adapters', 'diagnostics', 'storage'].includes(page.value),
  )
  const monitor = useMonitor(
    data,
    selected,
    () => !!busy.value || !!modal.value || discovering.value || monitorPaused.value,
    applyResults,
    ask,
  )
  const network = useNetwork(
    data,
    selected,
    computed(() => page.value === 'plan'),
    computed(() => monitor.active || monitor.running),
    ask,
    applyResults,
  )
  const occupied = computed(
    () => network.busy || configuring.value || discovering.value || monitor.running || !!busy.value,
  )
  const acceptance = useAcceptance(
    data,
    reportRows,
    computed(() => page.value === 'report'),
    () => occupied.value || !!modal.value,
    ask,
  )
  const adapters = useAdapters(
    data,
    computed(() => page.value === 'adapters'),
    () => occupied.value || !!modal.value,
    ask,
  )
  const diagnostics = useDiagnostics(
    computed(() => page.value === 'diagnostics'),
    () => occupied.value || !!modal.value,
    ask,
  )
  const storage = useStorage(
    data,
    reportRows,
    computed(() => page.value === 'storage'),
    () => occupied.value || !!modal.value,
    ask,
  )
  const panelBusy = computed(
    () => acceptance.busy || adapters.busy || diagnostics.busy || storage.busy,
  )
  const locked = computed(() => occupied.value || panelBusy.value)
  function canNavigate(dest: Page) {
    return (
      !locked.value ||
      (!panelBusy.value &&
        !network.busy &&
        !configuring.value &&
        monitor.running &&
        dest === 'monitor')
    )
  }
  watch(
    () => monitor.rounds,
    (round) => {
      if (round && page.value === 'history') void run('读取检查记录', loadHistory)
    },
  )
  watch(
    () => monitor.error,
    (reason) => {
      if (reason && page.value !== 'monitor') flash('监测已停止 · ' + reason)
    },
  )
  watch(
    () => monitor.changes,
    (changes) => {
      if (changes.length && page.value !== 'monitor')
        flash(
          changes[0].name + ' · ' + labels[changes[0].before] + ' → ' + labels[changes[0].after],
        )
    },
  )
  let timer: number
  function count(rows: { status: Status }[]) {
    const result = { online: 0, offline: 0, error: 0, unknown: 0 }
    for (const row of rows) result[row.status]++
    return result
  }
  function flash(text: string) {
    toast.value = text
    window.clearTimeout(timer)
    timer = window.setTimeout(() => (toast.value = ''), 3800)
  }
  function reset() {
    query.value = ''
    zone.value = ''
    status.value = ''
    ids.value = []
    index.value = 1
  }
  watch(
    [query, zone, status],
    () => {
      index.value = 1
      ids.value = []
    },
    { flush: 'sync' },
  )
  function selectAdapters() {
    if (locked.value || page.value !== 'adapters' || !adapters.filtered.length) return
    const matches = adapters.filtered.map((row) => row.id)
    reset()
    navigate('inventory')
    ids.value = matches
  }
  watch([size, order, direction], () => (index.value = 1))
  function sort(key: Order) {
    direction.value = order.value === key ? -direction.value : 1
    order.value = key
  }
  function togglePage() {
    const set = new Set(ids.value),
      on = selectedHere.value !== visible.value.length
    for (const row of visible.value) on ? set.add(row.id) : set.delete(row.id)
    ids.value = [...set]
  }
  function show(d: Dialog) {
    if (panelBusy.value || network.busy || configuring.value) return
    if (d === 'backup' && (data.value.demo || locked.value || !ready.value)) return
    backupResult.value = undefined
    backupConsent.value = false
    error.value = ''
    field.value = ''
    if (d === 'regroup') {
      source.value = zone.value || groups.value[0] || ''
      ungroup.value = false
    }
    loginDevice.value = undefined
    loginDone.value = false
    modal.value = d
  }
  function previewLogin(row: Device) {
    show('login')
    loginDevice.value = row
  }
  function readOne() {
    const row = loginDevice.value
    if (!row || loginDone.value || busy.value) return
    const { project, demo } = data.value
    if (!demo && !row.https) return editor(row)
    return run(demo ? '模拟读取设备信息' : '等待授权并读取设备信息', async () => {
      const result = await ask<Snapshot | null>('login', {
        project,
        device: row.id,
        ip: row.ip,
        port: row.port,
        https: row.https,
        demo,
        confirmed: true,
      })
      if (!result) return
      const updated = result.devices.find((d) => d.id === row.id)
      if (result.project !== project || result.demo !== demo || !updated)
        throw new Error('设备清单已变化，请重新选择设备。')
      applyResults(result)
      loginDevice.value = updated
      loginDone.value = true
    })
  }
  function editor(row?: Partial<Device>) {
    edit.value = { port: 80, https: false, name: '', group: zone.value, ip: '', ...row }
    show('edit')
  }
  async function run(title: string, work: () => Promise<void>) {
    if (locked.value) return
    busy.value = title
    error.value = ''
    progress.value = { done: 0, total: 0, name: '' }
    try {
      await work()
    } catch (e) {
      error.value = e instanceof Error ? e.message : String(e)
    } finally {
      busy.value = ''
    }
  }
  function manageBackup(action: 'backup' | 'verifyBackup') {
    const snapshot = data.value
    const saved = action === 'backup'
    if (snapshot.demo || modal.value !== 'backup' || (saved && !backupConsent.value)) return
    return run(saved ? '正在备份全部项目' : '正在校验备份', async () => {
      backupResult.value = undefined
      const counts = await ask<BackupCounts | null>(action, {
        project: snapshot.project,
        demo: false,
        confirmed: true,
      })
      if (counts === null || snapshot !== data.value || modal.value !== 'backup') return
      const { projects, devices, batches, bytes } = counts
      if (
        ![projects, devices, batches, bytes].every((n) => Number.isSafeInteger(n) && n >= 0) ||
        !projects ||
        !bytes
      )
        throw new Error('备份统计不完整，请重新校验。')
      backupResult.value = { projects, devices, batches, bytes, saved }
    })
  }
  async function loadHistory() {
    tasks.value = []
    taskIndex.value = 0
    tasks.value = await ask<Task[]>('history')
  }
  function navigate(dest: Page) {
    if (!canNavigate(dest)) return
    toast.value = ''
    show('')
    page.value = dest
    if (dest === 'history') void run('读取检查记录', loadHistory)
  }
  async function mutate(action: string, payload: object = {}, message = '') {
    await run(action === 'check' ? '正在检查设备' : '正在处理', async () => {
      data.value = await ask<Snapshot>(action, payload, (event) => (progress.value = event))
      show('')
      reset()
      if (action === 'check') {
        page.value = 'history'
        await loadHistory()
      } else if (action !== 'save' || page.value !== 'discover') page.value = 'inventory'
      if (message) flash(message)
    })
  }
  function accept() {
    const keys = selected.value.map((d) => d.id)
    switch (modal.value) {
      case 'edit':
        return mutate('save', { rows: [edit.value] }, '设备台账已更新')
      case 'login':
        return readOne()
      case 'project':
        return mutate('project', { name: field.value }, '已创建项目')
      case 'demo':
        return mutate('demo', { enabled: !data.value.demo })
      case 'group':
        return mutate('group', { ids: keys, group: field.value }, '已更新分组')
      case 'regroup':
        if (!canRegroup.value) return
        return mutate(
          'regroup',
          {
            project: data.value.project,
            demo: data.value.demo,
            confirmed: true,
            source: source.value,
            destination: destination.value,
            count: groupSizes.value.get(source.value),
          },
          '已更新整组设备',
        )
      case 'remove':
        return mutate('remove', { ids: keys }, '已从台账移除')
      case 'check':
        return mutate('check', { ids: keys, confirmed: true }, '检查完成，已记录逐台结果')
      case 'import':
        return mutate(
          'save',
          { rows: incoming.value },
          '已导入 ' + incoming.value.length + ' 台设备',
        )
    }
  }
  function loadFile() {
    return run('读取文件', async () => {
      const rows = await ask<Partial<Device>[] | null>('import')
      if (rows) {
        incoming.value = rows
        show('import')
      }
    })
  }
  function output(format: string, template = false) {
    return run('准备文件', async () => {
      const n = await ask<number | null>(template ? 'template' : 'export', {
        format,
        ids: reportRows.value.map((r) => r.id),
      })
      if (n !== null) {
        show('')
        flash(template ? '导入模板已保存' : '已导出 ' + n + ' 台设备的台账')
      }
    })
  }
  return {
    data,
    page,
    modal,
    busy,
    error,
    toast,
    query,
    zone,
    status,
    ids,
    order,
    direction,
    index,
    size,
    field,
    edit,
    loginDevice,
    loginDone,
    backupConsent,
    backupResult,
    manageBackup,
    incoming,
    monitor,
    monitorPaused,
    acceptance,
    adapters,
    diagnostics,
    storage,
    selectAdapters,
    locked,
    canNavigate,
    configuring,
    discovering,
    source,
    destination,
    groupSizes,
    ungroup,
    canRegroup,
    tasks,
    taskIndex,
    network,
    progress,
    projectName,
    groups,
    filtered,
    selected,
    pages,
    visible,
    selectedHere,
    reportRows,
    stats,
    ready,
    count,
    reset,
    sort,
    togglePage,
    show,
    editor,
    previewLogin,
    navigate,
    mutate,
    accept,
    loadFile,
    output,
  }
}
