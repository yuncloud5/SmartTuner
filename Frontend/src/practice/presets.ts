import type { PracticePreset } from './types'

function definePreset(
  id: string,
  name: string,
  difficulty: PracticePreset['difficulty'],
  targets: readonly string[],
): PracticePreset {
  return Object.freeze({ id, name, difficulty, targets: Object.freeze([...targets]) })
}

export const PRACTICE_PRESETS: readonly PracticePreset[] = Object.freeze([
  definePreset('four-chord-loop', '四和弦循环', 'beginner', [
    'C_major', 'G_major', 'A_minor', 'F_major',
  ]),
  definePreset('g-major-cadence', 'G大调终止式', 'beginner', [
    'G_major', 'C_major', 'D_major', 'G_major',
  ]),
  definePreset('a-minor-cadence', 'A小调终止式', 'advanced', [
    'A_minor', 'D_minor', 'E_major', 'A_minor',
  ]),
])

export function getPracticePreset(id: string): PracticePreset | undefined {
  return PRACTICE_PRESETS.find((preset) => preset.id === id)
}
