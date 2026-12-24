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
  incoming,
  found,
  tasks,
  taskIndex,
  start,
  prefix,
  proposal,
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
  plan,
} = workspace()
const menu = [
  { key: 'inventory', name: '设备台账', icon: Cctv },
  { key: 'plan', name: 'IP 规划', icon: Network },
  { key: 'history', name: '检查记录', icon: History },
  { key: 'report', name: '交付报告', icon: ClipboardList },
] as const
const headings: Record<Page, string> = {
  inventory: '管理设备清单，按需检查连接与设备信息。',
  plan: '依据台账顺序规划地址，只生成预览。',
  history: '每个项目保留最近 30 次检查的逐台结果。',
  report: '导出设备清单与最近一次检查结果。',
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
      login: loginDone.value ? '读取结果' : '登录读取设备信息',
      group: '批量分组',
      project: '新建项目',
      demo: data.value.demo ? '退出演示模式' : '进入演示模式',
      remove: '移除台账记录',
      check: '确认检查名单',
      import: '确认导入清单',
      listen: '接收设备公告',
      found: '收到的设备公告',
      help: '关于镜港',
      export: '导出交付报告',
      '': '',
    })[modal.value],
)
const actionLabel = computed(
  () =>
    ({
      edit: '保存设备',
      login: data.value.demo ? '模拟读取' : loginDevice.value?.https ? '继续输入账号' : '编辑连接',
      group: '保存分组',
      project: '创建项目',
      remove: '确认移除',
      check: '开始检查',
      import: '确认导入',
      demo: '切换模式',
      listen: '开始接收',
      found: '',
      help: '',
      export: '',
      '': '',
    })[modal.value],
)
const task = computed(() => tasks.value[taskIndex.value])
const dialog = ref<HTMLDialogElement>()
const conflicts = computed(() => proposal.value.filter((row) => row.conflict).length)
watch(modal, async (value) => {
  await nextTick()
  if (value && !dialog.value?.open) dialog.value?.showModal()
  if (!value) dialog.value?.close()
})
onMounted(() => mutate('state'))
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
        :class="{ active: page === item.key }"
        @click="navigate(item.key)"
      >
        <component :is="item.icon" />{{ item.name }}
      </button>
      <div class="side-label">快速操作</div>
      <button @click="show('listen')"><Radio />接收设备公告</button>
      <button @click="output('xlsx', true)"><FileDown />下载导入模板</button>
      <div class="spacer"></div>
      <div class="side-info">
        <ShieldCheck /> 只读检查
        <small>{{ data.demo ? '模拟设备 · 不访问网络' : '数据保存在本机' }}</small>
      </div>
      <button @click="show('help')"><CircleHelp />使用说明 <small class="right">v0.2.0</small></button>
    </aside>
    <section class="body">
      <header>
        <FolderOpen />
        <div class="select-wrap">
          <select
            aria-label="切换项目"
            :value="data.project"
            @change="mutate('state', { project: Number(($event.target as HTMLSelectElement).value) })"
          >
            <option v-for="p in data.projects" :key="p.id" :value="p.id">{{ p.name }}</option></select
          ><ChevronDown />
        </div>
        <button class="icon" title="新建项目" @click="show('project')"><Plus /></button>
        <div class="spacer"></div>
        <span class="mode" :class="{ sim: data.demo }"
          ><i />{{ data.demo ? '演示模式 · 数据不保存' : '本地项目' }}</span
        >
        <button class="plain" @click="show('demo')">
          <FlaskConical />{{ data.demo ? '退出演示' : '体验演示' }}
        </button>
      </header>
      <main>
        <div class="heading">
          <div>
            <h1>{{ menu.find((m) => m.key === page)?.name }}</h1>
            <p>{{ headings[page] }}</p>
          </div>
          <div class="row" v-if="page === 'inventory'">
            <button @click="loadFile"><FileUp />导入清单</button>
            <button @click="show('export')" :disabled="!reportRows.length"><FileDown />导出报告</button>
            <button class="primary" @click="editor()"><Plus />添加设备</button>
          </div>
          <button v-else class="plain" @click="navigate('inventory')"><ChevronLeft />返回台账</button>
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
              <button class="icon" :disabled="index >= pages" @click="index++"><ChevronRight /></button>
            </footer>
          </div>
        </template>

        <div class="panel tool-page" v-else-if="page === 'plan'">
          <div class="panel-title">
            <Network />
            <h2>连续地址分配</h2>
            <small>已选 {{ selected.length }} 台</small>
          </div>
          <p>仅核对本项目的地址占用情况，未检测实际网络。按当前排序分配，不修改台账或设备。</p>
          <form class="row" @submit.prevent="plan">
            <label>起始 IP<input required v-model.trim="start" /></label
            ><label
              >前缀长度<input type="number" required min="8" max="30" v-model.number="prefix"
            /></label>
            <button class="primary" :disabled="!selected.length">生成预览</button>
          </form>
          <div v-if="!selected.length" class="empty">
            <Network />
            <p>请先在台账中勾选需要规划的设备。</p>
            <button @click="navigate('inventory')">选择设备</button>
          </div>
          <template v-else>
            <p v-if="proposal.length">
              已规划 {{ proposal.length }} 个地址，发现 {{ conflicts }} 处占用。
            </p>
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
                  <tr v-for="(r, i) in selected" :key="r.id">
                    <td>{{ r.name }}</td>
                    <td>{{ r.ip }}</td>
                    <td>{{ proposal[i]?.next || '—' }}</td>
                    <td :class="{ bad: proposal[i]?.conflict }">
                      {{ proposal[i]?.conflict || (proposal.length ? '无冲突' : '—') }}
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </template>
        </div>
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
                }}<small>{{ t.results.length }} 台设备 · {{ count(t.results).online }} 台在线</small>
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
        <div v-else class="panel tool-page">
          <div class="panel-title">
            <FileSpreadsheet />
            <h2>{{ projectName }}</h2>
            <small>{{ data.demo ? '演示数据' : '项目台账' }}</small>
          </div>
          <p>
            当前范围为{{
              selected.length
                ? '已选择的设备'
                : filtered.length === data.devices.length
                  ? '整个项目'
                  : '筛选结果'
            }}，共 {{ reportRows.length }} 台。可返回台账调整范围。
          </p>
          <div class="summary">
            <div v-for="(label, key) in labels" :key="key">
              {{ label }}<b>{{ count(reportRows)[key] }}</b>
            </div>
          </div>
          <p>
            Excel 包含可筛选的设备明细和交付汇总。CSV 仅包含明细，使用 UTF-8 编码。导出内容包含 IP
            和序列号，分享前请检查。
          </p>
          <div class="row">
            <button class="primary" :disabled="!reportRows.length" @click="output('xlsx')">
              <Download />导出 Excel
            </button>
            <button :disabled="!reportRows.length" @click="output('csv')">导出 CSV</button>
          </div>
        </div>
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
                >分组<input list="groups" placeholder="未分组" maxlength="80" v-model.trim="edit.group"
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
            >项目名称<input v-model.trim="field" required maxlength="60" placeholder="例：滨江园区一期"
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
          <p v-if="modal === 'listen'">
            {{
              data.demo
                ? '将在本地模拟收到设备公告。'
                : '在默认网卡被动接收 8 秒 ONVIF Hello 公告。仅用于已授权的可信局域网。已开机的设备可能不会主动发送公告，可改用手动添加。'
            }}
          </p>
          <template v-if="modal === 'found'"
            ><p>
              收到
              {{ found.length }}
              条可用公告。选择地址后请核实来源，再填写设备名称。没有收到公告时可手动添加。
            </p>
            <button v-for="r in found" :key="r.ip" type="button" class="hint" @click="editor(r)">
              <Plus />{{ r.ip }}:{{ r.port }}
            </button></template
          >
          <template v-if="modal === 'help'">
            <div class="panel-title">
              <Logo />
              <h2>CamQuay 镜港</h2>
              <small>v0.2.0 · MIT</small>
            </div>
            <p>
              手动添加设备或按模板导入。勾选设备后点击「检查所选」，可批量读取无需登录的 ONVIF 设备信息。
            </p>
            <p>
              需要账号时，点击设备行的「登录读取」。请确认设备支持 HTTPS，证书受系统信任并匹配设备
              IP。账号和密码仅在 Windows 对话框输入，用于本次 WS-Security 只读请求。
            </p>
            <p>
              在线表示最近一次成功获取型号。离线表示连接失败，异常包括权限不足、证书或格式错误。勾选范围会跨页保留，更改筛选条件会清空勾选。
            </p>
            <p>
              正式台账及检查历史保存在当前用户的 %LOCALAPPDATA%\CamQuay 目录，关闭程序后可备份
              data.sqlite3。单次导入限 1,000 行、8 MiB。
            </p>
          </template>
          <template v-if="modal === 'export'">
            <p>
              导出「{{ projectName }}」的{{ selected.length ? '勾选记录' : '当前列表' }}，共
              {{ reportRows.length }} 台。报告包含 IP、序列号和最近检查结果。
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
          <button type="button" class="primary" @click="show('')">完成</button>
        </div>
        <div v-else-if="actionLabel" class="actions">
          <button type="button" :disabled="!!busy" @click="show('')">取消</button>
          <button
            :data-login-confirm="modal === 'login' && (data.demo || loginDevice?.https) ? '' : undefined"
            :data-simulate="modal === 'login' && data.demo ? '' : undefined"
            :disabled="!!busy"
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
