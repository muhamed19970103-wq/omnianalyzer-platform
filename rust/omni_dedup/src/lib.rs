//! Fast string similarity for duplicate detection.
//!
//! Three primitives, all deterministic: Jaro-Winkler similarity, a normalised
//! Levenshtein distance, and an all-pairs comparison above a threshold. The
//! Python layer decides what a score means; this crate only computes it.

use pyo3::prelude::*;

/// Jaro similarity over two byte slices, treating each UTF-8 scalar as one unit.
fn jaro(a: &[char], b: &[char], a_matched: &mut Vec<bool>, b_matched: &mut Vec<bool>) -> f64 {
    if a.is_empty() && b.is_empty() {
        return 1.0;
    }
    if a.is_empty() || b.is_empty() {
        return 0.0;
    }
    let window = (a.len().max(b.len()) / 2).saturating_sub(1);
    a_matched.clear();
    a_matched.resize(a.len(), false);
    b_matched.clear();
    b_matched.resize(b.len(), false);
    let mut matches = 0usize;
    for (i, ca) in a.iter().enumerate() {
        let start = i.saturating_sub(window);
        let end = (i + window + 1).min(b.len());
        for j in start..end {
            if !b_matched[j] && b[j] == *ca {
                a_matched[i] = true;
                b_matched[j] = true;
                matches += 1;
                break;
            }
        }
    }
    if matches == 0 {
        return 0.0;
    }
    let mut transpositions = 0usize;
    let mut k = 0usize;
    for (i, ca) in a.iter().enumerate() {
        if !a_matched[i] {
            continue;
        }
        while !b_matched[k] {
            k += 1;
        }
        if *ca != b[k] {
            transpositions += 1;
        }
        k += 1;
    }
    let m = matches as f64;
    let t = (transpositions / 2) as f64;
    (m / a.len() as f64 + m / b.len() as f64 + (m - t) / m) / 3.0
}

/// Levenshtein distance between two character slices.
fn levenshtein(a: &[char], b: &[char]) -> usize {
    if a.is_empty() {
        return b.len();
    }
    if b.is_empty() {
        return a.len();
    }
    let mut previous: Vec<usize> = (0..=b.len()).collect();
    let mut current = vec![0usize; b.len() + 1];
    for (i, ca) in a.iter().enumerate() {
        current[0] = i + 1;
        for (j, cb) in b.iter().enumerate() {
            let cost = if ca == cb { 0 } else { 1 };
            current[j + 1] = (previous[j + 1] + 1)
                .min(current[j] + 1)
                .min(previous[j] + cost);
        }
        std::mem::swap(&mut previous, &mut current);
    }
    previous[b.len()]
}

/// Jaro-Winkler over two character slices, so bulk callers convert once.
fn jaro_winkler_chars(
    a: &[char],
    b: &[char],
    a_matched: &mut Vec<bool>,
    b_matched: &mut Vec<bool>,
) -> f64 {
    let base = jaro(a, b, a_matched, b_matched);
    if base <= 0.7 {
        return base;
    }
    let prefix = a
        .iter()
        .zip(b.iter())
        .take(4)
        .take_while(|(x, y)| x == y)
        .count();
    base + prefix as f64 * 0.1 * (1.0 - base)
}

/// Jaro-Winkler similarity, with the standard prefix bonus capped at four characters.
#[pyfunction]
fn jaro_winkler(left: &str, right: &str) -> f64 {
    let a: Vec<char> = left.chars().collect();
    let b: Vec<char> = right.chars().collect();
    let mut a_matched: Vec<bool> = Vec::new();
    let mut b_matched: Vec<bool> = Vec::new();
    jaro_winkler_chars(&a, &b, &mut a_matched, &mut b_matched)
}

/// Normalised Levenshtein similarity: 1.0 for identical strings, 0.0 for nothing in common.
#[pyfunction]
fn similarity(left: &str, right: &str) -> f64 {
    let a: Vec<char> = left.chars().collect();
    let b: Vec<char> = right.chars().collect();
    let longest = a.len().max(b.len());
    if longest == 0 {
        return 1.0;
    }
    1.0 - levenshtein(&a, &b) as f64 / longest as f64
}

/// Every pair inside one list above the threshold, best first.
///
/// Each value is converted to characters once, which is what makes the bulk path
/// faster than a loop of single-pair calls.
#[pyfunction]
#[pyo3(signature = (values, threshold = 0.9))]
fn pairs_within(values: Vec<String>, threshold: f64) -> Vec<(usize, usize, f64)> {
    let chars: Vec<Vec<char>> = values.iter().map(|value| value.chars().collect()).collect();
    let mut a_matched: Vec<bool> = Vec::new();
    let mut b_matched: Vec<bool> = Vec::new();
    let mut out: Vec<(usize, usize, f64)> = Vec::new();
    for i in 0..chars.len() {
        for j in (i + 1)..chars.len() {
            let score = jaro_winkler_chars(&chars[i], &chars[j], &mut a_matched, &mut b_matched);
            if score >= threshold {
                out.push((i, j, score));
            }
        }
    }
    out.sort_by(|x, y| y.2.partial_cmp(&x.2).unwrap_or(std::cmp::Ordering::Equal));
    out
}

/// Every pair above the threshold, as (left index, right index, score), best first.
#[pyfunction]
#[pyo3(signature = (left, right, threshold = 0.9))]
fn pairs(left: Vec<String>, right: Vec<String>, threshold: f64) -> Vec<(usize, usize, f64)> {
    let left_chars: Vec<Vec<char>> = left.iter().map(|value| value.chars().collect()).collect();
    let right_chars: Vec<Vec<char>> = right.iter().map(|value| value.chars().collect()).collect();
    let mut a_matched: Vec<bool> = Vec::new();
    let mut b_matched: Vec<bool> = Vec::new();
    let mut out: Vec<(usize, usize, f64)> = Vec::new();
    for (i, a) in left_chars.iter().enumerate() {
        for (j, b) in right_chars.iter().enumerate() {
            let score = jaro_winkler_chars(a, b, &mut a_matched, &mut b_matched);
            if score >= threshold {
                out.push((i, j, score));
            }
        }
    }
    out.sort_by(|x, y| y.2.partial_cmp(&x.2).unwrap_or(std::cmp::Ordering::Equal));
    out
}

/// The extension module.
#[pymodule]
fn omni_dedup(module: &Bound<'_, PyModule>) -> PyResult<()> {
    module.add_function(wrap_pyfunction!(jaro_winkler, module)?)?;
    module.add_function(wrap_pyfunction!(similarity, module)?)?;
    module.add_function(wrap_pyfunction!(pairs, module)?)?;
    module.add_function(wrap_pyfunction!(pairs_within, module)?)?;
    Ok(())
}
