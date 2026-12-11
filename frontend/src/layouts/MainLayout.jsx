import React, { useEffect, useRef, useState } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useAuth } from '../contexts/AuthContext.jsx';
import { IS_MOCK_MODE } from '../services/apiClient.js';

export function MainLayout() {
  const { user, demoAccounts, switchDemoAccount, logout, permissions } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const menuRef = useRef(null);
  const navigate = useNavigate();

  useEffect(() => {
    function handleOutsideClick(e) {
      if (menuRef.current && !menuRef.current.contains(e.target)) {
        setMenuOpen(false);
      }
    }
    document.addEventListener('mousedown', handleOutsideClick);
    return () => document.removeEventListener('mousedown', handleOutsideClick);
  }, []);

  const navItems = [
    { to: '/chat', label: 'Hỏi đáp AI', icon: 'forum', visible: true },
    {
      to: '/documents',
      label: 'Quản lý tài liệu',
      icon: 'folder_managed',
      visible: permissions.canManageDocuments,
    },
    {
      to: '/users',
      label: 'Người dùng',
      icon: 'group',
      visible: permissions.canManageUsers,
    },
    {
      to: '/settings',
      label: 'Cài đặt',
      icon: 'settings',
      visible: permissions.canManageSettings,
    },
  ].filter((item) => item.visible);

  async function handleLogout() {
    setMenuOpen(false);
    await logout();
    navigate('/login');
  }

  function handleRoleSwitch(accountId) {
    switchDemoAccount(accountId);
    setMenuOpen(false);
  }

  return (
    <div className="min-h-screen flex flex-col bg-light-surface text-light-on-surface">
      {/* Shared App Shell Header (Stitch Top-Nav Focused Workspace) */}
      <header className="sticky top-0 z-30 bg-light-surface-container-lowest border-b border-light-outline-variant">
        <div className="max-w-6xl mx-auto px-gutter-lg h-16 flex items-center justify-between gap-gutter-md">
          {/* Brand Mark */}
          <Link
            to="/chat"
            className="flex items-center gap-gutter-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary rounded shrink-0"
          >
            <div className="w-9 h-9 rounded bg-light-primary text-light-on-primary flex items-center justify-center">
              <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                menu_book
              </span>
            </div>
            <div className="flex items-center gap-gutter-sm">
              <span className="font-title text-title-md text-light-on-surface">KnowDesk AI</span>
              <span className="hidden sm:inline-flex font-label text-label-sm px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container-low text-light-on-surface-variant border border-light-outline-variant">
                Trợ lý nội bộ
              </span>
            </div>
          </Link>

          {/* Primary Navigation (Desktop) */}
          <nav aria-label="Điều hướng chính" className="hidden md:flex items-center gap-gutter-xs">
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded font-label text-label-lg transition-colors duration-state-change ${
                    isActive
                      ? 'bg-light-primary text-light-on-primary'
                      : 'text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface'
                  }`
                }
              >
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  {item.icon}
                </span>
                <span>{item.label}</span>
              </NavLink>
            ))}
          </nav>

          {/* Right: User Profile + Mobile Menu Toggle */}
          <div className="flex items-center gap-gutter-sm">
            <div className="relative" ref={menuRef}>
              <button
                type="button"
                onClick={() => setMenuOpen((prev) => !prev)}
                aria-expanded={menuOpen}
                aria-haspopup="menu"
                className="flex items-center gap-gutter-sm p-gutter-xs pr-gutter-sm rounded hover:bg-light-surface-container-low transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary"
              >
                <div className="w-9 h-9 rounded-full bg-light-surface-container text-light-primary border border-light-outline-variant flex items-center justify-center shrink-0">
                  <span className="font-label text-label-md">{user?.initials || 'ND'}</span>
                </div>
                <div className="hidden sm:flex flex-col text-left">
                  <span className="font-label text-label-md text-light-on-surface leading-tight">
                    {user?.fullName}
                  </span>
                  <span className="font-label text-label-sm text-light-outline leading-tight">
                    {user?.title}
                  </span>
                </div>
                <span
                  className="material-symbols-outlined text-[18px] text-light-outline hidden sm:inline-block"
                  aria-hidden="true"
                >
                  expand_more
                </span>
              </button>

              {menuOpen && (
                <div
                  role="menu"
                  className="animate-surface-enter absolute right-0 mt-gutter-sm w-72 bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-sm flex flex-col gap-gutter-xs z-40 shadow-sm"
                >
                  <div className="px-gutter-sm py-gutter-xs border-b border-light-outline-variant flex flex-col gap-gutter-xs">
                    <div className="flex items-center justify-between gap-gutter-xs">
                      <span className="font-label text-label-md text-light-on-surface">
                        {user?.fullName}
                      </span>
                      <span className="font-mono text-mono-sm px-gutter-xs py-0.5 rounded bg-light-surface-container-low text-light-on-surface-variant">
                        {user?.department}
                      </span>
                    </div>
                    <span className="font-body text-label-sm text-light-outline">
                      {user?.email}
                    </span>
                    {IS_MOCK_MODE && (
                      <span className="inline-flex items-center gap-gutter-xs font-label text-label-sm text-light-on-tertiary-container bg-light-tertiary-container rounded px-gutter-sm py-gutter-xs mt-gutter-xs">
                        <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                          science
                        </span>
                        Chế độ dữ liệu demo (chưa nối Backend)
                      </span>
                    )}
                  </div>

                  {IS_MOCK_MODE && (
                    <div className="px-gutter-sm py-gutter-xs border-b border-light-outline-variant flex flex-col gap-gutter-xs">
                      <span className="font-label text-label-sm text-light-outline">
                        Chuyển nhanh vai trò kiểm thử:
                      </span>
                      {demoAccounts.map((acc) => {
                        const active = acc.id === user?.id;
                        return (
                          <button
                            key={acc.id}
                            type="button"
                            onClick={() => handleRoleSwitch(acc.id)}
                            className={`w-full text-left px-gutter-sm py-gutter-xs rounded flex items-center justify-between gap-gutter-sm transition-colors duration-state-change ${
                              active
                                ? 'bg-light-surface-variant text-light-primary'
                                : 'hover:bg-light-surface-container-low text-light-on-surface'
                            }`}
                          >
                            <div className="flex flex-col">
                              <span className="font-label text-label-md">{acc.fullName}</span>
                              <span className="font-body text-label-sm text-light-outline">
                                {acc.roleLabel} · {acc.department}
                              </span>
                            </div>
                            {active && (
                              <span
                                className="material-symbols-outlined text-[16px] text-light-primary"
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
                    className="w-full px-gutter-sm py-gutter-sm rounded inline-flex items-center gap-gutter-sm text-light-error hover:bg-light-error-container/50 font-label text-label-md transition-colors duration-state-change"
                  >
                    <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                      logout
                    </span>
                    <span>Đăng xuất</span>
                  </button>
                </div>
              )}
            </div>

            {/* Mobile Hamburger */}
            <button
              type="button"
              onClick={() => setMobileNavOpen((prev) => !prev)}
              aria-label="Mở trình đơn điều hướng"
              aria-expanded={mobileNavOpen}
              className="md:hidden inline-flex items-center justify-center w-10 h-10 rounded text-light-on-surface-variant hover:bg-light-surface-container-low"
            >
              <span className="material-symbols-outlined text-[22px]" aria-hidden="true">
                {mobileNavOpen ? 'close' : 'menu'}
              </span>
            </button>
          </div>
        </div>

        {/* Mobile Navigation Drawer */}
        {mobileNavOpen && (
          <nav
            aria-label="Điều hướng di động"
            className="md:hidden border-t border-light-outline-variant bg-light-surface-container-lowest px-gutter-lg py-gutter-sm flex flex-col gap-gutter-xs"
          >
            {navItems.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                onClick={() => setMobileNavOpen(false)}
                className={({ isActive }) =>
                  `inline-flex items-center gap-gutter-sm px-gutter-md py-gutter-sm rounded font-label text-label-lg transition-colors duration-state-change ${
                    isActive
                      ? 'bg-light-primary text-light-on-primary'
                      : 'text-light-on-surface-variant hover:bg-light-surface-container-low'
                  }`
                }
              >
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  {item.icon}
                </span>
                <span>{item.label}</span>
              </NavLink>
            ))}
          </nav>
        )}
      </header>

      {/* Main Content Slot */}
      <div className="flex-1 flex flex-col">
        <Outlet />
      </div>
    </div>
  );
}

export default MainLayout;
