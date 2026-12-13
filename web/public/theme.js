// Theme before the first paint (no flash): "light", "dark" or automatic (the system's), kept in localStorage.
(() => {
  const t = localStorage.getItem('classy-theme');
  const dark = t === 'dark' || (t !== 'light' && matchMedia('(prefers-color-scheme: dark)').matches);
  document.documentElement.classList.toggle('dark', dark);
})();
