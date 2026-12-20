import React from 'react';
import { Navigate, Route, Routes, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext.jsx';
import MainLayout from '../layouts/MainLayout.jsx';
import LoginPage from '../pages/auth/LoginPage.jsx';
import ChatPage from '../pages/chat/ChatPage.jsx';
import DocumentsPage from '../pages/documents/DocumentsPage.jsx';
import DocumentDetailPage from '../pages/documents/DocumentDetailPage.jsx';
import SettingsPage from '../pages/dashboard/SettingsPage.jsx';
import UsersPage from '../pages/users/UsersPage.jsx';
import { EmptyState, LoadingState } from '../components/StateFeedback.jsx';

function RequireAuth({ children }) {
  const { isAuthenticated, authLoading } = useAuth();
  if (authLoading) {
    return (
      <div className="min-h-[100dvh] bg-[#F7F8FC] dark:bg-[#0B0F19] app-ambient-canvas flex items-center justify-center px-6">
        <div className="w-full max-w-md">
          <LoadingState message="Đang khôi phục phiên đăng nhập..." />
        </div>
      </div>
    );
  }
  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }
  return children;
}

function RequirePermission({ allowed, children }) {
  const navigate = useNavigate();
  if (!allowed) {
    return (
      <main className="flex-1 max-w-4xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <EmptyState
          icon="lock"
          title="Bạn chưa có quyền truy cập mục này"
          description="Tính năng này chỉ dành cho Quản trị viên hoặc Quản lý tri thức. Bạn vẫn có thể sử dụng mục Hỏi đáp AI để tra cứu tài liệu thuộc phạm vi của mình."
          actionLabel="Quay lại Hỏi đáp AI"
          onAction={() => navigate('/chat')}
        />
      </main>
    );
  }
  return children;
}

export function AppRoutes() {
  const { permissions } = useAuth();

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route
        element={
          <RequireAuth>
            <MainLayout />
          </RequireAuth>
        }
      >
        <Route index element={<Navigate to="/chat" replace />} />
        <Route path="/chat" element={<ChatPage />} />

        <Route
          path="/documents"
          element={
            <RequirePermission allowed={permissions.canManageDocuments}>
              <DocumentsPage />
            </RequirePermission>
          }
        />
        <Route
          path="/documents/:id"
          element={
            <RequirePermission allowed={permissions.canManageDocuments}>
              <DocumentDetailPage />
            </RequirePermission>
          }
        />

        <Route
          path="/users"
          element={
            <RequirePermission allowed={permissions.canManageUsers}>
              <UsersPage />
            </RequirePermission>
          }
        />

        <Route
          path="/settings"
          element={
            <RequirePermission allowed={permissions.canManageSettings}>
              <SettingsPage />
            </RequirePermission>
          }
        />
      </Route>

      <Route path="*" element={<Navigate to="/chat" replace />} />
    </Routes>
  );
}

export default AppRoutes;
