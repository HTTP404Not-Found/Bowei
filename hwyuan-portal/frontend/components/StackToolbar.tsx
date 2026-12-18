'use client';

import { useState } from 'react';
import { Notice } from '@/components/ui';
import { deleteStack, deployStack, updateStack, ApiError, type ApiStack } from '@/lib/api';

/**
 * 堆疊層級操作（/apps「堆疊服務」區）：重新部署、新增服務、刪除堆疊。
 * 刪除單一服務由服務列的按鈕處理（見 deleteStackService）。
 */

type Svc = Record<string, unknown>;

export function stackServiceList(stack: ApiStack): Svc[] {
  return (Array.isArray(stack.definition?.services) ? stack.definition.services : []) as Svc[];
}

function errText(e: unknown, fallback: string): string {
  if (e instanceof ApiError && e.fields && e.fields.length > 0) {
    return e.fields.map((f) => `${f.loc.join('.')}: ${f.msg}`).join('；');
  }
  return e instanceof Error ? e.message : fallback;
}

/** 從堆疊拿掉一個服務（後端會一併移除叢集端應用）。最後一個服務請改刪整個堆疊。 */
export async function deleteStackService(stack: ApiStack, serviceName: string): Promise<void> {
  const next = stackServiceList(stack).filter((s) => s.name !== serviceName);
  await updateStack(stack.id, { services: next as never });
}

export default function StackToolbar({ stack, onChanged }: { stack: ApiStack; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState('');
  const [image, setImage] = useState('');
  const [ports, setPorts] = useState('');

  const volumes = (Array.isArray(stack.definition?.volumes) ? stack.definition.volumes : []) as Svc[];
  const persistent = volumes.filter((v) => v.persistent).map((v) => String(v.name));

  async function redeploy() {
    setBusy(true);
    setMsg(null);
    try {
      await deployStack(stack.id);
      setMsg({ ok: true, text: '已開始重新部署，狀態會在幾分鐘內更新。' });
      onChanged();
    } catch (e) {
      setMsg({ ok: false, text: errText(e, '重新部署失敗。') });
    } finally {
      setBusy(false);
    }
  }

  async function remove() {
    const warn = persistent.length
      ? `\n\n注意：這個堆疊有持久儲存空間（${persistent.join('、')}），刪除後資料無法復原。`
      : '';
    if (!window.confirm(`確定要刪除堆疊「${stack.name}」？所有服務都會停止並移除。${warn}`)) return;
    setBusy(true);
    setMsg(null);
    try {
      await deleteStack(stack.id, persistent.length > 0);
      onChanged();
    } catch (e) {
      setMsg({ ok: false, text: errText(e, '刪除失敗。') });
      setBusy(false);
    }
  }

  async function addService() {
    const n = name.trim().toLowerCase();
    if (!/^[a-z0-9]([a-z0-9-]*[a-z0-9])?$/.test(n)) return setMsg({ ok: false, text: '服務名稱只能用小寫英文、數字與連字號。' });
    if (!image.trim()) return setMsg({ ok: false, text: '請填寫映像。' });
    if (stackServiceList(stack).some((s) => s.name === n)) return setMsg({ ok: false, text: '已經有同名的服務。' });
    const portList = ports.split(/[,\s]+/).filter(Boolean).map(Number);
    if (portList.some((p) => !Number.isInteger(p) || p < 1 || p > 65535)) {
      return setMsg({ ok: false, text: '連接埠請填 1–65535 的整數，用逗號分隔。' });
    }
    setBusy(true);
    setMsg(null);
    try {
      const next = [...stackServiceList(stack), { name: n, image: image.trim(), container_ports: portList }];
      await updateStack(stack.id, { services: next as never });
      await deployStack(stack.id);
      setMsg({ ok: true, text: `已新增服務「${n}」並開始部署。` });
      setAdding(false);
      setName('');
      setImage('');
      setPorts('');
      onChanged();
    } catch (e) {
      setMsg({ ok: false, text: errText(e, '新增失敗。') });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="stack--tight">
      <div className="row row--tight">
        <button type="button" className="linkbtn" onClick={redeploy} disabled={busy}>
          重新部署
        </button>
        <button type="button" className="linkbtn" onClick={() => setAdding((v) => !v)} disabled={busy}>
          {adding ? '取消新增' : '新增服務'}
        </button>
        <button type="button" className="linkbtn linkbtn--danger" onClick={remove} disabled={busy}>
          刪除堆疊
        </button>
      </div>
      {adding && (
        <div className="panel stack">
          <div className="grid-3">
            <div className="field">
              <label htmlFor={`add-name-${stack.id}`}>服務名稱</label>
              <input id={`add-name-${stack.id}`} value={name} onChange={(e) => setName(e.target.value)} placeholder="例如 cache" spellCheck={false} />
            </div>
            <div className="field">
              <label htmlFor={`add-image-${stack.id}`}>映像</label>
              <input id={`add-image-${stack.id}`} className="mono" value={image} onChange={(e) => setImage(e.target.value)} placeholder="redis:7" spellCheck={false} />
            </div>
            <div className="field">
              <label htmlFor={`add-ports-${stack.id}`}>容器連接埠</label>
              <input id={`add-ports-${stack.id}`} className="mono" value={ports} onChange={(e) => setPorts(e.target.value)} placeholder="6379（選填）" />
            </div>
          </div>
          <div className="form-actions">
            <button type="button" className="btn" onClick={addService} disabled={busy}>
              {busy ? '處理中…' : '新增並部署'}
            </button>
          </div>
        </div>
      )}
      {msg && <Notice tone={msg.ok ? 'ok' : 'err'}>{msg.text}</Notice>}
    </div>
  );
}
