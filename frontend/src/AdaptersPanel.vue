<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  ListChecks,
  Search,
  ShieldCheck,
} from 'lucide-vue-next'
import { sourceLabels, type useAdapters } from './adapters'

const props = defineProps<{
  ui: ReturnType<typeof useAdapters>
  locked: boolean
  demo: boolean
  total: number
}>()
defineEmits<{ select: [] }>()
const sourceColors = {
  reported: 'online',
  model: 'total',
  conflict: 'offline',
  unknown: 'unknown',
  disabled: 'error',
  demo: 'total',
}
const page = ref(1)
const size = 50
const pages = computed(() => Math.max(1, Math.ceil(props.ui.filtered.length / size)))
const visible = computed(() => props.ui.filtered.slice((page.value - 1) * size, page.value * size))
watch(
  () => props.ui.filtered,
  () => (page.value = 1),
)
</script>

<template>
  <section
    class="adapters"
    :aria-busy="ui.busy"
    :data-adapters-ready="ui.result && !ui.busy ? '' : undefined"
    :data-adapter-count="ui.filtered.length"
  >
    <div class="panel empty" v-if="!ui.result">
      <template v-if="ui.busy"><span class="spin" /> 正在读取品牌规则</template>
      <template v-else>
        <CircleAlert />
        <p role="alert">{{ ui.error || '台账范围已变化，请重新读取。' }}</p>
        <button class="primary" :disabled="locked" @click="ui.load()">重新读取</button>
      </template>
    </div>
    <template v-else>
      <div class="profiles">
        <div
          v-for="p in ui.profiles"
          :key="p.key"
          class="profile"
          :class="[p.key, { chosen: ui.profile === p.key }]"
        >
          <button
            class="filter"
            :title="p.description"
            :disabled="locked"
            :aria-pressed="ui.profile === p.key"
            :data-filter-adapter="p.key"
            @click="ui.profile = ui.profile === p.key ? '' : p.key"
          >
            <strong><i />{{ p.name }}</strong>
            <span
              ><b>{{ p.count }}</b> 台</span
            >
            <span class="track"
              ><span :style="{ width: (100 * p.count) / (total || 1) + '%' }"
            /></span>
          </button>
          <button
            v-if="p.key !== 'generic'"
            class="switch"
            role="switch"
            :aria-checked="p.enabled"
            :aria-label="p.name + '规则'"
            :data-toggle-adapter="p.key"
            :title="p.enabled ? '停用后改用通用 ONVIF 规则' : '启用品牌规则'"
            :disabled="locked"
            @click="ui.toggle(p.key)"
          >
            <small>{{ p.enabled ? '启用' : '停用' }}</small
            ><span />
          </button>
          <small v-else class="fixed">始终启用</small>
        </div>
      </div>
      <div class="panel">
        <div class="tools">
          <label class="search"
            ><Search /><input
              type="search"
              placeholder="名称、IP、型号、分组或品牌"
              aria-label="在品牌适配中搜索设备"
              v-model="ui.query"
              :disabled="locked"
          /></label>
          <select aria-label="筛选识别来源" v-model="ui.source" :disabled="locked">
            <option value="">全部来源</option>
            <option v-for="(label, key) in sourceLabels" :key="key" :value="key">
              {{ label }}
            </option>
          </select>
          <button
            v-if="ui.query || ui.source || ui.profile"
            class="plain"
            :disabled="locked"
            @click="ui.reset()"
          >
            重置
          </button>
          <button
            data-select-adapters
            class="primary right"
            title="清空台账筛选，用全部匹配设备替换原勾选"
            :disabled="locked || !ui.filtered.length"
            @click="$emit('select')"
          >
            <ListChecks />到台账勾选 {{ ui.filtered.length }} 台
          </button>
        </div>
        <div class="scroll" :key="[page, ui.profile, ui.source, ui.query].join('-')">
          <table v-if="visible.length">
            <thead>
              <tr>
                <th>设备 / IP</th>
                <th>型号</th>
                <th>品牌</th>
                <th>识别来源</th>
                <th>核对建议</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="row in visible" :key="row.id" data-adapter-row :data-adapter-key="row.key">
                <td>
                  <strong>{{ row.device.name }}</strong
                  ><small class="mono">{{ row.device.ip }}</small>
                </td>
                <td>{{ row.device.model || '—' }}</td>
                <td>{{ row.brand }}</td>
                <td>
                  <span class="badge" :class="sourceColors[row.source]">{{
                    sourceLabels[row.source]
                  }}</span>
                </td>
                <td>{{ row.advice }}</td>
              </tr>
            </tbody>
          </table>
          <div v-else class="empty">
            <template v-if="!total"
              ><h2>项目中还没有设备</h2>
              <p>请先在台账添加或导入设备。</p></template
            >
            <template v-else
              ><h2>没有匹配的设备</h2>
              <button
                v-if="ui.query || ui.source || ui.profile"
                :disabled="locked"
                @click="ui.reset()"
              >
                清空筛选
              </button>
            </template>
          </div>
        </div>
        <footer>
          <span
            >匹配 <b>{{ ui.filtered.length }}</b> / {{ total }} 台</span
          >
          <span class="divider" />
          <span>{{
            demo ? '模拟开关在退出演示后重置' : '开关仅对当前项目生效，关闭程序后重置'
          }}</span>
          <div class="row right" v-if="pages > 1">
            <button
              class="icon"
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
              :disabled="locked || page === pages"
              @click="page++"
            >
              <ChevronRight />
            </button>
          </div>
        </footer>
      </div>
      <p class="row note">
        <ShieldCheck />{{
          demo
            ? '本页使用演示台账，不连接设备。品牌识别结果仅作示例。'
            : '型号推断仅供参考。HTTPS 检查成功且自报品牌已识别、与型号无冲突时，可按启用的规则手动填入预览路径。'
        }}
      </p>
    </template>
  </section>
</template>

<style scoped>
.adapters {
  display: flex;
  flex-direction: column;
  min-height: 0;
  flex: 1;
  gap: 14px;
}
.profiles {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}
.profile {
  position: relative;
  --tone: #275fe4;
}
.dahua {
  --tone: #00896c;
}
.uniview {
  --tone: #7658cf;
}
.generic {
  --tone: #64748b;
}
.filter {
  width: 100%;
  height: auto;
  padding: 15px 16px;
  flex-direction: column;
  align-items: stretch;
  border-color: var(--line);
  border-radius: 12px;
  text-align: left;
  font-size: 13px;
  color: var(--weak);
}
.filter strong {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #182840;
  font-size: 14px;
}
.filter i {
  color: var(--tone);
  width: 8px;
  height: 8px;
}
.chosen .filter {
  border-color: var(--tone);
  box-shadow: inset 0 0 0 1px var(--tone);
}
.filter b {
  color: #182840;
  font-size: 25px;
  font-weight: 650;
}
.track {
  height: 4px;
  background: #edf1f6;
  border-radius: 4px;
  overflow: hidden;
}
.track span {
  height: 100%;
  display: block;
  background: var(--tone);
}
.switch,
.fixed {
  position: absolute;
  right: 13px;
  bottom: 26px;
  height: 30px;
  display: flex;
  align-items: center;
  font-size: 12px;
  color: var(--weak);
}
.switch {
  background: transparent;
  border-color: transparent;
  padding: 0 4px;
}
.switch small {
  font-size: inherit;
}
.switch span {
  display: flex;
  align-items: center;
  background: #a6b2c4;
  border-radius: 16px;
  width: 30px;
  height: 18px;
  padding: 3px;
}
.switch span::before {
  content: '';
  border-radius: 50%;
  background: white;
  width: 12px;
  height: 12px;
}
.switch[aria-checked='true'] span {
  justify-content: flex-end;
  background: var(--blue);
}
table {
  table-layout: fixed;
}
td {
  padding-block: 9px;
  line-height: 1.5;
}
td small {
  display: block;
  color: var(--weak);
}
th:nth-child(1) {
  width: 21%;
}
th:nth-child(2) {
  width: 19%;
}
th:nth-child(3) {
  width: 14%;
}
th:nth-child(4) {
  width: 94px;
}
.note {
  font-size: 13px;
  line-height: 1.5;
}
.note svg {
  color: #00896c;
}
@media (max-width: 1010px) {
  .profiles {
    gap: 8px;
  }
  .filter {
    padding: 11px;
  }
  .switch,
  .fixed {
    right: 7px;
    bottom: 23px;
  }
  .tools select {
    padding-inline: 8px;
  }
  footer {
    font-size: 12px;
    padding-inline: 9px;
    gap: 6px;
  }
}
@media (max-width: 950px) {
  .filter b {
    font-size: 20px;
  }
  .switch small {
    display: none;
  }
}
@media (max-height: 760px) {
  .adapters {
    gap: 10px;
  }
  .filter {
    padding-block: 10px;
    gap: 4px;
  }
  .switch,
  .fixed {
    bottom: 18px;
  }
}
</style>
