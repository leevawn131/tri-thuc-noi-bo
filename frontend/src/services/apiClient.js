import axios from 'axios';

export const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api';

// Mặc định bật chế độ mô phỏng khi chưa cấu hình VITE_USE_MOCK_API=false
// để giao diện có thể chạy độc lập trong giai đoạn phát triển song song với Backend.
export const IS_MOCK_MODE =
  String(import.meta.env.VITE_USE_MOCK_API ?? 'true').toLowerCase() !== 'false';

const TOKEN_STORAGE_KEY = 'knowdesk_access_token';

export function getStoredToken() {
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token) {
  if (token) {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 30000,
  headers: {
    'Content-Type': 'application/json',
  },
});

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response.data,
  (error) => {
    if (error.response?.status === 401 && !IS_MOCK_MODE) {
      const reqUrl = String(error.config?.url || '');
      if (!reqUrl.includes('/auth/login')) {
        setStoredToken(null);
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
