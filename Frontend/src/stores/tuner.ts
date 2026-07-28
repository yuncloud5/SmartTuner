import { ref, computed } from 'vue'
import { defineStore } from 'pinia'
import { TuningResult } from '@/types/tuner'

export const useTunerStore = defineStore('tuner', () => {
  // 状态
  const frequency = ref<number>(0)
  const note = ref<string>('')
  const target_note = ref<string>('')
  const target_frequency = ref<number>(0)
  const cents_error = ref<number>(0)
  const status = ref<'in_tune' | 'sharp' | 'flat'>('flat')
  const string_index = ref<number | undefined>(undefined)
  const midi_note = ref<number>(0)
  const isSilence = ref<boolean>(true)

  // 计算属性
  const isReady = computed(() => !isSilence.value && frequency.value > 0)

  // 更新结果
  const updateResult = (result: TuningResult) => {
    frequency.value = result.frequency
    note.value = result.note
    target_note.value = result.target_note
    target_frequency.value = result.target_frequency
    cents_error.value = result.cents_error
    status.value = result.status
    string_index.value = result.string_index
    midi_note.value = result.midi_note
    isSilence.value = false
  }

  // 重置状态
  const reset = () => {
    frequency.value = 0
    note.value = ''
    target_note.value = ''
    target_frequency.value = 0
    cents_error.value = 0
    status.value = 'flat'
    string_index.value = undefined
    midi_note.value = 0
    isSilence.value = true
  }

  return {
    frequency,
    note,
    target_note,
    target_frequency,
    cents_error,
    status,
    string_index,
    midi_note,
    isSilence,
    isReady,
    updateResult,
    reset
  }
})
