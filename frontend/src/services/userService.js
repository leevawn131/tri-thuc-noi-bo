import { apiClient, IS_MOCK_MODE, simulateLatency } from './apiClient.js';

export const userService = {
  async listUsers() {
    if (IS_MOCK_MODE) {
      await simulateLatency(150);
      return null;
    }
    return apiClient.get('/users');
  },

  async createUser({ fullName, email, title, role, department, password }) {
    if (IS_MOCK_MODE) {
      await simulateLatency(240);
      const roleLabels = {
        ADMIN: 'Quản trị viên',
        KNOWLEDGE_MANAGER: 'Quản lý tri thức',
        EMPLOYEE: 'Cán bộ / Giảng viên',
      };
      const parts = (fullName || '').trim().split(/\s+/).filter(Boolean);
      const initials =
        parts.length === 0
          ? 'ND'
          : parts.length === 1
            ? parts[0].slice(0, 2).toUpperCase()
            : `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
      return {
        id: `usr-${Date.now()}`,
        fullName: fullName.trim(),
        initials,
        email: email.trim().toLowerCase(),
        title: title.trim() || roleLabels[role] || 'Cán bộ / Giảng viên',
        role,
        roleLabel: roleLabels[role] || 'Cán bộ / Giảng viên',
        department,
        status: 'ACTIVE',
        lastActive: 'Vừa tạo',
      };
    }

    const body = { fullName, email, title, role, department };
    if (password && password.trim()) {
      body.password = password.trim();
    }
    return apiClient.post('/users', body);
  },

  async updateUser(userId, updates) {
    if (IS_MOCK_MODE) {
      await simulateLatency(200);
      const roleLabels = {
        ADMIN: 'Quản trị viên',
        KNOWLEDGE_MANAGER: 'Quản lý tri thức',
        EMPLOYEE: 'Cán bộ / Giảng viên',
      };
      const parts = (updates.fullName || '').trim().split(/\s+/).filter(Boolean);
      const initials = updates.fullName
        ? parts.length <= 1
          ? (parts[0] || 'ND').slice(0, 2).toUpperCase()
          : `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
        : undefined;
      return {
        id: userId,
        ...updates,
        roleLabel: updates.role ? roleLabels[updates.role] : undefined,
        initials,
      };
    }
    return apiClient.put(`/users/${userId}`, updates);
  },
};
