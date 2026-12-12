// Theme: auto → light → dark. Kept in a cookie that carries nothing sensitive; the server reads it to set
// data-theme on <html> before any script runs (no flash), like Kura.
export type Theme = 'auto' | 'light' | 'dark';
const NEXT: Record<Theme, Theme> = { auto: 'light', light: 'dark', dark: 'auto' };
export const GLYPH: Record<Theme, [string, string]> = {
  auto: ['◐', 'automatic'],
  light: ['☀', 'light'],
  dark: ['☾', 'dark'],
};

export function currentTheme(): Theme {
  const t = document.documentElement.getAttribute('data-theme');
  return t === 'light' || t === 'dark' ? t : 'auto';
}

export function nextTheme(): Theme {
  const next = NEXT[currentTheme()];
  const root = document.documentElement;
  if (next === 'auto') root.removeAttribute('data-theme');
  else root.setAttribute('data-theme', next);
  const secure = location.protocol === 'https:' ? '; Secure' : '';
  // biome-ignore lint/suspicious/noDocumentCookie: a plain preference cookie, read by the server
  document.cookie = `classy_theme=${next}; Path=/; Max-Age=31536000; SameSite=Strict${secure}`;
  return next;
}
