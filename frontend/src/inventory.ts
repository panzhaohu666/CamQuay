export type Status = 'online' | 'offline' | 'error' | 'unknown'
export interface Device {
  id: number
  name: string
  ip: string
  group: string
  port: number
  https: boolean
  model: string
  serial: string
  firmware: string
  status: Status
  detail: string
  checked: string
}
export interface Snapshot {
  project: number
  projects: { id: number; name: string }[]
  demo: boolean
  devices: Device[]
}

export type Order = 'ip' | 'name' | 'id' | 'group'
const natural = new Intl.Collator('zh-CN', { numeric: true })

export function filterRows(
  rows: Device[],
  query: string,
  group: string,
  status: string,
  sort: Order,
  direction: number,
) {
  const term = query.trim().toLowerCase()
  return rows
    .filter(
      (r) =>
        (!group || r.group === group) &&
        (!status || r.status === status) &&
        (!term ||
          [r.ip, r.name, r.group, r.serial, r.model, r.firmware].some((v) =>
            v?.toLowerCase().includes(term),
          )),
    )
    .sort((a, b) => direction * natural.compare(String(a[sort]), String(b[sort])))
}

export function selectedRows(rows: Device[], ids: number[]) {
  const selected = new Set(ids)
  return rows.filter((r) => selected.has(r.id))
}
