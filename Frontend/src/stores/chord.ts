import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import type {
  ChordAnalysisResponse,
  ChordCandidateResponse,
  ChordQuality,
  ChordSignalState,
} from '@/types/chord'

export const useChordStore = defineStore('chord', () => {
  const label = ref('')
  const root = ref('')
  const quality = ref<ChordQuality | undefined>(undefined)
  const confidence = ref(0)
  const signalState = ref<ChordSignalState>('silence')
  const stability = ref(0)
  const sampleCount = ref(0)
  const candidateLabel = ref('')
  const candidateRoot = ref('')
  const candidateQuality = ref<ChordQuality | undefined>(undefined)
  const candidateConfidence = ref(0)
  const candidates = ref<ChordCandidateResponse[]>([])
  const rejectionReason = ref('')
  const analysisTimeMs = ref(0)
  const isReady = computed(() => label.value.length > 0)

  function apply(result: ChordAnalysisResponse): void {
    signalState.value = result.signal_state
    stability.value = result.stability
    sampleCount.value = result.sample_count
    candidates.value = result.candidates
    rejectionReason.value = result.rejection_reason
    analysisTimeMs.value = result.analysis_time_ms

    if (result.recognized) {
      candidateLabel.value = result.label
      candidateRoot.value = result.root
      candidateQuality.value = result.quality
      candidateConfidence.value = result.confidence
      if (result.signal_state === 'stable') {
        label.value = result.label
        root.value = result.root
        quality.value = result.quality
        confidence.value = result.confidence
      }
    } else {
      candidateLabel.value = ''
      candidateRoot.value = ''
      candidateQuality.value = undefined
      candidateConfidence.value = result.confidence
    }

    if (result.clear_display) clearStableDisplay()
  }

  function clearStableDisplay(): void {
    label.value = ''
    root.value = ''
    quality.value = undefined
    confidence.value = 0
  }

  function reset(): void {
    clearStableDisplay()
    signalState.value = 'silence'
    stability.value = 0
    sampleCount.value = 0
    candidateLabel.value = ''
    candidateRoot.value = ''
    candidateQuality.value = undefined
    candidateConfidence.value = 0
    candidates.value = []
    rejectionReason.value = ''
    analysisTimeMs.value = 0
  }

  return {
    label,
    root,
    quality,
    confidence,
    signalState,
    stability,
    sampleCount,
    candidateLabel,
    candidateRoot,
    candidateQuality,
    candidateConfidence,
    candidates,
    rejectionReason,
    analysisTimeMs,
    isReady,
    apply,
    reset,
  }
})
