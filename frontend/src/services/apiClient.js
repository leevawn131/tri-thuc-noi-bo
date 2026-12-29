import axios from 'axios';

function resolveApiBaseUrl() {
  const configured = (import.meta.env.VITE_API_BASE_URL || '').trim();
  if (!configured) {
    return '/api';
  }
  if (typeof window !== 'undefined') {
    const pageHost = window.location.hostname;
    const isPageLocal = pageHost === 'localhost' || pageHost === '127.0.0.1';
    if (!isPageLocal) {
      try {
        const parsed = new URL(configured);
        if (parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1') {
          return '/api';
        }
      } catch {
        // Giữ nguyên nếu VITE_API_BASE_URL là đường dẫn tương đối như '/api'
      }
    }
  }
  return configured;
}

export const API_BASE_URL = resolveApiBaseUrl();

// Mặc định bật chế độ mô phỏng khi chưa cấu hình VITE_USE_MOCK_API=false
// để giao diện có thể chạy độc lập trong giai đoạn phát triển song song với Backend.
export const IS_MOCK_MODE =
  String(import.meta.env.VITE_USE_MOCK_API ?? 'true').toLowerCase() !== 'false';

const TOKEN_STORAGE_KEY = 'knowdesk_access_token';
const CSRF_COOKIE_NAME = 'knowdesk_csrf_token';
const STATE_CHANGING_METHODS = new Set(['post', 'put', 'patch', 'delete']);

// Trong chế độ Real API, JWT được lưu ở HttpOnly cookie do API Gateway quản lý
// (JS không đọc được token -> giảm thiểu đánh cắp token khi xảy ra XSS).
export function getStoredToken() {
  if (!IS_MOCK_MODE) return null;
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token) {
  if (!IS_MOCK_MODE) {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    return;
  }
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export function getCsrfToken() {
  if (typeof document === 'undefined') return null;
  const prefix = `${CSRF_COOKIE_NAME}=`;
  const parts = document.cookie.split(';');
  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed.startsWith(prefix)) {
      return decodeURIComponent(trimmed.slice(prefix.length));
    }
  }
  return null;
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  if (IS_MOCK_MODE) {
    const token = getStoredToken();
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  }

  const method = String(config.method || 'get').toLowerCase();
  if (STATE_CHANGING_METHODS.has(method)) {
    const csrfToken = getCsrfToken();
    if (csrfToken) {
      config.headers['X-CSRF-Token'] = csrfToken;
    }
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error.response?.status === 401 && !IS_MOCK_MODE) {
      const reqUrl = String(error.config?.url || '');
      if (!reqUrl.includes('/auth/login')) {
        window.dispatchEvent(new CustomEvent('knowdesk:unauthorized'));
      }
    }
    const detail = error.response?.data?.detail;
    const message =
      typeof detail === 'string'
        ? detail
        : error.response?.data?.message ||
          'Không thể kết nối đến máy chủ. Vui lòng thử lại sau ít phút.';
    return Promise.reject(new Error(message));
  }
);

export function simulateLatency(ms = 260) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
