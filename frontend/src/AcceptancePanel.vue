<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Box,
  CircleAlert,
  CircleCheck,
  Clock3,
  Download,
  FileSpreadsheet,
  FlaskConical,
  Folders,
  GitCompareArrows,
  ChevronLeft,
  ChevronRight,
} from 'lucide-vue-next'
import { labels } from './workspace'
import type { useAcceptance } from './acceptance'
import type { Status } from './inventory'

const props = defineProps<{
  ui: ReturnType<typeof useAcceptance>
  demo: boolean
  locked: boolean
  selected: boolean
  size: number
  total: number
}>()
defineEmits<{ inventory: []; output: [format: 'xlsx' | 'csv'] }>()
const cards = [
  { key: 'all', name: '全部设备', icon: Box, color: 'total' },
  { key: 'ok', name: '正常', icon: CircleCheck, color: 'online' },
  { key: 'review', name: '待复核', icon: Clock3, color: 'error' },
  { key: 'issue', name: '异常', icon: CircleAlert, color: 'offline' },
] as const
const comparison = {
  none: '未对比',
  same: '一致',
  changed: '有差异',
  unmatched: '无匹配',
  ambiguous: '匹配歧义',
  missing: '仅基准',
}
const baseline = { none: '未选择基准', demo: '示例基准', file: '文件基准' }
const report = computed(() => props.ui.report)
const tab = ref<'health' | 'differences' | 'matches'>('health')
const health = ref<(typeof cards)[number]['key']>('all')
const status = ref<Status | ''>('')
const page = ref(1)
const pageSize = 50
const counts = computed(() => {
  const stats = { all: 0, ok: 0, review: 0, issue: 0, changed: 0 }
  for (const row of report.value?.rows ?? []) {
    stats.all++
    stats[row.health]++
    if (row.comparison === 'changed') stats.changed++
  }
  return stats
})
const devices = computed(
  () =>
    report.value?.rows.filter(
      (row) =>
        (health.value === 'all' || row.health === health.value) &&
        (!status.value || row.status === status.value),
    ) ?? [],
)
const differences = computed(() => report.value?.differences ?? [])
const matches = computed(() => [
  ...(report.value?.rows.filter(
    (row) => row.comparison === 'unmatched' || row.comparison === 'ambiguous',
  ) ?? []),
  ...(report.value?.missing.map((row) => ({ ...row, comparison: 'missing' as const })) ?? []),
])
const tabs = computed(
  () =>
    [
      { key: 'health', name: '健康明细', count: devices.value.length },
      { key: 'differences', name: '字段差异', count: differences.value.length },
      { key: 'matches', name: '匹配待核对', count: matches.value.length },
    ] as const,
)
const pages = computed(() =>
  Math.max(1, Math.ceil(tabs.value.find((t) => t.key === tab.value)!.count / pageSize)),
)
function visible<T>(items: readonly T[]) {
  return items.slice((page.value - 1) * pageSize, page.value * pageSize)
}
function filterHealth(key: typeof health.value) {
  tab.value = 'health'
  health.value = key
  status.value = ''
}
watch(
  report,
  (r) => {
    tab.value =
      r && r.baseline !== 'none'
        ? !r.differences.length && matches.value.length
          ? 'matches'
          : 'differences'
        : 'health'
    health.value = 'all'
    status.value = ''
    page.value = 1
  },
  { immediate: true },
)
watch([tab, health, status], () => (page.value = 1))
</script>

<template>
  <section
    class="acceptance"
    :aria-busy="ui.busy"
    :data-acceptance-ready="report && !ui.busy ? '' : undefined"
    :data-baseline-demo="report?.baseline === 'demo' && !ui.busy ? '' : undefined"
  >
    <div class="panel empty" v-if="!size">
      <FileSpreadsheet />
      <h2>当前范围没有设备</h2>
      <p>请在设备台账中添加设备或调整筛选条件。勾选设备后，仅分析勾选范围。</p>
      <button class="primary" @click="$emit('inventory')">前往设备台账</button>
    </div>
    <template v-else>
      <div class="panel toolbar">
        <div class="row">
          <Folders />
          <h2>{{ size === total ? '全项目' : '部分设备' }} · {{ size }} 台</h2>
          <button class="link" :disabled="locked" @click="$emit('inventory')">
            {{ selected ? '调整勾选' : '调整范围' }}
          </button>
          <div class="spacer" />
          <button :disabled="locked" @click="$emit('output', 'xlsx')">
            <FileSpreadsheet />台账 Excel
          </button>
          <button :disabled="locked" @click="$emit('output', 'csv')">台账 CSV</button>
          <button
            data-export-acceptance
            class="primary"
            :disabled="locked || !report"
            @click="ui.exportReport()"
          >
            <Download />导出验收报告
          </button>
        </div>
        <p>
          仅根据台账和最近检查离线分析。检查超过 24
          小时需复核。此页不读取设备设置，报告不能替代现场签收。
        </p>
      </div>
      <div v-if="!report" class="panel empty">
        <template v-if="ui.busy"><span class="spin" />正在分析台账</template>
        <template v-else>
          <CircleAlert />
          <p role="alert">{{ ui.error || '台账范围已变化，请重新分析。' }}</p>
          <div class="row">
            <button :disabled="locked" @click="ui.load('file')">选择基准台账</button>
            <button class="primary" :disabled="locked" @click="ui.load('none')">重新分析</button>
          </div>
        </template>
      </div>
      <template v-else>
        <div class="metrics">
          <button
            v-for="card in cards"
            :key="card.key"
            :class="['stat', card.color, { chosen: tab === 'health' && health === card.key }]"
            :aria-pressed="tab === 'health' && health === card.key"
            :disabled="locked"
            @click="filterHealth(card.key)"
          >
            <span class="stat-icon"><component :is="card.icon" /></span>
            <div>
              <small>{{ card.name }}</small
              ><b>{{ counts[card.key] }}</b>
            </div>
          </button>
        </div>
        <div class="panel results">
          <div class="row baseline">
            <GitCompareArrows />
            <strong>{{ baseline[report.baseline] }}</strong>
            <small v-if="report.baseline === 'none'">可对比旧版标准台账 Excel / CSV</small>
            <small v-else>{{ counts.changed }} 台有差异 · {{ differences.length }} 个字段</small>
            <div class="spacer" />
            <button :disabled="locked" @click="ui.load('file')">选择基准台账</button>
            <button v-if="demo" data-demo-baseline :disabled="locked" @click="ui.load('demo')">
              <FlaskConical />示例基准
            </button>
            <button
              v-if="report.baseline !== 'none'"
              class="link"
              :disabled="locked"
              @click="ui.load('none')"
            >
              清除
            </button>
          </div>
          <div class="row tabs">
            <button
              v-for="item in tabs"
              :key="item.key"
              :aria-pressed="tab === item.key"
              :disabled="locked || (item.key !== 'health' && report.baseline === 'none')"
              @click="tab = item.key"
            >
              {{ item.name }} <b>{{ item.count }}</b>
            </button>
            <div class="spacer" />
            <select
              v-if="tab === 'health'"
              v-model="status"
              aria-label="最近检查状态"
              :disabled="locked"
            >
              <option value="">全部检查状态</option>
              <option v-for="(name, key) in labels" :key="key" :value="key">{{ name }}</option>
            </select>
            <small v-else
              >{{ report.whole ? '全项目' : '部分设备 · 不统计仅基准设备' }} ·
              差异不影响健康分类</small
            >
          </div>
          <div class="scroll" :key="[tab, page, health, status].join('-')">
            <table v-if="tab === 'health'">
              <thead>
                <tr>
                  <th class="device-col">设备 / IP 地址</th>
                  <th class="status-col">健康</th>
                  <th class="check-col">最近检查</th>
                  <th>问题与建议</th>
                  <th class="compare-col">台账对比</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="row in visible(devices)" :key="row.id">
                  <td>
                    {{ row.name }}<small class="mono">{{ row.ip }}</small>
                  </td>
                  <td>
                    <span
                      :class="[
                        'badge',
                        row.health === 'ok'
                          ? 'online'
                          : row.health === 'issue'
                            ? 'offline'
                            : 'error',
                      ]"
                    >
                      <i />{{ cards.find((c) => c.key === row.health)?.name }}
                    </span>
                  </td>
                  <td>
                    {{ labels[row.status] }}<small>{{ row.checked || '—' }}</small>
                  </td>
                  <td>
                    {{ row.reasons.join('、') || '—'
                    }}<small v-if="row.advice.length">{{ row.advice.join('。') }}</small>
                  </td>
                  <td>{{ comparison[row.comparison] }}</td>
                </tr>
                <tr v-if="!devices.length">
                  <td colspan="5" class="message">没有符合筛选条件的设备</td>
                </tr>
              </tbody>
            </table>
            <table v-else-if="tab === 'differences'">
              <thead>
                <tr>
                  <th class="device-col">设备名称</th>
                  <th class="ip-col">当前 IP 地址</th>
                  <th class="field-col">字段</th>
                  <th>基准值</th>
                  <th>当前值</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, i) in visible(differences)" :key="i">
                  <td>{{ row.name }}</td>
                  <td class="mono">{{ row.ip }}</td>
                  <td>{{ row.field }}</td>
                  <td>{{ row.before || '（空）' }}</td>
                  <td class="changed">{{ row.after || '（空）' }}</td>
                </tr>
                <tr v-if="!differences.length">
                  <td class="message" colspan="5">已匹配的设备没有字段差异</td>
                </tr>
              </tbody>
            </table>
            <table v-else>
              <thead>
                <tr>
                  <th class="device-col">设备名称</th>
                  <th class="ip-col">IP 地址</th>
                  <th class="field-col">对比结果</th>
                  <th>核对建议</th>
                </tr>
              </thead>
              <tbody>
                <tr v-for="(row, i) in visible(matches)" :key="i">
                  <td>{{ row.name }}</td>
                  <td class="mono">{{ row.ip }}</td>
                  <td>{{ comparison[row.comparison] }}</td>
                  <td>
                    {{
                      row.comparison === 'missing'
                        ? '仅在基准台账中找到，请确认是否已移除。'
                        : row.comparison === 'unmatched'
                          ? '基准中无匹配记录，请核对新增设备。'
                          : '请核实两份台账的序列号及 IP 地址。'
                    }}
                  </td>
                </tr>
                <tr v-if="!matches.length">
                  <td class="message" colspan="4">当前范围没有需要核对的匹配项</td>
                </tr>
              </tbody>
            </table>
          </div>
          <footer aria-live="polite">
            <span v-if="ui.busy" class="row"><span class="spin" />正在处理</span>
            <strong v-else-if="ui.exported" data-acceptance-exported
              >已导出 {{ size }} 台验收报告</strong
            >
            <span v-else>{{ report.generated }}</span>
            <span>筛选仅影响查看 · 文件含 IP 和序列号，请妥善保管</span>
            <template v-if="pages > 1">
              <button
                class="icon right"
                aria-label="上一页"
                :disabled="locked || page <= 1"
                @click="page--"
              >
                <ChevronLeft />
              </button>
              {{ page }} / {{ pages }}
              <button
                class="icon"
                aria-label="下一页"
                :disabled="locked || page >= pages"
                @click="page++"
              >
                <ChevronRight />
              </button>
            </template>
          </footer>
        </div>
      </template>
    </template>
  </section>
</template>

<style scoped>
.acceptance {
  display: flex;
  flex: 1;
  min-height: 0;
  flex-direction: column;
  gap: 14px;
  overflow: auto;
}
.toolbar {
  flex: none;
  padding: 16px 20px;
  gap: 8px;
}
.toolbar .row > svg,
.baseline > svg,
.changed {
  color: var(--blue);
}
h2 {
  font-size: 16px;
}
p,
small,
.link {
  font-size: 13px;
}
small,
.message {
  color: var(--weak);
}
.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 13px;
}
.stat {
  height: 86px;
}
.results {
  min-height: 265px;
}
.baseline,
.tabs {
  flex: none;
  padding: 12px 18px;
}
.baseline {
  background: #f7faff;
  border-bottom: 1px solid var(--line);
}
.baseline button,
.tabs select {
  height: 33px;
  font-size: 13px;
}
.tabs {
  gap: 18px;
  padding-block: 0;
  height: 54px;
}
.tabs button {
  height: 100%;
  border: 0;
  border-bottom: 3px solid transparent;
  border-radius: 0;
  padding: 0;
  background: transparent;
  color: #536580;
}
.tabs button[aria-pressed='true'] {
  color: var(--blue);
  border-bottom-color: var(--blue);
  font-weight: 600;
}
.tabs b {
  font-size: 12px;
  background: #eef3fb;
  border-radius: 8px;
  padding: 2px 7px;
}
table {
  table-layout: fixed;
}
th:first-child,
td:first-child {
  padding-left: 19px;
}
.device-col {
  width: 22%;
}
.status-col {
  width: 92px;
}
.check-col {
  width: 170px;
}
.compare-col {
  width: 95px;
}
.ip-col {
  width: 154px;
}
.field-col {
  width: 14%;
}
td {
  line-height: 1.55;
  padding-block: 8px;
}
td small {
  display: block;
  font-size: 12px;
}
.message {
  text-align: center;
  padding-block: 36px;
}
footer {
  gap: 16px;
}
footer strong {
  color: #00825e;
}
@media (max-width: 1190px), (max-height: 760px) {
  .acceptance,
  .metrics {
    gap: 10px;
  }
  .toolbar {
    padding: 12px 15px;
    gap: 6px;
  }
  .row {
    gap: 8px;
  }
  .toolbar button,
  .baseline button,
  .tabs select {
    height: 32px;
    padding-inline: 10px;
    font-size: 13px;
  }
  .toolbar .link,
  .baseline .link {
    padding-inline: 0;
  }
  .metrics .stat {
    height: 68px;
    justify-content: flex-start;
    text-align: left;
    padding-inline: 17px;
  }
  .metrics .stat-icon {
    display: grid;
  }
  .stat b {
    font-size: 22px;
    margin-top: 1px;
  }
  .baseline {
    padding: 9px 14px;
  }
  .tabs {
    height: 45px;
    padding-inline: 14px;
    gap: 14px;
  }
  .tabs select {
    height: 29px;
  }
  p,
  small,
  footer {
    font-size: 12px;
  }
  th {
    height: 36px;
  }
  th:first-child,
  td:first-child {
    padding-left: 15px;
  }
  .ip-col {
    width: 135px;
  }
  .check-col {
    width: 145px;
  }
  .status-col,
  .compare-col {
    width: 80px;
  }
  footer {
    height: 38px;
    padding-inline: 14px;
    gap: 10px;
  }
}
@media (max-width: 930px) {
  .row {
    flex-wrap: wrap;
  }
  .tabs,
  footer {
    height: auto;
    min-height: 42px;
  }
  .tabs button {
    height: 38px;
  }
  footer {
    flex-wrap: wrap;
    padding-block: 5px;
  }
  .metrics .stat {
    padding-inline: 9px;
  }
}
</style>
