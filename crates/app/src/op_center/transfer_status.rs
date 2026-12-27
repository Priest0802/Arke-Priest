// Copyright (C) 2026 Koimsurai
// SPDX-License-Identifier: AGPL-3.0-only
// Additional terms under section 7 of the license: see NOTICE.

// Fork addition (2026-12-27): report the absence of progress without calling a
// transfer hung, failed, or cancelled. A slow filesystem or driver may still finish.

use std::time::{Duration, Instant};

const NO_PROGRESS_AFTER: Duration = Duration::from_secs(30);

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) enum Phase {
    Preparing,
    Checking,
    Transferring,
    Verifying,
    Finishing,
}

impl Phase {
    pub(super) const fn log_name(self) -> &'static str {
        match self {
            Self::Preparing => "preparing",
            Self::Checking => "checking names",
            Self::Transferring => "transferring",
            Self::Verifying => "verifying",
            Self::Finishing => "finishing",
        }
    }
}

/// Only the existing operation counters: compare the raw values, not the rounded progress bar.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(super) struct Sample {
    pub(super) phase: Phase,
    pub(super) work_done: u64,
    pub(super) work_total: u64,
    pub(super) in_bytes: bool,
    pub(super) items: u64,
    pub(super) bytes: u64,
    pub(super) bytes_total: u64,
}

/// One operation's most recent reported-progress episode. No independent polling or I/O.
#[derive(Default)]
pub(super) struct TransferStatus {
    last: Option<(Sample, Instant)>,
    reported: bool,
}

impl TransferStatus {
    pub(super) fn reset(&mut self) {
        *self = Self::default();
    }

    /// On the existing progress tick: true only on entry into a no-progress episode.
    /// None means ineligible (queued, paused, awaiting user input, cancelling, or not a transfer).
    pub(super) fn observe(&mut self, now: Instant, sample: Option<Sample>) -> bool {
        let Some(sample) = sample else {
            self.reset();
            return false;
        };
        let Some((previous, since)) = self.last else {
            self.last = Some((sample, now));
            return false;
        };
        if previous != sample {
            self.last = Some((sample, now));
            self.reported = false;
            return false;
        }
        if !self.reported && now.saturating_duration_since(since) >= NO_PROGRESS_AFTER {
            self.reported = true;
            return true;
        }
        false
    }

    /// Fast path for views: absent a report, they needn't sample any additional counters.
    pub(super) const fn has_report(&self) -> bool {
        self.reported
    }

    /// A newly reported counter or phase change clears the message even between polls.
    pub(super) fn no_progress(&self, current: Option<Sample>) -> bool {
        self.reported && self.last.is_some_and(|(last, _)| Some(last) == current)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sample() -> Sample {
        Sample {
            phase: Phase::Transferring,
            work_done: 4,
            work_total: 100,
            in_bytes: true,
            items: 1,
            bytes: 32,
            bytes_total: 800,
        }
    }

    #[test]
    fn active_transfer_reports_once_only_after_threshold() {
        let mut status = TransferStatus::default();
        let start = Instant::now();
        let sample = Some(sample());
        assert!(!status.observe(start, sample));
        assert!(!status.observe(start + Duration::from_secs(29), sample));
        assert!(!status.no_progress(sample));
        assert!(status.observe(start + NO_PROGRESS_AFTER, sample));
        assert!(status.no_progress(sample));
        assert!(!status.observe(start + Duration::from_secs(90), sample));
    }

    #[test]
    fn raw_progress_or_phase_change_clears_and_restarts_episode() {
        let start = Instant::now();
        let mut status = TransferStatus::default();
        let before = sample();
        status.observe(start, Some(before));
        assert!(status.observe(start + NO_PROGRESS_AFTER, Some(before)));
        let after = Sample {
            work_done: before.work_done + 1,
            ..before
        };
        assert!(!status.no_progress(Some(after)), "clears before next tick");
        let resumed = start + Duration::from_secs(40);
        assert!(!status.observe(resumed, Some(after)));
        let finishing = Sample {
            phase: Phase::Finishing,
            ..after
        };
        assert!(!status.observe(resumed + Duration::from_secs(29), Some(after)));
        assert!(!status.observe(resumed + Duration::from_secs(30), Some(finishing)));
        assert!(status.observe(resumed + Duration::from_secs(60), Some(finishing)));
        let received = Sample {
            bytes: finishing.bytes + 1,
            ..finishing
        };
        assert!(!status.observe(resumed + Duration::from_secs(61), Some(received)));
    }

    #[test]
    fn excluded_interval_and_operation_reset_never_carry_inactivity() {
        let start = Instant::now();
        let sample = Some(sample());
        let mut status = TransferStatus::default();
        status.observe(start, sample);
        assert!(status.observe(start + NO_PROGRESS_AFTER, sample));
        assert!(!status.no_progress(None), "excluded even before tick");
        assert!(!status.observe(start + Duration::from_secs(31), None));
        assert!(!status.observe(start + Duration::from_secs(300), None));
        assert!(!status.observe(start + Duration::from_secs(301), sample));
        assert!(!status.observe(start + Duration::from_secs(330), sample));
        assert!(status.observe(start + Duration::from_secs(331), sample));
        status.reset();
        assert!(!status.no_progress(sample));
        assert!(!status.observe(start + Duration::from_secs(400), sample));
    }
}
