//! Versioned frozen threshold definitions.
use super::regression::BandRow;

/// Version of the shared NSGA-004 threshold source.
pub const THRESHOLD_SOURCE_VERSION: &str = "NSGA004-BANDS/1";

/// Pre-registered per-problem bands, retained without retuning.
pub fn applied_band_row(problem: &str) -> BandRow {
    match problem {
        "dtlz1" => BandRow {
            hv_min_ratio: 0.95,
            hv_degenerate_floor: 0.05,
            hv_abs_floor: 0.05,
            igd_floor: 1.0,
        },
        "dtlz7" => BandRow {
            hv_min_ratio: 0.85,
            hv_degenerate_floor: 0.05,
            hv_abs_floor: 0.05,
            igd_floor: 0.10,
        },
        _ => strict_band_row(),
    }
}

/// The strict NSGA-004 contract band.
pub fn strict_band_row() -> BandRow {
    BandRow {
        hv_min_ratio: 0.95,
        hv_degenerate_floor: 0.05,
        hv_abs_floor: 0.0,
        igd_floor: 0.0,
    }
}
