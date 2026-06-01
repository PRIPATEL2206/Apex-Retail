"""Per-track event FSM.

Translates a stream of `DetectorFrame`s into a stream of validated `Event`s.
This is the brain of the pipeline — and it's *pure* (no I/O, no HTTP, no DB).
That makes it trivially testable and lets multiple detector backends share
identical event-emission semantics.

Events emitted (Batch 4 scope):
    ENTRY        — first time we see a track
    EXIT         — track has been absent for `track_timeout_s` seconds
    ZONE_ENTER   — the foot-point crosses into a different zone
    ZONE_EXIT    — the foot-point crosses out of the previous zone
    DWELL        — emitted on ZONE_EXIT *and* on EXIT, with the duration spent
                   in the zone the track was last seen in (configurable
                   minimum, default 2.0s, drops noise)
    BILLING_QUEUE_JOIN  — ZONE_ENTER into a zone flagged `is_billing=True`
    BILLING_QUEUE_ABANDON — emitted instead of a normal DWELL when a billing-zone
                            track exits without a recorded purchase nearby. POS
                            correlation is done in Batch 6; for Batch 4 we always
                            emit ABANDON on billing-zone exit and let Batch 6 reclassify.

NOT in this batch (deferred to Batch 5):
    REENTRY   — needs cross-camera Re-ID
    is_staff  — needs the staff classifier
    group_size — needs multi-track-frame analysis
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterator

from app.core.logging import get_logger
from app.domain.events import EventType
from app.domain.zones import StoreLayout, Zone
from app.schemas.events import Event
from pipeline.detector import Detection, DetectorFrame

logger = get_logger(__name__)


# ─────────────────────────────────────────────────────────────────────
# Per-track state
# ─────────────────────────────────────────────────────────────────────


@dataclass
class _TrackState:
    """Mutable state tracked per `track_id` for the duration of a clip."""

    track_id: str
    entry_ts: datetime
    last_seen_ts: datetime
    last_camera: str
    last_zone: Zone | None = None        # zone the track is currently inside
    zone_entered_ts: datetime | None = None  # when it entered last_zone
    last_detection: Detection | None = None
    closed: bool = False


# ─────────────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class EventBuilderConfig:
    """Tuning knobs. Defaults are sensible for 1080p15fps retail footage."""

    track_timeout_s: float = 5.0     # absent this long → emit EXIT
    min_dwell_s: float = 2.0         # below this → suppress DWELL emission (noise)
    event_id_prefix: str = "evt"     # prefixes the deterministic event_id


# ─────────────────────────────────────────────────────────────────────
# Builder
# ─────────────────────────────────────────────────────────────────────


@dataclass
class EventBuilder:
    """Stateful event emitter.

    Usage:

        builder = EventBuilder(store_id="STORE_BLR_002", layout=layout)
        for ev in builder.process_stream(detector.frames()):
            emit(ev)
        # Always flush at end-of-stream so still-open tracks emit EXIT.
        for ev in builder.flush(at=last_seen_ts):
            emit(ev)
    """

    store_id: str
    layout: StoreLayout
    config: EventBuilderConfig = field(default_factory=EventBuilderConfig)

    # internal
    _tracks: dict[str, _TrackState] = field(default_factory=dict, init=False)
    _seq: int = field(default=0, init=False)

    # ── Public API ───────────────────────────────────────────────────

    def process_stream(self, frames: Iterator[DetectorFrame]) -> Iterator[Event]:
        """Drive the FSM over a stream of frames; yield events as they happen."""
        for frame in frames:
            yield from self.process_frame(frame)

    def process_frame(self, frame: DetectorFrame) -> Iterator[Event]:
        """Process one frame; yield zero-or-more events.

        Order of operations matters: timeouts first (so an EXIT fires before a
        new ENTRY for a recycled track_id), then per-detection updates.
        """
        ts = _ensure_utc(frame.timestamp)

        # 1. Timeouts: anyone we haven't seen in `track_timeout_s` is gone.
        yield from self._sweep_timeouts(ts)

        # 2. Process each detection.
        for det in frame.detections:
            if det.track_id is None:
                # Untracked detection: nothing useful to do at this layer.
                # (A future batch could maintain a short-lived "ghost track"
                # to estimate visitor counts even when ByteTrack drops.)
                continue
            yield from self._update_track(frame.camera_id, ts, det)

    def flush(self, at: datetime) -> Iterator[Event]:
        """Close all still-open tracks (e.g. end-of-clip)."""
        ts = _ensure_utc(at)
        for state in list(self._tracks.values()):
            if state.closed:
                continue
            yield from self._close_track(state, ts)

    # ── Internals ────────────────────────────────────────────────────

    def _update_track(self, camera_id: str, ts: datetime, det: Detection) -> Iterator[Event]:
        tid = det.track_id
        assert tid is not None  # callers checked
        state = self._tracks.get(tid)

        if state is None:
            # New track — emit ENTRY at the perimeter.
            state = _TrackState(
                track_id=tid,
                entry_ts=ts,
                last_seen_ts=ts,
                last_camera=camera_id,
                last_detection=det,
            )
            self._tracks[tid] = state
            yield self._build_entry(state, det, ts)
            # Fall through so a same-frame zone-enter also fires.

        # Always refresh last-seen.
        state.last_seen_ts = ts
        state.last_camera = camera_id
        state.last_detection = det

        # 3. Zone transitions — based on foot point.
        new_zone = self.layout.zone_at(*det.foot_point)
        old_zone = state.last_zone

        if new_zone is None and old_zone is None:
            return  # still off-zone; nothing to emit

        if new_zone is None and old_zone is not None:
            # Stepped off all zones. Emit ZONE_EXIT (and DWELL if long enough).
            yield from self._emit_zone_exit(state, old_zone, ts, det)
            state.last_zone = None
            state.zone_entered_ts = None
            return

        if old_zone is None and new_zone is not None:
            # Stepped into a zone for the first time.
            yield self._emit_zone_enter(state, new_zone, ts, det)
            state.last_zone = new_zone
            state.zone_entered_ts = ts
            return

        # Both non-None: zone changed?
        if new_zone is not None and old_zone is not None and new_zone.zone_id != old_zone.zone_id:
            yield from self._emit_zone_exit(state, old_zone, ts, det)
            yield self._emit_zone_enter(state, new_zone, ts, det)
            state.last_zone = new_zone
            state.zone_entered_ts = ts

    def _sweep_timeouts(self, now: datetime) -> Iterator[Event]:
        timeout = self.config.track_timeout_s
        for state in list(self._tracks.values()):
            if state.closed:
                continue
            if (now - state.last_seen_ts).total_seconds() > timeout:
                yield from self._close_track(state, state.last_seen_ts)

    def _close_track(self, state: _TrackState, ts: datetime) -> Iterator[Event]:
        # Emit a final ZONE_EXIT/DWELL if the track was inside a zone.
        if state.last_zone is not None and state.zone_entered_ts is not None:
            yield from self._emit_zone_exit(state, state.last_zone, ts, state.last_detection)
            state.last_zone = None
            state.zone_entered_ts = None

        yield self._build_exit(state, ts)
        state.closed = True

    # ── Event factories ──────────────────────────────────────────────

    def _build_entry(self, state: _TrackState, det: Detection, ts: datetime) -> Event:
        return Event.model_validate(
            {
                "event_id": self._eid(state.track_id, "ENTRY", ts),
                "event_type": EventType.ENTRY.value,
                "store_id": self.store_id,
                "camera_id": state.last_camera,
                "timestamp": ts,
                "track_id": state.track_id,
                "confidence": det.confidence,
                "bbox": list(det.bbox),
                "is_staff": det.is_staff,
            }
        )

    def _build_exit(self, state: _TrackState, ts: datetime) -> Event:
        return Event.model_validate(
            {
                "event_id": self._eid(state.track_id, "EXIT", ts),
                "event_type": EventType.EXIT.value,
                "store_id": self.store_id,
                "camera_id": state.last_camera,
                "timestamp": ts,
                "track_id": state.track_id,
                "confidence": state.last_detection.confidence if state.last_detection else None,
                "is_staff": state.last_detection.is_staff if state.last_detection else None,
            }
        )

    def _emit_zone_enter(
        self, state: _TrackState, zone: Zone, ts: datetime, det: Detection
    ) -> Event:
        et = EventType.BILLING_QUEUE_JOIN if zone.is_billing else EventType.ZONE_ENTER
        if et == EventType.BILLING_QUEUE_JOIN:
            # Schema requires duration_s for queue events — emit 0 at JOIN; the
            # ABANDON/correlation pass will carry the actual queue time.
            duration_s: float | None = 0.0
        else:
            duration_s = None

        return Event.model_validate(
            {
                "event_id": self._eid(state.track_id, et.value, ts, zone.zone_id),
                "event_type": et.value,
                "store_id": self.store_id,
                "camera_id": state.last_camera,
                "timestamp": ts,
                "track_id": state.track_id,
                "zone_id": zone.zone_id,
                "duration_s": duration_s,
                "confidence": det.confidence,
                "bbox": list(det.bbox),
                "is_staff": det.is_staff,
            }
        )

    def _emit_zone_exit(
        self,
        state: _TrackState,
        zone: Zone,
        ts: datetime,
        det: Detection | None,
    ) -> Iterator[Event]:
        """Emit ZONE_EXIT (or BILLING_QUEUE_ABANDON for billing zones), and DWELL if long enough."""
        assert state.zone_entered_ts is not None  # invariant: set on enter
        duration = (ts - state.zone_entered_ts).total_seconds()
        # Floor at 0 — clock skew on synthetic data could otherwise make this negative.
        duration = max(duration, 0.0)

        if zone.is_billing:
            # Provisional ABANDON — Batch 6's POS correlation may upgrade this
            # to a "purchase" classification by joining on POS within ±5 min.
            yield Event.model_validate(
                {
                    "event_id": self._eid(state.track_id, "BILLING_QUEUE_ABANDON", ts, zone.zone_id),
                    "event_type": EventType.BILLING_QUEUE_ABANDON.value,
                    "store_id": self.store_id,
                    "camera_id": state.last_camera,
                    "timestamp": ts,
                    "track_id": state.track_id,
                    "zone_id": zone.zone_id,
                    "duration_s": duration,
                    "confidence": det.confidence if det else None,
                    "is_staff": det.is_staff if det else None,
                }
            )
        else:
            yield Event.model_validate(
                {
                    "event_id": self._eid(state.track_id, "ZONE_EXIT", ts, zone.zone_id),
                    "event_type": EventType.ZONE_EXIT.value,
                    "store_id": self.store_id,
                    "camera_id": state.last_camera,
                    "timestamp": ts,
                    "track_id": state.track_id,
                    "zone_id": zone.zone_id,
                    "confidence": det.confidence if det else None,
                    "is_staff": det.is_staff if det else None,
                }
            )

        # DWELL is informational; suppress trivially short dwells (noise).
        if duration >= self.config.min_dwell_s:
            yield Event.model_validate(
                {
                    "event_id": self._eid(state.track_id, "DWELL", ts, zone.zone_id),
                    "event_type": EventType.DWELL.value,
                    "store_id": self.store_id,
                    "camera_id": state.last_camera,
                    "timestamp": ts,
                    "track_id": state.track_id,
                    "zone_id": zone.zone_id,
                    "duration_s": duration,
                    "confidence": det.confidence if det else None,
                    "is_staff": det.is_staff if det else None,
                }
            )

    def _eid(self, track_id: str, kind: str, ts: datetime, zone_id: str | None = None) -> str:
        """Deterministic event_id.

        Format: <prefix>:<store>:<track>:<kind>[:<zone>]:<unix_ms>:<seq>
        Including a monotonic seq guarantees uniqueness even if two events
        for the same (track, kind, zone) happen on the same millisecond
        (they shouldn't — but ts resolution and synthetic data make it
        possible).
        """
        self._seq += 1
        unix_ms = int(ts.timestamp() * 1000)
        parts = [self.config.event_id_prefix, self.store_id, track_id, kind]
        if zone_id is not None:
            parts.append(zone_id)
        parts.extend([str(unix_ms), str(self._seq)])
        return ":".join(parts)


def _ensure_utc(ts: datetime) -> datetime:
    if ts.tzinfo is None:
        return ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc)
