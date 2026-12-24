<script setup lang="ts">
import { computed } from 'vue'
import {
  AppWindow,
  Boxes,
  CircleAlert,
  CircleCheck,
  Download,
  FileCode2,
  Monitor,
  RefreshCw,
  ShieldCheck,
  Terminal,
  Workflow,
} from 'lucide-vue-next'
import { appVersion, type useDiagnostics } from './diagnostics'

const props = defineProps<{ ui: ReturnType<typeof useDiagnostics>; locked: boolean }>()
const icons = {
  system: Monitor,
  runtime: Boxes,
  frontend: FileCode2,
  webview: AppWindow,
  engine: Workflow,
}
const report = computed(() => props.ui.report)
const passed = computed(() => report.value?.checks.filter((item) => item.ok).length ?? 0)
const failed = computed(() => (report.value?.checks.length ?? 0) - passed.value)
</script>

<template>
  <section
    class="diagnostics"
    :aria-busy="ui.busy"
    :data-diagnostics-ready="report && !ui.busy ? '' : undefined"
    :data-diagnostics-round="ui.round"
  >
    <div class="panel summary">
      <div class="row">
        <div
          v-if="report"
          class="progress"
          :class="failed ? 'error' : 'online'"
          :style="{ '--passed': (100 * passed) / report.checks.length + '%' }"
        >
          <span
            ><b>{{ passed }}</b> / {{ report.checks.length }}</span
          >
        </div>
        <span v-else-if="ui.busy" class="spin" />
        <CircleAlert v-else class="bad" />
        <div class="title" aria-live="polite">
          <h2>
            {{
              report
                ? failed
                  ? failed + ' 项需要处理'
                  : '本机自检全部通过'
                : ui.busy
                  ? '正在检查本机环境'
                  : '自检未完成'
            }}
          </h2>
          <p>CamQuay 镜港 · v{{ appVersion }}</p>
        </div>
        <button class="right" data-retry-diagnostics :disabled="locked" @click="ui.load()">
          <RefreshCw />重新检查
        </button>
        <button
          class="primary"
          data-export-diagnostics
          :disabled="locked || !report"
          @click="ui.exportReport()"
        >
          <Download />导出脱敏文本
        </button>
      </div>
      <p v-if="ui.error" class="bad row message" role="alert"><CircleAlert />{{ ui.error }}</p>
      <p v-else-if="ui.exported" class="saved row message" role="status" data-diagnostics-exported>
        <CircleCheck />已保存自检报告
      </p>
    </div>
    <div class="panel results">
      <div class="row heading-row">
        <h2>检查明细</h2>
        <span class="row right"><ShieldCheck />不连接现场设备，不读取真实台账</span>
      </div>
      <div class="scroll">
        <template v-if="report">
          <div
            v-for="item in report.checks"
            :key="item.key"
            class="check-row"
            :data-diagnostic-check="item.key"
            :data-diagnostic-ok="String(item.ok)"
          >
            <span class="icon-tile"><component :is="icons[item.key]" /></span>
            <strong>{{ item.name }}</strong>
            <div class="detail">
              {{ item.detail }}
              <p v-if="item.advice">{{ item.advice }}</p>
            </div>
            <span class="badge" :class="item.ok ? 'online' : 'error'">
              <component :is="item.ok ? CircleCheck : CircleAlert" />{{
                item.ok ? '通过' : '待处理'
              }}
            </span>
          </div>
        </template>
        <div v-else class="empty">
          <template v-if="ui.busy"><span class="spin" />正在检查运行环境，请稍候</template>
          <template v-else
            ><CircleAlert />
            <h2>暂时无法显示检查明细</h2>
            <p>请重新检查，或按下方说明运行独立自检。</p></template
          >
        </div>
      </div>
      <footer><ShieldCheck />报告不含凭据和设备信息，请另存为新的 .txt 文件。</footer>
    </div>
    <div class="row standalone">
      <Terminal />
      <div>
        <strong>主界面无法启动时</strong>
        <p>在应用目录用 PowerShell 运行独立自检，无需 WebView2 界面即可查看结果。</p>
      </div>
      <code class="right">.\CamQuay.exe --diagnose</code>
    </div>
  </section>
</template>

<style scoped>
.diagnostics {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: 15px;
  overflow-y: auto;
}
.summary {
  flex: none;
  padding: 17px 21px;
}
.progress {
  flex: none;
  display: grid;
  place-items: center;
  width: 62px;
  height: 62px;
  border-radius: 50%;
  background: conic-gradient(var(--accent) var(--passed), var(--light) 0);
}
.progress span {
  width: calc(100% - 10px);
  aspect-ratio: 1;
  display: flex;
  align-items: baseline;
  justify-content: center;
  gap: 3px;
  line-height: 1;
  background: white;
  border-radius: 50%;
  padding-top: 15px;
  color: var(--weak);
  font-size: 12px;
}
.progress b {
  font-size: 20px;
  color: var(--accent);
}
.title {
  margin-left: 5px;
}
.title h2 {
  font-size: 19px;
}
.title p {
  font-size: 13px;
  margin-top: 4px;
}
.message {
  margin-top: 10px;
  font-size: 13px;
}
.saved,
.heading-row svg,
footer svg {
  color: #00825e;
}
.results {
  min-height: 226px;
}
.heading-row {
  padding: 14px 21px;
  border-bottom: 1px solid var(--line);
}
.heading-row h2 {
  font-size: 16px;
}
.heading-row span {
  font-size: 13px;
  color: var(--weak);
  gap: 6px;
}
.scroll {
  display: flex;
  flex-direction: column;
}
.check-row {
  display: grid;
  grid-template-columns: 34px minmax(115px, 18%) 1fr 78px;
  gap: 14px;
  padding: 10px 20px;
  flex: 1 0 auto;
  align-items: center;
  overflow-wrap: anywhere;
}
.check-row + .check-row {
  border-top: 1px solid #edf1f6;
}
.icon-tile {
  display: grid;
  place-items: center;
  width: 34px;
  height: 34px;
  background: #f0f5ff;
  color: var(--blue);
  border-radius: 9px;
}
.detail {
  color: #455973;
  line-height: 1.55;
}
.detail p {
  color: #995708;
  font-size: 13px;
}
.badge {
  justify-self: end;
  padding: 3px 10px;
}
.badge svg {
  width: 14px;
  height: 14px;
}
footer {
  height: 46px;
  background: #fafbfd;
}
.standalone {
  flex: none;
  background: #eaf1ff;
  border: 1px solid #dae6ff;
  padding: 16px 19px;
  border-radius: 12px;
  color: #244982;
}
.standalone svg {
  color: var(--blue);
  width: 20px;
  height: 20px;
}
.standalone p {
  margin-top: 3px;
  font-size: 13px;
  color: #4d6689;
  line-height: 1.5;
}
.standalone code {
  white-space: nowrap;
  user-select: all;
  background: #fff;
  padding: 8px 11px;
  border-radius: 6px;
  color: #23477f;
  font:
    13px Consolas,
    monospace;
}
@media (max-height: 800px), (max-width: 1010px) {
  .diagnostics {
    gap: 11px;
  }
  .summary,
  .standalone,
  .heading-row {
    padding: 12px 15px;
  }
  .progress {
    width: 54px;
    height: 54px;
  }
  .progress span {
    padding-top: 12px;
  }
  .check-row {
    padding: 8px 15px;
    gap: 10px;
  }
  .detail {
    font-size: 13px;
  }
  footer {
    height: 39px;
  }
}
@media (max-width: 950px) {
  .summary button {
    padding-inline: 10px;
  }
  .standalone svg {
    display: none;
  }
}
</style>
