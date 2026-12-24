<script setup lang="ts">
import { computed, onUnmounted, ref, watch } from 'vue'
import {
  Activity,
  ArrowRight,
  Bell,
  BellRing,
  CheckCircle2,
  ChevronRight,
  CircleAlert,
  Clock3,
  ListChecks,
  Play,
  RefreshCw,
  Square,
  X,
} from 'lucide-vue-next'
import { labels } from './workspace'
import type { useMonitor } from './monitor'

const props = defineProps<{ monitor: ReturnType<typeof useMonitor> }>()
defineEmits<{ inventory: [] }>()
const dialog = ref<HTMLDialogElement>()
const watching = computed(() => props.monitor.active || props.monitor.running)
const rows = computed(() => (watching.value ? props.monitor.rows : props.monitor.current))
const counts = computed(() => {
  const total = { online: 0, offline: 0, error: 0, unknown: 0 }
  for (const row of rows.value) total[row.status]++
  return total
})
const state = computed(() => {
  const m = props.monitor
  if (m.running) return m.active ? '正在刷新' : '正在停止'
  if (m.active) return m.remaining ? '监测中' : '等待空闲'
  return m.rounds ? '监测已停止' : '准备监测'
})
watch(
  () => props.monitor.draft.length,
  (count) => {
    if (count && !dialog.value?.open) dialog.value?.showModal()
    if (!count) dialog.value?.close()
  },
  { flush: 'post' },
)
onUnmounted(() => props.monitor.cancel())
</script>

<template>
  <section class="monitor" data-monitor :data-monitor-results="monitor.rounds ? '' : undefined">
    <div class="panel controls">
      <div class="line">
        <span class="pulse" :class="{ live: monitor.active }"><Activity /></span>
        <div class="label">
          <h2>
            {{ state }}<small v-if="watching">每轮间隔 {{ monitor.interval }} 秒</small>
          </h2>
          <p v-if="monitor.running" role="status">
            第 {{ monitor.rounds + 1 }} 轮 · 已检查 {{ monitor.done }} / {{ monitor.rows.length }} 台
            <span v-if="!monitor.active">，本轮结束后停止</span>
          </p>
          <p v-else-if="monitor.active">
            已完成 {{ monitor.rounds }} 轮 ·
            {{ monitor.remaining ? '下次刷新还有 ' + monitor.remaining + ' 秒' : '前台操作结束后刷新' }}
          </p>
          <p v-else-if="monitor.current.length > 100" class="bad">
            已选 {{ monitor.current.length }} 台，每次最多监测 100 台。
          </p>
          <p v-else-if="monitor.rounds">上次完成 {{ monitor.rounds }} 轮 · 重新开始需确认名单</p>
          <p v-else>先核对设备，再开始定时只读检查。</p>
        </div>
        <div class="spacer"></div>
        <template v-if="watching">
          <button :disabled="monitor.running" @click="monitor.refresh()"><RefreshCw />立即刷新</button>
          <button data-stop-monitor :disabled="!monitor.active" class="stop" @click="monitor.stop()">
            <Square />停止监测
          </button>
        </template>
        <template v-else>
          <select v-model.number="monitor.interval" aria-label="刷新间隔">
            <option v-for="seconds in [30, 60, 120]" :value="seconds" :key="seconds">
              间隔 {{ seconds }} 秒
            </option>
          </select>
          <button
            class="primary"
            data-start-monitor
            :disabled="!monitor.current.length || monitor.current.length > 100"
            @click="monitor.preview()"
          >
            <Play />开始监测
          </button>
        </template>
      </div>
      <div class="track" v-if="monitor.running">
        <div :style="{ width: (100 * monitor.done) / Math.max(1, monitor.rows.length) + '%' }" />
      </div>
      <div class="warn" v-if="monitor.error" role="alert"><CircleAlert />{{ monitor.error }}</div>
      <div class="totals" v-if="rows.length">
        <span class="total"
          ><i />{{ watching ? '监测范围' : '台账已选' }}<b>{{ rows.length }}</b></span
        >
        <span v-for="(label, status) in labels" :class="status" :key="status"
          ><i />{{ label }}<b>{{ counts[status] }}</b></span
        >
      </div>
    </div>
    <div v-if="rows.length || monitor.changes.length" class="columns">
      <div class="panel list">
        <div class="line section-title">
          <ListChecks />
          <h2>{{ watching ? '固定名单' : '台账已选设备' }}</h2>
          <small class="right" v-if="watching && monitor.rounds"
            ><Clock3 />{{ monitor.rows[0]?.checked?.slice(-8) }} 更新</small
          >
          <button v-else-if="!watching" class="link right" @click="$emit('inventory')">
            调整选择<ChevronRight />
          </button>
        </div>
        <div class="scroll" v-if="rows.length">
          <table>
            <thead>
              <tr>
                <th>设备 / 地址</th>
                <th>状态</th>
                <th>检查详情</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in rows" :key="item.id">
                <td>
                  <strong :title="item.name">{{ item.name }}</strong>
                  <code>{{ item.ip }}:{{ item.port }}</code>
                </td>
                <td>
                  <span :class="['badge', item.status]"><i />{{ labels[item.status] }}</span>
                </td>
                <td>
                  <span class="detail" :title="item.detail">{{ item.detail || '等待检查' }}</span>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p v-else class="blank">请返回台账重新选择设备。</p>
      </div>
      <div class="panel signals">
        <div class="line section-title">
          <BellRing v-if="monitor.changes.length" /><Bell v-else />
          <h2>状态变化</h2>
          <button class="link right" v-if="monitor.changes.length" @click="monitor.changes = []">
            清空提醒
          </button>
        </div>
        <div class="scroll" v-if="monitor.changes.length">
          <article v-for="(change, index) in monitor.changes" :key="index">
            <div class="line">
              <strong :title="change.name">{{ change.name }}</strong>
              <time class="right" :title="change.time">{{ change.time.slice(-8) }}</time>
            </div>
            <div class="line transition">
              <span :class="['badge', change.before]">{{ labels[change.before] }}</span>
              <ArrowRight /><span :class="['badge', change.after]"><i />{{ labels[change.after] }}</span>
            </div>
            <p>{{ change.ip }} · {{ change.detail }}</p>
          </article>
        </div>
        <div v-else class="blank">
          <CheckCircle2 /><b>暂无状态变化</b>
          <p>未检查的设备以首次结果为基准。已有状态发生变化时会显示提醒，最多保留 100 条。</p>
        </div>
      </div>
    </div>
    <div class="panel welcome" v-else>
      <div class="blank">
        <span class="pulse"><ListChecks /></span>
        <h2>在台账中勾选要监测的设备</h2>
        <p>
          名单确认后即固定。更改勾选不会影响已开始的监测。<br />切换项目、退出应用或改变设备连接时自动停止。
        </p>
        <button class="primary" @click="$emit('inventory')">去选择设备<ArrowRight /></button>
      </div>
    </div>
    <dialog ref="dialog" @cancel.prevent="monitor.cancel()">
      <div class="dialog-header">
        <h2>确认监测名单</h2>
        <button aria-label="关闭预览" class="icon" @click="monitor.cancel()"><X /></button>
      </div>
      <div class="content">
        <p>
          {{ monitor.projectName }} · 共 {{ monitor.draft.length }} 台。确认后立即检查一次，以后每轮结束
          {{ monitor.interval }} 秒后再次检查。
        </p>
        <div class="preview">
          <div v-for="item in monitor.draft" :key="item.id">
            <span>{{ item.name }}</span>
            <code>{{ item.https ? 'HTTPS' : 'HTTP' }} · {{ item.ip }}:{{ item.port }}</code>
          </div>
        </div>
        <p v-if="monitor.demo">本次使用模拟数据，不访问现场设备。</p>
        <p v-else>
          请确认已获授权检查上述设备。每轮只读取 ONVIF 设备信息，不提交账号密码，也不修改配置。
        </p>
        <p>更改勾选不会改变名单。定时监测和手动检查共用最近 30 次检查记录。切换项目或关闭程序后停止。</p>
      </div>
      <div class="actions">
        <button @click="monitor.cancel()">取消</button>
        <button class="primary" data-confirm-monitor @click="monitor.confirm()">确认并开始</button>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.monitor {
  display: flex;
  flex-direction: column;
  gap: 16px;
  flex: 1;
  min-height: 0;
  overflow: auto;
}
.controls {
  position: relative;
  flex: none;
  padding: 19px 21px;
  gap: 16px;
}
.line {
  display: flex;
  align-items: center;
  gap: 11px;
}
.pulse {
  width: 46px;
  height: 46px;
  border-radius: 13px;
  background: #edf3ff;
  color: var(--blue);
  display: grid;
  place-items: center;
  flex: none;
}
.pulse svg {
  width: 25px;
  height: 25px;
}
.pulse.live {
  color: #00825e;
  background: #e4f8f0;
}
.label small {
  margin-left: 14px;
  color: var(--weak);
}
.label p {
  font-size: 13px;
  margin-top: 3px;
}
.stop {
  border-color: #f2c5c8;
  color: #b73442;
  background: #fff8f8;
}
.stop:hover:not(:disabled) {
  color: #a12633;
  background: #ffeced;
  border-color: #efabb2;
}
.stop svg {
  width: 14px;
  fill: currentColor;
}
.track {
  height: 3px;
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  background: #eaf2ff;
}
.track div {
  height: 100%;
  background: #2861e7;
  transition: width 0.15s;
}
.totals {
  display: grid;
  grid-template-columns: repeat(5, 1fr);
  border-top: 1px solid var(--line);
  padding-top: 16px;
}
.totals span {
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 13px;
  color: #556981;
  gap: 9px;
}
.totals span + span {
  border-left: 1px solid var(--line);
}
.totals i {
  color: var(--accent);
  width: 8px;
  height: 8px;
}
.totals b {
  font-size: 22px;
  color: #172a45;
  font-weight: 600;
}
.columns {
  display: grid;
  grid-template-columns: minmax(0, 2.15fr) minmax(244px, 1fr);
  gap: 16px;
  flex: 1;
  min-height: 205px;
}
.section-title {
  padding: 15px 18px;
  border-bottom: 1px solid var(--line);
  gap: 8px;
}
.section-title h2 {
  font-size: 15px;
}
.section-title > svg {
  color: var(--blue);
  width: 18px;
  height: 18px;
}
.section-title small {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--weak);
  font-size: 12px;
}
.section-title small svg {
  width: 14px;
  height: 14px;
}
.link {
  font-size: 13px;
  gap: 3px;
}
.list table {
  table-layout: fixed;
}
.list th {
  border-top: none;
}
.list th:first-child {
  width: 36%;
}
.list th:nth-child(2) {
  width: 96px;
}
.list th:first-child,
.list td:first-child {
  padding-left: 18px;
}
.list td {
  padding-block: 10px;
}
strong {
  display: block;
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
  color: #213450;
  font-weight: 550;
}
.list code,
.signals time {
  font-size: 12px;
  color: var(--weak);
}
.list code {
  display: block;
  margin-top: 5px;
  font-family: Consolas, monospace;
}
.detail {
  line-height: 1.65;
}
.signals article {
  padding: 15px 18px;
  border-bottom: 1px solid #edf1f6;
}
.signals strong {
  font-size: 13px;
}
.signals time {
  flex: none;
}
.transition {
  gap: 6px;
  margin: 10px 0 8px;
}
.transition svg {
  color: #8494ab;
  width: 15px;
}
.transition .badge:first-child {
  background: #f1f4f9;
  color: #63758f;
}
.signals p {
  font-size: 12px;
  overflow-wrap: anywhere;
}
.blank {
  display: flex;
  flex-direction: column;
  flex: 1;
  align-items: center;
  justify-content: center;
  gap: 11px;
  padding: 20px;
  text-align: center;
  color: var(--weak);
  overflow: auto;
}
.blank > svg {
  color: #5b83cb;
  width: 29px;
  height: 29px;
}
.blank b {
  font-weight: 500;
  color: #425b7a;
}
.welcome {
  min-height: 217px;
}
.welcome .blank {
  color: inherit;
  gap: 15px;
}
@media (max-width: 1190px), (max-height: 730px) {
  .monitor,
  .columns {
    gap: 12px;
  }
  .controls {
    padding: 13px 15px;
    gap: 11px;
  }
  .totals {
    padding-top: 11px;
  }
  .totals b {
    font-size: 20px;
  }
  .section-title {
    padding: 12px 14px;
  }
  .list th:nth-child(2) {
    width: 83px;
  }
  .list th:first-child,
  .list td:first-child {
    padding-left: 14px;
  }
  .signals article {
    padding: 12px 14px;
  }
}
@media (max-width: 940px) {
  .controls .pulse,
  .label small {
    display: none;
  }
  .columns {
    grid-template-columns: minmax(0, 1fr) 210px;
  }
  .list th:first-child {
    width: 40%;
  }
  .list code {
    font-size: 11px;
  }
}
</style>
