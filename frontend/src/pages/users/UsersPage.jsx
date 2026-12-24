import React, { useMemo, useState } from 'react';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import Modal from '../../components/Modal.jsx';
import { EmptyState, ErrorState, LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import { DEPARTMENT_OPTIONS } from '../../services/mockData.js';

const ROLE_OPTIONS = [
  { value: 'ADMIN', label: 'Quản trị viên' },
  { value: 'KNOWLEDGE_MANAGER', label: 'Quản lý tri thức' },
  { value: 'EMPLOYEE', label: 'Cán bộ / Giảng viên' },
];

export function UsersPage() {
  const { users, loadingStates, errorStates, reloadAll, createUser, updateUser } = useKnowledge();

  const [searchQuery, setSearchQuery] = useState('');
  const [roleFilter, setRoleFilter] = useState('ALL');
  const [modalOpen, setModalOpen] = useState(false);
  const [editingUser, setEditingUser] = useState(null);
  const [banner, setBanner] = useState(null);

  const [form, setForm] = useState({
    fullName: '',
    email: '',
    title: '',
    role: 'EMPLOYEE',
    department: 'Phòng Đào tạo',
    password: '',
  });
  const [formError, setFormError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const filteredUsers = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return users.filter((u) => {
      const matchSearch =
        !q ||
        u.fullName.toLowerCase().includes(q) ||
        u.email.toLowerCase().includes(q) ||
        u.department.toLowerCase().includes(q);
      const matchRole = roleFilter === 'ALL' || u.role === roleFilter;
      return matchSearch && matchRole;
    });
  }, [users, searchQuery, roleFilter]);

  const activeCount = users.filter((u) => u.status === 'ACTIVE').length;
  const managerCount = users.filter(
    (u) => u.role === 'ADMIN' || u.role === 'KNOWLEDGE_MANAGER'
  ).length;
  const deptCount = new Set(users.map((u) => u.department).filter(Boolean)).size || 0;

  function openCreateModal() {
    setEditingUser(null);
    setForm({
      fullName: '',
      email: '',
      title: '',
      role: 'EMPLOYEE',
      department: 'Phòng Đào tạo',
      password: '',
    });
    setFormError('');
    setModalOpen(true);
  }

  function openEditModal(target) {
    setEditingUser(target);
    setForm({
      fullName: target.fullName,
      email: target.email,
      title: target.title,
      role: target.role,
      department: target.department,
      password: '',
    });
    setFormError('');
    setModalOpen(true);
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!form.fullName.trim() || !form.email.trim()) {
      setFormError('Vui lòng nhập đầy đủ họ tên và email nội bộ.');
      return;
    }

    setSubmitting(true);
    setFormError('');
    try {
      if (editingUser) {
        const updatePayload = {
          fullName: form.fullName,
          email: form.email,
          title: form.title,
          role: form.role,
          department: form.department,
        };
        if (form.password.trim()) {
          updatePayload.password = form.password.trim();
        }
        await updateUser(editingUser.id, updatePayload);
        setBanner({ tone: 'success', message: `Đã cập nhật thông tin tài khoản "${form.fullName}".` });
      } else {
        await createUser(form);
        setBanner({ tone: 'success', message: `Đã thêm tài khoản mới cho "${form.fullName}".` });
      }
      setModalOpen(false);
    } catch (err) {
      setFormError(err.message || 'Không thể lưu thông tin tài khoản.');
    } finally {
      setSubmitting(false);
    }
  }

  async function handleToggleStatus(target) {
    const nextStatus = target.status === 'ACTIVE' ? 'INACTIVE' : 'ACTIVE';
    try {
      await updateUser(target.id, { status: nextStatus });
      setBanner({
        tone: 'success',
        message:
          nextStatus === 'ACTIVE'
            ? `Đã kích hoạt lại tài khoản ${target.fullName}.`
            : `Đã tạm khóa tài khoản ${target.fullName}.`,
      });
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể thay đổi trạng thái tài khoản.',
      });
    }
  }

  return (
    <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 flex flex-col gap-6">
      {/* Page Header */}
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-headline-lg text-slate-900 dark:text-white text-balance">
            Quản lý người dùng &amp; Phân quyền
          </h1>
          <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 text-pretty">
            Phân bổ vai trò và đơn vị thuộc Trường Đại học Vinh để mỗi cán bộ chỉ tra cứu đúng nhóm văn bản được phép.
          </p>
        </div>
        <Button variant="primary" icon="person_add" onClick={openCreateModal}>
          Thêm tài khoản
        </Button>
      </section>

      {banner && (
        <StatusBanner tone={banner.tone} message={banner.message} onClose={() => setBanner(null)} />
      )}

      {/* Overview KPI Cards */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-4 items-stretch">
        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-md text-slate-500 dark:text-neutral-400">
              Tổng số tài khoản
            </span>
            <div className="w-9 h-9 rounded-xl bg-blue-50 dark:bg-blue-500/15 text-blue-600 dark:text-blue-400 flex items-center justify-center">
              <span className="material-symbols-outlined text-[19px]" aria-hidden="true">
                group
              </span>
            </div>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-display text-display-lg text-slate-900 dark:text-white tabular-nums">
              {users.length}
            </span>
            <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
              {deptCount} phòng ban nội bộ
            </span>
          </div>
        </article>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-md text-slate-500 dark:text-neutral-400">
              Đang hoạt động
            </span>
            <div className="w-9 h-9 rounded-xl bg-emerald-50 dark:bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
              <span className="material-symbols-outlined text-[19px]" aria-hidden="true">
                verified_user
              </span>
            </div>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-display text-display-lg text-slate-900 dark:text-white tabular-nums">
              {activeCount}
            </span>
            <span className="font-label text-label-sm text-emerald-600 dark:text-emerald-400">
              Đã cấp quyền tra cứu AI
            </span>
          </div>
        </article>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-md text-slate-500 dark:text-neutral-400">
              Quản trị &amp; Quản lý tri thức
            </span>
            <div className="w-9 h-9 rounded-xl bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center">
              <span className="material-symbols-outlined text-[19px]" aria-hidden="true">
                shield_person
              </span>
            </div>
          </div>
          <div className="flex items-baseline justify-between gap-2">
            <span className="font-display text-display-lg text-slate-900 dark:text-white tabular-nums">
              {managerCount}
            </span>
            <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
              Có quyền tải &amp; duyệt tài liệu
            </span>
          </div>
        </article>
      </section>

      {/* Toolbar + Responsive Lists */}
      <section className="flex flex-col gap-4">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="w-full md:w-80">
            <label className="relative flex items-center" htmlFor="user-search-input">
              <span className="sr-only">Tìm người dùng</span>
              <span
                aria-hidden="true"
                className="material-symbols-outlined text-[18px] text-slate-400 absolute left-3.5 pointer-events-none"
              >
                search
              </span>
              <input
                id="user-search-input"
                name="userSearch"
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Tìm tên, email, phòng ban..."
                className="w-full rounded-xl bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 pl-10 pr-4 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none shadow-2xs"
              />
            </label>
          </div>

          <div
            className="flex items-center gap-1.5 overflow-x-auto no-scrollbar md:flex-wrap pb-1 md:pb-0"
            role="group"
            aria-label="Lọc theo vai trò"
          >
            {[{ value: 'ALL', label: 'Tất cả' }, ...ROLE_OPTIONS].map((item) => {
              const active = roleFilter === item.value;
              return (
                <button
                  key={item.value}
                  type="button"
                  onClick={() => setRoleFilter(item.value)}
                  className={`shrink-0 px-3.5 py-1.5 rounded-full font-label text-label-sm transition-all ${
                    active
                      ? 'bg-blue-600 text-white shadow-xs shadow-blue-600/25'
                      : 'bg-white dark:bg-[#121212] border border-slate-200 dark:border-neutral-800 text-slate-600 dark:text-neutral-300 hover:border-blue-400 dark:hover:border-blue-500/50'
                  }`}
                >
                  {item.label}
                </button>
              );
            })}
          </div>
        </div>

        {loadingStates.users && users.length === 0 ? (
          <LoadingState message="Đang tải danh sách người dùng..." />
        ) : errorStates.users && users.length === 0 ? (
          <ErrorState
            title="Không thể tải danh sách người dùng"
            description={errorStates.users}
            onRetry={reloadAll}
          />
        ) : filteredUsers.length === 0 ? (
          <EmptyState
            icon="group_off"
            title="Không tìm thấy người dùng phù hợp"
            description="Thử xóa bộ lọc hoặc nhập từ khóa tìm kiếm khác."
            actionLabel="Xóa bộ lọc"
            onAction={() => {
              setSearchQuery('');
              setRoleFilter('ALL');
            }}
          />
        ) : (
          <>
            {/* Desktop/Tablet Table (md+) */}
            <div className="hidden md:block bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl shadow-card overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead className="bg-slate-50/90 dark:bg-neutral-900/60 border-b border-slate-200/80 dark:border-neutral-800">
                    <tr>
                      <th scope="col" className="px-5 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400">
                        Thành viên
                      </th>
                      <th scope="col" className="px-4 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400">
                        Phòng ban
                      </th>
                      <th scope="col" className="px-4 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400">
                        Vai trò
                      </th>
                      <th scope="col" className="px-4 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400">
                        Trạng thái
                      </th>
                      <th scope="col" className="px-5 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 text-right">
                        Thao tác
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-neutral-800/80">
                    {filteredUsers.map((member) => (
                      <tr
                        key={member.id}
                        className="hover:bg-slate-50/80 dark:hover:bg-neutral-800/40 transition-colors"
                      >
                        <td className="px-5 py-3.5">
                          <div className="flex items-center gap-3">
                            <div className="w-9 h-9 rounded-full bg-gradient-to-br from-blue-600 to-indigo-600 text-white flex items-center justify-center shrink-0 shadow-2xs">
                              <span className="font-label text-label-sm">{member.initials}</span>
                            </div>
                            <div className="flex flex-col min-w-0">
                              <span className="font-label text-label-lg text-slate-900 dark:text-white truncate">
                                {member.fullName}
                              </span>
                              <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400 truncate">
                                {member.email} · {member.title}
                              </span>
                            </div>
                          </div>
                        </td>
                        <td className="px-4 py-3.5 font-body text-body-md text-slate-600 dark:text-neutral-300">
                          {member.department}
                        </td>
                        <td className="px-4 py-3.5">
                          <StatusBadge
                            tone={member.role === 'ADMIN' ? 'primary' : 'neutral'}
                            icon={null}
                          >
                            {member.roleLabel}
                          </StatusBadge>
                        </td>
                        <td className="px-4 py-3.5">
                          {member.status === 'ACTIVE' ? (
                            <StatusBadge tone="ready">Đang hoạt động</StatusBadge>
                          ) : (
                            <StatusBadge tone="neutral" icon="block">
                              Tạm khóa
                            </StatusBadge>
                          )}
                        </td>
                        <td className="px-5 py-3.5 text-right">
                          <div className="inline-flex items-center gap-1">
                            <button
                              type="button"
                              onClick={() => openEditModal(member)}
                              aria-label={`Chỉnh sửa ${member.fullName}`}
                              className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-slate-100 dark:hover:bg-neutral-800 hover:text-blue-600 dark:hover:text-blue-400 transition-colors"
                            >
                              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                                edit
                              </span>
                            </button>
                            <button
                              type="button"
                              onClick={() => handleToggleStatus(member)}
                              aria-label={
                                member.status === 'ACTIVE'
                                  ? `Tạm khóa ${member.fullName}`
                                  : `Mở khóa ${member.fullName}`
                              }
                              className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-slate-100 dark:hover:bg-neutral-800 hover:text-slate-900 dark:hover:text-white transition-colors"
                            >
                              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                                {member.status === 'ACTIVE' ? 'lock' : 'lock_open'}
                              </span>
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Mobile User Card List (< md) */}
            <div className="md:hidden flex flex-col gap-3">
              {filteredUsers.map((member) => (
                <article
                  key={member.id}
                  className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 shadow-card flex flex-col gap-3"
                >
                  <div className="flex items-start gap-3">
                    <div className="w-10 h-10 rounded-full bg-gradient-to-br from-blue-600 to-indigo-600 text-white flex items-center justify-center shrink-0">
                      <span className="font-label text-label-sm">{member.initials}</span>
                    </div>
                    <div className="flex flex-col min-w-0 flex-1">
                      <span className="font-label text-label-lg text-slate-900 dark:text-white truncate">
                        {member.fullName}
                      </span>
                      <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400 truncate">
                        {member.email}
                      </span>
                      <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400">
                        {member.title} · {member.department}
                      </span>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge tone={member.role === 'ADMIN' ? 'primary' : 'neutral'} icon={null}>
                      {member.roleLabel}
                    </StatusBadge>
                    {member.status === 'ACTIVE' ? (
                      <StatusBadge tone="ready">Đang hoạt động</StatusBadge>
                    ) : (
                      <StatusBadge tone="neutral" icon="block">
                        Tạm khóa
                      </StatusBadge>
                    )}
                  </div>

                  <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100 dark:border-neutral-800">
                    <Button
                      variant="secondary"
                      size="sm"
                      icon="edit"
                      onClick={() => openEditModal(member)}
                    >
                      Chỉnh sửa
                    </Button>
                    <Button
                      variant="subtle"
                      size="sm"
                      icon={member.status === 'ACTIVE' ? 'lock' : 'lock_open'}
                      onClick={() => handleToggleStatus(member)}
                    >
                      {member.status === 'ACTIVE' ? 'Tạm khóa' : 'Mở khóa'}
                    </Button>
                  </div>
                </article>
              ))}
            </div>
          </>
        )}
      </section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingUser ? 'Chỉnh sửa tài khoản' : 'Thêm tài khoản mới'}
        maxWidth="max-w-md"
      >
        <form onSubmit={handleSubmit} className="flex flex-col gap-4">
          {formError && (
            <div className="rounded-xl bg-rose-50 dark:bg-rose-500/15 border border-rose-200 dark:border-rose-500/30 text-rose-800 dark:text-rose-200 px-3.5 py-2.5 font-label text-label-sm">
              {formError}
            </div>
          )}

          <label className="flex flex-col gap-1.5" htmlFor="user-form-fullname">
            <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
              Họ và tên
            </span>
            <input
              id="user-form-fullname"
              name="fullName"
              type="text"
              required
              value={form.fullName}
              onChange={(e) => setForm((p) => ({ ...p, fullName: e.target.value }))}
              placeholder="Ví dụ: Nguyễn Minh Tuấn"
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            />
          </label>

          <label className="flex flex-col gap-1.5" htmlFor="user-form-email">
            <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
              Email nội bộ
            </span>
            <input
              id="user-form-email"
              name="email"
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))}
              placeholder="tuan.nguyen@knowdesk.vn"
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            />
          </label>

          <label className="flex flex-col gap-1.5" htmlFor="user-form-title">
            <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
              Chức danh
            </span>
            <input
              id="user-form-title"
              name="title"
              type="text"
              value={form.title}
              onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
              placeholder="Ví dụ: Chuyên viên Phòng Đào tạo"
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            />
          </label>

          {!IS_MOCK_MODE && (
            <label className="flex flex-col gap-1.5" htmlFor="user-form-password">
              <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
                {editingUser ? 'Đặt mật khẩu mới (để trống nếu giữ nguyên)' : 'Mật khẩu khởi tạo'}
              </span>
              <input
                id="user-form-password"
                name="password"
                type="password"
                minLength={6}
                value={form.password}
                onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))}
                placeholder={editingUser ? 'Để trống nếu không đổi' : 'Mặc định: Employee@123'}
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              />
            </label>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3.5">
            <label className="flex flex-col gap-1.5" htmlFor="user-form-role">
              <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
                Vai trò
              </span>
              <select
                id="user-form-role"
                name="role"
                value={form.role}
                onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3.5 pr-10 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              >
                {ROLE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex flex-col gap-1.5" htmlFor="user-form-department">
              <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
                Đơn vị / Phòng ban
              </span>
              <select
                id="user-form-department"
                name="department"
                value={form.department}
                onChange={(e) => setForm((p) => ({ ...p, department: e.target.value }))}
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3.5 pr-10 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              >
                {(form.department && !DEPARTMENT_OPTIONS.includes(form.department)
                  ? [form.department, ...DEPARTMENT_OPTIONS]
                  : DEPARTMENT_OPTIONS
                ).map((dep) => (
                  <option key={dep} value={dep}>
                    {dep}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <footer className="flex items-center justify-end gap-2.5 pt-2">
            <Button variant="secondary" onClick={() => setModalOpen(false)} disabled={submitting}>
              Hủy
            </Button>
            <Button type="submit" variant="primary" disabled={submitting}>
              {submitting ? 'Đang lưu...' : editingUser ? 'Lưu thay đổi' : 'Tạo tài khoản'}
            </Button>
          </footer>
        </form>
      </Modal>
    </main>
  );
}

export default UsersPage;
