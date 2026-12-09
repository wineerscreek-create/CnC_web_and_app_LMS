import { describe, it, expect, beforeEach, afterEach } from 'vitest';
import { getWsUrl, LEGACY_WS_BASE } from './ws-url';

describe('getWsUrl', () => {
  const originalEnv = { ...process.env };
  const originalWindow = global.window;

  beforeEach(() => {
    process.env = { ...originalEnv };
    delete process.env.NEXT_PUBLIC_WS_URL;
    delete process.env.NEXT_PUBLIC_API_URL;
  });

  afterEach(() => {
    process.env = originalEnv;
    global.window = originalWindow;
  });

  it('uses NEXT_PUBLIC_WS_URL for live classes', () => {
    process.env.NEXT_PUBLIC_WS_URL = 'wss://api.example.com/';
    expect(getWsUrl('/live-classes/ws/abc')).toBe('wss://api.example.com/api/v1/live-classes/ws/abc');
  });

  it('accepts a path without a leading slash', () => {
    process.env.NEXT_PUBLIC_WS_URL = 'wss://api.example.com';
    expect(getWsUrl('messaging/ws')).toBe('wss://api.example.com/api/v1/messaging/ws');
  });

  it('falls back to the legacy backend on a deployed domain with no setting', () => {
    global.window = { location: { hostname: 'app.example.com', protocol: 'https:' } } as any;
    expect(getWsUrl('/live-classes/ws/abc')).toBe(`${LEGACY_WS_BASE}/api/v1/live-classes/ws/abc`);
  });
});
