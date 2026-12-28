import React, { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuth } from '../../contexts/AuthContext.jsx';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import {
  ACCESS_SCOPES,
  DOCUMENT_TYPES,
  VALIDITY_STATUS_OPTIONS,
} from '../../services/mockData.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import Modal from '../../components/Modal.jsx';
import { EmptyState, ErrorState, LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import { getFileVisual } from '../../utils/fileVisuals.js';
import {
  computeValidityClient,
  formatDateVN,
  formatProcessingError,
  formatValidityPeriod,
  getDocTypeBadgeClass,
  getValidityBadgeTone,
} from '../../utils/documentMetadata.js';
import UploadDocumentModal from './UploadDocumentModal.jsx';

function formatNumber(num) {
  return new Intl.NumberFormat('vi-VN').format(num);
}

function buildPageNumbers(current, total) {
  if (total <= 7) {
    return Array.from({ length: total }, (_, idx) => idx + 1);
  }
  const pages = [1];
  const left = Math.max(2, current - 1);
  const right = Math.min(total - 1, current + 1);
  if (left > 2) pages.push('ellipsis-left');
  for (let p = left; p <= right; p += 1) pages.push(p);
  if (right < total - 1) pages.push('ellipsis-right');
  pages.push(total);
  return pages;
}

function resolveDocMeta(doc) {
  const docType = doc.documentType || doc.category || 'Chưa phân loại';
  const validity = doc.validityStatus
    ? { validityStatus: doc.validityStatus, validityLabel: doc.validityLabel || 'Chưa rõ thời hạn' }
    : computeValidityClient(doc.effectiveFrom, doc.effectiveTo, doc.validityNote, doc.validityMode);

  const sectionCount =
    typeof doc.sectionCount === 'number'
      ? doc.sectionCount
      : Array.isArray(doc.sections)
        ? doc.sections.length
        : 0;
  const contentPreview = (doc.contentPreview || doc.sections?.[0]?.content || '').trim();

  return {
    docType,
    validityStatus: validity.validityStatus,
    validityLabel: validity.validityLabel,
    periodText: formatValidityPeriod(doc),
    issuedDateVN: formatDateVN(doc.issuedDate),
    sectionCount,
    contentPreview,
  };
}

export function DocumentsPage() {
  const navigate = useNavigate();
  const { user } = useAuth();
  const isAdmin = user?.role === 'ADMIN';
  const {
    documents,
    metrics,
    loadingStates,
    errorStates,
    refreshDocuments,
    uploadDocument,
    reprocessDocument,
    deleteDocument,
  } = useKnowledge();

  const [searchQuery, setSearchQuery] = useState('');
  const [activeDocType, setActiveDocType] = useState('Tất cả');
  const [activeValidity, setActiveValidity] = useState('ALL');
  const [activeReview, setActiveReview] = useState('ALL');
  const [activeStatus, setActiveStatus] = useState('ALL');
  const [currentPage, setCurrentPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const listTopRef = useRef(null);
  const [reprocessingAllFailed, setReprocessingAllFailed] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [droppedFiles, setDroppedFiles] = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const [docPreview, setDocPreview] = useState(null);
  const [docToDelete, setDocToDelete] = useState(null);
  const [banner, setBanner] = useState(null);

  const enrichedDocuments = useMemo(
    () => documents.map((doc) => ({ doc, meta: resolveDocMeta(doc) })),
    [documents]
  );

  const validityStats = useMemo(() => {
    let validCount = 0;
    let attentionCount = 0;
    for (const { meta } of enrichedDocuments) {
      if (meta.validityStatus === 'ACTIVE' || meta.validityStatus === 'NO_EXPIRY') {
        validCount += 1;
      } else if (meta.validityStatus === 'EXPIRING_SOON' || meta.validityStatus === 'EXPIRED') {
        attentionCount += 1;
      }
    }
    return { validCount, attentionCount };
  }, [enrichedDocuments]);

  const statusCounts = useMemo(() => {
    let indexed = 0;
    let inProgress = 0;
    let failed = 0;
    for (const doc of documents) {
      if (doc.status === 'INDEXED') indexed += 1;
      else if (doc.status === 'PENDING' || doc.status === 'PROCESSING') inProgress += 1;
      else if (doc.status === 'FAILED') failed += 1;
    }
    return {
      ALL: documents.length,
      INDEXED: indexed,
      IN_PROGRESS: inProgress,
      FAILED: failed,
    };
  }, [documents]);

  const filteredDocuments = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return enrichedDocuments.filter(({ doc, meta }) => {
      const searchable = [
        doc.title,
        doc.documentCode,
        meta.docType,
        doc.summary,
        meta.contentPreview,
        doc.issuingBody,
        doc.signer,
        doc.recipients,
        doc.validityNote,
        doc.errorMessage,
      ]
        .filter(Boolean)
        .join(' ')
        .toLowerCase();

      const matchesSearch = !query || searchable.includes(query);
      const matchesType = activeDocType === 'Tất cả' || meta.docType === activeDocType;
      const matchesValidity =
        activeValidity === 'ALL' || meta.validityStatus === activeValidity;
      const docReview = doc.reviewStatus || 'LEGACY_UNVERIFIED';
      const matchesReview =
        activeReview === 'ALL' ||
        (activeReview === 'QUEUE'
          ? docReview === 'NEEDS_REVIEW' || docReview === 'CONFLICT' || docReview === 'LEGACY_UNVERIFIED'
          : docReview === activeReview);
      const matchesStatus =
        activeStatus === 'ALL' ||
        (activeStatus === 'IN_PROGRESS'
          ? doc.status === 'PENDING' || doc.status === 'PROCESSING'
          : doc.status === activeStatus);
      return matchesSearch && matchesType && matchesValidity && matchesReview && matchesStatus;
    });
  }, [enrichedDocuments, searchQuery, activeDocType, activeValidity, activeReview, activeStatus]);

  const hasActiveFilters =
    Boolean(searchQuery.trim()) ||
    activeDocType !== 'Tất cả' ||
    activeValidity !== 'ALL' ||
    activeReview !== 'ALL' ||
    activeStatus !== 'ALL';

  useEffect(() => {
    setCurrentPage(1);
  }, [searchQuery, activeDocType, activeValidity, activeReview, activeStatus, pageSize]);

  const totalFiltered = filteredDocuments.length;
  const totalPages = Math.max(1, Math.ceil(totalFiltered / pageSize));
  const safePage = Math.min(currentPage, totalPages);
  const pageStartIndex = (safePage - 1) * pageSize;
  const paginatedDocuments = useMemo(
    () => filteredDocuments.slice(pageStartIndex, pageStartIndex + pageSize),
    [filteredDocuments, pageStartIndex, pageSize]
  );
  const rangeStart = totalFiltered === 0 ? 0 : pageStartIndex + 1;
  const rangeEnd = Math.min(pageStartIndex + pageSize, totalFiltered);
  const pageItems = useMemo(
    () => buildPageNumbers(safePage, totalPages),
    [safePage, totalPages]
  );

  function goToPage(nextPage) {
    const clamped = Math.max(1, Math.min(totalPages, nextPage));
    setCurrentPage(clamped);
    listTopRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function resetAllFilters() {
    setSearchQuery('');
    setActiveDocType('Tất cả');
    setActiveValidity('ALL');
    setActiveReview('ALL');
    setActiveStatus('ALL');
    setCurrentPage(1);
  }

  function getScopeLabel(scopeValue) {
    return ACCESS_SCOPES.find((s) => s.value === scopeValue)?.label || 'Toàn trường ĐH Vinh';
  }

  function renderAiStatusBadge(doc) {
    if (doc.status === 'INDEXED') {
      return <StatusBadge tone="ready">AI đã học xong</StatusBadge>;
    }
    if (doc.status === 'PENDING') {
      return <StatusBadge tone="processing">Đang chờ xử lý...</StatusBadge>;
    }
    if (doc.status === 'PROCESSING') {
      return <StatusBadge tone="processing">Đang đọc văn bản...</StatusBadge>;
    }
    return <StatusBadge tone="failed">Lỗi xử lý</StatusBadge>;
  }

  function handleBatchComplete({ successCount, failedCount = 0, titles = [] }) {
    setDroppedFiles([]);
    if (successCount <= 0) return;

    if (failedCount === 0 && successCount === 1 && titles[0]) {
      setBanner({
        tone: 'success',
        message: `Đã tiếp nhận "${titles[0]}". Hệ thống đang tự động OCR (nếu cần), phân loại văn bản, trích xuất thời hạn và sinh tóm tắt AI.`,
      });
      return;
    }

    if (failedCount === 0) {
      setBanner({
        tone: 'success',
        message: `Đã tiếp nhận ${successCount} văn bản vào hàng đợi. Hệ thống đang tự động phân loại, tóm tắt và lập chỉ mục.`,
      });
      return;
    }

    setBanner({
      tone: 'info',
      message: `Đã tiếp nhận ${successCount} văn bản hợp lệ vào hàng đợi (${failedCount} tệp chưa tải xong).`,
    });
  }

  async function handleReprocess(doc, options) {
    try {
      await reprocessDocument(doc.id, options);
      setBanner({
        tone: 'info',
        message: options?.forceOcr
          ? `Đã đưa văn bản "${doc.title}" vào hàng đợi ép nhận dạng chữ (OCR).`
          : `Đã đưa văn bản "${doc.title}" vào hàng đợi xử lý lại và trích xuất lại metadata.`,
      });
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể yêu cầu xử lý lại văn bản.',
      });
    }
  }

  async function handleReprocessAllFailed() {
    const failedDocs = documents.filter((d) => d.status === 'FAILED');
    if (failedDocs.length === 0 || reprocessingAllFailed) return;
    setReprocessingAllFailed(true);
    let okCount = 0;
    let errCount = 0;
    try {
      for (let i = 0; i < failedDocs.length; i += 5) {
        const chunk = failedDocs.slice(i, i + 5);
        const results = await Promise.allSettled(chunk.map((doc) => reprocessDocument(doc.id)));
        for (const r of results) {
          if (r.status === 'fulfilled') okCount += 1;
          else errCount += 1;
        }
      }
      setBanner({
        tone: errCount === 0 ? 'success' : 'info',
        message:
          errCount === 0
            ? `Đã đẩy lại ${okCount} tệp lỗi vào hàng đợi xử lý nền.`
            : `Đã đẩy lại ${okCount} tệp lỗi (${errCount} tệp gửi yêu cầu thất bại).`,
      });
      if (okCount > 0) setActiveStatus('IN_PROGRESS');
    } finally {
      setReprocessingAllFailed(false);
    }
  }

  async function handleConfirmDelete() {
    if (!docToDelete) return;
    const title = docToDelete.title;
    try {
      await deleteDocument(docToDelete.id);
      setDocToDelete(null);
      setBanner({
        tone: 'info',
        message: `Đã gỡ bỏ văn bản "${title}" khỏi kho tri thức của trợ lý AI.`,
      });
    } catch (err) {
      setDocToDelete(null);
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể xóa văn bản. Vui lòng thử lại.',
      });
    }
  }

  function handleDrop(e) {
    e.preventDefault();
    setIsDragging(false);
    const files = Array.from(e.dataTransfer?.files || []);
    if (files.length > 0) {
      setDroppedFiles(files);
      setUploadOpen(true);
    }
  }

  const previewMeta = docPreview ? resolveDocMeta(docPreview) : null;
  const previewErr = docPreview?.status === 'FAILED' ? formatProcessingError(docPreview.errorMessage) : null;

  return (
    <main className="flex-1 min-w-0 max-w-[1440px] w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 flex flex-col gap-6">
      {/* Page Header */}
      <section className="min-w-0 flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-headline-lg text-slate-900 dark:text-white text-balance">
            Sổ quản lý văn bản &amp; tài liệu
          </h1>
          <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 text-pretty max-w-2xl">
            Bảng tổng hợp văn bản nội bộ Trường Đại học Vinh theo mã văn bản, loại văn bản, tiêu đề, tóm tắt, nội dung trích đoạn, thời hạn, đơn vị ban hành, người ký và hiệu lực.
          </p>
        </div>
        <Button
          variant="primary"
          icon="upload_file"
          onClick={() => {
            setDroppedFiles([]);
            setUploadOpen(true);
          }}
        >
          Tải tài liệu mới
        </Button>
      </section>

      {banner && (
        <StatusBanner
          tone={banner.tone}
          message={banner.message}
          onClose={() => setBanner(null)}
        />
      )}

      {/* Overview KPI Cards */}
      <section
        aria-label="Tổng quan kho tri thức"
        className="min-w-0 grid grid-cols-2 lg:grid-cols-4 gap-3.5 sm:gap-4 items-stretch"
      >
        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 sm:p-5 shadow-card flex flex-col justify-between gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-sm sm:text-label-md text-slate-500 dark:text-neutral-400">
              Văn bản AI đã học
            </span>
            <div className="w-8 h-8 rounded-xl bg-blue-50 dark:bg-blue-500/15 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                library_books
              </span>
            </div>
          </div>
          <div className="flex items-baseline justify-between gap-2 flex-wrap">
            <span className="font-display text-display-lg text-slate-900 dark:text-white tabular-nums">
              {metrics.indexedCount}
            </span>
            <div className="flex items-center gap-2 flex-wrap">
              <span className="font-label text-label-sm text-emerald-600 dark:text-emerald-400">
                {metrics.processingCount > 0
                  ? `${metrics.processingCount} đang đọc`
                  : `Tổng ${metrics.totalDocuments} văn bản`}
              </span>
              {statusCounts.FAILED > 0 && (
                <button
                  type="button"
                  onClick={() => setActiveStatus('FAILED')}
                  className="font-label text-[11px] px-2 py-0.5 rounded-full bg-rose-50 dark:bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-200/80 dark:border-rose-500/30 hover:bg-rose-100 dark:hover:bg-rose-500/25 transition-colors"
                >
                  {statusCounts.FAILED} lỗi xử lý
                </button>
              )}
            </div>
          </div>
        </article>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 sm:p-5 shadow-card flex flex-col justify-between gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-sm sm:text-label-md text-slate-500 dark:text-neutral-400">
              Văn bản còn hiệu lực
            </span>
            <div className="w-8 h-8 rounded-xl bg-teal-50 dark:bg-teal-500/15 text-teal-600 dark:text-teal-400 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                event_available
              </span>
            </div>
          </div>
          <div className="flex items-baseline justify-between gap-2 flex-wrap">
            <span className="font-display text-display-lg text-slate-900 dark:text-white tabular-nums">
              {validityStats.validCount}
            </span>
            <span
              className={`font-label text-label-sm ${
                validityStats.attentionCount > 0
                  ? 'text-amber-600 dark:text-amber-400'
                  : 'text-slate-500 dark:text-neutral-400'
              }`}
            >
              {validityStats.attentionCount > 0
                ? `${validityStats.attentionCount} sắp hết / hết hạn`
                : 'Hiệu lực ổn định'}
            </span>
          </div>
        </article>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 sm:p-5 shadow-card flex flex-col justify-between gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-sm sm:text-label-md text-slate-500 dark:text-neutral-400">
              Câu hỏi đã giải đáp
            </span>
            <div className="w-8 h-8 rounded-xl bg-indigo-50 dark:bg-indigo-500/15 text-indigo-600 dark:text-indigo-400 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                forum
              </span>
            </div>
          </div>
          <div className="flex items-baseline justify-between gap-2 flex-wrap">
            <span className="font-display text-display-lg text-slate-900 dark:text-white tabular-nums">
              {metrics.metricsStatus === 'error' || metrics.totalAnsweredCount === null
                ? '—'
                : formatNumber(metrics.totalAnsweredCount)}
            </span>
            <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
              {metrics.metricsStatus === 'error'
                ? 'Chưa lấy được số liệu'
                : `${metrics.verifiedAnsweredCount ?? 0} xác minh · ${metrics.refusedCount ?? 0} từ chối · ${metrics.errorCount ?? 0} lỗi`}
            </span>
          </div>
        </article>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 sm:p-5 shadow-card flex flex-col justify-between gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-label text-label-sm sm:text-label-md text-slate-500 dark:text-neutral-400">
              Mức độ hài lòng
            </span>
            <div className="w-8 h-8 rounded-xl bg-emerald-50 dark:bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                thumb_up
              </span>
            </div>
          </div>
          <div className="flex items-baseline justify-between gap-2 flex-wrap">
            <span className="font-display text-display-lg text-slate-900 dark:text-white tabular-nums">
              {metrics.metricsStatus === 'error'
                ? '—'
                : metrics.satisfactionRate === null || metrics.satisfactionRate === undefined
                  ? 'Chưa có'
                  : `${metrics.satisfactionRate}%`}
            </span>
            <span className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
              {metrics.metricsStatus === 'error'
                ? 'Chưa lấy được số liệu'
                : !metrics.feedbackCount
                  ? 'Chưa có đánh giá'
                  : `${metrics.positiveFeedbackCount ?? 0}/${metrics.feedbackCount} tốt · ${metrics.uniqueFeedbackUsersCount ?? 0} người chấm`}
            </span>
          </div>
        </article>
      </section>

      {/* Drag & Drop Multi-File Zone */}
      <section className="min-w-0" aria-label="Tải tài liệu nhanh">
        <div
          role="button"
          tabIndex={0}
          onClick={() => {
            setDroppedFiles([]);
            setUploadOpen(true);
          }}
          onKeyDown={(e) => {
            if (e.key === 'Enter' || e.key === ' ') {
              e.preventDefault();
              setDroppedFiles([]);
              setUploadOpen(true);
            }
          }}
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={handleDrop}
          className={`rounded-2xl p-4 sm:p-5 border-2 border-dashed flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 transition-all duration-state-change cursor-pointer ${
            isDragging
              ? 'bg-blue-50/70 dark:bg-blue-500/15 border-blue-500 shadow-card-hover'
              : 'bg-white/70 dark:bg-[#121212]/70 border-slate-300/90 dark:border-neutral-700/90 hover:border-blue-400 dark:hover:border-blue-500/60 hover:bg-white dark:hover:bg-[#121212]'
          }`}
        >
          <div className="flex items-start sm:items-center gap-3.5">
            <div className="w-11 h-11 rounded-2xl bg-blue-50 dark:bg-blue-500/15 border border-blue-200/70 dark:border-blue-500/25 text-blue-600 dark:text-blue-400 flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[22px]" aria-hidden="true">
                cloud_upload
              </span>
            </div>
            <div className="flex flex-col gap-0.5">
              <p className="font-title text-title-md text-slate-900 dark:text-white">
                Kéo thả nhiều văn bản vào đây để AI phân loại &amp; điền bảng tự động
              </p>
              <p className="font-body text-label-sm sm:text-body-md text-slate-500 dark:text-neutral-400">
                Tối đa 100 tệp/lần (PDF, Word, TXT, Excel, PNG/JPG — ≤ 50MB/tệp). AI tự tách mã số, loại văn bản, thời hạn, người ký và tóm tắt.
              </p>
            </div>
          </div>
          <span className="font-label text-label-md px-4 py-2 rounded-xl bg-white dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 text-blue-600 dark:text-blue-400 shadow-2xs shrink-0">
            Chọn nhiều file
          </span>
        </div>
      </section>

      {/* Processing Status Tabs + Search & Select Filters Toolbar + Full Multi-Column Table */}
      <section ref={listTopRef} className="min-w-0 flex flex-col gap-3.5 scroll-mt-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div
            role="tablist"
            aria-label="Lọc theo trạng thái xử lý"
            className="inline-flex flex-wrap items-center gap-1.5 p-1 rounded-2xl bg-slate-100/90 dark:bg-neutral-900 border border-slate-200/80 dark:border-neutral-800"
          >
            {[
              { key: 'ALL', label: 'Tất cả', count: statusCounts.ALL },
              { key: 'INDEXED', label: 'AI đã học xong', count: statusCounts.INDEXED },
              { key: 'IN_PROGRESS', label: 'Đang chờ / xử lý', count: statusCounts.IN_PROGRESS },
              { key: 'FAILED', label: 'Lỗi xử lý', count: statusCounts.FAILED, danger: true },
            ].map((tab) => {
              const isActive = activeStatus === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={isActive}
                  onClick={() => setActiveStatus(tab.key)}
                  className={`inline-flex items-center gap-2 px-3 py-1.5 rounded-xl font-label text-label-sm transition-all cursor-pointer ${
                    isActive
                      ? tab.danger && tab.count > 0
                        ? 'bg-rose-600 text-white shadow-sm'
                        : 'bg-white dark:bg-[#121212] text-slate-900 dark:text-white shadow-sm'
                      : tab.danger && tab.count > 0
                        ? 'text-rose-700 dark:text-rose-300 hover:bg-rose-50 dark:hover:bg-rose-500/10'
                        : 'text-slate-600 dark:text-neutral-300 hover:text-slate-900 dark:hover:text-white'
                  }`}
                >
                  <span>{tab.label}</span>
                  <span
                    className={`font-mono text-[11px] px-1.5 py-0.5 rounded-full tabular-nums ${
                      isActive
                        ? tab.danger && tab.count > 0
                          ? 'bg-white/20 text-white'
                          : 'bg-slate-100 dark:bg-neutral-800 text-slate-700 dark:text-neutral-200'
                        : tab.danger && tab.count > 0
                          ? 'bg-rose-100 dark:bg-rose-500/20 text-rose-700 dark:text-rose-300'
                          : 'bg-slate-200/70 dark:bg-neutral-800 text-slate-600 dark:text-neutral-400'
                    }`}
                  >
                    {tab.count}
                  </span>
                </button>
              );
            })}
          </div>

          {activeStatus === 'FAILED' && statusCounts.FAILED > 0 && !IS_MOCK_MODE && (
            <Button
              variant="secondary"
              size="sm"
              icon="refresh"
              disabled={reprocessingAllFailed}
              onClick={handleReprocessAllFailed}
            >
              {reprocessingAllFailed
                ? 'Đang đẩy lại hàng đợi...'
                : `Xử lý lại tất cả file lỗi (${statusCounts.FAILED})`}
            </Button>
          )}
        </div>

        <div className="flex flex-col md:flex-row md:items-center justify-between gap-3">
          <div className="w-full md:flex-1 md:max-w-lg">
            <label className="relative flex items-center" htmlFor="doc-search-input">
              <span className="sr-only">Tìm văn bản</span>
              <span
                aria-hidden="true"
                className="material-symbols-outlined text-[18px] text-slate-400 absolute left-3.5 pointer-events-none"
              >
                search
              </span>
              <input
                id="doc-search-input"
                name="documentSearch"
                type="search"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Tìm mã văn bản, tiêu đề, tóm tắt, nội dung, đơn vị, người ký..."
                className="w-full rounded-xl bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 pl-10 pr-4 py-2 font-body text-body-md text-slate-900 dark:text-neutral-100 placeholder:text-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none shadow-2xs"
              />
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <label htmlFor="doc-type-filter" className="sr-only">
              Lọc theo loại văn bản
            </label>
            <select
              id="doc-type-filter"
              name="documentTypeFilter"
              value={activeDocType}
              onChange={(e) => setActiveDocType(e.target.value)}
              className="rounded-xl bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 pl-4 pr-10 py-2 font-label text-label-md text-slate-700 dark:text-neutral-200 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none shadow-2xs cursor-pointer"
            >
              <option value="Tất cả">Tất cả loại văn bản</option>
              {DOCUMENT_TYPES.map((typeName) => (
                <option key={typeName} value={typeName}>
                  {typeName}
                </option>
              ))}
            </select>

            <label htmlFor="doc-validity-filter" className="sr-only">
              Lọc theo trạng thái hiệu lực
            </label>
            <select
              id="doc-validity-filter"
              name="validityFilter"
              value={activeValidity}
              onChange={(e) => setActiveValidity(e.target.value)}
              className="rounded-xl bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 pl-4 pr-10 py-2 font-label text-label-md text-slate-700 dark:text-neutral-200 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none shadow-2xs cursor-pointer"
            >
              {VALIDITY_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <label htmlFor="doc-review-filter" className="sr-only">
              Lọc theo trạng thái duyệt
            </label>
            <select
              id="doc-review-filter"
              name="reviewFilter"
              value={activeReview}
              onChange={(e) => setActiveReview(e.target.value)}
              className="rounded-xl bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 pl-4 pr-10 py-2 font-label text-label-md text-slate-700 dark:text-neutral-200 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none shadow-2xs cursor-pointer"
            >
              <option value="ALL">Tất cả trạng thái duyệt</option>
              <option value="QUEUE">Hàng chờ rà soát</option>
              <option value="CONFLICT">Có xung đột</option>
              <option value="NEEDS_REVIEW">Cần duyệt</option>
              <option value="LEGACY_UNVERIFIED">Dữ liệu cũ chưa duyệt</option>
              <option value="APPROVED">Đã duyệt nguồn</option>
            </select>

            {hasActiveFilters && (
              <Button
                variant="subtle"
                size="sm"
                icon="filter_alt_off"
                onClick={resetAllFilters}
              >
                Xóa lọc
              </Button>
            )}
          </div>
        </div>

        {/* Document List States */}
        {loadingStates.documents && documents.length === 0 ? (
          <LoadingState message="Đang tải sổ quản lý văn bản..." />
        ) : errorStates.documents && documents.length === 0 ? (
          <ErrorState
            title="Không thể tải danh sách văn bản"
            description={errorStates.documents}
            onRetry={refreshDocuments}
          />
        ) : filteredDocuments.length === 0 ? (
          <EmptyState
            icon={documents.length === 0 ? 'upload_file' : 'search_off'}
            title={
              documents.length === 0
                ? 'Kho văn bản đang trống'
                : 'Không tìm thấy văn bản phù hợp'
            }
            description={
              documents.length === 0
                ? 'Hãy tải lên văn bản PDF, Word, TXT hoặc Excel đầu tiên để AI tự động trích xuất thông tin và tóm tắt.'
                : 'Thử nhập từ khóa khác hoặc đặt lại bộ lọc Loại văn bản & Hiệu lực.'
            }
            actionLabel={documents.length === 0 ? 'Tải văn bản đầu tiên' : 'Xóa bộ lọc'}
            onAction={() => {
              if (documents.length === 0) {
                setDroppedFiles([]);
                setUploadOpen(true);
              } else {
                resetAllFilters();
              }
            }}
          />
        ) : (
          <>
            {/* Multi-Column Administrative Document Ledger Table (md+) */}
            <div className="hidden md:block w-full bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl shadow-card overflow-hidden">
              <div className="px-4 py-2.5 border-b border-slate-200/70 dark:border-neutral-800 flex items-center justify-between gap-3 bg-slate-50/60 dark:bg-neutral-900/40 text-[12px] text-slate-500 dark:text-neutral-400">
                <span className="font-label">
                  Đang xem{' '}
                  <strong className="text-slate-900 dark:text-neutral-100 tabular-nums">
                    {rangeStart}–{rangeEnd}
                  </strong>{' '}
                  / <strong className="text-slate-900 dark:text-neutral-100 tabular-nums">{totalFiltered}</strong> văn bản
                  {totalFiltered !== documents.length ? ` (tổng ${documents.length})` : ''}
                </span>
                <span className="inline-flex items-center gap-1 font-body">
                  <span className="material-symbols-outlined text-[15px]" aria-hidden="true">
                    swap_horiz
                  </span>
                  Cuộn ngang bảng để xem đủ 12 cột thông tin
                </span>
              </div>

              <div className="w-full overflow-x-auto">
                <table className="w-max min-w-full text-left border-collapse">
                  <thead className="bg-slate-50/95 dark:bg-neutral-900 border-b border-slate-200/90 dark:border-neutral-800">
                    <tr>
                      <th
                        scope="col"
                        className="min-w-[120px] pl-4 pr-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Mã văn bản
                      </th>
                      <th
                        scope="col"
                        className="min-w-[115px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Loại văn bản
                      </th>
                      <th
                        scope="col"
                        className="min-w-[220px] max-w-[270px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Tiêu đề
                      </th>
                      <th
                        scope="col"
                        className="min-w-[240px] max-w-[300px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Tóm tắt
                      </th>
                      <th
                        scope="col"
                        className="min-w-[220px] max-w-[270px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Nội dung
                      </th>
                      <th
                        scope="col"
                        className="min-w-[165px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Thời hạn
                      </th>
                      <th
                        scope="col"
                        className="min-w-[155px] max-w-[200px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Đơn vị ban hành
                      </th>
                      <th
                        scope="col"
                        className="min-w-[115px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Ngày ban hành
                      </th>
                      <th
                        scope="col"
                        className="min-w-[150px] max-w-[190px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Người ký
                      </th>
                      <th
                        scope="col"
                        className="min-w-[175px] max-w-[220px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Đối tượng áp dụng
                      </th>
                      <th
                        scope="col"
                        className="min-w-[155px] px-3 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 whitespace-nowrap"
                      >
                        Trạng thái &amp; Phạm vi
                      </th>
                      <th
                        scope="col"
                        className="sticky right-0 z-20 min-w-[144px] pl-3 pr-4 py-3.5 font-label text-label-sm uppercase tracking-wider text-slate-500 dark:text-neutral-400 text-right whitespace-nowrap bg-slate-50 dark:bg-neutral-900 border-l border-slate-200/80 dark:border-neutral-800 shadow-[-8px_0_14px_-8px_rgba(15,23,42,0.12)] dark:shadow-[-8px_0_14px_-8px_rgba(0,0,0,0.45)]"
                      >
                        Thao tác
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-neutral-800/80">
                    {paginatedDocuments.map(({ doc, meta }) => {
                      const visual = getFileVisual(doc.originalFilename || doc.title);
                      const errInfo =
                        doc.status === 'FAILED' ? formatProcessingError(doc.errorMessage) : null;
                      return (
                        <tr
                          key={doc.id}
                          className="group hover:bg-slate-50/90 dark:hover:bg-[#1C1C1C] transition-colors align-top"
                        >
                          {/* 1. Mã văn bản */}
                          <td className="min-w-[120px] pl-4 pr-3 py-3.5 whitespace-nowrap">
                            {doc.documentCode ? (
                              <span className="font-mono text-[12px] font-medium px-2 py-0.5 rounded-md bg-slate-100 dark:bg-neutral-800 text-slate-800 dark:text-neutral-100 border border-slate-200/80 dark:border-neutral-700">
                                {doc.documentCode}
                              </span>
                            ) : (
                              <span className="font-mono text-[12px] text-slate-400 dark:text-neutral-500">
                                —
                              </span>
                            )}
                          </td>

                          {/* 2. Loại văn bản */}
                          <td className="min-w-[115px] px-3 py-3.5 whitespace-nowrap">
                            <span
                              className={`inline-block font-label text-[11px] px-2.5 py-0.5 rounded-md border ${getDocTypeBadgeClass(
                                meta.docType
                              )}`}
                            >
                              {meta.docType}
                            </span>
                          </td>

                          {/* 3. Tiêu đề */}
                          <td className="min-w-[220px] max-w-[270px] px-3 py-3.5">
                            <div className="flex items-start gap-2.5">
                              <div
                                className={`w-7 h-7 rounded-lg ring-1 ring-inset flex items-center justify-center shrink-0 mt-0.5 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
                              >
                                <span
                                  className="material-symbols-outlined text-[16px]"
                                  aria-hidden="true"
                                >
                                  {visual.icon}
                                </span>
                              </div>
                              <div className="flex flex-col gap-1 min-w-0">
                                <Link
                                  to={`/documents/${doc.id}`}
                                  title={doc.title}
                                  className="font-title text-label-md text-slate-900 dark:text-neutral-100 hover:text-blue-600 dark:hover:text-blue-400 transition-colors line-clamp-2 break-words"
                                >
                                  {doc.title}
                                </Link>
                                <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-slate-400 dark:text-neutral-500">
                                  {doc.fileSize && <span className="font-mono">{doc.fileSize}</span>}
                                  {doc.ocrUsed && (
                                    <span className="font-label px-1.5 py-0.5 rounded bg-violet-50 dark:bg-violet-500/15 text-violet-700 dark:text-violet-300">
                                      OCR
                                    </span>
                                  )}
                                </div>
                                {doc.status === 'FAILED' && (
                                  <div
                                    title={errInfo?.summary || 'Không thể hoàn tất xử lý tài liệu này.'}
                                    className="mt-0.5 rounded-lg bg-rose-50/90 dark:bg-rose-500/10 border border-rose-200/80 dark:border-rose-500/25 px-2 py-1 flex flex-col gap-0.5"
                                  >
                                    <span className="font-label text-[11px] text-rose-700 dark:text-rose-300 line-clamp-2 break-words">
                                      {errInfo?.summary || 'Không thể hoàn tất xử lý tài liệu này.'}
                                    </span>
                                    <button
                                      type="button"
                                      onClick={() => setDocPreview(doc)}
                                      className="self-start font-label text-[10px] text-rose-700 dark:text-rose-300 underline hover:opacity-80"
                                    >
                                      Xem hướng xử lý
                                    </button>
                                  </div>
                                )}
                              </div>
                            </div>
                          </td>

                          {/* 4. Tóm tắt */}
                          <td className="min-w-[240px] max-w-[300px] px-3 py-3.5">
                            {doc.summary ? (
                              <div className="flex flex-col gap-1">
                                <p className="font-body text-label-sm text-slate-600 dark:text-neutral-300 line-clamp-3 text-pretty">
                                  {doc.summary}
                                </p>
                                <button
                                  type="button"
                                  onClick={() => setDocPreview(doc)}
                                  className="self-start font-label text-[11px] text-blue-600 dark:text-blue-400 hover:underline"
                                >
                                  Xem đủ
                                </button>
                              </div>
                            ) : (
                              <span className="font-body text-label-sm text-slate-400 dark:text-neutral-500">
                                Chưa có tóm tắt
                              </span>
                            )}
                          </td>

                          {/* 5. Nội dung */}
                          <td className="min-w-[220px] max-w-[270px] px-3 py-3.5">
                            <div className="flex flex-col gap-1">
                              {meta.contentPreview ? (
                                <p className="font-body text-label-sm text-slate-600 dark:text-neutral-300 line-clamp-2 text-pretty">
                                  {meta.contentPreview}
                                </p>
                              ) : (
                                <span className="font-body text-label-sm text-slate-400 dark:text-neutral-500">
                                  Chưa trích xuất nội dung
                                </span>
                              )}
                              <Link
                                to={`/documents/${doc.id}`}
                                className="self-start font-label text-[11px] text-blue-600 dark:text-blue-400 hover:underline whitespace-nowrap"
                              >
                                {meta.sectionCount > 0
                                  ? `Xem nội dung (${meta.sectionCount} mục) →`
                                  : 'Xem chi tiết →'}
                              </Link>
                            </div>
                          </td>

                          {/* 6. Thời hạn */}
                          <td className="min-w-[165px] px-3 py-3.5">
                            <div className="flex flex-col items-start gap-1">
                              <StatusBadge tone={getValidityBadgeTone(meta.validityStatus)} icon={null}>
                                {meta.validityLabel}
                              </StatusBadge>
                              <span className="font-body text-label-sm text-slate-600 dark:text-neutral-300 line-clamp-2">
                                {meta.periodText}
                              </span>
                            </div>
                          </td>

                          {/* 7. Đơn vị ban hành */}
                          <td className="min-w-[155px] max-w-[200px] px-3 py-3.5">
                            <span className="font-body text-label-sm text-slate-700 dark:text-neutral-200 line-clamp-2">
                              {doc.issuingBody || '—'}
                            </span>
                          </td>

                          {/* 8. Ngày ban hành */}
                          <td className="min-w-[115px] px-3 py-3.5 whitespace-nowrap">
                            <span className="font-mono text-mono-sm text-slate-600 dark:text-neutral-300 tabular-nums">
                              {meta.issuedDateVN || '—'}
                            </span>
                          </td>

                          {/* 9. Người ký */}
                          <td className="min-w-[150px] max-w-[190px] px-3 py-3.5">
                            <span className="font-body text-label-sm text-slate-700 dark:text-neutral-200 line-clamp-2">
                              {doc.signer || '—'}
                            </span>
                          </td>

                          {/* 10. Đối tượng áp dụng */}
                          <td className="min-w-[175px] max-w-[220px] px-3 py-3.5">
                            <span className="font-body text-label-sm text-slate-600 dark:text-neutral-300 line-clamp-2">
                              {doc.recipients || '—'}
                            </span>
                          </td>

                          {/* 11. Trạng thái & Phạm vi */}
                          <td className="min-w-[155px] max-w-[210px] px-3 py-3.5">
                            <div className="flex flex-col items-start gap-1">
                              {renderAiStatusBadge(doc)}
                              {errInfo && (
                                <span
                                  title={errInfo.summary}
                                  className="font-body text-[11px] text-rose-600 dark:text-rose-400 line-clamp-2 break-words"
                                >
                                  {errInfo.summary}
                                </span>
                              )}
                              <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400 whitespace-nowrap">
                                {getScopeLabel(doc.accessScope)}
                              </span>
                            </div>
                          </td>

                          {/* 12. Thao tác (sticky right) */}
                          <td className="sticky right-0 z-10 min-w-[144px] pl-3 pr-4 py-3.5 text-right whitespace-nowrap bg-white dark:bg-[#121212] group-hover:bg-slate-50 dark:group-hover:bg-[#1C1C1C] border-l border-slate-100 dark:border-neutral-800/80 shadow-[-8px_0_14px_-8px_rgba(15,23,42,0.1)] dark:shadow-[-8px_0_14px_-8px_rgba(0,0,0,0.45)] transition-colors">
                            <div className="inline-flex items-center justify-end gap-0.5">
                              <button
                                type="button"
                                aria-label={`Xem tóm tắt ${doc.title}`}
                                title="Xem nhanh tóm tắt & hồ sơ"
                                onClick={() => setDocPreview(doc)}
                                className="w-7 h-7 rounded-lg inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-blue-50 dark:hover:bg-blue-500/15 hover:text-blue-600 dark:hover:text-blue-400 transition-colors"
                              >
                                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                                  summarize
                                </span>
                              </button>
                              {!IS_MOCK_MODE &&
                                (doc.status === 'FAILED' || doc.status === 'INDEXED') && (
                                  <button
                                    type="button"
                                    aria-label={`Xử lý lại tài liệu ${doc.title}`}
                                    title="Xử lý lại & trích xuất lại"
                                    onClick={() => handleReprocess(doc)}
                                    className="w-7 h-7 rounded-lg inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-slate-100 dark:hover:bg-neutral-800 hover:text-blue-600 dark:hover:text-blue-400 transition-colors"
                                  >
                                    <span
                                      className="material-symbols-outlined text-[18px]"
                                      aria-hidden="true"
                                    >
                                      refresh
                                    </span>
                                  </button>
                                )}
                              <Link
                                to={`/documents/${doc.id}`}
                                aria-label={`Xem chi tiết ${doc.title}`}
                                title="Chi tiết & chỉnh sửa"
                                className="w-7 h-7 rounded-lg inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-slate-100 dark:hover:bg-neutral-800 hover:text-blue-600 dark:hover:text-blue-400 transition-colors"
                              >
                                <span
                                  className="material-symbols-outlined text-[18px]"
                                  aria-hidden="true"
                                >
                                  visibility
                                </span>
                              </Link>
                              <button
                                type="button"
                                aria-label={`Xóa tài liệu ${doc.title}`}
                                title="Xóa văn bản"
                                onClick={() => setDocToDelete(doc)}
                                className="w-7 h-7 rounded-lg inline-flex items-center justify-center text-slate-500 dark:text-neutral-400 hover:bg-rose-50 dark:hover:bg-rose-500/15 hover:text-rose-600 dark:hover:text-rose-400 transition-colors"
                              >
                                <span
                                  className="material-symbols-outlined text-[18px]"
                                  aria-hidden="true"
                                >
                                  delete_outline
                                </span>
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Mobile Document Card List (< md) */}
            <div className="md:hidden grid grid-cols-1 gap-3.5">
              {paginatedDocuments.map(({ doc, meta }) => {
                const visual = getFileVisual(doc.originalFilename || doc.title);
                const errInfo =
                  doc.status === 'FAILED' ? formatProcessingError(doc.errorMessage) : null;
                return (
                  <article
                    key={doc.id}
                    className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-4 shadow-card flex flex-col justify-between gap-3"
                  >
                    <div className="flex flex-col gap-2.5">
                      <div className="flex items-start gap-3 min-w-0">
                        <div
                          className={`w-10 h-10 rounded-xl ring-1 ring-inset flex items-center justify-center shrink-0 ${visual.bgCls} ${visual.textCls} ${visual.ringCls}`}
                        >
                          <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
                            {visual.icon}
                          </span>
                        </div>
                        <div className="flex flex-col gap-1 min-w-0 flex-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {doc.documentCode && (
                              <span className="font-mono text-[11px] font-medium px-2 py-0.5 rounded-md bg-slate-100 dark:bg-neutral-800 text-slate-800 dark:text-neutral-100 border border-slate-200/80 dark:border-neutral-700">
                                {doc.documentCode}
                              </span>
                            )}
                            <span
                              className={`font-label text-[11px] px-2 py-0.5 rounded-md border ${getDocTypeBadgeClass(
                                meta.docType
                              )}`}
                            >
                              {meta.docType}
                            </span>
                            {doc.ocrUsed && (
                              <span className="font-label text-[11px] px-2 py-0.5 rounded-md bg-violet-50 dark:bg-violet-500/15 text-violet-700 dark:text-violet-300">
                                OCR
                              </span>
                            )}
                          </div>
                          <Link
                            to={`/documents/${doc.id}`}
                            className="font-label text-label-lg text-slate-900 dark:text-white hover:text-blue-600 line-clamp-2"
                          >
                            {doc.title}
                          </Link>
                        </div>
                      </div>

                      {doc.summary && (
                        <div className="flex flex-col gap-0.5">
                          <span className="font-label text-[11px] uppercase tracking-wider text-slate-400">
                            Tóm tắt
                          </span>
                          <p className="font-body text-label-sm text-slate-600 dark:text-neutral-300 line-clamp-3">
                            {doc.summary}
                          </p>
                        </div>
                      )}

                      {meta.contentPreview && (
                        <div className="flex flex-col gap-0.5">
                          <span className="font-label text-[11px] uppercase tracking-wider text-slate-400">
                            Nội dung ({meta.sectionCount} mục)
                          </span>
                          <p className="font-body text-label-sm text-slate-500 dark:text-neutral-400 line-clamp-2">
                            {meta.contentPreview}
                          </p>
                        </div>
                      )}

                      <dl className="grid grid-cols-2 gap-2 text-[12px] text-slate-500 dark:text-neutral-400 pt-1">
                        <div>
                          <dt className="text-[11px] text-slate-400">Thời hạn</dt>
                          <dd className="text-slate-700 dark:text-neutral-200">{meta.periodText}</dd>
                        </div>
                        <div>
                          <dt className="text-[11px] text-slate-400">Đơn vị ban hành</dt>
                          <dd className="text-slate-700 dark:text-neutral-200 truncate">
                            {doc.issuingBody || '—'}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-[11px] text-slate-400">Ngày ban hành</dt>
                          <dd className="font-mono text-slate-700 dark:text-neutral-200">
                            {meta.issuedDateVN || '—'}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-[11px] text-slate-400">Người ký</dt>
                          <dd className="text-slate-700 dark:text-neutral-200 truncate">
                            {doc.signer || '—'}
                          </dd>
                        </div>
                      </dl>

                      <div className="flex flex-wrap items-center gap-1.5">
                        <StatusBadge tone={getValidityBadgeTone(meta.validityStatus)} icon={null}>
                          {meta.validityLabel}
                        </StatusBadge>
                        {renderAiStatusBadge(doc)}
                        <StatusBadge
                          tone={doc.accessScope === 'ADMIN_ONLY' ? 'primary' : 'neutral'}
                          icon={doc.accessScope === 'ADMIN_ONLY' ? 'lock' : null}
                        >
                          {getScopeLabel(doc.accessScope)}
                        </StatusBadge>
                      </div>

                      {doc.status === 'FAILED' && (
                        <div className="rounded-xl bg-rose-50/90 dark:bg-rose-500/10 border border-rose-200/80 dark:border-rose-500/25 p-2.5 flex flex-col gap-1">
                          <span className="font-label text-label-sm text-rose-700 dark:text-rose-300">
                            {errInfo?.summary || 'Không thể hoàn tất xử lý tài liệu này.'}
                          </span>
                          <p className="font-body text-[12px] text-rose-700/90 dark:text-rose-300/90">
                            {errInfo?.suggestion || 'Thử nhấn "Xử lý lại" hoặc liên hệ Quản trị viên nếu lỗi lặp lại.'}
                          </p>
                        </div>
                      )}
                    </div>

                    <div className="flex flex-wrap items-center justify-end gap-1.5 pt-2.5 border-t border-slate-100 dark:border-neutral-800">
                      <Button
                        variant="ghost"
                        size="sm"
                        icon="summarize"
                        onClick={() => setDocPreview(doc)}
                      >
                        Tóm tắt
                      </Button>
                      {!IS_MOCK_MODE && (doc.status === 'FAILED' || doc.status === 'INDEXED') && (
                        <button
                          type="button"
                          onClick={() => handleReprocess(doc)}
                          aria-label={`Xử lý lại tài liệu ${doc.title}`}
                          className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-slate-600 dark:text-neutral-300 bg-slate-100 dark:bg-neutral-800"
                        >
                          <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                            refresh
                          </span>
                        </button>
                      )}
                      <Link
                        to={`/documents/${doc.id}`}
                        className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-100 dark:bg-neutral-800 text-slate-700 dark:text-neutral-200 font-label text-label-sm"
                      >
                        <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
                          visibility
                        </span>
                        Chi tiết
                      </Link>
                      <button
                        type="button"
                        onClick={() => setDocToDelete(doc)}
                        aria-label={`Xóa tài liệu ${doc.title}`}
                        className="w-8 h-8 rounded-lg inline-flex items-center justify-center text-rose-600 dark:text-rose-400 bg-rose-50 dark:bg-rose-500/15"
                      >
                        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                          delete_outline
                        </span>
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>

            {/* Pagination Footer Bar */}
            {totalFiltered > 0 && (
              <nav
                aria-label="Phân trang danh sách văn bản"
                className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl px-4 py-3 shadow-card flex flex-col sm:flex-row items-center justify-between gap-3"
              >
                <div className="flex flex-wrap items-center justify-center sm:justify-start gap-3 text-label-sm text-slate-500 dark:text-neutral-400">
                  <label className="inline-flex items-center gap-2">
                    <span className="font-label">Hiển thị</span>
                    <select
                      aria-label="Số văn bản mỗi trang"
                      value={pageSize}
                      onChange={(e) => setPageSize(Number(e.target.value))}
                      className="rounded-lg bg-slate-50 dark:bg-neutral-900 border border-slate-200 dark:border-neutral-700 pl-2.5 pr-7 py-1 font-mono text-[12px] text-slate-800 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none cursor-pointer"
                    >
                      <option value={20}>20</option>
                      <option value={50}>50</option>
                      <option value={100}>100</option>
                    </select>
                    <span className="font-label">văn bản/trang</span>
                  </label>
                  <span className="font-body tabular-nums">
                    Đang xem <strong className="text-slate-900 dark:text-neutral-100">{rangeStart}–{rangeEnd}</strong> /{' '}
                    <strong className="text-slate-900 dark:text-neutral-100">{totalFiltered}</strong>
                  </span>
                </div>

                <div className="flex items-center gap-1.5 flex-wrap justify-center">
                  <Button
                    variant="secondary"
                    size="sm"
                    icon="chevron_left"
                    disabled={safePage <= 1}
                    onClick={() => goToPage(safePage - 1)}
                  >
                    Trước
                  </Button>
                  <div className="hidden sm:inline-flex items-center gap-1">
                    {pageItems.map((item) =>
                      typeof item === 'number' ? (
                        <button
                          key={item}
                          type="button"
                          onClick={() => goToPage(item)}
                          aria-current={item === safePage ? 'page' : undefined}
                          className={`min-w-[34px] h-8 px-2 rounded-lg font-mono text-[12px] tabular-nums transition-colors cursor-pointer ${
                            item === safePage
                              ? 'bg-blue-600 text-white font-semibold shadow-sm'
                              : 'text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800'
                          }`}
                        >
                          {item}
                        </button>
                      ) : (
                        <span key={item} className="px-1.5 text-slate-400 select-none">
                          …
                        </span>
                      )
                    )}
                  </div>
                  <span className="sm:hidden font-mono text-[12px] px-2 text-slate-600 dark:text-neutral-300 tabular-nums">
                    Trang {safePage} / {totalPages}
                  </span>
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={safePage >= totalPages}
                    onClick={() => goToPage(safePage + 1)}
                  >
                    Sau
                  </Button>
                </div>
              </nav>
            )}
          </>
        )}
      </section>

      {/* Quick Summary & Document Dossier Preview Modal */}
      <Modal
        open={Boolean(docPreview)}
        onClose={() => setDocPreview(null)}
        title={docPreview?.title || 'Hồ sơ & tóm tắt văn bản'}
        subtitle={
          docPreview
            ? `${docPreview.documentCode ? `Số ${docPreview.documentCode} · ` : ''}${previewMeta?.docType || ''}`
            : ''
        }
        maxWidth="max-w-2xl"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDocPreview(null)}>
              Đóng
            </Button>
            {docPreview && !IS_MOCK_MODE && docPreview.status === 'FAILED' && (
              <>
                {previewErr?.recommendedAction === 'ocr' && (
                  <Button
                    variant="secondary"
                    icon="document_scanner"
                    onClick={async () => {
                      const target = docPreview;
                      setDocPreview(null);
                      await handleReprocess(target, { mode: 'ocr_pages', forceOcr: true });
                    }}
                  >
                    Ép OCR
                  </Button>
                )}
                <Button
                  variant="secondary"
                  icon="refresh"
                  onClick={async () => {
                    const target = docPreview;
                    setDocPreview(null);
                    await handleReprocess(target);
                  }}
                >
                  Xử lý lại ngay
                </Button>
              </>
            )}
            {docPreview && (
              <Button
                variant="primary"
                icon="edit_document"
                onClick={() => {
                  const targetId = docPreview.id;
                  setDocPreview(null);
                  navigate(`/documents/${targetId}`);
                }}
              >
                Mở chi tiết &amp; chỉnh sửa
              </Button>
            )}
          </>
        }
      >
        {docPreview && previewMeta && (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-2">
              {docPreview.documentCode && (
                <span className="font-mono text-mono-sm px-2.5 py-1 rounded-lg bg-slate-100 dark:bg-neutral-800 text-slate-800 dark:text-neutral-100 border border-slate-200 dark:border-neutral-700">
                  {docPreview.documentCode}
                </span>
              )}
              <span
                className={`font-label text-label-sm px-2.5 py-1 rounded-lg border ${getDocTypeBadgeClass(
                  previewMeta.docType
                )}`}
              >
                {previewMeta.docType}
              </span>
              <StatusBadge tone={getValidityBadgeTone(previewMeta.validityStatus)} icon={null}>
                {previewMeta.validityLabel}
              </StatusBadge>
              {renderAiStatusBadge(docPreview)}
            </div>

            {docPreview.status === 'FAILED' && (
              <div className="rounded-2xl bg-rose-50/90 dark:bg-rose-500/10 border border-rose-200 dark:border-rose-500/30 p-4 flex flex-col gap-2">
                <div className="flex items-center gap-1.5 text-rose-700 dark:text-rose-300">
                  <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                    error
                  </span>
                  <span className="font-label text-label-md">Lý do lỗi xử lý</span>
                </div>
                <p className="font-body text-body-md text-rose-800 dark:text-rose-200 font-medium">
                  {previewErr?.summary || 'Không thể hoàn tất xử lý tài liệu này.'}
                </p>
                <p className="font-body text-label-sm text-rose-700 dark:text-rose-300">
                  {previewErr?.suggestion || 'Thử nhấn "Xử lý lại" hoặc liên hệ Quản trị viên nếu lỗi lặp lại.'}
                </p>
                {isAdmin && previewErr?.detail && (
                  <details className="mt-1">
                    <summary className="cursor-pointer font-label text-[12px] text-rose-700 dark:text-rose-300 hover:underline select-none">
                      Chi tiết kỹ thuật (dành cho Quản trị viên)
                    </summary>
                    <pre className="mt-2 font-mono text-[11px] text-rose-700 dark:text-rose-300/90 bg-white/70 dark:bg-neutral-950/60 border border-rose-200/70 dark:border-rose-500/20 rounded-xl p-2.5 whitespace-pre-wrap break-words max-h-36 overflow-y-auto">
                      {previewErr.detail}
                    </pre>
                  </details>
                )}
              </div>
            )}

            <div className="rounded-2xl bg-blue-50/60 dark:bg-blue-500/10 border border-blue-200/70 dark:border-blue-500/25 p-4 flex flex-col gap-1.5">
              <div className="flex items-center gap-1.5 text-blue-700 dark:text-blue-300">
                <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                  auto_awesome
                </span>
                <span className="font-label text-label-md">Tóm tắt nội dung văn bản</span>
              </div>
              <p className="font-body text-body-md text-slate-700 dark:text-neutral-200 leading-relaxed text-pretty">
                {docPreview.summary ||
                  'Văn bản chưa có phần tóm tắt. Bạn có thể bấm "Mở chi tiết & chỉnh sửa" để bổ sung hoặc chạy xử lý lại.'}
              </p>
            </div>

            <dl className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-body-md bg-slate-50/80 dark:bg-neutral-900/60 border border-slate-200/80 dark:border-neutral-800 rounded-2xl p-4">
              <div className="flex flex-col gap-0.5">
                <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Đơn vị ban hành
                </dt>
                <dd className="font-label text-label-md text-slate-900 dark:text-neutral-100">
                  {docPreview.issuingBody || 'Chưa cập nhật'}
                </dd>
              </div>
              <div className="flex flex-col gap-0.5">
                <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Ngày ban hành
                </dt>
                <dd className="font-mono text-mono-sm text-slate-900 dark:text-neutral-100">
                  {previewMeta.issuedDateVN || 'Chưa rõ'}
                </dd>
              </div>
              <div className="flex flex-col gap-0.5">
                <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Thời hạn &amp; Hiệu lực
                </dt>
                <dd className="font-label text-label-md text-slate-900 dark:text-neutral-100">
                  {previewMeta.periodText}
                </dd>
              </div>
              <div className="flex flex-col gap-0.5">
                <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Người ký
                </dt>
                <dd className="font-label text-label-md text-slate-900 dark:text-neutral-100">
                  {docPreview.signer || 'Chưa cập nhật'}
                </dd>
              </div>
              <div className="flex flex-col gap-0.5 sm:col-span-2">
                <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Nơi nhận / Đối tượng áp dụng
                </dt>
                <dd className="font-body text-body-md text-slate-800 dark:text-neutral-200">
                  {docPreview.recipients || 'Chưa cập nhật'}
                </dd>
              </div>
              <div className="flex flex-col gap-0.5">
                <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Phạm vi truy cập
                </dt>
                <dd className="font-label text-label-md text-slate-900 dark:text-neutral-100">
                  {getScopeLabel(docPreview.accessScope)}
                </dd>
              </div>
              <div className="flex flex-col gap-0.5">
                <dt className="font-label text-label-sm text-slate-500 dark:text-neutral-400">
                  Tệp gốc
                </dt>
                <dd className="font-mono text-mono-sm text-slate-700 dark:text-neutral-300 truncate">
                  {docPreview.originalFilename} ({docPreview.fileSize})
                </dd>
              </div>
            </dl>
          </div>
        )}
      </Modal>

      {/* Upload Modal */}
      <UploadDocumentModal
        open={uploadOpen}
        initialFiles={droppedFiles}
        onClose={() => {
          setUploadOpen(false);
          setDroppedFiles([]);
        }}
        onUploadFile={uploadDocument}
        onBatchComplete={handleBatchComplete}
      />

      {/* Delete Confirmation Modal */}
      <Modal
        open={Boolean(docToDelete)}
        onClose={() => setDocToDelete(null)}
        title="Xác nhận gỡ bỏ tài liệu"
        maxWidth="max-w-md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setDocToDelete(null)}>
              Hủy
            </Button>
            <Button variant="danger" icon="delete_outline" onClick={handleConfirmDelete}>
              Xóa khỏi bộ nhớ AI
            </Button>
          </>
        }
      >
        <p className="font-body text-body-md text-slate-600 dark:text-neutral-300 text-pretty">
          Bạn có chắc muốn gỡ văn bản{' '}
          <strong className="text-slate-900 dark:text-white">{docToDelete?.title}</strong>? Sau khi
          xóa, trợ lý AI sẽ không còn trích dẫn nội dung từ văn bản này nữa.
        </p>
      </Modal>
    </main>
  );
}

export default DocumentsPage;
