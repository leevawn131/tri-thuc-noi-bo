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
      className="fixed inset-0 z-50 bg-light-inverse-surface/50 flex items-center justify-center p-gutter-lg"
      role="dialog"
      aria-modal="true"
      aria-labelledby="modal-title"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        className={`animate-surface-enter bg-light-surface-container-lowest border border-light-outline-variant rounded-lg ${maxWidth} w-full p-gutter-lg flex flex-col gap-gutter-md max-h-[90vh] overflow-y-auto`}
      >
        <header className="flex items-start justify-between gap-gutter-md pb-gutter-sm border-b border-light-outline-variant">
          <div className="flex flex-col gap-gutter-xs">
            <h2 id="modal-title" className="font-title text-title-lg text-light-on-surface">
              {title}
            </h2>
            {subtitle && (
              <span className="font-mono text-mono-sm text-light-outline">{subtitle}</span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng hộp thoại"
            className="inline-flex items-center justify-center w-9 h-9 rounded text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface transition-colors duration-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-light-primary shrink-0"
          >
            <span className="material-symbols-outlined text-[20px]" aria-hidden="true">
              close
            </span>
          </button>
        </header>

        <div>{children}</div>

        {footer && (
          <footer className="flex items-center justify-end gap-gutter-sm pt-gutter-sm">
            {footer}
          </footer>
        )}
      </div>
    </div>
  );
}

export default Modal;
