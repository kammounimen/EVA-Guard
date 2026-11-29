"""Agent de corrélation multi-source EVA-Guard.

Rassemble les mesures P2P, système et RPC dans une fenêtre temporelle autour
d'un horodatage (+/- `window_s` secondes), sans jamais exposer les colonnes
de vérité terrain (`LEAKY_KEYS`), et évalue les familles d'indices
indépendantes définies dans `KB07` et `KB09`.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import timedelta
import glob
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from agents.adapter import LEAKY_KEYS, load_baseline

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Médianes normales du banc (KB09) utilisées uniquement si baseline.json est absent
_DEFAULT_BASELINE: dict[str, float] = {
    "p2p_n_peers": 4.0,
    "p2p_n_inbound": 0.0,
    "p2p_n_outbound": 4.0,
    "p2p_in_kbps": 4.34,
    "p2p_out_kbps": 2.51,
    "p2p_tcp_established": 4.0,
    "host_cpu_geth": 2.4,
    "host_rss_geth_mb": 72.6,
    "host_fds_geth": 81.0,
    "host_cpu_sys": 13.0,
    "host_load1": 1.045,
    "host_lo_kbps": 554.1,
    "api_lat_blocknumber_ms": 4.6,
    "api_lat_getblock_ms": 4.1,
}


@dataclass
class CorrelationBundle:
    """Paquet de preuves multi-sources horodatées produit par l'agent de corrélation."""

    timestamp: str
    window_s: int
    n_measures: int
    sources: list[str] = field(default_factory=list)
    surfaces_drifting: list[str] = field(default_factory=list)
    families_triggered: dict[str, dict[str, Any]] = field(default_factory=dict)
    trends: dict[str, Any] = field(default_factory=dict)
    concordant_evidence: list[str] = field(default_factory=list)
    contradictions: list[str] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _max_consecutive(mask: pd.Series) -> int:
    best = cur = 0
    for val in mask.fillna(False).astype(bool):
        cur = cur + 1 if val else 0
        if cur > best:
            best = cur
    return best


def _sync_lag_trend(series: pd.Series) -> str:
    vals = series.dropna().astype(float).tolist()
    if len(vals) < 3 or max(vals) <= 0:
        return "none"
    mid = len(vals) // 2
    first_avg = float(np.mean(vals[:mid]))
    second_avg = float(np.mean(vals[mid:]))
    diffs = np.diff(vals)
    pos = int(np.sum(diffs > 0))
    neg = int(np.sum(diffs < 0))
    if second_avg > first_avg + 0.5 and pos >= neg:
        return "increasing"
    if second_avg < first_avg - 0.5 and neg >= pos:
        return "decreasing"
    return "stable"


def _col(df: pd.DataFrame, name: str) -> pd.Series:
    if name in df.columns:
        return pd.to_numeric(df[name], errors="coerce")
    return pd.Series(np.nan, index=df.index, dtype=float)


class CorrelationAgent:
    """Vérifie la concordance temporelle multi-source autour d'une alerte."""

    def __init__(
        self,
        data_glob: str = "data/raw/run_*.csv",
        window_s: int = 60,
        baseline: dict[str, float] | None = None,
    ):
        self.data_glob = data_glob
        self.window_s = window_s
        self.baseline = baseline if baseline is not None else load_baseline()

    def _resolve_files(self) -> list[Path]:
        files = sorted(Path(p) for p in glob.glob(self.data_glob))
        if not files and not Path(self.data_glob).is_absolute():
            files = sorted(Path(p) for p in glob.glob(str(_PROJECT_ROOT / self.data_glob)))
        return files

    @staticmethod
    def _sanitize_frame(df: pd.DataFrame, source_name: str = "memory") -> pd.DataFrame:
        df = df.copy()
        df.columns = [str(c).strip() for c in df.columns]
        # Ne jamais conserver les colonnes de vérité terrain
        drop_cols = [c for c in (LEAKY_KEYS - {"timestamp"}) if c in df.columns]
        if drop_cols:
            df = df.drop(columns=drop_cols)
        if "timestamp" not in df.columns:
            return pd.DataFrame()
        ts = pd.to_datetime(df["timestamp"], errors="coerce", utc=True)
        df["timestamp"] = ts.dt.tz_localize(None)
        df = df.dropna(subset=["timestamp"])
        for col in ("p2p_in_kbps", "p2p_out_kbps"):
            if col in df.columns:
                vals = pd.to_numeric(df[col], errors="coerce")
                df[col] = vals.where(vals >= 0, np.nan)
        if "source_file" not in df.columns:
            df["source_file"] = source_name
        return df

    def load_window(
        self,
        timestamp: str,
        data: pd.DataFrame | list[dict] | None = None,
        window_s: int | None = None,
    ) -> pd.DataFrame:
        """Charge et filtre les mesures dans `[t0 - window_s, t0 + window_s]`."""
        win_s = self.window_s if window_s is None else window_s
        t0 = pd.to_datetime(timestamp, errors="coerce", utc=True)
        if pd.isna(t0):
            return pd.DataFrame()
        t0 = t0.tz_localize(None)

        frames: list[pd.DataFrame] = []
        if data is not None:
            raw_df = pd.DataFrame(data) if isinstance(data, list) else data
            cleaned = self._sanitize_frame(raw_df, "stream")
            if not cleaned.empty:
                frames.append(cleaned)
        else:
            for p in self._resolve_files():
                try:
                    raw_df = pd.read_csv(p, encoding="utf-8-sig")
                except Exception:
                    continue
                cleaned = self._sanitize_frame(raw_df, p.name)
                if not cleaned.empty:
                    frames.append(cleaned)

        if not frames:
            return pd.DataFrame()

        full = pd.concat(frames, ignore_index=True)
        mask = (full["timestamp"] >= t0 - timedelta(seconds=win_s)) & (
            full["timestamp"] <= t0 + timedelta(seconds=win_s)
        )
        return full.loc[mask].sort_values("timestamp").reset_index(drop=True)

    def _base(self, baseline: dict[str, float], key: str) -> float:
        return float(baseline.get(key, _DEFAULT_BASELINE.get(key, 0.0)))

    def correlate(
        self,
        timestamp: str,
        baseline: dict[str, float] | None = None,
        data: pd.DataFrame | list[dict] | None = None,
        window_s: int | None = None,
    ) -> CorrelationBundle:
        """Évalue les familles de preuves et contradictions sur la fenêtre temporelle."""
        win_s = self.window_s if window_s is None else window_s
        win = self.load_window(timestamp, data=data, window_s=win_s)
        if win.empty:
            return CorrelationBundle(
                timestamp=str(timestamp),
                window_s=win_s,
                n_measures=0,
                contradictions=["aucune mesure disponible dans la fenêtre temporelle"],
            )

        base = {**_DEFAULT_BASELINE, **(baseline if baseline is not None else self.baseline)}
        n = len(win)
        families: dict[str, dict[str, Any]] = {}
        concordant: list[str] = []
        contradictions: list[str] = []

        peers = _col(win, "p2p_n_peers")
        outbound = _col(win, "p2p_n_outbound")
        inbound = _col(win, "p2p_n_inbound")
        churn = _col(win, "p2p_churn")
        joined = _col(win, "p2p_joined")
        left = _col(win, "p2p_left")
        peer_search = _col(win, "p2p_log_peer_search")
        in_kbps = _col(win, "p2p_in_kbps")
        out_kbps = _col(win, "p2p_out_kbps")
        tcp_est = _col(win, "p2p_tcp_established")
        syn_recv = _col(win, "p2p_tcp_syn_recv")
        log_err = _col(win, "p2p_log_error")
        log_warn = _col(win, "p2p_log_warn")

        cpu_geth = _col(win, "host_cpu_geth")
        rss_mb = _col(win, "host_rss_geth_mb")
        fds = _col(win, "host_fds_geth")
        cpu_sys = _col(win, "host_cpu_sys")
        load1 = _col(win, "host_load1")
        lo_kbps = _col(win, "host_lo_kbps")

        sync_lag = _col(win, "p2p_sync_lag")
        is_syncing = _col(win, "api_is_syncing")
        lat_bn = _col(win, "api_lat_blocknumber_ms")
        lat_gb = _col(win, "api_lat_getblock_ms")
        ok_ratio = _col(win, "api_ok_ratio")

        # --- Surface P2P ---
        all_inbound_mask = (outbound == 0) & (peers > 0)
        max_all_in_streak = _max_consecutive(all_inbound_mask)
        n_all_in = int(all_inbound_mask.sum())
        peer_drop_mask = peers <= max(1.0, 0.5 * self._base(base, "p2p_n_peers"))
        n_peer_drop = int(peer_drop_mask.sum())

        # Vérifie si les pairs sortants sont revenus après un épisode tout-entrant (FP_008)
        outbound_recovered = False
        if n_all_in >= 1:
            first_in_idx = int(all_inbound_mask[all_inbound_mask].index[0])
            tail_out = (outbound.iloc[first_in_idx + 1 :] > 0).fillna(False)
            if int(tail_out.sum()) >= 2:
                outbound_recovered = True

        if max_all_in_streak >= 3 or n_peer_drop >= 3:
            families["P2P_COMPOSITION"] = {
                "surface": "P2P",
                "count": max(n_all_in, n_peer_drop),
                "total": n,
                "metrics": {
                    "all_inbound_streak": max_all_in_streak,
                    "n_all_inbound": n_all_in,
                    "n_peer_drop": n_peer_drop,
                    "p2p_n_outbound_min": float(outbound.min()) if outbound.notna().any() else None,
                    "p2p_n_peers_min": float(peers.min()) if peers.notna().any() else None,
                },
                "details": f"composition P2P anormale persistante (tout-entrant={max_all_in_streak} consécutifs, baisse pairs={n_peer_drop}/{n})",
            }
            concordant.append(families["P2P_COMPOSITION"]["details"])

        churn_mask = (churn >= 2) | (joined >= 2) | (left >= 2) | (peer_search >= 1)
        if int(churn_mask.sum()) >= 1:
            families["P2P_CHURN"] = {
                "surface": "P2P",
                "count": int(churn_mask.sum()),
                "total": n,
                "metrics": {
                    "p2p_churn_max": float(churn.max()) if churn.notna().any() else 0.0,
                    "p2p_log_peer_search_sum": float(peer_search.fillna(0).sum()),
                },
                "details": f"basculement/churn P2P observé ({int(churn_mask.sum())}/{n} intervalles)",
            }
            concordant.append(families["P2P_CHURN"]["details"])

        vol_in_thr = max(18.0, 4.0 * self._base(base, "p2p_in_kbps"))
        vol_out_thr = max(25.0, 6.0 * self._base(base, "p2p_out_kbps"))
        vol_mask = (in_kbps >= vol_in_thr) | (out_kbps >= vol_out_thr)
        n_vol = int(vol_mask.sum())
        if n_vol >= 3 or (n_vol >= 2 and float(in_kbps.max() if in_kbps.notna().any() else 0.0) >= 10.0 * self._base(base, "p2p_in_kbps")):
            families["P2P_VOLUME"] = {
                "surface": "P2P",
                "count": n_vol,
                "total": n,
                "metrics": {
                    "p2p_in_kbps_max": float(in_kbps.max()) if in_kbps.notna().any() else None,
                    "p2p_in_kbps_median": float(in_kbps.median()) if in_kbps.notna().any() else None,
                    "threshold_in_kbps": round(vol_in_thr, 2),
                },
                "details": f"trafic P2P soutenu élevé ({n_vol}/{n} intervalles >= {vol_in_thr:.1f} kbps)",
            }
            concordant.append(families["P2P_VOLUME"]["details"])

        tcp_thr = max(self._base(base, "p2p_tcp_established") + 3.0, 1.8 * self._base(base, "p2p_tcp_established"))
        conn_mask = (tcp_est >= tcp_thr) | (syn_recv >= 1)
        n_conn = int(conn_mask.sum())
        if n_conn >= 2 or (syn_recv.fillna(0).max() >= 3):
            families["P2P_CONNEXIONS"] = {
                "surface": "P2P",
                "count": n_conn,
                "total": n,
                "metrics": {
                    "p2p_tcp_established_max": float(tcp_est.max()) if tcp_est.notna().any() else None,
                    "p2p_tcp_syn_recv_max": float(syn_recv.max()) if syn_recv.notna().any() else None,
                    "threshold_tcp": round(tcp_thr, 2),
                },
                "details": f"hausse des connexions TCP P2P ({n_conn}/{n} intervalles, max={tcp_est.max():.0f})",
            }
            concordant.append(families["P2P_CONNEXIONS"]["details"])

        log_mask = (log_err >= 1) | (log_warn >= 2)
        if int(log_mask.sum()) >= 1:
            families["P2P_LOGS"] = {
                "surface": "P2P",
                "count": int(log_mask.sum()),
                "total": n,
                "metrics": {
                    "p2p_log_error_sum": float(log_err.fillna(0).sum()),
                    "p2p_log_warn_sum": float(log_warn.fillna(0).sum()),
                },
                "details": f"événements/erreurs dans les logs P2P ({int(log_mask.sum())}/{n})",
            }
            concordant.append(families["P2P_LOGS"]["details"])

        # --- Surface SYSTEM ---
        fds_thr = self._base(base, "host_fds_geth") + 3.0
        rss_thr = max(self._base(base, "host_rss_geth_mb") * 1.18, 86.0)
        lo_thr = max(1500.0, 2.5 * self._base(base, "host_lo_kbps"))
        res_mask = (fds >= fds_thr) | (rss_mb >= rss_thr) | (lo_kbps >= lo_thr)
        n_res = int(res_mask.sum())
        if n_res >= 2:
            families["SYS_RESSOURCES"] = {
                "surface": "SYSTEM",
                "count": n_res,
                "total": n,
                "metrics": {
                    "host_fds_geth_max": float(fds.max()) if fds.notna().any() else None,
                    "host_rss_geth_mb_max": float(rss_mb.max()) if rss_mb.notna().any() else None,
                    "host_lo_kbps_max": float(lo_kbps.max()) if lo_kbps.notna().any() else None,
                },
                "details": f"consommation ressources système/Geth élevée ({n_res}/{n} intervalles)",
            }
            concordant.append(families["SYS_RESSOURCES"]["details"])

        cpu_geth_thr = max(30.0, 5.0 * self._base(base, "host_cpu_geth"))
        cpu_geth_mask = cpu_geth >= cpu_geth_thr
        sys_load_mask = (load1 >= max(3.0, 2.0 * self._base(base, "host_load1"))) & (
            cpu_sys >= max(15.0, 1.2 * self._base(base, "host_cpu_sys"))
        )
        n_cpu_geth = int(cpu_geth_mask.sum())
        n_sys_load = int(sys_load_mask.sum())
        if n_cpu_geth >= 2 or n_sys_load >= 3:
            families["SYS_CPU"] = {
                "surface": "SYSTEM",
                "count": max(n_cpu_geth, n_sys_load),
                "total": n,
                "metrics": {
                    "host_cpu_geth_max": float(cpu_geth.max()) if cpu_geth.notna().any() else None,
                    "host_cpu_sys_max": float(cpu_sys.max()) if cpu_sys.notna().any() else None,
                    "host_load1_max": float(load1.max()) if load1.notna().any() else None,
                },
                "details": f"charge CPU/système élevée ({max(n_cpu_geth, n_sys_load)}/{n} intervalles)",
            }
            concordant.append(families["SYS_CPU"]["details"])

        # --- Surface RPC ---
        lag_trend = _sync_lag_trend(sync_lag)
        lag_max = float(sync_lag.max()) if sync_lag.notna().any() else 0.0
        if lag_max >= 2.0 and lag_trend != "decreasing":
            families["RPC_SYNC"] = {
                "surface": "RPC",
                "count": int((sync_lag >= 2.0).sum()),
                "total": n,
                "metrics": {
                    "p2p_sync_lag_max": lag_max,
                    "trend": lag_trend,
                },
                "details": f"retard de synchronisation ({lag_trend}, max={lag_max:.0f})",
            }
            concordant.append(families["RPC_SYNC"]["details"])

        lat_bn_thr = max(50.0, 5.0 * self._base(base, "api_lat_blocknumber_ms"))
        lat_gb_thr = max(50.0, 5.0 * self._base(base, "api_lat_getblock_ms"))
        lat_mask = (lat_bn >= lat_bn_thr) | (lat_gb >= lat_gb_thr) | (ok_ratio < 0.95)
        n_lat = int(lat_mask.sum())
        if n_lat >= 3:
            families["RPC_LATENCE"] = {
                "surface": "RPC",
                "count": n_lat,
                "total": n,
                "metrics": {
                    "api_lat_blocknumber_ms_max": float(lat_bn.max()) if lat_bn.notna().any() else None,
                    "api_ok_ratio_min": float(ok_ratio.min()) if ok_ratio.notna().any() else None,
                },
                "details": f"dégradation soutenue de la latence/disponibilité RPC ({n_lat}/{n} intervalles)",
            }
            concordant.append(families["RPC_LATENCE"]["details"])

        # --- Contradictions (KB07 §6.5) ---
        if lag_trend == "decreasing" and (lag_max >= 2.0 or int((is_syncing == 1).sum()) >= 1):
            contradictions.append(
                "p2p_sync_lag décroissant dans la fenêtre (synchronisation initiale ou reprise après redémarrage, FP_007/FP_008)"
            )
        if outbound_recovered:
            contradictions.append(
                "retour de pairs sortants dans la même fenêtre après un épisode tout-entrant (reconnexion normale, FP_008)"
            )
        if (
            {"P2P_VOLUME", "P2P_CONNEXIONS"} <= families.keys()
            and "P2P_COMPOSITION" in families
            and "RPC_SYNC" in families
        ):
            contradictions.append(
                "signaux simultanés de DoS P2P et d'Eclipse Attack (analyse supplémentaire requise)"
            )

        surfaces = sorted({info["surface"] for info in families.values()})
        summary = {
            "p2p_n_peers_min_max": [float(peers.min()), float(peers.max())] if peers.notna().any() else None,
            "p2p_n_outbound_min_max": [float(outbound.min()), float(outbound.max())] if outbound.notna().any() else None,
            "p2p_n_inbound_min_max": [float(inbound.min()), float(inbound.max())] if inbound.notna().any() else None,
            "p2p_in_kbps_max": float(in_kbps.max()) if in_kbps.notna().any() else None,
            "p2p_tcp_established_max": float(tcp_est.max()) if tcp_est.notna().any() else None,
            "host_fds_geth_max": float(fds.max()) if fds.notna().any() else None,
            "host_rss_geth_mb_max": float(rss_mb.max()) if rss_mb.notna().any() else None,
            "host_cpu_geth_max": float(cpu_geth.max()) if cpu_geth.notna().any() else None,
            "host_load1_max": float(load1.max()) if load1.notna().any() else None,
            "api_lat_blocknumber_ms_max": float(lat_bn.max()) if lat_bn.notna().any() else None,
            "api_ok_ratio_min": float(ok_ratio.min()) if ok_ratio.notna().any() else None,
        }
        trends = {
            "p2p_sync_lag_trend": lag_trend,
            "p2p_n_outbound_zero_streak": max_all_in_streak,
            "p2p_n_outbound_recovered": outbound_recovered,
            "p2p_volume_elevated_count": n_vol,
            "p2p_conn_elevated_count": n_conn,
            "sys_res_elevated_count": n_res,
            "sys_cpu_elevated_count": max(n_cpu_geth, n_sys_load),
            "rpc_lat_elevated_count": n_lat,
        }

        return CorrelationBundle(
            timestamp=str(timestamp),
            window_s=win_s,
            n_measures=n,
            sources=sorted(win["source_file"].astype(str).unique().tolist()),
            surfaces_drifting=surfaces,
            families_triggered=families,
            trends=trends,
            concordant_evidence=concordant,
            contradictions=contradictions,
            summary=summary,
        )
