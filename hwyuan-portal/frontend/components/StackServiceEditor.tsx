'use client';

import { useState } from 'react';
import { Notice } from '@/components/ui';
import { deployStack, updateStack, ApiError, type ApiStack } from '@/lib/api';

/**
 * 堆疊服務就地設定（/apps「堆疊服務」區，類似應用的設定）。
 * 儲存流程：PATCH /v1/stacks/{id}:update（整包覆寫 services）→ 可選 POST :deploy 套用。
 * 後端 :update 以請求內容整包取代 definition.services，所以必須把「該服務原本的所有欄位」
 * （container_ports、volumes、depends_on…）原樣帶回，只覆寫表單上改過的欄位，
 * 否則未顯示的欄位會被重設為預設值。
 */

type Svc = Record<string, unknown>;

function envToText(env: unknown): string {
  if (!env || typeof env !== 'object') return '';
  return Object.entries(env as Record<string, unknown>)
    .map(([k, v]) => `${k}=${String(v ?? '')}`)
    .join('\n');
}

function textToEnv(text: string): Record<string, string> {
  const out: Record<string, string> = {};
  for (const raw of text.split('\n')) {
    const line = raw.trim();
    if (!line || line.startsWith('#')) continue;
    const eq = line.indexOf('=');
    if (eq <= 0) continue;
    out[line.slice(0, eq).trim()] = line.slice(eq + 1);
  }
  return out;
}

export default function StackServiceEditor({
  stack,
  serviceName,
  onSaved,
}: {
  stack: ApiStack;
  serviceName: string;
  onSaved: () => void;
}) {
  const services = (Array.isArray(stack.definition?.services) ? stack.definition.services : []) as Svc[];
  const current = services.find((s) => s.name === serviceName) ?? {};

  const [image, setImage] = useState(String(current.image ?? ''));
  const [replicas, setReplicas] = useState(Number(current.replicas ?? 1));
  const [cpu, setCpu] = useState(Number(current.cpu_millicores ?? 100));
  const [mem, setMem] = useState(Number(current.memory_mb ?? 256));
  const [envText, setEnvText] = useState(envToText(current.env));
  const [ports, setPorts] = useState(
    Array.isArray(current.container_ports) ? (current.container_ports as number[]).join(', ') : '',
  );
  const [redeploy, setRedeploy] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);

  async function save() {
    setError(null);
    setOk(null);
    if (!image.trim()) return setError('映像不能是空的。');
    const portList = ports
      .split(/[,\s]+/)
      .filter(Boolean)
      .map(Number);
    if (portList.some((p) => !Number.isInteger(p) || p < 1 || p > 65535)) {
      return setError('連接埠請填 1–65535 的整數，用逗號分隔。');
    }
    setBusy(true);
    try {
      const next = services.map((s) =>
        s.name === serviceName
          ? {
              ...s,
              image: image.trim(),
              replicas,
              cpu_millicores: cpu,
              memory_mb: mem,
              env: textToEnv(envText),
              container_ports: portList,
            }
          : s,
      );
      await updateStack(stack.id, { services: next as never });
      if (redeploy) {
        await deployStack(stack.id);
        setOk('已儲存並開始重新部署。');
      } else {
        setOk('已儲存。尚未套用到叢集，需要時到 Compose 頁按「重新部署」。');
      }
      onSaved();
    } catch (e) {
      if (e instanceof ApiError && e.fields && e.fields.length > 0) {
        setError(e.fields.map((f) => `${f.loc.join('.')}: ${f.msg}`).join('；'));
      } else {
        setError(e instanceof Error ? e.message : '儲存失敗，請稍後再試。');
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack">
      <div className="field">
        <label htmlFor={`svc-image-${serviceName}`}>映像</label>
        <input id={`svc-image-${serviceName}`} className="mono" value={image} onChange={(e) => setImage(e.target.value)} disabled={busy} />
      </div>
      <div className="grid-3">
        <div className="field">
          <label htmlFor={`svc-rep-${serviceName}`}>副本數</label>
          <input id={`svc-rep-${serviceName}`} type="number" min={1} max={20} value={replicas} onChange={(e) => setReplicas(Number(e.target.value) || 1)} disabled={busy} />
        </div>
        <div className="field">
          <label htmlFor={`svc-cpu-${serviceName}`}>CPU（millicores）</label>
          <input id={`svc-cpu-${serviceName}`} type="number" min={50} max={32000} step={50} value={cpu} onChange={(e) => setCpu(Number(e.target.value) || 100)} disabled={busy} />
        </div>
        <div className="field">
          <label htmlFor={`svc-mem-${serviceName}`}>記憶體（MiB）</label>
          <input id={`svc-mem-${serviceName}`} type="number" min={64} step={64} value={mem} onChange={(e) => setMem(Number(e.target.value) || 256)} disabled={busy} />
        </div>
      </div>
      <div className="field">
        <label htmlFor={`svc-ports-${serviceName}`}>容器連接埠</label>
        <input id={`svc-ports-${serviceName}`} className="mono" value={ports} onChange={(e) => setPorts(e.target.value)} disabled={busy} placeholder="例如 80, 8080" />
        <span className="field__hint">用逗號分隔；留空表示不對外服務。</span>
      </div>
      <div className="field">
        <label htmlFor={`svc-env-${serviceName}`}>環境變數</label>
        <textarea id={`svc-env-${serviceName}`} className="mono" rows={4} value={envText} onChange={(e) => setEnvText(e.target.value)} disabled={busy} placeholder={'KEY=value\nANOTHER=value'} />
      </div>
      <label className="check">
        <input type="checkbox" checked={redeploy} onChange={(e) => setRedeploy(e.target.checked)} disabled={busy} />
        儲存後立即重新部署整個堆疊
      </label>
      <div className="form-actions">
        <button type="button" className="btn" onClick={save} disabled={busy}>
          {busy ? '儲存中…' : '儲存設定'}
        </button>
      </div>
      {ok && <Notice tone="ok">{ok}</Notice>}
      {error && <Notice tone="err">{error}</Notice>}
    </div>
  );
}
