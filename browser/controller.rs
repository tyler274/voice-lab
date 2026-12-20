//! One cold request, five warm requests, two matched control pairs (same seeds).
const TRIALS: [(usize, usize, u32); 6] = [
    (0, 0, 500),
    (0, 0, 501),
    (1, 0, 502),
    (0, 1, 501),
    (1, 1, 502),
    (0, 0, 503),
];

#[no_mangle]
pub extern "C" fn count() -> usize {
    TRIALS.len()
}

#[no_mangle]
pub extern "C" fn prompt(i: usize) -> usize {
    TRIALS[i].0
}

#[no_mangle]
pub extern "C" fn reference(i: usize) -> usize {
    TRIALS[i].1
}

#[no_mangle]
pub extern "C" fn seed(i: usize) -> u32 {
    TRIALS[i].2
}

#[no_mangle]
pub extern "C" fn rtf(wall_ms: f64, seconds: f64, rms: f64) -> f64 {
    if !wall_ms.is_finite()
        || wall_ms <= 0.
        || !seconds.is_finite()
        || seconds < 0.25
        || !rms.is_finite()
        || rms < 0.001
    {
        return -1.;
    }
    wall_ms / (1000. * seconds)
}

#[test]
fn matched_control() {
    assert_eq!(count(), 6);
    for i in 1..=2 {
        assert_eq!(prompt(i), prompt(i + 2));
        assert_eq!(seed(i), seed(i + 2));
        assert_ne!(reference(i), reference(i + 2));
    }
    assert_eq!(rtf(800., 2., 0.1), 0.4);
    assert_eq!(rtf(800., 2., 0.), -1.);
    assert_eq!(rtf(f64::NAN, 2., 0.1), -1.);
}
