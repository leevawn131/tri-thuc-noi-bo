import React, { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import { ACCESS_SCOPES, DOCUMENT_CATEGORIES } from '../../services/mockData.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import Modal from '../../components/Modal.jsx';
import { EmptyState, LoadingState, StatusBanner } from '../../components/StateFeedback.jsx';
import { IS_MOCK_MODE } from '../../services/apiClient.js';

export function DocumentDetailPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const { documents, getDocumentDetail, updateDocument, reprocessDocument, deleteDocument } =
    useKnowledge();

  const doc = documents.find((d) => d.id === id);

  const [category, setCategory] = useState(doc?.category || DOCUMENT_CATEGORIES[0]);
  const [accessScope, setAccessScope] = useState(doc?.accessScope || 'ALL');
  const [sections, setSections] = useState(doc?.sections || []);
  const [loadingDetail, setLoadingDetail] = useState(!IS_MOCK_MODE);
  const [saving, setSaving] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);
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
          setBanner({ tone: 'error', message: err.message || 'Không thể tải chi tiết tài liệu.' });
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
      setCategory(doc.category);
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

  if (loadingDetail && !doc) {
    return (
      <main className="flex-1 max-w-4xl w-full mx-auto px-gutter-lg py-gutter-xl">
        <LoadingState message="Đang tải nội dung chi tiết tài liệu..." />
      </main>
    );
  }

  if (!doc) {
    return (
      <main className="flex-1 max-w-4xl w-full mx-auto px-gutter-lg py-gutter-xl">
        <EmptyState
          icon="description"
          title="Không tìm thấy tài liệu"
          description="Tài liệu này có thể đã bị xóa hoặc đường dẫn không còn hợp lệ."
          actionLabel="Quay lại danh sách tài liệu"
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
        heading: 'Quy định bổ sung mới',
        content: '',
      },
    ]);
  }

  function handleRemoveSection(sectionId) {
    setSections((prev) => prev.filter((sec) => sec.id !== sectionId));
  }

  async function handleSave() {
    setSaving(true);
    setBanner(null);
    try {
      await updateDocument(doc.id, { category, accessScope, sections });
      setBanner({
        tone: 'success',
        message:
          'Đã lưu nội dung mới. Trợ lý AI sẽ cập nhật chỉ mục tìm kiếm theo bản mới ngay lập tức.',
      });
      window.setTimeout(() => setBanner(null), 4000);
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể lưu thay đổi tài liệu.',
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
        message: err.message || 'Không thể xóa tài liệu.',
      });
    }
  }

  function handleTryAsk() {
    const firstHeading = sections[0]?.heading || doc.title;
    navigate('/chat', {
      state: { prefillQuestion: `Quy định chi tiết về "${firstHeading}" như thế nào?` },
    });
  }

  async function handleReprocess(forceOcr) {
    setReprocessing(true);
    setBanner(null);
    try {
      await reprocessDocument(doc.id, { forceOcr });
      setBanner({
        tone: 'info',
        message: forceOcr
          ? 'Đã xếp hàng xử lý lại toàn bộ trang bằng OCR. Nội dung sẽ tự cập nhật khi hoàn tất.'
          : 'Đã xếp hàng xử lý lại tài liệu theo cơ chế tự động nhận diện OCR.',
      });
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể yêu cầu xử lý lại tài liệu.',
      });
    } finally {
      setReprocessing(false);
    }
  }

  const lowerFilename = (doc.originalFilename || doc.title || '').toLowerCase();
  const canForceOcr =
    lowerFilename.endsWith('.pdf') ||
    ['.png', '.jpg', '.jpeg'].some((ext) => lowerFilename.endsWith(ext)) ||
    doc.status === 'FAILED';
  const isProcessingDoc = doc.status === 'PENDING' || doc.status === 'PROCESSING';

  return (
    <main className="flex-1 max-w-6xl w-full mx-auto px-gutter-lg py-gutter-xl flex flex-col gap-gutter-lg">
      {/* Contextual Back Link & Header */}
      <section className="flex flex-col gap-gutter-md">
        <div>
          <Link
            to="/documents"
            className="inline-flex items-center gap-gutter-xs text-light-primary hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary rounded"
          >
            <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
              arrow_back
            </span>
            <span className="font-label text-label-lg">Quay lại danh sách tài liệu</span>
          </Link>
        </div>

        <div className="flex flex-wrap items-start justify-between gap-gutter-md">
          <div className="flex flex-col gap-gutter-xs">
            <div className="flex flex-wrap items-center gap-gutter-sm">
              <h1 className="font-display text-headline-lg text-light-on-surface text-balance">
                {doc.title}
              </h1>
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
                    : 'Đang đọc tài liệu...'}
              </StatusBadge>
            </div>
            <p className="font-body text-body-md text-light-on-surface-variant">
              Bạn có thể sửa trực tiếp từng đoạn nội dung bên dưới nếu quy định thay đổi, sau đó
              bấm lưu để AI cập nhật ngay.
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-gutter-sm">
            <Button variant="secondary" icon="forum" onClick={handleTryAsk}>
              Hỏi thử tài liệu này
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

      {/* Two-Column Content + Metadata (Exact Stitch 8 + 4 Grid) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-xl items-start">
        {/* Left: Editable Sections (8 cols) */}
        <section
          className="lg:col-span-8 flex flex-col gap-gutter-md"
          aria-label="Các mục nội dung trong tài liệu"
        >
          <div className="flex items-center justify-between gap-gutter-md">
            <h2 className="font-headline text-headline-md text-light-on-surface">
              Nội dung AI đang ghi nhớ ({sections.length} mục)
            </h2>
            <Button variant="subtle" size="sm" icon="add" onClick={handleAddSection}>
              Thêm mục mới
            </Button>
          </div>

          <div className="flex flex-col gap-gutter-md">
            {sections.map((section, idx) => (
              <article
                key={section.id}
                className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm"
              >
                <header className="flex flex-wrap items-center justify-between gap-gutter-sm">
                  <div className="flex flex-wrap items-center gap-gutter-sm flex-1 min-w-0">
                    <span className="font-mono text-mono-sm px-gutter-sm py-gutter-xs rounded bg-light-surface-container-low text-light-on-surface-variant shrink-0">
                      {section.location}
                    </span>
                    <input
                      id={`section-heading-${section.id}`}
                      name={`sectionHeading_${section.id}`}
                      type="text"
                      value={section.heading}
                      onChange={(e) =>
                        handleSectionChange(section.id, 'heading', e.target.value)
                      }
                      aria-label={`Tiêu đề mục ${idx + 1}`}
                      className="flex-1 min-w-[200px] border-0 bg-transparent px-1 py-0.5 font-title text-title-md text-light-on-surface rounded focus:bg-light-surface-container-low focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
                    />
                  </div>
                  {sections.length > 1 && (
                    <button
                      type="button"
                      onClick={() => handleRemoveSection(section.id)}
                      aria-label={`Xóa mục ${section.heading}`}
                      className="w-8 h-8 rounded inline-flex items-center justify-center text-light-outline hover:bg-light-error-container hover:text-light-on-error-container transition-colors"
                    >
                      <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
                        delete_outline
                      </span>
                    </button>
                  )}
                </header>
                <label className="flex flex-col gap-gutter-xs">
                  <span className="sr-only">Nội dung {section.heading}</span>
                  <textarea
                    id={`section-content-${section.id}`}
                    name={`sectionContent_${section.id}`}
                    rows={3}
                    value={section.content}
                    placeholder="Nhập nội dung quy định mới để AI học..."
                    onChange={(e) =>
                      handleSectionChange(section.id, 'content', e.target.value)
                    }
                    className="w-full rounded bg-light-surface-container-low border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:bg-light-surface-container-lowest focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
                  />
                </label>
              </article>
            ))}
          </div>
        </section>

        {/* Right: Document Metadata & Danger Zone (4 cols) */}
        <aside className="lg:col-span-4 flex flex-col gap-gutter-lg" aria-label="Thông tin tài liệu">
          <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-md">
            <h2 className="font-title text-title-lg text-light-on-surface">Thông tin chung</h2>

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-light-on-surface">
                Danh mục phân loại
              </span>
              <select
                id="doc-category-select"
                name="category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              >
                {DOCUMENT_CATEGORIES.map((cat) => (
                  <option key={cat} value={cat}>
                    {cat}
                  </option>
                ))}
              </select>
            </label>

            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-md text-light-on-surface">
                Phạm vi truy cập
              </span>
              <select
                id="doc-scope-select"
                name="accessScope"
                value={accessScope}
                onChange={(e) => setAccessScope(e.target.value)}
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              >
                {ACCESS_SCOPES.map((scope) => (
                  <option key={scope.value} value={scope.value}>
                    {scope.label}
                  </option>
                ))}
              </select>
            </label>

            <div className="flex flex-col gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant">
              <div className="flex items-center justify-between gap-gutter-sm">
                <span className="font-body text-body-md text-light-on-surface-variant">
                  Nguồn tài liệu
                </span>
                <span className="font-label text-label-md text-light-on-surface">
                  {doc.source}
                </span>
              </div>
              <div className="flex items-center justify-between gap-gutter-sm">
                <span className="font-body text-body-md text-light-on-surface-variant">
                  Dung lượng tệp
                </span>
                <span className="font-mono text-mono-sm text-light-on-surface tabular-nums">
                  {doc.fileSize}
                </span>
              </div>
              <div className="flex items-center justify-between gap-gutter-sm">
                <span className="font-body text-body-md text-light-on-surface-variant">
                  Cập nhật lần cuối
                </span>
                <span className="font-mono text-mono-sm text-light-on-surface tabular-nums">
                  {doc.updatedAt}
                </span>
              </div>
              <div className="flex items-center justify-between gap-gutter-sm">
                <span className="font-body text-body-md text-light-on-surface-variant">
                  Số lần AI trích dẫn
                </span>
                <span className="font-label text-label-md text-light-primary tabular-nums">
                  {doc.citationCount} lượt tháng này
                </span>
              </div>
            </div>

            {!IS_MOCK_MODE && (
              <div className="flex flex-wrap items-center gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant">
                {canForceOcr && (
                  <Button
                    variant="secondary"
                    size="sm"
                    icon="document_scanner"
                    disabled={reprocessing || isProcessingDoc}
                    onClick={() => handleReprocess(true)}
                  >
                    Xử lý lại (ép OCR)
                  </Button>
                )}
                <Button
                  variant="subtle"
                  size="sm"
                  icon="refresh"
                  disabled={reprocessing || isProcessingDoc}
                  onClick={() => handleReprocess(false)}
                >
                  Xử lý lại tự động
                </Button>
              </div>
            )}
          </article>

          {/* Processing Logs (when available from Backend) */}
          {doc.processingLogs?.length > 0 && (
            <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm">
              <h3 className="font-title text-title-md text-light-on-surface">Nhật ký xử lý</h3>
              <ul className="flex flex-col gap-gutter-xs">
                {doc.processingLogs.slice(0, 6).map((lg) => (
                  <li
                    key={lg.id}
                    className="rounded bg-light-surface-container-low px-gutter-sm py-gutter-xs flex flex-col gap-0.5"
                  >
                    <div className="flex items-center justify-between gap-gutter-xs">
                      <span className="font-mono text-mono-sm text-light-primary">{lg.stage}</span>
                      <span className="font-mono text-mono-sm text-light-outline">{lg.createdAt}</span>
                    </div>
                    <span className="font-body text-label-sm text-light-on-surface-variant">
                      {lg.message}
                    </span>
                  </li>
                ))}
              </ul>
            </article>
          )}

          {/* Isolated Danger Zone */}
          <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-sm">
            <h3 className="font-title text-title-md text-light-on-surface">Gỡ bỏ tài liệu</h3>
            <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
              Nếu quy định này đã hết hiệu lực, bạn có thể xóa để AI không trích dẫn nhầm cho nhân
              viên.
            </p>
            <Button
              variant="danger"
              icon="delete_outline"
              className="mt-gutter-xs"
              onClick={() => setConfirmDeleteOpen(true)}
            >
              Xóa khỏi bộ nhớ AI
            </Button>
          </article>
        </aside>
      </div>

      <Modal
        open={confirmDeleteOpen}
        onClose={() => setConfirmDeleteOpen(false)}
        title="Xác nhận xóa tài liệu"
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
        <p className="font-body text-body-md text-light-on-surface-variant">
          Tài liệu <strong className="text-light-on-surface">{doc.title}</strong> sẽ bị gỡ khỏi
          kho tri thức ngay lập tức và trợ lý AI sẽ ngừng trích dẫn nội dung này.
        </p>
      </Modal>
    </main>
  );
}

export default DocumentDetailPage;
