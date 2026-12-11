import React, { createContext, useContext, useMemo, useState } from 'react';
import { authService } from '../services/authService.js';
import { DEMO_USERS } from '../services/mockData.js';
import { IS_MOCK_MODE } from '../services/apiClient.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  // Trong chế độ demo, đăng nhập sẵn tài khoản Trưởng nhóm CSKH để xem ngay giao diện chính,
  // đồng thời vẫn cho phép đăng xuất để kiểm tra màn hình /login và đổi vai trò nhanh.
  const [user, setUser] = useState(() => (IS_MOCK_MODE ? DEMO_USERS[0] : null));

  const demoAccounts = useMemo(() => DEMO_USERS.slice(0, 3), []);

  async function login(credentials) {
    const result = await authService.login(credentials);
    setUser(result.user);
    return result.user;
  }

  async function logout() {
    await authService.logout();
    setUser(null);
  }

  function switchDemoAccount(accountId) {
    const target = DEMO_USERS.find((u) => u.id === accountId);
    if (target) {
      setUser(target);
    }
  }

  const permissions = useMemo(() => {
    const role = user?.role;
    return {
      canManageDocuments: role === 'ADMIN' || role === 'KNOWLEDGE_MANAGER',
      canManageUsers: role === 'ADMIN',
      canManageSettings: role === 'ADMIN' || role === 'KNOWLEDGE_MANAGER',
    };
  }, [user]);

  const value = useMemo(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      demoAccounts,
      permissions,
      login,
      logout,
      switchDemoAccount,
    }),
    [user, demoAccounts, permissions]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth phải được sử dụng bên trong AuthProvider');
  }
  return ctx;
}
