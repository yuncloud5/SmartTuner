import type { PianoObservation } from '@/audio/piano/pianoStream'

export const PIANO_PRACTICE_PRESETS = [
  { id: 'ascending', name: 'C 大调上行', targets: [60, 62, 64, 65, 67] },
  { id: 'steps', name: '上下行练习', targets: [60, 62, 64, 62, 60] },
  { id: 'repeat', name: '同音重复练习', targets: [60, 60, 62, 62, 64] },
] as const

export interface PianoPracticeSession {
  targets: readonly number[]
  index: number
  errors: number
  lastMidi: number | null
  phase: 'active' | 'complete' | 'stopped'
  feedback: 'ready' | 'correct' | 'incorrect' | 'repeat' | 'complete' | 'stopped'
  startedAt: number
  finishedAt: number | null
}

export function pianoNoteName(midi: number): string {
  const names = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B']
  return names[midi % 12] + (Math.floor(midi / 12) - 1)
}

export function createPianoSession(targets: readonly number[], now: number): PianoPracticeSession {
  if (!targets.length || targets.some(midi => !Number.isInteger(midi) || midi < 21 || midi > 108)) {
    throw new Error('练习目标必须是有效的钢琴 MIDI 音符')
  }
  return {
    targets: [...targets], index: 0, errors: 0, lastMidi: null,
    phase: 'active', feedback: 'ready', startedAt: now, finishedAt: null,
  }
}

export function stopPianoSession(session: PianoPracticeSession, now: number): PianoPracticeSession {
  if (session.phase !== 'active') return session
  return { ...session, phase: 'stopped', feedback: 'stopped', finishedAt: now }
}

/** 只消费稳定识别；同一持续音只计一次，松键或换音后才接收下一次。 */
export function observePianoSession(
  session: PianoPracticeSession, result: PianoObservation, now: number,
): PianoPracticeSession {
  if (session.phase !== 'active') return session
  if (result.silence) {
    return result.clear_display ? { ...session, lastMidi: null } : session
  }
  if (result.signal_state !== 'stable' || result.midi_note === session.lastMidi) return session
  const midi = result.midi_note
  if (midi !== session.targets[session.index]) {
    return { ...session, lastMidi: midi, errors: session.errors + 1, feedback: 'incorrect' }
  }
  const index = session.index + 1
  if (index === session.targets.length) {
    return { ...session, index, lastMidi: midi, phase: 'complete', feedback: 'complete', finishedAt: now }
  }
  return {
    ...session, index, lastMidi: midi,
    feedback: session.targets[index] === midi ? 'repeat' : 'correct',
  }
}
