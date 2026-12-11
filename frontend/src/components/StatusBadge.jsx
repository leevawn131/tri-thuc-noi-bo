import React from 'react';

const TONE_MAP = {
  ready: {
    cls: 'bg-light-secondary-container text-light-on-secondary-container',
    icon: 'check_circle',
  },
  processing: {
    cls: 'bg-light-tertiary-container text-light-on-tertiary-container',
    icon: 'hourglass_top',
  },
  failed: {
    cls: 'bg-light-error-container text-light-on-error-container',
    icon: 'error',
  },
  neutral: {
    cls: 'bg-light-surface-container-low text-light-on-surface-variant border border-light-outline-variant',
    icon: null,
  },
  primary: {
    cls: 'bg-light-surface-variant text-light-primary',
    icon: null,
  },
};

export function StatusBadge({ tone = 'neutral', icon, children, className = '' }) {
  const preset = TONE_MAP[tone] || TONE_MAP.neutral;
  const resolvedIcon = icon === undefined ? preset.icon : icon;

  return (
    <span
      className={`inline-flex items-center gap-gutter-xs px-gutter-sm py-gutter-xs rounded-full font-label text-label-sm whitespace-nowrap shrink-0 ${preset.cls} ${className}`}
    >
      {resolvedIcon && (
        <span className="material-symbols-outlined text-[14px]" aria-hidden="true">
          {resolvedIcon}
        </span>
      )}
      <span>{children}</span>
    </span>
  );
}

export default StatusBadge;
