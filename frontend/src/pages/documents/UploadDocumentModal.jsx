import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import Modal from '../../components/Modal.jsx';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import { ACCESS_SCOPES, DOCUMENT_CATEGORIES } from '../../services/mockData.js';
import { IS_MOCK_MODE } from '../../services/apiClient.js';

const MAX_FILE_SIZE_BYTES = 25 * 1024 * 1024; // 25MB
const MAX_BATCH_FILES = 20;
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
    return 'Dung lượng tệp vượt quá giới hạn 25MB.';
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
  const [category, setCategory] = useState(DOCUMENT_CATEGORIES[0]);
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
      messages.push(`Tối đa ${MAX_BATCH_FILES} tệp mỗi lần tải (đã bỏ qua ${overflowCount} tệp vượt giới hạn).`);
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
    setCategory(DOCUMENT_CATEGORIES[0]);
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
            category,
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
      setCategory(DOCUMENT_CATEGORIES[0]);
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
          category,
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
      subtitle={`Hỗ trợ tối đa ${MAX_BATCH_FILES} tệp mỗi lần (tối đa 25MB/tệp)`}
      maxWidth="max-w-xl"
    >
      <form onSubmit={handleFormSubmit} className="flex flex-col gap-gutter-md">
        {error && (
          <div className="rounded bg-light-error-container text-light-on-error-container px-gutter-md py-gutter-sm font-label text-label-sm">
            {error}
          </div>
        )}

        {notice && (
          <div className="rounded bg-light-surface-container text-light-on-surface-variant px-gutter-md py-gutter-sm font-label text-label-sm">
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
          className={`rounded-md border-2 border-dashed p-gutter-md transition-colors duration-state-change flex flex-col gap-gutter-sm ${
            isDraggingOver
              ? 'bg-light-surface-container border-light-primary'
              : 'bg-light-surface-container-low border-light-outline-variant'
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
            <div className="flex items-center gap-gutter-sm">
              <span className="material-symbols-outlined text-[22px] text-light-primary" aria-hidden="true">
                upload_file
              </span>
              <div className="flex flex-col">
                <span className="font-label text-label-md text-light-on-surface">
                  Kéo thả nhiều tệp vào đây hoặc chọn từ máy
                </span>
                <span className="font-body text-label-sm text-light-outline">
                  PDF, Word (.docx), TXT, Excel (.xlsx), ảnh PNG/JPG — chọn nhiều lượt được cộng dồn
                </span>
              </div>
            </div>
            <label className="inline-flex items-center">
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
                className={`font-label text-label-sm px-3 py-1.5 rounded border transition-colors ${
                  submitting || items.length >= MAX_BATCH_FILES
                    ? 'bg-light-surface-container text-light-outline border-light-outline-variant cursor-not-allowed'
                    : 'bg-light-surface-container-lowest text-light-primary border-light-outline-variant hover:bg-light-surface-container cursor-pointer'
                }`}
              >
                + Chọn nhiều tệp ({items.length}/{MAX_BATCH_FILES})
              </span>
            </label>
          </div>
        </div>

        {/* File Queue List */}
        {items.length > 0 ? (
          <div className="flex flex-col gap-gutter-xs">
            <div className="flex items-center justify-between">
              <span className="font-label text-label-md text-light-on-surface">
                Danh sách tài liệu ({items.length} tệp)
              </span>
              {!submitting && items.some((i) => i.status !== 'success') && (
                <button
                  type="button"
                  onClick={() => setItems((prev) => prev.filter((i) => i.status === 'success'))}
                  className="font-label text-label-sm text-light-outline hover:text-light-error transition-colors"
                >
                  Xóa tệp chưa tải
                </button>
              )}
            </div>

            <ul className="max-h-64 overflow-y-auto flex flex-col gap-gutter-xs pr-1">
              {items.map((item, idx) => (
                <li
                  key={item.key}
                  className="rounded border border-light-outline-variant bg-light-surface-container-lowest p-gutter-sm flex flex-col gap-1.5"
                >
                  <div className="flex items-center gap-gutter-sm">
                    <input
                      id={`upload-title-${idx}`}
                      name={`uploadTitle_${idx}`}
                      type="text"
                      value={item.title}
                      disabled={submitting || item.status === 'success' || item.status === 'invalid'}
                      aria-label={`Tên tài liệu cho ${item.file.name}`}
                      onChange={(e) => handleItemTitleChange(item.key, e.target.value)}
                      placeholder="Nhập tên tài liệu..."
                      className="flex-1 min-w-0 rounded bg-light-surface-container-low border border-light-outline-variant px-2.5 py-1 font-body text-body-md text-light-on-surface focus:bg-light-surface-container-lowest focus:border-light-primary focus:outline-none disabled:opacity-70"
                    />
                    <span className="font-mono text-mono-sm text-light-outline shrink-0 tabular-nums">
                      {formatBytes(item.file.size)}
                    </span>
                    <div className="shrink-0">{renderItemStatusBadge(item)}</div>
                    <button
                      type="button"
                      disabled={submitting || item.status === 'success'}
                      aria-label={`Gỡ tệp ${item.file.name}`}
                      onClick={() => handleRemoveItem(item.key)}
                      className="w-7 h-7 rounded inline-flex items-center justify-center text-light-outline hover:bg-light-error-container hover:text-light-on-error-container disabled:opacity-35 disabled:pointer-events-none transition-colors shrink-0"
                    >
                      <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                        close
                      </span>
                    </button>
                  </div>
                  {item.error && (
                    <span className="font-label text-label-sm text-light-error">
                      {item.error}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          </div>
        ) : (
          IS_MOCK_MODE && (
            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-light-on-surface">
                Hoặc nhập nhanh 1 tên tài liệu demo
              </span>
              <input
                id="upload-mock-quick-title"
                name="mockQuickTitle"
                type="text"
                value={mockQuickTitle}
                onChange={(e) => setMockQuickTitle(e.target.value)}
                placeholder="Ví dụ: Quy định tích điểm thành viên 2026.pdf"
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              />
            </label>
          )
        )}

        {/* Batch Metadata (Category & AccessScope) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-md text-light-on-surface">
              Danh mục áp dụng chung
            </span>
            <select
              id="upload-batch-category"
              name="category"
              value={category}
              disabled={submitting}
              onChange={(e) => setCategory(e.target.value)}
              className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none disabled:opacity-60"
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
              id="upload-batch-scope"
              name="accessScope"
              value={accessScope}
              disabled={submitting}
              onChange={(e) => setAccessScope(e.target.value)}
              className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none disabled:opacity-60"
            >
              {ACCESS_SCOPES.map((scope) => (
                <option key={scope.value} value={scope.value}>
                  {scope.label}
                </option>
              ))}
            </select>
          </label>
        </div>

        {/* Automatic OCR Notice (replaces manual OCR checkbox) */}
        <div className="flex items-start gap-gutter-sm bg-light-surface-container-low border border-light-outline-variant/60 rounded p-gutter-sm">
          <span className="material-symbols-outlined text-[20px] text-light-primary mt-0.5 shrink-0" aria-hidden="true">
            document_scanner
          </span>
          <div className="flex flex-col">
            <span className="font-label text-label-md text-light-on-surface">
              Tự động nhận diện bản scan &amp; OCR thông minh
            </span>
            <span className="font-body text-label-sm text-light-outline">
              Hệ thống tự động nhận diện ảnh chụp và các trang PDF bản scan hoặc lỗi font để chạy OCR khi cần.
            </span>
          </div>
        </div>

        {/* Upload Progress Bar */}
        {(submitting || (hasFinishedBatch && progress.total > 0)) && (
          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between font-label text-label-sm text-light-on-surface-variant">
              <span>
                {submitting
                  ? `Đang tải lên ${progress.done} / ${progress.total} tệp...`
                  : `Hoàn tất lượt tải: ${counts.success} vào hàng đợi${counts.failed > 0 ? `, ${counts.failed} lỗi` : ''}`}
              </span>
              <span className="tabular-nums">{progressPct}%</span>
            </div>
            <div className="w-full h-2 rounded-full bg-light-surface-container overflow-hidden">
              <div
                className="h-full bg-light-primary transition-all duration-300"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>
        )}

        <footer className="flex flex-wrap items-center justify-end gap-gutter-sm pt-gutter-sm">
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
