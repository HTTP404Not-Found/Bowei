'use client';

import { useCallback, useEffect, useState } from 'react';
import AdminShell from '@/components/AdminShell';
import { EmptyBox, ErrorBox, LoadingBox } from '@/components/AdminStates';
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
 * 管理 DNS `/admin/dns`（WORKPKG-BK2，2026-12-17，任務 1.39／0.14）。
 *
 * 接線（backend/app/routers/dns.py）：
 * - GET    /v1/dns/zones              委派 zona＋萬用 zona（後端未要求 auth）
 * - GET    /v1/dns/records?zone=      列出記錄（require_operator）
 * - POST   /v1/dns/records            upsert（201；audit dns.record.upsert）
 * - DELETE /v1/dns/records?zone=&name=&type=  刪除（audit dns.record.delete）
 *
 * 注意：`apps.hwyuan.uk` 是單一萬用記錄（*.apps），子網域分配不需要在此
 * zona 建 per-label 記錄（architecture.md）——本頁照實列出 zona 內記錄，
 * 不區分萬用與否，僅標註哪些 zona 是萬用服務。
 *
 * 無 mock fallback：loading／error／empty／data 四態；Route53Error → 400 如實顯示。
 * 程序本身不打 AWS（in-memory 注入式 client），變更以 audit_logs 为准。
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
      setZonesError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      setRecordsError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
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
      setFormError('請填寫 zona、名稱、至少一個值與正整數 TTL。');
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
      setFormOk(`已 upsert ${form.type} ${form.name.trim()}（zone ${zone}）。`);
      setForm((f) => ({ ...f, name: '' }));
      setValuesText('');
      await loadRecords(zone);
    } catch (e) {
      setFormError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(r: ApiDnsRecord) {
    if (!window.confirm(`确定删除 ${r.type} ${r.name}（zone ${zone}）？`)) return;
    const key = `${r.name}|${r.type}`;
    setBusyKey(key);
    setFormError(null);
    setFormOk(null);
    try {
      await deleteDnsRecord(zone, r.name, r.type);
      setFormOk(`已删除 ${r.type} ${r.name}。`);
      await loadRecords(zone);
    } catch (e) {
      setFormError(e instanceof ApiError ? `（${e.status}）${e.message}` : '未知錯誤');
    } finally {
      setBusyKey(null);
    }
  }

  return (
    <AdminShell>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', flexWrap: 'wrap', gap: 8 }}>
        <h1>管理 DNS</h1>
        <span style={{ fontSize: 13 }}>
          zona：
          <select value={zone} onChange={(e) => setZone(e.target.value)} style={{ padding: 4, margin: '0 8px' }} aria-label="選擇 zona">
            {zones.map((z) => (
              <option key={z} value={z}>
                {z}
                {wildcardZones.includes(z) ? '（萬用記錄 *.）' : ''}
              </option>
            ))}
          </select>
          <button type="button" onClick={() => { loadZones(); if (zone) loadRecords(zone); }} disabled={zonesState === 'loading'}>
            重新載入
          </button>
        </span>
      </div>
      <p style={{ color: 'var(--muted)', fontSize: 13 }}>
        來源：GET /v1/dns/zones、GET／POST／DELETE /v1/dns/records（require_operator）。
        程序採 in-memory Route 53 client（不直打 AWS）；所有變更寫入稽核日誌
        （dns.record.upsert／dns.record.delete）。
      </p>

      {zonesState === 'loading' && <LoadingBox />}
      {zonesState === 'error' && <ErrorBox message={zonesError ?? '載入 zona 失败'} onRetry={loadZones} testId="dns-zones-error" />}

      {zonesState === 'ok' && zones.length === 0 && (
        <EmptyBox text="尚無委派 zona" note="後端 services/route53.py DELEGATED_ZONES 為空。" testId="dns-zones-empty" />
      )}

      {zonesState === 'ok' && zone && (
        <>
          {recordsState === 'loading' && <LoadingBox text="載入記錄…" />}
          {recordsState === 'error' && (
            <ErrorBox message={recordsError ?? '載入記錄失敗'} onRetry={() => loadRecords(zone)} testId="dns-records-error" />
          )}
          {recordsState === 'idle' && records.length === 0 && (
            <EmptyBox text={`zona ${zone} 目前無記錄`} note="可用下方表單新增（upsert）。" testId="dns-records-empty" />
          )}
          {recordsState === 'idle' && records.length > 0 && (
            <div className="table-scroll" style={{ margin: '12px 0' }}>
              <table className="table">
                <thead>
                  <tr>
                    <th>名稱</th>
                    <th>類型</th>
                    <th>值</th>
                    <th>TTL</th>
                    <th>操作</th>
                  </tr>
                </thead>
                <tbody>
                  {records.map((r) => {
                    const key = `${r.name}|${r.type}`;
                    return (
                      <tr key={key}>
                        <td><code>{r.name}</code></td>
                        <td>{r.type}</td>
                        <td style={{ fontSize: 12 }}>{r.values.join(', ')}</td>
                        <td>{r.ttl}</td>
                        <td>
                          <button
                            type="button"
                            onClick={() => handleDelete(r)}
                            disabled={busyKey === key}
                            title="删除这笔记录"
                          >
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

          <div style={{ border: '1px solid var(--rule)', borderRadius: 'var(--radius)', padding: 12, margin: '12px 0' }}>
            <strong style={{ fontSize: 13 }}>新增／upsert 記錄（zone {zone}）</strong>
            <div style={{ display: 'flex', gap: 8, marginTop: 8, flexWrap: 'wrap', alignItems: 'center' }}>
              <input
                type="text"
                value={form.name}
                onChange={(e) => setForm((f) => ({ ...f, name: e.target.value }))}
                placeholder="名稱（裸 label 或 FQDN，如 svc-1 或 svc-1.tcp.hwyuan.uk）"
                aria-label="記錄名稱"
                style={{ padding: 6, minWidth: 320 }}
              />
              <select
                value={form.type}
                onChange={(e) => setForm((f) => ({ ...f, type: e.target.value }))}
                aria-label="記錄類型"
                style={{ padding: 4 }}
              >
                {RECORD_TYPES.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
              <input
                type="text"
                value={valuesText}
                onChange={(e) => setValuesText(e.target.value)}
                placeholder="值（逗號或空格分隔，可 multiple）"
                aria-label="記錄值"
                style={{ padding: 6, minWidth: 260 }}
              />
              <label style={{ fontSize: 13 }}>
                TTL：
                <input
                  type="number"
                  value={ttlText}
                  onChange={(e) => setTtlText(e.target.value)}
                  min={1}
                  aria-label="TTL"
                  style={{ padding: 4, width: 80, marginLeft: 4 }}
                />
              </label>
              <button type="button" onClick={handleUpsert} disabled={saving || !form.name.trim()}>
                {saving ? '送出中…' : 'Upsert'}
              </button>
            </div>
            {formError && <p style={{ color: 'var(--ink)', fontSize: 13, margin: '8px 0 0' }}>失败：{formError}</p>}
            {formOk && <p style={{ fontSize: 13, margin: '8px 0 0' }}>成功：{formOk}</p>}
          </div>
        </>
      )}
    </AdminShell>
  );
}