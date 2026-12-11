import React, { useEffect, useState } from 'react';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import ToggleSwitch from '../../components/ToggleSwitch.jsx';
import { StatusBanner } from '../../components/StateFeedback.jsx';

export function SettingsPage() {
  const { settings, saveSettings, syncDataSource } = useKnowledge();

  const [draft, setDraft] = useState(settings);
  const [saving, setSaving] = useState(false);
  const [banner, setBanner] = useState(null);
  const [syncingState, setSyncingState] = useState({});

  useEffect(() => {
    setDraft(settings);
  }, [settings]);

  function handleSourceToggle(sourceId, enabled) {
    setDraft((prev) => ({
      ...prev,
      dataSources: prev.dataSources.map((src) =>
        src.id === sourceId
          ? {
              ...src,
              autoSync: enabled,
              statusLabel: enabled ? 'Đang đồng bộ tự động' : 'Tạm dừng đồng bộ',
            }
          : src
      ),
    }));
  }

  async function handleSyncNow(sourceId) {
    setSyncingState((prev) => ({ ...prev, [sourceId]: 'syncing' }));
    try {
      await syncDataSource(sourceId);
      setSyncingState((prev) => ({ ...prev, [sourceId]: 'done' }));
      window.setTimeout(() => {
        setSyncingState((prev) => ({ ...prev, [sourceId]: null }));
      }, 1600);
    } catch (err) {
      setSyncingState((prev) => ({ ...prev, [sourceId]: null }));
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể đồng bộ nguồn dữ liệu.',
      });
    }
  }

  async function handleSave() {
    setSaving(true);
    setBanner(null);
    try {
      await saveSettings(draft);
      setBanner({
        tone: 'success',
        message: 'Đã lưu cài đặt hệ thống. Các thay đổi áp dụng ngay cho toàn bộ nhân viên.',
      });
      window.setTimeout(() => setBanner(null), 3500);
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể lưu cài đặt hệ thống.',
      });
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="flex-1 max-w-4xl w-full mx-auto px-gutter-lg py-gutter-xl flex flex-col gap-gutter-xl">
      {/* Page Header */}
      <section className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h1 className="font-display text-headline-lg text-light-on-surface text-balance">
            Cài đặt hệ thống &amp; Nguồn dữ liệu
          </h1>
          <p className="font-body text-body-md text-light-on-surface-variant text-pretty">
            Kết nối nơi lưu trữ tài liệu của công ty và tùy chỉnh cách trợ lý AI trả lời nhân viên.
          </p>
        </div>
        <Button variant="primary" icon="check" onClick={handleSave} disabled={saving}>
          {saving ? 'Đang lưu...' : 'Lưu thay đổi'}
        </Button>
      </section>

      {banner && (
        <StatusBanner tone={banner.tone} message={banner.message} onClose={() => setBanner(null)} />
      )}

      {/* Section 1: Data Sources */}
      <section className="flex flex-col gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h2 className="font-headline text-headline-md text-light-on-surface">
            Nguồn dữ liệu đồng bộ tự động
          </h2>
          <p className="font-body text-body-md text-light-on-surface-variant">
            Khi bạn sửa file trên các kho lưu trữ bên dưới, trợ lý AI sẽ tự động cập nhật kiến thức
            mới mà không cần tải lại thủ công.
          </p>
        </div>

        <div className="flex flex-col gap-gutter-md">
          {draft.dataSources.map((src) => {
            const syncStatus = syncingState[src.id];
            const buttonLabel =
              syncStatus === 'syncing'
                ? 'Đang đồng bộ...'
                : syncStatus === 'done'
                  ? 'Đã cập nhật'
                  : 'Đồng bộ ngay';

            return (
              <article
                key={src.id}
                className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col sm:flex-row sm:items-center justify-between gap-gutter-md"
              >
                <div className="flex items-start gap-gutter-md">
                  <div
                    className={`w-10 h-10 rounded bg-light-surface-container-low border border-light-outline-variant flex items-center justify-center shrink-0 ${
                      src.connected ? 'text-light-primary' : 'text-light-outline'
                    }`}
                  >
                    <span className="material-symbols-outlined text-[22px]" aria-hidden="true">
                      {src.icon}
                    </span>
                  </div>
                  <div className="flex flex-col gap-gutter-xs">
                    <div className="flex flex-wrap items-center gap-gutter-sm">
                      <h3 className="font-title text-title-md text-light-on-surface">
                        {src.name}
                      </h3>
                      {src.connected ? (
                        <StatusBadge tone={src.autoSync ? 'ready' : 'neutral'}>
                          {src.statusLabel}
                        </StatusBadge>
                      ) : (
                        <StatusBadge tone="neutral">{src.statusLabel}</StatusBadge>
                      )}
                    </div>
                    {src.connected ? (
                      <p className="font-body text-body-md text-light-on-surface-variant">
                        {src.pathLabel}{' '}
                        <span className="font-mono text-mono-sm text-light-on-surface">
                          {src.pathValue}
                        </span>{' '}
                        · Cập nhật {src.lastSynced}
                      </p>
                    ) : (
                      <p className="font-body text-body-md text-light-on-surface-variant">
                        {src.description}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-gutter-md shrink-0">
                  {src.available === false ? (
                    <span className="font-label text-label-sm px-gutter-md py-gutter-xs rounded bg-light-surface-container-low text-light-outline border border-light-outline-variant">
                      Chưa hỗ trợ
                    </span>
                  ) : src.connected ? (
                    <>
                      <button
                        type="button"
                        disabled={syncStatus === 'syncing'}
                        onClick={() => handleSyncNow(src.id)}
                        className="px-gutter-md py-gutter-sm rounded border border-light-outline-variant bg-light-surface-container-lowest text-light-on-surface hover:bg-light-surface-container-low transition-colors duration-state-change disabled:opacity-50"
                      >
                        <span className="font-label text-label-md">{buttonLabel}</span>
                      </button>
                      <ToggleSwitch
                        id={`toggle-${src.id}`}
                        checked={src.autoSync}
                        onChange={(checked) => handleSourceToggle(src.id, checked)}
                        label={`Bật đồng bộ ${src.name}`}
                      />
                    </>
                  ) : (
                    <button
                      type="button"
                      disabled={syncStatus === 'syncing'}
                      onClick={() => handleSyncNow(src.id)}
                      className="px-gutter-md py-gutter-sm rounded bg-light-surface-container-low text-light-primary hover:bg-light-surface-container transition-colors duration-state-change disabled:opacity-50"
                    >
                      <span className="font-label text-label-md">
                        {syncStatus === 'syncing' ? 'Đang kết nối...' : 'Kết nối ngay'}
                      </span>
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* Section 2: AI Behavior (Non-tech) */}
      <section className="flex flex-col gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h2 className="font-headline text-headline-md text-light-on-surface">
            Cách trợ lý AI trả lời
          </h2>
          <p className="font-body text-body-md text-light-on-surface-variant">
            Chọn mức độ an toàn và phong cách ngôn ngữ phù hợp với đội ngũ của bạn.
          </p>
        </div>

        <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg flex flex-col gap-gutter-lg">
          {/* Strictness Radio Group */}
          <div className="flex flex-col gap-gutter-sm">
            <span className="font-title text-title-md text-light-on-surface">
              Độ chặt chẽ khi trả lời
            </span>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-md items-stretch">
              <label
                className={`h-full rounded-md p-gutter-md flex items-start gap-gutter-sm cursor-pointer transition-colors duration-state-change ${
                  draft.aiBehavior.strictness === 'strict'
                    ? 'bg-light-surface-container-low border-2 border-light-primary'
                    : 'bg-light-surface-container-lowest border border-light-outline-variant hover:border-light-primary'
                }`}
              >
                <input
                  type="radio"
                  name="strictness"
                  value="strict"
                  checked={draft.aiBehavior.strictness === 'strict'}
                  onChange={() =>
                    setDraft((prev) => ({
                      ...prev,
                      aiBehavior: { ...prev.aiBehavior, strictness: 'strict' },
                    }))
                  }
                  className="mt-1 text-light-primary focus:ring-light-primary"
                />
                <div className="flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-lg text-light-on-surface">
                    Chỉ trả lời đúng theo tài liệu
                  </span>
                  <span className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    An toàn nhất. Nếu tài liệu không đề cập, AI sẽ báo chưa có thông tin thay vì tự
                    suy đoán.
                  </span>
                </div>
              </label>

              <label
                className={`h-full rounded-md p-gutter-md flex items-start gap-gutter-sm cursor-pointer transition-colors duration-state-change ${
                  draft.aiBehavior.strictness === 'flexible'
                    ? 'bg-light-surface-container-low border-2 border-light-primary'
                    : 'bg-light-surface-container-lowest border border-light-outline-variant hover:border-light-primary'
                }`}
              >
                <input
                  type="radio"
                  name="strictness"
                  value="flexible"
                  checked={draft.aiBehavior.strictness === 'flexible'}
                  onChange={() =>
                    setDraft((prev) => ({
                      ...prev,
                      aiBehavior: { ...prev.aiBehavior, strictness: 'flexible' },
                    }))
                  }
                  className="mt-1 text-light-primary focus:ring-light-primary"
                />
                <div className="flex flex-col gap-gutter-xs">
                  <span className="font-label text-label-lg text-light-on-surface">
                    Linh hoạt gợi ý cách diễn đạt
                  </span>
                  <span className="font-body text-body-md text-light-on-surface-variant text-pretty">
                    Dựa trên tài liệu gốc và gợi ý thêm mẫu câu trả lời mềm mỏng để gửi khách hàng.
                  </span>
                </div>
              </label>
            </div>
          </div>

          {/* Tone & Citations Row */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-gutter-lg pt-gutter-md border-t border-light-outline-variant">
            <label className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-lg text-light-on-surface">
                Giọng điệu trả lời
              </span>
              <select
                id="ai-tone-select"
                name="aiTone"
                value={draft.aiBehavior.tone}
                onChange={(e) =>
                  setDraft((prev) => ({
                    ...prev,
                    aiBehavior: { ...prev.aiBehavior, tone: e.target.value },
                  }))
                }
                className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
              >
                <option value="friendly">Thân thiện, lịch sự (Khuyên dùng)</option>
                <option value="concise">Ngắn gọn, đi thẳng vào ý chính</option>
                <option value="formal">Trang trọng, chuẩn mực văn bản</option>
              </select>
            </label>

            <div className="flex items-center justify-between gap-gutter-md bg-light-surface-container-low rounded-md px-gutter-md py-gutter-sm">
              <div className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-lg text-light-on-surface">
                  Luôn đính kèm nguồn trích dẫn
                </span>
                <span className="font-body text-body-md text-light-on-surface-variant">
                  Hiện tên file và số trang để kiểm chứng
                </span>
              </div>
              <ToggleSwitch
                id="toggle-always-citations"
                checked={draft.aiBehavior.alwaysShowCitations}
                onChange={(checked) =>
                  setDraft((prev) => ({
                    ...prev,
                    aiBehavior: { ...prev.aiBehavior, alwaysShowCitations: checked },
                  }))
                }
                label="Luôn đính kèm nguồn trích dẫn"
              />
            </div>
          </div>
        </article>
      </section>

      {/* Section 3: Permissions & Maintenance */}
      <section className="flex flex-col gap-gutter-md">
        <div className="flex flex-col gap-gutter-xs">
          <h2 className="font-headline text-headline-md text-light-on-surface">
            Phân quyền &amp; Nhắc nhở bảo trì
          </h2>
        </div>

        <article className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-lg grid grid-cols-1 md:grid-cols-2 gap-gutter-lg">
          <label className="flex flex-col gap-gutter-xs">
            <span className="font-label text-label-lg text-light-on-surface">
              Ai được phép tải tài liệu mới?
            </span>
            <select
              id="upload-permission-select"
              name="uploadPermission"
              value={draft.governance.uploadPermission}
              onChange={(e) =>
                setDraft((prev) => ({
                  ...prev,
                  governance: { ...prev.governance, uploadPermission: e.target.value },
                }))
              }
              className="w-full rounded bg-light-surface-container-lowest border border-light-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface focus:border-light-primary focus:ring-2 focus:ring-light-primary/20 focus:outline-none"
            >
              <option value="leaders">Chỉ Trưởng nhóm &amp; Admin</option>
              <option value="all">Tất cả nhân viên CSKH</option>
            </select>
          </label>

          <div className="flex items-center justify-between gap-gutter-md bg-light-surface-container-low rounded-md px-gutter-md py-gutter-sm">
            <div className="flex flex-col gap-gutter-xs">
              <span className="font-label text-label-lg text-light-on-surface">
                Nhắc kiểm tra tài liệu cũ
              </span>
              <span className="font-body text-body-md text-light-on-surface-variant">
                Báo Admin khi tài liệu quá 6 tháng chưa sửa
              </span>
            </div>
            <ToggleSwitch
              id="toggle-remind-stale"
              checked={draft.governance.remindStaleDocuments}
              onChange={(checked) =>
                setDraft((prev) => ({
                  ...prev,
                  governance: { ...prev.governance, remindStaleDocuments: checked },
                }))
              }
              label="Nhắc kiểm tra tài liệu cũ"
            />
          </div>
        </article>
      </section>
    </main>
  );
}

export default SettingsPage;
