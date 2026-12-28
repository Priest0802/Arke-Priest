// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Pure, test-only decision policy for the disposable buffer-profile sampler.
// No files, OS APIs, clocks, threads, delays, flags, or application settings.
use std::time::Duration;

const PREPARATION_LIMIT: Duration = Duration::from_secs(15);
const PROGRESS_LIMIT: Duration = Duration::from_secs(15);
const ABSOLUTE_LIMIT: Duration = Duration::from_secs(30);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Decision {
    Wait,
    ReportedProgress,
    PreparationDeadline,
    ProgressDeadline,
}

impl Decision {
    pub(super) fn trigger(self) -> Option<&'static str> {
        match self {
            Self::Wait => None,
            Self::ReportedProgress => Some("reported_progress"),
            Self::PreparationDeadline => Some("preparation_deadline"),
            Self::ProgressDeadline => Some("progress_deadline"),
        }
    }
}

#[derive(Clone, Copy, Default)]
enum Phase {
    #[default]
    AwaitAttempt,
    AwaitProgress { since: Duration },
    Terminal,
}

#[derive(Default)]
pub(super) struct ProfileCancelGate {
    phase: Phase,
    last_elapsed: Option<Duration>,
    qualified_until: Option<Duration>,
}

impl ProfileCancelGate {
    pub(super) fn poll(
        &mut self,
        elapsed: Duration,
        ended: bool,
        seen_attempt: bool,
        qualified_progress: bool,
    ) -> Decision {
        // No terminal re-entry, even when an obsolete sample arrives later.
        if ended {
            self.phase = Phase::Terminal;
        }
        if matches!(self.phase, Phase::Terminal) {
            return Decision::Wait;
        }
        // The actual caller supplies one monotonic Instant-derived duration.
        // Reject stale synthetic/out-of-order samples rather than qualifying.
        if self.last_elapsed.is_some_and(|last| elapsed < last) {
            return Decision::Wait;
        }
        self.last_elapsed = Some(elapsed);

        let cutoff = match self.phase {
            Phase::AwaitAttempt => {
                // Deadline wins if the first observed attempt/progress is late.
                if elapsed >= PREPARATION_LIMIT {
                    Some(Decision::PreparationDeadline)
                } else if seen_attempt {
                    self.phase = Phase::AwaitProgress { since: elapsed };
                    None
                } else {
                    return Decision::Wait;
                }
            }
            Phase::AwaitProgress { since } => {
                // No new attempt, fallback, zero or stale byte sample resets the window.
                (elapsed >= ABSOLUTE_LIMIT || elapsed >= since + PROGRESS_LIMIT)
                    .then_some(Decision::ProgressDeadline)
            }
            Phase::Terminal => return Decision::Wait,
        };
        let decision = cutoff.unwrap_or_else(|| {
            if seen_attempt && qualified_progress {
                Decision::ReportedProgress
            } else {
                Decision::Wait
            }
        });
        if decision == Decision::ReportedProgress {
            if let Phase::AwaitProgress { since } = self.phase {
                self.qualified_until = Some((since + PROGRESS_LIMIT).min(ABSOLUTE_LIMIT));
            }
        }
        if decision != Decision::Wait {
            self.phase = Phase::Terminal;
        }
        decision
    }

    /// Qualify the actual OpProgress request timestamp as well as its sample.
    /// A scheduling delay or stale/absent timestamp cannot turn late cancel
    /// into a pass. The actual request still follows the original path.
    pub(super) fn confirm_request(&self, decision: Decision, requested: Option<Duration>) -> Decision {
        if decision != Decision::ReportedProgress {
            return decision;
        }
        if self.last_elapsed.zip(self.qualified_until).zip(requested)
            .is_some_and(|((sample, until), time)| sample <= time && time < until)
        {
            Decision::ReportedProgress
        } else {
            Decision::ProgressDeadline
        }
    }
}

#[cfg(test)]
mod tests {
    use super::{Decision::*, ProfileCancelGate};
    use std::time::Duration;

    fn poll(gate: &mut ProfileCancelGate, ms: u64, seen: bool, qualified: bool) -> super::Decision {
        gate.poll(Duration::from_millis(ms), false, seen, qualified)
    }

    #[test]
    fn preparation_deadline_before_at_and_after() {
        let mut gate = ProfileCancelGate::default();
        assert_eq!(poll(&mut gate, 0, false, false), Wait);
        assert_eq!(poll(&mut gate, 750, false, false), Wait);
        assert_eq!(poll(&mut gate, 14_999, false, true), Wait); // unrelated bytes
        assert_eq!(poll(&mut gate, 15_000, true, true), PreparationDeadline);
        assert_eq!(poll(&mut gate, 15_001, true, true), Wait); // one request only
        let mut late = ProfileCancelGate::default();
        assert_eq!(poll(&mut late, 15_001, true, true), PreparationDeadline);
    }

    #[test]
    fn observed_attempt_and_real_progress_before_deadline() {
        let mut gate = ProfileCancelGate::default();
        assert_eq!(poll(&mut gate, 2000, true, false), Wait);
        assert_eq!(poll(&mut gate, 16_999, true, true), ReportedProgress);
        assert_eq!(poll(&mut gate, 17_000, true, true), Wait);
        let mut immediate = ProfileCancelGate::default();
        assert_eq!(poll(&mut immediate, 14_999, true, true), ReportedProgress);
    }

    #[test]
    fn progress_deadline_before_at_after_and_late_progress_loses() {
        let mut gate = ProfileCancelGate::default();
        assert_eq!(poll(&mut gate, 2000, true, false), Wait);
        assert_eq!(poll(&mut gate, 16_999, true, false), Wait);
        assert_eq!(poll(&mut gate, 17_000, true, true), ProgressDeadline);
        let mut late = ProfileCancelGate::default();
        assert_eq!(poll(&mut late, 2000, true, false), Wait);
        assert_eq!(poll(&mut late, 17_001, true, true), ProgressDeadline);
    }

    #[test]
    fn fallback_does_not_reset_progress_or_absolute_limit() {
        let mut gate = ProfileCancelGate::default();
        assert_eq!(poll(&mut gate, 14_999, true, false), Wait);
        assert_eq!(poll(&mut gate, 19_000, true, false), Wait); // returned/refused
        assert_eq!(poll(&mut gate, 24_000, true, false), Wait); // fallback
        assert_eq!(poll(&mut gate, 29_998, true, false), Wait);
        assert_eq!(poll(&mut gate, 29_999, true, true), ProgressDeadline);
        let mut absolute = ProfileCancelGate::default();
        assert_eq!(poll(&mut absolute, 14_999, true, false), Wait);
        assert_eq!(poll(&mut absolute, 30_000, true, true), ProgressDeadline);
    }

    #[test]
    fn completed_or_stale_or_unrelated_sample_never_qualifies() {
        let mut ended = ProfileCancelGate::default();
        assert_eq!(ended.poll(Duration::from_secs(1), true, true, true), Wait);
        assert_eq!(poll(&mut ended, 2000, true, true), Wait);
        let mut gate = ProfileCancelGate::default();
        assert_eq!(poll(&mut gate, 2000, true, false), Wait);
        assert_eq!(poll(&mut gate, 1999, true, true), Wait);
        assert_eq!(poll(&mut gate, 2001, false, true), Wait);
        assert_eq!(poll(&mut gate, 2002, true, false), Wait);
        assert_eq!(gate.poll(Duration::from_secs(3), true, true, true), Wait);
        assert_eq!(poll(&mut gate, 4000, true, true), Wait);
    }

    #[test]
    fn actual_request_must_be_before_deadline_and_not_stale() {
        let mut gate = ProfileCancelGate::default();
        assert_eq!(poll(&mut gate, 2000, true, false), Wait);
        assert_eq!(poll(&mut gate, 16_998, true, true), ReportedProgress);
        for ms in [16_998, 16_999] {
            assert_eq!(gate.confirm_request(ReportedProgress, Some(Duration::from_millis(ms))), ReportedProgress);
        }
        for ms in [16_997, 17_000, 17_001, 30_000] {
            assert_eq!(gate.confirm_request(ReportedProgress, Some(Duration::from_millis(ms))), ProgressDeadline);
        }
        assert_eq!(gate.confirm_request(ReportedProgress, None), ProgressDeadline);
        assert_eq!(gate.confirm_request(PreparationDeadline, None), PreparationDeadline);
        assert_eq!(gate.confirm_request(ProgressDeadline, None), ProgressDeadline);
    }

    #[test]
    fn trigger_names_remain_exact_and_only_reported_progress_can_qualify() {
        assert_eq!(Wait.trigger(), None);
        assert_eq!(ReportedProgress.trigger(), Some("reported_progress"));
        assert_eq!(PreparationDeadline.trigger(), Some("preparation_deadline"));
        assert_eq!(ProgressDeadline.trigger(), Some("progress_deadline"));
    }
}
