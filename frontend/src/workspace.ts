import { computed, ref, watch } from 'vue'
import { ask } from './bridge.ts'
import {
  filterRows,
  selectedRows,
  type Device,
  type Order,
  type Snapshot,
  type Status,
} from './inventory.ts'

export type Page = 'inventory' | 'plan' | 'history' | 'report'
type Dialog =
  | 'edit'
  | 'login'
  | 'group'
  | 'project'
  | 'demo'
  | 'remove'
  | 'check'
  | 'import'
  | 'listen'
  | 'found'
  | 'help'
  | 'export'
  | ''
type RecordRow = Pick<Device, 'id' | 'name' | 'ip' | 'detail' | 'status'>
type Task = { id: number; time: string; results: RecordRow[] }
type Proposal = { id: number; name: string; ip: string; next: string; conflict: string }
type Hint = Pick<Device, 'ip' | 'port' | 'https'>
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
    incoming = ref<Partial<Device>[]>([]),
    found = ref<Hint[]>([])
  const loginDevice = ref<Device>()
  const loginDone = ref(false)
  const tasks = ref<Task[]>([]),
    taskIndex = ref(0),
    start = ref('192.168.1.101'),
    prefix = ref(24)
  const proposal = ref<Proposal[]>([]),
    progress = ref({ done: 0, total: 0, name: '' })
  const projectName = computed(
    () => data.value.projects.find((p) => p.id === data.value.project)?.name || '',
  )
  const groups = computed(() =>
    [...new Set(data.value.devices.map((r) => r.group).filter(Boolean))].sort(),
  )
  const filtered = computed(() =>
    filterRows(data.value.devices, query.value, zone.value, status.value, order.value, direction.value),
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
    proposal.value = []
  }
  watch([query, zone, status], () => {
    index.value = 1
    ids.value = []
  })
  watch([size, order, direction], () => (index.value = 1))
  watch([ids, start, prefix, order, direction], () => (proposal.value = []), { deep: true })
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
    error.value = ''
    field.value = ''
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
      data.value = result
      loginDevice.value = updated
      loginDone.value = true
      // A changed status or model can move the device outside the current filter.
      ids.value = selected.value.map((d) => d.id)
      index.value = Math.min(index.value, pages.value)
    })
  }
  function editor(row?: Partial<Device>) {
    edit.value = { port: 80, https: false, name: '', group: zone.value, ip: '', ...row }
    show('edit')
  }
  async function run(title: string, work: () => Promise<void>) {
    if (busy.value) return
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
  async function loadHistory() {
    tasks.value = []
    taskIndex.value = 0
    tasks.value = await ask<Task[]>('history')
  }
  function navigate(dest: Page) {
    page.value = dest
    show('')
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
      } else page.value = 'inventory'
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
      case 'remove':
        return mutate('remove', { ids: keys }, '已从台账移除')
      case 'check':
        return mutate('check', { ids: keys, confirmed: true }, '检查完成，已记录逐台结果')
      case 'import':
        return mutate('save', { rows: incoming.value }, '已导入 ' + incoming.value.length + ' 台设备')
      case 'listen':
        return run('接收设备公告，最多 8 秒', async () => {
          found.value = await ask<Hint[]>('listen', { confirmed: true })
          show('found')
        })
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
        flash(template ? '导入模板已保存' : '已导出 ' + n + ' 台设备的交付报告')
      }
    })
  }
  function plan() {
    return run('检查地址冲突', async () => {
      proposal.value = await ask<Proposal[]>('plan', {
        ids: selected.value.map((r) => r.id),
        start: start.value,
        prefix: prefix.value,
      })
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
    incoming,
    found,
    tasks,
    taskIndex,
    start,
    prefix,
    proposal,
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
    plan,
  }
}
