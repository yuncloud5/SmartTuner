<template>
  <div class="keyboard" aria-label="钢琴键盘">
    <div class="keyboard-scroll">
      <div class="keyboard-inner">
        <button
          v-for="midi in keys"
          :key="midi"
          type="button"
          :class="[
            'key',
            { black: isBlack(midi), active: midi === activeMidi, detected: midi === detectedMidi },
          ]"
          :aria-label="noteName(midi)"
        >
          <span v-if="midi % 12 === 0 || midi === 21" class="label">{{ noteName(midi) }}</span>
        </button>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
const props = withDefaults(defineProps<{
  activeMidi?: number
  detectedMidi?: number
  minMidi?: number
  maxMidi?: number
}>(), {
  minMidi: 21,
  maxMidi: 108,
})
const keys = computed(() => Array.from(
  { length: Math.max(0, props.maxMidi - props.minMidi + 1) }, (_, index) => index + props.minMidi,
))
const blackClasses = new Set([1, 3, 6, 8, 10])
const names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
const isBlack = (midi: number): boolean => blackClasses.has(midi % 12)
const noteName = (midi: number): string => `${names[midi % 12]}${Math.floor(midi / 12) - 1}`
</script>

<style scoped>
.keyboard {
  width: 100%;
}
.keyboard-scroll {
  overflow-x: auto;
  padding: 8px 2px 12px;
}
.keyboard-inner {
  display: flex;
  position: relative;
  height: 190px;
  min-width: min-content;
}

/* 白键：等宽，填满可用宽度 */
.key {
  position: relative;
  flex: 1 1 0;
  min-width: 34px;
  height: 100%;
  background: #fff;
  border: 1px solid #cbd5e1;
  border-radius: 0 0 6px 6px;
  z-index: 1;
  cursor: default;
  transition: background .12s;
}

/* 黑键：绝对叠放在两个白键交界处 */
.key.black {
  flex: 0 0 auto;
  width: 60%;
  max-width: 34px;
  height: 60%;
  margin-left: -18px;
  margin-right: -18px;
  background: #1f2937;
  border-color: #111827;
  border-radius: 0 0 4px 4px;
  z-index: 2;
}

/* 目标键高亮 */
.key.active { background: #38bdf8; border-color: #0284c7; }
.key.black.active { background: #f59e0b; border-color: #b45309; }

/* 已识别键（弹对的键） */
.key.detected { background: #86efac; border-color: #16a34a; }
.key.black.detected { background: #4ade80; border-color: #16a34a; }
.key.active.detected { background: #22c55e; border-color: #15803d; }
.key.black.active.detected { background: #16a34a; border-color: #14532d; }

/* 音名标签：白键底部，避免被黑键遮挡 */
.label {
  position: absolute;
  bottom: 8px;
  left: 50%;
  transform: translateX(-50%);
  font-size: 11px;
  color: #64748b;
  pointer-events: none;
}
.key.active .label,
.key.detected .label { color: #0f172a; }
</style>
