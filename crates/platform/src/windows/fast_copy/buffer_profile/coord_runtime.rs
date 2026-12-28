// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.
//
// Test-only adapter: genuine callback witness, one exact live attempt,
// independent real cancellation request, finite condition-variable rendezvous.
use super::{STATE, AttemptToken, NativeReturn, Scope, State, coordination::{Gate, Identity}};
use super::super::Chunks;
use crate::types::OpProgress;
use parking_lot::Condvar;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

pub(super) static COORD_WAKE: Condvar = Condvar::new();
pub(super) static COORD_ACTIVE: AtomicBool = AtomicBool::new(false);
pub(super) struct Coordinated {
    started: Instant,
    progress: usize,
    total: u64,
    gate: Gate,
}
impl Coordinated {
    fn now(&self) -> u64 {
        u64::try_from(self.started.elapsed().as_nanos()).unwrap_or(u64::MAX)
    }
    fn identity(&self, token: AttemptToken) -> Identity {
        Identity { generation: token.generation, serial: token.serial,
            context: token.context, progress: self.progress }
    }
    fn requested(&self, progress: &OpProgress) -> Option<u64> {
        progress.cancelled_at()?.checked_duration_since(self.started)
            .and_then(|d| u64::try_from(d.as_nanos()).ok())
    }
}
fn ready(progress: &OpProgress) -> bool {
    !progress.cancel.load(Ordering::Relaxed) && progress.cancelled_at().is_none()
        && !progress.pause.is_on()
}

impl Scope {
    pub(crate) fn begin_coordinated(source: &std::path::Path, target: &std::path::Path, buffered: bool,
                                    progress: &OpProgress, total: u64, started: Instant) -> Self {
        let scope = Self::begin(source, target, buffered);
        let mut guard = STATE.lock();
        let state = guard.as_mut().expect("active coordinated scope");
        state.coordination = Some(Coordinated { started, progress: std::ptr::from_ref(progress) as usize,
            total, gate: Gate::new(total) });
        COORD_ACTIVE.store(true, Ordering::Release);
        scope
    }

    // Wait for a predicate event, not sampled/polled timing. The Condvar
    // releases STATE atomically; never hold it during request_cancel.
    pub(crate) fn coordinate_request(&self, progress: &OpProgress) {
        let requested_id = {
            let mut guard = STATE.lock();
            loop {
                let Some(state) = guard.as_mut().filter(|s| s.generation == self.generation) else { return };
                let Some(coord) = state.coordination.as_mut() else { return };
                let now = coord.now();
                coord.gate.expire(now);
                if coord.progress != std::ptr::from_ref(progress) as usize {
                    coord.gate.invalid("PROGRESS_CONTEXT_REJECTED");
                }
                if !coord.gate.pending() { COORD_WAKE.notify_all(); return; }
                if let Some(id) = coord.gate.published() {
                    let token = state.in_flight.map(|a| a.token);
                    if token.is_none_or(|t| coord.identity(t) != id)
                        || state.next_attempt != 1 || state.qualified_cancel_attempt.is_some()
                        || state.counts.qualified_cancel_claims != 0 {
                        coord.gate.invalid("CLAIM_REJECTED");
                        COORD_WAKE.notify_all();
                        return;
                    }
                    let observed = progress.bytes.load(Ordering::Relaxed);
                    let eligible = ready(progress);
                    let claimed_at = coord.now();
                    if !coord.gate.claim(id, claimed_at, observed, eligible) {
                        COORD_WAKE.notify_all();
                        return;
                    }
                    state.qualified_cancel_attempt = token;
                    state.counts.qualified_cancel_claims = 1;
                    break id;
                }
                let remaining = coord.gate.cutoff().saturating_sub(now);
                COORD_WAKE.wait_for(&mut guard, Duration::from_nanos(remaining));
            }
        };
        // Timeout can race this real request, but a late acknowledgment is
        // sticky-invalid and can never qualify the arm.
        progress.request_cancel();
        let mut guard = STATE.lock();
        let Some(state) = guard.as_mut().filter(|s| s.generation == self.generation) else { return };
        let Some(coord) = state.coordination.as_mut() else { return };
        let request = coord.requested(progress);
        let flag = progress.cancel.load(Ordering::Relaxed);
        let now = coord.now();
        coord.gate.acknowledge(requested_id, request, now, flag);
        COORD_WAKE.notify_all();
    }

    pub(crate) fn coordinate_ended(&self) {
        let mut guard = STATE.lock();
        if let Some(coord) = guard.as_mut().filter(|s| s.generation == self.generation)
            .and_then(|s| s.coordination.as_mut()) {
            coord.gate.ended();
        }
        COORD_WAKE.notify_all();
    }

    pub(crate) fn coordination_record(&self) -> serde_json::Value {
        let guard = STATE.lock();
        let coord = guard.as_ref().filter(|s| s.generation == self.generation)
            .and_then(|s| s.coordination.as_ref()).expect("active coordinated scope");
        let g = coord.gate;
        serde_json::json!({
            "status": if g.complete() { "COORDINATED" } else { "INCONCLUSIVE" },
            "reason": g.reason(), "attempt_ns": g.attempt_ns, "witness_ns": g.witness_ns,
            "witness_bytes": g.witness_bytes, "event_ns": g.event_ns, "claim_ns": g.claim_ns,
            "request_ns": g.request_ns, "ack_ns": g.ack_ns, "release_ns": g.release_ns,
            "deadline_ns": g.deadline_ns, "first_response_ns": g.first_response_ns,
        })
    }
}

pub(in crate::windows::fast_copy) fn coordinate_attempt(token: Option<AttemptToken>, chunks: &Chunks<'_>) {
    if !COORD_ACTIVE.load(Ordering::Acquire) { return; }
    let mut guard = STATE.lock();
    let Some(state) = guard.as_mut() else { return };
    let Some(coord) = state.coordination.as_mut() else { return };
    let Some(token) = token else { return }; // unrelated unscoped call
    if state.in_flight.is_none_or(|a| a.token != token) || state.next_attempt != 1
        || coord.progress != std::ptr::from_ref(chunks.progress) as usize || coord.total != chunks.size {
        coord.gate.invalid("ATTEMPT_REJECTED");
    } else {
        let id = coord.identity(token);
        let now = coord.now();
        let start = state.in_flight.map_or(u64::MAX, |a| a.start_bytes);
        coord.gate.attempt(id, now, start, ready(chunks.progress) && chunks.sent.get() == 0);
    }
    COORD_WAKE.notify_all();
}

// Called only after normal CHUNK_FINISHED positive update, never fabricate.
pub(in crate::windows::fast_copy) fn coordinate_witness(chunks: &Chunks<'_>, added: u64) {
    if !COORD_ACTIVE.load(Ordering::Acquire) || added == 0 { return; }
    let mut guard = STATE.lock();
    let Some(state) = guard.as_mut() else { return };
    let Some(coord) = state.coordination.as_mut() else { return };
    let Some(attempt) = state.in_flight else { return };
    if attempt.token.context != std::ptr::from_ref(chunks) as usize
        || coord.progress != std::ptr::from_ref(chunks.progress) as usize { return; }
    let id = coord.identity(attempt.token);
    let now = coord.now();
    coord.gate.witness(id, now, chunks.sent.get(), added,
        chunks.progress.bytes.load(Ordering::Relaxed), ready(chunks.progress));
    COORD_WAKE.notify_all();
}

// A subsequent actual callback entry. No new action/return or FFI unwind;
// bounded predicate wait releases STATE, then old branch checks real flag.
pub(in crate::windows::fast_copy) fn coordinate_entry(chunks: &Chunks<'_>, message_type: i32) {
    if !COORD_ACTIVE.load(Ordering::Acquire) { return; }
    let mut guard = STATE.lock();
    let Some(state) = guard.as_mut() else { return };
    let Some(coord) = state.coordination.as_mut() else { return };
    let Some(attempt) = state.in_flight else { return };
    if attempt.token.context != std::ptr::from_ref(chunks) as usize
        || coord.progress != std::ptr::from_ref(chunks.progress) as usize { return; }
    if coord.gate.held() {
        coord.gate.invalid("DUPLICATE_CALLBACK_ENTRY");
        COORD_WAKE.notify_all();
        return;
    }
    if !coord.gate.has_witness() { return; }
    let id = coord.identity(attempt.token);
    let sent = chunks.sent.get();
    let observed = chunks.progress.bytes.load(Ordering::Relaxed);
    let eligible = ready(chunks.progress);
    let now = coord.now();
    coord.gate.publish(id, now, sent, observed, (1..=6).contains(&message_type), eligible);
    COORD_WAKE.notify_all();
    loop {
        let Some(state) = guard.as_mut().filter(|s| s.generation == id.generation) else { return };
        let Some(coord) = state.coordination.as_mut() else { return };
        let now = coord.now();
        coord.gate.expire(now);
        if coord.gate.acknowledged() {
            let request = coord.requested(chunks.progress);
            let flag = chunks.progress.cancel.load(Ordering::Relaxed);
            let release_at = coord.now();
            coord.gate.release(id, release_at, flag, request);
            COORD_WAKE.notify_all();
            return;
        }
        if !coord.gate.held() { COORD_WAKE.notify_all(); return; }
        let remaining = coord.gate.cutoff().saturating_sub(now);
        COORD_WAKE.wait_for(&mut guard, Duration::from_nanos(remaining));
    }
}

pub(super) fn coordinate_response(state: &mut State, token: AttemptToken) {
    if let Some(coord) = state.coordination.as_mut() {
        let id = coord.identity(token);
        let now = coord.now();
        coord.gate.response(id, now);
    }
}

pub(super) fn coordinate_return(state: &mut State, token: Option<AttemptToken>, result: NativeReturn) {
    if let Some(coord) = state.coordination.as_mut() {
        if let Some(attempt) = state.in_flight.filter(|a| Some(a.token) == token) {
            let id = coord.identity(attempt.token);
            coord.gate.returned(id, result == NativeReturn::RequestAborted);
        } else {
            coord.gate.invalid("NATIVE_RETURN_UNVERIFIED");
        }
        COORD_WAKE.notify_all();
    }
}

// Pure adapter tests deliberately fabricate the prior positive progress and
// callback entry; never count them as native CopyFile2 correctness. Explicit
// isolated runs only, because the success case includes a real thread wake.
#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::Cell;
    use std::path::Path;

    #[test]
    #[ignore = "explicit pure coordinated adapter scheduling proof; no native file operations"]
    fn coordinated_adapter_event_ack_and_timeout_are_sticky() {
        let _serial = super::super::FAKE_SCOPE_TESTS.lock();
        let source = Path::new(r"C:\synthetic-coordinated\source.bin");
        let target = Path::new(r"C:\synthetic-coordinated\target.bin");
        for request in [true, false] {
            let progress = OpProgress::default();
            let scope = Scope::begin_coordinated(source, target, false, &progress, 100, Instant::now());
            let chunks = Chunks { progress: &progress, size: 100, sent: Cell::new(0) };
            let token = super::super::begin_call(source, target, 0, std::ptr::from_ref(&chunks) as usize);
            coordinate_attempt(token, &chunks);
            // Fabricated pure state only; the real hook observes this solely
            // after the normal actual CHUNK_FINISHED updates.
            chunks.sent.set(40);
            progress.bytes.store(40, Ordering::Relaxed);
            coordinate_witness(&chunks, 40);
            if request {
                std::thread::scope(|threads| {
                    let (tx, rx) = std::sync::mpsc::sync_channel(1);
                    let scope_ref = &scope;
                    let progress_ref = &progress;
                    let worker = threads.spawn(move || {
                        tx.send(()).expect("pure test requester ready");
                        scope_ref.coordinate_request(progress_ref);
                    });
                    rx.recv_timeout(Duration::from_secs(1)).expect("pure requester readiness");
                    coordinate_entry(&chunks, 1);
                    worker.join().expect("pure requester");
                });
                assert!(progress.cancel.load(Ordering::Relaxed));
                let mut guard = STATE.lock();
                let state = guard.as_mut().expect("pure scoped state");
                coordinate_response(state, token.expect("fabricated token")); // fabricated branch
                coordinate_return(state, token, NativeReturn::RequestAborted); // fabricated class
                assert!(state.coordination.as_ref().unwrap().gate.complete());
            } else {
                coordinate_entry(&chunks, 1); // bounded, no requester -> timeout
                scope.coordinate_request(&progress); // late arrival must not cancel or qualify
                assert!(!progress.cancel.load(Ordering::Relaxed));
                let mut guard = STATE.lock();
                let state = guard.as_mut().expect("pure scoped state");
                coordinate_return(state, token, NativeReturn::RequestAborted); // cannot repair timeout
                assert!(!state.coordination.as_ref().unwrap().gate.complete());
            }
            scope.coordinate_ended();
        }
    }
}
