import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import { ACCESS_SCOPES, DOCUMENT_TYPES } from '../../services/mockData.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import Modal from '../../components/Modal.jsx';
import VnDateInput from '../../components/VnDateInput.jsx';
import { EmptyState, LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import { getFileVisual } from '../../utils/fileVisuals.js';
import {
  computeValidityClient,
  formatProcessingError,
  getDocTypeBadgeClass,
  getReviewBadgeMeta,
  getSafeSectionDisplayTitle,
  getValidityBadgeTone,
  getWorkflowBadgeMeta,
  normalizeVietnameseSearch,
  VALIDITY_MODE_OPTIONS,
} from '../../utils/documentMetadata.js';
import { documentService } from '../../services/documentService.js';
import SourceExcerptModal from '../chat/SourceExcerptModal.jsx';
import SectionReaderModal from './SectionReaderModal.jsx';
import RelatedDocumentsPanel from './RelatedDocumentsPanel.jsx';

export function DocumentDetailPage() {
  const { id } = useParams();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const { user, permissions } = useAuth();
  const isAdmin = user?.role === 'ADMIN';
  const canEdit = Boolean(permissions?.canManageDocuments);
  const {
    documents,
    getDocumentDetail,
    updateDocument,
    updateDocumentWorkflow,
    reprocessDocument,
    deleteDocument,
  } = useKnowledge();

  const doc = documents.find((d) => d.id === id);

  // Dossier draft state
  const [title, setTitle] = useState(doc?.title || '');
  const [documentCode, setDocumentCode] = useState(doc?.documentCode || '');
  const [documentType, setDocumentType] = useState(
    doc?.documentType || doc?.category || DOCUMENT_TYPES[0]
  );
  const [summary, setSummary] = useState(doc?.summary || '');
  const [editingSummary, setEditingSummary] = useState(false);
  const [issuingBody, setIssuingBody] = useState(doc?.issuingBody || '');
  const [issuedDate, setIssuedDate] = useState(doc?.issuedDate || '');
  const [effectiveFrom, setEffectiveFrom] = useState(doc?.effectiveFrom || '');
  const [effectiveTo, setEffectiveTo] = useState(doc?.effectiveTo || '');
  const [validityMode, setValidityMode] = useState(doc?.validityMode || 'UNKNOWN');
  const [validityNote, setValidityNote] = useState(doc?.validityNote || '');
  const [signer, setSigner] = useState(doc?.signer || '');
  const [recipients, setRecipients] = useState(doc?.recipients || '');
  const [accessScope, setAccessScope] = useState(doc?.accessScope || 'ALL');
  const [dateValidity, setDateValidity] = useState({
    issued: true,
    from: true,
    to: true,
  });
  const [pendingModeConfirm, setPendingModeConfirm] = useState(null);

  // Sections state (read-only cards + modal reader/editor)
  const [sections, setSections] = useState(doc?.sections || []);
  const [sectionSearch, setSectionSearch] = useState('');
  const [readerIndex, setReaderIndex] = useState(null);
  const [readerDraftSection, setReaderDraftSection] = useState(null);
  const [readerStartEdit, setReaderStartEdit] = useState(false);
  const [readerSaving, setReaderSaving] = useState(false);
  const [activeCitation, setActiveCitation] = useState(null);
  const cardRefs = useRef(new Map());
  const activeCardRef = useRef(null);

  // Layout & tabs (< lg uses 2 tabs keeping drafts alive)
  const [mobileTab, setMobileTab] = useState('content');

  // Relations state
  const [relations, setRelations] = useState({
    outgoing: [],
    incoming: [],
    counts: { outgoing: 0, incoming: 0, pendingReview: 0 },
  });
  const [relationsLoading, setRelationsLoading] = useState(false);

  // Misc controls
  const [loadingDetail, setLoadingDetail] = useState(!IS_MOCK_MODE);
  const [saving, setSaving] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);
  const [ocrPagesInput, setOcrPagesInput] = useState('');
  const [workflowBusy, setWorkflowBusy] = useState(false);
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [revisions, setRevisions] = useState([]);
  const [banner, setBanner] = useState(null);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const prevDocStatusRef = useRef({ id: null, status: null });

  // Sync from authoritative doc record
  useEffect(() => {
    if (!doc) return;
    setTitle(doc.title || '');
    setDocumentCode(doc.documentCode || '');
    setDocumentType(doc.documentType || doc.category || DOCUMENT_TYPES[0]);
    setSummary(doc.summary || '');
    setIssuingBody(doc.issuingBody || '');
    setIssuedDate(doc.issuedDate || '');
    setEffectiveFrom(doc.effectiveFrom || '');
    setEffectiveTo(doc.effectiveTo || '');
    setValidityMode(doc.validityMode || 'UNKNOWN');
    setValidityNote(doc.validityNote || '');
    setSigner(doc.signer || '');
    setRecipients(doc.recipients || '');
    setAccessScope(doc.accessScope || 'ALL');
    setSections(doc.sections || []);
    setDateValidity({ issued: true, from: true, to: true });
    setPendingModeConfirm(null);
  }, [doc]);

  useEffect(() => {
    if (IS_MOCK_MODE) {
      setRelations(
        doc?.mockRelations || {
          outgoing: [],
          incoming: [],
          counts: { outgoing: 0, incoming: 0, pendingReview: 0 },
        }
      );
      return undefined;
    }
    let active = true;
    setLoadingDetail(true);
    setRelationsLoading(true);
    getDocumentDetail(id)
      .catch((err) => {
        if (active) {
          setBanner({ tone: 'error', message: err.message || 'Không thể tải chi tiết văn bản.' });
        }
      })
      .finally(() => {
        if (active) setLoadingDetail(false);
      });
    documentService
      .getDocumentRelations(id)
      .then((res) => {
        if (active && res) setRelations(res);
      })
      .catch(() => {})
      .finally(() => {
        if (active) setRelationsLoading(false);
      });
    return () => {
      active = false;
    };
  }, [id, getDocumentDetail]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (IS_MOCK_MODE || !doc) return;
    const prev = prevDocStatusRef.current;
    if (
      prev.id === doc.id &&
      (prev.status === 'PENDING' || prev.status === 'PROCESSING') &&
      (doc.status === 'INDEXED' || doc.status === 'FAILED')
    ) {
      getDocumentDetail(doc.id).catch(() => {});
    }
    prevDocStatusRef.current = { id: doc.id, status: doc.status };
  }, [doc, getDocumentDetail]);

  const docTypeOptions = useMemo(() => {
    if (documentType && !DOCUMENT_TYPES.includes(documentType)) {
      return [documentType, ...DOCUMENT_TYPES];
    }
    return DOCUMENT_TYPES;
  }, [documentType]);

  // Compute live validity straight from draft (fixing inverted dates clears CONFLICT immediately!)
  const liveValidity = useMemo(
    () => computeValidityClient(effectiveFrom, effectiveTo, validityNote, validityMode),
    [effectiveFrom, effectiveTo, validityNote, validityMode]
  );

  // Filter sections (case- and accent-insensitive, keeping original order!)
  const filteredSections = useMemo(() => {
    const q = normalizeVietnameseSearch(sectionSearch);
    return sections
      .map((sec, origIdx) => ({
        section: sec,
        origIdx,
        safeTitle: getSafeSectionDisplayTitle(sec, origIdx),
      }))
      .filter(({ section, safeTitle }) => {
        if (!q) return true;
        const hay = normalizeVietnameseSearch(
          `${safeTitle} ${section.heading || ''} ${section.location || ''} ${section.content || ''} ${
            section.stableSectionId || section.id || ''
          }`
        );
        return hay.includes(q);
      });
  }, [sections, sectionSearch]);

  useEffect(() => {
    const requestedSection = searchParams.get('section');
    if (!requestedSection || !filteredSections.length) return;
    const idx = filteredSections.findIndex(
      (entry) =>
        entry.section?.stableSectionId === requestedSection ||
        entry.section?.id === requestedSection
    );
    if (idx >= 0) {
      setReaderDraftSection(null);
      setReaderStartEdit(false);
      setReaderIndex(idx);
    }
  }, [searchParams, filteredSections.length]); // eslint-disable-line react-hooks/exhaustive-deps

  // Compute EXACT changed dossier fields (NO sections sent here!)
  const dossierDelta = useMemo(() => {
    if (!doc) return {};
    const delta = {};
    const normStr = (v) => String(v || '').trim();
    const normDate = (v) => (v ? String(v).trim().slice(0, 10) : null);

    if (normStr(title) !== normStr(doc.title)) delta.title = normStr(title);
    if (normStr(documentCode) !== normStr(doc.documentCode)) {
      delta.documentCode = normStr(documentCode);
    }
    if (normStr(documentType) !== normStr(doc.documentType || doc.category)) {
      delta.documentType = normStr(documentType);
      delta.category = normStr(documentType);
    }
    if (normStr(summary) !== normStr(doc.summary)) delta.summary = normStr(summary);
    if (normStr(issuingBody) !== normStr(doc.issuingBody)) delta.issuingBody = normStr(issuingBody);
    if (normDate(issuedDate) !== normDate(doc.issuedDate)) delta.issuedDate = normDate(issuedDate);
    if (normDate(effectiveFrom) !== normDate(doc.effectiveFrom)) {
      delta.effectiveFrom = normDate(effectiveFrom);
    }
    if (normDate(effectiveTo) !== normDate(doc.effectiveTo)) {
      delta.effectiveTo = normDate(effectiveTo);
    }
    if (validityMode !== (doc.validityMode || 'UNKNOWN')) {
      delta.validityMode = validityMode;
    }
    if (normStr(validityNote) !== normStr(doc.validityNote)) {
      delta.validityNote = normStr(validityNote);
    }
    if (normStr(signer) !== normStr(doc.signer)) delta.signer = normStr(signer);
    if (normStr(recipients) !== normStr(doc.recipients)) delta.recipients = normStr(recipients);
    if (accessScope !== (doc.accessScope || 'ALL')) delta.accessScope = accessScope;
    return delta;
  }, [
    doc,
    title,
    documentCode,
    documentType,
    summary,
    issuingBody,
    issuedDate,
    effectiveFrom,
    effectiveTo,
    validityMode,
    validityNote,
    signer,
    recipients,
    accessScope,
  ]);

  const changedFieldCount = Object.keys(dossierDelta).length;
  const isDossierDirty = changedFieldCount > 0;
  const hasInvertedRange = Boolean(effectiveFrom && effectiveTo && effectiveFrom > effectiveTo);
  const hasDossierError =
    !title.trim() ||
    !dateValidity.issued ||
    !dateValidity.from ||
    !dateValidity.to ||
    hasInvertedRange;

  if (loadingDetail && !doc) {
    return (
      <main className="flex-1 max-w-[1480px] w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <LoadingState message="Đang tải nội dung chi tiết văn bản..." />
      </main>
    );
  }

  if (!doc) {
    return (
      <main className="flex-1 max-w-[1480px] w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <EmptyState
          icon="description"
          title="Không tìm thấy văn bản"
          description="Văn bản này có thể đã bị xóa hoặc đường dẫn không còn hợp lệ."
          actionLabel="Quay lại danh sách văn bản"
          onAction={() => navigate('/documents')}
        />
      </main>
    );
  }

  const wfMeta = getWorkflowBadgeMeta(doc.workflowStatus || 'PUBLISHED');
  const revMeta = getReviewBadgeMeta(doc.reviewStatus || 'LEGACY_UNVERIFIED');
  const failedErr = doc.status === 'FAILED' ? formatProcessingError(doc.errorMessage) : null;
  const lowerFilename = (doc.originalFilename || doc.title || '').toLowerCase();
  const canForceOcr =
    lowerFilename.endsWith('.pdf') ||
    ['.png', '.jpg', '.jpeg'].some((ext) => lowerFilename.endsWith(ext)) ||
    doc.status === 'FAILED';
  const isProcessingDoc = doc.status === 'PENDING' || doc.status === 'PROCESSING';
  const visual = getFileVisual(doc.originalFilename || doc.title);

  function handleValidityModeChange(nextMode) {
    const hasIncompatibleDates =
      (nextMode === 'CONFIRMED_NO_EXPIRY' && (effectiveFrom || effectiveTo)) ||
      (nextMode === 'START_ONLY' && effectiveTo) ||
      (nextMode === 'UNKNOWN' && (effectiveFrom || effectiveTo));

    if (hasIncompatibleDates) {
      setPendingModeConfirm(nextMode);
      return;
    }
    setValidityMode(nextMode);
  }

  function applyModeConfirm(clearDates) {
    const nextMode = pendingModeConfirm;
    setPendingModeConfirm(null);
    if (!nextMode) return;
    setValidityMode(nextMode);
    if (clearDates) {
      if (nextMode === 'START_ONLY') {
        setEffectiveTo('');
      } else if (nextMode === 'CONFIRMED_NO_EXPIRY' || nextMode === 'UNKNOWN') {
        setEffectiveFrom('');
        setEffectiveTo('');
      }
    }
  }

  async function handleSaveDossier() {
    setBanner(null);
    if (!isDossierDirty || hasDossierError) return;
    setSaving(true);
    try {
      const payload = {
        ...dossierDelta,
        expectedVersion: doc.versionNumber || 1,
        ...(IS_MOCK_MODE ? liveValidity : {}),
      };
      await updateDocument(doc.id, payload);
      setEditingSummary(false);
      setBanner({
        tone: 'success',
        message: 'Đã lưu chỉ các trường hồ sơ thay đổi (không gửi lại nội dung mục và không tính lại embedding).',
      });
      window.setTimeout(() => setBanner(null), 4000);
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể lưu thay đổi hồ sơ văn bản.',
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveSummaryOnly() {
    if (String(summary || '').trim() === String(doc.summary || '').trim()) {
      setEditingSummary(false);
      return;
    }
    setSaving(true);
    setBanner(null);
    try {
      await updateDocument(doc.id, {
        summary: summary.trim(),
        expectedVersion: doc.versionNumber || 1,
      });
      setEditingSummary(false);
      setBanner({ tone: 'success', message: 'Đã lưu phần tóm tắt văn bản.' });
    } catch (err) {
      setBanner({ tone: 'error', message: err.message || 'Không thể lưu tóm tắt.' });
    } finally {
      setSaving(false);
    }
  }

  function openSectionReader(filteredIdx) {
    const entry = filteredSections[filteredIdx];
    if (!entry) return;
    const key = entry.section.stableSectionId || entry.section.id || String(entry.origIdx);
    activeCardRef.current = cardRefs.current.get(key) || null;
    setReaderDraftSection(null);
    setReaderStartEdit(false);
    setReaderIndex(filteredIdx);
  }

  function openAddSectionModal() {
    activeCardRef.current = null;
    const nextNum = sections.length + 1;
    setReaderIndex(null);
    setReaderStartEdit(true);
    setReaderDraftSection({
      id: `sec-${Date.now()}`,
      stableSectionId: `sec-${Date.now()}`,
      location: `Bổ sung · Mục ${nextNum}`,
      heading: 'Nội dung bổ sung mới',
      displayHeading: '',
      content: '',
      sourceKind: 'HUMAN_APPROVED',
      isNewDraft: true,
    });
  }

  function closeSectionReader() {
    setReaderIndex(null);
    setReaderDraftSection(null);
    setReaderStartEdit(false);
  }

  async function handleSaveSectionModal(targetSec, updates) {
    setReaderSaving(true);
    setBanner(null);
    try {
      const targetId = targetSec.stableSectionId || targetSec.id;
      const upsertItem = {
        id: targetSec.id,
        stableSectionId: targetSec.stableSectionId || targetSec.id,
        location: targetSec.location,
        heading: updates.heading,
        displayHeading: updates.displayHeading,
        content: updates.content,
        sourceKind: targetSec.sourceKind || 'HUMAN_APPROVED',
        pageNumber: targetSec.pageNumber,
        sheetName: targetSec.sheetName,
        rowStart: targetSec.rowStart,
        rowEnd: targetSec.rowEnd,
      };

      if (IS_MOCK_MODE) {
        const nextSections = targetSec.isNewDraft
          ? [...sections, { ...upsertItem, manuallyEdited: true, sourceKind: 'HUMAN_APPROVED' }]
          : sections.map((s) =>
              (s.stableSectionId || s.id) === targetId
                ? { ...s, ...upsertItem, manuallyEdited: true, sourceKind: 'HUMAN_APPROVED' }
                : s
            );
        await updateDocument(doc.id, { sections: nextSections });
        setSections(nextSections);
      } else {
        await updateDocument(doc.id, {
          expectedVersion: doc.versionNumber || 1,
          sectionOps: { upsert: [upsertItem] },
        });
      }
      setBanner({
        tone: 'success',
        message: targetSec.isNewDraft
          ? 'Đã thêm mục mới lên máy chủ và xếp hàng đồng bộ vector.'
          : 'Đã lưu đúng mục vừa chỉnh sửa (các mục khác giữ nguyên định danh và loại nguồn).',
      });
      if (targetSec.isNewDraft) closeSectionReader();
    } finally {
      setReaderSaving(false);
    }
  }

  async function handleSaveDisplayHeadingOnly(targetSec, label) {
    setReaderSaving(true);
    setBanner(null);
    try {
      const targetId = targetSec.stableSectionId || targetSec.id;
      if (IS_MOCK_MODE) {
        const nextSections = sections.map((s) =>
          (s.stableSectionId || s.id) === targetId ? { ...s, displayHeading: label } : s
        );
        await updateDocument(doc.id, { sections: nextSections });
        setSections(nextSections);
      } else {
        await updateDocument(doc.id, {
          expectedVersion: doc.versionNumber || 1,
          sectionOps: { displayHeadings: { [targetId]: label } },
        });
      }
      setBanner({
        tone: 'success',
        message: 'Đã cập nhật nhãn hiển thị (không tăng phiên bản, không tính lại embedding).',
      });
    } finally {
      setReaderSaving(false);
    }
  }

  async function handleDeleteSectionModal(targetSec) {
    setReaderSaving(true);
    setBanner(null);
    try {
      const targetId = targetSec.stableSectionId || targetSec.id;
      if (IS_MOCK_MODE) {
        const nextSections = sections.filter((s) => (s.stableSectionId || s.id) !== targetId);
        await updateDocument(doc.id, { sections: nextSections });
        setSections(nextSections);
      } else {
        await updateDocument(doc.id, {
          expectedVersion: doc.versionNumber || 1,
          sectionOps: { deleteIds: [targetId] },
        });
      }
      closeSectionReader();
      setBanner({ tone: 'success', message: 'Đã xóa mục được chọn và cập nhật lại chỉ mục.' });
    } finally {
      setReaderSaving(false);
    }
  }

  async function handleDelete() {
    try {
      await deleteDocument(doc.id);
      navigate('/documents');
    } catch (err) {
      setConfirmDeleteOpen(false);
      setBanner({ tone: 'error', message: err.message || 'Không thể xóa văn bản.' });
    }
  }

  function handleTryAsk() {
    const firstTitle = getSafeSectionDisplayTitle(sections[0], 0);
    navigate('/chat', {
      state: { prefillQuestion: `Tóm tắt và nội dung chính về "${firstTitle}" như thế nào?` },
    });
  }

  async function handleReprocess(mode = 'full', forceOcr = false) {
    setBanner(null);
    let targetPages = null;
    if (mode === 'ocr_pages') {
      const parsed = ocrPagesInput
        .split(/[,\s;]+/)
        .map((s) => Number(s.trim()))
        .filter((n) => Number.isInteger(n) && n >= 1);
      targetPages = Array.from(new Set(parsed)).sort((a, b) => a - b);
      if (targetPages.length === 0) {
        setBanner({
          tone: 'error',
          message: 'Vui lòng nhập danh sách số trang cần OCR (VD: 1, 3) để tránh OCR lại toàn bộ tệp.',
        });
        return;
      }
    }
    setReprocessing(true);
    try {
      await reprocessDocument(doc.id, { mode, forceOcr, targetPages });
      const labels = {
        update_payload: 'Đã xếp hàng đồng bộ quyền & metadata trên Qdrant (giữ nguyên vector).',
        reindex_sections: 'Đã xếp hàng tái lập chỉ mục từ nội dung đã lưu (tái dùng vector không đổi).',
        reextract_metadata: 'Đã xếp hàng trích xuất lại metadata từ nội dung (không OCR/embedding).',
        ocr_pages: `Đã xếp hàng OCR chọn lọc đúng trang ${targetPages?.join(', ')}.`,
        full: 'Đã xếp hàng đọc lại tệp gốc theo cơ chế tự động OCR.',
      };
      setBanner({ tone: 'info', message: labels[mode] || labels.full });
    } catch (err) {
      setBanner({ tone: 'error', message: err.message || 'Không thể yêu cầu xử lý lại văn bản.' });
    } finally {
      setReprocessing(false);
    }
  }

  async function handleWorkflow(action, note = '') {
    setWorkflowBusy(true);
    setBanner(null);
    try {
      await updateDocumentWorkflow(doc.id, { action, note });
      const msgMap = {
        approve_publish: 'Đã duyệt và phát hành văn bản.',
        revoke: 'Đã thu hồi văn bản (chặn ngay khỏi kết quả tra cứu AI).',
        submit_review: 'Đã gửi văn bản vào hàng chờ duyệt.',
      };
      setBanner({ tone: 'success', message: msgMap[action] || 'Đã cập nhật trạng thái văn bản.' });
    } catch (err) {
      setBanner({ tone: 'error', message: err.message || 'Không thể cập nhật trạng thái văn bản.' });
    } finally {
      setWorkflowBusy(false);
    }
  }

  async function handleOpenRevisions() {
    setRevisionsOpen(true);
    try {
      const list = await documentService.getDocumentRevisions(doc.id);
      setRevisions(Array.isArray(list) ? list : []);
    } catch {
      setRevisions([]);
    }
  }

  async function handleCreateRelation(payload) {
    const created = await documentService.createDocumentRelation(doc.id, payload);
    if (IS_MOCK_MODE) {
      setRelations((prev) => ({
        ...prev,
        outgoing: [created, ...(prev.outgoing || [])],
        counts: { ...prev.counts, outgoing: (prev.outgoing?.length || 0) + 1 },
      }));
    } else {
      const refreshed = await documentService.getDocumentRelations(doc.id);
      setRelations(refreshed);
    }
    setBanner({ tone: 'success', message: 'Đã thêm đề xuất liên kết văn bản.' });
  }

  async function handleUpdateRelation(relId, payload) {
    await documentService.updateDocumentRelation(doc.id, relId, payload);
    if (IS_MOCK_MODE) {
      const nextStatus =
        payload.action === 'approve'
          ? 'APPROVED'
          : payload.action === 'reject'
            ? 'REJECTED'
            : undefined;
      const patch = (list) =>
        (list || []).map((r) =>
          r.id === relId
            ? {
                ...r,
                ...payload,
                ...(nextStatus ? { approvalStatus: nextStatus } : {}),
                ...(payload.targetDocumentId ? { resolutionStatus: 'RESOLVED' } : {}),
              }
            : r
        );
      setRelations((prev) => ({
        ...prev,
        outgoing: patch(prev.outgoing),
        incoming: patch(prev.incoming),
      }));
    } else {
      const refreshed = await documentService.getDocumentRelations(doc.id);
      setRelations(refreshed);
    }
    setBanner({
      tone: 'success',
      message:
        payload.action === 'update'
          ? 'Đã lưu chỉnh sửa liên kết văn bản.'
          : 'Đã cập nhật trạng thái quan hệ văn bản.',
    });
  }

  function handleOpenSourceSection(sectionId) {
    if (!sectionId) return;
    const idx = filteredSections.findIndex(
      (entry) =>
        entry.section?.stableSectionId === sectionId || entry.section?.id === sectionId
    );
    if (idx >= 0) {
      openSectionReader(idx);
    } else {
      setBanner({
        tone: 'info',
        message: 'Không tìm thấy mục nguồn trong bộ lọc hiện tại. Hãy xóa ô tìm kiếm mục để xem đầy đủ.',
      });
    }
  }

  const activeModalEntry =
    readerDraftSection !== null
      ? { section: readerDraftSection, origIdx: sections.length }
      : readerIndex !== null
        ? filteredSections[readerIndex] || null
        : null;

  const provenanceEntries = Object.entries(doc.fieldProvenance || {}).filter(
    ([, val]) => val && typeof val === 'object' && (val.evidence_excerpt || val.conflict_candidate)
  );

  // Shared content pane & dossier pane JSX
  const contentPane = (
    <div
      data-testid="detail-middle-pane"
      className="flex-1 min-w-0 lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain lg:pr-2 pb-8 flex flex-col gap-5"
    >
      {/* Summary Card */}
      <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span
              className="material-symbols-outlined text-[20px] text-blue-600 dark:text-blue-400"
              aria-hidden="true"
            >
              auto_awesome
            </span>
            <h2 className="font-title text-title-md text-slate-900 dark:text-white">
              Tóm tắt văn bản
            </h2>
          </div>
          <div className="flex items-center gap-2">
            <span className="font-label text-[11px] px-2.5 py-0.5 rounded-full bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200/70 dark:border-blue-500/30">
              AI tự động · Không thay bằng chứng gốc
            </span>
            {canEdit && !editingSummary && (
              <Button size="sm" variant="subtle" icon="edit" onClick={() => setEditingSummary(true)}>
                Chỉnh sửa
              </Button>
            )}
          </div>
        </div>
        {!editingSummary ? (
          <p className="font-body text-body-md text-slate-700 dark:text-neutral-200 whitespace-pre-wrap leading-relaxed">
            {summary || 'Chưa có tóm tắt cho văn bản này.'}
          </p>
        ) : (
          <div className="flex flex-col gap-2.5">
            <textarea
              id="doc-summary-input"
              name="summary"
              rows={4}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Tóm tắt ngắn gọn mục đích, nội dung chính..."
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2.5 font-body text-body-md text-slate-800 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            />
            <div className="flex items-center justify-end gap-2">
              <Button
                size="sm"
                variant="secondary"
                onClick={() => {
                  setSummary(doc.summary || '');
                  setEditingSummary(false);
                }}
              >
                Hủy
              </Button>
              <Button size="sm" variant="primary" disabled={saving} onClick={handleSaveSummaryOnly}>
                Lưu tóm tắt
              </Button>
            </div>
          </div>
        )}
      </article>

      {/* Sections Header + Search */}
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2.5">
          <h2 className="font-headline text-headline-md text-slate-900 dark:text-white">
            Nội dung chi tiết AI đang ghi nhớ ({sections.length} mục)
          </h2>
          {canEdit && (
            <Button variant="subtle" size="sm" icon="add" onClick={openAddSectionModal}>
              Thêm mục mới
            </Button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative flex-1 min-w-[220px]">
            <span
              className="material-symbols-outlined text-[18px] text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
              aria-hidden="true"
            >
              search
            </span>
            <label htmlFor="section-search-input" className="sr-only">
              Tìm trong tài liệu
            </label>
            <input
              id="section-search-input"
              type="text"
              value={sectionSearch}
              onChange={(e) => setSectionSearch(e.target.value)}
              placeholder="Tìm trong tài liệu (hỗ trợ không dấu, tiêu đề, nội dung, mã mục)..."
              className="w-full rounded-xl bg-white dark:bg-[#121212] border border-slate-200 dark:border-neutral-800 pl-9 pr-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            />
          </div>
          {sectionSearch.trim() && (
            <>
              <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400 whitespace-nowrap">
                Khớp {filteredSections.length}/{sections.length} mục
              </span>
              <Button size="sm" variant="secondary" icon="close" onClick={() => setSectionSearch('')}>
                Xóa bộ lọc
              </Button>
            </>
          )}
        </div>

        {/* Title-only compact cards (NO preview, NO textarea, NO floating delete button!) */}
        {filteredSections.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-300 dark:border-neutral-700 p-8 text-center font-body text-body-md text-slate-500 dark:text-neutral-400">
            {sections.length === 0
              ? 'Tài liệu chưa có mục nội dung nào.'
              : 'Không tìm thấy mục nào khớp từ khóa lọc.'}
          </div>
        ) : (
          <ul className="flex flex-col gap-2.5" aria-label="Danh sách các mục nội dung">
            {filteredSections.map(({ section, origIdx, safeTitle }, filteredIdx) => {
              const cardKey = section.stableSectionId || section.id || String(origIdx);
              return (
                <li key={cardKey}>
                  <button
                    ref={(el) => {
                      if (el) cardRefs.current.set(cardKey, el);
                      else cardRefs.current.delete(cardKey);
                    }}
                    type="button"
                    onClick={() => openSectionReader(filteredIdx)}
                    className="group w-full text-left bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl px-4 py-3.5 shadow-card hover:shadow-card-hover hover:border-blue-400 dark:hover:border-blue-500/50 transition-all flex items-center justify-between gap-3 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
                  >
                    <div className="flex items-start gap-3 min-w-0 flex-1">
                      <span className="font-mono text-[11px] font-semibold px-2 py-0.5 rounded-lg bg-slate-100 dark:bg-neutral-800 text-slate-600 dark:text-neutral-300 shrink-0 mt-0.5 tabular-nums">
                        {origIdx + 1}
                      </span>
                      <div className="flex flex-col gap-0.5 min-w-0 flex-1">
                        <span className="font-title text-title-md text-slate-900 dark:text-white group-hover:text-blue-700 dark:group-hover:text-blue-300 break-words leading-snug">
                          {safeTitle}
                        </span>
                        <span className="font-mono text-[11px] text-slate-400 dark:text-neutral-500">
                          {section.location}
                        </span>
                      </div>
                    </div>
                    <span
                      className="material-symbols-outlined text-[20px] text-slate-400 group-hover:text-blue-600 dark:group-hover:text-blue-400 group-hover:translate-x-0.5 transition-all shrink-0"
                      aria-hidden="true"
                    >
                      chevron_right
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );

  const dossierPane = (
    <aside
      aria-label="Hồ sơ văn bản"
      className="w-full lg:w-[380px] xl:w-[420px] shrink-0 lg:min-h-0 flex flex-col bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl shadow-card overflow-hidden"
    >
      <div
        data-testid="detail-right-pane"
        className="flex-1 min-h-0 lg:overflow-y-auto lg:overscroll-contain p-5 flex flex-col gap-3.5"
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-title text-title-lg text-slate-900 dark:text-white">
            Hồ sơ văn bản
          </h2>
          {isDossierDirty && (
            <StatusBadge tone="processing" icon={null}>
              {changedFieldCount} thay đổi
            </StatusBadge>
          )}
        </div>

        <label className="flex flex-col gap-1" htmlFor="doc-title-input">
          <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
            Tiêu đề văn bản
          </span>
          <input
            id="doc-title-input"
            name="title"
            type="text"
            disabled={!canEdit}
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Nhập tiêu đề chính thức..."
            className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
          />
        </label>

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2 gap-3">
          <label className="flex flex-col gap-1" htmlFor="doc-code-input">
            <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
              Mã văn bản
            </span>
            <input
              id="doc-code-input"
              name="documentCode"
              type="text"
              disabled={!canEdit}
              value={documentCode}
              onChange={(e) => setDocumentCode(e.target.value)}
              placeholder="VD: 134/KH-ĐHV"
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-mono text-mono-sm text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
            />
          </label>

          <label className="flex flex-col gap-1" htmlFor="doc-type-select">
            <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
              Loại văn bản
            </span>
            <select
              id="doc-type-select"
              name="documentType"
              disabled={!canEdit}
              value={documentType}
              onChange={(e) => setDocumentType(e.target.value)}
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3 pr-9 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
            >
              {docTypeOptions.map((dt) => (
                <option key={dt} value={dt}>
                  {dt}
                </option>
              ))}
            </select>
          </label>
        </div>

        <label className="flex flex-col gap-1" htmlFor="doc-issuing-body-input">
          <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
            Đơn vị ban hành
          </span>
          <input
            id="doc-issuing-body-input"
            name="issuingBody"
            type="text"
            disabled={!canEdit}
            value={issuingBody}
            onChange={(e) => setIssuingBody(e.target.value)}
            placeholder="Để trống nếu chưa xác minh"
            className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
          />
        </label>

        <label className="flex flex-col gap-1" htmlFor="doc-issued-date-input">
          <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
            Ngày ban hành
          </span>
          <VnDateInput
            id="doc-issued-date-input"
            name="issuedDate"
            disabled={!canEdit}
            value={issuedDate}
            onChange={setIssuedDate}
            onValidityChange={(valid) => setDateValidity((prev) => ({ ...prev, issued: valid }))}
          />
        </label>

        {/* Redesigned "Thời hạn & Hiệu lực" — title on own line, 4 clean independent rows */}
        <section className="pt-3 border-t border-slate-100 dark:border-neutral-800 flex flex-col gap-3">
          <h3 className="font-title text-title-md text-slate-900 dark:text-white">
            Thời hạn &amp; Hiệu lực
          </h3>

          <dl className="flex flex-col gap-2 text-body-md rounded-xl bg-slate-50/70 dark:bg-neutral-900/50 border border-slate-200/70 dark:border-neutral-800 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                Hiệu lực
              </dt>
              <dd className="flex flex-wrap justify-end">
                <StatusBadge tone={getValidityBadgeTone(liveValidity.validityStatus)} icon={null}>
                  {liveValidity.validityLabel}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                Phát hành
              </dt>
              <dd className="flex flex-wrap justify-end">
                <StatusBadge tone={wfMeta.tone} icon={null}>
                  {wfMeta.label}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                Kiểm duyệt
              </dt>
              <dd className="flex flex-wrap justify-end">
                <StatusBadge tone={revMeta.tone} icon={null}>
                  {revMeta.label}
                </StatusBadge>
              </dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                Phiên bản
              </dt>
              <dd className="font-mono text-[12px] text-slate-700 dark:text-neutral-200">
                v{doc.versionNumber || 1} · Chỉ mục v{doc.activeIndexVersion || 1}
              </dd>
            </div>
          </dl>

          <label className="flex flex-col gap-1" htmlFor="doc-validity-mode-select">
            <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400">
              Chế độ thời hạn
            </span>
            <select
              id="doc-validity-mode-select"
              disabled={!canEdit}
              value={validityMode === 'CONFLICT' ? 'BOUNDED' : validityMode}
              onChange={(e) => handleValidityModeChange(e.target.value)}
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3 pr-9 py-1.5 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
            >
              {VALIDITY_MODE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          {pendingModeConfirm && (
            <div className="rounded-xl border border-amber-200 dark:border-amber-500/30 bg-amber-50/90 dark:bg-amber-500/10 p-3 flex flex-col gap-2">
              <p className="font-body text-[12px] text-amber-900 dark:text-amber-200">
                Chế độ mới có thể không dùng các mốc ngày đang nhập. Bạn muốn giữ hay xóa các ngày đó?
              </p>
              <div className="flex flex-wrap gap-1.5">
                <Button size="sm" variant="secondary" onClick={() => applyModeConfirm(false)}>
                  Giữ nguyên ngày
                </Button>
                <Button size="sm" variant="danger" onClick={() => applyModeConfirm(true)}>
                  Xóa ngày không dùng
                </Button>
                <Button size="sm" variant="subtle" onClick={() => setPendingModeConfirm(null)}>
                  Hủy
                </Button>
              </div>
            </div>
          )}

          <div className="flex flex-col gap-2.5">
            <label className="flex flex-col gap-1" htmlFor="doc-effective-from-input">
              <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400">
                Hiệu lực từ ngày
              </span>
              <VnDateInput
                id="doc-effective-from-input"
                name="effectiveFrom"
                disabled={!canEdit}
                value={effectiveFrom}
                onChange={(val) => {
                  setEffectiveFrom(val);
                  if (validityMode === 'CONFLICT') setValidityMode('BOUNDED');
                }}
                onValidityChange={(valid) => setDateValidity((prev) => ({ ...prev, from: valid }))}
              />
            </label>
            <label className="flex flex-col gap-1" htmlFor="doc-effective-to-input">
              <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400">
                Hết hạn ngày
              </span>
              <VnDateInput
                id="doc-effective-to-input"
                name="effectiveTo"
                disabled={!canEdit}
                value={effectiveTo}
                onChange={(val) => {
                  setEffectiveTo(val);
                  if (validityMode === 'CONFLICT') setValidityMode('BOUNDED');
                }}
                onValidityChange={(valid) => setDateValidity((prev) => ({ ...prev, to: valid }))}
              />
            </label>
          </div>

          {hasInvertedRange && (
            <p className="font-body text-[12px] text-rose-600 dark:text-rose-400">
              Ngày bắt đầu hiệu lực phải nhỏ hơn hoặc bằng ngày hết hạn.
            </p>
          )}

          <label className="flex flex-col gap-1" htmlFor="doc-validity-note-input">
            <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400">
              Ghi chú thời hạn
            </span>
            <input
              id="doc-validity-note-input"
              name="validityNote"
              type="text"
              disabled={!canEdit}
              value={validityNote}
              onChange={(e) => setValidityNote(e.target.value)}
              placeholder="VD: Học kỳ II năm học 2026 - 2027"
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
            />
          </label>

          {provenanceEntries.length > 0 && (
            <details className="rounded-xl border border-slate-200/80 dark:border-neutral-800 px-3 py-2">
              <summary className="cursor-pointer font-label text-[12px] text-slate-600 dark:text-neutral-300 select-none">
                Bằng chứng trích xuất tự động ({provenanceEntries.length})
              </summary>
              <ul className="mt-2 flex flex-col gap-1.5 text-[11px] font-body text-slate-500 dark:text-neutral-400">
                {provenanceEntries.map(([field, info]) => (
                  <li key={field} className="break-words">
                    <span className="font-mono text-slate-700 dark:text-neutral-200">{field}</span>:{' '}
                    {info.evidence_excerpt || `đề xuất ${info.conflict_candidate}`}
                  </li>
                ))}
              </ul>
            </details>
          )}
        </section>

        <label className="flex flex-col gap-1" htmlFor="doc-signer-input">
          <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
            Người ký
          </span>
          <input
            id="doc-signer-input"
            name="signer"
            type="text"
            disabled={!canEdit}
            value={signer}
            onChange={(e) => setSigner(e.target.value)}
            placeholder="VD: PGS. TS. Trần Bá Tiến"
            className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
          />
        </label>

        <label className="flex flex-col gap-1" htmlFor="doc-recipients-input">
          <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
            Nơi nhận / Đối tượng áp dụng
          </span>
          <textarea
            id="doc-recipients-input"
            name="recipients"
            rows={2}
            disabled={!canEdit}
            value={recipients}
            onChange={(e) => setRecipients(e.target.value)}
            placeholder="VD: Các đơn vị đào tạo; Sinh viên K64–K67"
            className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
          />
        </label>

        <label className="flex flex-col gap-1" htmlFor="doc-scope-select">
          <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
            Phạm vi truy cập
          </span>
          <select
            id="doc-scope-select"
            name="accessScope"
            disabled={!canEdit}
            value={accessScope}
            onChange={(e) => setAccessScope(e.target.value)}
            className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3 pr-9 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none disabled:opacity-60"
          >
            {ACCESS_SCOPES.map((scope) => (
              <option key={scope.value} value={scope.value}>
                {scope.label}
              </option>
            ))}
          </select>
        </label>

        {/* Related Documents Panel */}
        <RelatedDocumentsPanel
          relations={relations}
          loading={relationsLoading}
          canManage={canEdit}
          currentDocId={doc.id}
          availableDocs={documents}
          onOpenSourceSection={handleOpenSourceSection}
          onCreateRelation={handleCreateRelation}
          onUpdateRelation={handleUpdateRelation}
        />

        {/* File Stats */}
        <div className="flex flex-col gap-2 pt-3 border-t border-slate-100 dark:border-neutral-800 text-body-md">
          <div className="flex items-center justify-between gap-2">
            <span className="text-slate-500 dark:text-neutral-400">Tệp gốc</span>
            <span className="font-mono text-mono-sm text-slate-800 dark:text-neutral-200 truncate max-w-[200px]">
              {doc.originalFilename}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-slate-500 dark:text-neutral-400">Nguồn</span>
            <span className="font-label text-label-md text-slate-900 dark:text-neutral-100 text-right">
              {doc.source}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-slate-500 dark:text-neutral-400">Dung lượng</span>
            <span className="font-mono text-mono-sm text-slate-800 dark:text-neutral-200 tabular-nums">
              {doc.fileSize}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-slate-500 dark:text-neutral-400">Cập nhật</span>
            <span className="font-mono text-mono-sm text-slate-800 dark:text-neutral-200 tabular-nums">
              {doc.updatedAt}
            </span>
          </div>
          <div className="flex items-center justify-between gap-2">
            <span className="text-slate-500 dark:text-neutral-400">Lượt trích dẫn AI</span>
            <span className="font-label text-label-md text-blue-600 dark:text-blue-400 tabular-nums">
              {doc.citationCount} lượt
            </span>
          </div>
        </div>

        {/* Governance & Maintenance */}
        {!IS_MOCK_MODE && canEdit && (
          <div className="flex flex-col gap-2.5 pt-3 border-t border-slate-100 dark:border-neutral-800">
            <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
              Phê duyệt &amp; vòng đời văn bản
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                size="sm"
                icon="verified"
                disabled={workflowBusy}
                onClick={() => handleWorkflow('approve_publish')}
              >
                Duyệt &amp; phát hành
              </Button>
              <Button
                variant="danger"
                size="sm"
                icon="block"
                disabled={workflowBusy || doc.workflowStatus === 'REVOKED'}
                onClick={() => handleWorkflow('revoke', 'Thu hồi bởi người quản lý')}
              >
                Thu hồi
              </Button>
              <Button variant="subtle" size="sm" icon="history" onClick={handleOpenRevisions}>
                Lịch sử phiên bản
              </Button>
            </div>

            <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400 pt-1">
              Bảo trì chỉ mục (tách riêng chi phí)
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="subtle"
                size="sm"
                icon="sync"
                disabled={reprocessing || isProcessingDoc}
                onClick={() => handleReprocess('update_payload', false)}
              >
                Đồng bộ metadata/quyền
              </Button>
              <Button
                variant="subtle"
                size="sm"
                icon="auto_fix_high"
                disabled={reprocessing || isProcessingDoc}
                onClick={() => handleReprocess('reextract_metadata', false)}
              >
                Rà lại metadata
              </Button>
              <Button
                variant="subtle"
                size="sm"
                icon="hub"
                disabled={reprocessing || isProcessingDoc}
                onClick={() => handleReprocess('reindex_sections', false)}
              >
                Tái lập vector từ nội dung
              </Button>
              <Button
                variant="subtle"
                size="sm"
                icon="refresh"
                disabled={reprocessing || isProcessingDoc}
                onClick={() => handleReprocess('full', false)}
              >
                Đọc lại tệp gốc
              </Button>
            </div>
            {canForceOcr && (
              <div className="flex items-center gap-2 pt-1">
                <input
                  type="text"
                  value={ocrPagesInput}
                  onChange={(e) => setOcrPagesInput(e.target.value)}
                  placeholder="Trang OCR (VD: 1, 3)"
                  aria-label="Danh sách số trang cần OCR"
                  className="flex-1 min-w-0 rounded-lg bg-slate-50 dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 px-2.5 py-1.5 font-mono text-[12px]"
                />
                <Button
                  variant="secondary"
                  size="sm"
                  icon="document_scanner"
                  disabled={reprocessing || isProcessingDoc}
                  onClick={() => handleReprocess('ocr_pages', false)}
                >
                  OCR chọn trang
                </Button>
              </div>
            )}
          </div>
        )}

        {/* Processing Logs */}
        {doc.processingLogs?.length > 0 && (
          <div className="pt-3 border-t border-slate-100 dark:border-neutral-800 flex flex-col gap-2.5">
            <h3 className="font-title text-title-md text-slate-900 dark:text-white">
              Nhật ký xử lý
            </h3>
            <ol className="relative border-l-2 border-slate-200 dark:border-neutral-800 ml-2 pl-4 flex flex-col gap-3">
              {doc.processingLogs.slice(0, 12).map((lg) => (
                <li key={lg.id} className="relative flex flex-col gap-0.5">
                  <span
                    className={`absolute -left-[22px] top-1.5 w-2.5 h-2.5 rounded-full ring-4 ${
                      lg.status === 'FAILED'
                        ? 'bg-rose-500 ring-rose-100 dark:ring-rose-500/30'
                        : 'bg-blue-600 dark:bg-blue-400 ring-blue-100 dark:ring-blue-500/30'
                    }`}
                    aria-hidden="true"
                  />
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-[11px] font-semibold text-blue-600 dark:text-blue-400">
                      {lg.stage}
                    </span>
                    <span className="font-mono text-[11px] text-slate-400">{lg.createdAt}</span>
                  </div>
                  <span className="font-body text-label-sm text-slate-600 dark:text-neutral-300 leading-relaxed">
                    {lg.message}
                  </span>
                </li>
              ))}
            </ol>
          </div>
        )}

        {/* Danger Zone */}
        {canEdit && (
          <div className="pt-3 border-t border-rose-200/70 dark:border-rose-500/25 flex flex-col gap-2">
            <h3 className="font-title text-title-md text-slate-900 dark:text-white">
              Gỡ bỏ văn bản
            </h3>
            <p className="font-body text-[12px] text-slate-500 dark:text-neutral-400">
              Xóa khỏi kho tri thức để AI ngừng trích dẫn văn bản này.
            </p>
            <Button
              variant="danger"
              size="sm"
              icon="delete_outline"
              className="self-start"
              onClick={() => setConfirmDeleteOpen(true)}
            >
              Xóa khỏi bộ nhớ AI
            </Button>
          </div>
        )}
      </div>

      {/* Fixed Footer Save Button — always reachable, never hides last field, disabled on no-op! */}
      {canEdit && (
        <div className="shrink-0 px-5 py-3 border-t border-slate-200/80 dark:border-neutral-800 bg-slate-50/90 dark:bg-neutral-950/90 flex items-center justify-between gap-3">
          <span className="font-body text-[12px] text-slate-500 dark:text-neutral-400 truncate">
            {isDossierDirty
              ? `Có ${changedFieldCount} trường chưa lưu`
              : 'Hồ sơ đã đồng bộ'}
          </span>
          <Button
            variant="primary"
            size="sm"
            icon="save"
            disabled={saving || !isDossierDirty || hasDossierError}
            onClick={handleSaveDossier}
          >
            {saving ? 'Đang lưu...' : 'Lưu thay đổi'}
          </Button>
        </div>
      )}
    </aside>
  );

  return (
    <div className="flex-1 min-h-0 flex flex-col max-w-[1480px] w-full mx-auto px-4 sm:px-6 lg:px-8 pt-4 sm:pt-5 lg:pb-5 gap-4">
      {/* Compact Header */}
      <header className="shrink-0 flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Link
            to="/documents"
            className="inline-flex items-center gap-1.5 text-blue-600 dark:text-blue-400 hover:underline rounded-lg font-label text-label-md"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
              arrow_back
            </span>
            <span>Quay lại danh sách văn bản</span>
          </Link>
          <Button variant="secondary" size="sm" icon="forum" onClick={handleTryAsk}>
            Hỏi thử văn bản này
          </Button>
        </div>

        <div className="flex items-start gap-3 min-w-0">
          <div
            className={`w-10 h-10 rounded-xl ring-1 ring-inset flex items-center justify-center shrink-0 mt-0.5 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
          >
            <span className="material-symbols-outlined text-[22px]" aria-hidden="true">
              {visual.icon}
            </span>
          </div>
          <div className="flex flex-col gap-1.5 min-w-0 flex-1">
            <h1 className="font-display text-headline-md text-slate-900 dark:text-white break-words leading-snug">
              {title || doc.title}
            </h1>
            <div className="flex flex-wrap items-center gap-2">
              {documentCode.trim() && (
                <span className="font-mono text-mono-sm px-2 py-0.5 rounded-lg bg-slate-100 dark:bg-neutral-800 text-slate-800 dark:text-neutral-100 border border-slate-200 dark:border-neutral-700">
                  {documentCode.trim()}
                </span>
              )}
              <span
                className={`font-label text-label-sm px-2 py-0.5 rounded-lg border ${getDocTypeBadgeClass(
                  documentType
                )}`}
              >
                {documentType}
              </span>
              <StatusBadge tone={getValidityBadgeTone(liveValidity.validityStatus)} icon={null}>
                {liveValidity.validityLabel}
              </StatusBadge>
              <StatusBadge
                tone={
                  doc.status === 'INDEXED'
                    ? 'ready'
                    : doc.status === 'FAILED'
                      ? 'failed'
                      : 'processing'
                }
              >
                {doc.status === 'INDEXED'
                  ? 'AI đã học xong'
                  : doc.status === 'FAILED'
                    ? 'Lỗi xử lý'
                    : 'Đang đọc văn bản...'}
              </StatusBadge>
            </div>
          </div>
        </div>

        {banner && (
          <StatusBanner tone={banner.tone} message={banner.message} onClose={() => setBanner(null)} />
        )}

        {doc.status === 'FAILED' && (
          <section className="rounded-2xl bg-rose-50/90 dark:bg-rose-500/10 border border-rose-200 dark:border-rose-500/30 p-3.5 flex flex-col gap-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-body text-body-md text-rose-800 dark:text-rose-200 font-medium">
                {failedErr?.summary || 'Không thể hoàn tất xử lý tài liệu này.'}
              </span>
              {!IS_MOCK_MODE && canEdit && (
                <Button
                  variant="secondary"
                  size="sm"
                  icon="refresh"
                  disabled={reprocessing || isProcessingDoc}
                  onClick={() => handleReprocess('full', false)}
                >
                  Xử lý lại (Tự động)
                </Button>
              )}
            </div>
            {isAdmin && failedErr?.detail && (
              <details>
                <summary className="cursor-pointer font-label text-[12px] text-rose-700 dark:text-rose-300">
                  Chi tiết kỹ thuật (Quản trị viên)
                </summary>
                <pre className="mt-1.5 font-mono text-[11px] whitespace-pre-wrap break-words max-h-32 overflow-y-auto">
                  {failedErr.detail}
                </pre>
              </details>
            )}
          </section>
        )}

        {/* Mobile / Narrow Tabs (< lg) — preserves draft state across tab switches */}
        <div
          className="lg:hidden grid grid-cols-2 gap-1 p-1 rounded-xl bg-slate-100 dark:bg-neutral-900 border border-slate-200 dark:border-neutral-800"
          role="tablist"
          aria-label="Chuyển vùng xem"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mobileTab === 'content'}
            onClick={() => setMobileTab('content')}
            className={`py-2 px-3 rounded-lg font-label text-label-md transition-colors ${
              mobileTab === 'content'
                ? 'bg-white dark:bg-[#1C1C1C] text-blue-700 dark:text-blue-300 shadow-xs'
                : 'text-slate-600 dark:text-neutral-400'
            }`}
          >
            Nội dung ({sections.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mobileTab === 'dossier'}
            onClick={() => setMobileTab('dossier')}
            className={`py-2 px-3 rounded-lg font-label text-label-md transition-colors ${
              mobileTab === 'dossier'
                ? 'bg-white dark:bg-[#1C1C1C] text-blue-700 dark:text-blue-300 shadow-xs'
                : 'text-slate-600 dark:text-neutral-400'
            }`}
          >
            Hồ sơ &amp; Liên quan
          </button>
        </div>
      </header>

      {/* Desktop: two independent scrollable panes; Mobile: tabbed natural scroll */}
      <div className="flex-1 min-h-0 flex flex-col lg:flex-row gap-5 lg:overflow-hidden pb-20 lg:pb-0">
        <div className={`${mobileTab === 'content' ? 'flex' : 'hidden'} lg:flex flex-1 min-w-0 min-h-0`}>
          {contentPane}
        </div>
        <div className={`${mobileTab === 'dossier' ? 'flex' : 'hidden'} lg:flex lg:min-h-0 shrink-0`}>
          {dossierPane}
        </div>
      </div>

      {/* Large Reader/Editor Modal */}
      <SectionReaderModal
        open={Boolean(activeModalEntry)}
        section={activeModalEntry?.section || null}
        sectionIndex={readerDraftSection ? sections.length : readerIndex ?? 0}
        totalFiltered={readerDraftSection ? sections.length + 1 : filteredSections.length}
        canEdit={canEdit}
        saving={readerSaving}
        hasPrev={!readerDraftSection && readerIndex !== null && readerIndex > 0}
        hasNext={
          !readerDraftSection &&
          readerIndex !== null &&
          readerIndex < filteredSections.length - 1
        }
        startInEditMode={readerStartEdit}
        onClose={closeSectionReader}
        onPrev={() => setReaderIndex((i) => Math.max(0, (i ?? 0) - 1))}
        onNext={() =>
          setReaderIndex((i) => Math.min(filteredSections.length - 1, (i ?? 0) + 1))
        }
        onSaveSection={handleSaveSectionModal}
        onSaveDisplayHeading={handleSaveDisplayHeadingOnly}
        onDeleteSection={handleDeleteSectionModal}
        onViewSource={(sec) =>
          setActiveCitation({
            docId: doc.id,
            docTitle: doc.title,
            documentCode: doc.documentCode,
            location: sec.location,
            excerpt: sec.content,
            sectionId: sec.stableSectionId || sec.id,
            stableSectionId: sec.stableSectionId || sec.id,
            contentHash: sec.contentHash,
            documentVersion: doc.versionNumber || 1,
            sourceKind: sec.sourceKind || 'EXTRACTED_TEXT',
          })
        }
        returnFocusRef={activeCardRef}
      />

      <SourceExcerptModal
        citation={activeCitation}
        onClose={() => setActiveCitation(null)}
        canViewDocument={false}
      />

      <Modal
        open={revisionsOpen}
        onClose={() => setRevisionsOpen(false)}
        title="Lịch sử phiên bản & phê duyệt"
        maxWidth="max-w-lg"
        footer={
          <Button variant="primary" onClick={() => setRevisionsOpen(false)}>
            Đóng
          </Button>
        }
      >
        {revisions.length === 0 ? (
          <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
            Chưa có bản ghi thay đổi nào.
          </p>
        ) : (
          <ul className="flex flex-col gap-2.5 max-h-80 overflow-y-auto">
            {revisions.map((rev) => (
              <li
                key={rev.id}
                className="rounded-xl border border-slate-200 dark:border-neutral-800 p-3 flex flex-col gap-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[11px] font-semibold text-blue-600 dark:text-blue-400">
                    v{rev.versionNumber} · {rev.action}
                  </span>
                  <span className="font-mono text-[11px] text-slate-400">
                    {rev.createdAt?.slice(0, 19).replace('T', ' ')}
                  </span>
                </div>
                <span className="font-body text-label-sm text-slate-600 dark:text-neutral-300">
                  {rev.actorName ? `Người thao tác: ${rev.actorName}` : ''}
                  {rev.note ? ` — ${rev.note}` : ''}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Modal>

      <Modal
        open={confirmDeleteOpen}
        onClose={() => setConfirmDeleteOpen(false)}
        title="Xác nhận xóa văn bản"
        maxWidth="max-w-md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmDeleteOpen(false)}>
              Hủy
            </Button>
            <Button variant="danger" icon="delete_outline" onClick={handleDelete}>
              Xóa vĩnh viễn
            </Button>
          </>
        }
      >
        <p className="font-body text-body-md text-slate-600 dark:text-neutral-300">
          Văn bản <strong className="text-slate-900 dark:text-white">{doc.title}</strong> sẽ bị gỡ
          khỏi kho tri thức ngay lập tức.
        </p>
      </Modal>
    </div>
  );
}

export default DocumentDetailPage;
