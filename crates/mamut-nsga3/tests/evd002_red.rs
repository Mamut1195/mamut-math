mod support;
use support::regression::{build_report, code_sha, Lane, Status, BASE_SHA};

#[test]
fn omitted_component_check_must_not_pass() {
    let report = build_report(Lane::Fast);
    let gate = report
        .gates
        .iter()
        .find(|g| g.id == "B.component-fixtures-parity")
        .unwrap();
    assert_ne!(
        gate.status,
        Status::Pass,
        "no component suite result was provided"
    );
}

#[test]
fn unknown_revision_must_not_be_historical_base() {
    assert_ne!(
        code_sha(),
        BASE_SHA,
        "historical base is not current build identity"
    );
}
