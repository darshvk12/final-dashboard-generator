export class ApiError extends Error {
  constructor(message, status) { super(message); this.status = status; }
}

export async function api(path, { method = 'GET', body } = {}) {
  const form = body instanceof FormData;
  let res;
  try {
    res = await fetch(`/api${path}`, {
      method,
      credentials: 'same-origin',
      headers: { 'X-Requested-With': 'dashgen', ...(body && !form ? { 'Content-Type': 'application/json' } : {}) },
      body: form ? body : body ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError("Can't reach the server. Check your connection and try again.", 0);
  }
  const data = res.headers.get('content-type')?.includes('json') ? await res.json() : null;
  if (!res.ok) {
    if (res.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('signed-out'));
    if (res.status === 413 && !data) throw new ApiError('This file is too large to upload here. Try a smaller file.', 413);
    throw new ApiError(typeof data?.detail === 'string' ? data.detail : 'Something went wrong on the server. Try again.', res.status);
  }
  return data;
}

const interrupted = "The upload was interrupted. Check your connection and try again.";

/** Sends a file for a new dataset: straight to file storage when the server offers an address there, otherwise through the server. */
export async function upload(file) {
  const to = await api('/uploads', { method: 'POST', body: { filename: file.name, size: file.size } });
  if (!to.url) {
    const body = new FormData();
    body.append('file', file);
    return api('/datasets', { method: 'POST', body });
  }
  let res;
  try {
    res = await fetch(to.url, { method: 'PUT', headers: { 'Content-Type': 'application/octet-stream' }, body: file, credentials: 'omit' });
  } catch {
    throw new ApiError(interrupted, 0);
  }
  if (!res.ok) throw new ApiError(res.status === 413 ? 'This file is too large to upload here. Try a smaller file.' : interrupted, res.status);
  return api(`/uploads/${to.id}/finish`, { method: 'POST', body: { filename: file.name } });
}

export async function download(path, fallback) {
  const res = await fetch(`/api${path}`, { credentials: 'same-origin' });
  if (!res.ok) throw new ApiError((await res.json().catch(() => null))?.detail || 'The download failed. Try again.', res.status);
  const url = URL.createObjectURL(await res.blob());
  const a = Object.assign(document.createElement('a'), { href: url, download: /filename="(.+?)"/.exec(res.headers.get('content-disposition') || '')?.[1] || fallback });
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 10000);
}
