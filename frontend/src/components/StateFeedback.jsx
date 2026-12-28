import React from 'react';
import Button from './Button.jsx';

export function StatusBanner({ tone = 'success', message, onClose }) {
  if (!message) return null;

  const styles = {
    success: {
      box: 'bg-emerald-50/90 text-emerald-900 border-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-200 dark:border-emerald-500/30',
      iconCls: 'text-emerald-600 dark:text-emerald-400',
      icon: 'check_circle',
    },
    info: {
      box: 'bg-blue-50/90 text-blue-950 border-blue-200 dark:bg-blue-500/10 dark:text-blue-200 dark:border-blue-500/30',
      iconCls: 'text-blue-600 dark:text-blue-400',
      icon: 'info',
    },
    warning: {
      box: 'bg-amber-50/90 text-amber-950 border-amber-200 dark:bg-amber-500/10 dark:text-amber-200 dark:border-amber-500/30',
      iconCls: 'text-amber-600 dark:text-amber-400',
      icon: 'schedule',
    },
    error: {
      box: 'bg-rose-50/95 text-rose-950 border-rose-200 dark:bg-rose-500/10 dark:text-rose-200 dark:border-rose-500/30',
      iconCls: 'text-rose-600 dark:text-rose-400',
      icon: 'error',
    },
  };

  const current = styles[tone] || styles.info;

  return (
    <div
      role="status"
      className={`animate-surface-enter rounded-xl border px-4 py-3 flex items-center justify-between gap-3 shadow-xs ${current.box}`}
    >
      <div className="flex items-start sm:items-center gap-2.5 min-w-0">
        <span
          className={`material-symbols-outlined text-[19px] shrink-0 mt-0.5 sm:mt-0 ${current.iconCls}`}
          aria-hidden="true"
        >
          {current.icon}
        </span>
        <span className="font-label text-label-md leading-snug">{message}</span>
      </div>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Đóng thông báo"
          className="inline-flex items-center justify-center w-7 h-7 rounded-lg hover:bg-black/5 dark:hover:bg-white/10 transition-colors shrink-0"
        >
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
            close
          </span>
        </button>
      )}
    </div>
  );
}

export function LoadingState({ message = 'Đang tải dữ liệu...' }) {
  return (
    <div className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-10 shadow-card flex flex-col items-center justify-center gap-3 text-center">
      <div className="w-12 h-12 rounded-2xl bg-blue-50 dark:bg-blue-500/15 text-blue-600 dark:text-blue-400 ring-1 ring-blue-100 dark:ring-blue-500/25 flex items-center justify-center">
        <span className="material-symbols-outlined text-[22px] animate-spin" aria-hidden="true">
          progress_activity
        </span>
      </div>
      <p className="font-body text-body-md text-slate-600 dark:text-neutral-300">{message}</p>
    </div>
  );
}

export function EmptyState({ icon = 'folder_open', title, description, actionLabel, onAction }) {
  return (
    <div className="bg-white dark:bg-[#121212] border border-slate-200/90 dark:border-neutral-800 rounded-2xl p-10 shadow-card flex flex-col items-center justify-center gap-3 text-center">
      <div className="w-14 h-14 rounded-2xl bg-slate-100 dark:bg-neutral-800/80 border border-slate-200 dark:border-neutral-700 text-slate-400 dark:text-neutral-400 flex items-center justify-center">
        <span className="material-symbols-outlined text-[26px]" aria-hidden="true">
          {icon}
        </span>
      </div>
      <h3 className="font-title text-title-md text-slate-900 dark:text-neutral-100">{title}</h3>
      {description && (
        <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 max-w-md text-pretty">
          {description}
        </p>
      )}
      {actionLabel && onAction && (
        <div className="pt-2">
          <Button variant="secondary" onClick={onAction}>
            {actionLabel}
          </Button>
        </div>
      )}
    </div>
  );
}

export function ErrorState({ title = 'Không thể tải dữ liệu', description, onRetry }) {
  return (
    <div className="bg-white dark:bg-[#121212] border border-rose-200 dark:border-rose-500/30 rounded-2xl p-10 shadow-card flex flex-col items-center justify-center gap-3 text-center">
      <div className="w-14 h-14 rounded-2xl bg-rose-50 dark:bg-rose-500/15 text-rose-600 dark:text-rose-400 ring-1 ring-rose-200 dark:ring-rose-500/30 flex items-center justify-center">
        <span className="material-symbols-outlined text-[26px]" aria-hidden="true">
          error_outline
        </span>
      </div>
      <h3 className="font-title text-title-md text-slate-900 dark:text-neutral-100">{title}</h3>
      {description && (
        <p className="font-body text-body-md text-slate-500 dark:text-neutral-400 max-w-md text-pretty">
          {description}
        </p>
      )}
      {onRetry && (
        <div className="pt-2">
          <Button variant="secondary" icon="refresh" onClick={onRetry}>
            Thử lại
          </Button>
        </div>
      )}
    </div>
  );
}
