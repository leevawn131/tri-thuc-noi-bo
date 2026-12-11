import React, { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import { ACCESS_SCOPES, DOCUMENT_CATEGORIES } from '../../services/mockData.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import Modal from '../../components/Modal.jsx';
import { EmptyState, ErrorState, LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';
import UploadDocumentModal from './UploadDocumentModal.jsx';

function formatNumber(num) {
  return new Intl.NumberFormat('vi-VN').format(num);
}

export function DocumentsPage() {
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
  const [activeCategory, setActiveCategory] = useState('Tất cả');
  const [uploadOpen, setUploadOpen] = useState(false);
  const [droppedFiles, setDroppedFiles] = useState([]);
  const [isDragging, setIsDragging] = useState(false);
  const [docToDelete, setDocToDelete] = useState(null);
  const [banner, setBanner] = useState(null);

  const filterCategories = ['Tất cả', ...DOCUMENT_CATEGORIES];

  const filteredDocuments = useMemo(() => {
    const query = searchQuery.trim().toLowerCase();
    return documents.filter((doc) => {
      const matchesSearch =
        !query ||
        doc.title.toLowerCase().includes(query) ||
        doc.category.toLowerCase().includes(query);
      const matchesCat = activeCategory === 'Tất cả' || doc.category === activeCategory;
      return matchesSearch && matchesCat;
    });
  }, [documents, searchQuery, activeCategory]);

  function getScopeLabel(scopeValue) {
    return ACCESS_SCOPES.find((s) => s.value === scopeValue)?.label || 'Toàn công ty';
  }

  function renderStatusBadge(doc) {
    if (doc.status === 'INDEXED') {
      return <StatusBadge tone="ready">AI đã học xong</StatusBadge>;
    }
    if (doc.status === 'PENDING') {
      return <StatusBadge tone="processing">Đang chờ xử lý...</StatusBadge>;
    }
    if (doc.status === 'PROCESSING') {
      return <StatusBadge tone="processing">Đang đọc tài liệu...</StatusBadge>;
    }
    return <StatusBadge tone="failed">Lỗi xử lý</StatusBadge>;
  }

  function handleBatchComplete({ successCount, failedCount = 0, titles = [] }) {
    setDroppedFiles([]);
    if (successCount <= 0) return;

    if (failedCount === 0 && successCount === 1 && titles[0]) {
      setBanner({
        tone: 'success',
        message: `Đã tiếp nhận "${titles[0]}". Hệ thống đang tự động đọc nội dung (bao gồm OCR nếu cần) và lập chỉ mục.`,
      });
      return;
    }

    if (failedCount === 0) {
      setBanner({
        tone: 'success',
        message: `Đã tiếp nhận ${successCount} tài liệu vào hàng đợi. Hệ thống đang tự động đọc nội dung và lập chỉ mục.`,
      });
      return;
    }

    setBanner({
      tone: 'info',
      message: `Đã tiếp nhận ${successCount} tài liệu hợp lệ vào hàng đợi (${failedCount} tệp chưa tải xong).`,
    });
  }

  async function handleReprocess(doc) {
    try {
      await reprocessDocument(doc.id);
      setBanner({
        tone: 'info',
        message: `Đã đưa tài liệu "${doc.title}" vào hàng đợi xử lý lại.`,
      });
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể yêu cầu xử lý lại tài liệu.',
      });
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
        message: `Đã gỡ bỏ tài liệu "${title}" khỏi kho tri thức của trợ lý AI.`,
      });
    } catch (err) {
      setDocToDelete(null);
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể xóa tài liệu. Vui lòng thử lại.',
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

  return (
    <main className="flex-1 max-w-6xl w-full mx-auto px-gutter-lg py-gutter-xl flex flex-col gap-gutter-xl">
      {/* Page Header */}
      <section className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h1 className="font-display text-headline-lg text-light-on-surface text-balance">
            Quản lý kho tài liệu
          </h1>
          <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
            Tải lên cùng lúc nhiều file Word, PDF, TXT, Excel hoặc ảnh chụp để trợ lý AI tự động
            nhận diện OCR và trả lời chính xác cho nhân viên.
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

      {/* Glanceable Overview Metrics (Exact Stitch 3-card row) */}
      <section
        aria-label="Tổng quan kho tri thức"
        className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg items-stretch"
      >
        <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface-variant">
            Tài liệu AI đã học
          </span>
          <div className="flex items-center justify-between gap-gutter-sm">
            <span className="font-display text-display-lg text-light-on-surface tabular-nums">
              {metrics.indexedCount}
            </span>
            <span className="font-label text-label-sm text-light-secondary">
              {metrics.processingCount > 0
                ? `${metrics.processingCount} tài liệu đang đọc`
                : `Tổng ${metrics.totalDocuments} tài liệu`}
            </span>
          </div>
        </article>

        <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface-variant">
            Câu hỏi đã giải đáp
          </span>
          <div className="flex items-center justify-between gap-gutter-sm">
            <span className="font-display text-display-lg text-light-on-surface tabular-nums">
              {formatNumber(metrics.totalAnsweredCount)}
            </span>
            <span className="font-label text-label-sm text-light-outline">
              96% có nguồn trích dẫn
            </span>
          </div>
        </article>

        <article className="h-full bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col justify-between gap-gutter-xs">
          <span className="font-label text-label-md text-light-on-surface-variant">
            Mức độ hài lòng
          </span>
          <div className="flex items-center justify-between gap-gutter-sm">
            <span className="font-display text-display-lg text-light-on-surface tabular-nums">
              {metrics.satisfactionRate}%
            </span>
            <span className="font-label text-label-sm text-light-outline">
              Từ {metrics.activeUsersCount} nhân sự hoạt động
            </span>
          </div>
        </article>
      </section>

      {/* Simple Drag & Drop Upload Zone */}
      <section aria-label="Tải tài liệu nhanh">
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
          className={`rounded-md p-gutter-lg border-2 border-dashed flex flex-col sm:flex-row items-center justify-between gap-gutter-md transition-colors duration-state-change cursor-pointer ${
            isDragging
              ? 'bg-light-surface-container border-light-primary'
              : 'bg-light-surface-container-low border-light-outline-variant hover:border-light-primary'
          }`}
        >
          <div className="flex items-center gap-gutter-md">
            <div className="w-12 h-12 rounded-md bg-light-surface-container-lowest border border-light-outline-variant text-light-primary flex items-center justify-center shrink-0">
              <span className="material-symbols-outlined text-[24px]" aria-hidden="true">
                upload_file
              </span>
            </div>
            <div className="flex flex-col gap-gutter-xs">
              <p className="font-title text-title-md text-light-on-surface">
                Kéo thả nhiều tài liệu vào đây để AI học ngay
              </p>
              <p className="font-body text-body-md text-light-on-surface-variant">
                Chọn tối đa 20 tệp mỗi lần (PDF, Word, TXT, Excel hoặc ảnh, tối đa 25MB/tệp). AI tự
                động phát hiện bản scan để nhận dạng chữ (OCR) khi cần.
              </p>
            </div>
          </div>
          <span className="font-label text-label-lg px-gutter-md py-gutter-sm rounded bg-light-surface-container-lowest border border-light-outline-variant text-light-primary shrink-0">
            Chọn nhiều file
          </span>
        </div>
      </section>

      {/* Document List Section */}
      <section className="flex flex-col gap-gutter-md">
        {/* Search & Category Filter Toolbar */}
        <div className="flex flex-wrap items-center justify-between gap-gutter-md">
          <div className="w-full sm:w-80">
            <label className="flex flex-col gap-gutter-xs">
              <span className="sr-only">Tìm tài liệu</span>
              <div className="relative flex items-center">
                <span
                  aria-hidden="true"
                  className="material-symbols-outlined text-[18px] text-light-outline absolute left-3 pointer-events-none"
                >
                  search
                </span>
                <input
                  id="doc-search-input"
                  name="documentSearch"
                  type="search"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Tìm theo tên tài liệu..."
                  className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant pl-10 pr-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface placeholder:text-light-outline focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
                />
              </div>
            </label>
          </div>

          {/* Category Filter Pills */}
          <div
            className="flex flex-wrap items-center gap-gutter-sm"
            role="group"
            aria-label="Lọc theo danh mục"
          >
            {filterCategories.map((cat) => {
              const active = activeCategory === cat;
              return (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setActiveCategory(cat)}
                  className={`px-gutter-md py-gutter-xs rounded-full font-label text-label-md transition-colors duration-state-change ${
                    active
                      ? 'bg-light-primary text-light-on-primary'
                      : 'bg-light-surface-container-lowest border border-light-outline-variant text-light-on-surface-variant hover:border-light-primary'
                  }`}
                >
                  {cat}
                </button>
              );
            })}
          </div>
        </div>

        {/* Document Table or State Views */}
        {loadingStates.documents && documents.length === 0 ? (
          <LoadingState message="Đang tải danh sách tài liệu..." />
        ) : errorStates.documents && documents.length === 0 ? (
          <ErrorState
            title="Không thể tải danh sách tài liệu"
            description={errorStates.documents}
            onRetry={refreshDocuments}
          />
        ) : filteredDocuments.length === 0 ? (
          <EmptyState
            icon={documents.length === 0 ? 'upload_file' : 'search_off'}
            title={
              documents.length === 0
                ? 'Kho tài liệu đang trống'
                : 'Không tìm thấy tài liệu phù hợp'
            }
            description={
              documents.length === 0
                ? 'Hãy tải lên tài liệu PDF, Word, TXT hoặc Excel đầu tiên để trợ lý AI bắt đầu học.'
                : 'Thử nhập từ khóa khác hoặc chọn lại mục “Tất cả” để xem toàn bộ kho tài liệu.'
            }
            actionLabel={documents.length === 0 ? 'Tải tài liệu đầu tiên' : 'Xóa bộ lọc'}
            onAction={() => {
              if (documents.length === 0) {
                setDroppedFiles([]);
                setUploadOpen(true);
              } else {
                setSearchQuery('');
                setActiveCategory('Tất cả');
              }
            }}
          />
        ) : (
          <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead className="bg-light-surface-container-low border-b border-light-outline-variant">
                <tr>
                  <th scope="col" className="px-gutter-lg py-gutter-md whitespace-nowrap">
                    <span className="font-label text-label-md text-light-on-surface-variant">
                      Tên tài liệu
                    </span>
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md whitespace-nowrap">
                    <span className="font-label text-label-md text-light-on-surface-variant">
                      Danh mục
                    </span>
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md whitespace-nowrap">
                    <span className="font-label text-label-md text-light-on-surface-variant">
                      Phạm vi
                    </span>
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md whitespace-nowrap">
                    <span className="font-label text-label-md text-light-on-surface-variant">
                      Ngày cập nhật
                    </span>
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md whitespace-nowrap">
                    <span className="font-label text-label-md text-light-on-surface-variant">
                      Trạng thái
                    </span>
                  </th>
                  <th scope="col" className="px-gutter-lg py-gutter-md text-right whitespace-nowrap">
                    <span className="font-label text-label-md text-light-on-surface-variant">
                      Thao tác
                    </span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-light-outline-variant">
                {filteredDocuments.map((doc) => (
                  <tr
                    key={doc.id}
                    className="hover:bg-light-surface-container-low/60 transition-colors duration-state-change"
                  >
                    <td className="px-gutter-lg py-gutter-md">
                      <div className="flex items-center gap-gutter-sm">
                        <span
                          className="material-symbols-outlined text-[20px] text-light-primary shrink-0"
                          aria-hidden="true"
                        >
                          description
                        </span>
                        <div className="flex flex-col">
                          <Link
                            to={`/documents/${doc.id}`}
                            className="font-label text-label-lg text-light-on-surface hover:text-light-primary transition-colors"
                          >
                            {doc.title}
                          </Link>
                          {doc.ocrUsed && (
                            <span className="font-label text-label-sm text-light-outline">
                              Đã nhận dạng chữ từ bản scan (OCR)
                            </span>
                          )}
                          {doc.status === 'FAILED' && doc.errorMessage && (
                            <span className="font-label text-label-sm text-light-error">
                              {doc.errorMessage}
                            </span>
                          )}
                        </div>
                      </div>
                    </td>
                    <td className="px-gutter-lg py-gutter-md">
                      <span className="font-body text-body-md text-light-on-surface-variant">
                        {doc.category}
                      </span>
                    </td>
                    <td className="px-gutter-lg py-gutter-md">
                      <StatusBadge
                        tone={doc.accessScope === 'ADMIN_ONLY' ? 'primary' : 'neutral'}
                        icon={doc.accessScope === 'ADMIN_ONLY' ? 'lock' : null}
                      >
                        {getScopeLabel(doc.accessScope)}
                      </StatusBadge>
                    </td>
                    <td className="px-gutter-lg py-gutter-md">
                      <span className="font-mono text-mono-sm text-light-outline tabular-nums">
                        {doc.updatedAt}
                      </span>
                    </td>
                    <td className="px-gutter-lg py-gutter-md">{renderStatusBadge(doc)}</td>
                    <td className="px-gutter-lg py-gutter-md text-right">
                      <div className="inline-flex items-center gap-gutter-xs">
                        {!IS_MOCK_MODE && (doc.status === 'FAILED' || doc.status === 'INDEXED') && (
                          <button
                            type="button"
                            aria-label={`Xử lý lại tài liệu ${doc.title}`}
                            title="Xử lý lại tài liệu"
                            onClick={() => handleReprocess(doc)}
                            className="w-9 h-9 rounded inline-flex items-center justify-center text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-primary transition-colors duration-state-change"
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
                          aria-label={`Xem tài liệu ${doc.title}`}
                          className="w-9 h-9 rounded inline-flex items-center justify-center text-light-on-surface-variant hover:bg-light-surface-container hover:text-light-primary transition-colors duration-state-change"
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
                          onClick={() => setDocToDelete(doc)}
                          className="w-9 h-9 rounded inline-flex items-center justify-center text-light-on-surface-variant hover:bg-light-error-container hover:text-light-on-error-container transition-colors duration-state-change"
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
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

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
        <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
          Bạn có chắc muốn gỡ tài liệu{' '}
          <strong className="text-light-on-surface">{docToDelete?.title}</strong>? Sau khi xóa,
          trợ lý AI sẽ không còn trích dẫn nội dung từ tài liệu này nữa.
        </p>
      </Modal>
    </main>
  );
}

export default DocumentsPage;
