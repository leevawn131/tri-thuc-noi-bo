import React, { useEffect } from 'react';

export function Modal({
  open,
  onClose,
  title,
  subtitle,
  children,
  footer,
  maxWidth = 'max-w-lg',
}) {
  useEffect(() => {
    if (!open) return undefined;
    function handleKeyDown(e) {
      if (e.key === 'Escape') onClose();
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-slate-950/55 backdrop-blur-sm flex items-end sm:items-center justify-center p-0 sm:p-6 animate-fade-in"
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className={`animate-surface-enter bg-white dark:bg-[#121212] border border-slate-200 dark:border-neutral-800 rounded-t-2xl sm:rounded-2xl shadow-modal ${maxWidth} w-full flex flex-col max-h-[90dvh] overflow-hidden`}
      >
        <div className="sm:hidden flex justify-center pt-2.5 pb-1 shrink-0" aria-hidden="true">
          <span className="w-10 h-1 rounded-full bg-slate-300 dark:bg-neutral-700" />
        </div>

        <header className="px-5 sm:px-6 pt-3 sm:pt-5 pb-4 border-b border-slate-200/80 dark:border-neutral-800 flex items-start justify-between gap-4 shrink-0">
          <div className="flex flex-col gap-1 min-w-0">
            <h2
              id="modal-title"
              className="font-title text-title-lg text-slate-900 dark:text-neutral-100 truncate"
            >
              {title}
            </h2>
            {subtitle && (
              <span className="font-mono text-mono-sm text-slate-500 dark:text-neutral-400">
                {subtitle}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hộp thoại"
            className="inline-flex items-center justify-center w-8 h-8 rounded-xl text-slate-500 dark:text-neutral-400 hover:bg-slate-100 dark:hover:bg-neutral-800 hover:text-slate-900 dark:hover:text-white transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 shrink-0"
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
              close
            </span>
          </button>
        </header>

        <div className="px-5 sm:px-6 py-4 overflow-y-auto flex-1">{children}</div>

        {footer && (
          <footer className="px-5 sm:px-6 py-4 border-t border-slate-200/80 dark:border-neutral-800 bg-slate-50/70 dark:bg-neutral-900/40 flex flex-wrap items-center justify-end gap-2.5 shrink-0 pb-safe">
            {footer}
          </footer>
        )}
      </div>
    </div>
  );
}

export default Modal;
