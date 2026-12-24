<script setup lang="ts">
import { onMounted, computed, ref, watch, nextTick } from 'vue'
import {
  Plus,
  FileDown,
  FileUp,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Network,
  Radio,
  Activity,
  Stethoscope,
  Moon,
  Sun,
  DatabaseBackup,
  Video,
  Layers,
  HardDrive,
  SlidersHorizontal,
  Folders,
  Cctv,
  ShieldCheck,
  Search,
  X,
  FolderOpen,
  CircleHelp,
  ArrowUpDown,
  FolderInput,
  Trash2,
  PencilLine,
  KeyRound,
  Play,
  FlaskConical,
  CircleCheck,
  CircleAlert,
  History,
  FileSpreadsheet,
  ChevronDown,
  WifiOff,
  CircleDashed,
  Box,
  ArrowRight,
  Download,
  Check,
} from 'lucide-vue-next'
import Logo from './Logo.vue'
import LoginPreview from './LoginPreview.vue'
import DiscoveryPanel from './DiscoveryPanel.vue'
import MonitorPanel from './MonitorPanel.vue'
import VideoPanel from './VideoPanel.vue'
import ConfigPanel from './ConfigPanel.vue'
import NetworkPanel from './NetworkPanel.vue'
import AcceptancePanel from './AcceptancePanel.vue'
import AdaptersPanel from './AdaptersPanel.vue'
import DiagnosticsPanel from './DiagnosticsPanel.vue'
import StoragePanel from './StoragePanel.vue'
import { appVersion } from './diagnostics'
import { workspace, labels, type Page } from './workspace'
import type { Status } from './inventory'

const {
  data,
  page,
  modal,
  busy,
  error,
  toast,
  query,
  zone,
  status,
  ids,
  order,
  direction,
  index,
  size,
  field,
  edit,
  loginDevice,
  loginDone,
  backupConsent,
  backupResult,
  manageBackup,
  incoming,
  monitor,
  monitorPaused,
  acceptance,
  adapters,
  diagnostics,
  storage,
  selectAdapters,
  locked,
  canNavigate,
  configuring,
  discovering,
  source,
  destination,
  groupSizes,
  ungroup,
  canRegroup,
  tasks,
  taskIndex,
  network,
  progress,
  projectName,
  groups,
  filtered,
  selected,
  pages,
  visible,
  selectedHere,
  reportRows,
  stats,
  ready,
  count,
  reset,
  sort,
  togglePage,
  show,
  editor,
  previewLogin,
  navigate,
  mutate,
  accept,
  loadFile,
  output,
} = workspace()
const menu = [
  { key: 'inventory', name: '设备台账', icon: Cctv },
  { key: 'discover', name: '设备发现', icon: Radio },
  { key: 'monitor', name: '定时监测', icon: Activity },
  { key: 'video', name: '视频预览', icon: Video },
  { key: 'adapters', name: '品牌适配', icon: Layers },
  { key: 'config', name: '批量配置', icon: SlidersHorizontal },
  { key: 'plan', name: '网络配置', icon: Network },
  { key: 'history', name: '检查记录', icon: History },
  { key: 'storage', name: '录像存储', icon: HardDrive },
  { key: 'report', name: '智能交付', icon: ClipboardList },
] as const
const headings: Record<Page, string> = {
  inventory: '管理设备清单，按需检查连接与设备信息。',
  discover: '在已授权的本地网络发现设备，核对后再加入台账。',
  monitor: '按固定名单定时检查设备，跟踪在线状态变化。',
  video: '选择画面后可更换设备、切换码流或保存截图。',
  adapters: '离线分析全项目，点击品牌卡片筛选设备。停用的品牌改用通用 ONVIF 规则。',
  config: '先预检当前配置，确认后逐台写入并回读验证。',
  plan: '按台账顺序规划连续地址，或为单台设备预检并修改静态 IPv4。',
  history: '每个项目保留最近 30 次检查的逐台结果。',
  storage: '按分组估算录像容量，比较留存天数、平均码率和单盘容量对盘数的影响。',
  report: '核对健康状况和台账差异，导出 Excel 验收报告。',
  diagnostics: '检查本机系统、运行库、界面资源和独立引擎，按提示排查启动问题。',
}
const statusItems: { key: Status | ''; name: string; icon: typeof Box }[] = [
  { key: '', name: '设备总数', icon: Box },
  { key: 'online', name: '在线', icon: CircleCheck },
  { key: 'offline', name: '离线', icon: WifiOff },
  { key: 'error', name: '异常', icon: CircleAlert },
  { key: 'unknown', name: '未检查', icon: CircleDashed },
]
const dialogName = computed(
  () =>
    ({
      edit: edit.value.id ? '设备详情' : '添加设备',
      backup: '项目库备份与校验',
      login: loginDone.value ? '读取结果' : '登录读取设备信息',
      group: '批量分组',
      project: '新建项目',
      demo: data.value.demo ? '退出演示模式' : '进入演示模式',
      remove: '移除台账记录',
      check: '确认检查名单',
      import: '确认导入清单',
      regroup: '管理分组',
      help: '关于镜港',
      export: '导出设备台账',
      '': '',
    })[modal.value],
)
const actionLabel = computed(
  () =>
    ({
      edit: '保存设备',
      backup: '',
      login: data.value.demo ? '模拟读取' : loginDevice.value?.https ? '继续输入账号' : '编辑连接',
      group: '保存分组',
      project: '创建项目',
      remove: '确认移除',
      check: '开始检查',
      import: '确认导入',
      demo: '切换模式',
      regroup: ungroup.value
        ? '确认取消分组'
        : groupSizes.value.has(destination.value) && destination.value
          ? '确认合并'
          : '保存分组',
      help: '',
      export: '',
      '': '',
    })[modal.value],
)
const task = computed(() => tasks.value[taskIndex.value])
function resetGroupTarget() {
  field.value = ''
  ungroup.value = false
}
const dialog = ref<HTMLDialogElement>()
watch(modal, async (value) => {
  await nextTick()
  if (value && !dialog.value?.open) dialog.value?.showModal()
  if (!value) dialog.value?.close()
})
const dark = ref(false)
function setTheme(enabled: boolean) {
  dark.value = enabled
  document.documentElement.classList.toggle('dark', enabled)
}
function toggleTheme() {
  setTheme(!dark.value)
  try {
    localStorage.setItem('camquay-theme', dark.value ? 'dark' : 'light')
  } catch {
    error.value = '当前环境不允许保存主题，本次切换仍然有效。'
  }
}
onMounted(() => {
  try {
    setTheme(localStorage.getItem('camquay-theme') === 'dark')
  } catch {
    setTheme(false)
  }
  void mutate('state')
})
</script>
<template>
  <div class="frame" :data-ready="ready && (!data.demo || data.devices.length === 100)">
    <aside>
      <div class="brand">
        <Logo />
        <div>CamQuay<small>镜港 · 安防交付助手</small></div>
      </div>
      <div class="side-label">项目工作台</div>
      <button
        v-for="item in menu"
        :key="item.key"
        :data-nav-inventory="item.key === 'inventory' ? '' : undefined"
        :data-nav-discover="item.key === 'discover' ? '' : undefined"
        :data-nav-monitor="item.key === 'monitor' ? '' : undefined"
        :data-nav-video="item.key === 'video' ? '' : undefined"
        :data-nav-adapters="item.key === 'adapters' ? '' : undefined"
        :data-nav-config="item.key === 'config' ? '' : undefined"
        :data-nav-plan="item.key === 'plan' ? '' : undefined"
        :data-nav-report="item.key === 'report' ? '' : undefined"
        :data-nav-storage="item.key === 'storage' ? '' : undefined"
        :disabled="!canNavigate(item.key)"
        :class="{ active: page === item.key }"
        @click="navigate(item.key)"
      >
        <component :is="item.icon" />{{ item.name }}
        <span
          v-if="
            item.key === 'monitor' && (monitor.active || monitor.changes.length || monitor.error)
          "
          class="live-count right"
        >
          {{
            monitor.error
              ? '!'
              : monitor.active && monitorPaused
                ? '暂停'
                : monitor.changes.length || '运行中'
          }}
        </span>
      </button>
      <div class="side-label">快速操作</div>
      <button
        :disabled="locked || !data.devices.length"
        data-manage-groups
        @click="show('regroup')"
      >
        <Folders />管理分组
      </button>
      <button :disabled="locked" @click="output('xlsx', true)"><FileDown />下载导入模板</button>
      <button
        data-nav-diagnostics
        :disabled="locked"
        :class="{ active: page === 'diagnostics' }"
        @click="navigate('diagnostics')"
      >
        <Stethoscope />运行自检
      </button>
      <div class="spacer"></div>
      <div class="side-info">
        <ShieldCheck /> 写入前需确认
        <small>{{ data.demo ? '模拟设备 · 不访问网络' : '数据保存在本机' }}</small>
      </div>
      <button :disabled="locked" @click="show('help')">
        <CircleHelp />使用说明 <small class="right">v{{ appVersion }}</small>
      </button>
    </aside>
    <section class="body">
      <header>
        <FolderOpen />
        <div class="select-wrap">
          <select
            aria-label="切换项目"
            :disabled="locked"
            :value="data.project"
            @change="
              mutate('state', { project: Number(($event.target as HTMLSelectElement).value) })
            "
          >
            <option v-for="p in data.projects" :key="p.id" :value="p.id">
              {{ p.name }}
            </option></select
          ><ChevronDown />
        </div>
        <button class="icon" :disabled="locked" title="新建项目" @click="show('project')">
          <Plus />
        </button>
        <button
          v-if="!data.demo"
          class="plain"
          data-backup
          :disabled="locked || !ready"
          @click="show('backup')"
          title="备份或校验全部项目"
        >
          <DatabaseBackup />项目备份
        </button>
        <div class="spacer"></div>
        <button
          v-if="(monitor.active || monitor.running) && page !== 'monitor'"
          class="link monitor-link"
          :disabled="!canNavigate('monitor')"
          :title="monitorPaused ? '离开当前页后自动恢复监测' : '打开定时监测'"
          @click="navigate('monitor')"
        >
          <Activity />{{
            monitorPaused
              ? '监测暂停 · 离页恢复'
              : monitor.running
                ? '刷新中 ' + monitor.done + ' / ' + monitor.rows.length
                : '监测中 · ' + monitor.rows.length + ' 台'
          }}
        </button>
        <button
          type="button"
          class="icon"
          data-theme-toggle
          :aria-pressed="dark"
          :title="dark ? '切换到浅色' : '切换到深色'"
          aria-label="深色模式"
          @click="toggleTheme"
        >
          <Sun v-if="dark" /><Moon v-else />
        </button>
        <span class="mode" :class="{ sim: data.demo }"
          ><i />{{ data.demo ? '演示模式 · 数据不保存' : '本地项目' }}</span
        >
        <button class="plain" :disabled="locked" @click="show('demo')">
          <FlaskConical />{{ data.demo ? '退出演示' : '体验演示' }}
        </button>
      </header>
      <main :inert="monitor.running && page !== 'monitor' && page !== 'video'">
        <div class="heading">
          <div>
            <h1>
              {{ page === 'diagnostics' ? '运行自检' : menu.find((m) => m.key === page)?.name }}
            </h1>
            <p>{{ headings[page] }}</p>
          </div>
          <div class="row" v-if="page === 'inventory'">
            <button @click="loadFile"><FileUp />导入清单</button>
            <button @click="show('export')" :disabled="!reportRows.length">
              <FileDown />导出台账
            </button>
            <button class="primary" @click="editor()"><Plus />添加设备</button>
          </div>
          <button v-else :disabled="locked" class="plain" @click="navigate('inventory')">
            <ChevronLeft />返回台账
          </button>
        </div>
        <div v-if="error && !modal" class="warn">
          <CircleAlert />{{ error }}<button class="icon right" @click="error = ''"><X /></button>
        </div>

        <template v-if="page === 'inventory'">
          <div class="stats">
            <button
              v-for="s in statusItems"
              :key="s.key"
              :class="['stat', s.key || 'total', { chosen: s.key === status }]"
              @click="status = status === s.key ? '' : s.key"
            >
              <span class="stat-icon"><component :is="s.icon" /></span>
              <span
                ><small>{{ s.name }}</small
                ><b>{{ s.key ? stats[s.key] : data.devices.length }}</b></span
              >
            </button>
          </div>
          <div class="panel inventory">
            <div class="tools">
              <label class="search"
                ><Search /><input
                  placeholder="搜索名称、IP、型号或序列号"
                  aria-label="搜索设备"
                  v-model="query" />
                <button class="icon" v-if="query" @click="query = ''"><X /></button
              ></label>
              <select aria-label="筛选分组" v-model="zone">
                <option value="">全部分组</option>
                <option v-for="g in groups" :key="g" :value="g">{{ g }}</option>
              </select>
              <button class="plain" v-if="zone || status || query" @click="reset">重置</button>
              <div class="spacer"></div>
              <button class="plain" :disabled="!selected.length" @click="show('group')">
                <FolderInput />分组
              </button>
              <button
                class="icon danger"
                title="移除所选台账记录"
                :disabled="!selected.length"
                @click="show('remove')"
              >
                <Trash2 />
              </button>
              <button class="tint" :disabled="!selected.length" @click="show('check')">
                <Play />检查所选{{ selected.length ? ' (' + selected.length + ')' : '' }}
              </button>
            </div>
            <div class="scroll" :key="[index, size, zone, status, query].join('-')">
              <table v-if="filtered.length" class="devices">
                <thead>
                  <tr>
                    <th class="check">
                      <input
                        type="checkbox"
                        aria-label="选择本页"
                        data-page-select
                        :checked="!!selectedHere && selectedHere === visible.length"
                        :indeterminate="!!selectedHere && selectedHere < visible.length"
                        @change="togglePage"
                      />
                    </th>
                    <th v-for="col in ['name', 'ip', 'group'] as const" :key="col" :class="col">
                      <button @click="sort(col)">
                        {{ { name: '设备名称', ip: 'IP 地址', group: '分组' }[col]
                        }}<span v-if="order === col">{{ direction === 1 ? '↑' : '↓' }}</span
                        ><ArrowUpDown v-else />
                      </button>
                    </th>
                    <th class="model">型号</th>
                    <th class="state">检查状态</th>
                    <th class="checked">上次检查</th>
                    <th class="op">操作</th>
                  </tr>
                </thead>
                <tbody>
                  <tr
                    v-for="d in visible"
                    :key="d.id"
                    :class="{ picked: ids.includes(d.id) }"
                    @dblclick="editor(d)"
                  >
                    <td class="check">
                      <input
                        type="checkbox"
                        :aria-label="'选择 ' + d.name"
                        data-select-device
                        :value="d.id"
                        v-model="ids"
                      />
                    </td>
                    <td :title="d.name">
                      <button class="device" @click="editor(d)">
                        <Cctv /><span>{{ d.name }}</span>
                      </button>
                    </td>
                    <td class="mono" :title="(d.https ? 'HTTPS' : 'HTTP') + ' · ' + d.port">
                      {{ d.ip }}
                    </td>
                    <td :title="d.group">{{ d.group || '—' }}</td>
                    <td class="model" :title="d.model">{{ d.model || '—' }}</td>
                    <td :title="d.detail">
                      <span :class="['badge', d.status]"><i />{{ labels[d.status] }}</span>
                    </td>
                    <td class="time checked" :title="d.checked">
                      {{ d.checked ? d.checked.slice(5, 16) : '—' }}
                    </td>
                    <td @dblclick.stop>
                      <div class="row operations">
                        <button
                          class="link"
                          data-login
                          :aria-label="'登录读取 ' + d.name"
                          @click="previewLogin(d)"
                        >
                          <KeyRound />登录读取
                        </button>
                        <button
                          class="icon"
                          title="编辑设备详情"
                          :aria-label="'编辑 ' + d.name"
                          @click="editor(d)"
                        >
                          <PencilLine />
                        </button>
                      </div>
                    </td>
                  </tr>
                </tbody>
              </table>
              <div class="empty" v-else-if="!data.devices.length">
                <div class="art"><Cctv /></div>
                <h2>添加第一台设备</h2>
                <p>手动录入设备，或从 Excel、CSV 导入已有台账。</p>
                <div class="row">
                  <button @click="output('xlsx', true)"><Download />保存模板</button
                  ><button class="primary" @click="editor()"><Plus />添加设备</button>
                </div>
                <button v-if="!data.demo" class="link" @click="show('demo')">
                  使用 100 台模拟设备体验 <ArrowRight />
                </button>
              </div>
              <div v-else class="empty">
                <Search />
                <p>没有匹配的记录</p>
                <button @click="reset">清除筛选</button>
              </div>
            </div>
            <footer>
              <span>共 {{ filtered.length }} 台</span><span class="divider" /> 已选
              <b>{{ selected.length }}</b> 台
              <button v-if="selected.length" class="link" @click="ids = []">取消选择</button>
              <div class="spacer"></div>
              <select aria-label="每页显示" v-model.number="size">
                <option v-for="n in [25, 50, 100]" :key="n" :value="n">{{ n }} 台 / 页</option>
              </select>
              <button class="icon" :disabled="index <= 1" @click="index--"><ChevronLeft /></button>
              {{ index }} / {{ pages }}
              <button class="icon" :disabled="index >= pages" @click="index++">
                <ChevronRight />
              </button>
            </footer>
          </div>
        </template>

        <DiscoveryPanel
          v-else-if="page === 'discover'"
          :snapshot="data"
          @busy="discovering = $event"
          @edit="editor"
          @inventory="navigate('inventory')"
        />
        <MonitorPanel
          v-else-if="page === 'monitor'"
          :monitor="monitor"
          @inventory="navigate('inventory')"
        />
        <VideoPanel v-else-if="page === 'video'" :snapshot="data" :selected="selected" />
        <ConfigPanel
          v-else-if="page === 'config'"
          :snapshot="data"
          :selected="selected"
          @busy="configuring = $event"
          @inventory="navigate('inventory')"
        />
        <NetworkPanel
          v-else-if="page === 'plan'"
          :ui="network"
          :snapshot="data"
          :selected="selected"
          :monitoring="monitor.active || monitor.running"
          @inventory="navigate('inventory')"
          @monitor="navigate('monitor')"
        />
        <div v-else-if="page === 'history'" class="history panel">
          <template v-if="task">
            <div class="timeline">
              <button
                v-for="(t, i) in tasks"
                :key="t.id"
                :class="{ current: i === taskIndex }"
                @click="taskIndex = i"
              >
                <History />{{ t.time
                }}<small
                  >{{ t.results.length }} 台设备 · {{ count(t.results).online }} 台在线</small
                >
              </button>
            </div>
            <div class="task">
              <h2>检查明细</h2>
              <p>{{ task.time }} · 共 {{ task.results.length }} 台</p>
              <div class="scroll">
                <table>
                  <thead>
                    <tr>
                      <th>设备</th>
                      <th>IP 地址</th>
                      <th>状态</th>
                      <th>结果说明</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr v-for="r in task.results" :key="r.id">
                      <td>{{ r.name }}</td>
                      <td>{{ r.ip }}</td>
                      <td>
                        <span :class="['badge', r.status]"><i />{{ labels[r.status] }}</span>
                      </td>
                      <td>{{ r.detail }}</td>
                    </tr>
                  </tbody>
                </table>
              </div>
            </div>
          </template>
          <div v-else class="empty">
            <History />
            <h2>暂无检查记录</h2>
            <p>选择单台设备「登录读取」，或勾选多台设备后点击「检查所选」。</p>
            <button @click="navigate('inventory')">前往设备台账</button>
          </div>
        </div>
        <AdaptersPanel
          v-else-if="page === 'adapters'"
          :ui="adapters"
          :locked="locked"
          :demo="data.demo"
          :total="data.devices.length"
          @select="selectAdapters"
        />
        <StoragePanel
          v-else-if="page === 'storage'"
          :ui="storage"
          :locked="locked"
          :selected="!!selected.length"
          :size="reportRows.length"
          @inventory="navigate('inventory')"
        />
        <DiagnosticsPanel v-else-if="page === 'diagnostics'" :ui="diagnostics" :locked="locked" />
        <AcceptancePanel
          v-else
          :ui="acceptance"
          :demo="data.demo"
          :locked="locked"
          :selected="!!selected.length"
          :size="reportRows.length"
          :total="data.devices.length"
          @inventory="navigate('inventory')"
          @output="output"
        />
      </main>
    </section>
    <dialog ref="dialog" @cancel.prevent="!busy && show('')">
      <form @submit.prevent="accept">
        <div class="dialog-header">
          <h2>{{ dialogName }}</h2>
          <button type="button" :disabled="!!busy" class="icon" @click="show('')"><X /></button>
        </div>
        <div class="content">
          <LoginPreview
            v-if="modal === 'login' && loginDevice"
            :device="loginDevice"
            :done="loginDone"
            :demo="data.demo"
          />
          <template v-if="modal === 'edit'">
            <div class="grid">
              <label
                >设备名称 *<input
                  maxlength="80"
                  placeholder="例：北门入口 01"
                  v-model.trim="edit.name"
                  required
              /></label>
              <label
                >IPv4 地址 *<input placeholder="192.168.1.100" v-model.trim="edit.ip" required
              /></label>
              <label
                >分组<input
                  list="groups"
                  placeholder="未分组"
                  maxlength="80"
                  v-model.trim="edit.group"
              /></label>
              <label
                >ONVIF 服务端口<input
                  type="number"
                  min="1"
                  max="65535"
                  required
                  v-model.number="edit.port"
              /></label>
              <label>设备型号<input maxlength="128" v-model.trim="edit.model" /></label>
              <label>固件版本<input maxlength="128" v-model.trim="edit.firmware" /></label>
              <label>序列号<input maxlength="128" v-model.trim="edit.serial" /></label>
              <label class="toggle"
                ><input
                  type="checkbox"
                  v-model="edit.https"
                  @change="
                    edit.port =
                      edit.https && edit.port === 80
                        ? 443
                        : !edit.https && edit.port === 443
                          ? 80
                          : edit.port
                  "
                />使用 HTTPS</label
              >
            </div>
            <p v-if="edit.id && edit.detail" class="note">{{ edit.checked }} · {{ edit.detail }}</p>
            <p>仅更新本项目台账。更改地址、端口或协议会清除上次检查状态。</p>
          </template>
          <label v-if="modal === 'group'"
            >将 {{ selected.length }} 台设备移至<input
              v-model.trim="field"
              list="groups"
              maxlength="80"
              placeholder="留空可取消分组"
          /></label>
          <label v-if="modal === 'project'"
            >项目名称<input
              v-model.trim="field"
              required
              maxlength="60"
              placeholder="例：滨江园区一期"
          /></label>
          <p v-if="modal === 'demo'">
            {{
              data.demo
                ? '演示期间的临时改动将丢弃，已导出的文件会保留。'
                : '将载入 100 台模拟设备。演示项目只存在内存中，检查和接收公告均为本地模拟，退出后返回你的项目。'
            }}
          </p>
          <p v-if="modal === 'remove'">
            从「{{ projectName }}」移除以下
            {{ selected.length }} 条记录，此操作不能撤销。检查历史会保留，现场设备不受影响。
          </p>
          <p v-if="modal === 'check'">
            {{
              data.demo
                ? '将模拟检查以下设备。'
                : '请确认已获授权访问以下设备。每台仅请求一次 ONVIF 设备信息，不提交账号或密码，不修改配置。'
            }}
            每次最多 100 台。
          </p>
          <p v-if="modal === 'import'">
            将向「{{ projectName }}」新增
            {{ incoming.length }} 台设备。存在重复地址时整批不写入。检查结果不会导入。
          </p>
          <div class="preview" v-if="['check', 'import', 'remove'].includes(modal)">
            <div v-for="(r, i) in modal === 'import' ? incoming : selected" :key="i">
              <span>{{ r.name }}</span
              ><code>{{ r.ip }}:{{ r.port }} · {{ r.https ? 'HTTPS' : 'HTTP' }}</code>
            </div>
          </div>
          <template v-if="modal === 'regroup'">
            <label
              >来源分组
              <select v-model="source" data-group-source @change="resetGroupTarget">
                <option v-for="g in groups" :key="g" :value="g">
                  {{ g }} · {{ groupSizes.get(g) }} 台
                </option>
                <option v-if="groupSizes.has('')" value="">
                  未分组 · {{ groupSizes.get('') }} 台
                </option>
              </select>
            </label>
            <label v-if="!ungroup"
              >目标分组
              <input
                v-model.trim="field"
                list="groups"
                data-group-destination
                required
                maxlength="80"
                placeholder="输入新名称，或选择已有分组进行合并"
              />
            </label>
            <label v-if="source" class="toggle"
              ><input type="checkbox" v-model="ungroup" />取消该组全部设备的分组</label
            >
            <p>
              作用于「{{ projectName }}」中该组全部
              {{ groupSizes.get(source) }} 台设备，包含筛选隐藏的记录。设备和检查历史都会保留。
            </p>
            <p v-if="canRegroup" class="note">
              <template v-if="ungroup">这些设备将移至「未分组」。</template>
              <template v-else-if="groupSizes.has(destination)"
                >合并到「{{ destination }}」后，该组将有
                {{ (groupSizes.get(source) || 0) + (groupSizes.get(destination) || 0) }}
                台设备。</template
              >
              <template v-else
                >将{{ source ? '整组改名为' : '未分组的设备移至' }}「{{ destination }}」。</template
              >
            </p>
          </template>
          <template v-if="modal === 'help'">
            <div class="panel-title">
              <Logo />
              <h2>CamQuay 镜港</h2>
              <small>v{{ appVersion }} · MIT</small>
            </div>
            <p>
              「运行自检」只检查本机环境，暂停定时监测，离开后恢复。自检不连接现场设备，不读取真实台账。导出的脱敏文本不含凭据或设备信息。
              如主界面无法打开，请在应用目录用 PowerShell 运行
              <code>.\CamQuay.exe --diagnose</code>，无需 WebView2 界面即可查看结果。
            </p>
            <p>
              手动添加设备或按模板导入。勾选设备后点击「检查所选」，可批量读取无需登录的 ONVIF
              设备信息。
            </p>
            <p>
              在「设备发现」选择网卡并确认授权，核对候选设备后逐台添加。「管理分组」可对整组改名、合并或取消分组。
            </p>
            <p>
              在台账勾选 1 至 100
              台设备，进入「定时监测」确认名单。切换项目、切换演示模式或关闭程序会停止监测。
            </p>
            <p>
              在「视频预览」选择画面后点播放，填写本机台账中对应设备的 HTTPS MJPEG 或 JPEG
              路径。截图含设备信息，请妥善保管。离开预览页会停止播放。
            </p>
            <p>
              「品牌适配」离线分析全项目，暂时停止定时监测，离开后恢复。品牌开关按项目独立生效，关闭程序后重置，演示开关在退出演示后重置。
              仅当正式 HTTPS
              设备最近一次检查成功、自报品牌已识别且与型号无冲突、对应规则已启用时，才可在预览窗口手动填入参考路径。型号推断仅供参考，具体路径请核对设备说明书。
            </p>
            <p>
              在台账勾选 1 至 20 台设备，进入「批量配置」调整设备名称、手动时钟、OSD
              文字或码率上限。此页暂停定时监测，离开后恢复。正式设备需使用
              HTTPS，预检及写入均需逐台授权。
            </p>
            <p>
              预检通过后，请在 5
              分钟内核对原值和计划值，确认后才会写入设备。失败或回读结果不确定时停止后续操作，已执行的更改不会自动回滚。
            </p>
            <p>
              「网络配置」支持多台地址预览。修改地址需停止监测、单选设备并先生成预览。仅支持单网卡同子网静态
              IPv4，保留前缀长度。需人工确认新地址空闲，设备独享的同一张可信 HTTPS
              证书须预先覆盖两个地址。设备可能失联，验证成功后自动更新台账。
            </p>
            <p>
              「录像存储」优先估算台账勾选的设备，未勾选时使用全部筛选结果。请按实际录像计划调整各组的通道、平均码率和时长。
              预设仅供估算，未实测设备。容量按十进制计算，未计入 RAID、格式化等损耗。此页暂停定时监测，离开后恢复并清空估算参数。
            </p>
            <p>
              「智能交付」优先分析台账勾选的设备，未勾选时按筛选结果分析。此页暂停定时监测，离开后恢复。
              最近检查离线或异常会标为异常。未检查、检查超过 24
              小时、时间异常、信息不全或序列号重复均需复核。
            </p>
            <p>
              选择同项目、同来源的标准台账 Excel 或 CSV 作基准，保留八列并填写端口和 HTTPS。
              优先按唯一序列号匹配，缺失时再核对 IP。全项目对比还会列出仅在基准中出现的设备。
              验收报告仅用于离线核对，仍需现场签收。
            </p>
            <p>
              需要账号时，点击设备行的「登录读取」。请确认设备支持 HTTPS，证书受系统信任并匹配设备
              IP。账号和密码仅在 Windows 对话框输入，用于本次 WS-Security 只读请求。
            </p>
            <p>
              在线表示最近一次成功获取型号。离线表示连接失败，异常包括权限不足、证书或格式错误。勾选范围会跨页保留，更改筛选条件会清空勾选。
            </p>
            <p>
              点击顶部「项目备份」可备份或只读校验全部正式项目。恢复前请退出程序，先保留
              %LOCALAPPDATA%\CamQuay 下的原库和日志，按 README 中的步骤操作。
              点击月亮或太阳图标可切换深浅主题。单次导入限 1,000 行、8 MiB。
            </p>
          </template>
          <template v-if="modal === 'backup'">
            <p>
              <b>备份当前用户的全部 {{ data.projects.length }} 个项目</b>，包含设备台账和留存的检查记录。
              当前勾选和筛选不影响备份范围。
            </p>
            <p>
              备份包含 IP、序列号等资产信息，文件未加密。请保存到受控目录，使用新的 .sqlite3 文件名。
              备份时的源库和校验时所选的文件均不能超过 256 MiB。
            </p>
            <label class="toggle">
              <input type="checkbox" v-model="backupConsent" :disabled="!!busy" />
              我已确认备份范围和文件保存权限
            </label>
            <div class="row">
              <button
                type="button"
                class="primary"
                :disabled="!!busy || !backupConsent"
                @click="manageBackup('backup')"
              >
                <DatabaseBackup />新建备份
              </button>
              <button type="button" :disabled="!!busy" @click="manageBackup('verifyBackup')">
                <ShieldCheck />校验已有备份
              </button>
            </div>
            <p class="note" v-if="backupResult" role="status">
              <b>{{ backupResult.saved ? '备份已保存并通过校验' : '备份文件校验通过' }}</b><br />
              {{ backupResult.projects }} 个项目 · {{ backupResult.devices }} 台设备 ·
              {{ backupResult.batches }} 批检查记录 · {{ (backupResult.bytes / 1048576).toFixed(2) }} MiB
            </p>
            <p>校验仅检查文件结构与数据库完整性，不恢复或改写当前台账。恢复前请查看使用说明并保留原库。</p>
          </template>
          <template v-if="modal === 'export'">
            <p>
              导出「{{ projectName }}」的{{ selected.length ? '勾选记录' : '当前列表' }}，共
              {{ reportRows.length }} 台。台账包含
              IP、序列号和最近检查结果。验收报告请在「智能交付」导出。
            </p>
            <div class="row">
              <button type="button" class="primary" @click="output('xlsx')">
                <FileSpreadsheet />Excel 工作簿
              </button>
              <button type="button" @click="output('csv')">CSV 文件</button>
            </div>
          </template>
          <datalist id="groups">
            <option v-for="g in groups" :key="g" :value="g">{{ g }}</option>
          </datalist>
          <div v-if="error" class="warn"><CircleAlert />{{ error }}</div>
        </div>
        <div v-if="loginDone" class="actions">
          <button type="button" @click="navigate('history')"><History />查看检查记录</button>
          <button type="button" class="primary" data-finish-login @click="show('')">完成</button>
        </div>
        <div v-else-if="actionLabel" class="actions">
          <button type="button" :disabled="!!busy" @click="show('')">取消</button>
          <button
            :data-login-confirm="
              modal === 'login' && (data.demo || loginDevice?.https) ? '' : undefined
            "
            :data-simulate="modal === 'login' && data.demo ? '' : undefined"
            :disabled="!!busy || (modal === 'regroup' && !canRegroup)"
            :class="modal === 'remove' ? 'destructive' : 'primary'"
          >
            {{ actionLabel }}
            <ArrowRight v-if="modal === 'login'" />
          </button>
        </div>
      </form>
      <div class="veil" v-if="busy">
        <div>
          <span class="spin" />{{ busy }}
          <b v-if="progress.total">{{ progress.done }} / {{ progress.total }}</b
          ><progress v-if="progress.total" :value="progress.done" :max="progress.total" />
        </div>
      </div>
    </dialog>
    <div v-if="busy && !modal" class="veil">
      <div><span class="spin" />{{ busy }}</div>
    </div>
    <div v-if="toast" role="status" class="toast"><Check />{{ toast }}</div>
  </div>
</template>
