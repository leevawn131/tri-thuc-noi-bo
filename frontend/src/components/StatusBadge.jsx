import React from 'react';

const TONE_MAP = {
  ready: {
    cls: 'bg-emerald-50 text-emerald-700 ring-emerald-600/20 dark:bg-emerald-500/15 dark:text-emerald-300 dark:ring-emerald-400/25',
    icon: 'check_circle',
    pulseDot: false,
  },
  processing: {
    cls: 'bg-amber-50 text-amber-800 ring-amber-600/20 dark:bg-amber-500/15 dark:text-amber-300 dark:ring-amber-400/25',
    icon: 'hourglass_top',
    pulseDot: true,
  },
  failed: {
    cls: 'bg-rose-50 text-rose-700 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300 dark:ring-rose-400/25',
    icon: 'error',
    pulseDot: false,
  },
  neutral: {
    cls: 'bg-slate-100 text-slate-600 ring-slate-300/70 dark:bg-neutral-800/90 dark:text-neutral-300 dark:ring-neutral-700',
    icon: null,
    pulseDot: false,
  },
  primary: {
    cls: 'bg-blue-50 text-blue-700 ring-blue-600/20 dark:bg-blue-500/15 dark:text-blue-300 dark:ring-blue-400/25',
    icon: null,
    pulseDot: false,
  },
};

export function StatusBadge({ tone = 'neutral', icon, children, className = '' }) {
  const preset = TONE_MAP[tone] || TONE_MAP.neutral;
  const resolvedIcon = icon === undefined ? preset.icon : icon;

  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full font-label text-label-sm ring-1 ring-inset whitespace-nowrap shrink-0 ${preset.cls} ${className}`}
    >
      {preset.pulseDot ? (
        <span className="relative flex h-2 w-2 shrink-0" aria-hidden="true">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-500 opacity-75" />
          <span className="relative inline-flex rounded-full h-2 w-2 bg-amber-500" />
        </span>
      ) : (
        resolvedIcon && (
          <span className="material-symbols-outlined text-[14px] shrink-0" aria-hidden="true">
            {resolvedIcon}
          </span>
        )
      )}
      <span>{children}</span>
    </span>
  );
}

export default StatusBadge;
