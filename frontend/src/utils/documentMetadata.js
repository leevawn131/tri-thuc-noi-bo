export function formatDateVN(isoDate) {
  if (!isoDate) return '';
  const match = String(isoDate).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return String(isoDate);
  return `${match[3]}/${match[2]}/${match[1]}`;
}

export function getBusinessTodayIso() {
  // Always compute business day in Asia/Ho_Chi_Minh timezone to match Backend!
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Ho_Chi_Minh',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date());
  const byType = Object.fromEntries(parts.map((p) => [p.type, p.value]));
  return `${byType.year}-${byType.month}-${byType.day}`;
}

function addDaysIso(isoDate, days) {
  const [y, m, d] = isoDate.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + days));
  return `${dt.getUTCFullYear()}-${String(dt.getUTCMonth() + 1).padStart(2, '0')}-${String(
    dt.getUTCDate()
  ).padStart(2, '0')}`;
}

export function computeValidityClient(
  effectiveFrom,
  effectiveTo,
  validityNote = '',
  validityMode = null,
  refDateIso = null
) {
  const todayIso = refDateIso ? String(refDateIso).trim().slice(0, 10) : getBusinessTodayIso();
  const soonIso = addDaysIso(todayIso, 30);

  const start = effectiveFrom ? String(effectiveFrom).trim().slice(0, 10) : '';
  const end = effectiveTo ? String(effectiveTo).trim().slice(0, 10) : '';
  const mode = (validityMode || '').toUpperCase();
  const note = (validityNote || '').trim().toLowerCase();

  // Order matches backend compute_validity:
  // 1. Invalid / inverted range -> CONFLICT
  if (mode === 'CONFLICT' || (start && end && start > end)) {
    return { validityStatus: 'CONFLICT', validityLabel: 'Xung đột ngày hiệu lực' };
  }
  // 2. Expired (inclusive end date: still valid ON end date)
  if (end && end < todayIso) {
    return { validityStatus: 'EXPIRED', validityLabel: 'Hết hiệu lực' };
  }
  // 3. Not yet started (checked BEFORE expiring soon!)
  if (start && start > todayIso) {
    return { validityStatus: 'UPCOMING', validityLabel: 'Chưa có hiệu lực' };
  }
  // 4. Expiring within 30 days (still usable)
  if (end && end <= soonIso) {
    return { validityStatus: 'EXPIRING_SOON', validityLabel: 'Sắp hết hạn' };
  }
  // 5. Bounded or open start already started
  if (end || start) {
    return { validityStatus: 'ACTIVE', validityLabel: 'Còn hiệu lực' };
  }
  // 6. Explicitly confirmed unlimited
  if (
    mode === 'CONFIRMED_NO_EXPIRY' ||
    (note && ['không thời hạn', 'vô thời hạn', 'hiệu lực lâu dài'].some((kw) => note.includes(kw)))
  ) {
    return { validityStatus: 'NO_EXPIRY', validityLabel: 'Không thời hạn' };
  }
  // 7. Missing dates -> UNKNOWN (never fake NO_EXPIRY!)
  return { validityStatus: 'UNKNOWN', validityLabel: 'Chưa rõ thời hạn' };
}

export function formatValidityPeriod(doc) {
  if (!doc) return 'Chưa rõ thời hạn';
  const note = (doc.validityNote || '').trim();
  const fromVN = formatDateVN(doc.effectiveFrom);
  const toVN = formatDateVN(doc.effectiveTo);

  if (fromVN && toVN) {
    return note && note.includes(fromVN) ? note : `${fromVN} – ${toVN}`;
  }
  if (note) return note;
  if (fromVN) return `Từ ${fromVN}`;
  if (toVN) return `Đến hết ${toVN}`;
  if (doc.validityMode === 'CONFIRMED_NO_EXPIRY') return 'Không thời hạn';
  return 'Chưa rõ thời hạn';
}

export function getValidityBadgeTone(validityStatus) {
  if (validityStatus === 'ACTIVE') return 'ready';
  if (validityStatus === 'EXPIRING_SOON') return 'processing';
  if (validityStatus === 'EXPIRED' || validityStatus === 'CONFLICT') return 'failed';
  if (validityStatus === 'UPCOMING') return 'primary';
  return 'neutral';
}

export function getWorkflowBadgeMeta(workflowStatus) {
  switch (workflowStatus) {
    case 'PUBLISHED':
      return { tone: 'ready', label: 'Đã phát hành' };
    case 'PENDING_REVIEW':
      return { tone: 'processing', label: 'Chờ duyệt' };
    case 'DRAFT':
      return { tone: 'neutral', label: 'Bản nháp' };
    case 'SUPERSEDED':
      return { tone: 'neutral', label: 'Đã bị thay thế' };
    case 'REVOKED':
      return { tone: 'failed', label: 'Đã thu hồi' };
    default:
      return { tone: 'neutral', label: workflowStatus || 'Không rõ' };
  }
}

export function getReviewBadgeMeta(reviewStatus) {
  switch (reviewStatus) {
    case 'APPROVED':
      return { tone: 'ready', label: 'Đã duyệt nguồn' };
    case 'CONFLICT':
      return { tone: 'failed', label: 'Có xung đột' };
    case 'NEEDS_REVIEW':
      return { tone: 'processing', label: 'Cần rà soát' };
    case 'LEGACY_UNVERIFIED':
    default:
      return { tone: 'neutral', label: 'Dữ liệu cũ chưa duyệt' };
  }
}

const DOC_TYPE_STYLE_MAP = {
  'Kế hoạch':
    'bg-blue-50 text-blue-700 border-blue-200/80 dark:bg-blue-500/15 dark:text-blue-300 dark:border-blue-500/30',
  'Quy định':
    'bg-indigo-50 text-indigo-700 border-indigo-200/80 dark:bg-indigo-500/15 dark:text-indigo-300 dark:border-indigo-500/30',
  'Thông báo':
    'bg-sky-50 text-sky-700 border-sky-200/80 dark:bg-sky-500/15 dark:text-sky-300 dark:border-sky-500/30',
  'Quyết định':
    'bg-violet-50 text-violet-700 border-violet-200/80 dark:bg-violet-500/15 dark:text-violet-300 dark:border-violet-500/30',
  'Hướng dẫn':
    'bg-emerald-50 text-emerald-700 border-emerald-200/80 dark:bg-emerald-500/15 dark:text-emerald-300 dark:border-emerald-500/30',
  'Công văn':
    'bg-slate-100 text-slate-700 border-slate-200 dark:bg-neutral-800 dark:text-neutral-200 dark:border-neutral-700',
  'Quy trình':
    'bg-teal-50 text-teal-700 border-teal-200/80 dark:bg-teal-500/15 dark:text-teal-300 dark:border-teal-500/30',
  'Biên bản':
    'bg-amber-50 text-amber-800 border-amber-200/80 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30',
};

export function getDocTypeBadgeClass(docType) {
  return (
    DOC_TYPE_STYLE_MAP[docType] ||
    'bg-slate-100 text-slate-600 border-slate-200 dark:bg-neutral-800 dark:text-neutral-300 dark:border-neutral-700'
  );
}

export function formatProcessingError(rawError) {
  const raw = String(rawError || '').trim();
  if (!raw) return null;

  const cleanedDetail = raw
    .split('\n')
    .map((ln) => ln.trim())
    .filter((ln) => ln && !ln.toLowerCase().startsWith('for more information check:'))
    .join('\n')
    .trim();
  const detail = cleanedDetail || raw;
  const lower = detail.toLowerCase();

  let summary = 'Không thể hoàn tất xử lý tài liệu này.';
  let suggestion = 'Thử nhấn "Xử lý lại" hoặc liên hệ Quản trị viên nếu lỗi lặp lại.';
  let recommendedAction = 'reprocess';

  if (lower.includes('422') && lower.includes('/internal/embed')) {
    summary = 'Tài liệu quá dài khi gửi xử lý cùng lúc.';
    suggestion = 'Nhấn "Xử lý lại" để hệ thống tự chia nhỏ và đọc lại toàn bộ nội dung.';
    recommendedAction = 'reprocess';
  } else if (
    lower.includes('timeout') ||
    lower.includes('timed out') ||
    lower.includes('readtimeout')
  ) {
    summary = 'Tài liệu xử lý quá thời gian chờ.';
    suggestion =
      'Nhấn "Xử lý lại". Nếu là bản scan nhiều trang, có thể giảm độ phân giải OCR trong Cài đặt.';
    recommendedAction = 'reprocess';
  } else if (
    lower.includes('502') ||
    lower.includes('503') ||
    lower.includes('connecterror') ||
    lower.includes('connection')
  ) {
    summary = 'Hệ thống đọc tài liệu đang tạm gián đoạn.';
    suggestion = 'Vui lòng đợi ít phút rồi nhấn "Xử lý lại".';
    recommendedAction = 'reprocess';
  } else if (lower.includes('không trích xuất được nội dung')) {
    summary =
      'Không đọc được chữ từ tệp (có thể là bản scan mờ, đặt mật khẩu hoặc tệp hỏng).';
    suggestion = 'Thử nhấn "Ép OCR" hoặc kiểm tra lại tệp gốc rồi tải lên bản rõ hơn.';
    recommendedAction = 'ocr';
  } else if (lower.includes('dimension mismatch') || lower.includes('409')) {
    summary = 'Cấu hình mô hình tìm kiếm đang lệch với kho hiện tại.';
    suggestion = 'Vui lòng liên hệ Quản trị viên để đồng bộ lại chỉ mục.';
    recommendedAction = 'none';
  }

  return { summary, suggestion, recommendedAction, detail };
}

export function normalizeVietnameseSearch(value) {
  return String(value || '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/đ/g, 'd')
    .replace(/\s+/g, ' ')
    .trim();
}

const _PAGE_NUM_ONLY_RE =
  /^\s*(?:[-–—*[(]?\s*\d{1,4}\s*[-–—*\])]?|trang\s+\d{1,4}(?:\s*\/\s*\d{1,4})?|page\s+\d{1,4})\s*$/i;
const _PRIZE_ROW_RE =
  /^\s*\d+\s+[A-ZÀ-Ỹa-zà-ỹ][^.\n]{0,70}\b(?:Nhất|Nhì|Ba|Khuyến\s+khích|HCB|HCV|HCĐ|Đội\s+số\s+\d+)\b/i;
const _TABLE_COL_HEADER_RE =
  /^\s*(?:STT|TT|Số\s*TT)\b(?:\s*[|;\t]\s*|\s{2,}|\s+(?:Họ\s+và\s+tên|Tên|Đơn\s+vị|Nội\s+dung|Môn|Giải|Mã))/i;
const _PERSON_ROW_RE =
  /^\s*\d{1,3}[.)]?\s+[A-ZĐÂĂÊÔƠƯ][a-zà-ỹđ]+(?:\s+[A-ZĐÂĂÊÔƠƯ][a-zà-ỹđ]+){1,4}\s*(?:[|;]|Khoa|Phòng|Viện|Trường|Lớp|Đội)\b/;

export function getSafeSectionDisplayTitle(section, index = 0) {
  if (!section) return `Mục ${index + 1}`;
  const explicit = String(section.displayHeading || '').trim();
  if (explicit) return explicit;

  const raw = String(section.heading || '').trim();
  const content = String(section.content || '');
  const pgMatch = String(section.location || '').match(/Trang\s+(\d+)/i);
  const pg = section.pageNumber || (pgMatch ? Number(pgMatch[1]) : 1);

  const isBadRaw =
    !raw ||
    _PAGE_NUM_ONLY_RE.test(raw) ||
    _PRIZE_ROW_RE.test(raw) ||
    _TABLE_COL_HEADER_RE.test(raw) ||
    _PERSON_ROW_RE.test(raw) ||
    raw.split('|').length >= 3 ||
    raw.toLowerCase().startsWith('nội dung trang') ||
    raw.toLowerCase().startsWith('mục nội dung');

  if (!isBadRaw) return raw;

  const looksTable =
    section.sourceKind === 'TABLE_ROW' ||
    _PRIZE_ROW_RE.test(raw) ||
    _TABLE_COL_HEADER_RE.test(raw) ||
    content.split('\n').filter((ln) => ln.includes('|')).length >= 2 ||
    _PRIZE_ROW_RE.test(content);

  if (looksTable) {
    const isSports = /giải\s+thể\s+thao|cầu\s+lông|bóng\s+chuyền|đơn\s+nam|đơn\s+nữ/i.test(
      `${raw}\n${content}`
    );
    return isSports ? `Bảng kết quả · Trang ${pg}` : `Bảng dữ liệu · Trang ${pg}`;
  }
  if (pg > 1) return `Nội dung tiếp theo · Trang ${pg}`;
  return `Nội dung · Trang ${pg} (Mục ${index + 1})`;
}

export const VALIDITY_MODE_OPTIONS = [
  { value: 'BOUNDED', label: 'Có thời hạn' },
  { value: 'START_ONLY', label: 'Chỉ có ngày bắt đầu' },
  { value: 'CONFIRMED_NO_EXPIRY', label: 'Không thời hạn' },
  { value: 'UNKNOWN', label: 'Chưa xác định' },
];

export const RELATION_TYPE_META = {
  BASIS: { label: 'Căn cứ', tone: 'neutral' },
  CITES: { label: 'Viện dẫn', tone: 'neutral' },
  AMENDS: { label: 'Sửa đổi', tone: 'processing' },
  SUPPLEMENTS: { label: 'Bổ sung', tone: 'primary' },
  REPEALS: { label: 'Bãi bỏ', tone: 'failed' },
  SUPERSEDES: { label: 'Thay thế toàn văn', tone: 'failed' },
  REPLACES_PHRASE: { label: 'Thay cụm từ', tone: 'processing' },
  CORRIGENDUM: { label: 'Đính chính', tone: 'primary' },
  EXTENDS: { label: 'Gia hạn', tone: 'ready' },
  SUSPENDS: { label: 'Tạm ngưng', tone: 'failed' },
  RESTORES: { label: 'Khôi phục', tone: 'ready' },
  ATTACHED_REGULATION: { label: 'Quy chế kèm theo', tone: 'primary' },
  HAS_APPENDIX: { label: 'Phụ lục', tone: 'neutral' },
  CANDIDATE_SIMILAR: { label: 'Gợi ý tương tự', tone: 'neutral' },
};

export function getRelationApprovalMeta(status) {
  switch (status) {
    case 'APPROVED':
      return { tone: 'ready', label: 'Đã duyệt' };
    case 'REJECTED':
      return { tone: 'failed', label: 'Đã từ chối' };
    case 'NEEDS_RECHECK':
      return { tone: 'failed', label: 'Cần kiểm tra lại' };
    case 'PROPOSED':
    default:
      return { tone: 'processing', label: 'Đề xuất chờ duyệt' };
  }
}

export function getRelationResolutionMeta(status) {
  switch (status) {
    case 'RESOLVED':
      return { tone: 'ready', label: 'Đã nối đích' };
    case 'AMBIGUOUS':
      return { tone: 'failed', label: 'Nhiều đích khả dĩ' };
    case 'STALE_EVIDENCE':
      return { tone: 'failed', label: 'Bằng chứng đã sửa' };
    case 'UNRESOLVED':
    default:
      return { tone: 'neutral', label: 'Chưa tìm thấy đích' };
  }
}
