# Changelog

All notable changes to this package. Versions follow [semantic versioning](https://semver.org).

## 0.1.0 (2026-12-11)

- scan, scan_with and scan_luma: the QR codes in a PNG, JPEG, WebP or GIF file, or in grey pixels, as targa-finding findings labelled link, email, phone, wifi, contact_card or text
- Image preparation as in the Rust crate targa-qr 0.1: inversion, colour channels, contrast stretch, added quiet zone, thresholds, sharpening, scaling and windows; 137 of its 144 hard images read, as in Rust
- Safety limits: a time budget per call, file size and pixel count checked on the header before decoding, the longest side searched whole, errors instead of crashes on broken files
