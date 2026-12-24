<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Calculator,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Clock3,
  Database,
  Download,
  HardDrive,
  Layers,
  RotateCcw,
  ShieldCheck,
} from 'lucide-vue-next'
import { bitrates, type useStorage } from './storage'

const props = defineProps<{
  ui: ReturnType<typeof useStorage>
  size: number
  selected: boolean
  locked: boolean
}>()
defineEmits<{ inventory: [] }>()
const report = computed(() => props.ui.report)
const settings = computed(() => props.ui.settings)
const page = ref(1)
const perPage = 50
const pages = computed(() => Math.max(1, Math.ceil(settings.value.groups.length / perPage)))
const start = computed(() => (page.value - 1) * perPage)
const rows = computed(() => settings.value.groups.slice(start.value, start.value + perPage))
watch(pages, () => (page.value = 1))
const cards = [
  { key: 'dailyGB', label: '每日录像', unit: 'GB', icon: Clock3 },
  { key: 'rawTB', label: '原始容量', unit: 'TB', icon: Database },
  { key: 'requiredTB', label: '含余量总计', unit: 'TB', icon: Layers },
  { key: 'disks', label: '预计盘数', unit: '块', icon: HardDrive },
] as const
function capacity(n: number) {
  return n.toLocaleString('zh-CN', { maximumFractionDigits: n < 1 ? 7 : 2 })
}
function share(index: number) {
  if (!report.value) return 0
  return (100 * report.value.groups[index + start.value].rawTB) / report.value.rawTB
}
function groupName(group: string) {
  if (!group) return '未分组'
  return group === '未分组' ? '「未分组」' : group
}
</script>
<template>
  <section
    class="storage"
    :aria-busy="ui.busy"
    :data-storage-ready="report && !ui.busy ? '' : undefined"
    :data-storage-days-result="report?.days"
  >
    <div v-if="!size" class="panel empty">
      <HardDrive />
      <h2>当前范围没有设备</h2>
      <p>请在台账中添加设备或调整筛选条件。勾选设备后，仅估算勾选范围。</p>
      <button class="primary" :disabled="locked" @click="$emit('inventory')">前往设备台账</button>
    </div>
    <template v-else>
      <div class="metrics">
        <div v-for="card in cards" :key="card.key" class="panel metric" :class="card.key">
          <span class="row"><component :is="card.icon" />{{ card.label }}</span>
          <div class="row value">
            <b v-if="!report">—</b>
            <b v-else-if="card.key === 'disks'" :data-storage-disks="report.disks">{{
              report.disks
            }}</b>
            <b
              v-else
              :title="String(report[card.key])"
              :class="{ long: capacity(report[card.key]).length > 10 }"
              >{{ capacity(report[card.key]) }}</b
            >
            <small>{{ card.unit }}</small>
          </div>
        </div>
      </div>
      <div class="panel controls">
        <div class="row scope">
          <strong>{{ selected ? '台账勾选' : '筛选范围' }} · {{ size }} 台</strong>
          <span
            >{{ settings.groups.length }} 组
            <template v-if="report">· {{ report.streams }} 路</template></span
          >
          <button class="link" :disabled="locked" @click="$emit('inventory')">调整范围</button>
          <span class="right" role="status" aria-live="polite">
            <span class="row" v-if="ui.busy"><span class="spin" />正在处理</span>
            <span class="bad" v-else-if="ui.invalid || ui.error">{{ ui.invalid || ui.error }}</span>
            <span class="row saved" v-else-if="ui.exported" data-storage-exported
              ><CircleCheck />已导出估算表</span
            >
            <span class="pending" v-else-if="!report">参数已变更，请重新计算</span>
            <template v-else>已按当前参数估算</template>
          </span>
        </div>
        <div class="row params">
          <label
            >留存
            <input
              type="number"
              data-storage-days
              min="1"
              max="365"
              required
              v-model.number="settings.days"
              :disabled="locked"
              aria-label="留存天数"
            />
            天</label
          >
          <label
            >加算余量
            <input
              type="number"
              min="0"
              max="50"
              required
              v-model.number="settings.margin"
              :disabled="locked"
              aria-label="加算余量百分比"
            />
            %</label
          >
          <label
            >单盘
            <input
              type="number"
              min="1"
              max="100"
              required
              v-model.number="settings.diskTB"
              :disabled="locked"
              aria-label="单盘标称容量 TB"
            />
            TB</label
          >
          <button
            data-recalculate-storage
            :disabled="locked || !!ui.invalid"
            :class="[report ? 'tint' : 'primary', 'right']"
            @click="ui.load()"
          >
            <Calculator />重新计算
          </button>
          <button
            data-export-storage
            :disabled="locked || !report"
            class="primary"
            @click="ui.exportReport()"
          >
            <Download />导出估算表
          </button>
        </div>
      </div>
      <div class="panel groups">
        <div class="row presets">
          <strong>全组码率预设</strong>
          <div class="row options">
            <button
              v-for="rate in bitrates"
              :key="rate"
              :disabled="locked"
              :class="{ tint: settings.groups.every((g) => g.kbps === rate) }"
              :title="'所有组单路平均码率设为 ' + rate + ' kbps'"
              @click="ui.preset(rate)"
            >
              {{ rate }}
            </button>
          </div>
          kbps
          <button
            v-if="settings.groups.length > 1"
            class="link right"
            :disabled="locked || !!ui.invalid"
            title="将第一组的每台通道数、单路码率和每日时长应用到全部分组"
            @click="ui.applyFirst()"
          >
            全组沿用首行
          </button>
          <button
            class="plain"
            :class="{ right: settings.groups.length === 1 }"
            :disabled="locked"
            @click="ui.reset()"
          >
            <RotateCcw />恢复默认
          </button>
        </div>
        <div class="scroll" :key="page">
          <table>
            <thead>
              <tr>
                <th>分组 / 台数</th>
                <th>每台通道</th>
                <th title="单路平均码率，单位 kbps">单路 kbps</th>
                <th>小时 / 天</th>
                <th>原始 TB</th>
                <th>容量占比</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(g, i) in rows" :key="g.group">
                <td>
                  <div class="row group">
                    <strong :title="groupName(g.group)">{{ groupName(g.group) }}</strong
                    ><small>{{ g.count }} 台</small>
                  </div>
                </td>
                <td>
                  <input
                    type="number"
                    required
                    min="1"
                    max="64"
                    v-model.number="g.channels"
                    :disabled="locked"
                    :aria-label="groupName(g.group) + '每台通道数'"
                  />
                </td>
                <td>
                  <input
                    type="number"
                    required
                    min="64"
                    max="65536"
                    v-model.number="g.kbps"
                    :disabled="locked"
                    :aria-label="groupName(g.group) + '单路平均码率 kbps'"
                  />
                </td>
                <td>
                  <input
                    type="number"
                    required
                    min="1"
                    max="24"
                    v-model.number="g.hours"
                    :disabled="locked"
                    :aria-label="groupName(g.group) + '每日录像小时数'"
                  />
                </td>
                <td>{{ report ? capacity(report.groups[start + i].rawTB) : '—' }}</td>
                <td>
                  <div class="row share" v-if="report">
                    <div class="track"><div :style="{ width: share(i) + '%' }" /></div>
                    <span>{{ share(i) < 0.1 ? '<0.1' : share(i).toFixed(1) }}%</span>
                  </div>
                  <template v-else>—</template>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <footer>
          <ShieldCheck /><span
            >预设仅供估算，未实测设备。十进制容量，不含 RAID、格式化等损耗。</span
          >
          <template v-if="pages > 1">
            <button
              class="icon right"
              aria-label="上一页"
              :disabled="locked || page === 1"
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
  </section>
</template>

<style scoped>
.storage {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 14px;
  overflow: auto;
}
.metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 13px;
}
.metric {
  padding: 15px 20px;
  gap: 8px;
  --tone: var(--blue);
}
.rawTB {
  --tone: #8660d5;
}
.requiredTB {
  --tone: #008b74;
}
.disks {
  --tone: #ca760b;
}
.metric > span {
  font-size: 13px;
  color: var(--weak);
  gap: 7px;
}
.metric svg {
  color: var(--tone);
}
.value {
  gap: 6px;
  align-items: baseline;
}
.value b {
  font-size: clamp(21px, 1.9vw, 28px);
  font-weight: 650;
  line-height: 1.2;
}
.value .long {
  font-size: 17px;
}
.value small,
.scope,
.presets,
.group small {
  color: var(--weak);
}
.controls {
  flex: none;
  gap: 13px;
  padding: 15px 19px;
}
.scope,
.params,
.presets {
  gap: 15px;
  font-size: 13px;
}
.scope strong,
.presets strong {
  color: var(--blue);
  white-space: nowrap;
}
.scope button {
  flex-shrink: 0;
}
.scope .right {
  overflow-wrap: anywhere;
  text-align: right;
}
.saved,
footer svg {
  color: #008b74;
}
.pending {
  color: #ba6808;
}
.params label {
  display: flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
}
input {
  padding: 0 7px;
  width: 70px;
  height: 34px;
}
input:invalid {
  border-color: #d45454;
}
.groups {
  min-height: 225px;
}
.presets {
  padding: 13px 18px;
  gap: 10px;
}
.presets .plain,
.options button {
  height: 30px;
}
.options {
  gap: 5px;
}
.options button {
  padding: 0 11px;
  font-size: 13px;
}
table {
  table-layout: fixed;
}
th:first-child {
  width: 23%;
}
th:nth-child(2),
th:nth-child(4) {
  width: 12%;
}
th:nth-child(3) {
  width: 15%;
}
th:nth-child(5) {
  width: 15%;
}
th:first-child,
td:first-child {
  padding-left: 19px;
}
td:last-child {
  padding-right: 19px;
}
td {
  height: 54px;
}
td input {
  width: 100%;
  max-width: 120px;
}
.group strong {
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
}
.group small {
  white-space: nowrap;
}
.track {
  background: var(--line);
  border-radius: 4px;
  height: 7px;
  flex: 1;
  overflow: hidden;
}
.track div {
  background: var(--blue);
  border-radius: 4px;
  height: 100%;
  min-width: 2px;
}
.share span {
  width: 48px;
  text-align: right;
}
@media (max-width: 1100px), (max-height: 790px) {
  .storage,
  .metrics {
    gap: 10px;
  }
  .metric {
    padding: 12px 15px;
    gap: 6px;
  }
  .controls {
    padding: 11px 14px;
    gap: 9px;
  }
  .params {
    gap: 11px;
  }
  .params button {
    padding: 0 10px;
  }
  .presets {
    padding: 9px 14px;
  }
  th:first-child,
  td:first-child {
    padding-left: 14px;
  }
  td:last-child {
    padding-right: 14px;
  }
  td {
    height: 46px;
  }
  footer {
    font-size: 12px;
    height: 40px;
  }
}
@media (max-width: 950px) {
  .params,
  .scope,
  .presets {
    gap: 7px;
    flex-wrap: wrap;
  }
  .params input {
    width: 59px;
  }
  .params button svg {
    display: none;
  }
  .metric {
    padding: 10px;
  }
  .value b {
    font-size: 18px;
  }
  .value .long {
    font-size: 13px;
  }
  .options button {
    padding: 0 7px;
  }
  .share {
    gap: 2px;
  }
  td input {
    padding-inline: 3px;
  }
}
</style>
