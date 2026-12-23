import type { Lang } from './i18n';

const nf = (d = 0) => new Intl.NumberFormat('en-US', { maximumFractionDigits: d, minimumFractionDigits: d });

export function num(v: number | null | undefined, digits = 0): string {
  return v === null || v === undefined || Number.isNaN(v) ? '–' : nf(digits).format(v);
}

/** EGP 6.0M · EGP 142,638 · in Arabic: 6.0 مليون ج.م */
export function egp(v: number | null | undefined, lang: Lang = 'en', compact = true): string {
  if (v === null || v === undefined) return '–';
  const big = Math.abs(v) >= 1e6;
  const s = compact && big ? `${nf(Math.abs(v) >= 1e7 ? 1 : 2).format(v / 1e6)}${lang === 'ar' ? ' مليون' : 'M'}` : nf(0).format(v);
  return lang === 'ar' ? `${s} ج.م` : `EGP ${s}`;
}

export function pct(v: number | null | undefined, signed = false, digits = 1): string {
  if (v === null || v === undefined) return '–';
  return `${signed && v > 0 ? '+' : v < 0 ? '−' : ''}${nf(digits).format(Math.abs(v))}%`;
}

const MONTHS_EN = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTHS_AR = ['يناير', 'فبراير', 'مارس', 'أبريل', 'مايو', 'يونيو', 'يوليو', 'أغسطس', 'سبتمبر', 'أكتوبر', 'نوفمبر', 'ديسمبر'];
const DAYS_EN = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const DAYS_AR = ['الأحد', 'الاثنين', 'الثلاثاء', 'الأربعاء', 'الخميس', 'الجمعة', 'السبت'];

/** ISO date string -> "7 Dec" / "Sun 7 Dec" / "7 Dec 2025" (no time-zone shift) */
export function day(iso: string, lang: Lang = 'en', opts: { weekday?: boolean; year?: boolean } = {}): string {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  const date = new Date(Date.UTC(y, m - 1, d));
  const mon = (lang === 'ar' ? MONTHS_AR : MONTHS_EN)[m - 1];
  const wd = opts.weekday ? `${(lang === 'ar' ? DAYS_AR : DAYS_EN)[date.getUTCDay()]} ` : '';
  return `${wd}${d} ${mon}${opts.year ? ` ${y}` : ''}`;
}

export function monthLabel(iso: string, lang: Lang = 'en'): string {
  const m = Number(iso.slice(5, 7));
  return (lang === 'ar' ? MONTHS_AR : MONTHS_EN)[m - 1];
}

/** Product names: SHOUTED names are made readable, others stay as the shop wrote them ("Black / XL"). */
export const productName = (s: string) => (s === s.toUpperCase() ? title(s) : s);

export const title = (s: string) => s.toLowerCase().replace(/(^|[\s/(-])\S/g, (c) => c.toUpperCase());
