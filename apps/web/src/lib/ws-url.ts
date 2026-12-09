/**
 * One place that decides where the browser opens WebSocket connections.
 *
 * Next.js rewrites only proxy normal HTTP requests, so WebSockets must go
 * straight to the FastAPI backend. Resolution order:
 * 1. NEXT_PUBLIC_WS_URL, e.g. wss://api.example.com (set this in every
 *    deployed frontend; it is baked in at build time).
 * 2. NEXT_PUBLIC_API_URL, converted from http(s) to ws(s).
 * 3. Local development (localhost / LAN): same host, port 8000.
 * 4. LEGACY_WS_BASE, the Render backend the app used before this setting
 *    existed. Kept only so deployments without NEXT_PUBLIC_WS_URL keep
 *    working; remove it once every frontend sets NEXT_PUBLIC_WS_URL.
 *
 * `path` is the part after /api/v1, e.g. `/messaging/ws`.
 */

export const LEGACY_WS_BASE = 'wss://cnc-backend-qzmb.onrender.com';

export function getWsUrl(path: string): string {
  const suffix = path.startsWith('/') ? path : `/${path}`;

  if (process.env.NEXT_PUBLIC_WS_URL) {
    const base = process.env.NEXT_PUBLIC_WS_URL.replace(/\/+$/, '');
    return `${base}/api/v1${suffix}`;
  }

  if (process.env.NEXT_PUBLIC_API_URL) {
    try {
      const url = new URL(process.env.NEXT_PUBLIC_API_URL);
      const wsProtocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      const cleanPath = url.pathname.replace(/\/+$/, '');
      const apiPrefix = cleanPath.endsWith('/api/v1') ? cleanPath : `${cleanPath}/api/v1`;
      return `${wsProtocol}//${url.host}${apiPrefix}${suffix}`;
    } catch {
      // ignore parse error and fall through
    }
  }

  if (typeof window !== 'undefined') {
    const hostname = window.location.hostname;
    const isLocal =
      hostname === 'localhost' ||
      hostname === '127.0.0.1' ||
      hostname.startsWith('192.168.') ||
      hostname.startsWith('10.') ||
      hostname.endsWith('.local');

    if (isLocal) {
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      return `${protocol}//${hostname}:8000/api/v1${suffix}`;
    }
  }

  return `${LEGACY_WS_BASE}/api/v1${suffix}`;
}
