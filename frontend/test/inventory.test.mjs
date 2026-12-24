import test from 'node:test'
import assert from 'node:assert/strict'
import * as inventory from '../src/inventory.ts'
const devices = [
  {
    id: 1,
    ip: '192.0.2.104',
    name: '东门',
    group: '外围',
    status: 'online',
    serial: 'ABC-831',
    model: 'NVR',
  },
  { id: 2, ip: '192.0.2.20', name: '西门', group: '外围', status: 'error', model: 'IPC' },
  { id: 3, ip: '192.0.2.5', name: '东入口', group: '大堂', status: 'online', model: 'IPC' },
]
test('联合筛选、序列号搜索与数字地址排序', () => {
  assert.deepEqual(
    inventory.filterRows(devices, ' 东 ', '', 'online', 'ip', 1).map((r) => r.id),
    [3, 1],
  )
  assert.equal(inventory.filterRows(devices, 'abc-831', '外围', '', 'name', 1).length, 1)
  assert.equal(inventory.filterRows(devices, 'IPC', '外围', 'online', 'ip', 1).length, 0)
  assert.equal(devices[0].id, 1)
})
test('批量操作只包含当前可见范围中明确选中的记录', () => {
  assert.deepEqual(
    inventory.selectedRows(devices.slice(1), [1, 2]).map((r) => r.id),
    [2],
  )
  assert.deepEqual(inventory.selectedRows(devices, []), [])
})
