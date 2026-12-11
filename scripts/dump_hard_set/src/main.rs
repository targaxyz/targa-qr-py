//! Dumps the hard image set of targa-qr-rs (tests/common/mod.rs), and whether
//! the Rust crate reads each image with a 3 s budget.
#[path = "../../../../targa-qr-rs/tests/common/mod.rs"]
mod common;

use std::time::Duration;

fn main() {
    let folder = std::env::args().nth(1).unwrap_or_else(|| "hard_set".into());
    let out = std::path::Path::new(&folder);
    std::fs::create_dir_all(out).unwrap();
    let patient = targa_qr::Options::new().time_budget(Duration::from_secs(3));
    let mut index = Vec::new();
    for (i, case) in common::hard_set().iter().enumerate() {
        let file = format!("{i:03}.img");
        std::fs::write(out.join(&file), &case.bytes).unwrap();
        let report = targa_qr::scan_with(&case.bytes, &patient).unwrap();
        let texts: Vec<String> = report.codes.iter().map(|c| c.text.clone()).collect();
        let read = case.expect.iter().all(|e| texts.contains(e));
        index.push(serde_json::json!({
            "file": file, "family": case.family, "name": case.name,
            "expect": case.expect, "rust_read": read,
        }));
    }
    std::fs::write(out.join("index.json"), serde_json::to_string_pretty(&index).unwrap()).unwrap();
}
