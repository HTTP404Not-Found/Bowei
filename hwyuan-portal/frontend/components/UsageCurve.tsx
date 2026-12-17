'use client';

/**
 * 輕量 SVG 折線圖（WORKPKG-BK4，2026-12-17）。
 *
 * 前端先前無任何 chart 套件或曲線元件（package.json 僅 next/react/js-yaml），
 * 本元件以純 SVG polyline 實作，零依賴，供 /apps/[id] metrics 分頁與
 * /usage 儀表板共用。
 *
 * 誠實原則：資料點為空時顯示空狀態文字，不畫示意線；y 軸自動取資料最大值，
 * 全部為 0 時以 1 為軸上限（避免除零），并在圖下標注實際數值。
 */

export interface UsageCurvePoint {
  /** x 軸標籤（例如計費週期起始日）。 */
  label: string;
  /** y 軸數值。 */
  value: number;
}

export default function UsageCurve({
  points,
  height = 160,
  color = 'var(--link, #2563eb)',
  emptyText = '窗口內無用量記錄',
  valueFormat = (v: number) => String(v),
}: {
  points: UsageCurvePoint[];
  height?: number;
  color?: string;
  emptyText?: string;
  valueFormat?: (v: number) => string;
}) {
  if (points.length === 0) {
    return <p style={{ color: 'var(--muted)', fontSize: 13 }}>{emptyText}</p>;
  }

  const width = 640;
  const padL = 8;
  const padR = 8;
  const padT = 10;
  const padB = 22;
  const innerW = width - padL - padR;
  const innerH = height - padT - padB;
  const maxV = Math.max(...points.map((p) => p.value), 0) || 1;

  const x = (i: number) =>
    points.length === 1 ? padL + innerW / 2 : padL + (i / (points.length - 1)) * innerW;
  const y = (v: number) => padT + innerH - (v / maxV) * innerH;

  const path = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(' ');
  // 標籤太多時只畫首、中、尾三個，避免重疊。
  const labelIdx =
    points.length <= 3 ? points.map((_, i) => i) : [0, Math.floor((points.length - 1) / 2), points.length - 1];

  return (
    <div>
      <svg
        viewBox={`0 0 ${width} ${height}`}
        width="100%"
        height={height}
        role="img"
        aria-label={`用量曲線，${points.length} 個資料點，最大值 ${valueFormat(maxV)}`}
        style={{ display: 'block', background: 'var(--paper)', border: '1px solid var(--rule)', borderRadius: 'var(--radius)' }}
      >
        {/* 基線與上限虛線 */}
        <line x1={padL} y1={padT + innerH} x2={width - padR} y2={padT + innerH} stroke="var(--rule)" strokeWidth={1} />
        <line x1={padL} y1={padT} x2={width - padR} y2={padT} stroke="var(--rule)" strokeWidth={1} strokeDasharray="3 4" />
        <polyline d={path} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {points.map((p, i) => (
          <circle key={i} cx={x(i)} cy={y(p.value)} r={2.5} fill={color}>
            <title>{`${p.label}：${valueFormat(p.value)}`}</title>
          </circle>
        ))}
        {labelIdx.map((i) => (
          <text
            key={i}
            x={x(i)}
            y={height - 6}
            fontSize={10}
            fill="var(--muted)"
            textAnchor={i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle'}
          >
            {points[i].label}
          </text>
        ))}
        <text x={padL} y={padT - 2} fontSize={10} fill="var(--muted)">
          最大 {valueFormat(maxV)}
        </text>
      </svg>
    </div>
  );
}