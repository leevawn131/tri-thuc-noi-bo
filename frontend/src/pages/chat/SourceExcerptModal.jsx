import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Modal from '../../components/Modal.jsx';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import { documentService } from '../../services/documentService.js';
import { getFileVisual } from '../../utils/fileVisuals.js';

const SOURCE_KIND_LABELS = {
  EXTRACTED_TEXT: 'Văn bản gốc',
  OCR_TEXT: 'Nhận dạng OCR',
  HUMAN_APPROVED: 'Đã duyệt thủ công',
  TABLE_ROW: 'Bảng dữ liệu Excel',
  METADATA: 'Hồ sơ văn bản',
  AI_SUMMARY: 'Tóm tắt AI (phụ trợ)',
  LEGACY_UNKNOWN: 'Nguồn cũ chưa phân loại',
};

export function SourceExcerptModal({ citation, onClose, canViewDocument }) {
  const [liveExcerpt, setLiveExcerpt] = useState(null);
  const [excerptError, setExcerptError] = useState('');

  useEffect(() => {
    setLiveExcerpt(null);
    setExcerptError('');
    if (!citation || IS_MOCK_MODE || citation.redacted || !citation.docId) return undefined;
    let active = true;
    documentService
      .getDocumentExcerpt(citation.docId, {
        sectionId: citation.stableSectionId || citation.sectionId,
        location: citation.location,
        contentHash: citation.contentHash,
        expectedVersion: citation.documentVersion,
      })
      .then((res) => {
        if (active && res) setLiveExcerpt(res);
      })
      .catch((err) => {
        if (active) setExcerptError(err.message || '');
      });
    return () => {
      active = false;
    };
  }, [citation]);

  const visual = getFileVisual(citation?.docTitle || '');
  const displayExcerpt = liveExcerpt?.content || citation?.excerpt || '';
  const displayKind = liveExcerpt?.sourceKind || citation?.sourceKind || 'LEGACY_UNKNOWN';
  const displayVersion = liveExcerpt?.documentVersion || citation?.documentVersion || 1;
  const displayLoc = liveExcerpt?.location || citation?.location || '';
  const sheetInfo =
    liveExcerpt?.sheetName || citation?.sheetName
      ? `Sheet: ${liveExcerpt?.sheetName || citation?.sheetName}${
          (liveExcerpt?.rowStart ?? citation?.rowStart) != null
            ? ` · Dòng ${liveExcerpt?.rowStart ?? citation?.rowStart}${
                (liveExcerpt?.rowEnd ?? citation?.rowEnd) != null &&
                (liveExcerpt?.rowEnd ?? citation?.rowEnd) !==
                  (liveExcerpt?.rowStart ?? citation?.rowStart)
                  ? `–${liveExcerpt?.rowEnd ?? citation?.rowEnd}`
                  : ''
              }`
            : ''
        }`
      : '';

  return (
    <Modal
      open={Boolean(citation)}
      onClose={onClose}
      title={citation?.docTitle || 'Nguồn tham khảo'}
      subtitle={displayLoc}
      maxWidth="max-w-xl"
      footer={
        <>
          {canViewDocument && citation?.docId && !citation?.redacted && (
            <Link
              to={`/documents/${citation.docId}`}
              onClick={onClose}
              className="inline-flex items-center gap-2 px-4 py-2 min-h-[40px] rounded-xl border border-slate-200 dark:border-neutral-700 bg-white dark:bg-neutral-900 text-slate-700 dark:text-neutral-200 hover:bg-slate-50 dark:hover:bg-neutral-800 font-label text-label-lg transition-colors"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                open_in_new
              </span>
              <span>Mở trang quản lý</span>
            </Link>
          )}
          <Button variant="primary" onClick={onClose}>
            Đã hiểu
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <div
            className={`w-8 h-8 rounded-lg ring-1 ring-inset flex items-center justify-center shrink-0 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
          >
            <span className="material-symbols-outlined text-[17px]" aria-hidden="true">
              {visual.icon}
            </span>
          </div>
          <StatusBadge tone="neutral" icon={null}>
            {SOURCE_KIND_LABELS[displayKind] || displayKind}
          </StatusBadge>
          <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-100 dark:bg-neutral-800 text-slate-600 dark:text-neutral-300">
            v{displayVersion}
          </span>
          {(liveExcerpt?.documentCode || citation?.documentCode) && (
            <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300">
              {liveExcerpt?.documentCode || citation?.documentCode}
            </span>
          )}
          {liveExcerpt?.versionMismatch && (
            <StatusBadge tone="processing" icon="history">
              Bản gốc lúc trả lời v{displayVersion} · Hiện hành v{liveExcerpt.activeDocumentVersion}
            </StatusBadge>
          )}
          {sheetInfo && (
            <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-emerald-50 dark:bg-emerald-500/15 text-emerald-700 dark:text-emerald-300">
              {sheetInfo}
            </span>
          )}
        </div>

        {excerptError ? (
          <div className="rounded-xl bg-rose-50 dark:bg-rose-500/15 border border-rose-200 dark:border-rose-500/30 p-4 text-rose-800 dark:text-rose-200 font-body text-body-md">
            Không thể mở nguyên văn hiện tại: {excerptError}
          </div>
        ) : (
          <blockquote className="bg-slate-50 dark:bg-neutral-900/70 border border-slate-200/90 dark:border-neutral-800 border-l-4 border-l-blue-600 dark:border-l-blue-500 rounded-xl p-4">
            <p className="font-body text-body-lg text-slate-800 dark:text-neutral-200 whitespace-pre-line text-pretty leading-relaxed">
              {displayExcerpt}
            </p>
          </blockquote>
        )}
        <p className="font-body text-label-sm text-slate-500 dark:text-neutral-400">
          Chế độ xem chỉ đọc đúng đoạn trích được cấp quyền (không mở tệp gốc hay nhật ký quản trị).
        </p>
      </div>
    </Modal>
  );
}

export default SourceExcerptModal;
