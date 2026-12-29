import { apiClient, IS_MOCK_MODE, setStoredToken, simulateLatency } from './apiClient.js';
import { DEMO_USERS } from './mockData.js';

export const authService = {
  async login({ email, password }) {
    if (IS_MOCK_MODE) {
      await simulateLatency(320);
      const normalized = email.trim().toLowerCase();
      const matched = DEMO_USERS.find((u) => u.email.toLowerCase() === normalized);
      if (!matched || !password.trim()) {
        throw new Error(
          'Email hoặc mật khẩu chưa chính xác. Bạn có thể chọn nhanh một tài khoản demo bên dưới.'
        );
      }
      if (matched.status !== 'ACTIVE') {
        throw new Error('Tài khoản này đang tạm khóa. Vui lòng liên hệ Quản trị viên.');
      }
      setStoredToken(`demo-token-${matched.id}`);
      return { user: matched, accessToken: `demo-token-${matched.id}` };
    }

    const data = await apiClient.post('/auth/login', { email, password });
    // Xóa token cũ trong localStorage nếu có; phiên thực tế dùng HttpOnly cookie từ API Gateway.
    setStoredToken(null);
    return data;
  },

  async logout() {
    if (!IS_MOCK_MODE) {
      try {
        await apiClient.post('/auth/logout');
      } catch {
        // Vẫn xóa phiên đăng nhập ở trình duyệt ngay cả khi máy chủ không phản hồi
      }
    }
    setStoredToken(null);
  },

  async getCurrentUser() {
    if (IS_MOCK_MODE) {
      return DEMO_USERS[0];
    }
    return apiClient.get('/auth/me');
  },
};
