import React, { useMemo, useState } from 'react';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import Modal from '../../components/Modal.jsx';
import { EmptyState, ErrorState, LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';

const ROLE_OPTIONS = [
  { value: 'ADMIN', label: 'Quản trị viên' },
  { value: 'KNOWLEDGE_MANAGER', label: 'Quản lý tri thức' },
  { value: 'EMPLOYEE', label: 'Nhân viên' },
];

const DEPARTMENT_OPTIONS = ['CSKH', 'Bán hàng', 'Vận hành', 'Nhân sự'];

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
    department: 'CSKH',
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

  function openCreateModal() {
    setEditingUser(null);
    setForm({
      fullName: '',
      email: '',
      title: '',
      role: 'EMPLOYEE',
      department: 'CSKH',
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
    <main className="flex-1 max-w-6xl w-full mx-auto px-gutter-lg py-gutter-xl flex flex-col gap-gutter-xl">
      {/* Page Header */}
      <section className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h1 className="font-display text-headline-lg text-light-on-surface text-balance">
            Quản lý người dùng &amp; Phân quyền
          </h1>
          <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
            Phân bổ vai trò và phòng ban để mỗi nhân viên chỉ tra cứu đúng nhóm tài liệu được phép.
          </p>
        </div>
        <Button variant="primary" icon="person_add" onClick={openCreateModal}>
          Thêm tài khoản
        </Button>
      </section>

      {banner && (
        <StatusBanner tone={banner.tone} message={banner.message} onClose={() => setBanner(null)} />
      )}

      {/* Overview Metrics */}
      <section className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch">
        <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface-variant">
            Tổng số tài khoản
          </span>
          <div className="flex items-center justify-between gap-gutter-sm">
            <span className="font-display text-display-lg text-light-on-surface tabular-nums">
              {users.length}
            </span>
            <span className="font-label text-label-sm text-light-outline">
              3 phòng ban nội bộ
            </span>
          </div>
        </article>

        <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface-variant">
            Đang hoạt động
          </span>
          <div className="flex items-center justify-between gap-gutter-sm">
            <span className="font-display text-display-lg text-light-on-surface tabular-nums">
              {activeCount}
            </span>
            <span className="font-label text-label-sm text-light-secondary">
              Đã cấp quyền tra cứu AI
            </span>
          </div>
        </article>

        <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface-variant">
            Quản trị &amp; Quản lý tri thức
          </span>
          <div className="flex items-center justify-between gap-gutter-sm">
            <span className="font-display text-display-lg text-light-on-surface tabular-nums">
              {managerCount}
            </span>
            <span className="font-label text-label-sm text-light-outline">
              Có quyền tải &amp; duyệt tài liệu
            </span>
          </div>
        </article>
      </section>

      {/* Toolbar + Table */}
      <section className="flex flex-col gap-gutter-md">
        <div className="flex flex-wrap items-center justify-between gap-gutter-md">
          <div className="w-full sm:w-80">
            <label className="relative flex items-center" htmlFor="user-search-input">
              <span className="sr-only">Tìm người dùng</span>
              <span
                aria-hidden="true"
                className="material-symbols-outlined text-[18px] text-light-outline absolute left-3 pointer-events-none"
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
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant pl-10 pr-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-gutter-sm" role="group">
            {[{ value: 'ALL', label: 'Tất cả' }, ...ROLE_OPTIONS].map((item) => {
              const active = roleFilter === item.value;
              return (
                <button
                  key={item.value}
                  type="button"
                  onClick={() => setRoleFilter(item.value)}
                  className={`px-gutter-md py-gutter-xs rounded-full font-label text-label-md transition-colors duration-state-change ${
                    active
                      ? 'bg-light-primary text-light-on-primary'
                      : 'bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface-variant hover:border-light-primary'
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
          <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-light-surface-container-low border-b border-light-outline-variant">
                <tr>
                  <th scope="col" className="px-gutter-lg py-gutter-md font-label text-label-md text-light-on-surface-variant">
                    Thành viên
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md font-label text-label-md text-light-on-surface-variant">
                    Phòng ban
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md font-label text-label-md text-light-on-surface-variant">
                    Vai trò
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md font-label text-label-md text-light-on-surface-variant">
                    Trạng thái
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md font-label text-label-md text-light-on-surface-variant text-right">
                    Thao tác
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant">
                {filteredUsers.map((member) => (
                  <tr
                    key={member.id}
                    className="hover:bg-light-surface-container-low/60 transition-colors duration-state-change"
                  >
                    <td className="px-gutter-lg py-gutter-md">
                      <div className="flex items-center gap-gutter-sm">
                        <div className="w-9 h-9 rounded-full bg-light-surface-container text-light-primary border border-light-outline-variant flex items-center justify-center shrink-0">
                          <span className="font-label text-label-md">{member.initials}</span>
                        </div>
                        <div className="flex flex-col">
                          <span className="font-label text-label-lg text-light-on-surface">
                            {member.fullName}
                          </span>
                          <span className="font-body text-label-sm text-light-outline">
                            {member.email} · {member.title}
                          </span>
                        </div>
                      </div>
                    </td>
                    <td className="px-gutter-lg py-gutter-md font-body text-body-md text-light-on-surface-variant">
                      {member.department}
                    </td>
                    <td className="px-gutter-lg py-gutter-md">
                      <StatusBadge
                        tone={member.role === 'ADMIN' ? 'primary' : 'neutral'}
                        icon={null}
                      >
                        {member.roleLabel}
                      </StatusBadge>
                    </td>
                    <td className="px-gutter-lg py-gutter-md">
                      {member.status === 'ACTIVE' ? (
                        <StatusBadge tone="ready">Đang hoạt động</StatusBadge>
                      ) : (
                        <StatusBadge tone="neutral" icon="block">
                          Tạm khóa
                        </StatusBadge>
                      )}
                    </td>
                    <td className="px-gutter-lg py-gutter-md text-right">
                      <div className="inline-flex items-center gap-gutter-xs">
                        <button
                          type="button"
                          onClick={() => openEditModal(member)}
                          aria-label={`Chỉnh sửa ${member.fullName}`}
                          className="w-9 h-9 rounded inline-flex items-center justify-center text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-primary transition-colors"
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
                          className="w-9 h-9 rounded inline-flex items-center justify-center text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-on-surface transition-colors"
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
        )}
      </section>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title={editingUser ? 'Chỉnh sửa tài khoản' : 'Thêm tài khoản mới'}
        maxWidth="max-w-md"
      >
        <form onSubmit={handleSubmit} className="flex flex-col gap-gutter-md">
          {formError && (
            <div className="rounded bg-light-error-container text-light-on-error-container px-gutter-md py-gutter-sm font-label text-label-sm">
              {formError}
            </div>
          )}

          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-md text-light-on-surface">Họ và tên</span>
            <input
              type="text"
              required
              value={form.fullName}
              onChange={(e) => setForm((p) => ({ ...p, fullName: e.target.value }))}
              placeholder="Ví dụ: Nguyễn Minh Tuấn"
              className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
            />
          </label>

          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-md text-light-on-surface">Email nội bộ</span>
            <input
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm((p) => ({ ...p, email: e.target.value }))}
              placeholder="tuan.nguyen@knowdesk.vn"
              className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
            />
          </label>

          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-md text-light-on-surface">Chức danh</span>
            <input
              type="text"
              value={form.title}
              onChange={(e) => setForm((p) => ({ ...p, title: e.target.value }))}
              placeholder="Ví dụ: Chuyên viên CSKH"
              className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
            />
          </label>

          {!IS_MOCK_MODE && (
            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-light-on-surface">
                {editingUser ? 'Đặt mật khẩu mới (để trống nếu giữ nguyên)' : 'Mật khẩu khởi tạo'}
              </span>
              <input
                type="password"
                minLength={6}
                value={form.password}
                onChange={(e) => setForm((p) => ({ ...p, password: e.target.value }))}
                placeholder={editingUser ? 'Để trống nếu không đổi' : 'Mặc định: Employee@123'}
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              />
            </label>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-light-on-surface">Vai trò</span>
              <select
                value={form.role}
                onChange={(e) => setForm((p) => ({ ...p, role: e.target.value }))}
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              >
                {ROLE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-light-on-surface">Phòng ban</span>
              <select
                value={form.department}
                onChange={(e) => setForm((p) => ({ ...p, department: e.target.value }))}
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              >
                {DEPARTMENT_OPTIONS.map((dep) => (
                  <option key={dep} value={dep}>
                    {dep}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <footer className="flex items-center justify-end gap-gutter-sm pt-gutter-sm">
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
