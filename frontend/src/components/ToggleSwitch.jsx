import React from 'react';

export function ToggleSwitch({ id, name, checked, onChange, label, disabled = false }) {
  return (
    <label
      className={`inline-flex items-center shrink-0 ${
        disabled ? 'opacity-50 cursor-not-allowed' : 'cursor-pointer'
      }`}
    >
      <input
        id={id}
        name={name || id}
        type="checkbox"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
        className="sr-only peer"
      />
      <div className="w-11 h-6 bg-slate-300 dark:bg-neutral-700 rounded-full peer peer-checked:bg-blue-600 dark:peer-checked:bg-blue-500 peer-focus-visible:ring-2 peer-focus-visible:ring-blue-500 peer-focus-visible:ring-offset-2 dark:peer-focus-visible:ring-offset-[#121212] relative transition-colors duration-state-change after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:bg-white after:rounded-full after:h-5 after:w-5 after:shadow-sm after:transition-transform peer-checked:after:translate-x-5" />
      <span className="sr-only">{label}</span>
    </label>
  );
}

export default ToggleSwitch;
