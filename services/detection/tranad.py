"""
TranAD (Tuli et al., VLDB 2022) on each host's newest 15-minute bucket, as
ml/tranad/tranad.ipynb trained it.

`Layer`, `TranAD`, `score` and `prepare` are the notebook's, unchanged but for
`prepare` taking the metric order from the bundle. The bundle
(models/tranad/tranad.pt) carries the rest: the weights, the metric order, and
each host's scaling and alarm line, all fitted on the export's first 70%.

A bucket is anomalous when its anomaly score, averaged over the metrics, is
over the host's line; the metrics with the highest scores are the ones behind it.
"""

import io
import math

import numpy as np
import pandas as pd
import torch
from torch import nn

FREQ = "15min"
HISTORY = 96  # buckets kept: a day, so a gap is filled from the last reading before it, as in training


class Layer(nn.Module):
    """One TranAD transformer layer. With cross=True, a decoder layer: it also attends over the encoder's output."""

    def __init__(self, d: int, heads: int, ff: int, dropout: float, cross: bool = False):
        super().__init__()
        self.self_attn = nn.MultiheadAttention(d, heads, dropout=dropout)
        self.cross_attn = nn.MultiheadAttention(d, heads, dropout=dropout) if cross else None
        # The official code's LeakyReLU(True) sets the slope to 1, i.e. no activation; the default slope here.
        self.ff = nn.Sequential(nn.Linear(d, ff), nn.LeakyReLU(), nn.Dropout(dropout), nn.Linear(ff, d))
        self.dropout = nn.Dropout(dropout)

    def forward(self, x: torch.Tensor, memory: torch.Tensor | None = None) -> torch.Tensor:
        x = x + self.dropout(self.self_attn(x, x, x)[0])
        if self.cross_attn is not None:
            x = x + self.dropout(self.cross_attn(x, memory, memory)[0])
        return x + self.dropout(self.ff(x))


class TranAD(nn.Module):
    def __init__(self, feats: int, window: int, ff: int = 16, dropout: float = 0.1):
        super().__init__()
        d = 2 * feats  # the window and its focus score, side by side
        self.feats = feats
        angle = torch.arange(window).float()[:, None] * torch.exp(torch.arange(d).float() * (-math.log(10000.0) / d))
        self.register_buffer("pe", (torch.sin(angle) + torch.cos(angle))[:, None], persistent=False)  # official encoding
        self.dropout = nn.Dropout(dropout)
        self.encoder = Layer(d, feats, ff, dropout)
        self.decoder1 = Layer(d, feats, ff, dropout, cross=True)
        self.decoder2 = Layer(d, feats, ff, dropout, cross=True)
        self.fcn = nn.Sequential(nn.Linear(d, feats), nn.Sigmoid())

    def reconstruct(self, decoder: Layer, src: torch.Tensor, focus: torch.Tensor) -> torch.Tensor:
        memory = self.encoder(self.dropout(torch.cat([src, focus], 2) * math.sqrt(self.feats) + self.pe))
        return self.fcn(decoder(src[-1:].repeat(1, 1, 2), memory))

    def forward(self, src: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """src: (window, batch, feats), time first. Both phases' reconstructions of the last bucket, (1, batch, feats)."""
        x1 = self.reconstruct(self.decoder1, src, torch.zeros_like(src))
        x2 = self.reconstruct(self.decoder2, src, (x1 - src) ** 2)
        return x1, x2


def score(model: TranAD, x: np.ndarray, batch: int = 4096) -> np.ndarray:
    """(n, window, feats) scaled windows -> (n, feats) anomaly scores of each window's last bucket."""
    model.eval()
    dev, out = next(model.parameters()).device, []
    with torch.no_grad():
        for i in range(0, len(x), batch):
            w = torch.as_tensor(np.ascontiguousarray(x[i : i + batch]), device=dev).transpose(0, 1)
            x1, x2 = model(w)
            out.append((0.5 * (x1 - w[-1:]) ** 2 + 0.5 * (x2 - w[-1:]) ** 2)[0].cpu().numpy())
    return np.concatenate(out)


def prepare(frame: pd.DataFrame, metrics: list[str], delta: list[str]) -> np.ndarray:
    """One host's time x metric readings -> the model's inputs, before scaling."""
    x = frame.reindex(columns=metrics).ffill().bfill()
    x[delta] = x[delta].diff().clip(lower=0).fillna(0)
    return x.to_numpy(np.float32)


class Detector:
    """The trained bundle, and the last HISTORY buckets of every host it has seen."""

    def __init__(self, path) -> None:
        bundle = torch.load(path, weights_only=True)  # tensors, lists and numbers only: no pickled code runs
        self.metrics, self.delta, self.window = bundle["metrics"], bundle["delta"], bundle["window"]
        self.hosts = {host: i for i, host in enumerate(bundle["hosts"])}
        self.lo, self.scale = bundle["lo"].numpy(), bundle["scale"].numpy()
        self.threshold = bundle["threshold"].numpy()
        self.model = TranAD(len(self.metrics), self.window)
        self.model.load_state_dict(bundle["state_dict"])
        self.frame = pd.DataFrame(
            columns=pd.MultiIndex.from_tuples([], names=["host_id", "metric_name"]),
            index=pd.DatetimeIndex([], tz="UTC"),
            dtype="float32",
        )
        # ponytail: a host the model wasn't trained on has no scaling or line, so it isn't
        # scored, only listed. Scale it from its own first weeks if new hosts join the feed.
        self.unknown: set[str] = set()

    def _held(self, t: pd.Timestamp, col: tuple[str, str]) -> float:
        return float(self.frame.at[t, col]) if t in self.frame.index and col in self.frame.columns else math.nan

    def _note(self, wide: pd.DataFrame, record: dict) -> None:
        """Note the value each cell of `wide` is about to overwrite. The first value noted for a cell is kept."""
        for col in wide.columns:
            for t in wide.index[wide[col].notna()]:
                record.setdefault((t, *col), self._held(t, col))

    def restore(self, record: dict) -> int:
        """Write the noted values back into the cells still held, then empty the record. Returns cells written."""
        # ponytail: the record is in memory like the history it protects, so a restart forgets both.
        written = 0
        for (t, host, metric), value in record.items():
            if t in self.frame.index and (host, metric) in self.frame.columns:
                self.frame.at[t, (host, metric)] = value
                written += 1
        record.clear()
        return written

    def detect(self, cleaned_csv: bytes, record: dict | None = None) -> list[dict]:
        """
        Fold one cleaned batch in, then score the batch's newest bucket on every known host
        with a reading in it. Per host: "ratio", its score over its line (over 1: anomalous),
        and "metrics", the highest-scoring first. None until there are `window` buckets.
        With a record, the cells this batch overwrites are first noted in it (see restore).
        """
        rows = pd.read_csv(io.BytesIO(cleaned_csv)).dropna(subset=["value"])
        if rows.empty:
            return []
        rows["event_time"] = pd.to_datetime(rows["event_time"], utc=True)
        t = rows["event_time"].max()
        wide = rows.pivot_table(index="event_time", columns=["host_id", "metric_name"], values="value", aggfunc="mean")
        if record is not None:
            self._note(wide, record)
        # Anything newer than the batch is dropped: a batch older than the history means the feed restarted.
        merged = wide.combine_first(self.frame).sort_index(axis=0).sort_index(axis=1).loc[:t]
        self.frame = merged.asfreq(FREQ).iloc[-HISTORY:].astype("float32")

        present = set(rows.loc[rows["event_time"] == t, "host_id"])
        self.unknown |= present - self.hosts.keys()
        hosts = sorted(present & self.hosts.keys())
        if len(self.frame) < self.window or not hosts:
            return []

        idx = [self.hosts[h] for h in hosts]
        inputs = np.stack([prepare(self.frame[h], self.metrics, self.delta)[-self.window :] for h in hosts])
        s = score(self.model, np.nan_to_num((inputs - self.lo[idx][:, None]) / self.scale[idx][:, None]))
        ratio = s.mean(1) / self.threshold[idx]

        results = []
        for k, host in enumerate(hosts):
            metrics = []
            for j in np.argsort(-s[k]):
                m, value = self.metrics[j], float(inputs[k, -1, j])
                if np.isnan(value):  # never reported in the history held
                    reading = f"{m} no reading"
                else:
                    shown = readable(value) + UNITS.get(m, "")
                    reading = f"{m} rose by {shown}" if m in self.delta else f"{m} {shown}"
                metrics.append({"metric": m, "share": float(s[k, j] / s[k].sum()), "reading": reading})
            results.append({"host": host, "time": t, "ratio": float(ratio[k]), "metrics": metrics})
        return results


# Readings name the metric by its key (the RCA matches on it) and add the unit, as the Metrics page shows it.
UNITS = {"Avg_CPU": "%", "BandwPct": "%", "memUsedPct": "%", "Avg Wait": " ms", "memFreeGB": " GB", "pgSwapOutGB": " GB"}


def readable(value: float) -> str:
    """A reading for people, never 1.2e+05: whole and thousands-separated from 100 up, three significant figures below."""
    if value == 0 or abs(value) >= 100:
        return f"{value:,.0f}"
    text = f"{value:,.{min(4, 2 - math.floor(math.log10(abs(value))))}f}"
    return text.rstrip("0").rstrip(".")


def alerts(ratios: dict[str, float], active: set[str]) -> tuple[list[str], set[str]]:
    """
    (hosts to send to the judge now, the already-sent hosts to keep as sent). A host is
    sent once when it goes over its line, then not again until a scored bucket is back
    under; a host this batch didn't score keeps its state.
    """
    over = {host for host, ratio in ratios.items() if ratio > 1}
    return sorted(over - active), active - (ratios.keys() - over)


def judge_score(ratio: float) -> float:
    """How far over its line a bucket is, as the judge reads it: 0 at the line, 0.8 at five times it."""
    return round(1 - 1 / ratio, 4) if ratio > 1 else 0.0


def submission(result: dict, batch_id: str) -> dict:
    """
    The judge's /submit body for an anomalous host. Its score is how far over the line it is:
    0 at the line, 0.5 at twice it, 0.8 (the judge's default confirm line) at five times.
    The detail names up to three metrics behind it, those with at least 5% of the score.
    """
    top = [m for m in result["metrics"][:3] if m["share"] >= 0.05] or result["metrics"][:1]
    behind = "; ".join(f"{m['reading']} ({m['share']:.0%} of the score)" for m in top)
    return {
        "host": result["host"],
        "source_service": "detection",
        "source_id": batch_id[:128],
        "score": judge_score(result["ratio"]),
        "observed_at": result["time"].isoformat(),
        "detail": (
            f"TranAD's anomaly score for the {result['time']:%Y-%m-%d %H:%M} UTC bucket is {result['ratio']:,.1f}× "
            f"this host's alarm level. Behind it: {behind}."
        )[:1000],
    }
