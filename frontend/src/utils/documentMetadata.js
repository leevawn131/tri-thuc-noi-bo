export function formatDateVN(isoDate) {
  if (!isoDate) return '';
  const match = String(isoDate).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!match) return String(isoDate);
  return `${match[3]}/${match[2]}/${match[1]}`;
}

export function computeValidityClient(effectiveFrom, effectiveTo, validityNote = '') {
  const now = new Date();
  const todayIso = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(
    now.getDate()
  ).padStart(2, '0')}`;

  const soonDate = new Date(now);
  soonDate.setDate(soonDate.getDate() + 30);
  const soonIso = `${soonDate.getFullYear()}-${String(soonDate.getMonth() + 1).padStart(
    2,
    '0'
  )}-${String(soonDate.getDate()).padStart(2, '0')}`;

  const start = effectiveFrom ? String(effectiveFrom).trim().slice(0, 10) : '';
  const end = effectiveTo ? String(effectiveTo).trim().slice(0, 10) : '';
  const note = (validityNote || '').trim().toLowerCase();

  if (end) {
    if (end < todayIso) {
      return { validityStatus: 'EXPIRED', validityLabel: 'Hết hiệu lực' };
    }
    if (end <= soonIso) {
      return { validityStatus: 'EXPIRING_SOON', validityLabel: 'Sắp hết hạn' };
    }
  }

  if (start && start > todayIso) {
    return { validityStatus: 'UPCOMING', validityLabel: 'Chưa có hiệu lực' };
  }

  if (end || start) {
    return { validityStatus: 'ACTIVE', validityLabel: 'Còn hiệu lực' };
  }

  if (
    note &&
    !['không thời hạn', 'vô thời hạn', 'chưa xác định'].some((kw) => note.includes(kw))
  ) {
    return { validityStatus: 'ACTIVE', validityLabel: 'Còn hiệu lực' };
  }

  return { validityStatus: 'NO_EXPIRY', validityLabel: 'Không thời hạn' };
}

export function formatValidityPeriod(doc) {
  if (!doc) return 'Không thời hạn';
  const note = (doc.validityNote || '').trim();
  const fromVN = formatDateVN(doc.effectiveFrom);
  const toVN = formatDateVN(doc.effectiveTo);

  if (fromVN && toVN) {
    return note && note.includes(fromVN) ? note : `${fromVN} – ${toVN}`;
  }
  if (note) return note;
  if (fromVN) return `Từ ${fromVN}`;
  if (toVN) return `Đến ${toVN}`;
  return 'Không thời hạn';
}

export function getValidityBadgeTone(validityStatus) {
  if (validityStatus === 'ACTIVE') return 'ready';
  if (validityStatus === 'EXPIRING_SOON') return 'processing';
  if (validityStatus === 'EXPIRED') return 'failed';
  if (validityStatus === 'UPCOMING') return 'primary';
  return 'neutral';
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
    'bg-slate-100 text-slate-700 border-slate-200 dark:bg-slate-800 dark:text-slate-200 dark:border-slate-700',
  'Quy trình':
    'bg-teal-50 text-teal-700 border-teal-200/80 dark:bg-teal-500/15 dark:text-teal-300 dark:border-teal-500/30',
  'Biên bản':
    'bg-amber-50 text-amber-800 border-amber-200/80 dark:bg-amber-500/15 dark:text-amber-300 dark:border-amber-500/30',
};

export function getDocTypeBadgeClass(docType) {
  return (
    DOC_TYPE_STYLE_MAP[docType] ||
    'bg-slate-100 text-slate-600 border-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:border-slate-700'
  );
}
