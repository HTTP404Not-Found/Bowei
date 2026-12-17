'use client';

import { useState } from 'react';
import { createTenant, getAuthToken, ApiError } from '@/lib/api';
import { decodeJwtPayload, getStoredToken, suggestTenantUsername } from '@/lib/auth';

/**
 * 首次登入建租戶引导（WORKPKG-RN）。
 *
 * 後端在所有 /v1/* 資源端點以「JWT sub → tenants.cognito_sub」歸屬租戶；
 * DB 裡沒有該 sub 的租戶時回 404「租戶尚未建立」。本元件提供一鍵建立：
 * 以 JWT claims 推導合法 username（[a-z0-9]{3,20}、無 '-'），呼叫
 * POST /v1/tenants（後端以 token 的 sub 綁定，无需额外參數），成功後
 * 自動 reload 頁面——之後 /apps 會显示空清單（200 []）而非 404。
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
      setError("用戶名稱須為 3–20 個小寫字母或數字（不可含 '-' 或其他符號）");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await createTenant({ username: name }, getAuthToken());
      // 建完自動 reload：重新走 fetchApps()，此時後端已有租戶 → 200 []
      window.location.reload();
    } catch (err) {
      setBusy(false);
      if (err instanceof ApiError) {
        setError(
          err.status === 400
            ? `建立失敗：${err.detail}（可換一個用戶名稱再試）`
            : `建立失敗（HTTP ${err.status}）：${err.detail}`,
        );
      } else {
        setError('建立失敗：网络错误，请重试');
      }
    }
  }

  return (
    <div className="empty">
      <h3>建立你的租戶</h3>
      <p>
        你的帳號尚未建立租戶（後端回 404「租戶尚未建立」）。租戶建立後即可部署應用、
        查看用量與帳單。
      </p>
      <form onSubmit={handleCreate} style={{ maxWidth: '28rem', margin: '0 auto', textAlign: 'left' }}>
        <label htmlFor="tenant-username" style={{ display: 'block', marginBottom: 6 }}>
          用戶名稱（3–20 個小寫字母或數字，不可含 &apos;-&apos;）
        </label>
        <input
          id="tenant-username"
          className="input"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          disabled={busy}
          style={{ width: '100%' }}
          autoComplete="off"
        />
        <button type="submit" className="btn" style={{ width: '100%', marginTop: 12 }} disabled={busy}>
          {busy ? '建立中…' : '一鍵建立租戶'}
        </button>
        {error && (
          <p className="notice notice--err" style={{ marginTop: 12 }}>
            {error}
          </p>
        )}
      </form>
    </div>
  );
}