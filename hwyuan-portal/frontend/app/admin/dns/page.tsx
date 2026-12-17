'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox } from '@/components/AdminStates';
import { Notice, PageHead, Section } from '@/components/ui';
import {
  ApiError,
  deleteDnsRecord,
  fetchDnsRecords,
  fetchDnsZones,
  upsertDnsRecord,
  type ApiDnsRecord,
  type ApiDnsRecordIn,
} from '@/lib/api';

/**
 * DNS：zone 清單 GET /v1/dns/zones；記錄 GET／POST（upsert）／DELETE /v1/dns/records。
 * apps.hwyuan.uk 使用單一萬用記錄，子網域分配不需要逐筆建記錄。所有變更寫入稽核紀錄。
 */

const RECORD_TYPES = ['A', 'AAAA', 'CNAME', 'TXT', 'MX', 'NS', 'SRV', 'CAA'];

export default function AdminDnsPage() {
  const [zones, setZones] = useState<string[]>([]);
  const [wildcardZones, setWildcardZones] = useState<string[]>([]);
  const [zone, setZone] = useState<string>('');
  const [zonesState, setZonesState] = useState<'loading' | 'error' | 'ok'>('loading');
  const [zonesError, setZonesError] = useState<string | null>(null);

  const [records, setRecords] = useState<ApiDnsRecord[]>([]);
  const [recordsState, setRecordsState] = useState<'idle' | 'loading' | 'error'>('idle');
  const [recordsError, setRecordsError] = useState<string | null>(null);

  // 新增／upsert 表單
  const [form, setForm] = useState<ApiDnsRecordIn>({ zone: '', name: '', type: 'A', values: [], ttl: 300 });
  const [valuesText, setValuesText] = useState('');
  const [ttlText, setTtlText] = useState('300');
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [formOk, setFormOk] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const loadZones = useCallback(async () => {
    setZonesState('loading');
    setZonesError(null);
    try {
      const z = await fetchDnsZones();
      setZones(z.zones);
      setWildcardZones(z.wildcard_zones);
      setZonesState('ok');
      setZone((prev) => prev || z.zones[0] || '');
    } catch (e) {
      setZonesError(e instanceof ApiError ? e.message : '發生錯誤。');
      setZonesState('error');
    }
  }, []);

  const loadRecords = useCallback(async (z: string) => {
    if (!z) return;
    setRecordsState('loading');
    setRecordsError(null);
    try {
      const list = await fetchDnsRecords(z);
      setRecords(list);
      setRecordsState('idle');
    } catch (e) {
      setRecordsError(e instanceof ApiError ? e.message : '發生錯誤。');
      setRecordsState('error');
    }
  }, []);

  useEffect(() => {
    loadZones();
  }, [loadZones]);

  useEffect(() => {
    if (zone) loadRecords(zone);
    setForm((f) => ({ ...f, zone }));
  }, [zone, loadRecords]);

  async function handleUpsert() {
    const values = valuesText.split(/[,\s]+/).map((v) => v.trim()).filter(Boolean);
    const ttl = Number(ttlText);
    if (!zone || !form.name.trim() || values.length === 0 || !Number.isInteger(ttl) || ttl <= 0) {
      setFormError('請填寫名稱、至少一個值，TTL 需為正整數。');
      return;
    }
    setSaving(true);
    setFormError(null);
    setFormOk(null);
    try {
      await upsertDnsRecord({
        zone,
        name: form.name.trim(),
        type: form.type,
        values,
        ttl,
      });
      setFormOk(`已儲存 ${form.type} ${form.name.trim()}。`);
      setForm((f) => ({ ...f, name: '' }));
      setValuesText('');
      await loadRecords(zone);
    } catch (e) {
      setFormError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(r: ApiDnsRecord) {
    if (!window.confirm(`確定刪除 ${r.type} ${r.name}？`)) return;
    const key = `${r.name}|${r.type}`;
    setBusyKey(key);
    setFormError(null);
    setFormOk(null);
    try {
      await deleteDnsRecord(zone, r.name, r.type);
      setFormOk(`已刪除 ${r.type} ${r.name}。`);
      await loadRecords(zone);
    } catch (e) {
      setFormError(e instanceof ApiError ? e.message : '發生錯誤。');
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <AdminShell>
      <PageHead
        title="DNS"
        lead="平台託管 zone 裡的記錄。應用網址使用萬用記錄，不需要在這裡逐筆新增。"
        actions={
          <>
            {zones.length > 0 && (
              <select value={zone} onChange={(e) => setZone(e.target.value)} aria-label="Zone">
                {zones.map((z) => (
                  <option key={z} value={z}>
                    {z}
                    {wildcardZones.includes(z) ? '（萬用）' : ''}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              className="btn btn--quiet"
              onClick={() => {
                loadZones();
                if (zone) loadRecords(zone);
              }}
              disabled={zonesState === 'loading'}
            >
              重新整理
            </button>
          </>
        }
      />

      {zonesState === 'loading' && <LoadingBox />}
      {zonesState === 'error' && <ErrorBox message={zonesError ?? '無法載入 zone。'} onRetry={loadZones} testId="dns-zones-error" />}
      {zonesState === 'ok' && zones.length === 0 && <EmptyBox text="沒有託管的 zone" testId="dns-zones-empty" />}

      {zonesState === 'ok' && zone && (
        <>
          <Section flush title={<span className="mono">{zone}</span>} hint={wildcardZones.includes(zone) ? '這個 zone 使用 *.萬用記錄提供應用網址。' : undefined}>
            {recordsState === 'loading' && <LoadingBox />}
            {recordsState === 'error' && <ErrorBox message={recordsError ?? '無法載入記錄。'} onRetry={() => loadRecords(zone)} testId="dns-records-error" />}
            {recordsState === 'idle' && records.length === 0 && <EmptyBox text="這個 zone 還沒有記錄" testId="dns-records-empty" />}
            {recordsState === 'idle' && records.length > 0 && (
              <div className="table-scroll">
                <table className="table">
                  <thead>
                    <tr>
                      <th>名稱</th>
                      <th>類型</th>
                      <th>值</th>
                      <th className="num">TTL</th>
                      <th className="actions">
                        <span className="sr-only">操作</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {records.map((r) => {
                      const key = `${r.name}|${r.type}`;
                      return (
                        <tr key={key}>
                          <td className="mono strong">{r.name}</td>
                          <td>
                            <span className="tag tag--ink">{r.type}</span>
                          </td>
                          <td className="mono">
                            {r.values.map((v) => (
                              <span key={v} className="table__sub">
                                {v}
                              </span>
                            ))}
                          </td>
                          <td className="num">{r.ttl}</td>
                          <td className="actions">
                            <button
                              type="button"
                              className="linkbtn"
                              onClick={() => {
                                setForm((f) => ({ ...f, name: r.name, type: r.type }));
                                setValuesText(r.values.join(' '));
                                setTtlText(String(r.ttl));
                              }}
                            >
                              編輯
                            </button>
                            <button type="button" className="linkbtn linkbtn--danger" onClick={() => handleDelete(r)} disabled={busyKey === key}>
                              {busyKey === key ? '刪除中…' : '刪除'}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </Section>

          <Section title="新增或修改記錄" hint="名稱與類型相同時會覆蓋原本的記錄。">
            <form
              className="panel"
              onSubmit={(e) => {
                e.preventDefault();
                void handleUpsert();
              }}
            >
              <div className="grid-3">
                <div className="field">
                  <label htmlFor="dns-name">名稱</label>
                  <input
                    id="dns-name"
                    className="mono"
                    value={form.name}
                    onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                    placeholder="svc-1 或 svc-1.tcp.hwyuan.uk"
                  />
                </div>
                <div className="field">
                  <label htmlFor="dns-type">類型</label>
                  <select id="dns-type" value={form.type} onChange={(e) => setForm((f) => ({ ...f, type: e.target.value }))}>
                    {RECORD_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="dns-ttl">TTL（秒）</label>
                  <input id="dns-ttl" type="number" value={ttlText} onChange={(e) => setTtlText(e.target.value)} min={1} />
                </div>
              </div>
              <div className="field mt">
                <label htmlFor="dns-values">值</label>
                <input id="dns-values" className="mono" value={valuesText} onChange={(e) => setValuesText(e.target.value)} placeholder="多個值用空格或逗號分隔" />
              </div>
              <div className="form-actions">
                <button type="submit" className="btn" disabled={saving || !form.name.trim()}>
                  {saving ? '儲存中…' : '儲存'}
                </button>
              </div>
              <div className="mt">
                {formError && <Notice tone="err">{formError}</Notice>}
                {formOk && <Notice tone="ok">{formOk}</Notice>}
              </div>
            </form>
          </Section>
        </>
      )}
    </AdminShell>
  );
}
