import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import Button from '../../components/Button.jsx';
import { StatusBanner } from '../../components/StateFeedback.jsx';

const DEMO_PASSWORDS = {
  'minh.anh@knowdesk.vn': 'Admin@123',
  'lan.phuong@knowdesk.vn': 'Manager@123',
  'hoang.nam@knowdesk.vn': 'Employee@123',
};

export function LoginPage() {
  const { login, demoAccounts } = useAuth();
  const navigate = useNavigate();

  const [email, setEmail] = useState(IS_MOCK_MODE ? 'minh.anh@knowdesk.vn' : '');
  const [password, setPassword] = useState(IS_MOCK_MODE ? 'demo123456' : '');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  async function handleSubmit(e) {
    e.preventDefault();
    setLoading(true);
    setError('');
    try {
      await login({ email, password });
      navigate('/chat', { replace: true });
    } catch (err) {
      setError(err.message || 'Đăng nhập không thành công. Vui lòng thử lại.');
    } finally {
      setLoading(false);
    }
  }

  async function handleDemoLogin(accountEmail) {
    const demoPassword = IS_MOCK_MODE
      ? 'demo123456'
      : DEMO_PASSWORDS[accountEmail] || 'Employee@123';
    setEmail(accountEmail);
    setPassword(demoPassword);
    setLoading(true);
    setError('');
    try {
      await login({ email: accountEmail, password: demoPassword });
      navigate('/chat', { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="min-h-screen bg-light-surface flex flex-col items-center justify-center px-gutter-lg py-gutter-xl">
      <div className="w-full max-w-md flex flex-col gap-gutter-lg">
        {/* Brand Header */}
        <div className="flex flex-col items-center text-center gap-gutter-sm">
          <div className="w-12 h-12 rounded-md bg-light-primary text-light-on-primary flex items-center justify-center">
            <span className="material-symbols-outlined text-[26px]" aria-hidden="true">
              menu_book
            </span>
          </div>
          <div className="flex flex-col gap-gutter-xs">
            <h1 className="font-display text-headline-lg text-light-on-surface">KnowDesk AI</h1>
            <p className="font-body text-body-md text-light-on-surface-variant">
              Đăng nhập để tra cứu quy trình và hỏi đáp từ kho tri thức nội bộ.
            </p>
          </div>
        </div>

        {/* Login Card */}
        <section className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
          {error && <StatusBanner tone="error" message={error} onClose={() => setError('')} />}

          <form onSubmit={handleSubmit} className="flex flex-col gap-gutter-md">
            <label className="flex flex-col gap-gutter-xs" htmlFor="login-email">
              <span className="font-label text-label-md text-light-on-surface">
                Email công ty
              </span>
              <input
                id="login-email"
                name="email"
                type="email"
                autoComplete="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="ten.nhanvien@knowdesk.vn"
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              />
            </label>

            <label className="flex flex-col gap-gutter-xs" htmlFor="login-password">
              <span className="font-label text-label-md text-light-on-surface">Mật khẩu</span>
              <input
                id="login-password"
                name="password"
                type="password"
                autoComplete="current-password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Nhập mật khẩu của bạn"
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              />
            </label>

            <Button type="submit" variant="primary" icon="login" disabled={loading} className="w-full">
              {loading ? 'Đang đăng nhập...' : 'Đăng nhập'}
            </Button>
          </form>

          <div className="pt-gutter-md border-t border-light-outline-variant flex flex-col gap-gutter-sm">
            <span className="font-label text-label-sm text-light-outline">
              {IS_MOCK_MODE
                ? 'Đăng nhập nhanh (Chế độ demo phân quyền):'
                : 'Tài khoản mẫu đồ án (bấm để đăng nhập kiểm thử):'}
            </span>
            <div className="flex flex-col gap-gutter-xs">
              {demoAccounts.map((acc) => (
                <button
                  key={acc.id}
                  type="button"
                  disabled={loading}
                  onClick={() => handleDemoLogin(acc.email)}
                  className="w-full text-left px-gutter-md py-gutter-sm rounded bg-light-surface-container-low border border-light-outline-variant hover:border-light-primary flex items-center justify-between gap-gutter-sm transition-colors duration-state-change"
                >
                  <div className="flex flex-col">
                    <span className="font-label text-label-md text-light-on-surface">
                      {acc.fullName} — {acc.roleLabel}
                    </span>
                    <span className="font-mono text-mono-sm text-light-outline">
                      {acc.email}
                      {!IS_MOCK_MODE && DEMO_PASSWORDS[acc.email]
                        ? ` · ${DEMO_PASSWORDS[acc.email]}`
                        : ''}
                    </span>
                  </div>
                  <span
                    className="material-symbols-outlined text-[18px] text-light-primary"
                    aria-hidden="true"
                  >
                    arrow_forward
                  </span>
                </button>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}

export default LoginPage;
