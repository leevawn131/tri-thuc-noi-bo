import React, { createContext, useContext, useEffect, useMemo, useState } from 'react';
import { authService } from '../services/authService.js';
import { DEMO_USERS } from '../services/mockData.js';
import { getStoredToken, IS_MOCK_MODE, setStoredToken } from '../services/apiClient.js';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  // Trong chế độ demo, đăng nhập sẵn tài khoản Quản trị hệ thống ĐH Vinh để xem ngay giao diện chính,
  // đồng thời vẫn cho phép đăng xuất để kiểm tra màn hình /login và đổi vai trò nhanh.
  const [user, setUser] = useState(() => (IS_MOCK_MODE ? DEMO_USERS[0] : null));
  const [authLoading, setAuthLoading] = useState(() => !IS_MOCK_MODE && Boolean(getStoredToken()));

  const demoAccounts = useMemo(() => DEMO_USERS.slice(0, 3), []);

  useEffect(() => {
    if (IS_MOCK_MODE) return undefined;

    let cancelled = false;
    const token = getStoredToken();
    if (token) {
      authService
        .getCurrentUser()
        .then((me) => {
          if (!cancelled) setUser(me);
        })
        .catch(() => {
          setStoredToken(null);
          if (!cancelled) setUser(null);
        })
        .finally(() => {
          if (!cancelled) setAuthLoading(false);
        });
    } else {
      setAuthLoading(false);
    }

    function handleUnauthorized() {
      setUser(null);
    }
    window.addEventListener('knowdesk:unauthorized', handleUnauthorized);

    return () => {
      cancelled = true;
      window.removeEventListener('knowdesk:unauthorized', handleUnauthorized);
    };
  }, []);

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
    if (!IS_MOCK_MODE) return;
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
      authLoading,
      isAuthenticated: Boolean(user),
      demoAccounts,
      permissions,
      login,
      logout,
      switchDemoAccount,
    }),
    [user, authLoading, demoAccounts, permissions]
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
