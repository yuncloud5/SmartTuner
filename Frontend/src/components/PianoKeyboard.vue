<template>
  <div class="keyboard" aria-label="88 键钢琴键盘">
    <button
      v-for="midi in keys"
      :key="midi"
      type="button"
      :class="['key', { black: isBlack(midi), active: midi === activeMidi }]"
      :aria-label="noteName(midi)"
    >
      <span v-if="midi % 12 === 0 || midi === 21" class="label">{{ noteName(midi) }}</span>
    </button>
  </div>
</template>

<script setup lang="ts">
const props = defineProps<{ activeMidi?: number }>()
const keys = Array.from({ length: 88 }, (_, index) => index + 21)
const blackClasses = new Set([1, 3, 6, 8, 10])
const names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
const isBlack = (midi: number): boolean => blackClasses.has(midi % 12)
const noteName = (midi: number): string => `${names[midi % 12]}${Math.floor(midi / 12) - 1}`
void props
</script>

<style scoped>
.keyboard { display: flex; position: relative; width: min(100%, 980px); height: 180px; margin: 24px auto; overflow-x: auto; padding-bottom: 8px; }
.key { position: relative; flex: 0 0 27px; height: 170px; background: #fff; border: 1px solid #94a3b8; border-radius: 0 0 4px 4px; z-index: 1; }
.key.black { flex-basis: 0; width: 17px; height: 105px; margin-left: -9px; margin-right: -8px; background: #1f2937; border-color: #111827; z-index: 2; }
.key.active { background: #38bdf8; border-color: #0284c7; }
.key.black.active { background: #f59e0b; }
.label { position: absolute; bottom: 8px; left: 50%; transform: translateX(-50%); font-size: 10px; color: #475569; }
</style>
