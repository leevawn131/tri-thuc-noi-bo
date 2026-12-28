import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import { ACCESS_SCOPES, DOCUMENT_TYPES } from '../../services/mockData.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import Modal from '../../components/Modal.jsx';
import { EmptyState, LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import { getFileVisual } from '../../utils/fileVisuals.js';
import {
  computeValidityClient,
  formatProcessingError,
  getDocTypeBadgeClass,
  getReviewBadgeMeta,
  getValidityBadgeTone,
  getWorkflowBadgeMeta,
} from '../../utils/documentMetadata.js';
import { documentService } from '../../services/documentService.js';

export function DocumentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';
  const {
    documents,
    getDocumentDetail,
    updateDocument,
    updateDocumentWorkflow,
    reprocessDocument,
    deleteDocument,
  } = useKnowledge();

  const doc = documents.find((d) => d.id === id);

  const [title, setTitle] = useState(doc?.title || '');
  const [documentCode, setDocumentCode] = useState(doc?.documentCode || '');
  const [documentType, setDocumentType] = useState(
    doc?.documentType || doc?.category || DOCUMENT_TYPES[0]
  );
  const [summary, setSummary] = useState(doc?.summary || '');
  const [issuingBody, setIssuingBody] = useState(doc?.issuingBody || '');
  const [issuedDate, setIssuedDate] = useState(doc?.issuedDate || '');
  const [effectiveFrom, setEffectiveFrom] = useState(doc?.effectiveFrom || '');
  const [effectiveTo, setEffectiveTo] = useState(doc?.effectiveTo || '');
  const [validityNote, setValidityNote] = useState(doc?.validityNote || '');
  const [signer, setSigner] = useState(doc?.signer || '');
  const [recipients, setRecipients] = useState(doc?.recipients || '');
  const [accessScope, setAccessScope] = useState(doc?.accessScope || 'ALL');
  const [sections, setSections] = useState(doc?.sections || []);

  const [loadingDetail, setLoadingDetail] = useState(!IS_MOCK_MODE);
  const [saving, setSaving] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);
  const [workflowBusy, setWorkflowBusy] = useState(false);
  const [revisionsOpen, setRevisionsOpen] = useState(false);
  const [revisions, setRevisions] = useState([]);
  const [banner, setBanner] = useState(null);
  const [confirmDeleteOpen, setConfirmDeleteOpen] = useState(false);
  const prevDocStatusRef = useRef({ id: null, status: null });

  useEffect(() => {
    if (IS_MOCK_MODE) return undefined;
    let active = true;
    setLoadingDetail(true);
    getDocumentDetail(id)
      .catch((err) => {
        if (active) {
          setBanner({ tone: 'error', message: err.message || 'Không thể tải chi tiết văn bản.' });
        }
      })
      .finally(() => {
        if (active) setLoadingDetail(false);
      });
    return () => {
      active = false;
    };
  }, [id, getDocumentDetail]);

  useEffect(() => {
    if (doc) {
      setTitle(doc.title || '');
      setDocumentCode(doc.documentCode || '');
      setDocumentType(doc.documentType || doc.category || DOCUMENT_TYPES[0]);
      setSummary(doc.summary || '');
      setIssuingBody(doc.issuingBody || '');
      setIssuedDate(doc.issuedDate || '');
      setEffectiveFrom(doc.effectiveFrom || '');
      setEffectiveTo(doc.effectiveTo || '');
      setValidityNote(doc.validityNote || '');
      setSigner(doc.signer || '');
      setRecipients(doc.recipients || '');
      setAccessScope(doc.accessScope || 'ALL');
      setSections(doc.sections || []);
    }
  }, [doc]);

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

  const liveValidity = useMemo(
    () => computeValidityClient(effectiveFrom, effectiveTo, validityNote, doc?.validityMode),
    [effectiveFrom, effectiveTo, validityNote, doc?.validityMode]
  );
  const wfMeta = getWorkflowBadgeMeta(doc?.workflowStatus || 'PUBLISHED');
  const revMeta = getReviewBadgeMeta(doc?.reviewStatus || 'LEGACY_UNVERIFIED');
  const failedErr = doc?.status === 'FAILED' ? formatProcessingError(doc?.errorMessage) : null;

  if (loadingDetail && !doc) {
    return (
      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
        <LoadingState message="Đang tải nội dung chi tiết văn bản..." />
      </main>
    );
  }

  if (!doc) {
    return (
      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8">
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

  function handleSectionChange(sectionId, field, value) {
    setSections((prev) =>
      prev.map((sec) => (sec.id === sectionId ? { ...sec, [field]: value } : sec))
    );
  }

  function handleAddSection() {
    const nextNum = sections.length + 1;
    setSections((prev) => [
      ...prev,
      {
        id: `sec-${Date.now()}`,
        location: `Bổ sung · Mục ${nextNum}`,
        heading: 'Nội dung bổ sung mới',
        content: '',
      },
    ]);
  }

  function handleRemoveSection(sectionId) {
    setSections((prev) => prev.filter((sec) => sec.id !== sectionId));
  }

  async function handleSave() {
    setBanner(null);
    const trimmedTitle = title.trim();
    if (!trimmedTitle) {
      setBanner({ tone: 'error', message: 'Tiêu đề văn bản không được để trống.' });
      return;
    }
    if (effectiveFrom && effectiveTo && effectiveFrom > effectiveTo) {
      setBanner({
        tone: 'error',
        message: 'Ngày bắt đầu hiệu lực phải nhỏ hơn hoặc bằng ngày hết hạn.',
      });
      return;
    }

    setSaving(true);
    try {
      await updateDocument(doc.id, {
        title: trimmedTitle,
        documentCode: documentCode.trim(),
        documentType,
        category: documentType,
        summary: summary.trim(),
        issuingBody: issuingBody.trim(),
        issuedDate: issuedDate || null,
        effectiveFrom: effectiveFrom || null,
        effectiveTo: effectiveTo || null,
        validityNote: validityNote.trim(),
        signer: signer.trim(),
        recipients: recipients.trim(),
        accessScope,
        sections,
        ...(IS_MOCK_MODE ? liveValidity : {}),
      });
      setBanner({
        tone: 'success',
        message:
          'Đã lưu hồ sơ văn bản và nội dung mới. Trợ lý AI sẽ cập nhật lại chỉ mục tìm kiếm ngay lập tức.',
      });
      window.setTimeout(() => setBanner(null), 4000);
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể lưu thay đổi văn bản.',
      });
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete() {
    try {
      await deleteDocument(doc.id);
      navigate('/documents');
    } catch (err) {
      setConfirmDeleteOpen(false);
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể xóa văn bản.',
      });
    }
  }

  function handleTryAsk() {
    const firstHeading = sections[0]?.heading || doc.title;
    navigate('/chat', {
      state: { prefillQuestion: `Tóm tắt và nội dung chính về "${firstHeading}" như thế nào?` },
    });
  }

  async function handleReprocess(mode = 'full', forceOcr = false) {
    setReprocessing(true);
    setBanner(null);
    try {
      await reprocessDocument(doc.id, { mode, forceOcr });
      const labels = {
        update_payload: 'Đã xếp hàng đồng bộ quyền & metadata trên Qdrant (giữ nguyên vector).',
        reindex_sections: 'Đã xếp hàng tái lập chỉ mục từ nội dung đã lưu (không tải lại file gốc).',
        reextract_metadata: 'Đã xếp hàng trích xuất lại metadata từ nội dung (không OCR/embedding).',
        full: forceOcr
          ? 'Đã xếp hàng đọc lại tệp gốc và ép OCR toàn bộ trang.'
          : 'Đã xếp hàng đọc lại tệp gốc theo cơ chế tự động OCR.',
      };
      setBanner({ tone: 'info', message: labels[mode] || labels.full });
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể yêu cầu xử lý lại văn bản.',
      });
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

  const lowerFilename = (doc.originalFilename || doc.title || '').toLowerCase();
  const canForceOcr =
    lowerFilename.endsWith('.pdf') ||
    ['.png', '.jpg', '.jpeg'].some((ext) => lowerFilename.endsWith(ext)) ||
    doc.status === 'FAILED';
  const isProcessingDoc = doc.status === 'PENDING' || doc.status === 'PROCESSING';
  const visual = getFileVisual(doc.originalFilename || doc.title);

  return (
    <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 flex flex-col gap-6">
      {/* Contextual Back Link & Header */}
      <section className="flex flex-col gap-4">
        <div>
          <Link
            to="/documents"
            className="inline-flex items-center gap-1.5 text-blue-600 dark:text-blue-400 hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 rounded-lg font-label text-label-md"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
              arrow_back
            </span>
            <span>Quay lại danh sách văn bản</span>
          </Link>
        </div>

        <div className="flex flex-col md:flex-row md:items-start justify-between gap-4">
          <div className="flex items-start gap-3.5 min-w-0">
            <div
              className={`w-12 h-12 rounded-2xl ring-1 ring-inset flex items-center justify-center shrink-0 mt-0.5 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
            >
              <span className="material-symbols-outlined text-[24px]" aria-hidden="true">
                {visual.icon}
              </span>
            </div>
            <div className="flex flex-col gap-2 min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                {documentCode.trim() && (
                  <span className="font-mono text-mono-sm px-2.5 py-0.5 rounded-lg bg-slate-100 dark:bg-neutral-800 text-slate-800 dark:text-neutral-100 border border-slate-200 dark:border-neutral-700">
                    {documentCode.trim()}
                  </span>
                )}
                <span
                  className={`font-label text-label-sm px-2.5 py-0.5 rounded-lg border ${getDocTypeBadgeClass(
                    documentType
                  )}`}
                >
                  {documentType}
                </span>
                <StatusBadge tone={getValidityBadgeTone(liveValidity.validityStatus)} icon={null}>
                  {liveValidity.validityLabel}
                </StatusBadge>
                <StatusBadge tone={wfMeta.tone} icon={null}>
                  {wfMeta.label}
                </StatusBadge>
                <StatusBadge tone={revMeta.tone} icon={null}>
                  {revMeta.label}
                </StatusBadge>
                <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-100 dark:bg-neutral-800 text-slate-600 dark:text-neutral-300">
                  v{doc.versionNumber || 1}
                </span>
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
              <h1 className="font-display text-headline-lg text-slate-900 dark:text-white text-balance break-words">
                {title || doc.title}
              </h1>
              <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 text-pretty">
                Kiểm tra và chỉnh sửa thông tin hành chính, phần tóm tắt hoặc từng mục nội dung để AI trả lời và trích dẫn chính xác nhất.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2.5 shrink-0">
            <Button variant="secondary" icon="forum" onClick={handleTryAsk}>
              Hỏi thử văn bản này
            </Button>
            <Button variant="primary" icon="save" onClick={handleSave} disabled={saving}>
              {saving ? 'Đang cập nhật...' : 'Lưu & cập nhật AI'}
            </Button>
          </div>
        </div>
      </section>

      {banner && (
        <StatusBanner tone={banner.tone} message={banner.message} onClose={() => setBanner(null)} />
      )}

      {doc.status === 'FAILED' && (
        <section
          aria-label="Chi tiết lỗi xử lý"
          className="rounded-2xl bg-rose-50/90 dark:bg-rose-500/10 border border-rose-200 dark:border-rose-500/30 p-4 sm:p-5 flex flex-col gap-3"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-start gap-2.5 min-w-0 flex-1">
              <span
                className="material-symbols-outlined text-[22px] text-rose-600 dark:text-rose-400 shrink-0 mt-0.5"
                aria-hidden="true"
              >
                error
              </span>
              <div className="flex flex-col gap-1 min-w-0">
                <h2 className="font-title text-title-md text-rose-800 dark:text-rose-200">
                  Tài liệu xử lý thất bại
                </h2>
                <p className="font-body text-body-md text-rose-800 dark:text-rose-200 font-medium">
                  {failedErr?.summary || 'Không thể hoàn tất xử lý tài liệu này.'}
                </p>
                <p className="font-body text-label-sm text-rose-700 dark:text-rose-300">
                  {failedErr?.suggestion || 'Thử nhấn "Xử lý lại" hoặc liên hệ Quản trị viên nếu lỗi lặp lại.'}
                </p>
              </div>
            </div>
            {!IS_MOCK_MODE && (
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                <Button
                  variant="secondary"
                  size="sm"
                  icon="refresh"
                  disabled={reprocessing || isProcessingDoc}
                  onClick={() => handleReprocess('full', false)}
                >
                  Xử lý lại (Tự động)
                </Button>
                {canForceOcr && (
                  <Button
                    variant="danger"
                    size="sm"
                    icon="document_scanner"
                    disabled={reprocessing || isProcessingDoc}
                    onClick={() => handleReprocess('ocr_pages', true)}
                  >
                    Ép OCR toàn trang
                  </Button>
                )}
              </div>
            )}
          </div>
          {isAdmin && failedErr?.detail && (
            <details>
              <summary className="cursor-pointer font-label text-[12px] text-rose-700 dark:text-rose-300 hover:underline select-none">
                Chi tiết kỹ thuật (dành cho Quản trị viên)
              </summary>
              <pre className="mt-2 font-mono text-[12px] text-rose-700 dark:text-rose-300/90 bg-white/75 dark:bg-neutral-950/60 border border-rose-200/70 dark:border-rose-500/20 rounded-xl p-3 whitespace-pre-wrap break-words max-h-40 overflow-y-auto">
                {failedErr.detail}
              </pre>
            </details>
          )}
        </section>
      )}

      {/* Two-Column Content + Metadata Dossier */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Left: Summary + Editable Sections */}
        <section
          className="lg:col-span-8 flex flex-col gap-5"
          aria-label="Tóm tắt và nội dung văn bản"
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
              <span className="font-label text-[11px] px-2.5 py-0.5 rounded-full bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200/70 dark:border-blue-500/30">
                AI tự động tóm tắt · Có thể chỉnh sửa
              </span>
            </div>
            <label htmlFor="doc-summary-input" className="sr-only">
              Tóm tắt nội dung văn bản
            </label>
            <textarea
              id="doc-summary-input"
              name="summary"
              rows={4}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              placeholder="Tóm tắt ngắn gọn mục đích, nội dung chính, thời hạn và đối tượng áp dụng của văn bản..."
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2.5 font-body text-body-md text-slate-800 dark:text-neutral-100 focus:bg-white dark:focus:bg-neutral-900 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none transition-colors"
            />
          </article>

          {/* Editable Sections */}
          <div className="flex flex-col gap-3.5">
            <div className="flex items-center justify-between gap-3">
              <h2 className="font-headline text-headline-md text-slate-900 dark:text-white">
                Nội dung chi tiết AI đang ghi nhớ ({sections.length} mục)
              </h2>
              <Button variant="subtle" size="sm" icon="add" onClick={handleAddSection}>
                Thêm mục mới
              </Button>
            </div>

            {sections.map((section, idx) => (
              <article
                key={section.id || `sec-${idx}`}
                className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 sm:p-5 shadow-card flex flex-col gap-3"
              >
                <header className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2 flex-1 min-w-0">
                    <span className="font-mono text-[11px] px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-neutral-800 text-slate-600 dark:text-neutral-300 shrink-0">
                      {section.location}
                    </span>
                    <input
                      id={`section-heading-${section.id || idx}`}
                      name={`sectionHeading_${section.id || idx}`}
                      type="text"
                      value={section.heading}
                      onChange={(e) =>
                        handleSectionChange(section.id, 'heading', e.target.value)
                      }
                      aria-label={`Tiêu đề mục ${idx + 1}`}
                      className="flex-1 min-w-[180px] border-0 bg-transparent px-2 py-1 font-title text-title-md text-slate-900 dark:text-white rounded-lg focus:bg-slate-50 dark:focus:bg-neutral-900 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                    />
                  </div>
                  {sections.length > 1 && (
                    <button
                      type="button"
                      onClick={() => handleRemoveSection(section.id)}
                      aria-label={`Xóa mục ${section.heading}`}
                      className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-400 hover:bg-rose-50 dark:hover:bg-rose-500/15 hover:text-rose-600 dark:hover:text-rose-400 transition-colors"
                    >
                      <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                        delete_outline
                      </span>
                    </button>
                  )}
                </header>
                <label className="flex flex-col gap-1" htmlFor={`section-content-${section.id || idx}`}>
                  <span className="sr-only">Nội dung {section.heading}</span>
                  <textarea
                    id={`section-content-${section.id || idx}`}
                    name={`sectionContent_${section.id || idx}`}
                    rows={4}
                    value={section.content}
                    placeholder="Nhập nội dung quy định để AI học..."
                    onChange={(e) =>
                      handleSectionChange(section.id, 'content', e.target.value)
                    }
                    className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2.5 font-body text-body-md text-slate-800 dark:text-neutral-100 focus:bg-white dark:focus:bg-neutral-900 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none transition-colors"
                  />
                </label>
              </article>
            ))}
          </div>
        </section>

        {/* Right: Administrative Dossier Form, Timeline & Danger Zone */}
        <aside
          className="lg:col-span-4 lg:sticky lg:top-6 flex flex-col gap-4"
          aria-label="Hồ sơ văn bản"
        >
          <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex flex-col gap-3.5">
            <h2 className="font-title text-title-lg text-slate-900 dark:text-white">
              Hồ sơ văn bản
            </h2>

            <label className="flex flex-col gap-1" htmlFor="doc-title-input">
              <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                Tiêu đề văn bản
              </span>
              <input
                id="doc-title-input"
                name="title"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Nhập tiêu đề chính thức..."
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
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
                  value={documentCode}
                  onChange={(e) => setDocumentCode(e.target.value)}
                  placeholder="VD: 134/KH-ĐHV"
                  className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-mono text-mono-sm text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                />
              </label>

              <label className="flex flex-col gap-1" htmlFor="doc-type-select">
                <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                  Loại văn bản
                </span>
                <select
                  id="doc-type-select"
                  name="documentType"
                  value={documentType}
                  onChange={(e) => setDocumentType(e.target.value)}
                  className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3 pr-10 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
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
                value={issuingBody}
                onChange={(e) => setIssuingBody(e.target.value)}
                placeholder="VD: Trường Đại học Vinh"
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              />
            </label>

            <label className="flex flex-col gap-1" htmlFor="doc-issued-date-input">
              <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                Ngày ban hành
              </span>
              <input
                id="doc-issued-date-input"
                name="issuedDate"
                type="date"
                value={issuedDate}
                onChange={(e) => setIssuedDate(e.target.value)}
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-mono text-mono-sm text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              />
            </label>

            <div className="pt-2 border-t border-slate-100 dark:border-neutral-800 flex flex-col gap-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                  Thời hạn &amp; Hiệu lực
                </span>
                <StatusBadge tone={getValidityBadgeTone(liveValidity.validityStatus)} icon={null}>
                  {liveValidity.validityLabel}
                </StatusBadge>
                <StatusBadge tone={wfMeta.tone} icon={null}>
                  {wfMeta.label}
                </StatusBadge>
                <StatusBadge tone={revMeta.tone} icon={null}>
                  {revMeta.label}
                </StatusBadge>
                <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-slate-100 dark:bg-neutral-800 text-slate-600 dark:text-neutral-300">
                  v{doc.versionNumber || 1}
                </span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2 gap-2.5">
                <label className="flex flex-col gap-1" htmlFor="doc-effective-from-input">
                  <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400">
                    Hiệu lực từ ngày
                  </span>
                  <input
                    id="doc-effective-from-input"
                    name="effectiveFrom"
                    type="date"
                    value={effectiveFrom}
                    onChange={(e) => setEffectiveFrom(e.target.value)}
                    className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-1.5 font-mono text-mono-sm text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                  />
                </label>
                <label className="flex flex-col gap-1" htmlFor="doc-effective-to-input">
                  <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400">
                    Hết hạn ngày
                  </span>
                  <input
                    id="doc-effective-to-input"
                    name="effectiveTo"
                    type="date"
                    value={effectiveTo}
                    onChange={(e) => setEffectiveTo(e.target.value)}
                    className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-1.5 font-mono text-mono-sm text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                  />
                </label>
              </div>
              <label className="flex flex-col gap-1" htmlFor="doc-validity-note-input">
                <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400">
                  Ghi chú thời hạn
                </span>
                <input
                  id="doc-validity-note-input"
                  name="validityNote"
                  type="text"
                  value={validityNote}
                  onChange={(e) => setValidityNote(e.target.value)}
                  placeholder="VD: Học kỳ II năm học 2026 - 2027"
                  className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                />
              </label>
            </div>

            <label className="flex flex-col gap-1" htmlFor="doc-signer-input">
              <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                Người ký
              </span>
              <input
                id="doc-signer-input"
                name="signer"
                type="text"
                value={signer}
                onChange={(e) => setSigner(e.target.value)}
                placeholder="VD: PGS. TS. Trần Bá Tiến"
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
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
                value={recipients}
                onChange={(e) => setRecipients(e.target.value)}
                placeholder="VD: Các đơn vị đào tạo; Sinh viên K64–K67"
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              />
            </label>

            <label className="flex flex-col gap-1" htmlFor="doc-scope-select">
              <span className="font-label text-label-sm text-slate-700 dark:text-neutral-200">
                Phạm vi truy cập
              </span>
              <select
                id="doc-scope-select"
                name="accessScope"
                value={accessScope}
                onChange={(e) => setAccessScope(e.target.value)}
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3 pr-10 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              >
                {ACCESS_SCOPES.map((scope) => (
                  <option key={scope.value} value={scope.value}>
                    {scope.label}
                  </option>
                ))}
              </select>
            </label>

            <div className="flex flex-col gap-2 pt-3 border-t border-slate-100 dark:border-neutral-800 text-body-md">
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500 dark:text-neutral-400">Tệp gốc</span>
                <span className="font-mono text-mono-sm text-slate-800 dark:text-neutral-200 truncate max-w-[180px]">
                  {doc.originalFilename}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500 dark:text-neutral-400">Nguồn tài liệu</span>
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
                <span className="text-slate-500 dark:text-neutral-400">Cập nhật lần cuối</span>
                <span className="font-mono text-mono-sm text-slate-800 dark:text-neutral-200 tabular-nums">
                  {doc.updatedAt}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-slate-500 dark:text-neutral-400">Số lần AI trích dẫn</span>
                <span className="font-label text-label-md text-blue-600 dark:text-blue-400 tabular-nums">
                  {doc.citationCount} lượt
                </span>
              </div>
            </div>

            {!IS_MOCK_MODE && (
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
                  <Button
                    variant="subtle"
                    size="sm"
                    icon="history"
                    onClick={handleOpenRevisions}
                  >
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
                    title="Chỉ đồng bộ quyền/ngày/metadata lên Qdrant, giữ nguyên vector (rẻ nhất)"
                  >
                    Đồng bộ metadata/quyền
                  </Button>
                  <Button
                    variant="subtle"
                    size="sm"
                    icon="auto_fix_high"
                    disabled={reprocessing || isProcessingDoc}
                    onClick={() => handleReprocess('reextract_metadata', false)}
                    title="Trích lại metadata từ sections đã lưu (không tải file, không OCR/embedding)"
                  >
                    Rà lại metadata
                  </Button>
                  <Button
                    variant="subtle"
                    size="sm"
                    icon="hub"
                    disabled={reprocessing || isProcessingDoc}
                    onClick={() => handleReprocess('reindex_sections', false)}
                    title="Cập nhật vector từ nội dung đã lưu (tái dùng vector không đổi)"
                  >
                    Tái lập vector từ nội dung
                  </Button>
                  <Button
                    variant="subtle"
                    size="sm"
                    icon="refresh"
                    disabled={reprocessing || isProcessingDoc}
                    onClick={() => handleReprocess('full', false)}
                    title="Đọc lại tệp gốc từ MinIO (giữ phần đã sửa tay)"
                  >
                    Đọc lại tệp gốc
                  </Button>
                  {canForceOcr && (
                    <Button
                      variant="secondary"
                      size="sm"
                      icon="document_scanner"
                      disabled={reprocessing || isProcessingDoc}
                      onClick={() => handleReprocess('ocr_pages', true)}
                      title="Ép chạy OCR toàn bộ trang (tốn CPU nhất)"
                    >
                      Ép OCR
                    </Button>
                  )}
                </div>
              </div>
            )}
          </article>

          {/* Processing Logs Timeline */}
          {doc.processingLogs?.length > 0 && (
            <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex flex-col gap-3">
              <h3 className="font-title text-title-md text-slate-900 dark:text-white">
                Nhật ký xử lý
              </h3>
              <ol className="relative border-l-2 border-slate-200 dark:border-neutral-800 ml-2 pl-4 flex flex-col gap-3.5">
                {doc.processingLogs.slice(0, 12).map((lg) => {
                  const isFailed = lg.status === 'FAILED';
                  const dotCls = isFailed
                    ? 'bg-rose-500 ring-rose-100 dark:ring-rose-500/30'
                    : 'bg-blue-600 dark:bg-blue-400 ring-blue-100 dark:ring-blue-500/30';
                  return (
                    <li key={lg.id} className="relative flex flex-col gap-0.5">
                      <span
                        className={`absolute -left-[22px] top-1.5 w-2.5 h-2.5 rounded-full ring-4 ${dotCls}`}
                        aria-hidden="true"
                      />
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-[11px] font-semibold text-blue-600 dark:text-blue-400">
                          {lg.stage}
                        </span>
                        <span className="font-mono text-[11px] text-slate-400 dark:text-neutral-500">
                          {lg.createdAt}
                        </span>
                      </div>
                      <span className="font-body text-label-sm text-slate-600 dark:text-neutral-300 leading-relaxed">
                        {lg.message}
                      </span>
                    </li>
                  );
                })}
              </ol>
            </article>
          )}

          {/* Isolated Danger Zone */}
          <article className="bg-white dark:bg-[#121212] border border-rose-200/80 dark:border-rose-500/25 rounded-2xl p-5 shadow-card flex flex-col gap-2.5">
            <h3 className="font-title text-title-md text-slate-900 dark:text-white">
              Gỡ bỏ văn bản
            </h3>
            <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 text-pretty">
              Nếu văn bản này đã hết hiệu lực hoặc không còn dùng nữa, bạn có thể xóa để AI không trích dẫn nhầm cho cán bộ và sinh viên.
            </p>
            <Button
              variant="danger"
              icon="delete_outline"
              className="mt-1 w-full sm:w-auto self-start"
              onClick={() => setConfirmDeleteOpen(true)}
            >
              Xóa khỏi bộ nhớ AI
            </Button>
          </article>
        </aside>
      </div>

      <Modal
        open={revisionsOpen}
        onClose={() => setRevisionsOpen(false)}
        title="Lịch sử phiên bản & phê duyệt"
        maxWidth="max-w-lg"
        footer={<Button variant="primary" onClick={() => setRevisionsOpen(false)}>Đóng</Button>}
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
          Văn bản <strong className="text-slate-900 dark:text-white">{doc.title}</strong> sẽ bị
          gỡ khỏi kho tri thức ngay lập tức và trợ lý AI sẽ ngừng trích dẫn nội dung này.
        </p>
      </Modal>
    </main>
  );
}

export default DocumentDetailPage;
