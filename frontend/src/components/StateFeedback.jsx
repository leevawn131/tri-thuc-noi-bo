import React from 'react';
import Button from './Button.jsx';

export function StatusBanner({ tone = 'success', message, onClose }) {
  if (!message) return null;

  const styles = {
    success: {
      box: 'bg-light-secondary-container text-light-on-secondary-container',
      icon: 'check_circle',
    },
    info: {
      box: 'bg-light-surface-container text-light-on-surface border border-light-outline-variant',
      icon: 'info',
    },
    warning: {
      box: 'bg-light-tertiary-container text-light-on-tertiary-container',
      icon: 'schedule',
    },
    error: {
      box: 'bg-light-error-container text-light-on-error-container',
      icon: 'error',
    },
  };

  const current = styles[tone] || styles.info;

  return (
    <div
      role="status"
      className={`animate-surface-enter rounded-md px-gutter-md py-gutter-sm flex items-center justify-between gap-gutter-sm ${current.box}`}
    >
      <div className="flex items-center gap-gutter-sm">
        <span className="material-symbols-outlined text-[18px] shrink-0" aria-hidden="true">
          {current.icon}
        </span>
        <span className="font-label text-label-md">{message}</span>
      </div>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          aria-label="Đóng thông báo"
          className="inline-flex items-center justify-center w-7 h-7 rounded hover:bg-black/5 transition-colors"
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
    <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-xl flex flex-col items-center justify-center gap-gutter-sm text-center">
      <div className="w-10 h-10 rounded-full bg-light-surface-container text-light-primary flex items-center justify-center">
        <span className="material-symbols-outlined text-[20px] animate-spin" aria-hidden="true">
          progress_activity
        </span>
      </div>
      <p className="font-body text-body-md text-light-on-surface-variant">{message}</p>
    </div>
  );
}

export function EmptyState({ icon = 'folder_open', title, description, actionLabel, onAction }) {
  return (
    <div className="bg-light-surface-container-lowest border border-light-outline-variant rounded-md p-gutter-xl flex flex-col items-center justify-center gap-gutter-sm text-center">
      <div className="w-12 h-12 rounded-md bg-light-surface-container-low border border-light-outline-variant text-light-outline flex items-center justify-center">
        <span className="material-symbols-outlined text-[24px]" aria-hidden="true">
          {icon}
        </span>
      </div>
      <h3 className="font-title text-title-md text-light-on-surface">{title}</h3>
      {description && (
        <p className="font-body text-body-md text-light-on-surface-variant max-w-md">
          {description}
        </p>
      )}
      {actionLabel && onAction && (
        <div className="pt-gutter-xs">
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
    <div className="bg-light-surface-container-lowest border border-light-error-container rounded-md p-gutter-xl flex flex-col items-center justify-center gap-gutter-sm text-center">
      <div className="w-12 h-12 rounded-md bg-light-error-container text-light-on-error-container flex items-center justify-center">
        <span className="material-symbols-outlined text-[24px]" aria-hidden="true">
          error_outline
        </span>
      </div>
      <h3 className="font-title text-title-md text-light-on-surface">{title}</h3>
      {description && (
        <p className="font-body text-body-md text-light-on-surface-variant max-w-md">
          {description}
        </p>
      )}
      {onRetry && (
        <div className="pt-gutter-xs">
          <Button variant="secondary" icon="refresh" onClick={onRetry}>
            Thử lại
          </Button>
        </div>
      )}
    </div>
  );
}
