const DEFAULT_BACKEND_WS_ORIGIN = 'ws://localhost:8000'

/**
 * Build a product WebSocket URL from one explicit backend origin.
 *
 * Keeping the origin configurable lets the browser use the same frontend when
 * port 8000 is unavailable, while the default preserves the documented local
 * development behavior.  Only ws/wss origins are accepted so a mistyped HTTP
 * value fails visibly instead of producing a connection that can never open.
 */
export function buildBackendWebSocketUrl(
  pathAndQuery: string,
  configuredOrigin: string | undefined = import.meta.env.VITE_BACKEND_WS_ORIGIN,
): string {
  if (!pathAndQuery.startsWith('/')) {
    throw new Error('WebSocket path must start with /')
  }

  const rawOrigin = configuredOrigin === undefined
    ? DEFAULT_BACKEND_WS_ORIGIN
    : configuredOrigin.trim()
  if (rawOrigin === '') {
    throw new Error('VITE_BACKEND_WS_ORIGIN must not be blank when it is configured')
  }
  let origin: URL
  try {
    origin = new URL(rawOrigin)
  } catch {
    throw new Error('VITE_BACKEND_WS_ORIGIN must be an absolute ws:// or wss:// origin')
  }

  const isWebSocketProtocol = origin.protocol === 'ws:' || origin.protocol === 'wss:'
  const hasOriginOnly = (
    origin.pathname === '/'
    && origin.search === ''
    && origin.hash === ''
    && origin.username === ''
    && origin.password === ''
  )
  if (!isWebSocketProtocol || !hasOriginOnly) {
    throw new Error('VITE_BACKEND_WS_ORIGIN must be an origin such as ws://localhost:8000')
  }

  return new URL(pathAndQuery, origin).toString()
}
