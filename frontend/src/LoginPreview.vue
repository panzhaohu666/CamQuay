<script setup lang="ts">
import { Cctv, CircleAlert, FlaskConical, ShieldCheck } from 'lucide-vue-next'
import { labels } from './workspace'
import type { Device } from './inventory'

defineProps<{ device: Device; demo: boolean; done: boolean }>()
</script>
<template>
  <section class="login-preview" data-login-dialog>
    <div class="target">
      <span class="camera"><Cctv /></span>
      <div>
        <h2>{{ device.name }}</h2>
        <code>{{ device.https ? 'HTTPS' : 'HTTP' }} · {{ device.ip }}:{{ device.port }}</code>
      </div>
      <span :class="['badge', device.status]"><i />{{ labels[device.status] }}</span>
    </div>
    <div
      class="observation"
      :class="done ? device.status : 'unknown'"
      role="status"
      :data-login-result="done ? '' : undefined"
      :data-status="device.status"
    >
      <div class="row">
        <b>{{ done ? (device.status === 'online' ? '读取成功' : '读取未成功') : '上次检查' }}</b>
        <small class="right">{{ device.checked || '暂无记录' }}</small>
      </div>
      <p v-if="device.detail">{{ device.detail }}</p>
    </div>
    <dl aria-label="当前台账">
      <dt>台账型号</dt>
      <dd>{{ device.model || '—' }}</dd>
      <dt>序列号</dt>
      <dd>{{ device.serial || '—' }}</dd>
      <dt>固件版本</dt>
      <dd>{{ device.firmware || '—' }}</dd>
    </dl>
    <div class="advice">
      <template v-if="done">
        <ShieldCheck />
        <p>
          {{
            device.status === 'online'
              ? '本次检查已记录。台账仅更新了设备返回的非空信息。'
              : '本次检查已记录。上方型号、序列号和固件版本沿用原台账，需现场核实。'
          }}
        </p>
      </template>
      <template v-else-if="demo">
        <FlaskConical />
        <p>演示模式仅模拟读取这台设备，无需输入账号或密码，也不会访问现场网络。</p>
      </template>
      <template v-else-if="!device.https">
        <CircleAlert />
        <p>
          登录读取仅支持 HTTPS。请先核实设备的 HTTPS 服务端口，再点击「编辑连接」更新台账。仅支持 HTTP
          的设备可使用免登录检查。
        </p>
      </template>
      <template v-else>
        <ShieldCheck />
        <p>
          确认已获授权后，在 Windows 对话框输入 ONVIF 账号和密码。仅向这台设备发送一次 WS-Security
          只读请求，不保存凭据。
        </p>
      </template>
    </div>
  </section>
</template>
<style scoped>
.login-preview {
  display: grid;
  gap: 16px;
  min-width: 0;
  user-select: text;
  overflow-wrap: anywhere;
}
.target {
  display: grid;
  gap: 12px;
  grid-template-columns: 44px 1fr auto;
  align-items: center;
}
.camera {
  display: grid;
  place-items: center;
  height: 44px;
  border-radius: 12px;
  background: #ebf2ff;
  color: var(--blue);
}
.camera svg {
  width: 23px;
  height: 23px;
}
code {
  display: block;
  margin-top: 5px;
  color: #52647c;
}
.observation {
  background: var(--light);
  color: var(--accent);
  padding: 12px 14px;
  border-radius: 9px;
}
.observation p {
  margin-top: 4px;
  color: #344961;
}
dl {
  display: grid;
  grid-template-columns: 92px 1fr;
  gap: 10px;
  margin: 0;
}
dt {
  color: var(--weak);
}
dd {
  margin: 0;
}
.advice {
  display: flex;
  align-items: start;
  gap: 8px;
  padding-top: 13px;
  border-top: 1px solid var(--line);
  font-size: 13px;
}
.advice svg {
  margin-top: 3px;
  color: var(--blue);
}
</style>
