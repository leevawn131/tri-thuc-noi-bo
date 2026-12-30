import React, { useEffect, useRef, useState } from 'react';

function isoToVn(iso) {
  if (!iso) return '';
  const m = String(iso).trim().match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) return '';
  return `${m[3]}/${m[2]}/${m[1]}`;
}

export function parseVnDateToIso(text) {
  const trimmed = String(text || '').trim();
  if (!trimmed) return { valid: true, iso: '' };
  const m = trimmed.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{4})$/);
  if (!m) {
    return { valid: false, iso: null, error: 'Dùng định dạng dd/mm/yyyy (VD: 31/12/2026).' };
  }
  const day = Number(m[1]);
  const month = Number(m[2]);
  const year = Number(m[3]);
  if (year < 1900 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) {
    return { valid: false, iso: null, error: 'Ngày không hợp lệ.' };
  }
  const dt = new Date(Date.UTC(year, month - 1, day));
  if (
    dt.getUTCFullYear() !== year ||
    dt.getUTCMonth() !== month - 1 ||
    dt.getUTCDate() !== day
  ) {
    return { valid: false, iso: null, error: `Ngày ${trimmed} không tồn tại trong lịch.` };
  }
  return {
    valid: true,
    iso: `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`,
  };
}

export function VnDateInput({
  id,
  name,
  value,
  onChange,
  onValidityChange,
  disabled = false,
  placeholder = 'dd/mm/yyyy',
  className = '',
  ariaLabel,
}) {
  const [text, setText] = useState(() => isoToVn(value));
  const [error, setError] = useState('');
  const nativePickerRef = useRef(null);

  useEffect(() => {
    setText(isoToVn(value));
    setError('');
  }, [value]);

  function handleTextChange(e) {
    const raw = e.target.value;
    setText(raw);
    if (!raw.trim()) {
      setError('');
      onValidityChange?.(true, '');
      onChange('');
      return;
    }
    const parsed = parseVnDateToIso(raw);
    if (parsed.valid) {
      setError('');
      onValidityChange?.(true, '');
      onChange(parsed.iso);
    } else {
      // Only show error immediately once user finishes typing >= 8 chars or leaves field
      if (raw.trim().length >= 8) {
        setError(parsed.error);
      } else {
        setError('');
      }
      onValidityChange?.(false, parsed.error);
    }
  }

  function handleBlur() {
    if (!text.trim()) {
      setError('');
      onValidityChange?.(true, '');
      return;
    }
    const parsed = parseVnDateToIso(text);
    if (!parsed.valid) {
      setError(parsed.error);
      onValidityChange?.(false, parsed.error);
    } else {
      setText(isoToVn(parsed.iso));
      setError('');
      onValidityChange?.(true, '');
      onChange(parsed.iso);
    }
  }

  function handleNativePick(e) {
    const iso = e.target.value || '';
    setText(isoToVn(iso));
    setError('');
    onValidityChange?.(true, '');
    onChange(iso);
  }

  function openCalendar() {
    const el = nativePickerRef.current;
    if (!el || disabled) return;
    if (typeof el.showPicker === 'function') {
      try {
        el.showPicker();
        return;
      } catch {
        // fallback focus
      }
    }
    el.focus();
    el.click();
  }

  return (
    <div className="flex flex-col gap-1 min-w-0">
      <div className="relative flex items-center">
        <input
          id={id}
          name={name}
          type="text"
          inputMode="numeric"
          value={text}
          disabled={disabled}
          placeholder={placeholder}
          aria-label={ariaLabel}
          aria-invalid={Boolean(error)}
          onChange={handleTextChange}
          onBlur={handleBlur}
          className={`w-full rounded-xl bg-slate-50/70 dark:bg-neutral-900/70 border ${
            error
              ? 'border-rose-400 dark:border-rose-500/70 focus:border-rose-500 focus:ring-rose-500/20'
              : 'border-slate-200 dark:border-neutral-700 focus:border-blue-500 focus:ring-blue-500/20'
          } pl-3 pr-9 py-1.5 font-mono text-mono-sm text-slate-900 dark:text-neutral-100 focus:ring-2 focus:outline-none disabled:opacity-60 ${className}`}
        />
        <input
          ref={nativePickerRef}
          type="date"
          tabIndex={-1}
          aria-hidden="true"
          value={value || ''}
          onChange={handleNativePick}
          className="sr-only"
        />
        <button
          type="button"
          disabled={disabled}
          onClick={openCalendar}
          title="Chọn ngày trên lịch"
          aria-label="Chọn ngày trên lịch"
          className="absolute right-1.5 w-7 h-7 rounded-lg inline-flex items-center justify-center text-slate-400 hover:text-blue-600 dark:hover:text-blue-400 hover:bg-slate-200/60 dark:hover:bg-neutral-800 transition-colors disabled:opacity-50"
        >
          <span className="material-symbols-outlined text-[16px]" aria-hidden="true">
            calendar_today
          </span>
        </button>
      </div>
      {error && (
        <span className="font-body text-[11px] text-rose-600 dark:text-rose-400">{error}</span>
      )}
    </div>
  );
}

export default VnDateInput;
