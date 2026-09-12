import { afterEach, describe, expect, it } from 'vitest'
import { mkdtemp, mkdir, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

import {
  DEFAULT_BUDGETS,
  inspectBundleDirectory
} from './check-bundle-size.mjs'

const temporaryDirectories = []

async function createAssetsDirectory() {
  const root = await mkdtemp(join(tmpdir(), 'smarttuner-bundle-budget-'))
  temporaryDirectories.push(root)
  const assets = join(root, 'assets')
  await mkdir(assets)
  return assets
}

function deterministicNoise(size) {
  const bytes = Buffer.allocUnsafe(size)
  let state = 0x6d2b79f5
  for (let index = 0; index < size; index += 1) {
    state ^= state << 13
    state ^= state >>> 17
    state ^= state << 5
    bytes[index] = state & 0xff
  }
  return bytes
}

afterEach(async () => {
  await Promise.all(
    temporaryDirectories.splice(0).map((directory) =>
      rm(directory, { recursive: true, force: true })
    )
  )
})

describe('bundle size gate', () => {
  it('reports raw and gzip sizes for JavaScript and CSS assets', async () => {
    const assets = await createAssetsDirectory()
    await writeFile(join(assets, 'index.js'), 'console.log("SmartTuner")')
    await writeFile(join(assets, 'index.css'), 'body{margin:0}')

    const result = await inspectBundleDirectory(assets)

    expect(result.violations).toEqual([])
    expect(result.assets.map((asset) => asset.kind).sort()).toEqual([
      'css',
      'javascript'
    ])
    expect(result.assets.every((asset) => asset.gzipBytes > 0)).toBe(true)
  })

  it('uses Vite decimal kB for the exact 500,000 byte raw boundary', async () => {
    const assets = await createAssetsDirectory()
    const path = join(assets, 'boundary.js')
    await writeFile(path, Buffer.alloc(DEFAULT_BUDGETS.javascript.rawBytes, 97))

    expect((await inspectBundleDirectory(assets)).violations).toEqual([])

    await writeFile(path, Buffer.alloc(DEFAULT_BUDGETS.javascript.rawBytes + 1, 97))
    const result = await inspectBundleDirectory(assets)

    expect(result.violations).toHaveLength(1)
    expect(result.violations[0]).toContain('boundary.js: raw')
  })

  it('recursively rejects an oversized nested chunk', async () => {
    const assets = await createAssetsDirectory()
    const chunks = join(assets, 'chunks')
    await mkdir(chunks)
    await writeFile(join(assets, 'index.js'), 'import("./chunks/large.js")')
    await writeFile(join(chunks, 'large.js'), Buffer.alloc(500_001, 97))

    const result = await inspectBundleDirectory(assets)

    expect(result.violations).toHaveLength(1)
    expect(result.violations[0]).toContain('chunks/large.js: raw')
  })

  it('rejects deterministic incompressible output over the gzip budget', async () => {
    const assets = await createAssetsDirectory()
    await writeFile(join(assets, 'compressed.js'), deterministicNoise(200_000))

    const result = await inspectBundleDirectory(assets)

    expect(result.violations).toHaveLength(1)
    expect(result.violations[0]).toContain('compressed.js: gzip')
  })

  it('rejects an output directory without a JavaScript bundle', async () => {
    const assets = await createAssetsDirectory()
    await writeFile(join(assets, 'index.css'), 'body{margin:0}')

    await expect(inspectBundleDirectory(assets)).rejects.toThrow(
      'No JavaScript bundle found'
    )
  })
})
