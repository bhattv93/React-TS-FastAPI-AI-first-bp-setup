import { describe, expect, it, vi } from 'vitest';

import { ConfigError, getConfig, loadConfig, setConfig } from './config';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status });
}

describe('loadConfig', () => {
  it('loads and stores a valid config', async () => {
    const fetcher = vi.fn().mockResolvedValue(jsonResponse({ apiBaseUrl: '', env: 'dev' }));
    const config = await loadConfig(fetcher);
    expect(config).toEqual({ apiBaseUrl: '', env: 'dev' });
    expect(getConfig()).toEqual(config);
    expect(fetcher).toHaveBeenCalledWith('/config.json', { cache: 'no-store' });
  });

  it('fails with a ConfigError when the file is missing', async () => {
    const fetcher = vi.fn().mockResolvedValue(jsonResponse({}, 404));
    await expect(loadConfig(fetcher)).rejects.toThrow(/HTTP 404/);
  });

  it('rejects a config with missing keys', async () => {
    const fetcher = vi.fn().mockResolvedValue(jsonResponse({ env: 'dev' }));
    await expect(loadConfig(fetcher)).rejects.toBeInstanceOf(ConfigError);
  });

  it.each(['https://api.example.com', 'http://localhost:8000', ''])(
    'accepts apiBaseUrl %j',
    async (apiBaseUrl) => {
      const fetcher = vi.fn().mockResolvedValue(jsonResponse({ apiBaseUrl, env: 'dev' }));
      await expect(loadConfig(fetcher)).resolves.toEqual({ apiBaseUrl, env: 'dev' });
    },
  );

  it.each([
    'javascript:alert(1)',
    'ftp://files.example.com',
    'api.example.com',
    '//evil.example',
    ' https://api.example.com',
    'https://api.example.com ',
    'https://user:secret@api.example.com',
    'https:api.example.com',
    'http://',
    'http://[unclosed',
    42,
    null,
  ])('rejects apiBaseUrl %j because it is not empty or an http(s) URL', async (apiBaseUrl) => {
    const fetcher = vi.fn().mockResolvedValue(jsonResponse({ apiBaseUrl, env: 'dev' }));
    await expect(loadConfig(fetcher)).rejects.toBeInstanceOf(ConfigError);
  });

  it('rejects non-object JSON', async () => {
    const fetcher = vi.fn().mockResolvedValue(jsonResponse('nope'));
    await expect(loadConfig(fetcher)).rejects.toBeInstanceOf(ConfigError);
  });
});

describe('getConfig', () => {
  it('fails loudly when the configuration has not been loaded', async () => {
    // `current` is module state, so load a fresh copy that no other test has touched.
    vi.resetModules();
    const fresh = await import('./config');
    expect(() => fresh.getConfig()).toThrow(/has not been loaded/);
    expect(() => fresh.getConfig()).toThrow(fresh.ConfigError);
  });

  it('returns what setConfig stored', () => {
    setConfig({ apiBaseUrl: 'https://api.example.com', env: 'prod' });
    expect(getConfig().apiBaseUrl).toBe('https://api.example.com');
  });
});
