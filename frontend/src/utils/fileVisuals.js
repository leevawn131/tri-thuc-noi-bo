export function getFileVisual(filename = '') {
  const lower = String(filename || '').toLowerCase().trim();

  if (lower.endsWith('.pdf')) {
    return {
      ext: 'PDF',
      icon: 'picture_as_pdf',
      bgCls: 'bg-rose-50 dark:bg-rose-500/15',
      textCls: 'text-rose-600 dark:text-rose-400',
      ringCls: 'ring-rose-200/80 dark:ring-rose-500/30',
    };
  }

  if (lower.endsWith('.docx') || lower.endsWith('.doc')) {
    return {
      ext: 'DOCX',
      icon: 'article',
      bgCls: 'bg-blue-50 dark:bg-blue-500/15',
      textCls: 'text-blue-600 dark:text-blue-400',
      ringCls: 'ring-blue-200/80 dark:ring-blue-500/30',
    };
  }

  if (lower.endsWith('.xlsx') || lower.endsWith('.xls')) {
    return {
      ext: 'XLSX',
      icon: 'table_chart',
      bgCls: 'bg-emerald-50 dark:bg-emerald-500/15',
      textCls: 'text-emerald-600 dark:text-emerald-400',
      ringCls: 'ring-emerald-200/80 dark:ring-emerald-500/30',
    };
  }

  if (['.png', '.jpg', '.jpeg', '.webp'].some((ext) => lower.endsWith(ext))) {
    return {
      ext: 'IMG',
      icon: 'image',
      bgCls: 'bg-violet-50 dark:bg-violet-500/15',
      textCls: 'text-violet-600 dark:text-violet-400',
      ringCls: 'ring-violet-200/80 dark:ring-violet-500/30',
    };
  }

  return {
    ext: lower.endsWith('.txt') ? 'TXT' : 'FILE',
    icon: 'description',
    bgCls: 'bg-slate-100 dark:bg-neutral-800/80',
    textCls: 'text-slate-600 dark:text-neutral-300',
    ringCls: 'ring-slate-200 dark:ring-neutral-700',
  };
}
