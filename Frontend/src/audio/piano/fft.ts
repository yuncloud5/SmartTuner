/** 原地离散傅里叶变换。数组长度必须为 2 的幂。 */
export function fft(real: Float64Array, imaginary: Float64Array, inverse = false): void {
  const size = real.length
  if (size < 2 || (size & (size - 1)) !== 0 || imaginary.length !== size) {
    throw new Error('FFT 数组长度必须相等且为 2 的幂')
  }

  // 位反转重排，让后面的蝶形运算可以逐层合并。
  for (let i = 1, j = 0; i < size; i++) {
    let bit = size >> 1
    while (j & bit) {
      j ^= bit
      bit >>= 1
    }
    j ^= bit
    if (i < j) {
      ;[real[i], real[j]] = [real[j], real[i]]
      ;[imaginary[i], imaginary[j]] = [imaginary[j], imaginary[i]]
    }
  }

  for (let length = 2; length <= size; length *= 2) {
    const angle = (inverse ? 2 : -2) * Math.PI / length
    const stepReal = Math.cos(angle)
    const stepImaginary = Math.sin(angle)
    for (let start = 0; start < size; start += length) {
      let wr = 1
      let wi = 0
      for (let offset = 0; offset < length / 2; offset++) {
        const even = start + offset
        const odd = even + length / 2
        const tr = wr * real[odd] - wi * imaginary[odd]
        const ti = wr * imaginary[odd] + wi * real[odd]
        real[odd] = real[even] - tr
        imaginary[odd] = imaginary[even] - ti
        real[even] += tr
        imaginary[even] += ti
        const nextReal = wr * stepReal - wi * stepImaginary
        wi = wr * stepImaginary + wi * stepReal
        wr = nextReal
      }
    }
  }
  if (inverse) {
    for (let i = 0; i < size; i++) {
      real[i] /= size
      imaginary[i] /= size
    }
  }
}

export function nextPowerOfTwo(value: number): number {
  return 2 ** Math.ceil(Math.log2(value))
}
