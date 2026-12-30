import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext.jsx';
import { useKnowledge } from '../contexts/KnowledgeContext.jsx';
import { useTheme } from '../contexts/ThemeContext.jsx';
import { IS_MOCK_MODE } from '../services/apiClient.js';

function BrandMark({ size = 'md' }) {
  const dim = size === 'sm' ? 'w-8 h-8 rounded-lg' : 'w-9 h-9 rounded-xl';
  const iconSz = size === 'sm' ? 'text-[18px]' : 'text-[20px]';
  return (
    <div
      className={`${dim} bg-gradient-to-br from-blue-600 via-blue-600 to-indigo-700 text-white shadow-sm shadow-blue-600/25 flex items-center justify-center shrink-0`}
    >
      <span className={`material-symbols-outlined ${iconSz}`} aria-hidden="true">
        auto_stories
      </span>
    </div>
  );
}

export function MainLayout() {
  const { user, demoAccounts, switchDemoAccount, logout, permissions } = useAuth();
  const {
    conversations,
    activeConversationId,
    setActiveConversationId,
    startNewConversation,
    deleteConversation,
    settings,
  } = useKnowledge();
  const orgName = settings?.branding?.orgName || 'Trường Đại học Vinh';
  const { isDark, toggleTheme } = useTheme();

  const [collapsed, setCollapsed] = useState(false);
  const [desktopMenuOpen, setDesktopMenuOpen] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);

  const desktopMenuRef = useRef(null);
  const mobileMenuRef = useRef(null);
  const navigate = useNavigate();
  const location = useLocation();

  useEffect(() => {
    function handleOutsideClick(e) {
      if (desktopMenuRef.current && !desktopMenuRef.current.contains(e.target)) {
        setDesktopMenuOpen(false);
      }
      if (mobileMenuRef.current && !mobileMenuRef.current.contains(e.target)) {
        setMobileMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  const navItems = useMemo(
    () =>
      [
        { to: '/chat', label: 'Hỏi đáp AI', shortLabel: 'Hỏi đáp', icon: 'forum', visible: true },
        {
          to: '/documents',
          label: 'Quản lý tài liệu',
          shortLabel: 'Tài liệu',
          icon: 'folder_managed',
          visible: permissions.canManageDocuments,
        },
        {
          to: '/users',
          label: 'Người dùng',
          shortLabel: 'Đơn vị',
          icon: 'group',
          visible: permissions.canManageUsers,
        },
        {
          to: '/settings',
          label: 'Cài đặt',
          shortLabel: 'Cài đặt',
          icon: 'settings',
          visible: permissions.canManageSettings,
        },
      ].filter((item) => item.visible),
    [permissions]
  );

  const recentConversations = useMemo(() => {
    if (!user) return [];
    if (!IS_MOCK_MODE || user.role === 'ADMIN') return conversations;
    const own = conversations.filter((c) => c.userId === user.id || c.id === activeConversationId);
    return own.length > 0 ? own : conversations.slice(0, 1);
  }, [conversations, user, activeConversationId]);

  const hasBottomNav = navItems.length > 1;
  const isChatRoute = location.pathname === '/chat' || location.pathname === '/';
  const isDocumentDetailRoute = /^\/documents\/[^/]+$/.test(location.pathname);
  const usesSplitPaneViewport = isChatRoute || isDocumentDetailRoute;

  async function handleLogout() {
    setDesktopMenuOpen(false);
    setMobileMenuOpen(false);
    setMobileDrawerOpen(false);
    await logout();
    navigate('/login');
  }

  function handleRoleSwitch(accountId) {
    switchDemoAccount(accountId);
    setDesktopMenuOpen(false);
    setMobileMenuOpen(false);
  }

  async function handleQuickNewChat() {
    setMobileDrawerOpen(false);
    try {
      await startNewConversation(user?.id);
    } catch {
      // Nếu chưa tạo ngay được trên server, vẫn mở khung chat mới
      setActiveConversationId(null);
    }
    navigate('/chat');
  }

  function handleSelectConversation(convId) {
    setActiveConversationId(convId);
    setMobileDrawerOpen(false);
    navigate('/chat');
  }

  function renderUserPopover(positionClass) {
    return (
      <div
        role="menu"
        className={`animate-surface-enter ${positionClass} bg-white dark:bg-[#121212] border border-slate-200 dark:border-neutral-800 rounded-2xl p-2 flex flex-col gap-1 z-50 shadow-float`}
      >
        <div className="px-3 py-2.5 border-b border-slate-100 dark:border-neutral-800 flex flex-col gap-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-md text-slate-900 dark:text-neutral-100 truncate">
              {user?.fullName}
            </span>
            <span className="font-mono text-mono-sm px-2 py-0.5 rounded-md bg-slate-100 dark:bg-neutral-800 text-slate-600 dark:text-neutral-300 shrink-0">
              {user?.department}
            </span>
          </div>
          <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400 truncate">
            {user?.email}
          </span>
          {IS_MOCK_MODE && (
            <span className="inline-flex items-center gap-1.5 font-label text-label-sm text-amber-800 dark:text-amber-300 bg-amber-50 dark:bg-amber-500/15 border border-amber-200/80 dark:border-amber-500/30 rounded-lg px-2.5 py-1 mt-1">
              <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                science
              </span>
              Chế độ dữ liệu demo
            </span>
          )}
        </div>

        {IS_MOCK_MODE && (
          <div className="px-2 py-1.5 border-b border-slate-100 dark:border-neutral-800 flex flex-col gap-1">
            <span className="font-label text-label-sm text-slate-400 dark:text-neutral-500 px-1.5">
              Đổi vai trò kiểm thử:
            </span>
            {demoAccounts.map((acc) => {
              const active = acc.id === user?.id;
              return (
                <button
                  key={acc.id}
                  type="button"
                  onClick={() => handleRoleSwitch(acc.id)}
                  className={`w-full text-left px-2.5 py-1.5 rounded-xl flex items-center justify-between gap-2 transition-colors ${
                    active
                      ? 'bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300'
                      : 'hover:bg-slate-50 dark:hover:bg-neutral-800/80 text-slate-700 dark:text-neutral-200'
                  }`}
                >
                  <div className="flex flex-col min-w-0">
                    <span className="font-label text-label-md truncate">{acc.fullName}</span>
                    <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400 truncate">
                      {acc.roleLabel} · {acc.department}
                    </span>
                  </div>
                  {active && (
                    <span
                      className="material-symbols-outlined text-[16px] text-blue-600 dark:text-blue-400 shrink-0"
                      aria-hidden="true"
                    >
                      check
                    </span>
                  )}
                </button>
              );
            })}
          </div>
        )}

        <button
          type="button"
          onClick={handleLogout}
          className="w-full px-3 py-2 rounded-xl inline-flex items-center gap-2 text-rose-600 dark:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-500/15 font-label text-label-md transition-colors"
        >
          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
            logout
          </span>
          <span>Đăng xuất</span>
        </button>
      </div>
    );
  }

  return (
    <div
      className={`${
        isChatRoute
          ? 'h-[100dvh] overflow-hidden'
          : isDocumentDetailRoute
            ? 'min-h-[100dvh] lg:h-[100dvh] lg:overflow-hidden'
            : 'min-h-[100dvh] lg:h-[100dvh] lg:overflow-hidden'
      } flex flex-col lg:flex-row bg-[#F7F8FC] dark:bg-[#0A0A0A] text-slate-900 dark:text-neutral-100 app-ambient-canvas`}
    >
      {/* Desktop Left Sidebar */}
      <aside
        aria-label="Thanh điều hướng chính"
        className={`hidden lg:flex relative z-30 flex-col shrink-0 bg-white/85 dark:bg-[#121212]/90 backdrop-blur-md border-r border-slate-200/80 dark:border-neutral-800/90 transition-all duration-200 ${
          collapsed ? 'w-[76px]' : 'w-[268px]'
        }`}
      >
        {/* Brand + Collapse Toggle */}
        <div
          className={`h-16 px-4 border-b border-slate-200/70 dark:border-neutral-800/80 flex items-center ${
            collapsed ? 'justify-center' : 'justify-between gap-2'
          }`}
        >
          {!collapsed && (
            <Link
              to="/chat"
              className="flex items-center gap-2.5 min-w-0 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-xl"
            >
              <BrandMark />
              <div className="flex flex-col min-w-0">
                <span className="font-title text-title-md text-slate-900 dark:text-white tracking-tight truncate">
                  KnowDesk AI
                </span>
                <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400 truncate">
                  {orgName}
                </span>
              </div>
            </Link>
          )}
          {collapsed && (
            <button
              type="button"
              onClick={() => setCollapsed(false)}
              title="Mở rộng thanh bên"
              aria-label="Mở rộng thanh bên"
              className="group relative flex items-center justify-center rounded-xl focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
            >
              <BrandMark />
            </button>
          )}
          {!collapsed && (
            <button
              type="button"
              onClick={() => setCollapsed(true)}
              title="Thu gọn thanh bên"
              aria-label="Thu gọn thanh bên"
              className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 dark:hover:text-neutral-200 hover:bg-slate-100 dark:hover:bg-neutral-800 transition-colors shrink-0"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                left_panel_close
              </span>
            </button>
          )}
        </div>

        {/* Navigation Links */}
        <nav className="p-3 flex flex-col gap-1">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              title={collapsed ? item.label : undefined}
              className={({ isActive }) =>
                `group flex items-center ${
                  collapsed ? 'justify-center px-0 py-2.5' : 'gap-3 px-3 py-2.5'
                } rounded-xl font-label text-label-md transition-all duration-state-change ${
                  isActive
                    ? 'bg-blue-50 text-blue-700 ring-1 ring-blue-200/80 dark:bg-blue-500/15 dark:text-blue-300 dark:ring-blue-500/30 shadow-2xs'
                    : 'text-slate-600 dark:text-neutral-400 hover:bg-slate-100/80 dark:hover:bg-neutral-800/70 hover:text-slate-900 dark:hover:text-neutral-100'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <span
                    className={`material-symbols-outlined text-[20px] shrink-0 ${
                      isActive
                        ? 'text-blue-600 dark:text-blue-400'
                        : 'text-slate-500 dark:text-neutral-400 group-hover:text-slate-800 dark:group-hover:text-neutral-200'
                    }`}
                    aria-hidden="true"
                  >
                    {item.icon}
                  </span>
                  {!collapsed && <span className="truncate">{item.label}</span>}
                </>
              )}
            </NavLink>
          ))}
        </nav>

        {/* Recent Conversations in Sidebar (Expanded) */}
        {!collapsed ? (
          <div className="flex-1 min-h-0 flex flex-col px-3 pt-2 pb-2 border-t border-slate-200/60 dark:border-neutral-800/80">
            <div className="flex items-center justify-between px-2 py-1.5">
              <span className="font-label text-[11px] uppercase tracking-wider text-slate-400 dark:text-neutral-500">
                Hội thoại gần đây
              </span>
              <button
                type="button"
                onClick={handleQuickNewChat}
                title="Bắt đầu cuộc hỏi mới"
                aria-label="Bắt đầu cuộc hỏi mới"
                className="w-6 h-6 rounded-md inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-blue-50 dark:hover:bg-blue-500/15 hover:text-blue-600 dark:hover:text-blue-300 transition-colors"
              >
                <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                  add
                </span>
              </button>
            </div>

            <div className="flex-1 overflow-y-auto flex flex-col gap-1 pr-0.5 mt-1">
              {recentConversations.length === 0 ? (
                <p className="px-2 py-3 font-body text-label-sm text-slate-400 dark:text-neutral-500">
                  Chưa có hội thoại nào.
                </p>
              ) : (
                recentConversations.slice(0, 12).map((conv) => {
                  const isActiveConv = isChatRoute && conv.id === activeConversationId;
                  return (
                    <div
                      key={conv.id}
                      className={`group flex items-center gap-1 rounded-xl px-2.5 py-2 transition-colors ${
                        isActiveConv
                          ? 'bg-slate-100 dark:bg-neutral-800/90 text-slate-900 dark:text-white'
                          : 'text-slate-600 dark:text-neutral-400 hover:bg-slate-100/70 dark:hover:bg-neutral-800/50 hover:text-slate-900 dark:hover:text-neutral-200'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => handleSelectConversation(conv.id)}
                        className="flex-1 min-w-0 text-left flex items-center gap-2 focus-visible:outline-none"
                      >
                        <span
                          className={`material-symbols-outlined text-[15px] shrink-0 ${
                            isActiveConv
                              ? 'text-blue-600 dark:text-blue-400'
                              : 'text-slate-400 dark:text-neutral-500'
                          }`}
                          aria-hidden="true"
                        >
                          chat_bubble_outline
                        </span>
                        <span className="font-label text-label-sm truncate">{conv.title}</span>
                      </button>
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          deleteConversation(conv.id);
                        }}
                        aria-label={`Xóa hội thoại ${conv.title}`}
                        className="opacity-0 group-hover:opacity-100 focus:opacity-100 w-6 h-6 rounded-md inline-flex items-center justify-center text-slate-400 hover:text-rose-600 dark:hover:text-rose-400 hover:bg-rose-50 dark:hover:bg-rose-500/15 transition-all shrink-0"
                      >
                        <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                          delete_outline
                        </span>
                      </button>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        ) : (
          <div className="flex-1" />
        )}

        {/* Sidebar Footer: Theme Switcher + User Profile */}
        <div className="p-3 border-t border-slate-200/70 dark:border-neutral-800/80 flex flex-col gap-2">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
            title={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
            className={`flex items-center ${
              collapsed ? 'justify-center px-0 py-2' : 'justify-between px-3 py-2'
            } rounded-xl text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800/70 transition-colors`}
          >
            <div className="flex items-center gap-2.5">
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                {isDark ? 'light_mode' : 'dark_mode'}
              </span>
              {!collapsed && (
                <span className="font-label text-label-md">
                  {isDark ? 'Giao diện sáng' : 'Giao diện tối'}
                </span>
              )}
            </div>
            {!collapsed && (
              <span className="font-mono text-[11px] px-1.5 py-0.5 rounded bg-slate-100 dark:bg-neutral-800 text-slate-500 dark:text-neutral-400">
                {isDark ? 'Dark' : 'Light'}
              </span>
            )}
          </button>

          <div className="relative" ref={desktopMenuRef}>
            <button
              type="button"
              onClick={() => setDesktopMenuOpen((prev) => !prev)}
              aria-expanded={desktopMenuOpen}
              aria-haspopup="menu"
              className={`w-full flex items-center ${
                collapsed ? 'justify-center p-1.5' : 'justify-between gap-2 p-2'
              } rounded-xl border border-slate-200/80 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/60 hover:bg-slate-100 dark:hover:bg-neutral-800/80 transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500`}
            >
              <div className="flex items-center gap-2.5 min-w-0">
                <div className="w-8 h-8 rounded-full bg-gradient-to-br from-blue-600 to-indigo-600 text-white flex items-center justify-center shrink-0 shadow-xs">
                  <span className="font-label text-label-sm">{user?.initials || 'ND'}</span>
                </div>
                {!collapsed && (
                  <div className="flex flex-col text-left min-w-0">
                    <span className="font-label text-label-md text-slate-900 dark:text-neutral-100 truncate leading-tight">
                      {user?.fullName}
                    </span>
                    <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400 truncate leading-tight">
                      {user?.title}
                    </span>
                  </div>
                )}
              </div>
              {!collapsed && (
                <span
                  className="material-symbols-outlined text-[18px] text-slate-400 shrink-0"
                  aria-hidden="true"
                >
                  unfold_more
                </span>
              )}
            </button>

            {desktopMenuOpen &&
              renderUserPopover(
                collapsed
                  ? 'absolute left-full bottom-0 ml-3 w-64'
                  : 'absolute inset-x-0 bottom-full mb-2'
              )}
          </div>
        </div>
      </aside>

      {/* Mobile & Tablet Top Glass Header (< lg) */}
      <header className="lg:hidden sticky top-0 z-30 h-14 bg-white/85 dark:bg-[#121212]/90 backdrop-blur-md border-b border-slate-200/80 dark:border-neutral-800 px-4 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={() => setMobileDrawerOpen(true)}
            aria-label="Mở trình đơn điều hướng"
            aria-expanded={mobileDrawerOpen}
            className="w-9 h-9 rounded-xl inline-flex items-center justify-center text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800"
          >
            <span className="material-symbols-outlined text-[22px]" aria-hidden="true">
              menu
            </span>
          </button>
          <Link to="/chat" className="flex items-center gap-2 min-w-0">
            <BrandMark size="sm" />
            <div className="flex flex-col min-w-0 leading-tight">
              <span className="font-title text-title-md text-slate-900 dark:text-white truncate">
                KnowDesk AI
              </span>
              <span className="font-label text-[10px] text-slate-500 dark:text-neutral-400 truncate">
                {orgName}
              </span>
            </div>
          </Link>
        </div>

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
            className="w-9 h-9 rounded-xl inline-flex items-center justify-center text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800"
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
              {isDark ? 'light_mode' : 'dark_mode'}
            </span>
          </button>

          <div className="relative" ref={mobileMenuRef}>
            <button
              type="button"
              onClick={() => setMobileMenuOpen((prev) => !prev)}
              aria-expanded={mobileMenuOpen}
              aria-haspopup="menu"
              aria-label="Tài khoản người dùng"
              className="flex items-center gap-1.5 p-1 rounded-full hover:bg-slate-100 dark:hover:bg-neutral-800 transition-colors"
            >
              <div className="w-8 h-8 rounded-full bg-gradient-to-br from-blue-600 to-indigo-600 text-white flex items-center justify-center">
                <span className="font-label text-label-sm">{user?.initials || 'ND'}</span>
              </div>
            </button>
            {mobileMenuOpen &&
              renderUserPopover('absolute right-0 top-full mt-2 w-72 max-w-[calc(100vw-2rem)]')}
          </div>
        </div>
      </header>

      {/* Mobile & Tablet Left Slide-over Drawer */}
      {mobileDrawerOpen && (
        <div
          className="lg:hidden fixed inset-0 z-50 flex"
          role="dialog"
          aria-modal="true"
          aria-label="Menu điều hướng"
        >
          <div
            className="fixed inset-0 bg-slate-950/55 backdrop-blur-sm animate-fade-in"
            onClick={() => setMobileDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 animate-slide-in-left w-72 max-w-[82vw] h-full bg-white dark:bg-[#121212] border-r border-slate-200 dark:border-neutral-800 flex flex-col shadow-modal">
            <div className="h-14 px-4 border-b border-slate-200 dark:border-neutral-800 flex items-center justify-between">
              <div className="flex items-center gap-2.5">
                <BrandMark size="sm" />
                <span className="font-title text-title-md text-slate-900 dark:text-white">
                  KnowDesk AI
                </span>
              </div>
              <button
                type="button"
                onClick={() => setMobileDrawerOpen(false)}
                aria-label="Đóng menu"
                className="w-8 h-8 rounded-xl inline-flex items-center justify-center text-slate-500 hover:bg-slate-100 dark:hover:bg-neutral-800"
              >
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                  close
                </span>
              </button>
            </div>

            <nav className="p-3 flex flex-col gap-1">
              {navItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={() => setMobileDrawerOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-3 px-3 py-2.5 rounded-xl font-label text-label-md transition-colors ${
                      isActive
                        ? 'bg-blue-50 text-blue-700 ring-1 ring-blue-200/80 dark:bg-blue-500/15 dark:text-blue-300 dark:ring-blue-500/30'
                        : 'text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800'
                    }`
                  }
                >
                  <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                    {item.icon}
                  </span>
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </nav>

            <div className="flex-1 min-h-0 flex flex-col px-3 pt-2 pb-3 border-t border-slate-200/80 dark:border-neutral-800">
              <div className="flex items-center justify-between px-2 py-1.5">
                <span className="font-label text-[11px] uppercase tracking-wider text-slate-400 dark:text-neutral-500">
                  Hội thoại gần đây
                </span>
                <button
                  type="button"
                  onClick={handleQuickNewChat}
                  className="font-label text-label-sm text-blue-600 dark:text-blue-400 hover:underline"
                >
                  + Cuộc hỏi mới
                </button>
              </div>
              <div className="flex-1 overflow-y-auto flex flex-col gap-1 mt-1">
                {recentConversations.slice(0, 12).map((conv) => (
                  <button
                    key={conv.id}
                    type="button"
                    onClick={() => handleSelectConversation(conv.id)}
                    className={`w-full text-left px-3 py-2 rounded-xl flex items-center gap-2 font-label text-label-sm ${
                      isChatRoute && conv.id === activeConversationId
                        ? 'bg-slate-100 dark:bg-neutral-800 text-slate-900 dark:text-white'
                        : 'text-slate-600 dark:text-neutral-400 hover:bg-slate-50 dark:hover:bg-neutral-800/60'
                    }`}
                  >
                    <span className="material-symbols-outlined text-[16px] shrink-0" aria-hidden="true">
                      chat_bubble_outline
                    </span>
                    <span className="truncate">{conv.title}</span>
                  </button>
                ))}
              </div>
            </div>
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div
        className={`flex-1 min-w-0 min-h-0 flex flex-col ${
          isChatRoute
            ? 'overflow-hidden'
            : isDocumentDetailRoute
              ? 'lg:h-[100dvh] lg:overflow-hidden'
              : 'lg:h-[100dvh] lg:overflow-y-auto'
        } ${hasBottomNav && !usesSplitPaneViewport ? 'pb-16 md:pb-0' : ''}`}
      >
        <Outlet context={{ hasBottomNav }} />
      </div>

      {/* Mobile Bottom Navigation Bar (only when >= 2 routes visible) */}
      {hasBottomNav && (
        <nav
          aria-label="Điều hướng nhanh di động"
          className="md:hidden fixed bottom-0 inset-x-0 z-30 bg-white/90 dark:bg-[#121212]/95 backdrop-blur-md border-t border-slate-200/80 dark:border-neutral-800 px-2 py-1 pb-safe grid auto-cols-fr grid-flow-col"
        >
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              className={({ isActive }) =>
                `flex flex-col items-center justify-center gap-0.5 py-1.5 rounded-xl font-label text-[11px] transition-colors ${
                  isActive
                    ? 'text-blue-600 dark:text-blue-400'
                    : 'text-slate-500 dark:text-neutral-400'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <span
                    className={`material-symbols-outlined text-[20px] ${
                      isActive ? 'scale-105' : ''
                    }`}
                    style={
                      isActive ? { fontVariationSettings: "'FILL' 1, 'wght' 500" } : undefined
                    }
                    aria-hidden="true"
                  >
                    {item.icon}
                  </span>
                  <span className="truncate max-w-full px-1">{item.shortLabel}</span>
                </>
              )}
            </NavLink>
          ))}
        </nav>
      )}
    </div>
  );
}

export default MainLayout;
