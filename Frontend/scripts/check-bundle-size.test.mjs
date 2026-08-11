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

  it('fails a JavaScript chunk that exceeds the raw budget', async () => {
    const assets = await createAssetsDirectory()
    await writeFile(
      join(assets, 'oversized.js'),
      Buffer.alloc(DEFAULT_BUDGETS.javascript.rawBytes + 1, 97)
    )

    const result = await inspectBundleDirectory(assets)

    expect(result.violations).toHaveLength(1)
    expect(result.violations[0]).toContain('oversized.js: raw')
  })

  it('rejects an output directory without a JavaScript bundle', async () => {
    const assets = await createAssetsDirectory()
    await writeFile(join(assets, 'index.css'), 'body{margin:0}')

    await expect(inspectBundleDirectory(assets)).rejects.toThrow(
      'No JavaScript bundle found'
    )
  })
})
