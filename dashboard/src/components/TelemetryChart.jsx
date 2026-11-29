import React, { useMemo, useState } from "react";

const W = 460;
const H = 155;
const PAD = { top: 10, right: 12, bottom: 22, left: 42 };

export default function TelemetryChart({
  title,
  series,
  metrics,
  baseline,
  selectedTimestamp,
  onSelectTimestamp,
}) {
  const [hoverIdx, setHoverIdx] = useState(null);

  const { maxVal, paths, anomalyIndices, selectedIdx } = useMemo(() => {
    if (!series?.length) {
      return { maxVal: 1, paths: [], anomalyIndices: [], selectedIdx: -1 };
    }
    let mx = 0.0001;
    for (const row of series) {
      for (const m of metrics) {
        const v = Number(row[m.key]);
        if (Number.isFinite(v) && v > mx) mx = v;
      }
    }
    for (const m of metrics) {
      const b = Number(baseline?.[m.key]);
      if (Number.isFinite(b) && b > mx) mx = b;
    }
    mx = mx * 1.12;

    const plotW = W - PAD.left - PAD.right;
    const plotH = H - PAD.top - PAD.bottom;
    const n = series.length;
    const xOf = (i) => PAD.left + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);
    const yOf = (v) => PAD.top + plotH - (Math.max(0, v) / mx) * plotH;

    const builtPaths = metrics.map((m) => {
      const pts = [];
      series.forEach((row, i) => {
        const val = row[m.key];
        if (val !== null && val !== undefined && Number.isFinite(Number(val))) {
          pts.push(`${pts.length === 0 ? "M" : "L"}${xOf(i).toFixed(1)},${yOf(Number(val)).toFixed(1)}`);
        }
      });
      const bVal = Number(baseline?.[m.key]);
      return {
        ...m,
        d: pts.join(" "),
        baselineY: Number.isFinite(bVal) ? yOf(bVal) : null,
      };
    });

    const anom = [];
    let sel = -1;
    series.forEach((row, i) => {
      if (row.ml_prediction && row.ml_prediction !== "normal") {
        anom.push({ i, x: xOf(i), kind: row.ml_prediction });
      }
      if (selectedTimestamp && row.timestamp === selectedTimestamp) {
        sel = i;
      }
    });

    return { maxVal: mx, paths: builtPaths, anomalyIndices: anom, selectedIdx: sel };
  }, [series, metrics, baseline, selectedTimestamp]);

  if (!series?.length) {
    return (
      <div className="chart-box">
        <div className="chart-title">{title}</div>
        <div style={{ fontSize: "0.78rem", color: "#8fa1bf", padding: "32px 0", textAlign: "center" }}>
          Aucune mesure disponible
        </div>
      </div>
    );
  }

  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const n = series.length;
  const xOf = (i) => PAD.left + (n === 1 ? plotW / 2 : (i / (n - 1)) * plotW);

  const handleMouseMove = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const relX = ((e.clientX - rect.left) / rect.width) * W;
    const ratio = Math.min(1, Math.max(0, (relX - PAD.left) / plotW));
    setHoverIdx(Math.round(ratio * (n - 1)));
  };

  const activeIdx = hoverIdx !== null ? hoverIdx : selectedIdx;
  const activeRow = activeIdx >= 0 && activeIdx < n ? series[activeIdx] : null;

  return (
    <div className="chart-box">
      <div className="chart-head">
        <span className="chart-title">{title}</span>
        <div className="chart-legend">
          {metrics.map((m) => (
            <span key={m.key}>
              <span className="dot" style={{ background: m.color }} />
              {m.label}
            </span>
          ))}
        </div>
      </div>

      <svg
        viewBox={`0 0 ${W} ${H}`}
        style={{ width: "100%", height: "auto", cursor: "crosshair", display: "block" }}
        onMouseMove={handleMouseMove}
        onMouseLeave={() => setHoverIdx(null)}
        onClick={() => {
          if (hoverIdx !== null && series[hoverIdx] && onSelectTimestamp) {
            onSelectTimestamp(series[hoverIdx].timestamp);
          }
        }}
      >
        {[0, 0.5, 1].map((t) => {
          const y = PAD.top + plotH * (1 - t);
          const lbl = (maxVal * t).toFixed(maxVal >= 20 ? 0 : 1);
          return (
            <g key={t}>
              <line x1={PAD.left} y1={y} x2={W - PAD.right} y2={y} stroke="#1f2c44" strokeWidth="1" />
              <text x={PAD.left - 5} y={y + 3} textAnchor="end" fontSize="9" fill="#8fa1bf">
                {lbl}
              </text>
            </g>
          );
        })}

        {anomalyIndices.map((a) => (
          <line
            key={a.i}
            x1={a.x}
            y1={PAD.top}
            x2={a.x}
            y2={H - PAD.bottom}
            stroke={a.kind === "eclipse" ? "rgba(167,139,250,0.22)" : "rgba(248,113,113,0.2)"}
            strokeWidth="3"
          />
        ))}

        {paths.map((p) => (
          <g key={p.key}>
            {p.baselineY !== null && (
              <line
                x1={PAD.left}
                y1={p.baselineY}
                x2={W - PAD.right}
                y2={p.baselineY}
                stroke={p.color}
                strokeOpacity="0.38"
                strokeDasharray="4 4"
                strokeWidth="1"
              />
            )}
            <path d={p.d} fill="none" stroke={p.color} strokeWidth="1.9" />
          </g>
        ))}

        {selectedIdx >= 0 && (
          <line
            x1={xOf(selectedIdx)}
            y1={PAD.top}
            x2={xOf(selectedIdx)}
            y2={H - PAD.bottom}
            stroke="#38bdf8"
            strokeWidth="1.5"
            strokeDasharray="3 2"
          />
        )}

        {hoverIdx !== null && (
          <line
            x1={xOf(hoverIdx)}
            y1={PAD.top}
            x2={xOf(hoverIdx)}
            y2={H - PAD.bottom}
            stroke="#e2e8f0"
            strokeOpacity="0.45"
            strokeWidth="1"
          />
        )}

        <text x={PAD.left} y={H - 5} fontSize="8.5" fill="#8fa1bf">
          {series[0].timestamp.slice(11, 19)}
        </text>
        <text x={W - PAD.right} y={H - 5} textAnchor="end" fontSize="8.5" fill="#8fa1bf">
          {series[n - 1].timestamp.slice(11, 19)}
        </text>
      </svg>

      <div style={{ fontSize: "0.73rem", color: "#94a3b8", minHeight: "18px", marginTop: "2px" }}>
        {activeRow ? (
          <span>
            <strong>{activeRow.timestamp.slice(11, 19)}</strong> ·{" "}
            {metrics
              .map((m) => `${m.label}: ${activeRow[m.key] ?? "n/a"}`)
              .join(" | ")}{" "}
            · ML: <em>{activeRow.ml_prediction}</em>
          </span>
        ) : (
          <span>Cliquez sur un point pour lancer les agents à cet instant.</span>
        )}
      </div>
    </div>
  );
}
