'use client';

import { useState } from 'react';
import { createTenant, getAuthToken, ApiError } from '@/lib/api';
import { decodeJwtPayload, getStoredToken, suggestTenantUsername } from '@/lib/auth';

/**
 * 首次登入建立租戶。後端以 JWT sub 綁定租戶；建立後重新整理頁面。
 */
export default function TenantSetup() {
  const [username, setUsername] = useState(() => {
    try {
      const raw = getStoredToken();
      return suggestTenantUsername(raw ? decodeJwtPayload(raw) : null);
    } catch {
      return '';
    }
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    const name = username.trim().toLowerCase();
    if (!/^[a-z0-9]{3,20}$/.test(name)) {
      setError('帳號名稱須為 3–20 個小寫英文字母或數字，不能有連字號或其他符號。');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createTenant({ username: name }, getAuthToken());
      window.location.reload();
    } catch (err) {
      setBusy(false);
      if (err instanceof ApiError && err.status === 400) {
        setError(`${err.detail}。請換一個名稱再試。`);
      } else {
        setError(err instanceof Error ? err.message : '建立失敗，請稍後再試。');
      }
    }
  }

  return (
    <section className="panel panel--line">
      <h2>先建立你的帳號空間</h2>
      <p className="muted caption">
        建立後就能部署應用、查看用量與帳單。這個名稱會出現在你的應用網址裡，建立後不能修改。
      </p>
      <form onSubmit={handleCreate} className="form-actions" noValidate>
        <div className="field grow">
          <label htmlFor="tenant-username">帳號名稱</label>
          <input
            id="tenant-username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            disabled={busy}
            autoComplete="off"
            aria-describedby="tenant-username-hint"
          />
          <span className="field__hint" id="tenant-username-hint">
            3–20 個小寫英文字母或數字，例如 <span className="mono">wai2026</span>
          </span>
        </div>
        <button type="submit" className="btn" disabled={busy}>
          {busy ? '建立中…' : '建立'}
        </button>
      </form>
      {error && (
        <div className="notice notice--err" role="alert">
          <div className="notice__body">{error}</div>
        </div>
      )}
    </section>
  );
}
