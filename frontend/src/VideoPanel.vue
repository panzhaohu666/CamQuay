<script setup lang="ts">
import { computed, onMounted, ref, toRef, watch } from 'vue'
import {
  Camera,
  Check,
  ChevronDown,
  CircleAlert,
  Grid2X2,
  Play,
  RectangleHorizontal,
  Repeat2,
  Square,
  Video,
  VideoOff,
} from 'lucide-vue-next'
import type { Device, Snapshot } from './inventory'
import { ask } from './bridge'
import { usePreview } from './preview'
import { drawDemoFrame } from './demoVideo'

const props = defineProps<{ snapshot: Snapshot; selected: Device[] }>()
const ui = usePreview(toRef(props, 'snapshot'), props.selected, ask)
const canvases: HTMLCanvasElement[] = []
const moments = ref(['', '', '', ''])
const saving = ref(false)
const saved = ref(false)
const message = ref('')
const limited = props.selected.length > 4
const devices = computed(() => new Map(props.snapshot.devices.map((row) => [row.id, row])))
const current = computed(() => devices.value.get(ui.current.device))
const count = computed(() => ui.slots.filter((s) => s.ready).length)

function stamp() {
  const now = new Date()
  return now.toLocaleDateString('sv-SE') + ' ' + now.toLocaleTimeString('en-GB', { hour12: false })
}

function resize(canvas: HTMLCanvasElement, width: number, height: number) {
  if (canvas.width !== width) canvas.width = width
  if (canvas.height !== height) canvas.height = height
}

onMounted(() => {
  for (const [index, tile] of ui.slots.entries()) {
    watch(
      () => [tile.playing, tile.session] as const,
      ([playing, session], _, cleanup) => {
        const canvas = canvases[index]
        const ctx = canvas.getContext('2d')!
        if (!playing) {
          resize(canvas, 1, 1)
          moments.value[index] = ''
          return
        }
        let alive = true
        let timer: number
        cleanup(() => {
          alive = false
          window.clearTimeout(timer)
        })
        async function paint() {
          const start = performance.now()
          const revision = tile.revision
          try {
            if (props.snapshot.demo) {
              resize(canvas, tile.sub ? 480 : 960, tile.sub ? 270 : 540)
              drawDemoFrame(ctx, tile.device, start / 1000)
            } else {
              const jpeg = await ask<string>('previewFrame', { session, sub: tile.sub })
              if (!alive) return
              if (tile.revision === revision) {
                const raw = Uint8Array.from(atob(jpeg), (char) => char.charCodeAt(0))
                const frame = await createImageBitmap(new Blob([raw], { type: 'image/jpeg' }))
                try {
                  if (!alive) return
                  if (tile.revision === revision) {
                    const scale = Math.min(1, 1920 / Math.max(frame.width, frame.height))
                    resize(
                      canvas,
                      Math.max(1, Math.round(frame.width * scale)),
                      Math.max(1, Math.round(frame.height * scale)),
                    )
                    ctx.drawImage(frame, 0, 0, canvas.width, canvas.height)
                  }
                } finally {
                  frame.close()
                }
              }
            }
            if (tile.revision === revision) {
              moments.value[index] = stamp()
              tile.ready = true
            }
            timer = window.setTimeout(paint, Math.max(0, 100 - (performance.now() - start)))
          } catch (e) {
            if (alive)
              ui.stop(
                index,
                e instanceof Error && !(e instanceof DOMException)
                  ? e.message
                  : '画面无法解码，请核对视频格式。',
              )
          }
        }
        void paint()
      },
      { immediate: true },
    )
  }
})

watch(
  () => [ui.active, ui.current.device, ui.current.revision],
  () => {
    saved.value = false
    message.value = ''
  },
)

async function capture() {
  if (saving.value || !ui.current.ready || !current.value) return
  saving.value = true
  saved.value = false
  message.value = ''
  try {
    const source = canvases[ui.active]
    const image = document.createElement('canvas')
    image.width = source.width
    image.height = source.height
    const ctx = image.getContext('2d')!
    ctx.drawImage(source, 0, 0)
    const font = Math.max(12, Math.round(image.width / 46))
    ctx.fillStyle = 'rgba(7,18,34,.78)'
    ctx.fillRect(0, image.height - 2.3 * font, image.width, 2.3 * font)
    ctx.fillStyle = '#fff'
    ctx.font = font + 'px "Microsoft YaHei UI", sans-serif'
    const tag = props.snapshot.demo ? '演示' : '实况'
    ctx.fillText(
      tag + '  ·  ' + current.value.name,
      font,
      image.height - font * 0.8,
      image.width * 0.48,
    )
    ctx.textAlign = 'right'
    ctx.fillText(
      moments.value[ui.active],
      image.width - font,
      image.height - font * 0.8,
      image.width * 0.44,
    )
    const jpeg = image.toDataURL('image/jpeg', 0.92).split(',')[1]
    saved.value = await ask<boolean>('captureFrame', { jpeg })
  } catch (e) {
    message.value = e instanceof Error ? e.message : '截图未保存。'
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="video-page">
    <div class="panel controls">
      <div class="layout" aria-label="画面布局">
        <button :aria-pressed="!ui.quad" data-single @click="ui.layout(false)" title="单画面">
          <RectangleHorizontal />单画面
        </button>
        <button :aria-pressed="ui.quad" @click="ui.layout(true)" title="四画面">
          <Grid2X2 />四画面
        </button>
      </div>
      <div class="picker">
        <select
          aria-label="当前画面的设备"
          :value="ui.current.device"
          @change="ui.choose(Number(($event.target as HTMLSelectElement).value))"
        >
          <option :value="0">选择设备</option>
          <option v-for="row in snapshot.devices" :key="row.id" :value="row.id">
            {{ row.name }} · {{ row.ip }}
          </option>
        </select>
        <ChevronDown />
      </div>
      <button v-if="ui.current.playing" data-stop-video @click="ui.stop(ui.active)">
        <Square />停止
      </button>
      <button v-else class="primary" :disabled="!current || ui.current.pending" @click="ui.play()">
        <Play />播放
      </button>
      <button
        data-stream
        :disabled="!ui.current.ready || !ui.current.hasSub"
        @click="ui.switchStream"
        :title="ui.current.hasSub ? '切换主辅码流' : '本路未配置辅码流'"
      >
        <Repeat2 />{{ ui.current.sub ? '切主码流' : '切辅码流' }}
      </button>
      <button class="primary" data-capture :disabled="!ui.current.ready || saving" @click="capture">
        <Camera />截图
      </button>
    </div>
    <div class="screen" :class="{ quad: ui.quad }">
      <button
        v-for="(tile, i) in ui.slots"
        v-show="ui.quad || i === ui.active"
        :key="i"
        :data-tile-3="i === 2 ? '' : undefined"
        :data-live-frame="tile.ready ? '' : undefined"
        :aria-pressed="ui.active === i"
        :aria-label="'选择画面 ' + (i + 1)"
        class="tile"
        @click="ui.active = i"
        @dblclick="ui.layout(!ui.quad)"
      >
        <canvas
          :ref="
            (el) => {
              if (el) canvases[i] = el as HTMLCanvasElement
            }
          "
          v-show="tile.ready"
        ></canvas>
        <span class="overlay">
          <span class="identity"
            ><b>0{{ i + 1 }}</b
            >{{ devices.get(tile.device)?.name || '未选择设备' }}</span
          >
          <span v-if="tile.ready" class="signal"
            ><i />{{ snapshot.demo ? '演示' : '实况' }} · {{ tile.sub ? '辅码流' : '主码流' }}</span
          >
        </span>
        <span v-if="tile.ready" class="clock">{{ moments[i] }}</span>
        <span v-else class="placeholder">
          <CircleAlert v-if="tile.error" class="alert-icon" /><Video
            v-else-if="tile.device"
          /><VideoOff v-else />
          {{
            tile.error ||
            (tile.pending
              ? '等待授权'
              : tile.playing
                ? '正在接收画面…'
                : tile.device
                  ? '已停止 · 点击上方播放'
                  : '选择此画面，再从上方选择设备')
          }}
        </span>
      </button>
    </div>
    <div class="status-line" role="status">
      <span class="playing"><i />播放中 {{ count }} / {{ ui.quad ? 4 : 1 }}</span>
      <span v-if="saved" data-saved class="success"><Check />截图已保存</span>
      <span v-else-if="message" class="bad">{{ message }}</span>
      <span v-else-if="limited">已载入勾选的前 4 台设备，可按需改选。</span>
      <span v-else-if="!snapshot.devices.length">请先在台账添加设备。</span>
      <span v-else-if="snapshot.demo">本地模拟画面 · 双击画面切换布局</span>
      <span v-else>支持 HTTPS MJPEG / JPEG · 离开页面后停止播放</span>
      <button class="link right" :disabled="!ui.slots.some((s) => s.playing)" @click="ui.stopAll">
        全部停止
      </button>
    </div>
  </section>
</template>

<style scoped>
.video-page {
  display: flex;
  flex-direction: column;
  flex: 1;
  gap: 14px;
  min-height: 0;
}
.controls {
  display: flex;
  flex-direction: row;
  align-items: center;
  flex: none;
  gap: 12px;
  padding: 14px;
}
.layout {
  display: flex;
  background: #f0f4fa;
  padding: 3px;
  border-radius: 9px;
}
.layout button {
  background: transparent;
  border: none;
  height: 31px;
  color: #59708b;
  font-size: 13px;
  padding-inline: 12px;
}
.layout button[aria-pressed='true'] {
  color: var(--blue);
  background: white;
  box-shadow: 0 1px 4px #0c254020;
  font-weight: 600;
}
.picker {
  flex: 1;
  position: relative;
  min-width: 0;
}
.picker select {
  appearance: none;
  padding-right: 28px;
  width: 100%;
  text-overflow: ellipsis;
}
.picker svg {
  position: absolute;
  right: 9px;
  top: 10px;
  pointer-events: none;
}
.screen {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 9px;
  min-height: 0;
  flex: 1;
}
.screen.quad {
  grid-template-columns: repeat(2, minmax(0, 1fr));
  grid-template-rows: repeat(2, minmax(0, 1fr));
}
.tile {
  position: relative;
  padding: 0;
  border: 0;
  border-radius: 10px;
  background: #101e30;
  height: 100%;
  width: 100%;
  overflow: hidden;
  color: #fff;
}
.tile:hover:not(:disabled) {
  background: #152539;
  color: white;
}
.tile[aria-pressed='true'] {
  box-shadow: 0 0 0 3px #2861e7;
}
canvas {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #0a1524;
}
.overlay,
.identity,
.signal,
.status-line,
.playing,
.success {
  display: flex;
  align-items: center;
  gap: 8px;
}
.overlay {
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  padding: 12px 14px 24px;
  justify-content: space-between;
  background: linear-gradient(#06121fd9, transparent);
  pointer-events: none;
}
.identity {
  text-shadow: 0 1px 2px #071427;
  overflow: hidden;
  white-space: nowrap;
  font-weight: 600;
}
.identity b {
  background: #101e30c9;
  padding: 4px 6px;
  border-radius: 5px;
  font:
    600 12px Consolas,
    monospace;
}
.tile[aria-pressed='true'] b {
  background: #2861e7;
}
.signal {
  font-size: 12px;
  padding: 4px 9px;
  border-radius: 5px;
  background: #0b1828b8;
}
.signal i,
.playing i {
  color: #54edb1;
  background: currentColor;
}
.clock {
  position: absolute;
  bottom: 10px;
  right: 12px;
  font:
    13px Consolas,
    monospace;
  padding: 3px 7px;
  border-radius: 4px;
  background: #091424a6;
}
.placeholder {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  color: #abbcd3;
  white-space: normal;
  max-width: 85%;
  line-height: 1.6;
}
.placeholder svg {
  width: 30px;
  height: 30px;
}
.alert-icon {
  color: #ffbf79;
}
.status-line {
  flex: none;
  gap: 20px;
  font-size: 13px;
  color: var(--weak);
  padding: 0 3px;
}
.playing {
  font-weight: 600;
  color: #263c5d;
}
.playing i,
.success {
  color: #05946e;
}
@media (max-width: 1150px), (max-height: 750px) {
  .video-page {
    gap: 11px;
  }
  .controls {
    gap: 8px;
    padding: 10px;
  }
  .controls button {
    padding-inline: 10px;
    font-size: 13px;
  }
  .overlay {
    padding: 9px 10px 18px;
  }
  .identity {
    font-size: 13px;
  }
}
@media (max-width: 960px) {
  .layout svg,
  .controls > button svg {
    display: none;
  }
  .status-line {
    font-size: 12px;
    gap: 9px;
  }
}
</style>
