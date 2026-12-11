import { apiClient, IS_MOCK_MODE, simulateLatency } from './apiClient.js';

const ROLE_LABELS = {
  ADMIN: 'Quản trị viên',
  KNOWLEDGE_MANAGER: 'Quản lý tri thức',
  EMPLOYEE: 'Nhân viên',
};

function buildInitials(name) {
  const parts = (name || '').trim().split(/\s+/).filter(Boolean);
  if (parts.length === 0) return 'ND';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
}

export const userService = {
  async createUser({ fullName, email, title, role, department }) {
    if (IS_MOCK_MODE) {
      await simulateLatency(240);
      return {
        id: `usr-${Date.now()}`,
        fullName: fullName.trim(),
        initials: buildInitials(fullName),
        email: email.trim().toLowerCase(),
        title: title.trim() || ROLE_LABELS[role] || 'Nhân viên',
        role,
        roleLabel: ROLE_LABELS[role] || 'Nhân viên',
        department,
        status: 'ACTIVE',
        lastActive: 'Vừa tạo',
      };
    }
    return apiClient.post('/users', { fullName, email, title, role, department });
  },

  async updateUser(userId, updates) {
    if (IS_MOCK_MODE) {
      await simulateLatency(200);
      return {
        id: userId,
        ...updates,
        roleLabel: updates.role ? ROLE_LABELS[updates.role] : undefined,
        initials: updates.fullName ? buildInitials(updates.fullName) : undefined,
      };
    }
    return apiClient.put(`/users/${userId}`, updates);
  },
};
