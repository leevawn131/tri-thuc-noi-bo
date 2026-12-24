import React, { useEffect, useMemo, useState } from 'react';
import { useKnowledge } from '../../contexts/KnowledgeContext.jsx';
import { DEFAULT_RAG_CONFIG } from '../../services/mockData.js';
import { ORG_PROFILES } from '../../utils/orgProfiles.js';
import Button from '../../components/Button.jsx';
import StatusBadge from '../../components/StatusBadge.jsx';
import ToggleSwitch from '../../components/ToggleSwitch.jsx';
import { StatusBanner } from '../../components/StateFeedback.jsx';

const NUM_CTX_PRESETS = [2048, 4096, 8192, 16384, 32768];

const RAG_NUMERIC_FIELDS = [
  { key: 'topK', label: 'Số đoạn truy xuất tối đa (top_k)', min: 1, max: 20, integer: true },
  { key: 'scoreThreshold', label: 'Ngưỡng điểm tương đồng tối thiểu', min: 0, max: 0.95, integer: false },
  { key: 'relativeScoreRatio', label: 'Tỷ lệ lọc tương đối theo điểm cao nhất', min: 0, max: 1, integer: false },
  { key: 'maxContextChunks', label: 'Số đoạn ngữ cảnh gửi LLM', min: 1, max: 10, integer: true },
  { key: 'maxCitations', label: 'Số nguồn trích dẫn tối đa', min: 1, max: 10, integer: true },
  { key: 'temperature', label: 'Độ sáng tạo (temperature)', min: 0, max: 1, integer: false },
  { key: 'topP', label: 'Ngưỡng lấy mẫu (top_p)', min: 0.1, max: 1, integer: false },
  { key: 'numCtx', label: 'Cửa sổ ngữ cảnh (num_ctx)', min: 1024, max: 32768, integer: true },
  { key: 'maxBullets', label: 'Số gạch đầu dòng chi tiết tối đa', min: 1, max: 12, integer: true },
  { key: 'chunkMaxChars', label: 'Độ dài tối đa mỗi đoạn', min: 200, max: 3000, integer: true },
  { key: 'chunkOverlapChars', label: 'Độ gối đầu giữa các đoạn', min: 0, max: 1000, integer: true },
  { key: 'ocrPdfDpi', label: 'Độ phân giải OCR PDF (DPI)', min: 100, max: 400, integer: true },
];

function normalizeSettingsDraft(source) {
  return {
    ...source,
    ragConfig: {
      ...DEFAULT_RAG_CONFIG,
      ...(source?.ragConfig || {}),
    },
    branding: {
      orgProfile: source?.branding?.orgProfile || 'vinhuni',
      orgName: source?.branding?.orgName || 'Trường Đại học Vinh',
      orgShortName: source?.branding?.orgShortName || 'ĐH Vinh',
      assistantDisplayName: source?.branding?.assistantDisplayName || 'KnowDesk AI',
      orgDomainConfig: source?.branding?.orgDomainConfig || {},
    },
  };
}

function RagNumberControl({
  id,
  label,
  hint,
  value,
  onChange,
  min,
  max,
  step = 1,
  unit = '',
  integer = false,
}) {
  const numericVal = Number(value);
  const sliderVal = Number.isFinite(numericVal) ? Math.min(max, Math.max(min, numericVal)) : min;

  function handleNumberChange(e) {
    const raw = e.target.value;
    if (raw === '') {
      onChange('');
      return;
    }
    const parsed = integer ? parseInt(raw, 10) : parseFloat(raw);
    if (!Number.isNaN(parsed)) {
      onChange(parsed);
    }
  }

  function handleBlur() {
    const parsed = integer ? parseInt(value, 10) : parseFloat(value);
    if (!Number.isFinite(parsed)) {
      onChange(min);
      return;
    }
    const clamped = Math.min(max, Math.max(min, parsed));
    onChange(integer ? Math.round(clamped) : Math.round(clamped * 100) / 100);
  }

  return (
    <div className="rounded-2xl bg-slate-50/75 dark:bg-neutral-900/60 border border-slate-200/80 dark:border-neutral-800 p-4 flex flex-col gap-2.5">
      <div className="flex items-start justify-between gap-3">
        <div className="flex flex-col gap-0.5 min-w-0">
          <label htmlFor={id} className="font-label text-label-md text-slate-900 dark:text-white">
            {label}
          </label>
          <p className="font-body text-label-sm text-slate-500 dark:text-neutral-400 text-pretty">
            {hint}
          </p>
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          <input
            id={id}
            name={id}
            type="number"
            min={min}
            max={max}
            step={step}
            value={value}
            onChange={handleNumberChange}
            onBlur={handleBlur}
            className="w-20 text-right font-mono text-mono-sm bg-white dark:bg-[#0A0A0A] border border-slate-200 dark:border-neutral-700 rounded-xl px-2.5 py-1.5 text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
          />
          {unit && (
            <span className="font-label text-[11px] text-slate-500 dark:text-neutral-400 whitespace-nowrap">
              {unit}
            </span>
          )}
        </div>
      </div>
      <div className="flex items-center gap-3">
        <span className="font-mono text-[11px] text-slate-400 dark:text-neutral-500 tabular-nums shrink-0">
          {min}
        </span>
        <input
          type="range"
          aria-label={`Thanh trượt ${label}`}
          min={min}
          max={max}
          step={step}
          value={sliderVal}
          onChange={(e) =>
            onChange(integer ? parseInt(e.target.value, 10) : parseFloat(e.target.value))
          }
          className="w-full accent-blue-600 cursor-pointer"
        />
        <span className="font-mono text-[11px] text-slate-400 dark:text-neutral-500 tabular-nums shrink-0">
          {max}
        </span>
      </div>
    </div>
  );
}

export function SettingsPage() {
  const { settings, saveSettings, syncDataSource } = useKnowledge();

  const [draft, setDraft] = useState(() => normalizeSettingsDraft(settings));
  const [saving, setSaving] = useState(false);
  const [banner, setBanner] = useState(null);
  const [syncingState, setSyncingState] = useState({});

  useEffect(() => {
    setDraft(normalizeSettingsDraft(settings));
  }, [settings]);

  const rag = draft.ragConfig || DEFAULT_RAG_CONFIG;

  const numCtxOptions = useMemo(() => {
    const current = Number(rag.numCtx);
    if (Number.isFinite(current) && !NUM_CTX_PRESETS.includes(current)) {
      return [...NUM_CTX_PRESETS, current].sort((a, b) => a - b);
    }
    return NUM_CTX_PRESETS;
  }, [rag.numCtx]);

  const maxOverlapAllowed = useMemo(() => {
    const maxChars = Number(rag.chunkMaxChars);
    if (!Number.isFinite(maxChars) || maxChars < 200) {
      return 1000;
    }
    return Math.max(0, Math.min(1000, maxChars - 50));
  }, [rag.chunkMaxChars]);

  function handleRagChange(field, nextValue) {
    setDraft((prev) => {
      const currentRag = { ...DEFAULT_RAG_CONFIG, ...(prev.ragConfig || {}) };
      const updatedRag = { ...currentRag, [field]: nextValue };

      if (
        field === 'chunkMaxChars' &&
        typeof nextValue === 'number' &&
        nextValue >= 200 &&
        Number(updatedRag.chunkOverlapChars) >= nextValue
      ) {
        updatedRag.chunkOverlapChars = Math.max(0, nextValue - 50);
      }

      return { ...prev, ragConfig: updatedRag };
    });
  }

  function handleResetRagDefaults() {
    setDraft((prev) => ({
      ...prev,
      ragConfig: { ...DEFAULT_RAG_CONFIG },
    }));
    setBanner({
      tone: 'info',
      message: 'Đã đưa 12 thông số RAG về mức mặc định. Nhấn "Lưu thay đổi" để áp dụng.',
    });
  }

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
    setBanner(null);

    const sanitizedRag = {};
    for (const field of RAG_NUMERIC_FIELDS) {
      const rawVal = rag[field.key];
      const numVal = field.integer ? parseInt(rawVal, 10) : parseFloat(rawVal);
      if (rawVal === '' || !Number.isFinite(numVal) || numVal < field.min || numVal > field.max) {
        setBanner({
          tone: 'error',
          message: `Thông số "${field.label}" phải nằm trong khoảng ${field.min} – ${field.max}.`,
        });
        window.scrollTo({ top: 0, behavior: 'smooth' });
        return;
      }
      sanitizedRag[field.key] = field.integer ? Math.round(numVal) : Math.round(numVal * 100) / 100;
    }

    if (sanitizedRag.chunkOverlapChars >= sanitizedRag.chunkMaxChars) {
      setBanner({
        tone: 'error',
        message: 'Độ gối đầu giữa các đoạn phải nhỏ hơn độ dài tối đa của mỗi đoạn.',
      });
      window.scrollTo({ top: 0, behavior: 'smooth' });
      return;
    }

    setSaving(true);
    try {
      const payload = { ...draft, ragConfig: sanitizedRag };
      await saveSettings(payload);
      setBanner({
        tone: 'success',
        message:
          'Đã lưu cài đặt hệ thống và thông số RAG. Không tự động chạy lại kho tài liệu; các tham số chia đoạn/OCR chỉ áp dụng cho tài liệu tải mới hoặc xử lý lại.',
      });
      window.setTimeout(() => setBanner(null), 3500);
    } catch (err) {
      setBanner({
        tone: 'error',
        message: err.message || 'Không thể lưu cài đặt hệ thống.',
      });
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="flex-1 max-w-4xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8 flex flex-col gap-8">
      {/* Page Header */}
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div className="flex flex-col gap-1">
          <h1 className="font-display text-headline-lg text-slate-900 dark:text-white text-balance">
            Cài đặt hệ thống &amp; Nguồn dữ liệu
          </h1>
          <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 text-pretty">
            Kết nối nơi lưu trữ tài liệu của Trường Đại học Vinh và tùy chỉnh cách trợ lý AI trả lời cán bộ, giảng viên.
          </p>
        </div>
        <Button variant="primary" icon="check" onClick={handleSave} disabled={saving}>
          {saving ? 'Đang lưu...' : 'Lưu thay đổi'}
        </Button>
      </section>

      {banner && (
        <StatusBanner tone={banner.tone} message={banner.message} onClose={() => setBanner(null)} />
      )}

      {/* Section 0: Organization Branding Profile */}
      <section className="flex flex-col gap-3.5">
        <div className="flex flex-col gap-1">
          <h2 className="font-headline text-headline-md text-slate-900 dark:text-white">
            Hồ sơ tổ chức &amp; thương hiệu hiển thị
          </h2>
          <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
            Đổi tên hiển thị và câu hỏi mẫu giữa hồ sơ Trường Đại học Vinh hoặc doanh nghiệp trung tính (không làm thay đổi quyền hay trộn dữ liệu kho).
          </p>
        </div>
        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card grid grid-cols-1 md:grid-cols-2 gap-4">
          <label className="flex flex-col gap-1.5" htmlFor="org-profile-select">
            <span className="font-label text-label-md text-slate-900 dark:text-white">
              Hồ sơ mặc định
            </span>
            <select
              id="org-profile-select"
              value={draft.branding.orgProfile}
              onChange={(e) => {
                const code = e.target.value;
                const preset = ORG_PROFILES[code] || ORG_PROFILES.vinhuni;
                setDraft((prev) => ({
                  ...prev,
                  branding: {
                    ...prev.branding,
                    orgProfile: code,
                    orgName: preset.orgName,
                    orgShortName: preset.orgShortName,
                    assistantDisplayName: preset.assistantDisplayName,
                  },
                }));
              }}
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3.5 pr-10 py-2.5 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            >
              <option value="vinhuni">Trường Đại học Vinh</option>
              <option value="enterprise">Doanh nghiệp trung tính</option>
            </select>
          </label>
          <label className="flex flex-col gap-1.5" htmlFor="org-name-input">
            <span className="font-label text-label-md text-slate-900 dark:text-white">
              Tên tổ chức hiển thị
            </span>
            <input
              id="org-name-input"
              type="text"
              value={draft.branding.orgName}
              onChange={(e) =>
                setDraft((prev) => ({
                  ...prev,
                  branding: { ...prev.branding, orgName: e.target.value },
                }))
              }
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 px-3.5 py-2.5 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            />
          </label>
        </article>
      </section>

      {/* Section 1: Data Sources */}
      <section className="flex flex-col gap-3.5">
        <div className="flex flex-col gap-1">
          <h2 className="font-headline text-headline-md text-slate-900 dark:text-white">
            Nguồn dữ liệu đồng bộ tự động
          </h2>
          <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
            Khi bạn sửa file trên các kho lưu trữ bên dưới, trợ lý AI sẽ tự động cập nhật kiến thức
            mới mà không cần tải lại thủ công.
          </p>
        </div>

        <div className="flex flex-col gap-3">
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
                className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 shadow-card flex flex-col sm:flex-row sm:items-center justify-between gap-4"
              >
                <div className="flex items-start gap-3.5">
                  <div
                    className={`w-11 h-11 rounded-xl border flex items-center justify-center shrink-0 ${
                      src.connected
                        ? 'bg-blue-50 dark:bg-blue-500/15 border-blue-200/70 dark:border-blue-500/25 text-blue-600 dark:text-blue-400'
                        : 'bg-slate-100 dark:bg-neutral-800/80 border-slate-200 dark:border-neutral-700 text-slate-400 dark:text-neutral-400'
                    }`}
                  >
                    <span className="material-symbols-outlined text-[22px]" aria-hidden="true">
                      {src.icon}
                    </span>
                  </div>
                  <div className="flex flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="font-title text-title-md text-slate-900 dark:text-white">
                        {src.name}
                      </h3>
                      {src.connected ? (
                        <StatusBadge tone={src.autoSync ? 'ready' : 'neutral'}>
                          {src.statusLabel}
                        </StatusBadge>
                      ) : (
                        <StatusBadge tone="neutral" icon={null}>
                          {src.statusLabel}
                        </StatusBadge>
                      )}
                    </div>
                    {src.connected ? (
                      <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
                        {src.pathLabel}{' '}
                        <span className="font-mono text-mono-sm text-slate-800 dark:text-neutral-200">
                          {src.pathValue}
                        </span>{' '}
                        · Cập nhật {src.lastSynced}
                      </p>
                    ) : (
                      <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
                        {src.description}
                      </p>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-3 shrink-0">
                  {src.available === false ? (
                    <span className="font-label text-label-sm px-3.5 py-1.5 rounded-xl bg-slate-100 dark:bg-neutral-800 text-slate-500 dark:text-neutral-400 border border-slate-200 dark:border-neutral-700">
                      Chưa hỗ trợ
                    </span>
                  ) : src.connected ? (
                    <>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={syncStatus === 'syncing'}
                        onClick={() => handleSyncNow(src.id)}
                      >
                        {buttonLabel}
                      </Button>
                      <ToggleSwitch
                        id={`toggle-${src.id}`}
                        checked={src.autoSync}
                        onChange={(checked) => handleSourceToggle(src.id, checked)}
                        label={`Bật đồng bộ ${src.name}`}
                      />
                    </>
                  ) : (
                    <Button
                      variant="subtle"
                      size="sm"
                      disabled={syncStatus === 'syncing'}
                      onClick={() => handleSyncNow(src.id)}
                    >
                      {syncStatus === 'syncing' ? 'Đang kết nối...' : 'Kết nối ngay'}
                    </Button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* Section 2: AI Behavior */}
      <section className="flex flex-col gap-3.5">
        <div className="flex flex-col gap-1">
          <h2 className="font-headline text-headline-md text-slate-900 dark:text-white">
            Cách trợ lý AI trả lời
          </h2>
          <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
            Chọn mức độ an toàn và phong cách ngôn ngữ phù hợp với đội ngũ của bạn.
          </p>
        </div>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 sm:p-6 shadow-card flex flex-col gap-5">
          {/* Strictness Radio Group */}
          <div className="flex flex-col gap-2.5">
            <span className="font-title text-title-md text-slate-900 dark:text-white">
              Độ chặt chẽ khi trả lời
            </span>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 items-stretch">
              <label
                className={`h-full rounded-2xl p-4 flex items-start gap-3 cursor-pointer transition-all ${
                  draft.aiBehavior.strictness === 'strict'
                    ? 'bg-blue-50/70 dark:bg-blue-500/15 border-2 border-blue-600 dark:border-blue-500'
                    : 'bg-slate-50/60 dark:bg-neutral-900/60 border border-slate-200 dark:border-neutral-800 hover:border-blue-400'
                }`}
              >
                <input
                  id="strictness-strict"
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
                  className="mt-1 text-blue-600 focus:ring-blue-500"
                />
                <div className="flex flex-col gap-1">
                  <span className="font-label text-label-lg text-slate-900 dark:text-white">
                    Chỉ trả lời đúng theo tài liệu
                  </span>
                  <span className="font-body text-body-md text-slate-600 dark:text-neutral-300 text-pretty">
                    An toàn nhất. Nếu tài liệu không đề cập, AI sẽ báo chưa có thông tin thay vì tự
                    suy đoán.
                  </span>
                </div>
              </label>

              <label
                className={`h-full rounded-2xl p-4 flex items-start gap-3 cursor-pointer transition-all ${
                  draft.aiBehavior.strictness === 'flexible'
                    ? 'bg-blue-50/70 dark:bg-blue-500/15 border-2 border-blue-600 dark:border-blue-500'
                    : 'bg-slate-50/60 dark:bg-neutral-900/60 border border-slate-200 dark:border-neutral-800 hover:border-blue-400'
                }`}
              >
                <input
                  id="strictness-flexible"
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
                  className="mt-1 text-blue-600 focus:ring-blue-500"
                />
                <div className="flex flex-col gap-1">
                  <span className="font-label text-label-lg text-slate-900 dark:text-white">
                    Linh hoạt gợi ý cách diễn đạt
                  </span>
                  <span className="font-body text-body-md text-slate-600 dark:text-neutral-300 text-pretty">
                    Dựa trên tài liệu gốc và gợi ý thêm cách giải đáp rõ ràng cho sinh viên, người học.
                  </span>
                </div>
              </label>
            </div>
          </div>

          {/* Tone & Citations Row */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5 pt-4 border-t border-slate-100 dark:border-neutral-800">
            <label className="flex flex-col gap-1.5" htmlFor="ai-tone-select">
              <span className="font-label text-label-lg text-slate-900 dark:text-white">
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
                className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3.5 pr-10 py-2.5 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
              >
                <option value="friendly">Thân thiện, lịch sự (Khuyên dùng)</option>
                <option value="concise">Ngắn gọn, đi thẳng vào ý chính</option>
                <option value="formal">Trang trọng, chuẩn mực văn bản</option>
              </select>
            </label>

            <div className="flex items-center justify-between gap-4 bg-slate-50/80 dark:bg-neutral-900/60 border border-slate-200/80 dark:border-neutral-800 rounded-2xl px-4 py-3">
              <div className="flex flex-col gap-0.5">
                <span className="font-label text-label-lg text-slate-900 dark:text-white">
                  Luôn đính kèm nguồn trích dẫn
                </span>
                <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400">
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

      {/* Section 3: Detailed RAG Parameters */}
      <section className="flex flex-col gap-3.5" aria-labelledby="rag-config-heading">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex flex-col gap-1">
            <h2 id="rag-config-heading" className="font-headline text-headline-md text-slate-900 dark:text-white">
              Thông số RAG chi tiết
            </h2>
            <p className="font-body text-body-md text-slate-500 dark:text-neutral-400">
              Tinh chỉnh độ nhạy tìm kiếm vector, tham số sinh câu trả lời Ollama, độ dài đoạn văn bản và mật độ quét OCR.
            </p>
          </div>
          <Button variant="subtle" size="sm" icon="restart_alt" onClick={handleResetRagDefaults}>
            Khôi phục mặc định
          </Button>
        </div>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 sm:p-6 shadow-card flex flex-col gap-6">
          {/* Group 1: Retrieval */}
          <div className="flex flex-col gap-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-[20px] text-blue-600 dark:text-blue-400" aria-hidden="true">
                  manage_search
                </span>
                <h3 className="font-title text-title-md text-slate-900 dark:text-white">
                  Truy xuất ngữ nghĩa (Retrieval)
                </h3>
              </div>
              <StatusBadge tone="ready" icon={null}>
                Áp dụng ngay
              </StatusBadge>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <RagNumberControl
                id="rag-top-k"
                label="Số đoạn truy xuất tối đa (top_k)"
                hint="Số lượng đoạn ứng viên lấy từ Qdrant ở bước tìm kiếm đầu tiên."
                value={rag.topK}
                onChange={(v) => handleRagChange('topK', v)}
                min={1}
                max={20}
                step={1}
                unit="đoạn"
                integer
              />
              <RagNumberControl
                id="rag-score-threshold"
                label="Ngưỡng điểm tương đồng tối thiểu"
                hint="Điểm Cosine tối thiểu (0.0 – 0.95). Tăng để lọc chặt câu hỏi lạc đề."
                value={rag.scoreThreshold}
                onChange={(v) => handleRagChange('scoreThreshold', v)}
                min={0}
                max={0.95}
                step={0.05}
              />
              <RagNumberControl
                id="rag-relative-ratio"
                label="Tỷ lệ lọc theo điểm cao nhất"
                hint="Chỉ giữ đoạn có điểm đạt tối thiểu tỷ lệ này so với đoạn khớp nhất."
                value={rag.relativeScoreRatio}
                onChange={(v) => handleRagChange('relativeScoreRatio', v)}
                min={0}
                max={1}
                step={0.05}
              />
              <RagNumberControl
                id="rag-max-context-chunks"
                label="Số đoạn ngữ cảnh gửi LLM"
                hint="Giới hạn số đoạn chắt lọc đưa vào prompt để tránh loãng ngữ cảnh."
                value={rag.maxContextChunks}
                onChange={(v) => handleRagChange('maxContextChunks', v)}
                min={1}
                max={10}
                step={1}
                unit="đoạn"
                integer
              />
              <RagNumberControl
                id="rag-max-citations"
                label="Số nguồn trích dẫn hiển thị"
                hint="Số thẻ nguồn tối đa gắn bên dưới mỗi câu trả lời."
                value={rag.maxCitations}
                onChange={(v) => handleRagChange('maxCitations', v)}
                min={1}
                max={10}
                step={1}
                unit="nguồn"
                integer
              />
            </div>
          </div>

          {/* Group 2: LLM Generation */}
          <div className="flex flex-col gap-3.5 pt-5 border-t border-slate-100 dark:border-neutral-800">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-[20px] text-indigo-600 dark:text-indigo-400" aria-hidden="true">
                  neurology
                </span>
                <h3 className="font-title text-title-md text-slate-900 dark:text-white">
                  Sinh câu trả lời (LLM / Ollama)
                </h3>
              </div>
              <StatusBadge tone="ready" icon={null}>
                Áp dụng ngay
              </StatusBadge>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <RagNumberControl
                id="rag-temperature"
                label="Độ sáng tạo (temperature)"
                hint="Thấp (0.0 – 0.2) giúp bám sát nguyên văn; cao hơn diễn đạt tự nhiên hơn."
                value={rag.temperature}
                onChange={(v) => handleRagChange('temperature', v)}
                min={0}
                max={1}
                step={0.05}
              />
              <RagNumberControl
                id="rag-top-p"
                label="Ngưỡng lấy mẫu (top_p)"
                hint="Thu hẹp tập từ vựng ứng viên khi sinh câu trả lời."
                value={rag.topP}
                onChange={(v) => handleRagChange('topP', v)}
                min={0.1}
                max={1}
                step={0.05}
              />

              <div className="rounded-2xl bg-slate-50/75 dark:bg-neutral-900/60 border border-slate-200/80 dark:border-neutral-800 p-4 flex flex-col justify-between gap-2.5">
                <div className="flex flex-col gap-0.5">
                  <label htmlFor="rag-num-ctx" className="font-label text-label-md text-slate-900 dark:text-white">
                    Cửa sổ ngữ cảnh Ollama (num_ctx)
                  </label>
                  <p className="font-body text-label-sm text-slate-500 dark:text-neutral-400 text-pretty">
                    Dung lượng token tối đa cho prompt và câu trả lời (tăng sẽ tốn RAM/VRAM hơn).
                  </p>
                </div>
                <select
                  id="rag-num-ctx"
                  name="ragNumCtx"
                  value={rag.numCtx}
                  onChange={(e) => handleRagChange('numCtx', parseInt(e.target.value, 10))}
                  className="w-full rounded-xl bg-white dark:bg-[#0A0A0A] border border-slate-200 dark:border-neutral-700 pl-3.5 pr-10 py-2 font-mono text-mono-sm text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
                >
                  {numCtxOptions.map((ctxVal) => (
                    <option key={ctxVal} value={ctxVal}>
                      {ctxVal.toLocaleString('en-US')} tokens
                    </option>
                  ))}
                </select>
              </div>

              <RagNumberControl
                id="rag-max-bullets"
                label="Số gạch đầu dòng chi tiết tối đa"
                hint="Giới hạn số ý liệt kê trình bày trong thẻ trả lời AI."
                value={rag.maxBullets}
                onChange={(v) => handleRagChange('maxBullets', v)}
                min={1}
                max={12}
                step={1}
                unit="ý"
                integer
              />
            </div>
          </div>

          {/* Group 3: Chunking & OCR */}
          <div className="flex flex-col gap-3.5 pt-5 border-t border-slate-100 dark:border-neutral-800">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="material-symbols-outlined text-[20px] text-amber-600 dark:text-amber-400" aria-hidden="true">
                  splitscreen
                </span>
                <h3 className="font-title text-title-md text-slate-900 dark:text-white">
                  Chia đoạn &amp; OCR tài liệu (Indexing)
                </h3>
              </div>
              <StatusBadge tone="processing" icon={null}>
                Áp dụng khi tải mới / Xử lý lại
              </StatusBadge>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <RagNumberControl
                id="rag-chunk-max-chars"
                label="Độ dài tối đa mỗi đoạn (ký tự)"
                hint="Kích thước tối đa khi cắt tài liệu thành các chunk lưu Qdrant."
                value={rag.chunkMaxChars}
                onChange={(v) => handleRagChange('chunkMaxChars', v)}
                min={200}
                max={3000}
                step={50}
                unit="ký tự"
                integer
              />
              <RagNumberControl
                id="rag-chunk-overlap-chars"
                label="Độ gối đầu giữa các đoạn"
                hint="Số ký tự lặp lại giữa hai đoạn kế tiếp để giữ ngữ cảnh liền mạch (phải nhỏ hơn độ dài đoạn)."
                value={rag.chunkOverlapChars}
                onChange={(v) => handleRagChange('chunkOverlapChars', v)}
                min={0}
                max={maxOverlapAllowed}
                step={10}
                unit="ký tự"
                integer
              />
              <RagNumberControl
                id="rag-ocr-pdf-dpi"
                label="Độ phân giải OCR PDF (DPI)"
                hint="Tăng DPI giúp nhận dạng chữ nhỏ trên bản scan nét hơn nhưng thời gian OCR lâu hơn."
                value={rag.ocrPdfDpi}
                onChange={(v) => handleRagChange('ocrPdfDpi', v)}
                min={100}
                max={400}
                step={25}
                unit="DPI"
                integer
              />
            </div>
          </div>
        </article>
      </section>

      {/* Section 4: Permissions & Maintenance */}
      <section className="flex flex-col gap-3.5">
        <div className="flex flex-col gap-1">
          <h2 className="font-headline text-headline-md text-slate-900 dark:text-white">
            Phân quyền &amp; Nhắc nhở bảo trì
          </h2>
        </div>

        <article className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-5 sm:p-6 shadow-card grid grid-cols-1 md:grid-cols-2 gap-5">
          <label className="flex flex-col gap-1.5" htmlFor="upload-permission-select">
            <span className="font-label text-label-lg text-slate-900 dark:text-white">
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
              className="w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border border-slate-200 dark:border-neutral-700 pl-3.5 pr-10 py-2.5 font-body text-body-md text-slate-900 dark:text-neutral-100 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/20 focus:outline-none"
            >
              <option value="leaders">Chỉ Ban Giám hiệu &amp; Quản lý tri thức</option>
              <option value="all">Tất cả cán bộ, giảng viên</option>
            </select>
          </label>

          <div className="flex items-center justify-between gap-4 bg-slate-50/80 dark:bg-neutral-900/60 border border-slate-200/80 dark:border-neutral-800 rounded-2xl px-4 py-3">
            <div className="flex flex-col gap-0.5">
              <span className="font-label text-label-lg text-slate-900 dark:text-white">
                Nhắc kiểm tra tài liệu cũ
              </span>
              <span className="font-body text-label-sm text-slate-500 dark:text-neutral-400">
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

      {/* Bottom Save Action Bar */}
      <div className="flex flex-wrap items-center justify-end gap-3 pt-2 border-t border-slate-200/70 dark:border-neutral-800/80">
        <Button variant="subtle" icon="restart_alt" onClick={handleResetRagDefaults}>
          Khôi phục mặc định RAG
        </Button>
        <Button variant="primary" icon="check" onClick={handleSave} disabled={saving}>
          {saving ? 'Đang lưu...' : 'Lưu thay đổi'}
        </Button>
      </div>
    </main>
  );
}

export default SettingsPage;
