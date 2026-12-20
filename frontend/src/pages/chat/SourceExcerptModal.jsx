import React from 'react';
import { Link } from 'react-router-dom';
import Modal from '../../components/Modal.jsx';
import Button from '../../components/Button.jsx';
import { getFileVisual } from '../../utils/fileVisuals.js';

export function SourceExcerptModal({ citation, onClose, canViewDocument }) {
  const visual = getFileVisual(citation?.docTitle || '');

  return (
    <Modal
      open={Boolean(citation)}
      onClose={onClose}
      title={citation?.docTitle || 'Nguồn tham khảo'}
      subtitle={citation?.location}
      maxWidth="max-w-xl"
      footer={
        <>
          {canViewDocument && citation?.docId && (
            <Link
              to={`/documents/${citation.docId}`}
              onClick={onClose}
              className="inline-flex items-center gap-2 px-4 py-2 min-h-[40px] rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 text-slate-700 dark:text-slate-200 hover:bg-slate-50 dark:hover:bg-slate-800 font-label text-label-lg transition-colors"
            >
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                open_in_new
              </span>
              <span>Mở tài liệu gốc</span>
            </Link>
          )}
          <Button variant="primary" onClick={onClose}>
            Đã hiểu
          </Button>
        </>
      }
    >
      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2.5">
          <div
            className={`w-8 h-8 rounded-lg ring-1 ring-inset flex items-center justify-center shrink-0 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
          >
            <span className="material-symbols-outlined text-[17px]" aria-hidden="true">
              {visual.icon}
            </span>
          </div>
          <span className="font-label text-label-sm text-slate-500 dark:text-slate-400">
            Nguyên văn đoạn trích được đối chiếu từ kho tài liệu
          </span>
        </div>

        <blockquote className="bg-slate-50 dark:bg-slate-900/70 border border-slate-200/90 dark:border-slate-800 border-l-4 border-l-blue-600 dark:border-l-blue-500 rounded-xl p-4">
          <p className="font-body text-body-lg text-slate-800 dark:text-slate-200 whitespace-pre-line text-pretty leading-relaxed">
            {citation?.excerpt}
          </p>
        </blockquote>
      </div>
    </Modal>
  );
}

export default SourceExcerptModal;
