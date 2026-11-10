# T2 prototype A/B (development diagnostic only)

Manifest: `D:\SmartTuner\experiments\datasets\iowa-piano-2001\manifest.csv` (33 files, SHA in report.json).
No holdout audio is read and no rule is selected from holdout numbers.
Verdict: **falsified**; acceptance candidates: none.

## Product baseline

| rule | accuracy | coverage | boundary subset acc | +/-1 errors | changed | new fixture failures |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| product_round | 0.7273 | 1.0000 | 0.4167 | 3 | 0 | - |

## Every rule with an accuracy gain

| rule | accuracy | coverage | boundary subset acc | +/-1 errors | changed | new fixture failures |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| global_bias_-25c | 0.7576 | 0.9697 | 0.5000 | 1 | 4 | detuned_A4_+30c |
| global_bias_-20c | 0.7576 | 0.9697 | 0.5000 | 1 | 4 | detuned_A4_+30c |
| boundary_band_20c_bias_-30c | 0.7576 | 0.9697 | 0.5000 | 1 | 4 | detuned_A4_+30c |
| boundary_band_20c_bias_-20c | 0.7576 | 0.9697 | 0.5000 | 1 | 4 | detuned_A4_+30c |
| boundary_band_30c_bias_-20c | 0.7576 | 0.9697 | 0.5000 | 1 | 4 | detuned_A4_+30c |

## Rules that change predictions without a new fixture failure

| rule | accuracy | coverage | boundary subset acc | +/-1 errors | changed | new fixture failures |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| global_bias_-15c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |
| global_bias_-12c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |
| global_bias_-10c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |
| boundary_band_10c_bias_-30c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |
| boundary_band_10c_bias_-20c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |
| boundary_band_10c_bias_-12c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |
| boundary_band_20c_bias_-12c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |
| boundary_band_30c_bias_-12c | 0.7273 | 0.9697 | 0.4167 | 2 | 3 | - |

## Holdout-v2 low/middle failure distances (published CSV only)

| sample | expected | predicted | reconstructed f0 (Hz) | cents to expected | within +/-65c |
| --- | --- | --- | ---: | ---: | --- |
| iowa-holdout-Piano.ff.B0 | B0 | C1 | 32.9 | 110.26 | False |
| iowa-holdout-Piano.pp.C1 | C1 | B0 | 31.1 | -86.85 | False |
| iowa-holdout-Piano.pp.C3 | C3 | C2 | 64.4 | -1226.81 | False |
| iowa-holdout-Piano.pp.E4 | E4 |  | None | None | None |
| iowa-holdout-Piano.pp.Bb5 | A#5 | A#4 | 469.801 | -1186.55 | False |

Low/middle failures within +/-65 cents of the expected key: 0 / 5.

## Correct development samples: cents to nearest predicted key

mean 12.02, median 9.55, min 3.56, max 43.09 (n=24).

## Product synthetic fixture failures

[{'fixture': 'detuned_A4_+49c', 'expected_midi': 69, 'predicted_midi': 70}]
