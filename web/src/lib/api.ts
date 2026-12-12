// Thin HTTP client: the front has no business rule, it calls /api/v1 and shows what comes back (D-31).
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init: { method?: string; body?: unknown } = {}): Promise<T> {
  const res = await fetch(`/api/v1${path}`, {
    method: init.method ?? 'GET',
    credentials: 'same-origin',
    headers: init.body !== undefined ? { 'content-type': 'application/json' } : undefined,
    body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
  });
  if (res.status === 401 && !path.startsWith('/session/')) {
    window.dispatchEvent(new Event('classy:unauthenticated'));
  }
  const text = await res.text();
  let data: { code?: string; message?: string } | null = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null; // a proxy error page: keep the HTTP status as the message
  }
  if (!res.ok) throw new ApiError(res.status, data?.code ?? 'error', data?.message ?? res.statusText);
  return data as T;
}

export const get = <T>(path: string) => api<T>(path);
export const post = <T>(path: string, body: unknown = {}) => api<T>(path, { method: 'POST', body });
export const put = <T>(path: string, body: unknown) => api<T>(path, { method: 'PUT', body });

export const message = (e: unknown) => (e instanceof Error ? e.message : 'Unexpected error.');
