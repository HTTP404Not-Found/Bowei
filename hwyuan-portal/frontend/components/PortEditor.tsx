'use client';

import type { PortEntry, PortSpec } from '@/lib/api';

/** 階段 A：連接埠編輯器（新增／修改／刪除；規則與後端 port_validation.py 一致）。 */

export const EXPOSE_LABEL: Record<PortSpec['expose'], string> = {
  none: '僅叢集內',
  http: 'HTTP（子網域）',
  tcp: '對外 TCP',
  udp: '對外 UDP',
};

/** 舊格式數字 → PortSpec（舊資料：不對外；顯示為叢集內）。 */
export function toSpec(p: PortEntry): PortSpec {
  return typeof p === 'number' ? { container_port: p, protocol: 'TCP', expose: 'none' } : p;
}

/** 前端即時驗證；回傳錯誤訊息或 null（後端仍會再驗一次）。 */
export function validatePorts(ports: PortSpec[], maxExternal?: number): string | null {
  const seen = new Set<string>();
  let http = 0;
  let external = 0;
  for (const p of ports) {
    if (!Number.isInteger(p.container_port) || p.container_port < 1 || p.container_port > 65535) {
      return `連接埠 ${p.container_port} 須介於 1–65535`;
    }
    const key = `${p.container_port}/${p.protocol}`;
    if (seen.has(key)) return `${key} 重複`;
    seen.add(key);
    if (p.expose === 'http') {
      http += 1;
      if (p.protocol !== 'TCP') return 'HTTP 對外只能使用 TCP';
      if (p.container_port === 22) return '不得把 SSH 埠（22）作為 HTTP 對外埠';
    }
    if (p.expose === 'tcp' && p.protocol !== 'TCP') return 'expose=TCP 須搭配協定 TCP';
    if (p.expose === 'udp' && p.protocol !== 'UDP') return 'expose=UDP 須搭配協定 UDP';
    if (p.expose === 'tcp' || p.expose === 'udp') external += 1;
  }
  if (http > 1) return '每個應用最多只能有 1 個 HTTP 對外埠';
  if (maxExternal !== undefined && external > maxExternal) {
    return `對外 TCP/UDP 埠 ${external} 個，超過方案上限 ${maxExternal}`;
  }
  return null;
}

export default function PortEditor({
  value,
  onChange,
  disabled,
}: {
  value: PortSpec[];
  onChange: (next: PortSpec[]) => void;
  disabled?: boolean;
}) {
  const set = (i: number, patch: Partial<PortSpec>) =>
    onChange(value.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  return (
    <div data-testid="port-editor">
      <table style={{ borderCollapse: 'collapse', width: '100%' }}>
        <thead>
          <tr style={{ textAlign: 'left' }}>
            <th>容器埠</th><th>協定</th><th>對外方式</th><th>名稱（選填）</th><th />
          </tr>
        </thead>
        <tbody>
          {value.map((p, i) => (
            <tr key={i}>
              <td>
                <input
                  aria-label={`容器埠 ${i + 1}`}
                  type="number" min={1} max={65535} disabled={disabled}
                  value={Number.isFinite(p.container_port) ? p.container_port : ''}
                  onChange={(e) => set(i, { container_port: Number(e.target.value) })}
                  style={{ width: 90 }}
                />
              </td>
              <td>
                <select
                  aria-label={`協定 ${i + 1}`} disabled={disabled} value={p.protocol}
                  onChange={(e) => {
                    const protocol = e.target.value as PortSpec['protocol'];
                    // 協定改變時，對外型態自動對齊，避免 TCP/UDP 不一致
                    const expose =
                      protocol === 'UDP' && (p.expose === 'tcp' || p.expose === 'http') ? 'udp'
                      : protocol === 'TCP' && p.expose === 'udp' ? 'tcp' : p.expose;
                    set(i, { protocol, expose });
                  }}
                >
                  <option value="TCP">TCP</option>
                  <option value="UDP">UDP</option>
                </select>
              </td>
              <td>
                <select
                  aria-label={`對外方式 ${i + 1}`} disabled={disabled} value={p.expose}
                  onChange={(e) => {
                    const expose = e.target.value as PortSpec['expose'];
                    set(i, { expose, protocol: expose === 'udp' ? 'UDP' : expose === 'none' ? p.protocol : 'TCP' });
                  }}
                >
                  {(Object.keys(EXPOSE_LABEL) as PortSpec['expose'][]).map((k) => (
                    <option key={k} value={k}>{EXPOSE_LABEL[k]}</option>
                  ))}
                </select>
              </td>
              <td>
                <input
                  aria-label={`名稱 ${i + 1}`} disabled={disabled} value={p.name ?? ''}
                  pattern="[a-z]([-a-z0-9]{0,13}[a-z0-9])?" placeholder="例如 web"
                  onChange={(e) => set(i, { name: e.target.value || null })}
                  style={{ width: 120 }}
                />
              </td>
              <td>
                <button type="button" disabled={disabled} onClick={() => onChange(value.filter((_, j) => j !== i))}>
                  刪除
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button
        type="button" disabled={disabled}
        onClick={() => onChange([...value, { container_port: 8080, protocol: 'TCP', expose: 'none' }])}
        style={{ marginTop: 8 }}
      >
        ＋ 新增連接埠
      </button>
    </div>
  );
}
