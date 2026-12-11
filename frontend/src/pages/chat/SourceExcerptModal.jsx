import React from 'react';
import { Link } from 'react-router-dom';
import Modal from '../../components/Modal.jsx';
import Button from '../../components/Button.jsx';

export function SourceExcerptModal({ citation, onClose, canViewDocument }) {
  return (
    <Modal
      open={Boolean(citation)}
      onClose={onClose}
      title={citation?.docTitle || 'Nguồn tham khảo'}
      subtitle={citation?.location}
      footer={
        <>
          {canViewDocument && citation?.docId && (
            <Link
              to={`/documents/${citation.docId}`}
              onClick={onClose}
              className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded border border-light-outline-variant text-light-on-surface hover:bg-light-surface-container-low font-label text-label-lg transition-colors duration-state-change"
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
      <div className="bg-light-surface-container-low border border-light-outline-variant rounded p-gutter-md">
        <p className="font-body text-body-lg text-light-on-surface text-pretty">
          {citation?.excerpt}
        </p>
      </div>
    </Modal>
  );
}

export default SourceExcerptModal;
