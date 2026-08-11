import { readdir, readFile, stat } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { gzipSync } from 'node:zlib'

export const DEFAULT_BUDGETS = Object.freeze({
  javascript: Object.freeze({ rawBytes: 500 * 1024, gzipBytes: 180 * 1024 }),
  css: Object.freeze({ rawBytes: 150 * 1024, gzipBytes: 40 * 1024 })
})

function formatKiB(bytes) {
  return `${(bytes / 1024).toFixed(2)} KiB`
}

function assetKind(filename) {
  if (filename.endsWith('.js')) return 'javascript'
  if (filename.endsWith('.css')) return 'css'
  return null
}

export async function inspectBundleDirectory(
  assetsDirectory,
  budgets = DEFAULT_BUDGETS
) {
  const entries = await readdir(assetsDirectory, { withFileTypes: true })
  const assets = []

  for (const entry of entries) {
    if (!entry.isFile()) continue
    const kind = assetKind(entry.name)
    if (!kind) continue

    const path = resolve(assetsDirectory, entry.name)
    const [metadata, bytes] = await Promise.all([stat(path), readFile(path)])
    const gzipBytes = gzipSync(bytes, { level: 9 }).byteLength
    const budget = budgets[kind]
    const violations = []
    if (metadata.size > budget.rawBytes) {
      violations.push(`raw ${formatKiB(metadata.size)} > ${formatKiB(budget.rawBytes)}`)
    }
    if (gzipBytes > budget.gzipBytes) {
      violations.push(`gzip ${formatKiB(gzipBytes)} > ${formatKiB(budget.gzipBytes)}`)
    }
    assets.push({
      filename: entry.name,
      kind,
      rawBytes: metadata.size,
      gzipBytes,
      violations
    })
  }

  assets.sort((left, right) => right.rawBytes - left.rawBytes)
  if (!assets.some((asset) => asset.kind === 'javascript')) {
    throw new Error(`No JavaScript bundle found in ${assetsDirectory}`)
  }
  return {
    assets,
    violations: assets.flatMap((asset) =>
      asset.violations.map((message) => `${asset.filename}: ${message}`)
    )
  }
}

export async function runBundleCheck(assetsDirectory = resolve('dist', 'assets')) {
  const result = await inspectBundleDirectory(assetsDirectory)
  console.log('Asset'.padEnd(42), 'Raw'.padStart(12), 'Gzip'.padStart(12), 'Budget')
  for (const asset of result.assets) {
    console.log(
      asset.filename.padEnd(42),
      formatKiB(asset.rawBytes).padStart(12),
      formatKiB(asset.gzipBytes).padStart(12),
      asset.violations.length === 0 ? 'PASS' : 'FAIL'
    )
  }
  if (result.violations.length > 0) {
    throw new Error(`Bundle budget exceeded:\n${result.violations.join('\n')}`)
  }
  console.log(`[PASS] ${result.assets.length} JavaScript/CSS assets satisfy bundle budgets.`)
  return result
}

const isDirectRun = process.argv[1]
  && pathToFileURL(resolve(process.argv[1])).href === import.meta.url

if (isDirectRun) {
  runBundleCheck().catch((error) => {
    console.error(`[FAIL] ${error instanceof Error ? error.message : String(error)}`)
    process.exitCode = 1
  })
}
