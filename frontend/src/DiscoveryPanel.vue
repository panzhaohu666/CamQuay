<script setup lang="ts">
import { computed, onBeforeUnmount, toRef, watch } from 'vue'
import {
  ArrowRight,
  Check,
  CircleAlert,
  EthernetPort,
  Plus,
  Radio,
  RefreshCw,
  Search,
  WifiOff,
} from 'lucide-vue-next'
import { ask } from './bridge'
import { useDiscovery } from './discovery'
import type { Device, Snapshot } from './inventory'

const props = defineProps<{ snapshot: Snapshot }>()
const emit = defineEmits<{
  busy: [value: boolean]
  edit: [target: Pick<Device, 'ip' | 'port' | 'https'>]
  inventory: []
}>()
const ui = useDiscovery(toRef(props, 'snapshot'), ask, (busy) => emit('busy', busy))
const active = computed(() => ui.mode === 'probe')
const fresh = computed(() => ui.rows.filter((item) => !item.existing).length)
watch([() => props.snapshot.demo, () => props.snapshot.project], () => ui.load(), { immediate: true })
onBeforeUnmount(ui.reset)
</script>

<template>
  <section class="discover-page" aria-label="设备发现" :aria-busy="ui.busy">
    <form class="panel settings" @submit.prevent="ui.start">
      <div class="settings-grid">
        <div>
          <label for="adapter"><EthernetPort />本机网卡</label>
          <div class="row">
            <select id="adapter" data-adapter v-model="ui.ip" :disabled="ui.busy || !ui.adapters.length">
              <option value="" disabled>
                {{
                  ui.waiting === 'interfaces'
                    ? '读取网卡中…'
                    : ui.adapters.length
                      ? '请选择网卡'
                      : '没有可用网卡'
                }}
              </option>
              <option v-for="item in ui.adapters" :key="item.ip" :value="item.ip">
                {{ item.ip }}/{{ item.prefix }} · {{ item.name }}
              </option>
            </select>
            <button
              type="button"
              aria-label="刷新网卡"
              title="刷新网卡"
              :disabled="ui.busy"
              @click="ui.load"
            >
              <RefreshCw />
            </button>
          </div>
        </div>
        <div>
          <span id="method"><Radio />发现方式</span>
          <div class="choice" role="group" aria-labelledby="method">
            <button type="button" :aria-pressed="active" :disabled="ui.busy" @click="ui.mode = 'probe'">
              组播发现 · 4 秒
            </button>
            <button type="button" :aria-pressed="!active" :disabled="ui.busy" @click="ui.mode = 'hello'">
              接收公告 · 8 秒
            </button>
          </div>
        </div>
      </div>
      <div class="row consent">
        <div>
          <label
            ><input
              type="checkbox"
              data-confirm-discovery
              v-model="ui.confirmed"
              :disabled="ui.busy || !ui.chosen"
            />{{
              snapshot.demo ? '确认使用模拟网卡和虚构设备' : '我已获准在所选网卡的本地网络执行本次发现'
            }}</label
          >
          <p v-if="snapshot.demo">演示模式不会访问现场设备或读取实际网卡。</p>
          <p v-else>
            {{
              active
                ? '仅向所选网卡的同一链路发送一次 ONVIF 组播发现请求。'
                : '仅接收 ONVIF Hello 公告，设备可能不会主动发送。'
            }}
          </p>
        </div>
        <button class="primary right" data-discover :disabled="!ui.canStart">
          <Search />{{
            ui.waiting === 'discover'
              ? '正在等待回应…'
              : snapshot.demo
                ? '模拟发现'
                : active
                  ? '开始发现'
                  : '开始接收'
          }}
        </button>
      </div>
    </form>
    <div class="panel listing">
      <div class="row results-heading" role="status">
        <h2>发现结果</h2>
        <span v-if="ui.complete">共 {{ ui.rows.length }} 台 · 可添加 {{ fresh }} 台</span>
        <button class="link right" :disabled="ui.busy" @click="emit('inventory')">
          查看台账<ArrowRight />
        </button>
      </div>
      <div v-if="ui.busy" class="empty">
        <span class="spin" />
        <p>
          {{
            ui.waiting === 'interfaces'
              ? '正在读取网卡信息…'
              : snapshot.demo
                ? '正在加载模拟数据…'
                : active
                  ? '等待本地 ONVIF 设备回应，约 4 秒。'
                  : '等待设备发送 Hello 公告，约 8 秒。'
          }}
        </p>
      </div>
      <div v-else-if="ui.error" class="empty" role="alert">
        <CircleAlert />
        <h2>操作未完成</h2>
        <p>{{ ui.error }}</p>
        <button @click="ui.load">刷新网卡</button>
      </div>
      <div v-else-if="!ui.adapters.length" class="empty">
        <WifiOff />
        <h2>未找到可用网卡</h2>
        <p>请检查网卡连接、IPv4 地址及组播支持，再刷新网卡列表。</p>
      </div>
      <template v-else-if="ui.rows.length">
        <div class="scroll">
          <table>
            <thead>
              <tr>
                <th>设备 IP</th>
                <th>协议</th>
                <th>端口</th>
                <th>当前项目</th>
                <th>操作</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="{ target, existing } in ui.rows" :key="target.ip" data-discovery-result>
                <td class="mono">{{ target.ip }}</td>
                <td>{{ target.https ? 'HTTPS' : 'HTTP' }}</td>
                <td>{{ target.port }}</td>
                <td>
                  <span v-if="existing" class="tracked" :title="existing">已登记 · {{ existing }}</span
                  ><span v-else class="badge total">待核对</span>
                </td>
                <td>
                  <span class="included" v-if="existing"><Check />已在台账</span>
                  <button
                    v-else
                    class="link"
                    :aria-label="'核对并添加 ' + target.ip"
                    @click="emit('edit', target)"
                  >
                    <Plus />核对添加
                  </button>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p class="footnote">仅按 IP 匹配当前台账。请核对设备来源和连接参数，填写设备名称后再保存。</p>
      </template>
      <div v-else-if="ui.complete" class="empty">
        <Radio />
        <h2>本次未收到可用{{ active ? '回应' : '公告' }}</h2>
        <p>
          {{
            active
              ? '请核对网卡和设备网络，确认设备已启用 ONVIF 发现。'
              : '可切换到组播发现，或返回台账手动添加。'
          }}
        </p>
      </div>
      <div v-else class="empty">
        <Radio />
        <h2>{{ ui.chosen ? '等待开始发现' : '选择接入设备的网卡' }}</h2>
        <p>候选设备会显示在这里，需逐台核对后添加到项目。</p>
      </div>
    </div>
  </section>
</template>

<style scoped>
.discover-page {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 16px;
  min-height: 0;
  overflow: auto;
}
.settings {
  flex: none;
  padding: 20px 24px;
  gap: 18px;
}
.settings-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.2fr) minmax(265px, 1fr);
  gap: 26px;
}
.settings-grid label,
#method,
.consent label,
.included {
  display: flex;
  align-items: center;
  gap: 8px;
}
.settings-grid label,
#method {
  margin-bottom: 10px;
  font-weight: 600;
}
.settings-grid svg {
  color: var(--blue);
}
.settings-grid select {
  flex: 1;
  min-width: 0;
  text-overflow: ellipsis;
  font-size: 13px;
  color: #344869;
}
.settings-grid .row button {
  width: 37px;
  padding: 0;
}
.choice {
  display: flex;
  gap: 4px;
  background: #f1f4f9;
  border-radius: 9px;
  padding: 3px;
}
.choice button {
  flex: 1;
  height: 31px;
  border-color: transparent;
  background: transparent;
  color: var(--weak);
  font-size: 13px;
}
.choice button[aria-pressed='true'] {
  color: var(--blue);
  background: white;
  box-shadow: 0 1px 4px #22365f19;
  font-weight: 600;
}
.consent {
  padding-top: 16px;
  border-top: 1px solid var(--line);
}
.consent label {
  font-size: 13px;
  cursor: pointer;
  color: #253b5c;
}
.consent p {
  margin: 4px 0 0 23px;
  font-size: 12px;
}
.consent button {
  min-width: 128px;
}
.listing {
  min-height: 190px;
}
.results-heading {
  padding: 16px 24px;
  justify-content: flex-start;
}
.results-heading span,
.results-heading button,
.footnote {
  font-size: 13px;
}
.results-heading span {
  color: var(--weak);
}
.listing .empty {
  flex: 1;
  min-height: 125px;
  gap: 9px;
  padding: 10px 14px 24px;
}
.empty h2 {
  font-size: 16px;
}
.empty p {
  overflow-wrap: anywhere;
  font-size: 13px;
}
.included {
  color: #16856b;
  gap: 5px;
}
td:first-child,
th:first-child {
  padding-left: 24px;
}
td:last-child,
th:last-child {
  width: 128px;
}
.tracked {
  display: block;
  max-width: clamp(122px, 18vw, 320px);
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
}
.footnote {
  padding: 10px 24px;
  border-top: 1px solid var(--line);
}
@media (max-height: 760px), (max-width: 1100px) {
  .discover-page {
    gap: 12px;
  }
  .settings {
    padding: 14px 17px;
    gap: 12px;
  }
  .settings-grid {
    gap: 18px;
  }
  .settings-grid label,
  #method {
    margin-bottom: 8px;
  }
  .consent {
    padding-top: 11px;
  }
  .results-heading,
  .footnote {
    padding: 10px 17px;
  }
  .footnote {
    font-size: 12px;
  }
  td:first-child,
  th:first-child {
    padding-left: 17px;
  }
}
</style>
