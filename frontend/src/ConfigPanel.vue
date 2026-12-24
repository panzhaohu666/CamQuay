<script setup lang="ts">
import { computed, ref, toRef, watch } from 'vue'
import {
  ArrowRight,
  ArrowRightLeft,
  CheckCircle2,
  ChevronRight,
  ClipboardCheck,
  Clock3,
  FilePenLine,
  Gauge,
  ListChecks,
  Monitor,
  ShieldAlert,
  Square,
  X,
} from 'lucide-vue-next'
import { ask } from './bridge'
import { statusLabels, useConfig, type ConfigKind } from './config'
import type { Snapshot, Device } from './inventory'

const props = defineProps<{ snapshot: Snapshot; selected: Device[] }>()
const emit = defineEmits<{ busy: [value: boolean]; inventory: [] }>()
const ui = useConfig(toRef(props, 'snapshot'), toRef(props, 'selected'), ask, (busy) =>
  emit('busy', busy),
)
const actions = {
  name: {
    title: '设备名称',
    icon: FilePenLine,
    tip: '按每台设备的台账名称更新 ONVIF 名称。名称无法修改或存在多个名称时停止。',
  },
  time: {
    title: '时间校准',
    icon: Clock3,
    tip: '用本机 UTC 校准手动模式设备，保留时区和夏令时。遇到 NTP 模式即停止，时钟变化可能影响录像时间。',
  },
  osd: {
    title: 'OSD 文字',
    icon: Monitor,
    tip: '替换唯一的纯文本叠加项，画面上的文字将同步改变。缺少该项或存在多项时停止。',
  },
  bitrate: {
    title: '码率上限',
    icon: Gauge,
    tip: '调整唯一视频编码配置的码率上限，可能影响画质、带宽和存储。存在多项编码配置时停止。',
  },
} satisfies Record<ConfigKind, { title: string; icon: typeof Clock3; tip: string }>
const statusColors = {
  waiting: 'unknown',
  running: 'total',
  ready: 'total',
  unchanged: 'unknown',
  verified: 'online',
  failed: 'offline',
  uncertain: 'error',
  skipped: 'unknown',
}
const project = computed(
  () => props.snapshot.projects.find((p) => p.id === props.snapshot.project)?.name,
)
const checked = computed(() => ui.rows.filter((row) => row.status === 'verified').length)
const action = computed(() => actions[ui.kind])
const current = computed(() => ui.rows.find((row) => row.status === 'running')?.device.name)
const dialog = ref<HTMLDialogElement>()
watch(
  () => ui.reviewing,
  (open) => {
    if (open) dialog.value?.showModal()
    else dialog.value?.close()
  },
  { flush: 'post' },
)
</script>

<template>
  <section class="configuration" :data-config-verified="ui.verified ? '' : undefined">
    <div v-if="!selected.length || selected.length > 20" class="panel empty">
      <div class="art"><ListChecks /></div>
      <h2>
        {{
          selected.length ? '已选择 ' + selected.length + ' 台，请缩小范围' : '先选择需要配置的设备'
        }}
      </h2>
      <p>每批 1 至 20 台。选择后先读取当前配置，再逐台确认写入。</p>
      <button class="primary" @click="emit('inventory')">前往设备台账<ArrowRight /></button>
    </div>
    <template v-else>
      <div class="panel settings">
        <div class="options" role="group" aria-label="配置项目">
          <button
            v-for="(option, key) in actions"
            :key="key"
            :aria-pressed="key === ui.kind"
            :disabled="ui.busy"
            @click="ui.kind = key"
          >
            <component :is="option.icon" />{{ option.title }}
          </button>
        </div>
        <div class="row param">
          <label v-if="ui.kind === 'osd'">
            <input
              v-model="ui.osd"
              :disabled="ui.busy"
              placeholder="输入叠加文字（1 至 64 个字符）"
              aria-label="叠加文字"
            />
          </label>
          <label v-if="ui.kind === 'bitrate'">
            <input
              class="rate"
              v-model="ui.bitrate"
              :disabled="ui.busy"
              inputmode="numeric"
              maxlength="5"
              aria-label="码率上限"
            />
            kbps
          </label>
          <p>{{ action.tip }}</p>
        </div>
        <div class="row control">
          <div class="instructions" role="status">
            <template v-if="ui.phase">
              <span class="spin" />{{ ui.phase === 'apply' ? '正在写入并回读' : '正在只读预检' }} ·
              {{ current }}
            </template>
            <template v-else-if="ui.verified">
              <CheckCircle2 class="success" />{{ snapshot.demo ? '模拟写入' : '写入' }}完成，{{
                checked
              }}
              台回读一致
            </template>
            <template v-else-if="ui.canApply"> <Clock3 />预检已通过 · 5 分钟内有效 </template>
            <template v-else-if="snapshot.demo">
              <ShieldAlert />演示仅修改模拟数据，不连接现场设备
            </template>
            <label v-if="!snapshot.demo && !ui.phase">
              <input type="checkbox" v-model="ui.authorized" />{{
                ui.canApply || ui.verified ? '授权重新预检' : '已核对名单并获授权逐台读取配置'
              }}
            </label>
          </div>
          <button v-if="ui.phase" :disabled="ui.stopped" class="stop" @click="ui.stop">
            <Square />{{ ui.stopped ? '本台完成后停止' : '停止后续' }}
          </button>
          <template v-else>
            <button
              data-inspect-config
              :disabled="!ui.canInspect"
              :class="{ primary: !ui.canApply }"
              @click="ui.inspect()"
            >
              <ClipboardCheck />{{ ui.rows[0]?.status === 'waiting' ? '只读预检' : '重新预检' }}
            </button>
            <button
              data-apply-config
              :disabled="!ui.canApply"
              :class="{ primary: ui.canApply }"
              @click="ui.review()"
            >
              核对并写入{{ ui.canApply ? ' ' + ui.ready.length + ' 台' : '' }}<ChevronRight />
            </button>
          </template>
        </div>
      </div>
      <div
        v-if="ui.problem || ui.message"
        role="status"
        :class="
          ui.problem ||
          ui.rows.some(
            (row) =>
              row.status === 'skipped' || row.status === 'failed' || row.status === 'uncertain',
          )
            ? 'warn'
            : 'note'
        "
      >
        {{ ui.problem || ui.message }}
      </div>
      <div class="panel results">
        <div class="row section-title">
          <ListChecks />
          <h2>配置清单</h2>
          <small>共 {{ selected.length }} 台</small>
          <button class="link right" :disabled="ui.busy" @click="emit('inventory')">
            调整选择<ChevronRight />
          </button>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>设备 / 地址</th>
                <th>原值</th>
                <th>计划值</th>
                <th>回读值</th>
                <th>状态</th>
                <th>说明</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in ui.rows" :key="row.device.id">
                <td>
                  <b>{{ row.device.name }}</b>
                  <small
                    >{{ snapshot.demo ? '模拟' : row.device.https ? 'HTTPS' : 'HTTP' }} ·
                    {{ row.device.ip }}:{{ row.device.port }}</small
                  >
                </td>
                <td>{{ row.before || '—' }}</td>
                <td class="planned">{{ row.plan || '—' }}</td>
                <td :class="{ success: row.status === 'verified' }">{{ row.actual || '—' }}</td>
                <td>
                  <span :class="['badge', statusColors[row.status]]"
                    ><i />{{ statusLabels[row.status] }}</span
                  >
                </td>
                <td class="detail">{{ row.detail || '—' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="row footer">
          <ArrowRightLeft />{{
            snapshot.demo ? '演示退出后更改会丢失。' : '预检和写入分别逐台授权。'
          }}遇到失败即停止，已写入的更改不会自动回滚。
        </div>
      </div>
    </template>
    <dialog ref="dialog" aria-labelledby="write-title" @cancel.prevent="ui.cancel()">
      <div class="dialog-header">
        <h2 id="write-title">
          {{ snapshot.demo ? '确认模拟写入' : '确认写入设备' }} · {{ action.title }}
        </h2>
        <button class="icon" aria-label="关闭确认" @click="ui.cancel()"><X /></button>
      </div>
      <div class="content">
        <p>项目「{{ project }}」 · 下列 {{ ui.ready.length }} 台将按顺序写入并回读。</p>
        <div class="changes">
          <div class="change" v-for="row in ui.ready" :key="row.device.id">
            <div class="row">
              <b>{{ row.device.name }}</b
              ><code class="right">{{ row.device.ip }}:{{ row.device.port }}</code>
            </div>
            <div class="row">
              <span>{{ row.before || '—' }}</span
              ><ArrowRight /><strong>{{ row.plan }}</strong>
            </div>
          </div>
        </div>
        <p>{{ action.tip }}</p>
        <p class="warn">取消授权、写入失败或无法确认结果时即停止。已执行的更改不会自动回滚。</p>
        <label v-if="!snapshot.demo" class="confirm"
          ><input
            type="checkbox"
            v-model="ui.accepted"
          />我已获准写入，已核对地址、计划值及影响范围</label
        >
      </div>
      <div class="actions">
        <button autofocus @click="ui.cancel()">取消</button>
        <button
          data-confirm-config
          :class="snapshot.demo ? 'primary' : 'destructive'"
          :disabled="!ui.canConfirm"
          @click="ui.confirm()"
        >
          {{ snapshot.demo ? '确认模拟写入' : '逐台授权并写入' }}
        </button>
      </div>
    </dialog>
  </section>
</template>
<style scoped>
.configuration {
  display: flex;
  flex-direction: column;
  flex: 1;
  gap: 16px;
  min-height: 0;
  overflow: auto;
}
.settings {
  flex: none;
  padding: 18px 21px;
  gap: 13px;
}
.options {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 10px;
}
.options button {
  height: 42px;
  color: #526782;
  background: #f7f9fc;
  border-color: var(--line);
}
.options button[aria-pressed='true'] {
  background: #edf4ff;
  border-color: #82adff;
  color: var(--blue);
  font-weight: 600;
}
.param p,
.instructions,
.detail,
.footer,
small {
  font-size: 13px;
  color: var(--weak);
}
.param input {
  width: 244px;
}
.param input.rate {
  width: 95px;
}
.param label {
  white-space: nowrap;
}
.control {
  border-top: 1px solid var(--line);
  padding-top: 13px;
}
.instructions,
.instructions label,
.content > .confirm {
  display: flex;
  align-items: center;
  gap: 8px;
}
.instructions {
  flex: 1;
  min-width: 0;
  overflow-wrap: anywhere;
}
.instructions svg,
.section-title > svg,
.planned {
  color: var(--blue);
}
.stop {
  color: #ac3036;
}
.success,
.instructions svg.success {
  color: #00825e;
  font-weight: 600;
}
.instructions label,
.confirm {
  cursor: pointer;
  color: #344967;
}
.results {
  min-height: 212px;
}
.section-title {
  padding: 14px 20px;
}
.section-title h2 {
  font-size: 16px;
}
.section-title button {
  font-size: 13px;
  gap: 2px;
}
table {
  table-layout: fixed;
  min-width: 670px;
}
th:first-child {
  width: 24%;
}
th:nth-child(5) {
  width: 97px;
}
th:last-child {
  width: 22%;
}
th:first-child,
td:first-child {
  padding-left: 20px;
}
td {
  line-height: 1.55;
  padding-block: 12px;
  white-space: pre-wrap;
}
td small {
  display: block;
  font:
    12px Consolas,
    'Microsoft YaHei UI',
    sans-serif;
  margin-top: 5px;
}
td b,
.change b {
  font-weight: 600;
}
.badge {
  white-space: nowrap;
}
.footer {
  padding: 12px 20px;
  border-top: 1px solid var(--line);
  font-size: 12px;
}
.changes {
  max-height: 32vh;
  overflow: auto;
  user-select: text;
}
.change {
  display: grid;
  gap: 6px;
  padding: 10px 2px;
  border-bottom: 1px solid var(--line);
  overflow-wrap: anywhere;
}
.change .row:last-child {
  color: var(--weak);
  font-size: 13px;
  white-space: pre-wrap;
}
.change strong {
  color: var(--blue);
}
.content {
  grid-template-columns: minmax(0, 1fr);
}
.content .warn {
  font-size: 13px;
  padding: 9px 12px;
}
@media (max-width: 1190px), (max-height: 760px) {
  .configuration {
    gap: 12px;
  }
  .settings {
    padding: 13px 16px;
    gap: 9px;
  }
  .control {
    padding-top: 10px;
    gap: 7px;
  }
  .control button,
  .options button {
    font-size: 13px;
    padding-inline: 10px;
    height: 35px;
  }
  .section-title,
  .footer {
    padding: 10px 15px;
  }
  td {
    padding-block: 9px;
    font-size: 13px;
  }
  td small,
  .detail {
    font-size: 12px;
  }
  th:first-child,
  td:first-child {
    padding-left: 14px;
  }
  th:nth-child(5) {
    width: 92px;
  }
}
@media (max-width: 950px) {
  .param {
    flex-wrap: wrap;
  }
  .control {
    flex-wrap: wrap;
  }
  .instructions {
    flex-basis: 100%;
  }
}
</style>
