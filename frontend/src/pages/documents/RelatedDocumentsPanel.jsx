import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import {
  formatDateVN,
  getRelationApprovalMeta,
  getRelationResolutionMeta,
  RELATION_TYPE_META,
} from '../../utils/documentMetadata.js';

const EFFECTIVE_IMPACT_TYPES = new Set([
  'AMENDS',
  'SUPPLEMENTS',
  'REPEALS',
  'SUPERSEDES',
  'REPLACES_PHRASE',
  'CORRIGENDUM',
  'EXTENDS',
  'SUSPENDS',
  'RESTORES',
]);

function getApprovalBlocker(rel) {
  if (!String(rel.evidenceExcerpt || '').trim()) {
    return 'Thiếu đoạn trích bằng chứng — hãy sửa và bổ sung trước khi xác nhận.';
  }
  if (EFFECTIVE_IMPACT_TYPES.has(rel.relationType)) {
    if (!rel.targetDocumentId || rel.resolutionStatus !== 'RESOLVED') {
      return rel.resolutionStatus === 'AMBIGUOUS'
        ? 'Có nhiều văn bản trùng mã — bấm “Chọn đích / Sửa phạm vi” để chọn đúng văn bản đích trước khi xác nhận.'
        : 'Chưa ghép được văn bản đích (UNRESOLVED) — bấm “Chọn đích / Sửa phạm vi” để chọn văn bản đích.';
    }
    if ((rel.targetScope || 'DOCUMENT') === 'CLAUSE' && !String(rel.targetClausePath || '').trim()) {
      return 'Quan hệ phạm vi Điều/Khoản cần ghi rõ Điều/Khoản đích trước khi xác nhận.';
    }
    if (rel.relationType === 'REPLACES_PHRASE' && !String(rel.replacedPhrase || '').trim()) {
      return 'Quan hệ thay thế cụm từ cần ghi rõ cụm từ bị thay thế trước khi xác nhận.';
    }
  }
  return '';
}

function RelationCard({
  rel,
  direction,
  currentDocId,
  availableDocs,
  canManage,
  busyId,
  onAction,
  onSaveEdit,
  onOpenSourceSection,
}) {
  const [editing, setEditing] = useState(false);
  const [targetDocumentId, setTargetDocumentId] = useState(rel.targetDocumentId || '');
  const [relationType, setRelationType] = useState(rel.relationType || 'BASIS');
  const [targetScope, setTargetScope] = useState(rel.targetScope || 'DOCUMENT');
  const [targetClausePath, setTargetClausePath] = useState(rel.targetClausePath || '');
  const [effectiveFrom, setEffectiveFrom] = useState(rel.effectiveFrom || '');
  const [replacedPhrase, setReplacedPhrase] = useState(rel.replacedPhrase || '');
  const [evidenceExcerpt, setEvidenceExcerpt] = useState(rel.evidenceExcerpt || '');
  const [changeReason, setChangeReason] = useState(rel.changeReason || '');
  const [docFilter, setDocFilter] = useState('');
  const [cardError, setCardError] = useState('');

  const typeMeta = RELATION_TYPE_META[rel.relationType] || { label: rel.relationType, tone: 'neutral' };
  const approvalMeta = getRelationApprovalMeta(rel.approvalStatus);
  const resMeta = getRelationResolutionMeta(rel.resolutionStatus);
  const approvalBlocker = getApprovalBlocker(rel);
  const linkedDocId = direction === 'outgoing' ? rel.targetDocumentId : rel.sourceDocumentId;
  const linkedCode =
    direction === 'outgoing'
      ? rel.targetDocumentCode || rel.targetRawCode || 'Chưa rõ mã'
      : rel.sourceDocumentCode || 'Không mã';
  const linkedTitle =
    direction === 'outgoing'
      ? rel.targetTitle || (rel.targetRawCode ? `Tham chiếu ${rel.targetRawCode}` : 'Đích chưa xác định')
      : rel.sourceTitle || 'Văn bản liên quan';

  const candidateIds = useMemo(
    () => new Set((rel.candidateTargets || []).map((c) => c.id)),
    [rel.candidateTargets]
  );

  const filteredOtherDocs = useMemo(() => {
    const q = docFilter.trim().toLowerCase();
    return (availableDocs || []).filter((d) => {
      if (!d?.id || d.id === currentDocId || candidateIds.has(d.id)) return false;
      if (!q) return true;
      return `${d.documentCode || ''} ${d.title || ''}`.toLowerCase().includes(q);
    });
  }, [availableDocs, currentDocId, candidateIds, docFilter]);

  function openEditor() {
    setTargetDocumentId(rel.targetDocumentId || '');
    setRelationType(rel.relationType || 'BASIS');
    setTargetScope(rel.targetScope || 'DOCUMENT');
    setTargetClausePath(rel.targetClausePath || '');
    setEffectiveFrom(rel.effectiveFrom || '');
    setReplacedPhrase(rel.replacedPhrase || '');
    setEvidenceExcerpt(rel.evidenceExcerpt || '');
    setChangeReason(rel.changeReason || '');
    setCardError('');
    setEditing(true);
  }

  async function handleSave(e) {
    e.preventDefault();
    setCardError('');
    try {
      await onSaveEdit(rel.id, {
        action: 'update',
        targetDocumentId: targetDocumentId || null,
        relationType,
        targetScope,
        targetClausePath: targetClausePath.trim() || null,
        effectiveFrom: effectiveFrom || null,
        replacedPhrase: replacedPhrase.trim() || null,
        evidenceExcerpt: evidenceExcerpt.trim(),
        changeReason: changeReason.trim() || null,
      });
      setEditing(false);
    } catch (err) {
      setCardError(err.message || 'Không thể lưu chỉnh sửa quan hệ.');
    }
  }

  async function handleApproveClick() {
    setCardError('');
    try {
      await onAction(rel.id, 'approve');
    } catch (err) {
      setCardError(err.message || 'Không thể xác nhận quan hệ.');
    }
  }

  async function handleRejectClick() {
    setCardError('');
    try {
      await onAction(rel.id, 'reject');
    } catch (err) {
      setCardError(err.message || 'Không thể từ chối quan hệ.');
    }
  }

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
          {rel.targetScope && <span>Cấp độ: {rel.targetScope}</span>}
          {rel.targetClausePath && <span>Phạm vi: {rel.targetClausePath}</span>}
          {rel.effectiveFrom && <span>Áp dụng: {formatDateVN(rel.effectiveFrom)}</span>}
        </div>
      </div>

      {rel.evidenceExcerpt && (
        <p className="font-body text-[12px] text-slate-600 dark:text-neutral-300 border-l-2 border-slate-300 dark:border-neutral-700 pl-2.5 line-clamp-3">
          “{rel.evidenceExcerpt}”
        </p>
      )}

      {direction === 'outgoing' && rel.sourceStableSectionId && onOpenSourceSection && (
        <div>
          <button
            type="button"
            onClick={() => onOpenSourceSection(rel.sourceStableSectionId, rel.evidenceExcerpt)}
            className="inline-flex items-center gap-1 font-label text-[11px] text-blue-700 dark:text-blue-400 hover:underline"
          >
            <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
              menu_book
            </span>
            Xem đoạn nguồn
          </button>
        </div>
      )}

      {direction === 'incoming' && rel.sourceDocumentId && rel.sourceStableSectionId && (
        <div>
          <Link
            to={`/documents/${rel.sourceDocumentId}?section=${encodeURIComponent(rel.sourceStableSectionId)}`}
            className="inline-flex items-center gap-1 font-label text-[11px] text-blue-700 dark:text-blue-400 hover:underline"
          >
            <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
              menu_book
            </span>
            Xem đoạn nguồn
          </Link>
        </div>
      )}

      {canManage && rel.approvalStatus !== 'APPROVED' && approvalBlocker && !editing && (
        <p className="font-body text-[11px] text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-500/10 border border-amber-200 dark:border-amber-500/30 rounded-lg px-2.5 py-1.5">
          {approvalBlocker}
        </p>
      )}

      {cardError && (
        <p className="font-body text-[11px] text-rose-600 dark:text-rose-400">{cardError}</p>
      )}

      {editing && (
        <form
          onSubmit={handleSave}
          className="rounded-xl border border-blue-200 dark:border-blue-500/30 bg-white dark:bg-neutral-950 p-2.5 flex flex-col gap-2"
        >
          <input
            type="text"
            value={docFilter}
            onChange={(e) => setDocFilter(e.target.value)}
            placeholder="Lọc nhanh văn bản đích theo mã hoặc tiêu đề..."
            className="w-full rounded-lg bg-slate-50 dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          />
          <select
            aria-label="Chọn văn bản đích"
            value={targetDocumentId}
            onChange={(e) => setTargetDocumentId(e.target.value)}
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          >
            <option value="">-- Chưa chọn văn bản đích --</option>
            {(rel.candidateTargets || []).length > 0 && (
              <optgroup label="Ứng viên trùng mã">
                {rel.candidateTargets.map((cand) => (
                  <option key={cand.id} value={cand.id}>
                    {(cand.documentCode || 'Không mã')} — {cand.title}
                    {cand.issuedDate ? ` (${formatDateVN(cand.issuedDate)})` : ''}
                  </option>
                ))}
              </optgroup>
            )}
            <optgroup label="Tài liệu được phép xem">
              {filteredOtherDocs.slice(0, 60).map((d) => (
                <option key={d.id} value={d.id}>
                  {(d.documentCode || 'Không mã')} — {d.title}
                </option>
              ))}
            </optgroup>
          </select>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
            <select
              aria-label="Loại quan hệ"
              value={relationType}
              onChange={(e) => setRelationType(e.target.value)}
              className="rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
            >
              <option value="BASIS">Căn cứ</option>
              <option value="CITES">Viện dẫn</option>
              <option value="AMENDS">Sửa đổi</option>
              <option value="SUPPLEMENTS">Bổ sung</option>
              <option value="REPEALS">Bãi bỏ</option>
              <option value="SUPERSEDES">Thay thế toàn văn</option>
              <option value="REPLACES_PHRASE">Thay thế cụm từ</option>
              <option value="CORRIGENDUM">Đính chính</option>
              <option value="EXTENDS">Gia hạn</option>
              <option value="SUSPENDS">Tạm ngưng</option>
              <option value="RESTORES">Khôi phục</option>
            </select>
            <select
              aria-label="Phạm vi tác động"
              value={targetScope}
              onChange={(e) => setTargetScope(e.target.value)}
              className="rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
            >
              <option value="DOCUMENT">Toàn văn (DOCUMENT)</option>
              <option value="CLAUSE">Điều / Khoản (CLAUSE)</option>
              <option value="PHRASE">Cụm từ (PHRASE)</option>
              <option value="APPENDIX">Phụ lục (APPENDIX)</option>
            </select>
          </div>

          <input
            type="text"
            value={targetClausePath}
            onChange={(e) => setTargetClausePath(e.target.value)}
            placeholder="Điều/Khoản đích (VD: Điều 2 hoặc Khoản 2 Điều 4)"
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          />
          {relationType === 'REPLACES_PHRASE' && (
            <input
              type="text"
              value={replacedPhrase}
              onChange={(e) => setReplacedPhrase(e.target.value)}
              placeholder="Cụm từ bị thay thế"
              className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
            />
          )}
          <input
            type="date"
            aria-label="Ngày hiệu lực áp dụng"
            value={effectiveFrom}
            onChange={(e) => setEffectiveFrom(e.target.value)}
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          />
          <textarea
            rows={2}
            value={evidenceExcerpt}
            onChange={(e) => setEvidenceExcerpt(e.target.value)}
            placeholder="Đoạn trích bằng chứng"
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          />
          <input
            type="text"
            value={changeReason}
            onChange={(e) => setChangeReason(e.target.value)}
            placeholder="Ghi chú lý do chỉnh sửa (tùy chọn)"
            className="w-full rounded-lg bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-body text-[12px]"
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <Button type="submit" size="sm" variant="primary" disabled={busyId === rel.id}>
              Lưu chỉnh sửa
            </Button>
            <Button type="button" size="sm" variant="subtle" onClick={() => setEditing(false)}>
              Hủy
            </Button>
          </div>
        </form>
      )}

      {canManage && rel.approvalStatus !== 'APPROVED' && !editing && (
        <div className="flex flex-wrap items-center gap-1.5 pt-1">
          <Button
            size="sm"
            variant="secondary"
            icon="check"
            disabled={busyId === rel.id || Boolean(approvalBlocker)}
            title={approvalBlocker || 'Xác nhận quan hệ này'}
            onClick={handleApproveClick}
          >
            Xác nhận
          </Button>
          <Button
            size="sm"
            variant="subtle"
            icon="edit"
            disabled={busyId === rel.id}
            onClick={openEditor}
          >
            Chọn đích / Sửa phạm vi
          </Button>
          {rel.approvalStatus !== 'REJECTED' && (
            <Button
              size="sm"
              variant="subtle"
              icon="close"
              disabled={busyId === rel.id}
              onClick={handleRejectClick}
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
  currentDocId,
  availableDocs = [],
  onOpenSourceSection,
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

  async function handleSaveEdit(relId, payload) {
    setBusyId(relId);
    try {
      await onUpdateRelation(relId, payload);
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
                  currentDocId={currentDocId}
                  availableDocs={availableDocs}
                  canManage={canManage}
                  busyId={busyId}
                  onAction={handleAction}
                  onSaveEdit={handleSaveEdit}
                  onOpenSourceSection={onOpenSourceSection}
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
                  currentDocId={currentDocId}
                  availableDocs={availableDocs}
                  canManage={canManage}
                  busyId={busyId}
                  onAction={handleAction}
                  onSaveEdit={handleSaveEdit}
                  onOpenSourceSection={onOpenSourceSection}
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
