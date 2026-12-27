<template>
  <section class="camera-preview" aria-label="摄像头预览">
    <div class="card-head">
      <span class="card-title">摄像头画面</span>
      <span class="status-chip" :class="stream ? 'on' : 'off'">
        <span class="dot"></span>{{ stream ? '已开启' : '未开启' }}
      </span>
    </div>

    <div v-show="stream" class="video-wrap">
      <video ref="video" autoplay muted playsinline aria-label="实时摄像头画面"></video>
    </div>

    <div v-show="!stream" class="placeholder" :class="{ busy: starting }">
      <p class="placeholder-title">{{ starting ? '正在请求摄像头…' : '摄像头未开启' }}</p>
      <p class="placeholder-text">可选开启摄像头，用于观察手型与后续人工校准。画面仅在本页显示，不影响正常练习。</p>
    </div>

    <p v-if="error" role="alert" class="camera-error">{{ error }}</p>
    <p v-if="playbackError" role="alert" class="camera-error">
      无法播放预览，请重试。
      <button type="button" class="btn btn-outline btn-sm" @click="playPreview">重试播放</button>
    </p>

    <div class="camera-actions">
      <button v-if="!stream && !starting" type="button" class="btn btn-primary" @click="start">开启摄像头</button>
      <button v-else type="button" class="btn btn-outline" @click="stop">
        {{ starting ? '取消开启' : '关闭摄像头' }}
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useCamera } from '@/composables/useCamera'

const { stream, starting, error, start, stop } = useCamera()
const video = ref<HTMLVideoElement | null>(null)
const playbackError = ref(false)

// 向父组件暴露摄像头开启状态，供「实时反馈」卡片的设备状态徽标使用。
const cameraOn = computed(() => !!stream.value)
defineExpose({ cameraOn })

async function playPreview(): Promise<void> {
  const element = video.value
  const current = stream.value
  if (!element || !current) return
  playbackError.value = false
  try {
    await element.play()
  } catch {
    if (stream.value === current) playbackError.value = true
  }
}

watch(stream, (current) => {
  playbackError.value = false
  if (!video.value) return
  video.value.srcObject = current
  if (current) void playPreview()
}, { flush: 'post' })

onBeforeUnmount(() => {
  if (video.value) video.value.srcObject = null
})
</script>

<style scoped>
.camera-preview {
  background: #fff;
  border: 1px solid #e2e8f0;
  border-radius: 14px;
  padding: 20px;
}
.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 16px;
}
.card-title { font-size: 15px; font-weight: 600; color: #0f172a; }

.status-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: 999px;
  font-size: 12px;
  background: #f1f5f9;
  color: #64748b;
}
.status-chip .dot { width: 8px; height: 8px; border-radius: 50%; background: #94a3b8; }
.status-chip.on { background: #e0f2fe; color: #0369a1; }
.status-chip.on .dot { background: #0ea5e9; }

.video-wrap {
  border-radius: 10px;
  overflow: hidden;
  background: #0f172a;
  aspect-ratio: 16 / 9;
  display: flex;
  align-items: center;
  justify-content: center;
}
video {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.placeholder {
  border: 1px dashed #cbd5e1;
  border-radius: 10px;
  background: #f8fafc;
  padding: 32px 20px;
  text-align: center;
  min-height: 160px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
}
.placeholder.busy { background: #f0f9ff; border-color: #7dd3fc; }
.placeholder-title { margin: 0; font-size: 15px; font-weight: 600; color: #334155; }
.placeholder-text { margin: 0; font-size: 13px; color: #64748b; line-height: 1.6; max-width: 360px; }

.camera-error { margin: 12px 0 0; color: #b91c1c; font-size: 13px; }

.camera-actions { display: flex; gap: 10px; margin-top: 16px; flex-wrap: wrap; }
.btn {
  padding: 10px 18px;
  border-radius: 8px;
  font-size: 14px;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  transition: background .15s, border-color .15s;
}
.btn-primary { background: #0369a1; color: #fff; }
.btn-primary:hover { background: #075985; }
.btn-outline { background: #fff; color: #0369a1; border-color: #cbd5e1; }
.btn-outline:hover { background: #f0f9ff; border-color: #0369a1; }
.btn:focus-visible { outline: 2px solid #0369a1; outline-offset: 2px; }
.btn-sm { padding: 6px 12px; font-size: 13px; margin-left: 8px; }
.camera-error .btn { vertical-align: middle; }
</style>
