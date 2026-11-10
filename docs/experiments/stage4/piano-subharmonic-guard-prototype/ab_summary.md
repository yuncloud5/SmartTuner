# T1 prototype A/B (development diagnostic only)

Manifest: `D:\SmartTuner\experiments\datasets\iowa-piano-2001\manifest.csv` (33 files, SHA in report.json).
No holdout file is read by this script; these numbers are not an independent test.

| rule | accuracy | coverage | high-register acc | changed vs product |
| --- | ---: | ---: | ---: | ---: |
| product_v2_binary_guard | 0.7273 | 1.0000 | 0.5000 | 0 |
| B_harmonic_support_default | 0.7273 | 1.0000 | 0.5000 | 0 |
| B2_harmonic_support_lowest_probe | 0.7273 | 1.0000 | 0.5000 | 0 |
| C_harmonic_sum | 0.7576 | 1.0000 | 0.5833 | 1 |
| B_support_0.25_dominance_0.50 | 0.7273 | 1.0000 | 0.5000 | 0 |
| B_support_0.25_dominance_0.80 | 0.7273 | 1.0000 | 0.5000 | 0 |
| B_support_0.50_dominance_0.50 | 0.7273 | 1.0000 | 0.5000 | 0 |
| B_support_0.50_dominance_0.80 | 0.7273 | 1.0000 | 0.5000 | 0 |

## Noise false positives

- product_v2_binary_guard: rms_3e-04=0, rms_5e-04=21, rms_1e-03=50
- B_harmonic_support_default: rms_3e-04=0, rms_5e-04=21, rms_1e-03=50
- B2_harmonic_support_lowest_probe: rms_3e-04=0, rms_5e-04=21, rms_1e-03=50
- C_harmonic_sum: rms_3e-04=0, rms_5e-04=21, rms_1e-03=50

## Synthetic counterexamples (assist f0 output; 0.0 = declined)

| rule | lower_f0_1000_with_2nd_harmonic | lower_f0_900_with_3rd_harmonic | true_f0_3729_with_isolated_subharmonic | pure_high_tone_3000 |
| --- | ---: | ---: | ---: | ---: |
| product_v2_binary_guard | 0.0 | 0.0 | 0.0 | 3000.0 |
| B_harmonic_support_default | 0.0 | 0.0 | 3728.9 | 3000.0 |
| B2_harmonic_support_lowest_probe | 0.0 | 0.0 | 3728.9 | 3000.0 |
| C_harmonic_sum | 0.0 | 2700.1 | 3728.9 | 3000.0 |
