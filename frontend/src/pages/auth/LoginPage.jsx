import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { useTheme } from '../../contexts/ThemeContext.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import Button from '../../components/Button.jsx';
import { StatusBanner } from '../../components/StateFeedback.jsx';

const DEMO_PASSWORDS = {
  'minh.anh@knowdesk.vn': 'Admin@123',
  'lan.phuong@knowdesk.vn': 'Manager@123',
  'hoang.nam@knowdesk.vn': 'Employee@123',
};

const HIGHLIGHTS = [
  {
    icon: 'verified',
    title: 'Hỏi đáp có căn cứ & trích dẫn',
    desc: 'Mọi câu trả lời đều bám sát tài liệu nội bộ đã duyệt, đính kèm trang và đoạn trích kiểm chứng.',
  },
  {
    icon: 'document_scanner',
    title: 'Tự động nhận diện bản scan (OCR)',
    desc: 'Hệ thống tự phân tích PDF hỗn hợp, nhận dạng văn bản tiếng Việt từ ảnh chụp và lưu vector thông minh.',
  },
  {
    icon: 'admin_panel_settings',
    title: 'Phân quyền chặt chẽ theo đơn vị ĐH Vinh',
    desc: 'Kiểm soát quyền truy xuất ngay trong tầng tìm kiếm Vector Qdrant, không rò rỉ văn bản hạn chế giữa các đơn vị.',
  },
];

export function LoginPage() {
  const { login, demoAccounts } = useAuth();
  const { isDark, toggleTheme } = useTheme();
  const navigate = useNavigate();

  const [email, setEmail] = useState(IS_MOCK_MODE ? 'minh.anh@knowdesk.vn' : '');
  const [password, setPassword] = useState(IS_MOCK_MODE ? 'demo123456' : '');
  const [showPassword, setShowPassword] = useState(false);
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
    <div className="min-h-[100dvh] grid grid-cols-1 lg:grid-cols-12 bg-[#F7F8FC] dark:bg-[#0A0A0A] text-slate-900 dark:text-neutral-100">
      {/* Left Brand Showcase Panel (Desktop) */}
      <aside className="hidden lg:flex lg:col-span-6 xl:col-span-7 relative overflow-hidden bg-[#070707] text-white p-10 xl:p-14 flex-col justify-between">
        {/* Ambient Grid & Radial Glows */}
        <div
          className="pointer-events-none absolute inset-0 opacity-20"
          style={{
            backgroundImage:
              'linear-gradient(to right, rgba(148,163,184,0.18) 1px, transparent 1px), linear-gradient(to bottom, rgba(148,163,184,0.18) 1px, transparent 1px)',
            backgroundSize: '42px 42px',
          }}
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -top-24 -left-24 w-[460px] h-[460px] rounded-full bg-blue-600/25 blur-3xl"
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute -bottom-24 right-0 w-[420px] h-[420px] rounded-full bg-indigo-500/20 blur-3xl"
          aria-hidden="true"
        />

        {/* Brand */}
        <div className="relative z-10 flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-500 to-indigo-600 shadow-lg shadow-blue-600/30 flex items-center justify-center">
            <span className="material-symbols-outlined text-[22px] text-white" aria-hidden="true">
              auto_stories
            </span>
          </div>
          <div className="flex flex-col">
            <span className="font-title text-title-lg tracking-tight text-white">KnowDesk AI</span>
            <span className="font-label text-label-sm text-blue-200/75">
              Hệ thống tri thức nội bộ · Trường Đại học Vinh
            </span>
          </div>
        </div>

        {/* Hero Copy + Feature List */}
        <div className="relative z-10 max-w-xl flex flex-col gap-7 my-auto py-8">
          <div className="flex flex-col gap-3">
            <span className="inline-flex w-fit items-center gap-2 px-3 py-1 rounded-full bg-blue-500/15 border border-blue-400/25 text-blue-200 font-label text-label-sm">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" aria-hidden="true" />
              RAG Pipeline · Qdrant Vector · Ollama Qwen
            </span>
            <h1 className="font-display text-3xl xl:text-4xl font-bold tracking-tight text-white leading-tight text-balance">
              Tra cứu văn bản, kế hoạch Trường Đại học Vinh tức thì, chuẩn xác đến từng trích dẫn.
            </h1>
            <p className="font-body text-body-lg text-slate-300/90 text-pretty">
              Biến kho kế hoạch, thông báo, quy chế PDF, Word, Excel và văn bản scan của nhà trường
              thành trợ lý AI minh bạch, nói không với suy đoán ngoài tài liệu.
            </p>
          </div>

          <div className="flex flex-col gap-3.5">
            {HIGHLIGHTS.map((item) => (
              <div
                key={item.title}
                className="flex items-start gap-3.5 rounded-2xl bg-white/[0.04] border border-white/10 p-4 backdrop-blur-sm"
              >
                <div className="w-9 h-9 rounded-xl bg-blue-500/20 text-blue-300 border border-blue-400/25 flex items-center justify-center shrink-0">
                  <span className="material-symbols-outlined text-[19px]" aria-hidden="true">
                    {item.icon}
                  </span>
                </div>
                <div className="flex flex-col gap-0.5">
                  <h2 className="font-label text-label-lg text-white">{item.title}</h2>
                  <p className="font-body text-label-sm text-slate-300/80 leading-relaxed">
                    {item.desc}
                  </p>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Floating Mini Answer Preview */}
        <div className="relative z-10 max-w-lg rounded-2xl bg-slate-900/90 border border-white/10 p-4 shadow-modal backdrop-blur-md flex flex-col gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-sm text-slate-300 flex items-center gap-1.5">
              <span className="material-symbols-outlined text-[16px] text-emerald-400" aria-hidden="true">
                verified
              </span>
              Trợ lý KnowDesk
            </span>
            <span className="font-label text-[11px] px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/25">
              Khớp văn bản Trường ĐH Vinh
            </span>
          </div>
          <p className="font-body text-label-md text-slate-200 leading-relaxed">
            Sinh viên không nộp tiền trước vào tài khoản đăng ký học mà hoàn tất nợ cũ, chọn học phần và <strong className="text-white">quét mã QR</strong> thanh toán trực tuyến theo từng bước.
          </p>
          <div className="flex items-center gap-2 pt-1">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-white/5 border border-white/10 font-mono text-[11px] text-blue-300">
              <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
                description
              </span>
              134/KH-ĐHV · Mục I
            </span>
          </div>
        </div>
      </aside>

      {/* Right Authentication Panel */}
      <main className="lg:col-span-6 xl:col-span-5 relative flex flex-col items-center justify-center px-4 sm:px-8 py-8 sm:py-12 app-ambient-canvas">
        <button
          type="button"
          onClick={toggleTheme}
          aria-label={isDark ? 'Chuyển sang giao diện sáng' : 'Chuyển sang giao diện tối'}
          className="absolute top-4 right-4 sm:top-6 sm:right-6 w-10 h-10 rounded-xl bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-300 hover:bg-slate-50 dark:hover:bg-neutral-800 shadow-xs flex items-center justify-center transition-colors"
        >
          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
            {isDark ? 'light_mode' : 'dark_mode'}
          </span>
        </button>

        <div className="w-full max-w-md flex flex-col gap-6">
          {/* Mobile/Tablet Brand Header */}
          <div className="lg:hidden flex flex-col items-center text-center gap-2.5">
            <div className="w-12 h-12 rounded-2xl bg-gradient-to-br from-blue-600 to-indigo-700 text-white shadow-md shadow-blue-600/25 flex items-center justify-center">
              <span className="material-symbols-outlined text-[26px]" aria-hidden="true">
                auto_stories
              </span>
            </div>
            <div>
              <h1 className="font-display text-headline-lg text-slate-900 dark:text-white">
                KnowDesk AI
              </h1>
              <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
                Trợ lý tra cứu văn bản &amp; tri thức Trường Đại học Vinh
              </p>
            </div>
          </div>

          <section className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-6 sm:p-8 shadow-card flex flex-col gap-5">
            <div className="flex flex-col gap-1">
              <h2 className="font-display text-headline-md text-slate-900 dark:text-white">
                Đăng nhập hệ thống
              </h2>
              <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
                Sử dụng tài khoản nội bộ Trường Đại học Vinh để bắt đầu tra cứu.
              </p>
            </div>

            {error && <StatusBanner tone="error" message={error} onClose={() => setError('')} />}

            <form onSubmit={handleSubmit} className="flex flex-col gap-4">
              <label className="flex flex-col gap-1.5" htmlFor="login-email">
                <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
                  Email nội bộ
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
                  className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2.5 font-body text-body-md text-slate-900 dark:text-neutral-100 placeholder:text-slate-400 focus:bg-white dark:focus:bg-neutral-900 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none transition-colors"
                />
              </label>

              <label className="flex flex-col gap-1.5" htmlFor="login-password">
                <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
                  Mật khẩu
                </span>
                <div className="relative flex items-center">
                  <input
                    id="login-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="Nhập mật khẩu của bạn"
                    className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3.5 pr-11 py-2.5 font-body text-body-md text-slate-900 dark:text-neutral-100 placeholder:text-slate-400 focus:bg-white dark:focus:bg-neutral-900 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none transition-colors"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu'}
                    className="absolute right-2.5 w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-slate-700 dark:hover:text-neutral-200 hover:bg-slate-100 dark:hover:bg-neutral-800 transition-colors"
                  >
                    <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                      {showPassword ? 'visibility_off' : 'visibility'}
                    </span>
                  </button>
                </div>
              </label>

              <Button
                type="submit"
                variant="primary"
                size="lg"
                icon="login"
                disabled={loading}
                className="w-full mt-1"
              >
                {loading ? 'Đang đăng nhập...' : 'Đăng nhập'}
              </Button>
            </form>

            {(IS_MOCK_MODE || import.meta.env.VITE_ENABLE_DEMO_LOGIN === 'true') && (
              <div className="pt-4 border-t border-slate-100 dark:border-neutral-800 flex flex-col gap-2.5">
                <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  {IS_MOCK_MODE
                    ? 'Đăng nhập nhanh (Chế độ demo phân quyền):'
                    : 'Tài khoản mẫu đồ án (bấm để đăng nhập kiểm thử):'}
                </span>
                <div className="flex flex-col gap-2">
                  {demoAccounts.map((acc) => (
                    <button
                      key={acc.id}
                      type="button"
                      disabled={loading}
                      onClick={() => handleDemoLogin(acc.email)}
                      className="group w-full text-left px-3.5 py-2.5 rounded-xl bg-slate-50/80 dark:bg-neutral-900/70 border border-slate-200/80 dark:border-neutral-800 hover:border-blue-400 dark:hover:border-blue-500/60 hover:bg-blue-50/40 dark:hover:bg-blue-500/10 flex items-center justify-between gap-3 transition-all disabled:opacity-50"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div className="w-8 h-8 rounded-full bg-white dark:bg-neutral-800 border border-slate-200 dark:border-neutral-700 text-blue-600 dark:text-blue-400 flex items-center justify-center font-label text-label-sm shrink-0">
                          {acc.initials || 'KD'}
                        </div>
                        <div className="flex flex-col min-w-0">
                          <span className="font-label text-label-md text-slate-900 dark:text-neutral-100 truncate">
                            {acc.fullName} · {acc.roleLabel}
                          </span>
                          <span className="font-mono text-[11px] text-slate-500 dark:text-neutral-400 truncate">
                            {acc.email}
                            {!IS_MOCK_MODE && DEMO_PASSWORDS[acc.email]
                              ? ` · ${DEMO_PASSWORDS[acc.email]}`
                              : ''}
                          </span>
                        </div>
                      </div>
                      <span
                        className="material-symbols-outlined text-[18px] text-slate-400 group-hover:text-blue-600 dark:group-hover:text-blue-400 group-hover:translate-x-0.5 transition-all shrink-0"
                        aria-hidden="true"
                      >
                        arrow_forward
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </section>
        </div>
      </main>
    </div>
  );
}

export default LoginPage;
