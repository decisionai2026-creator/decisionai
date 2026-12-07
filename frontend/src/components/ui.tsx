// Building blocks. Each one matches a component in the Figma file (see figma/code-connect.md).
import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from 'react';
import { useEffect, useRef, useState } from 'react';
import { useI18n } from '../lib/i18n';

/** Figma: Button — Type (Primary | Secondary) × Size (Default | Small) */
export function Button({ variant = 'secondary', size = 'default', block, className = '', ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary'; size?: 'default' | 'small'; block?: boolean }) {
  const cls = ['btn', variant === 'primary' && 'btn-primary', size === 'small' && 'btn-small', block && 'btn-block', className].filter(Boolean).join(' ');
  return <button type="button" className={cls} {...rest} />;
}

export type Tone = 'good' | 'warning' | 'critical' | 'info' | 'neutral';
/** Figma: Pill — Tone (Good | Warning | Critical | Info | Neutral) */
export function Pill({ tone = 'neutral', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`pill tone-${tone}`}>{children}</span>;
}

/** Figma: KPI Card — Label, Value, Note */
export function KpiCard({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="card kpi">
      <span className="label">{label}</span>
      <span className="value num">{value}</span>
      {note !== undefined && <span className="note">{note}</span>}
    </div>
  );
}

export type ActionTone = 'critical' | 'serious' | 'info' | 'warning' | 'neutral';
/** Figma: Action Card — Tone, Title, Count, Note */
export function ActionCard({ tone, title, count, note, href }: { tone: ActionTone; title: string; count: ReactNode; note: ReactNode; href: string }) {
  return (
    <a className={`card action-card ac-${tone}`} href={href}>
      <div className="bar" />
      <div className="body">
        <span className="title">{title}</span>
        <span className="count num">{count}</span>
        <span className="note">{note}</span>
      </div>
    </a>
  );
}

/** Figma: Input — Label, Placeholder */
export function Input({ label, id, type = 'text', ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string; id: string }) {
  const { t } = useI18n();
  const [show, setShow] = useState(false);
  const isPw = type === 'password';
  return (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <div className="input-wrap">
        <input id={id} className="input" type={isPw && show ? 'text' : type} {...rest} />
        {isPw && (
          <button type="button" className="reveal" onClick={() => setShow((s) => !s)} aria-label={show ? t('Hide') : t('Show')}>
            {show ? t('Hide') : t('Show')}
          </button>
        )}
      </div>
    </div>
  );
}

/** Figma: Toggle — State (On | Off) */
export function Toggle({ checked, onChange, label }: { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} className="toggle" onClick={() => onChange(!checked)} />;
}

export function Card({ title, right, children, className = '' }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || right) && (
        <div className="card-head">
          {title && <h2>{title}</h2>}
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="page-header">
      <div>
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {actions && <div className="actions-row">{actions}</div>}
    </header>
  );
}

export function Tabs<T extends string>({ value, options, onChange, label }: {
  value: T; options: { value: T; label: ReactNode }[]; onChange: (v: T) => void; label: string;
}) {
  return (
    <div className="tabs" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" className="tab" aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Alert({ tone, children }: { tone: 'warning' | 'critical' | 'info'; children: ReactNode }) {
  return <div className={`alert alert-${tone}`} role="status">{children}</div>;
}

export function BarList({ rows, format }: { rows: { label: ReactNode; sub?: ReactNode; value: number }[]; format: (v: number) => string }) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <div className="bar-list">
      {rows.map((r, i) => (
        <div className="bar-row" key={i}>
          <div className="top">
            <span><span className="strong">{r.label}</span>{r.sub && <span className="muted"> · {r.sub}</span>}</span>
            <span className="strong num">{format(r.value)}</span>
          </div>
          <div className="bar-track"><div className="bar-fill" style={{ width: `${(r.value / max) * 100}%` }} /></div>
        </div>
      ))}
    </div>
  );
}

/** A message that slides in at the corner and closes by itself after a few seconds (or when tapped). */
export function Toast({ message, onClose, tone = 'info' }: { message: string | null; onClose: () => void; tone?: 'good' | 'info' | 'critical' }) {
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    if (!message) return;
    const id = setTimeout(() => close.current(), 5000);
    return () => clearTimeout(id);
  }, [message]);
  if (!message) return null;
  return (
    <div key={message} className={`toast toast-${tone}`} role="status" onClick={onClose}>
      <span className="toast-icon" aria-hidden="true">{tone === 'good' ? '✓' : tone === 'critical' ? '!' : 'i'}</span>
      <span>{message}</span>
      <span className="toast-timer" aria-hidden="true" />
    </div>
  );
}
