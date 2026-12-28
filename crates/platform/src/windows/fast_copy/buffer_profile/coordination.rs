// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Pure test-only rendezvous decisions. All clocks are monotonic nanoseconds
// from one operation start. No Windows API, locking, I/O or cancellation here.
pub(super) const PREP: u64 = 15_000_000_000;
const PROGRESS: u64 = 15_000_000_000;
const ABSOLUTE: u64 = 30_000_000_000;
const HOLD: u64 = 250_000_000;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Identity {
    pub generation: u64,
    pub serial: u64,
    pub context: usize,
    pub progress: usize,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum Phase {
    Initial, Attempt, Witness, Published, Claimed, Acknowledged, Released, NativeAborted, Invalid,
}

#[derive(Clone, Copy)]
pub(super) struct Gate {
    phase: Phase,
    reason: &'static str,
    identity: Option<Identity>,
    start_bytes: u64,
    total: u64,
    pub attempt_ns: Option<u64>,
    pub witness_ns: Option<u64>,
    pub witness_bytes: Option<u64>,
    pub event_ns: Option<u64>,
    pub claim_ns: Option<u64>,
    pub request_ns: Option<u64>,
    pub ack_ns: Option<u64>,
    pub release_ns: Option<u64>,
    pub first_response_ns: Option<u64>,
    pub deadline_ns: Option<u64>,
}

impl Gate {
    pub fn new(total: u64) -> Self {
        Self { phase: Phase::Initial, reason: "NO_ATTEMPT", identity: None, start_bytes: 0, total,
            attempt_ns: None, witness_ns: None, witness_bytes: None, event_ns: None, claim_ns: None,
            request_ns: None, ack_ns: None, release_ns: None, first_response_ns: None, deadline_ns: None }
    }
    pub fn invalid(&mut self, reason: &'static str) {
        // A later observation must never repair a timed-out or mismatched arm.
        if self.phase != Phase::Invalid {
            self.phase = Phase::Invalid;
            self.reason = reason;
        }
    }
    pub fn pending(&self) -> bool {
        !matches!(self.phase, Phase::Released | Phase::NativeAborted | Phase::Invalid)
    }
    pub fn published(&self) -> Option<Identity> {
        (self.phase == Phase::Published).then_some(self.identity).flatten()
    }
    pub fn has_witness(&self) -> bool { self.phase == Phase::Witness }
    pub fn acknowledged(&self) -> bool { self.phase == Phase::Acknowledged }
    pub fn held(&self) -> bool { matches!(self.phase, Phase::Published | Phase::Claimed | Phase::Acknowledged) }
    pub fn complete(&self) -> bool { self.phase == Phase::NativeAborted }
    pub fn reason(&self) -> &'static str { if self.complete() { "SUCCESS" } else { self.reason } }
    pub fn cutoff(&self) -> u64 {
        self.deadline_ns.or(self.attempt_ns.map(|at| at.saturating_add(PROGRESS).min(ABSOLUTE))).unwrap_or(PREP)
    }
    pub fn expire(&mut self, at: u64) {
        if self.pending() && at >= self.cutoff() {
            self.invalid(if self.event_ns.is_some() { "RENDEZVOUS_TIMEOUT" }
                else if self.attempt_ns.is_some() { "NO_PARTIAL_CALLBACK" } else { "PREPARATION_DEADLINE" });
        }
    }
    pub fn attempt(&mut self, id: Identity, at: u64, start: u64, ready: bool) {
        self.expire(at);
        if self.phase != Phase::Initial || id.serial != 1 || id.generation == 0
            || id.context == 0 || id.progress == 0 || !ready || start != 0 || self.total == 0 {
            self.invalid("ATTEMPT_REJECTED");
            return;
        }
        self.identity = Some(id);
        self.start_bytes = start;
        self.attempt_ns = Some(at);
        self.phase = Phase::Attempt;
        self.reason = "NO_PARTIAL_CALLBACK";
    }
    /// Only invoked after one real CHUNK_FINISHED normal positive update.
    pub fn witness(&mut self, id: Identity, at: u64, sent: u64, added: u64, observed: u64, ready: bool) {
        self.expire(at);
        if self.phase != Phase::Attempt || self.identity != Some(id)
            || self.attempt_ns.is_none_or(|t| at < t) || !ready
            || sent == 0 || sent >= self.total || added != sent
            || self.start_bytes.checked_add(sent) != Some(observed) {
            self.invalid("PARTIAL_WITNESS_REJECTED");
            return;
        }
        self.witness_ns = Some(at);
        self.witness_bytes = Some(sent);
        self.phase = Phase::Witness;
        self.reason = "NO_SUBSEQUENT_CALLBACK";
    }
    /// A later callback entry, not the callback that supplied the witness.
    pub fn publish(&mut self, id: Identity, at: u64, sent: u64, observed: u64, dense: bool, ready: bool) {
        self.expire(at);
        if self.phase != Phase::Witness || self.identity != Some(id)
            || self.witness_ns.is_none_or(|t| at < t) || self.witness_bytes != Some(sent)
            || self.start_bytes.checked_add(sent) != Some(observed) || !dense || !ready {
            self.invalid("EVENT_REJECTED");
            return;
        }
        self.deadline_ns = Some(self.cutoff().min(at.saturating_add(HOLD)));
        self.event_ns = Some(at);
        self.phase = Phase::Published;
        self.reason = "REQUEST_UNACKNOWLEDGED";
    }
    pub fn claim(&mut self, id: Identity, at: u64, observed: u64, ready: bool) -> bool {
        self.expire(at);
        if self.phase != Phase::Published || self.identity != Some(id) || !ready
            || self.event_ns.is_none_or(|t| at < t)
            || self.witness_bytes.and_then(|bytes| self.start_bytes.checked_add(bytes)) != Some(observed) {
            self.invalid("CLAIM_REJECTED");
            return false;
        }
        self.claim_ns = Some(at);
        self.phase = Phase::Claimed;
        true
    }
    pub fn acknowledge(&mut self, id: Identity, request: Option<u64>, at: u64, actual_flag: bool) {
        self.expire(at);
        if self.phase != Phase::Claimed || self.identity != Some(id) || !actual_flag
            || request.zip(self.claim_ns).is_none_or(|(r, c)| r < c || r > at || r >= self.cutoff()) {
            self.invalid("ACK_REJECTED");
            return;
        }
        self.request_ns = request;
        self.ack_ns = Some(at);
        self.phase = Phase::Acknowledged;
    }
    pub fn release(&mut self, id: Identity, at: u64, actual_flag: bool, request: Option<u64>) {
        self.expire(at);
        if self.phase != Phase::Acknowledged || self.identity != Some(id) || !actual_flag
            || request != self.request_ns || self.ack_ns.is_none_or(|t| at < t) {
            self.invalid("RELEASE_REJECTED");
            return;
        }
        self.release_ns = Some(at);
        self.phase = Phase::Released;
        self.reason = "NATIVE_RETURN_UNVERIFIED";
    }
    // First genuine matched CANCEL branch also confirms the callback resumed
    // before the hold deadline, not merely that a release was scheduled.
    pub fn response(&mut self, id: Identity, at: u64) {
        if self.phase != Phase::Released || self.identity != Some(id)
            || self.release_ns.is_none_or(|r| at < r)
            || self.first_response_ns.is_some_and(|r| at < r)
            || (self.first_response_ns.is_none() && at >= self.cutoff()) {
            self.invalid("RESPONSE_REJECTED");
            return;
        }
        if self.first_response_ns.is_none() { self.first_response_ns = Some(at); }
    }
    pub fn returned(&mut self, id: Identity, actual_abort: bool) {
        if self.phase == Phase::Released && self.identity == Some(id) && actual_abort
            && self.first_response_ns.is_some() {
            self.phase = Phase::NativeAborted;
        } else {
            let reason = if matches!(self.phase, Phase::Initial | Phase::Attempt | Phase::Witness) {
                self.reason
            } else { "NATIVE_RETURN_UNVERIFIED" };
            self.invalid(reason);
        }
    }
    pub fn ended(&mut self) {
        if !self.complete() { self.invalid("OPERATION_ENDED_WITHOUT_PROOF"); }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    const ID: Identity = Identity { generation: 1, serial: 1, context: 12, progress: 13 };
    fn ready() -> Gate {
        let mut g = Gate::new(100);
        g.attempt(ID, 10, 0, true);
        g.witness(ID, 20, 40, 40, 40, true);
        g.publish(ID, 30, 40, 40, true, true);
        g
    }
    fn accepted(mut g: Gate) -> Gate {
        assert!(g.claim(ID, 40, 40, true));
        g.acknowledge(ID, Some(50), 60, true);
        g.release(ID, 70, true, Some(50));
        g.response(ID, 80);
        g.returned(ID, true);
        g
    }
    #[test] fn exact_one_event_real_timestamps_and_typed_abort() { assert!(accepted(ready()).complete()); }
    #[test] fn no_partial_or_second_callback_is_inconclusive() {
        let mut g = Gate::new(100); g.attempt(ID, 10, 0, true); g.ended(); assert!(!g.complete());
        let mut g = Gate::new(100); g.attempt(ID, 10, 0, true); g.witness(ID, 20, 40, 40, 40, true); g.ended(); assert!(!g.complete());
    }
    #[test] fn preparation_progress_absolute_and_hold_equality_lose() {
        let mut g = Gate::new(100); g.attempt(ID, PREP, 0, true); assert!(!g.pending());
        let mut g = Gate::new(100); g.attempt(ID, PREP-1, 0, true);
        g.witness(ID, ABSOLUTE-1, 40, 40, 40, true); assert!(!g.pending());
        let mut g = ready(); let d = g.cutoff(); assert!(!g.claim(ID, d, 40, true));
        let mut g = ready(); let d = g.cutoff(); assert!(g.claim(ID, d-2, 40, true));
        g.acknowledge(ID, Some(d-1), d, true); assert!(!g.pending());
        let mut g = ready(); let d = g.cutoff(); assert!(g.claim(ID, d-3, 40, true));
        g.acknowledge(ID, Some(d-2), d-1, true); g.release(ID, d, true, Some(d-2)); assert!(!g.complete());
    }
    #[test] fn sticky_timeout_cannot_be_repaired_by_late_ack_or_abort() {
        let mut g = ready(); assert!(g.claim(ID, 40, 40, true)); g.expire(g.cutoff());
        g.acknowledge(ID, Some(50), 60, true); g.release(ID, 70, true, Some(50)); g.returned(ID, true);
        assert_eq!(g.reason(), "RENDEZVOUS_TIMEOUT"); assert!(!g.complete());
    }
    #[test] fn stale_wrong_duplicate_or_preexisting_cancel_fail() {
        for wrong in [Identity { generation: 2, ..ID }, Identity { serial: 2, ..ID },
                      Identity { context: 22, ..ID }, Identity { progress: 23, ..ID }] {
            let mut g = ready(); assert!(!g.claim(wrong, 40, 40, true)); assert!(!g.complete());
        }
        let mut g = ready(); assert!(g.claim(ID,40,40,true)); assert!(!g.claim(ID,41,40,true));
        let mut g = ready(); assert!(!g.claim(ID,40,40,false));
        let mut g = ready(); g.publish(ID,31,40,40,true,true); assert!(!g.pending());
    }
    #[test] fn genuine_first_partial_only() {
        for (sent, added, observed) in [(0,0,0), (100,100,100), (40,0,40), (40,20,40), (40,40,50)] {
            let mut g = Gate::new(100); g.attempt(ID,10,0,true);
            g.witness(ID,20,sent,added,observed,true); assert!(!g.pending());
        }
        let mut g = Gate::new(100); g.attempt(ID,10,0,true);
        g.witness(ID,20,40,40,40,true); g.publish(ID,30,40,40,false,true); assert!(!g.pending());
    }
    #[test] fn actual_request_order_flag_and_no_success_or_other_return() {
        for req in [None,Some(39),Some(61)] {
            let mut g = ready(); assert!(g.claim(ID,40,40,true)); g.acknowledge(ID,req,60,true); assert!(!g.pending());
        }
        let mut g = ready(); assert!(g.claim(ID,40,40,true)); g.acknowledge(ID,Some(50),60,false); assert!(!g.pending());
        let mut g = ready(); assert!(g.claim(ID,40,40,true)); g.acknowledge(ID,Some(50),60,true);
        g.release(ID,70,true,Some(50)); g.returned(ID,false); assert!(!g.complete());
    }
    #[test] fn phase_deadline_does_not_reset_with_witness_or_event() {
        let mut g = Gate::new(100); g.attempt(ID,PREP-1,0,true);
        g.witness(ID,ABSOLUTE-3,40,40,40,true);
        g.publish(ID,ABSOLUTE-2,40,40,true,true);
        assert_eq!(g.cutoff(),ABSOLUTE-1);
        assert!(!g.claim(ID,ABSOLUTE-1,40,true));
    }
    #[test] fn no_stale_witness_or_request_or_release_timestamp() {
        let mut g = Gate::new(100); g.attempt(ID,10,0,true);
        g.witness(ID,9,40,40,40,true); assert!(!g.pending());
        let mut g = ready(); assert!(g.claim(ID,40,40,true)); g.acknowledge(ID,Some(50),60,true);
        g.release(ID,59,true,Some(50)); assert!(!g.complete());
        let mut g = ready(); assert!(g.claim(ID,40,40,true)); g.acknowledge(ID,Some(50),60,true);
        g.release(ID,70,true,Some(51)); assert!(!g.complete());
        let mut g = ready(); assert!(g.claim(ID,40,40,true)); g.acknowledge(ID,Some(50),60,true);
        g.release(ID,70,true,Some(50)); g.release(ID,71,true,Some(50)); g.returned(ID,true);
        assert!(!g.complete());
    }
    #[test] fn duplicate_attempt_witness_and_cancelled_before_event_fail() {
        let mut g = Gate::new(100); g.attempt(ID,10,0,true);
        g.attempt(ID,11,0,true); assert!(!g.pending());
        let mut g = Gate::new(100); g.attempt(ID,10,0,true);
        g.witness(ID,20,40,40,40,true); g.witness(ID,21,40,40,40,true); assert!(!g.pending());
        let mut g = Gate::new(100); g.attempt(ID,10,1,true); assert!(!g.pending());
        let mut g = Gate::new(100); g.attempt(ID,10,0,true);
        g.witness(ID,20,40,40,40,true); g.publish(ID,30,40,40,true,false); assert!(!g.pending());
    }

    #[test] fn release_requires_actual_first_response_before_cutoff() {
        for response in [None, Some(69), Some(250_000_030)] {
            let mut g = ready(); assert!(g.claim(ID,40,40,true));
            g.acknowledge(ID,Some(50),60,true); g.release(ID,70,true,Some(50));
            if let Some(at) = response { g.response(ID,at); }
            g.returned(ID,true); assert!(!g.complete());
        }
        let mut g = ready(); assert!(g.claim(ID,40,40,true));
        g.acknowledge(ID,Some(50),60,true); g.release(ID,70,true,Some(50));
        g.response(ID,80); g.response(ID,90); g.returned(ID,true); assert!(g.complete());
    }

}
