import React, { useEffect, useMemo, useRef, useState } from 'react';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import { getSafeSectionDisplayTitle } from '../../utils/documentMetadata.js';

const SOURCE_KIND_LABELS = {
  EXTRACTED_TEXT: 'Văn bản gốc',
  OCR_TEXT: 'Nhận dạng OCR',
  HUMAN_APPROVED: 'Đã sửa & duyệt',
  TABLE_ROW: 'Bảng dữ liệu',
  METADATA: 'Hồ sơ',
  AI_SUMMARY: 'Tóm tắt AI',
};

function parseSafeTable(content) {
  const lines = String(content || '')
    .split('\n')
    .map((ln) => ln.trim())
    .filter(Boolean);
  const pipeLines = lines.filter((ln) => ln.includes('|'));
  if (pipeLines.length < 2) return null;

  const headerLine = lines.find((ln) => ln.startsWith('Cột dữ liệu:') || ln.includes('|'));
  const headerIdx = lines.indexOf(headerLine);
  const cleanHeader = headerLine
    .replace(/^Cột dữ liệu:\s*/i, '')
    .split('|')
    .map((c) => c.trim());
  if (cleanHeader.length < 2) return null;

  const rows = lines
    .slice(headerIdx + 1)
    .filter((ln) => ln.includes('|'))
    .map((ln) =>
      ln
        .replace(/^\[Dòng\s+\d+\]\s*/i, '')
        .split('|')
        .map((c) => c.trim())
    );
  if (rows.length === 0) return null;
  return { headers: cleanHeader, rows };
}

export function SectionReaderModal({
  open,
  section,
  sectionIndex,
  totalFiltered,
  canEdit,
  saving,
  hasPrev,
  hasNext,
  startInEditMode = false,
  onClose,
  onPrev,
  onNext,
  onSaveSection,
  onSaveDisplayHeading,
  onDeleteSection,
  onViewSource,
  returnFocusRef,
}) {
  const dialogRef = useRef(null);
  const closeBtnRef = useRef(null);
  const [editMode, setEditMode] = useState(false);
  const [draftDisplayHeading, setDraftDisplayHeading] = useState('');
  const [draftHeading, setDraftHeading] = useState('');
  const [draftContent, setDraftContent] = useState('');
  const [localError, setLocalError] = useState('');
  const [confirmDiscardAction, setConfirmDiscardAction] = useState(null);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);

  const sectionKey = section?.stableSectionId || section?.id || '';

  useEffect(() => {
    if (!open || !section) return;
    setEditMode(Boolean(startInEditMode && canEdit));
    setDraftDisplayHeading(section.displayHeading || '');
    setDraftHeading(section.heading || '');
    setDraftContent(section.content || '');
    setLocalError('');
    setConfirmDiscardAction(null);
    setConfirmDeleteOpen(false);
  }, [open, sectionKey, startInEditMode, canEdit]); // eslint-disable-line react-hooks/exhaustive-deps

  // Lock body scroll & focus management + restore focus to exact card on close
  useEffect(() => {
    if (!open) return undefined;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const focusTimer = window.setTimeout(() => {
      closeBtnRef.current?.focus();
    }, 10);

    function handleKeyDown(e) {
      if (e.key === 'Escape') {
        e.preventDefault();
        attemptTransition(onClose);
        return;
      }
      if (e.key === 'Tab' && dialogRef.current) {
        const focusables = dialogRef.current.querySelectorAll(
          'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
        );
        if (!focusables.length) return;
        const first = focusables[0];
        const last = focusables[focusables.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    }

    const focusTarget = returnFocusRef?.current;
    document.addEventListener('keydown', handleKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.body.style.overflow = prevOverflow;
      document.removeEventListener('keydown', handleKeyDown);
      if (focusTarget && typeof focusTarget.focus === 'function') {
        window.setTimeout(() => {
          focusTarget.focus();
        }, 10);
      }
    };
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const isDirty = useMemo(() => {
    if (!section || !editMode) return false;
    return (
      draftDisplayHeading !== (section.displayHeading || '') ||
      draftHeading !== (section.heading || '') ||
      draftContent !== (section.content || '')
    );
  }, [section, editMode, draftDisplayHeading, draftHeading, draftContent]);

  const onlyDisplayHeadingChanged = useMemo(() => {
    if (!section || !editMode) return false;
    return (
      draftDisplayHeading !== (section.displayHeading || '') &&
      draftHeading === (section.heading || '') &&
      draftContent === (section.content || '')
    );
  }, [section, editMode, draftDisplayHeading, draftHeading, draftContent]);

  const parsedTable = useMemo(() => parseSafeTable(section?.content), [section?.content]);

  if (!open || !section) return null;

  const displayTitle = getSafeSectionDisplayTitle(section, sectionIndex);
  const srcLabel = SOURCE_KIND_LABELS[section.sourceKind] || section.sourceKind || 'Văn bản gốc';

  function attemptTransition(fn) {
    if (isDirty) {
      setConfirmDiscardAction(() => fn);
      return;
    }
    fn();
  }

  async function handleSave() {
    setLocalError('');
    if (!draftHeading.trim()) {
      setLocalError('Tiêu đề gốc của mục không được để trống.');
      return;
    }
    try {
      if (onlyDisplayHeadingChanged && !section.isNewDraft && onSaveDisplayHeading) {
        await onSaveDisplayHeading(section, draftDisplayHeading.trim() || null);
      } else {
        await onSaveSection(section, {
          displayHeading: draftDisplayHeading.trim() || null,
          heading: draftHeading.trim(),
          content: draftContent,
        });
      }
      setEditMode(false);
    } catch (err) {
      setLocalError(err.message || 'Không thể lưu mục lên máy chủ. Bản nháp vẫn được giữ nguyên.');
    }
  }

  async function handleConfirmDelete() {
    setLocalError('');
    try {
      await onDeleteSection(section);
      setConfirmDeleteOpen(false);
    } catch (err) {
      setLocalError(err.message || 'Không thể xóa mục này.');
      setConfirmDeleteOpen(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="section-reader-title"
    >
      <div
        className="fixed inset-0 bg-slate-950/60 backdrop-blur-sm animate-fade-in"
        onClick={() => attemptTransition(onClose)}
        aria-hidden="true"
      />
      <div
        ref={dialogRef}
        className="relative z-10 w-full h-[100dvh] sm:h-[82dvh] sm:max-h-[85dvh] sm:max-w-4xl bg-white dark:bg-[#121212] border-0 sm:border sm:border-slate-200 dark:sm:border-neutral-800 sm:rounded-2xl shadow-modal flex flex-col overflow-hidden"
      >
        {/* Header */}
        <header className="shrink-0 px-4 sm:px-6 py-4 border-b border-slate-200/80 dark:border-neutral-800 flex items-start justify-between gap-3">
          <div className="flex flex-col gap-1.5 min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-100 dark:bg-neutral-800 text-slate-600 dark:text-neutral-300">
                Mục {sectionIndex + 1}/{totalFiltered}
              </span>
              <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300">
                {section.location}
              </span>
              <StatusBadge tone="neutral" icon={null}>
                {srcLabel}
              </StatusBadge>
              {section.manuallyEdited && (
                <StatusBadge tone="ready" icon={null}>
                  Đã sửa tay
                </StatusBadge>
              )}
              {isDirty && (
                <StatusBadge tone="processing" icon={null}>
                  Bản nháp chưa lưu
                </StatusBadge>
              )}
            </div>
            <h2
              id="section-reader-title"
              className="font-title text-title-lg text-slate-900 dark:text-white break-words leading-snug"
            >
              {displayTitle}
            </h2>
          </div>

          <button
            ref={closeBtnRef}
            type="button"
            onClick={() => attemptTransition(onClose)}
            aria-label="Đóng cửa sổ đọc mục"
            className="w-9 h-9 rounded-xl inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-slate-100 dark:hover:bg-neutral-800 shrink-0"
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
              close
            </span>
          </button>
        </header>

        {/* Scrollable Reader / Editor Body */}
        <div className="flex-1 min-h-0 overflow-y-auto overscroll-contain px-4 sm:px-6 py-5">
          {localError && (
            <div className="mb-4 rounded-xl bg-rose-50 dark:bg-rose-500/15 border border-rose-200 dark:border-rose-500/30 p-3 text-rose-800 dark:text-rose-200 font-body text-body-md">
              {localError}
            </div>
          )}

          {confirmDiscardAction && (
            <div className="mb-4 rounded-xl bg-amber-50 dark:bg-amber-500/15 border border-amber-200 dark:border-amber-500/30 p-3.5 flex flex-wrap items-center justify-between gap-3">
              <span className="font-body text-body-md text-amber-900 dark:text-amber-200">
                Bạn đang có bản nháp chưa lưu lên máy chủ. Bỏ thay đổi và tiếp tục?
              </span>
              <div className="flex items-center gap-2 shrink-0">
                <Button size="sm" variant="secondary" onClick={() => setConfirmDiscardAction(null)}>
                  Ở lại sửa tiếp
                </Button>
                <Button
                  size="sm"
                  variant="danger"
                  onClick={() => {
                    const fn = confirmDiscardAction;
                    setConfirmDiscardAction(null);
                    setEditMode(false);
                    fn();
                  }}
                >
                  Bỏ bản nháp
                </Button>
              </div>
            </div>
          )}

          {confirmDeleteOpen && (
            <div className="mb-4 rounded-xl bg-rose-50 dark:bg-rose-500/15 border border-rose-200 dark:border-rose-500/30 p-3.5 flex flex-wrap items-center justify-between gap-3">
              <span className="font-body text-body-md text-rose-900 dark:text-rose-200">
                Xác nhận xóa vĩnh viễn mục này khỏi tài liệu và cập nhật lại chỉ mục AI?
              </span>
              <div className="flex items-center gap-2 shrink-0">
                <Button size="sm" variant="secondary" onClick={() => setConfirmDeleteOpen(false)}>
                  Hủy
                </Button>
                <Button size="sm" variant="danger" onClick={handleConfirmDelete} disabled={saving}>
                  Xóa mục này
                </Button>
              </div>
            </div>
          )}

          {!editMode ? (
            <div className="flex flex-col gap-4 max-w-prose">
              {section.heading && section.heading !== displayTitle && (
                <p className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Tiêu đề gốc lưu nguồn: <span className="font-mono">{section.heading}</span>
                </p>
              )}

              {parsedTable ? (
                <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-neutral-800">
                  <table className="min-w-full text-left font-body text-body-md">
                    <thead className="bg-slate-50 dark:bg-neutral-900/80 border-b border-slate-200 dark:border-neutral-800">
                      <tr>
                        {parsedTable.headers.map((h, i) => (
                          <th
                            key={i}
                            className="px-3 py-2 font-label text-label-sm text-slate-700 dark:text-neutral-200 whitespace-nowrap"
                          >
                            {h}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-neutral-800">
                      {parsedTable.rows.map((row, rIdx) => (
                        <tr key={rIdx} className="hover:bg-slate-50/70 dark:hover:bg-neutral-900/40">
                          {row.map((cell, cIdx) => (
                            <td
                              key={cIdx}
                              className="px-3 py-2 text-slate-800 dark:text-neutral-200 align-top"
                            >
                              {cell}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <div className="font-body text-[15.5px] leading-[1.78] text-slate-800 dark:text-neutral-100 whitespace-pre-wrap break-words">
                  {section.content || 'Chưa có nội dung trong mục này.'}
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-col gap-4">
              <label className="flex flex-col gap-1.5" htmlFor="reader-display-heading">
                <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                  Nhãn hiển thị (chỉ giao diện — không kích hoạt tạo lại vector)
                </span>
                <input
                  id="reader-display-heading"
                  type="text"
                  value={draftDisplayHeading}
                  onChange={(e) => setDraftDisplayHeading(e.target.value)}
                  placeholder={displayTitle}
                  className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                />
              </label>

              <label className="flex flex-col gap-1.5" htmlFor="reader-raw-heading">
                <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                  Tiêu đề mục (lưu vào nội dung tìm kiếm &amp; trích dẫn)
                </span>
                <input
                  id="reader-raw-heading"
                  type="text"
                  value={draftHeading}
                  onChange={(e) => setDraftHeading(e.target.value)}
                  className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2 font-title text-title-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                />
              </label>

              <label className="flex flex-col gap-1.5" htmlFor="reader-section-content">
                <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                  Nội dung nguyên văn
                </span>
                <textarea
                  id="reader-section-content"
                  rows={14}
                  value={draftContent}
                  onChange={(e) => setDraftContent(e.target.value)}
                  className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-3 font-body text-[15px] leading-relaxed text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                />
              </label>
              <p className="font-body text-[12px] text-slate-500 dark:text-neutral-400">
                {onlyDisplayHeadingChanged && !section.isNewDraft
                  ? 'Chỉ thay đổi nhãn hiển thị: hệ thống cập nhật giao diện ngay mà không tăng phiên bản và không tính lại embedding.'
                  : 'Thay đổi tiêu đề gốc hoặc nội dung sẽ chỉ lưu đúng mục này lên máy chủ và giữ nguyên loại nguồn của mọi mục khác.'}
              </p>
            </div>
          )}
        </div>

        {/* Footer Navigation & Actions */}
        <footer className="shrink-0 px-4 sm:px-6 py-3 border-t border-slate-200/80 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-950/60 flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              size="sm"
              icon="chevron_left"
              disabled={!hasPrev}
              onClick={() => attemptTransition(onPrev)}
            >
              Mục trước
            </Button>
            <Button
              variant="secondary"
              size="sm"
              icon="chevron_right"
              disabled={!hasNext}
              onClick={() => attemptTransition(onNext)}
            >
              Mục sau
            </Button>
            {onViewSource && !section.isNewDraft && (
              <Button
                variant="subtle"
                size="sm"
                icon="format_quote"
                onClick={() => onViewSource(section)}
              >
                <span className="hidden sm:inline">Xem nguồn gốc</span>
              </Button>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {editMode ? (
              <>
                {!section.isNewDraft && (
                  <Button
                    variant="danger"
                    size="sm"
                    icon="delete_outline"
                    disabled={saving}
                    onClick={() => setConfirmDeleteOpen(true)}
                  >
                    Xóa mục
                  </Button>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={saving}
                  onClick={() => {
                    if (section.isNewDraft) {
                      attemptTransition(onClose);
                    } else {
                      setDraftDisplayHeading(section.displayHeading || '');
                      setDraftHeading(section.heading || '');
                      setDraftContent(section.content || '');
                      setEditMode(false);
                      setLocalError('');
                    }
                  }}
                >
                  Hủy
                </Button>
                <Button
                  variant="primary"
                  size="sm"
                  icon="save"
                  disabled={saving || (!isDirty && !section.isNewDraft)}
                  onClick={handleSave}
                >
                  {saving
                    ? 'Đang lưu...'
                    : onlyDisplayHeadingChanged && !section.isNewDraft
                      ? 'Lưu nhãn hiển thị'
                      : 'Lưu mục lên máy chủ'}
                </Button>
              </>
            ) : (
              canEdit && (
                <Button
                  variant="primary"
                  size="sm"
                  icon="edit"
                  onClick={() => setEditMode(true)}
                >
                  Chỉnh sửa
                </Button>
              )
            )}
          </div>
        </footer>
      </div>
    </div>
  );
}

export default SectionReaderModal;
