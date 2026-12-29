import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const BASE_SECURITY_HEADERS = {
  'X-Content-Type-Options': 'nosniff',
  'X-Frame-Options': 'DENY',
  'Referrer-Policy': 'strict-origin-when-cross-origin',
  'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
};

// Vite dev server injects inline scripts for React Refresh HMR, while preview/production
// can enforce strict script-src 'self' with no 'unsafe-inline'.
const DEV_CSP = [
  "default-src 'self'",
  "script-src 'self' 'unsafe-inline'",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' https://fonts.gstatic.com data:",
  "img-src 'self' data: blob:",
  "connect-src 'self' http://localhost:8000 http://127.0.0.1:8000 ws://localhost:5173 ws://127.0.0.1:5173",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ');

const PROD_CSP = [
  "default-src 'self'",
  "script-src 'self'",
  "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
  "font-src 'self' https://fonts.gstatic.com data:",
  "img-src 'self' data: blob:",
  "connect-src 'self' http://localhost:8000 http://127.0.0.1:8000",
  "object-src 'none'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
].join('; ');

const apiProxyTarget = process.env.VITE_API_PROXY_TARGET || 'http://localhost:8000';
const LOCAL_ALLOWED_ORIGIN = 'http://localhost:5173';

function normalizeSameOriginHeader(proxyReq, req, headerName) {
  const raw = req.headers[headerName];
  const reqHost = req.headers.host;
  if (!raw || !reqHost) return;
  try {
    const parsed = new URL(raw);
    if (parsed.host.toLowerCase() === reqHost.toLowerCase()) {
      proxyReq.setHeader(headerName, LOCAL_ALLOWED_ORIGIN);
    }
  } catch {
    // Giữ nguyên header nếu không parse được URL hợp lệ để API Gateway tự chặn
  }
}

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    allowedHosts: true,
    headers: {
      ...BASE_SECURITY_HEADERS,
      'Content-Security-Policy': DEV_CSP,
    },
    proxy: {
      '/api': {
        target: apiProxyTarget,
        changeOrigin: true,
        timeout: 300000,
        proxyTimeout: 300000,
        configure(proxy) {
          proxy.on('proxyReq', (proxyReq, req) => {
            normalizeSameOriginHeader(proxyReq, req, 'origin');
            normalizeSameOriginHeader(proxyReq, req, 'referer');
          });
        },
      },
    },
  },
  preview: {
    headers: {
      ...BASE_SECURITY_HEADERS,
      'Content-Security-Policy': PROD_CSP,
    },
  },
});
