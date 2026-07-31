import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { PianoNoteResponse, PianoSignalState } from '@/types/piano'

export const usePianoStore = defineStore('piano', () => {
  const frequency = ref(0)
  const note = ref('')
  const midiNote = ref<number | undefined>(undefined)
  const centsError = ref(0)
  const signalState = ref<PianoSignalState>('silence')
  const stability = ref(0)
  const isReady = computed(() => midiNote.value !== undefined)

  function update(result: PianoNoteResponse): void {
    frequency.value = result.frequency
    note.value = result.note
    midiNote.value = result.midi_note
    centsError.value = result.cents_error
    stability.value = result.stability
    signalState.value = result.signal_state
  }

  function markUnstable(result: PianoNoteResponse): void {
    signalState.value = 'unstable'
    stability.value = result.stability
  }

  function markSilence(clearDisplay: boolean): void {
    signalState.value = 'silence'
    stability.value = 0
    if (clearDisplay) reset()
  }

  function reset(): void {
    frequency.value = 0
    note.value = ''
    midiNote.value = undefined
    centsError.value = 0
    stability.value = 0
    signalState.value = 'silence'
  }

  return {
    frequency,
    note,
    midiNote,
    centsError,
    signalState,
    stability,
    isReady,
    update,
    markUnstable,
    markSilence,
    reset,
  }
})
