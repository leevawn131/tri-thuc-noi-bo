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
      <div className="w-11 h-6 bg-light-outline-variant rounded-full peer peer-checked:bg-light-primary peer-focus-visible:ring-2 peer-focus-visible:ring-light-primary peer-focus-visible:ring-offset-2 relative transition-colors duration-state-change after:content-[''] after:absolute after:top-0.5 after:left-0.5 after:bg-light-surface-container-lowest after:rounded-full after:h-5 after:w-5 after:transition-transform peer-checked:after:translate-x-5" />
      <span className="sr-only">{label}</span>
    </label>
  );
}

export default ToggleSwitch;
