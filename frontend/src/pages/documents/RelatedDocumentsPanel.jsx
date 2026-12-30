import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import {
  formatDateVN,
  getRelationApprovalMeta,
  getRelationResolutionMeta,
  RELATION_TYPE_META,
} from '../../utils/documentMetadata.js';

function RelationCard({ rel, direction, canManage, busyId, onAction }) {
  const typeMeta = RELATION_TYPE_META[rel.relationType] || { label: rel.relationType, tone: 'neutral' };
  const approvalMeta = getRelationApprovalMeta(rel.approvalStatus);
  const resMeta = getRelationResolutionMeta(rel.resolutionStatus);
  const linkedDocId = direction === 'outgoing' ? rel.targetDocumentId : rel.sourceDocumentId;
  const linkedCode =
    direction === 'outgoing'
      ? rel.targetDocumentCode || rel.targetRawCode || 'Chưa rõ mã'
      : rel.sourceDocumentCode || 'Không mã';
  const linkedTitle =
    direction === 'outgoing'
      ? rel.targetTitle || (rel.targetRawCode ? `Tham chiếu ${rel.targetRawCode}` : 'Đích chưa xác định')
      : rel.sourceTitle || 'Văn bản liên quan';

  return (
    <div className="rounded-xl border border-slate-200/90 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/60 p-3 flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <StatusBadge tone={typeMeta.tone} icon={null}>
          {typeMeta.label}
        </StatusBadge>
        <StatusBadge tone={approvalMeta.tone} icon={null}>
          {approvalMeta.label}
        </StatusBadge>
        <StatusBadge tone={resMeta.tone} icon={null}>
          {resMeta.label}
        </StatusBadge>
      </div>

      <div className="flex flex-col gap-0.5 min-w-0">
        {linkedDocId ? (
          <Link
            to={`/documents/${linkedDocId}`}
            className="font-label text-label-md text-blue-700 dark:text-blue-400 hover:underline break-words"
          >
            <span className="font-mono mr-1.5">{linkedCode}</span>
            {linkedTitle}
          </Link>
        ) : (
          <span className="font-label text-label-md text-slate-800 dark:text-neutral-200 break-words">
            <span className="font-mono mr-1.5">{linkedCode}</span>
            {linkedTitle}
          </span>
        )}
        <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 font-body text-[11px] text-slate-500 dark:text-neutral-400">
          {rel.targetClausePath && <span>Phạm vi: {rel.targetClausePath}</span>}
          {rel.effectiveFrom && <span>Áp dụng: {formatDateVN(rel.effectiveFrom)}</span>}
        </div>
      </div>

      {rel.evidenceExcerpt && (
        <p className="font-body text-[12px] text-slate-600 dark:text-neutral-300 border-l-2 border-slate-300 dark:border-neutral-700 pl-2.5 line-clamp-3">
          “{rel.evidenceExcerpt}”
        </p>
      )}

      {canManage && rel.approvalStatus !== 'APPROVED' && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <Button
            size="sm"
            variant="secondary"
            icon="check"
            disabled={busyId === rel.id}
            onClick={() => onAction(rel.id, 'approve')}
          >
            Xác nhận
          </Button>
          {rel.approvalStatus !== 'REJECTED' && (
            <Button
              size="sm"
              variant="subtle"
              icon="close"
              disabled={busyId === rel.id}
              onClick={() => onAction(rel.id, 'reject')}
            >
              Từ chối
            </Button>
          )}
        </div>
      )}
    </div>
  );
}

export function RelatedDocumentsPanel({
  relations,
  loading,
  canManage,
  onCreateRelation,
  onUpdateRelation,
}) {
  const [adding, setAdding] = useState(false);
  const [targetRawCode, setTargetRawCode] = useState('');
  const [targetClausePath, setTargetClausePath] = useState('');
  const [relationType, setRelationType] = useState('BASIS');
  const [evidenceExcerpt, setEvidenceExcerpt] = useState('');
  const [formError, setFormError] = useState('');
  const [busyId, setBusyId] = useState(null);

  const outgoing = relations?.outgoing || [];
  const incoming = relations?.incoming || [];

  async function handleAction(relId, action) {
    setBusyId(relId);
    try {
      await onUpdateRelation(relId, { action });
    } finally {
      setBusyId(null);
    }
  }

  async function handleAddSubmit(e) {
    e.preventDefault();
    setFormError('');
    if (!targetRawCode.trim() || !evidenceExcerpt.trim()) {
      setFormError('Vui lòng nhập mã văn bản đích và đoạn trích bằng chứng.');
      return;
    }
    setBusyId('new');
    try {
      await onCreateRelation({
        targetRawCode: targetRawCode.trim(),
        targetClausePath: targetClausePath.trim() || null,
        targetScope: targetClausePath.trim() ? 'CLAUSE' : 'DOCUMENT',
        relationType,
        evidenceExcerpt: evidenceExcerpt.trim(),
        approveImmediately: false,
      });
      setTargetRawCode('');
      setTargetClausePath('');
      setEvidenceExcerpt('');
      setAdding(false);
    } catch (err) {
      setFormError(err.message || 'Không thể thêm quan hệ.');
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="pt-3 border-t border-slate-100 dark:border-neutral-800 flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-title text-title-md text-slate-900 dark:text-white">
          Văn bản liên quan
        </h3>
        {canManage && (
          <Button
            size="sm"
            variant="subtle"
            icon={adding ? 'close' : 'add_link'}
            onClick={() => setAdding((v) => !v)}
          >
            {adding ? 'Đóng' : 'Thêm liên kết'}
          </Button>
        )}
      </div>

      {adding && (
        <form
          onSubmit={handleAddSubmit}
          className="rounded-xl border border-blue-200 dark:border-blue-500/30 bg-blue-50/40 dark:bg-blue-500/10 p-3 flex flex-col gap-2"
        >
          <select
            value={relationType}
            onChange={(e) => setRelationType(e.target.value)}
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-label-sm"
          >
            <option value="BASIS">Căn cứ</option>
            <option value="CITES">Viện dẫn</option>
            <option value="AMENDS">Sửa đổi</option>
            <option value="SUPPLEMENTS">Bổ sung</option>
            <option value="REPEALS">Bãi bỏ</option>
            <option value="SUPERSEDES">Thay thế toàn văn</option>
          </select>
          <input
            type="text"
            value={targetRawCode}
            onChange={(e) => setTargetRawCode(e.target.value)}
            placeholder="Mã văn bản đích (VD: 100/QĐ-ĐHV)"
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-mono text-[12px]"
          />
          <input
            type="text"
            value={targetClausePath}
            onChange={(e) => setTargetClausePath(e.target.value)}
            placeholder="Điều/Khoản đích nếu chỉ tác động một phần"
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          />
          <textarea
            rows={2}
            value={evidenceExcerpt}
            onChange={(e) => setEvidenceExcerpt(e.target.value)}
            placeholder="Trích nguyên văn câu bằng chứng..."
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          />
          {formError && (
            <span className="font-body text-[11px] text-rose-600 dark:text-rose-400">
              {formError}
            </span>
          )}
          <Button type="submit" size="sm" variant="primary" disabled={busyId === 'new'}>
            Lưu đề xuất quan hệ
          </Button>
        </form>
      )}

      {loading ? (
        <p className="font-body text-label-sm text-slate-400">Đang tải liên kết văn bản...</p>
      ) : (
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-2">
            <span className="font-label text-[11px] uppercase tracking-wider text-slate-400 dark:text-neutral-500">
              Văn bản này viện dẫn hoặc sửa đổi ({outgoing.length})
            </span>
            {outgoing.length === 0 ? (
              <p className="font-body text-[12px] text-slate-400 dark:text-neutral-500">
                Chưa ghi nhận liên kết đi nào.
              </p>
            ) : (
              outgoing.map((rel) => (
                <RelationCard
                  key={rel.id}
                  rel={rel}
                  direction="outgoing"
                  canManage={canManage}
                  busyId={busyId}
                  onAction={handleAction}
                />
              ))
            )}
          </div>

          <div className="flex flex-col gap-2">
            <span className="font-label text-[11px] uppercase tracking-wider text-slate-400 dark:text-neutral-500">
              Văn bản tác động đến văn bản này ({incoming.length})
            </span>
            {incoming.length === 0 ? (
              <p className="font-body text-[12px] text-slate-400 dark:text-neutral-500">
                Chưa có văn bản khác sửa đổi hoặc thay thế.
              </p>
            ) : (
              incoming.map((rel) => (
                <RelationCard
                  key={rel.id}
                  rel={rel}
                  direction="incoming"
                  canManage={canManage}
                  busyId={busyId}
                  onAction={handleAction}
                />
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default RelatedDocumentsPanel;
