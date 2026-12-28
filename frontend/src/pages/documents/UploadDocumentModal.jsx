import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Modal from '../../components/Modal.jsx';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import { ACCESS_SCOPES } from '../../services/mockData.js';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import { getFileVisual } from '../../utils/fileVisuals.js';

const MAX_FILE_SIZE_MB = 50;
const MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024; // 50MB
const MAX_BATCH_FILES = 100;
const UPLOAD_CONCURRENCY = 3;
const ALLOWED_EXTENSIONS = ['.pdf', '.docx', '.txt', '.xlsx', '.png', '.jpg', '.jpeg'];

function getFileKey(file) {
  return `${file.name}::${file.size}::${file.lastModified || 0}`;
}

function formatBytes(bytes) {
  if (!bytes || bytes < 1024) return `${bytes || 0} B`;
  const kb = bytes / 1024;
  if (kb < 1024) return `${Math.max(1, Math.round(kb))} KB`;
  return `${(kb / 1024).toFixed(1)} MB`;
}

function validateSelectedFile(file) {
  const lowerName = (file?.name || '').toLowerCase();
  const validExt = ALLOWED_EXTENSIONS.some((ext) => lowerName.endsWith(ext));
  if (!validExt) {
    return 'Chỉ hỗ trợ PDF, Word (.docx), TXT, Excel (.xlsx) hoặc ảnh PNG/JPG.';
  }
  if (!file.size || file.size <= 0) {
    return 'Tệp đang trống (0 bytes).';
  }
  if (file.size > MAX_FILE_SIZE_BYTES) {
    return `Dung lượng tệp vượt quá giới hạn ${MAX_FILE_SIZE_MB}MB.`;
  }
  return '';
}

export function UploadDocumentModal({
  open,
  onClose,
  onUploadFile,
  onBatchComplete,
  initialFiles = [],
}) {
  const fileInputRef = useRef(null);
  const [accessScope, setAccessScope] = useState('ALL');
  const [mockQuickTitle, setMockQuickTitle] = useState('');
  const [items, setItems] = useState([]);
  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [hasFinishedBatch, setHasFinishedBatch] = useState(false);

  const appendFiles = useCallback((fileList) => {
    const incoming = Array.from(fileList || []).filter(Boolean);
    if (incoming.length === 0) return;

    let duplicateCount = 0;
    let overflowCount = 0;

    setItems((prev) => {
      const existingKeys = new Set(prev.map((item) => item.key));
      const next = [...prev];

      for (const file of incoming) {
        const key = getFileKey(file);
        if (existingKeys.has(key)) {
          duplicateCount += 1;
          continue;
        }
        if (next.length >= MAX_BATCH_FILES) {
          overflowCount += 1;
          continue;
        }
        existingKeys.add(key);
        const validationError = validateSelectedFile(file);
        next.push({
          key,
          file,
          title: file.name,
          status: validationError ? 'invalid' : 'ready',
          error: validationError,
        });
      }
      return next;
    });

    setError('');
    setHasFinishedBatch(false);
    const messages = [];
    if (duplicateCount > 0) {
      messages.push(`Đã bỏ qua ${duplicateCount} tệp trùng trong danh sách.`);
    }
    if (overflowCount > 0) {
      messages.push(
        `Tối đa ${MAX_BATCH_FILES} tệp mỗi lần tải (đã bỏ qua ${overflowCount} tệp vượt giới hạn).`
      );
    }
    setNotice(messages.join(' '));
  }, []);

  useEffect(() => {
    if (open) {
      setError('');
      setNotice('');
      if (initialFiles && initialFiles.length > 0) {
        appendFiles(initialFiles);
      }
    }
  }, [open, initialFiles, appendFiles]);

  const counts = useMemo(() => {
    let ready = 0;
    let uploading = 0;
    let success = 0;
    let failed = 0;
    let invalid = 0;
    for (const item of items) {
      if (item.status === 'ready') ready += 1;
      else if (item.status === 'uploading') uploading += 1;
      else if (item.status === 'success') success += 1;
      else if (item.status === 'error') failed += 1;
      else if (item.status === 'invalid') invalid += 1;
    }
    return { ready, uploading, success, failed, invalid, total: items.length };
  }, [items]);

  function handleResetAndClose() {
    if (submitting) return;
    setAccessScope('ALL');
    setMockQuickTitle('');
    setItems([]);
    setIsDraggingOver(false);
    setNotice('');
    setError('');
    setProgress({ done: 0, total: 0 });
    setHasFinishedBatch(false);
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
    onClose();
  }

  function handleItemTitleChange(key, value) {
    setItems((prev) =>
      prev.map((item) => (item.key === key ? { ...item, title: value } : item))
    );
  }

  function handleRemoveItem(key) {
    if (submitting) return;
    setItems((prev) => prev.filter((item) => item.key !== key));
  }

  async function executeBatchUpload(targetItems) {
    if (targetItems.length === 0) return;

    const blankItem = targetItems.find((item) => !item.title.trim());
    if (blankItem) {
      setError('Tên tài liệu không được để trống. Vui lòng kiểm tra lại danh sách tệp.');
      return;
    }

    setSubmitting(true);
    setError('');
    setNotice('');
    setHasFinishedBatch(false);
    setProgress({ done: 0, total: targetItems.length });

    let cursor = 0;
    let batchSuccess = 0;
    let batchFailed = 0;
    const uploadedTitles = [];

    async function worker() {
      while (cursor < targetItems.length) {
        const idx = cursor;
        cursor += 1;
        const item = targetItems[idx];

        setItems((prev) =>
          prev.map((curr) =>
            curr.key === item.key ? { ...curr, status: 'uploading', error: '' } : curr
          )
        );

        try {
          const created = await onUploadFile({
            title: item.title.trim(),
            accessScope,
            file: item.file,
          });
          batchSuccess += 1;
          uploadedTitles.push(created?.title || item.title.trim());
          setItems((prev) =>
            prev.map((curr) =>
              curr.key === item.key ? { ...curr, status: 'success', error: '' } : curr
            )
          );
        } catch (err) {
          batchFailed += 1;
          setItems((prev) =>
            prev.map((curr) =>
              curr.key === item.key
                ? {
                    ...curr,
                    status: 'error',
                    error: err?.message || 'Không thể tải tài liệu lên.',
                  }
                : curr
            )
          );
        } finally {
          setProgress((prev) => ({ ...prev, done: prev.done + 1 }));
        }
      }
    }

    const workerCount = Math.min(UPLOAD_CONCURRENCY, targetItems.length);
    await Promise.all(Array.from({ length: workerCount }, () => worker()));

    setSubmitting(false);
    setHasFinishedBatch(true);

    const remainingInvalid = items.filter((item) => item.status === 'invalid').length;
    const totalUnresolved = batchFailed + remainingInvalid;

    if (onBatchComplete && (batchSuccess > 0 || totalUnresolved === 0)) {
      onBatchComplete({
        successCount: batchSuccess,
        failedCount: totalUnresolved,
        titles: uploadedTitles,
      });
    }

    if (totalUnresolved === 0 && batchSuccess > 0) {
      setAccessScope('ALL');
      setMockQuickTitle('');
      setItems([]);
      setProgress({ done: 0, total: 0 });
      setHasFinishedBatch(false);
      onClose();
      return;
    }

    if (batchFailed > 0) {
      setError(
        `Đã tải lên ${batchSuccess}/${targetItems.length} tệp. Còn ${batchFailed} tệp lỗi, bạn có thể kiểm tra lý do và bấm "Thử lại tệp lỗi".`
      );
    }
  }

  async function handleFormSubmit(e) {
    e.preventDefault();

    if (IS_MOCK_MODE && items.length === 0) {
      if (!mockQuickTitle.trim()) {
        setError('Vui lòng chọn tệp từ máy hoặc nhập tên tài liệu thử nhanh.');
        return;
      }
      setSubmitting(true);
      setError('');
      try {
        const created = await onUploadFile({
          title: mockQuickTitle.trim(),
          accessScope,
          file: null,
        });
        onBatchComplete?.({
          successCount: 1,
          failedCount: 0,
          titles: [created?.title || mockQuickTitle.trim()],
        });
        handleResetAndClose();
      } catch (err) {
        setError(err?.message || 'Không thể tải tài liệu lên.');
      } finally {
        setSubmitting(false);
      }
      return;
    }

    if (items.length === 0) {
      setError('Vui lòng chọn ít nhất 1 tệp tài liệu để tải lên hệ thống.');
      return;
    }

    const uploadable = items.filter(
      (item) => item.status === 'ready' || item.status === 'error'
    );
    if (uploadable.length === 0) {
      if (counts.invalid > 0 && counts.success > 0) {
        setError('Các tệp hợp lệ đã được tải lên. Hãy gỡ tệp không hợp lệ để đóng hoặc chọn thêm tệp mới.');
      } else if (counts.invalid > 0) {
        setError('Tất cả tệp đang chọn đều không hợp lệ. Vui lòng gỡ bỏ và chọn tệp đúng định dạng.');
      } else {
        handleResetAndClose();
      }
      return;
    }

    await executeBatchUpload(uploadable);
  }

  async function handleRetryFailed() {
    const failedItems = items.filter((item) => item.status === 'error');
    if (failedItems.length === 0) return;
    await executeBatchUpload(failedItems);
  }

  function renderItemStatusBadge(item) {
    if (item.status === 'ready') return <StatusBadge tone="neutral">Sẵn sàng</StatusBadge>;
    if (item.status === 'uploading') return <StatusBadge tone="processing">Đang tải lên...</StatusBadge>;
    if (item.status === 'success') return <StatusBadge tone="ready">Đã vào hàng đợi AI</StatusBadge>;
    if (item.status === 'invalid') return <StatusBadge tone="failed">Không hợp lệ</StatusBadge>;
    return <StatusBadge tone="failed">Lỗi tải lên</StatusBadge>;
  }

  const progressPct =
    progress.total > 0 ? Math.min(100, Math.round((progress.done / progress.total) * 100)) : 0;

  return (
    <Modal
      open={open}
      onClose={handleResetAndClose}
      title="Tải tài liệu mới"
      subtitle={`Hỗ trợ tối đa ${MAX_BATCH_FILES} tệp mỗi lần (tối đa ${MAX_FILE_SIZE_MB}MB/tệp)`}
      maxWidth="max-w-xl"
    >
      <form onSubmit={handleFormSubmit} className="flex flex-col gap-4">
        {error && (
          <div className="rounded-xl bg-rose-50 dark:bg-rose-500/15 border border-rose-200 dark:border-rose-500/30 text-rose-800 dark:text-rose-200 px-3.5 py-2.5 font-label text-label-sm">
            {error}
          </div>
        )}

        {notice && (
          <div className="rounded-xl bg-blue-50 dark:bg-blue-500/15 border border-blue-200 dark:border-blue-500/30 text-blue-900 dark:text-blue-200 px-3.5 py-2.5 font-label text-label-sm">
            {notice}
          </div>
        )}

        {/* Multi-file Dropzone + Picker */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            if (!submitting) setIsDraggingOver(true);
          }}
          onDragLeave={() => setIsDraggingOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDraggingOver(false);
            if (!submitting) {
              appendFiles(e.dataTransfer?.files);
            }
          }}
          className={`rounded-2xl border-2 border-dashed p-4 transition-all duration-state-change flex flex-col gap-3 ${
            isDraggingOver
              ? 'bg-blue-50/70 dark:bg-blue-500/15 border-blue-500'
              : 'bg-slate-50/80 dark:bg-neutral-900/60 border-slate-300 dark:border-neutral-700'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-10 h-10 rounded-xl bg-blue-50 dark:bg-blue-500/15 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0">
                <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                  upload_file
                </span>
              </div>
              <div className="flex flex-col min-w-0">
                <span className="font-label text-label-md text-slate-900 dark:text-white">
                  Kéo thả nhiều tệp vào đây hoặc chọn từ máy
                </span>
                <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400">
                  PDF, Word (.docx), TXT, Excel (.xlsx), ảnh PNG/JPG — chọn nhiều lượt được cộng dồn
                </span>
              </div>
            </div>
            <label className="inline-flex items-center shrink-0">
              <input
                ref={fileInputRef}
                id="upload-batch-files"
                name="files"
                type="file"
                multiple
                disabled={submitting || items.length >= MAX_BATCH_FILES}
                accept=".pdf,.docx,.txt,.xlsx,.png,.jpg,.jpeg"
                onChange={(e) => {
                  appendFiles(e.target.files);
                  e.target.value = '';
                }}
                className="sr-only"
              />
              <span
                className={`font-label text-label-sm px-3.5 py-2 rounded-xl border transition-colors ${
                  submitting || items.length >= MAX_BATCH_FILES
                    ? 'bg-slate-100 dark:bg-neutral-800 text-slate-400 border-slate-200 dark:border-neutral-700 cursor-not-allowed'
                    : 'bg-white dark:bg-neutral-900 text-blue-600 dark:text-blue-400 border-slate-200 dark:border-neutral-700 hover:bg-blue-50/50 dark:hover:bg-neutral-800 cursor-pointer shadow-2xs'
                }`}
              >
                + Chọn nhiều tệp ({items.length}/{MAX_BATCH_FILES})
              </span>
            </label>
          </div>
        </div>

        {/* File Queue List */}
        {items.length > 0 ? (
          <div className="flex flex-col gap-2">
            <div className="flex items-center justify-between">
              <span className="font-label text-label-md text-slate-900 dark:text-neutral-100">
                Danh sách tài liệu ({items.length} tệp)
              </span>
              {!submitting && items.some((i) => i.status !== 'success') && (
                <button
                  type="button"
                  onClick={() => setItems((prev) => prev.filter((i) => i.status === 'success'))}
                  className="font-label text-label-sm text-slate-500 hover:text-rose-600 dark:hover:text-rose-400 transition-colors"
                >
                  Xóa tệp chưa tải
                </button>
              )}
            </div>

            <ul className="max-h-60 overflow-y-auto flex flex-col gap-2 pr-1">
              {items.map((item, idx) => {
                const visual = getFileVisual(item.file.name);
                return (
                  <li
                    key={item.key}
                    className="rounded-xl border border-slate-200 dark:border-neutral-800 bg-slate-50/60 dark:bg-neutral-900/60 p-2.5 flex flex-col gap-1.5"
                  >
                    <div className="flex items-center gap-2">
                      <div
                        className={`w-8 h-8 rounded-lg ring-1 ring-inset flex items-center justify-center shrink-0 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
                      >
                        <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                          {visual.icon}
                        </span>
                      </div>
                      <input
                        id={`upload-title-${idx}`}
                        name={`uploadTitle_${idx}`}
                        type="text"
                        value={item.title}
                        disabled={submitting || item.status === 'success' || item.status === 'invalid'}
                        aria-label={`Tên tài liệu cho ${item.file.name}`}
                        onChange={(e) => handleItemTitleChange(item.key, e.target.value)}
                        placeholder="Nhập tên tài liệu..."
                        className="flex-1 min-w-0 rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-65"
                      />
                      <span className="hidden sm:inline font-mono text-[11px] text-slate-500 dark:text-neutral-400 shrink-0 tabular-nums">
                        {formatBytes(item.file.size)}
                      </span>
                      <div className="shrink-0">{renderItemStatusBadge(item)}</div>
                      <button
                        type="button"
                        disabled={submitting || item.status === 'success'}
                        aria-label={`Gỡ tệp ${item.file.name}`}
                        onClick={() => handleRemoveItem(item.key)}
                        className="w-7 h-7 rounded-lg inline-flex items-center justify-center text-slate-400 hover:bg-rose-50 dark:hover:bg-rose-500/15 hover:text-rose-600 dark:hover:text-rose-400 disabled:opacity-35 disabled:pointer-events-none transition-colors shrink-0"
                      >
                        <span className="material-symbols-outlined text-[17px]" aria-hidden="true">
                          close
                        </span>
                      </button>
                    </div>
                    {item.error && (
                      <span className="font-label text-label-sm text-rose-600 dark:text-rose-400 pl-10">
                        {item.error}
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ) : (
          IS_MOCK_MODE && (
            <label className="flex flex-col gap-1.5" htmlFor="upload-mock-quick-title">
              <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
                Hoặc nhập nhanh 1 tên tài liệu demo
              </span>
              <input
                id="upload-mock-quick-title"
                name="mockQuickTitle"
                type="text"
                value={mockQuickTitle}
                onChange={(e) => setMockQuickTitle(e.target.value)}
                placeholder="Ví dụ: Quy định tích điểm thành viên 2026.pdf"
                className="w-full rounded-xl bg-slate-50 dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-3.5 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              />
            </label>
          )
        )}

        {/* Access Scope */}
        <div className="flex flex-col gap-3">
          <label className="flex flex-col gap-1.5" htmlFor="upload-batch-scope">
            <span className="font-label text-label-md text-slate-700 dark:text-neutral-200">
              Phạm vi đơn vị / người dùng được xem
            </span>
            <select
              id="upload-batch-scope"
              name="accessScope"
              value={accessScope}
              disabled={submitting}
              onChange={(e) => setAccessScope(e.target.value)}
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3.5 pr-10 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
            >
              {ACCESS_SCOPES.map((scope) => (
                <option key={scope.value} value={scope.value}>
                  {scope.label}
                </option>
              ))}
            </select>
          </label>
          <p className="font-body text-label-sm text-slate-500 dark:text-neutral-400">
            Mẹo: Giữ nguyên tên tệp mặc định trong danh sách nếu muốn hệ thống tự cập nhật tiêu đề chính thức trích xuất từ nội dung văn bản.
          </p>
        </div>

        {/* Automatic AI Extraction & OCR Notice */}
        <div className="flex items-start gap-3 bg-blue-50/60 dark:bg-blue-500/10 border border-blue-200/70 dark:border-blue-500/25 rounded-xl p-3">
          <span
            className="material-symbols-outlined text-[20px] text-blue-600 dark:text-blue-400 mt-0.5 shrink-0"
            aria-hidden="true"
          >
            auto_awesome
          </span>
          <div className="flex flex-col gap-0.5">
            <span className="font-label text-label-md text-slate-900 dark:text-white">
              Tự động OCR, phân loại văn bản &amp; trích xuất tóm tắt AI
            </span>
            <span className="font-body text-label-sm text-slate-600 dark:text-neutral-300">
              Hệ thống tự nhận diện bản scan/dấu số đầu trang (OCR), phân loại{' '}
              <strong>Loại văn bản</strong> và tự điền <strong>Mã văn bản, Đơn vị ban hành, Ngày ban hành, Thời hạn, Người ký, Nơi nhận</strong> cùng <strong>Tóm tắt nội dung</strong>.
            </span>
          </div>
        </div>

        {/* Upload Progress Bar */}
        {(submitting || (hasFinishedBatch && progress.total > 0)) && (
          <div className="flex flex-col gap-1.5">
            <div className="flex items-center justify-between font-label text-label-sm text-slate-600 dark:text-neutral-300">
              <span>
                {submitting
                  ? `Đang tải lên ${progress.done} / ${progress.total} tệp...`
                  : `Hoàn tất lượt tải: ${counts.success} vào hàng đợi${
                      counts.failed > 0 ? `, ${counts.failed} lỗi` : ''
                    }`}
              </span>
              <span className="font-mono tabular-nums">{progressPct}%</span>
            </div>
            <div className="w-full h-2 rounded-full bg-slate-200 dark:bg-neutral-800 overflow-hidden">
              <div
                className="h-full bg-gradient-to-r from-blue-600 to-indigo-600 transition-all duration-300"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>
        )}

        <footer className="flex flex-wrap items-center justify-end gap-2.5 pt-2">
          <Button variant="secondary" onClick={handleResetAndClose} disabled={submitting}>
            {hasFinishedBatch ? 'Đóng' : 'Hủy'}
          </Button>
          {!submitting && counts.failed > 0 && (
            <Button type="button" variant="secondary" icon="refresh" onClick={handleRetryFailed}>
              Thử lại tệp lỗi ({counts.failed})
            </Button>
          )}
          <Button type="submit" variant="primary" disabled={submitting}>
            {submitting
              ? `Đang tải lên (${progress.done}/${progress.total})...`
              : counts.ready + counts.failed > 1
                ? `Lưu & cho AI học (${counts.ready + counts.failed} tệp)`
                : 'Lưu & cho AI học'}
          </Button>
        </footer>
      </form>
    </Modal>
  );
}

export default UploadDocumentModal;
