// Theme: auto → light → dark, kept in localStorage (no data sent anywhere). public/theme.js applies it before the
// first paint; this module changes it and follows the system while in automatic mode.
export type Theme = 'auto' | 'light' | 'dark';
const KEY = 'classy-theme';
const NEXT: Record<Theme, Theme> = { auto: 'light', light: 'dark', dark: 'auto' };
export const LABEL: Record<Theme, string> = { auto: 'automatic', light: 'light', dark: 'dark' };
const system = window.matchMedia('(prefers-color-scheme: dark)');

export function currentTheme(): Theme {
  const t = localStorage.getItem(KEY);
  return t === 'light' || t === 'dark' ? t : 'auto';
}

function apply(t: Theme) {
  document.documentElement.classList.toggle('dark', t === 'dark' || (t === 'auto' && system.matches));
}

export function nextTheme(): Theme {
  const next = NEXT[currentTheme()];
  if (next === 'auto') localStorage.removeItem(KEY);
  else localStorage.setItem(KEY, next);
  apply(next);
  return next;
}

system.addEventListener('change', () => apply(currentTheme()));
