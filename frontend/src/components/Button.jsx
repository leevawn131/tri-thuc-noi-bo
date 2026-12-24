import React from 'react';

const VARIANT_CLASSES = {
  primary:
    'bg-gradient-to-b from-blue-600 to-blue-700 text-white shadow-sm shadow-blue-600/20 hover:from-blue-500 hover:to-blue-600 dark:from-blue-500 dark:to-blue-600 dark:hover:from-blue-400 dark:hover:to-blue-500 border border-blue-700/80 dark:border-blue-400/30',
  secondary:
    'bg-white dark:bg-neutral-900 text-slate-700 dark:text-neutral-200 border border-slate-200 dark:border-neutral-700/80 shadow-xs hover:bg-slate-50 dark:hover:bg-neutral-800/80 hover:border-slate-300 dark:hover:border-neutral-600',
  subtle:
    'bg-blue-50 dark:bg-blue-500/15 text-blue-700 dark:text-blue-300 border border-blue-200/70 dark:border-blue-500/25 hover:bg-blue-100/80 dark:hover:bg-blue-500/25',
  danger:
    'bg-rose-50 dark:bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-200 dark:border-rose-500/30 hover:bg-rose-600 hover:text-white hover:border-rose-600 dark:hover:bg-rose-600 dark:hover:text-white',
  ghost:
    'text-slate-600 dark:text-neutral-300 hover:bg-slate-100 dark:hover:bg-neutral-800 hover:text-slate-900 dark:hover:text-white',
};

const SIZE_CLASSES = {
  sm: 'px-3 py-1.5 min-h-[34px] text-label-md rounded-lg',
  md: 'px-4 py-2 min-h-[40px] text-label-lg rounded-xl',
  lg: 'px-5 py-2.5 min-h-[46px] text-label-lg rounded-xl',
  icon: 'w-9 h-9 p-0 rounded-xl',
};

export function Button({
  children,
  variant = 'primary',
  size = 'md',
  icon,
  type = 'button',
  className = '',
  disabled = false,
  ...props
}) {
  const variantCls = VARIANT_CLASSES[variant] || VARIANT_CLASSES.primary;
  const sizeCls = SIZE_CLASSES[size] || SIZE_CLASSES.md;

  return (
    <button
      type={type}
      disabled={disabled}
      className={`inline-flex items-center justify-center gap-2 font-label whitespace-nowrap transition-all duration-state-change ease-state-change active:scale-[0.98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-500/70 focus-visible:ring-offset-2 focus-visible:ring-offset-white dark:focus-visible:ring-offset-[#121212] disabled:opacity-50 disabled:pointer-events-none ${variantCls} ${sizeCls} ${className}`}
      {...props}
    >
      {icon && (
        <span className="material-symbols-outlined text-[18px] shrink-0" aria-hidden="true">
          {icon}
        </span>
      )}
      {children}
    </button>
  );
}

export default Button;
