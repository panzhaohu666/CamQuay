<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ArrowRight,
  ArrowRightLeft,
  CheckCircle2,
  CircleAlert,
  ClipboardCheck,
  EthernetPort,
  Network,
  ShieldCheck,
  X,
} from 'lucide-vue-next'
import type { Device, Snapshot } from './inventory'
import type { useNetwork } from './network'

const props = defineProps<{
  ui: ReturnType<typeof useNetwork>
  snapshot: Snapshot
  selected: Device[]
  monitoring: boolean
}>()
defineEmits<{ inventory: []; monitor: [] }>()
const dialog = ref<HTMLDialogElement>()
const conflicts = computed(() => props.ui.proposal.filter((r) => r.conflict).length)
const verified = computed(() => props.ui.result?.status === 'verified')
const device = computed(() =>
  verified.value
    ? props.snapshot.devices.find((d) => d.ip === props.ui.result?.after)
    : props.selected[0],
)
const project = computed(
  () => props.snapshot.projects.find((p) => p.id === props.snapshot.project)?.name,
)
const progress = { plan: '正在核对台账', inspect: '正在预检设备', apply: '正在写入并验证新地址' }
const labels = {
  ready: '预检通过',
  verified: '已验证',
  failed: '操作失败',
  uncertain: '待人工核实',
}
watch(
  () => props.ui.reviewing,
  (open) => {
    if (open) dialog.value?.showModal()
    else dialog.value?.close()
  },
  { flush: 'post' },
)
</script>

<template>
  <section class="network-page" :data-network-verified="verified ? '' : undefined">
    <div class="panel empty" v-if="!selected.length && !verified">
      <div class="art"><Network /></div>
      <h2>先在台账中选择设备</h2>
      <p>勾选多台可规划连续地址。仅勾选一台时，还能预检和修改静态 IPv4 地址。</p>
      <button class="primary" @click="$emit('inventory')">前往设备台账<ArrowRight /></button>
    </div>
    <template v-else>
      <div class="panel planner">
        <div class="panel-title">
          <Network />
          <h2>连续地址规划</h2>
          <small>{{ verified ? '单台变更完成' : '已选 ' + selected.length + ' 台' }}</small>
        </div>
        <form class="row" @submit.prevent="ui.plan" v-if="!verified">
          <label
            >起始 IPv4 地址<input
              required
              v-model.trim="ui.start"
              :disabled="ui.busy"
              autocomplete="off"
          /></label>
          <label
            >前缀长度<input
              type="number"
              required
              min="8"
              max="30"
              v-model.number="ui.prefix"
              :disabled="ui.busy"
          /></label>
          <button data-plan :disabled="ui.busy" :class="{ primary: !ui.proposal.length }">
            生成预览
          </button>
        </form>
        <p v-if="verified">
          新地址已写入项目「{{ project }}」的台账，原检查状态已清除。可返回台账重新检查。
        </p>
        <p v-else>
          按台账顺序分配，仅核对当前项目中的地址占用。预览不会修改设备，也无法确认现场地址是否空闲。
        </p>
        <div v-if="ui.error" role="alert" class="warn"><CircleAlert />{{ ui.error }}</div>
      </div>
      <div v-if="selected.length > 1" class="panel list">
        <div class="row title">
          <ArrowRightLeft />
          <h2>地址预览</h2>
          <small v-if="ui.proposal.length"
            >共 {{ ui.proposal.length }} 台 · {{ conflicts }} 处占用</small
          >
          <button class="link right" :disabled="ui.busy" @click="$emit('inventory')">
            返回台账单选变更<ArrowRight />
          </button>
        </div>
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>设备名称</th>
                <th>原地址</th>
                <th>建议地址</th>
                <th>台账占用</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="(row, i) in selected" :key="row.id">
                <td>{{ row.name }}</td>
                <td class="mono">{{ row.ip }}</td>
                <td class="mono">{{ ui.proposal[i]?.next || '—' }}</td>
                <td :class="{ bad: ui.proposal[i]?.conflict }">
                  {{ ui.proposal[i]?.conflict || (ui.proposal.length ? '无冲突' : '—') }}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
      <div v-else-if="device" class="panel single">
        <div class="row title">
          <EthernetPort />
          <h2>单台静态 IPv4</h2>
          <span class="device-name" :title="device.name">{{ device.name }}</span>
          <span
            v-if="ui.result"
            :class="['badge', 'right', verified ? 'online' : ui.canApply ? 'total' : 'error']"
            ><i />{{ labels[ui.result.status] }}</span
          >
        </div>
        <div class="addresses">
          <div>
            <small>原地址</small><b>{{ ui.result?.before || device.ip }}</b>
          </div>
          <ArrowRight />
          <div class="next">
            <small>{{ verified ? '已验证的新地址' : '建议地址' }}</small
            ><b>{{ ui.result?.after || ui.proposal[0]?.next || '—' }}</b>
          </div>
          <div class="facts">
            <span
              >{{ snapshot.demo ? '演示' : device.https ? 'HTTPS' : 'HTTP' }} · 端口
              {{ device.port }}</span
            >
            <span v-if="ui.proposal.length || verified">前缀长度 /{{ ui.prefix }}</span>
            <span>{{
              verified
                ? '台账已更新'
                : ui.proposal[0]?.conflict
                  ? '占用 · ' + ui.proposal[0].conflict
                  : ui.proposal.length
                    ? '台账无冲突'
                    : '等待预览'
            }}</span>
          </div>
        </div>
        <p v-if="!snapshot.demo && !verified">
          仅支持单网卡、同一子网的静态 IPv4，原前缀长度保持不变。设备须独享一张受信任的 HTTPS
          证书，预先覆盖新旧两个 IP。变更可能导致设备失联，验证成功后自动更新台账。
        </p>
        <p v-if="snapshot.demo && !verified">
          使用模拟设备练习同子网改址，不访问现场网络。验证成功后更新演示台账。
        </p>
        <div
          v-if="ui.result"
          :class="['message', verified ? 'success' : ui.canApply ? 'note' : 'warn']"
          role="status"
        >
          <CheckCircle2 v-if="verified" /><ShieldCheck v-else-if="ui.canApply" /><CircleAlert
            v-else
          />
          <span
            >{{ ui.result.detail
            }}{{
              ui.canApply
                ? ' · 请在 5 分钟内确认。'
                : !verified
                  ? ' 请人工核对新旧地址，程序不会自动重试或回滚。'
                  : ''
            }}</span
          >
        </div>
        <div class="row control">
          <span v-if="ui.phase" class="row" role="status"
            ><span class="spin" />{{ progress[ui.phase] }}</span
          >
          <button v-else-if="verified" class="primary right" @click="$emit('inventory')">
            查看设备台账<ArrowRight />
          </button>
          <template v-else>
            <span v-if="ui.problem" :class="{ bad: ui.proposal.length }">{{ ui.problem }}</span>
            <label v-else-if="!snapshot.demo && !ui.canApply"
              ><input type="checkbox" v-model="ui.authorized" />已核对设备并获准读取网络配置</label
            >
            <button v-if="monitoring" class="right" @click="$emit('monitor')">前往定时监测</button>
            <button
              v-else-if="!ui.canApply"
              class="right"
              data-network-inspect
              :class="{ primary: ui.canInspect }"
              :disabled="!ui.canInspect"
              @click="ui.inspect()"
            >
              <ClipboardCheck />只读预检
            </button>
            <button v-else class="primary right" data-network-apply @click="ui.review()">
              核对地址并修改<ArrowRight />
            </button>
          </template>
        </div>
      </div>
    </template>
    <dialog ref="dialog" aria-labelledby="network-title" @cancel.prevent="ui.cancel()">
      <div class="dialog-header">
        <h2 id="network-title">{{ snapshot.demo ? '确认模拟修改' : '确认修改设备地址' }}</h2>
        <button class="icon" aria-label="关闭确认" @click="ui.cancel()"><X /></button>
      </div>
      <div class="content">
        <p>项目「{{ project }}」 · {{ device?.name }} · 端口 {{ device?.port }}</p>
        <div class="row note">
          <code>{{ ui.result?.before }}/{{ ui.prefix }}</code
          ><ArrowRight /><code>{{ ui.result?.after }}/{{ ui.prefix }}</code>
        </div>
        <p v-if="snapshot.demo">只更新模拟设备和演示台账，退出演示后丢弃。</p>
        <template v-else>
          <p class="warn">
            可能导致设备失联。请确认该设备独享的可信 HTTPS
            证书已覆盖新旧地址，现场具备恢复条件。验证成功后自动更新台账，结果不明时不会自动回滚。
          </p>
          <label class="confirm"
            ><input
              type="checkbox"
              v-model="ui.reserved"
            />我已获准修改，已人工确认新地址空闲并为该设备预留</label
          >
        </template>
      </div>
      <div class="actions">
        <button autofocus @click="ui.cancel()">取消</button>
        <button
          :class="snapshot.demo ? 'primary' : 'destructive'"
          data-network-confirm
          :disabled="!ui.canConfirm"
          @click="ui.confirm()"
        >
          {{ snapshot.demo ? '确认模拟修改' : '授权修改并验证' }}
        </button>
      </div>
    </dialog>
  </section>
</template>

<style scoped>
.network-page {
  display: flex;
  flex: 1;
  min-height: 0;
  flex-direction: column;
  gap: 16px;
  overflow: auto;
}
.planner,
.single {
  padding: 20px 23px;
  gap: 15px;
  flex: none;
}
form {
  align-items: flex-end;
  gap: 14px;
}
form label:first-child {
  width: min(42%, 280px);
}
form label:nth-child(2) {
  width: 112px;
}
p,
small,
.control,
.device-name,
.message,
.link {
  font-size: 13px;
  color: var(--weak);
  overflow-wrap: anywhere;
}
.title > svg,
.addresses > svg,
.next b,
.link {
  color: var(--blue);
}
.list {
  min-height: 210px;
}
.list .title {
  padding: 15px 21px;
}
.list table {
  table-layout: fixed;
}
.list th:first-child,
.list td:first-child {
  padding-left: 20px;
}
.title h2 {
  flex: none;
}
.device-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.addresses {
  display: grid;
  align-items: center;
  grid-template-columns: 1fr auto 1fr minmax(124px, 0.85fr);
  gap: 20px;
  border: 1px solid var(--line);
  border-radius: 10px;
  padding: 16px 22px;
  background: #f8faff;
  user-select: text;
}
.addresses b {
  display: block;
  font:
    600 22px Consolas,
    monospace;
  margin-top: 6px;
}
.facts {
  display: grid;
  gap: 8px;
  border-left: 1px solid var(--line);
  padding-left: 18px;
  color: #586984;
  font-size: 13px;
  overflow-wrap: anywhere;
}
.control {
  border-top: 1px solid var(--line);
  padding-top: 15px;
}
.control label,
.content .confirm,
.message {
  display: flex;
  align-items: center;
  gap: 9px;
}
.content {
  grid-template-columns: minmax(0, 1fr);
}
.control label,
.confirm {
  color: #344967;
  cursor: pointer;
}
.message {
  padding: 11px 15px;
  line-height: 1.6;
}
.success {
  background: #e8f8f2;
  color: #057755;
  border-radius: 9px;
}
.message.warn {
  color: #9c412d;
}
@media (max-width: 1190px), (max-height: 760px) {
  .network-page {
    gap: 12px;
  }
  .planner,
  .single {
    padding: 14px 17px;
    gap: 10px;
  }
  h2 {
    font-size: 16px;
  }
  .addresses {
    padding: 12px 15px;
    gap: 12px;
  }
  .addresses b {
    font-size: 18px;
  }
  .facts {
    padding-left: 10px;
    font-size: 12px;
  }
  .control {
    padding-top: 10px;
  }
  .message {
    padding: 8px 12px;
  }
}
</style>
