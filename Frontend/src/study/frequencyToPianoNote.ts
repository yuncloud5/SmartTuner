const frequency = 438

const midi = Math.round(
    69 + 12 * Math.log2(frequency / 440)
)

const target = 440 * 2 ** ((midi - 69) / 12)

const cents = 1200 * Math.log2(frequency / target)

console.log({
  frequency,
  midi,
  target,
  cents,
})