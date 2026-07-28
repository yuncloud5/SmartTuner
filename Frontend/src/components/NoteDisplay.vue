<template>
  <div :class="['note-display', { silent: tunerStore.isSilence }]">
    <div class="current-note">
      <span class="note-label">当前音符:</span>
      <span class="note-value">{{ currentNote }}</span>
    </div>
    <div class="target-note">
      <span class="note-label">目标音符:</span>
      <span class="note-value">{{ targetNote }}</span>
    </div>
    <div class="frequency">
      <span class="freq-label">频率:</span>
      <span class="freq-value">{{ frequency }} Hz</span>
    </div>
    <div v-if="stringIndex" class="string-info">
      <span class="string-label">弦号:</span>
      <span class="string-value">{{ stringIndex }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useTunerStore } from '@/stores/tuner'

const tunerStore = useTunerStore()

const currentNote = computed(() => {
  return tunerStore.isSilence ? '--' : tunerStore.note
})

const targetNote = computed(() => {
  return tunerStore.isSilence ? '--' : tunerStore.target_note
})

const frequency = computed(() => {
  return tunerStore.isSilence ? '--' : tunerStore.frequency.toFixed(2)
})

const stringIndex = computed(() => {
  return tunerStore.string_index
})
</script>

<style scoped>
.note-display {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
  padding: 20px;
  background: rgba(0, 0, 0, 0.1);
  border-radius: 12px;
  min-width: 200px;
}

.note-label,
.freq-label,
.string-label {
  font-size: 14px;
  color: #666;
  margin-right: 8px;
}

.note-value,
.freq-value,
.string-value {
  font-size: 24px;
  font-weight: bold;
  color: #333;
}

.current-note,
.target-note,
.frequency,
.string-info {
  display: flex;
  align-items: center;
  justify-content: center;
}

/* 静音状态样式 */
.note-display.silent .note-value,
.note-display.silent .freq-value {
  color: #999;
}
</style>
