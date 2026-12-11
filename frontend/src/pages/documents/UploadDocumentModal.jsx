import React, { useCallback, useEffect, useState } from 'react';
import Modal from '../../components/Modal.jsx';
import Button from '../../components/Button.jsx';
import { ACCESS_SCOPES, DOCUMENT_CATEGORIES } from '../../services/mockData.js';
import { IS_MOCK_MODE } from '../../services/apiClient.js';

const MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024; // 25MB
const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.xlsx', '.png', '.jpg', '.jpeg'];

export function UploadDocumentModal({ open, onClose, onSubmit, initialFile }) {
  const [title, setTitle] = useState('');
  const [category, setCategory] = useState(DOCUMENT_CATEGORIES[0]);
  const [accessScope, setAccessScope] = useState('ALL');
  const [file, setFile] = useState(null);
  const [needsOcr, setNeedsOcr] = useState(false);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const validateAndAttachFile = useCallback((selected) => {
    if (!selected) return;
    const lowerName = selected.name.toLowerCase();
    const validExt = ALLOWED_EXTENSIONS.some((ext) => lowerName.endsWith(ext));
    if (!validExt) {
      setError('Chỉ hỗ trợ các định dạng PDF, Word (.docx), TXT, Excel (.xlsx) hoặc ảnh PNG/JPG.');
      return;
    }
    if (selected.size > MAX_FILE_SIZE_BYTES) {
      setError('Dung lượng tệp vượt quá giới hạn 25MB. Vui lòng chọn tệp nhẹ hơn.');
      return;
    }
    setError('');
    setFile(selected);
    setTitle((curr) => (curr.trim() ? curr : selected.name));
  }, []);

  useEffect(() => {
    if (open) {
      setError('');
      if (initialFile) {
        validateAndAttachFile(initialFile);
      }
    }
  }, [open, initialFile, validateAndAttachFile]);

  function handleResetAndClose() {
    setTitle('');
    setCategory(DOCUMENT_CATEGORIES[0]);
    setAccessScope('ALL');
    setFile(null);
    setNeedsOcr(false);
    setError('');
    onClose();
  }

  async function handleFormSubmit(e) {
    e.preventDefault();
    if (!IS_MOCK_MODE && !file) {
      setError('Vui lòng chọn tệp tài liệu từ máy để tải lên hệ thống.');
      return;
    }
    if (!title.trim()) {
      setError('Vui lòng nhập tên tài liệu để nhân viên dễ tìm kiếm.');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      await onSubmit({
        title: title.trim(),
        category,
        accessScope,
        file,
        needsOcr,
      });
      handleResetAndClose();
    } catch (err) {
      setError(err.message || 'Không thể tải tài liệu lên. Vui lòng thử lại.');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={open}
      onClose={handleResetAndClose}
      title="Tải tài liệu mới"
      maxWidth="max-w-md"
    >
      <form onSubmit={handleFormSubmit} className="flex flex-col gap-gutter-md">
        {error && (
          <div className="rounded bg-light-error-container text-light-on-error-container px-gutter-md py-gutter-sm font-label text-label-sm">
            {error}
          </div>
        )}

        <label className="flex flex-col gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface">
            {IS_MOCK_MODE
              ? 'Chọn tệp từ máy tính (không bắt buộc khi thử nhanh)'
              : 'Chọn tệp tài liệu (tối đa 25MB)'}
          </span>
          <input
            type="file"
            accept=".pdf,.docx,.txt,.xlsx,.png,.jpg,.jpeg"
            onChange={(e) => validateAndAttachFile(e.target.files?.[0])}
            className="w-full rounded bg-light-surface-container-low border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface file:mr-gutter-md file:py-1 file:px-3 file:rounded file:border-0 file:bg-light-surface-container-lowest file:text-light-primary file:font-label file:text-label-sm hover:file:bg-light-surface-container cursor-pointer"
          />
          {file && (
            <span className="font-mono text-mono-sm text-light-secondary">
              Đã chọn: {file.name} ({Math.max(1, Math.round(file.size / 1024))} KB)
            </span>
          )}
        </label>

        <label className="flex flex-col gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface">
            Tên tài liệu dễ nhớ
          </span>
          <input
            type="text"
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Ví dụ: Quy định tích điểm thành viên 2026.pdf"
            className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
          />
        </label>

        <label className="flex flex-col gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface">Chọn danh mục</span>
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
          >
            {DOCUMENT_CATEGORIES.map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface">
            Phạm vi nhân viên được xem
          </span>
          <select
            value={accessScope}
            onChange={(e) => setAccessScope(e.target.value)}
            className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
          >
            {ACCESS_SCOPES.map((scope) => (
              <option key={scope.value} value={scope.value}>
                {scope.label}
              </option>
            ))}
          </select>
        </label>

        <label className="flex items-start gap-gutter-sm bg-light-surface-container-low rounded p-gutter-sm cursor-pointer">
          <input
            type="checkbox"
            checked={needsOcr}
            onChange={(e) => setNeedsOcr(e.target.checked)}
            className="mt-1 rounded border-light-outline-variant text-light-primary focus:ring-light-primary"
          />
          <div className="flex flex-col">
            <span className="font-label text-label-md text-light-on-surface">
              Tài liệu bản scan / chụp ảnh
            </span>
            <span className="font-body text-label-sm text-light-outline">
              Chỉ bật khi tệp PDF không chọn được chữ để hệ thống tự nhận dạng chữ từ ảnh.
            </span>
          </div>
        </label>

        <footer className="flex items-center justify-end gap-gutter-sm pt-gutter-sm">
          <Button variant="secondary" onClick={handleResetAndClose} disabled={submitting}>
            Hủy
          </Button>
          <Button type="submit" variant="primary" disabled={submitting}>
            {submitting ? 'Đang lưu...' : 'Lưu & cho AI học'}
          </Button>
        </footer>
      </form>
    </Modal>
  );
}

export default UploadDocumentModal;
