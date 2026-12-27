// 使用合成单音和和弦作为虚拟麦克风输入，验证无后端的生产页面。
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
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
  // 先提供 E2 单音，再提供持续 C 大三和弦，均为算法测试用合成信号。
  const rate = 48000
  const samples = rate * 30
  const wav = Buffer.alloc(44 + samples * 2)
  wav.write('RIFF', 0); wav.writeUInt32LE(wav.length - 8, 4); wav.write('WAVEfmt ', 8)
  wav.writeUInt32LE(16, 16); wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22)
  wav.writeUInt32LE(rate, 24); wav.writeUInt32LE(rate * 2, 28)
  wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34)
  wav.write('data', 36); wav.writeUInt32LE(samples * 2, 40)
  const chord = [48, 52, 55].map(midi => 440 * 2 ** ((midi - 69) / 12))
  for (let i = 0; i < samples; i++) {
    const t = i / rate
    const signal = t < 5 ? Math.sin(2 * Math.PI * 82.4069 * t)
      : chord.reduce((sum, frequency) => sum + Math.sin(2 * Math.PI * frequency * t) / 3, 0)
    wav.writeInt16LE(Math.round(signal * 8000), 44 + i * 2)
  }
  const audioFile = join(profile, 'synthetic-input.wav')
  await writeFile(audioFile, wav)
  server = spawn(process.execPath, [vite, 'preview', '--host', '127.0.0.1', '--port', String(port), '--strictPort'], {
    cwd, stdio: 'ignore', windowsHide: true,
  })
  await waitFor(async () => (await fetch('http://127.0.0.1:' + port + '/piano')).ok, '前端预览服务')
  chrome = spawn(chromePath, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
    '--use-file-for-fake-audio-capture=' + audioFile,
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
  const evaluate = async expression => {
    const result = await command('Runtime.evaluate', { expression, returnByValue: true, userGesture: true })
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text)
    return result.result.value
  }
  const navigate = async path => command('Page.navigate', { url: 'http://127.0.0.1:' + port + path })
  const clickButton = async label => evaluate("[...document.querySelectorAll('button')].find(b => b.textContent.includes(" + JSON.stringify(label) + ")).click()")
  await navigate('/')
  await waitFor(() => evaluate("document.body.innerText.includes('开始调音')"), '吉他调音页面')
  await clickButton('开始调音')
  await waitFor(() => evaluate("document.querySelector('.current-note .note-value')?.textContent?.trim() === 'E2'"), 'E2 本地稳定调音')
  await clickButton('停止调音')
  await waitFor(() => evaluate("document.body.innerText.includes('开始调音')"), '停止调音')
  await navigate('/chord')
  await waitFor(() => evaluate("document.body.innerText.includes('开始识别')"), '和弦页面')
  await clickButton('开始识别')
  await waitFor(() => evaluate("document.querySelector('.chord-reading strong')?.textContent?.includes('C 大三和弦')"), 'C 大三和弦本地识别', 35000)
  await clickButton('停止识别')
  await waitFor(() => evaluate("document.body.innerText.includes('开始识别')"), '停止和弦识别')
  await navigate('/practice/guitar')
  await waitFor(() => evaluate("document.body.innerText.includes('开始练习')"), '吉他练习页面')
  await clickButton('开始练习')
  await waitFor(() => evaluate("document.querySelector('.practice-status [data-target-label]')?.getAttribute('data-target-label') === 'G_major'"), '练习匹配 C 后推进至 G', 35000)
  await clickButton('停止练习')
  await waitFor(() => evaluate("document.body.innerText.includes('开始练习')"), '停止练习')
  if (backendRequests.length) throw new Error('检测到意外网络连接 ' + backendRequests.join(', '))
  console.log('PASS 吉他调音、和弦识别、练习推进与停止，未连接识别后端')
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
