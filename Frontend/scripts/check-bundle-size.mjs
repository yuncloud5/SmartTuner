import { readdir, readFile, stat } from 'node:fs/promises'
import { relative, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { gzipSync } from 'node:zlib'

export const DEFAULT_BUDGETS = Object.freeze({
  // Vite displays decimal kB, so 500,000 is the exact no-warning boundary.
  javascript: Object.freeze({ rawBytes: 500_000, gzipBytes: 180 * 1024 }),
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

async function collectAssetFiles(root, directory = root) {
  const entries = await readdir(directory, { withFileTypes: true })
  const files = []
  for (const entry of entries) {
    const path = resolve(directory, entry.name)
    if (entry.isDirectory()) {
      files.push(...await collectAssetFiles(root, path))
      continue
    }
    // Symlinks are deliberately ignored so a generated output cannot make the
    // gate read outside dist/assets. Vite emits regular files/directories.
    if (entry.isFile()) {
      files.push({
        path,
        filename: relative(root, path).replaceAll('\\', '/')
      })
    }
  }
  return files
}

export async function inspectBundleDirectory(
  assetsDirectory,
  budgets = DEFAULT_BUDGETS
) {
  const files = await collectAssetFiles(assetsDirectory)
  const assets = []

  for (const file of files) {
    const kind = assetKind(file.filename)
    if (!kind) continue

    const [metadata, bytes] = await Promise.all([
      stat(file.path),
      readFile(file.path)
    ])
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
      filename: file.filename,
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
