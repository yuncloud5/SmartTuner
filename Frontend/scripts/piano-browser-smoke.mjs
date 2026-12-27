// 使用独立的无头 Chrome 和虚拟麦克风验证生产构建，无需启动 Python。
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

if (typeof WebSocket === 'undefined') throw new Error('浏览器验证需要 Node.js 22 或更新版本')
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
const chromePath = [
  process.env.CHROME_PATH,
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
].find(path => path && existsSync(path))
if (!chromePath) throw new Error('请通过 CHROME_PATH 指定 Chrome 可执行文件')

const port = await new Promise((resolve, reject) => {
  const server = createServer()
  server.once('error', reject)
  server.listen(0, '127.0.0.1', () => {
    const address = server.address()
    server.close(() => resolve(address.port))
  })
})
const profile = await mkdtemp(join(tmpdir(), 'smarttuner-piano-smoke-'))
const vite = fileURLToPath(new URL('../node_modules/vite/bin/vite.js', import.meta.url))
const cwd = fileURLToPath(new URL('..', import.meta.url))
let server
let chrome
let socket
let chromeExit
const requests = new Map()
let requestId = 0
const backendRequests = []

async function waitFor(check, label, timeout = 20000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    try {
      const value = await check()
      if (value) return value
    } catch { /* 服务启动期间重试 */ }
    await delay(150)
  }
  throw new Error('等待超时 ' + label)
}

function command(method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = ++requestId
    const timer = setTimeout(() => {
      requests.delete(id)
      reject(new Error('浏览器命令超时 ' + method))
    }, 5000)
    requests.set(id, { resolve, reject, timer })
    socket.send(JSON.stringify({ id, method, params }))
  })
}

try {
  server = spawn(process.execPath, [vite, 'preview', '--host', '127.0.0.1', '--port', String(port), '--strictPort'], {
    cwd, stdio: 'ignore', windowsHide: true,
  })
  await waitFor(async () => (await fetch('http://127.0.0.1:' + port + '/piano')).ok, '前端预览服务')
  chrome = spawn(chromePath, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
    '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank',
  ], { stdio: 'ignore', windowsHide: true })
  chromeExit = new Promise(resolve => chrome.once('exit', resolve))
  const debugPort = await waitFor(async () => (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0], 'Chrome 调试端口')
  const targets = await waitFor(async () => {
    const list = await (await fetch('http://127.0.0.1:' + debugPort + '/json/list')).json()
    return list.find(target => target.type === 'page' && target.webSocketDebuggerUrl)
  }, 'Chrome 页面')
  socket = new WebSocket(targets.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true })
    socket.addEventListener('error', reject, { once: true })
  })
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data)
    if (message.id) {
      const pending = requests.get(message.id)
      if (!pending) return
      clearTimeout(pending.timer)
      requests.delete(message.id)
      if (message.error) pending.reject(new Error(message.error.message))
      else pending.resolve(message.result)
    } else if (message.method === 'Network.webSocketCreated') {
      backendRequests.push(message.params.url)
    } else if (message.method === 'Network.requestWillBeSent' && /\/api\/(piano|tuning|chord)|\/ws\/(piano|tuner|chord)/.test(message.params.request.url)) {
      backendRequests.push(message.params.request.url)
    }
  })
  await command('Network.enable')
  await command('Page.enable')
  await command('Page.navigate', { url: 'http://127.0.0.1:' + port + '/piano' })
  const evaluate = async expression => {
    const result = await command('Runtime.evaluate', { expression, returnByValue: true, userGesture: true })
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text)
    return result.result.value
  }
  await waitFor(() => evaluate("!!document.querySelector('button') && document.body.innerText.includes('开始识别')"), '钢琴页面')
  await evaluate("[...document.querySelectorAll('button')].find(b => b.textContent.includes('开始识别')).click()")
  const note = await waitFor(async () => {
    const text = await evaluate("document.querySelector('.reading strong')?.textContent?.trim()")
    return /^[A-G]#?[0-8]$/.test(text ?? '') && text
  }, '虚拟麦克风稳定音名', 30000)
  await evaluate("[...document.querySelectorAll('button')].find(b => b.textContent.includes('停止识别')).click()")
  await waitFor(() => evaluate("document.body.innerText.includes('开始识别')"), '停止识别')
  await command('Page.navigate', { url: 'http://127.0.0.1:' + port + '/practice/piano' })
  await waitFor(() => evaluate("document.body.innerText.includes('开始练习') && document.body.innerText.includes('当前目标')"), '钢琴练习直接显示')
  await evaluate("[...document.querySelectorAll('button')].find(b => b.textContent.includes('开始练习')).click()")
  const practiceNote = await waitFor(async () => {
    const text = await evaluate("document.querySelector('section[aria-live] strong')?.textContent?.trim()")
    return /^[A-G]#?[0-8]$/.test(text ?? '') && text
  }, '练习页虚拟麦克风稳定音名', 30000)
  await evaluate("[...document.querySelectorAll('button')].find(b => b.textContent.includes('结束练习')).click()")
  await waitFor(() => evaluate("document.body.innerText.includes('本轮结果') && document.body.innerText.includes('开始练习')"), '结束练习与结果汇总')
  if (backendRequests.length) throw new Error('检测到意外网络连接 ' + backendRequests.join(', '))
  console.log('PASS 钢琴单音页 ' + note + '，练习页 ' + practiceNote + '，停止及结果显示成功，未连接识别后端')
} finally {
  if (socket?.readyState === WebSocket.OPEN) {
    try { await command('Browser.close') } catch { /* 浏览器可能已退出 */ }
    socket.close()
  }
  if (chrome && chrome.exitCode === null) {
    await Promise.race([chromeExit, delay(2000)])
    if (chrome.exitCode === null) chrome.kill()
  }
  server?.kill()
  try { await rm(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 }) }
  catch { console.warn('临时浏览器配置未能清理 ' + profile) }
}
