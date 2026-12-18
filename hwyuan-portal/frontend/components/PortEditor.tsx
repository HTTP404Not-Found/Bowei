'use client';

// WORKPKG-PA3（階段 A 第 7 項）：共用連接埠編輯器。
// /apps/[id]「連接埠」區塊與 DeployWizard 都用本元件，避免規則二次實作。
// 驗證規則沿用 lib/port-policy.ts（HTTP 主埠候選、SSH_PORTS、selectPrimaryPort 語義）。

import { useEffect, useRef, useState } from 'react';
import {
  PORT_EXPOSES,
  PORT_EXPOSE_LABELS,
  PORT_PROTOCOLS,
  SSH_PORTS,
  exposedPortNumbers,
  portEndpoint,
  selectPrimaryPort,
  validatePortSpecs,
  type PortExpose,
  type PortIssue,
  type PortProtocol,
  type PortSpec,
} from '@/lib/port-policy';
import { Notice } from '@/components/ui';

export interface PortEditorProps {
  /** 目前的 port 清單（編輯狀態由呼叫端持有，本元件為受控 component）。 */
  ports: PortSpec[];
  /** HTTP 主埠（run_options.primary_port；null＝未指定）。 */
  primaryPort: number | null;
  onChange: (ports: PortSpec[], primaryPort: number | null) => void;
  /** 方案對外 TCP／UDP／TLS 埠上限（ApiPlan.max_external_ports）；null＝不限制（未知）。 */
  maxExternalPorts?: number | null;
  disabled?: boolean;
  /** 映像 ExposedPorts 建議埠號（DeployWizard 用；顯示為「一鍵帶入」快捷）。 */
  suggestions?: number[];
  /** WORKPKG-PA4：子網域（FQDN，如 myapp-user1.apps.hwyuan.uk）——每列顯示
   *  生成的对外網址＋複製按鈕用；null／未定 → 只显示「命名後生成網址」提示。 */
  subdomain?: string | null;
}

/** 由映像 ExposedPorts 建議初始 PortSpec（主埠＝selectPrimaryPort 結果→http，其餘僅叢集內）。 */
export function initialSpecsFromExposed(exposedPorts: unknown): { ports: PortSpec[]; primaryPort: number | null } {
  const nums = exposedPortNumbers(exposedPorts);
  const primaryPort = selectPrimaryPort(nums);
  const ports = nums.map((n) => ({
    name: null,
    container_port: n,
    protocol: 'TCP' as PortProtocol,
    expose: (n === primaryPort ? 'http' : 'only-cluster') as PortExpose,
  }));
  return { ports, primaryPort };
}

export default function PortEditor({
  ports,
  primaryPort,
  onChange,
  maxExternalPorts = null,
  disabled = false,
  suggestions,
  subdomain = null,
}: PortEditorProps) {
  const issues: PortIssue[] = validatePortSpecs(ports, primaryPort, { maxExternalPorts });
  const issueByPath = new Map<string, string>();
  for (const it of issues) {
    if (!issueByPath.has(it.path)) issueByPath.set(it.path, it.message);
  }

  // WORKPKG-PA4：複製按钮（clipboard API；非安全上下文回落 textarea＋execCommand）。
  const [copiedIndex, setCopiedIndex] = useState<number | null>(null);
  const copyTimer = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (copyTimer.current) window.clearTimeout(copyTimer.current);
    },
    [],
  );
  const copyText = async (text: string, index: number) => {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const ta = document.createElement('textarea');
        ta.value = text;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        document.execCommand('copy');
        document.body.removeChild(ta);
      }
      setCopiedIndex(index);
      if (copyTimer.current) window.clearTimeout(copyTimer.current);
      copyTimer.current = window.setTimeout(() => setCopiedIndex(null), 1600);
    } catch {
      setCopiedIndex(null); // 複製失敗：不顯示假成功
    }
  };

  const update = (index: number, patch: Partial<PortSpec>) => {
    const next = ports.map((s, i) => (i === index ? { ...s, ...patch } : s));
    onChange(next, primaryPort);
  };

  const remove = (index: number) => {
    const next = ports.filter((_, i) => i !== index);
    // 若刪除的是主埠，主埠清空（由驗證提示重新選擇）。
    const removed = ports[index];
    const nextPrimary =
      removed && primaryPort != null && removed.container_port === primaryPort ? null : primaryPort;
    onChange(next, nextPrimary);
  };

  const add = () => {
    // 新埠預設：建議埠中未被使用的最小者；否則 8080。
    const used = new Set(ports.map((s) => s.container_port));
    const candidate = (suggestions ?? []).find((n) => !used.has(n)) ?? 8080;
    onChange(
      [...ports, { name: null, container_port: candidate, protocol: 'TCP', expose: 'only-cluster' }],
      primaryPort,
    );
  };

  const setPrimary = (spec: PortSpec) => {
    // 主埠單選：點選該列 radio → primary_port＝該埠，且該列 expose 設為 http、其他 http 列降為僅叢集內。
    const next = ports.map((s) => ({
      ...s,
      expose: (s.container_port === spec.container_port && s.protocol === spec.protocol
        ? 'http'
        : s.expose === 'http'
          ? 'only-cluster'
          : s.expose) as PortExpose,
    }));
    onChange(next, spec.container_port);
  };

  const externalCount = ports.filter(
    (s) => s.expose === 'tcp' || s.expose === 'udp' || s.expose === 'tls',
  ).length;

  return (
    <div className="port-editor" data-testid="port-editor">
      {ports.length === 0 ? (
        <p className="section__hint port-editor__empty">
          尚未定義任何連接埠。至少需一個 HTTP 子網域埠，應用才有對外網址。
        </p>
      ) : (
        <table className="table port-editor__table">
          <thead>
            <tr>
              <th>主埠</th>
              <th>容器埠</th>
              <th>協定</th>
              <th>對外型態</th>
              <th>对外網址</th>
              <th aria-label="操作" />
            </tr>
          </thead>
          <tbody>
            {ports.map((s, i) => {
              const portIssue = issueByPath.get(`ports[${i}].container_port`);
              const exposeIssue = issueByPath.get(`ports[${i}].expose`);
              const isPrimary = primaryPort != null && s.container_port === primaryPort;
              const ssh = SSH_PORTS.includes(s.container_port);
              // WORKPKG-PA4：本列生成的对外網址（http/tls＝完整網址；tcp/udp＝host:port 佔位）。
              const endpoint = portEndpoint(s, primaryPort, subdomain);
              return (
                <tr key={`${s.container_port}/${s.protocol}-${i}`}>
                  <td>
                    <input
                      type="radio"
                      name="primary-port"
                      checked={isPrimary}
                      disabled={disabled || ssh}
                      onChange={() => setPrimary(s)}
                      aria-label={`設為 HTTP 主埠 ${s.container_port}`}
                    />
                  </td>
                  <td>
                    <input
                      type="number"
                      min={1}
                      max={65535}
                      value={Number.isFinite(s.container_port) ? s.container_port : ''}
                      disabled={disabled}
                      onChange={(e) => {
                        const n = Number.parseInt(e.target.value, 10);
                        update(i, { container_port: Number.isFinite(n) ? n : 0 });
                      }}
                      aria-label={`容器埠 ${i}`}
                      
                    />
                    {portIssue && <p className="port-editor__row-issue">{portIssue}</p>}
                    {ssh && !portIssue && (
                      <p className="port-editor__row-hint">SSH 埠，不能設為 HTTP 主埠。</p>
                    )}
                  </td>
                  <td>
                    <select
                      value={s.protocol}
                      disabled={disabled}
                      onChange={(e) => update(i, { protocol: e.target.value as PortProtocol })}
                      aria-label={`協定 ${i}`}
                    >
                      {PORT_PROTOCOLS.map((p) => (
                        <option key={p} value={p}>{p}</option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <select
                      value={s.expose}
                      disabled={disabled}
                      onChange={(e) => {
                        const next = e.target.value as PortExpose;
                        if (next === 'http') {
                          // 設為 http 同時把它設為主埠，並解除其他 http 列。
                          const updated = ports.map((x, j) => ({
                            ...x,
                            expose: (j === i ? 'http' : x.expose === 'http' ? 'only-cluster' : x.expose) as PortExpose,
                          }));
                          onChange(updated, s.container_port);
                        } else {
                          update(i, { expose: next });
                          if (isPrimary) onChange(ports, null);
                        }
                      }}
                      aria-label={`對外型態 ${i}`}
                    >
                      {PORT_EXPOSES.map((x) => (
                        <option key={x} value={x}>
                          {PORT_EXPOSE_LABELS[x]}
                          {(x === 'tcp' || x === 'udp') ? '（階段 B）' : ''}
                        </option>
                      ))}
                    </select>
                    {exposeIssue && <p className="port-editor__row-issue">{exposeIssue}</p>}
                    {(s.expose === 'tcp' || s.expose === 'udp') && !exposeIssue && (
                      <p className="port-editor__row-hint">對外 {s.expose.toUpperCase()} 屬階段 B，尚未開放。</p>
                    )}
                    {s.expose === 'tls' && !exposeIssue && (
                      <p className="port-editor__row-hint">
                        TLS SNI：Traefik 依網域名稱轉到本埠（443 直通），憑證由應用自己提供。
                      </p>
                    )}
                  </td>
                  <td>
                    {endpoint != null ? (
                      <span className="port-editor__endpoint">
                        <code className="mono port-editor__url">{endpoint}</code>
                        <button
                          type="button"
                          className="btn btn--small btn--quiet"
                          onClick={() => copyText(endpoint, i)}
                          aria-label={`複製 ${s.container_port} 埠对外網址`}
                        >
                          {copiedIndex === i ? '✓ 已複製' : '複製'}
                        </button>
                      </span>
                    ) : s.expose === 'http' || s.expose === 'tls' ? (
                      <span className="port-editor__row-hint">命名應用後生成網址</span>
                    ) : (
                      <span className="port-editor__meta">—</span>
                    )}
                  </td>
                  <td>
                    <button
                      type="button"
                      className="btn btn--small btn--quiet"
                      disabled={disabled}
                      onClick={() => remove(i)}
                    >
                      刪除
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}

      <div className="port-editor__toolbar">
        <button type="button" className="btn btn--small btn--ghost" disabled={disabled} onClick={add}>
          ＋ 新增連接埠
        </button>
        {suggestions && suggestions.length > 0 && !disabled && (
          <span className="port-editor__meta">
            映像宣告的埠：{suggestions.join('、')}
          </span>
        )}
        {maxExternalPorts != null && (
          <span className="port-editor__meta">
            對外 TCP／UDP／TLS：{externalCount}／{maxExternalPorts}
          </span>
        )}
      </div>

      {issues.length > 0 && (
        <div className="port-editor__issues">
          <Notice tone="err" testId="port-editor-issues">
            <ul>
              {issues.map((it, i) => (
                <li key={i}>{it.message}</li>
              ))}
            </ul>
          </Notice>
        </div>
      )}
    </div>
  );
}

export { validatePortSpecs };