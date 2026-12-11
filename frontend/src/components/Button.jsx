import React from 'react';

const VARIANT_CLASSES = {
  primary:
    'bg-light-primary text-light-on-primary hover:bg-light-primary-container focus-visible:ring-light-primary',
  secondary:
    'bg-light-surface-container-lowest text-light-on-surface border border-light-outline-variant hover:bg-light-surface-container-low focus-visible:ring-light-primary',
  subtle:
    'bg-light-surface-container-low text-light-primary hover:bg-light-surface-container focus-visible:ring-light-primary',
  danger:
    'bg-light-error-container text-light-on-error-container hover:bg-light-error hover:text-light-on-error focus-visible:ring-light-error',
  ghost:
    'text-light-on-surface-variant hover:bg-light-surface-container-low hover:text-light-on-surface focus-visible:ring-light-primary',
};

const SIZE_CLASSES = {
  sm: 'px-gutter-md py-gutter-xs min-h-[34px] text-label-md',
  md: 'px-gutter-lg py-gutter-sm min-h-[40px] text-label-lg',
  icon: 'w-9 h-9 p-0',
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
      className={`inline-flex items-center justify-center gap-gutter-sm rounded font-label transition-colors duration-state-change ease-state-change focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-offset-2 disabled:opacity-50 disabled:pointer-events-none ${variantCls} ${sizeCls} ${className}`}
      {...props}
    >
      {icon && (
        <span className="material-symbols-outlined text-[18px]" aria-hidden="true">
          {icon}
        </span>
      )}
      {children}
    </button>
  );
}

export default Button;
