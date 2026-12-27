// 用独立 Chrome 虚拟摄像头检查预览和资源释放。
import { spawn } from 'node:child_process'
import { existsSync } from 'node:fs'
import { mkdtemp, readFile, rm } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'

if (typeof WebSocket === 'undefined') throw new Error('需要 Node.js 22 或更新版本')
const chromePath = [
  process.env.CHROME_PATH,
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Google/Chrome/Application/chrome.exe',
].find(path => path && existsSync(path))
if (!chromePath) throw new Error('请通过 CHROME_PATH 指定 Chrome 可执行文件')
const delay = ms => new Promise(resolve => setTimeout(resolve, ms))
async function waitFor(check, label) {
  const deadline = Date.now() + 20000
  while (Date.now() < deadline) {
    try {
      const value = await check()
      if (value) return value
    } catch { /* 页面或服务可能仍在启动 */ }
    await delay(150)
  }
  throw new Error('等待超时 ' + label)
}
const port = await new Promise((resolve, reject) => {
  const server = createServer()
  server.once('error', reject)
  server.listen(0, '127.0.0.1', () => {
    const address = server.address()
    server.close(() => resolve(address.port))
  })
})
const profile = await mkdtemp(join(tmpdir(), 'smarttuner-camera-smoke-'))
const vite = fileURLToPath(new URL('../node_modules/vite/bin/vite.js', import.meta.url))
const cwd = fileURLToPath(new URL('..', import.meta.url))
let server, chrome, chromeExit, socket
let id = 0
const requests = new Map()
function command(method, params = {}) {
  return new Promise((resolve, reject) => {
    const requestId = ++id
    const timer = setTimeout(() => {
      requests.delete(requestId)
      reject(new Error('浏览器命令超时 ' + method))
    }, 5000)
    requests.set(requestId, { resolve, reject, timer })
    socket.send(JSON.stringify({ id: requestId, method, params }))
  })
}
try {
  server = spawn(process.execPath, [vite, 'preview', '--host', '127.0.0.1', '--port', String(port), '--strictPort'], {
    cwd, stdio: 'ignore', windowsHide: true,
  })
  const base = 'http://127.0.0.1:' + port
  await waitFor(async () => (await fetch(base + '/practice/piano')).ok, '前端预览服务')
  chrome = spawn(chromePath, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream',
    '--remote-debugging-port=0', '--user-data-dir=' + profile, 'about:blank',
  ], { stdio: 'ignore', windowsHide: true })
  chromeExit = new Promise(resolve => chrome.once('exit', resolve))
  const debugPort = await waitFor(async () => (await readFile(join(profile, 'DevToolsActivePort'), 'utf8')).split('\n')[0], 'Chrome 调试端口')
  const target = await waitFor(async () => {
    const list = await (await fetch('http://127.0.0.1:' + debugPort + '/json/list')).json()
    return list.find(item => item.type === 'page' && item.webSocketDebuggerUrl)
  }, 'Chrome 页面')
  socket = new WebSocket(target.webSocketDebuggerUrl)
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, { once: true })
    socket.addEventListener('error', reject, { once: true })
  })
  socket.addEventListener('message', event => {
    const message = JSON.parse(event.data)
    const request = requests.get(message.id)
    if (!request) return
    clearTimeout(request.timer)
    requests.delete(message.id)
    if (message.error) request.reject(new Error(message.error.message))
    else request.resolve(message.result)
  })
  const evaluate = async expression => {
    const result = await command('Runtime.evaluate', { expression, returnByValue: true, userGesture: true })
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text)
    return result.result.value
  }
  await command('Page.enable')
  await command('Page.addScriptToEvaluateOnNewDocument', { source: `
    window.cameraStreams = [];
    window.cameraConstraints = [];
    const getMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
    navigator.mediaDevices.getUserMedia = async constraints => {
      window.cameraConstraints.push(constraints);
      const stream = await getMedia(constraints);
      window.cameraStreams.push(stream);
      return stream;
    };
  ` })
  await command('Page.navigate', { url: base + '/practice/piano' })
  const click = label => evaluate(`[...document.querySelectorAll('button')].find(b => b.textContent.includes('${label}')).click()`)
  await waitFor(() => evaluate("document.body.innerText.includes('开启摄像头')"), '摄像头按钮')
  await click('开启摄像头')
  await waitFor(() => evaluate("document.querySelector('video')?.videoWidth > 0"), '虚拟摄像头画面')
  const constraints = await evaluate('window.cameraConstraints[0]')
  if (!constraints?.video || constraints.audio !== false) throw new Error('摄像头请求包含意外约束')
  await click('关闭摄像头')
  await waitFor(() => evaluate("window.cameraStreams[0].getTracks().every(t => t.readyState === 'ended')"), '关闭后释放')
  await click('开启摄像头')
  await waitFor(() => evaluate("window.cameraStreams.length === 2 && document.querySelector('video')?.videoWidth > 0"), '重新开启')
  await evaluate("[...document.querySelectorAll('a')].find(a => a.textContent.includes('钢琴单音')).click()")
  await waitFor(() => evaluate("location.pathname === '/piano' && window.cameraStreams[1].getTracks().every(t => t.readyState === 'ended')"), '离开页面后释放')
  console.log('PASS Chrome 虚拟摄像头预览、关闭、重新开启和路由退出释放')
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
