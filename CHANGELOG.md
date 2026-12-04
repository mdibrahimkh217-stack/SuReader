# Changelog

All notable changes to SuReader. The newest version is on top; the same notes appear on the
[Releases page](https://github.com/mdibrahimkh217-stack/SuReader/releases).

## Unreleased
### Changed
- **Mouse wheel, smooth scrolling:** a slow notch glides half as far as a plain notch; a long fast run (more than 32 notches with less than 0.1 s between them) switches to plain scrolling, exactly like smooth scrolling off, and glides again after the wheel rests. The values are `sm_wheel_scale`, `sm_burst_notches` and `sm_burst_gap` in `SMOOTH_DEFAULTS`.

## 2.2.0
### New
- **Invert color** option in Settings (below Dark mode): inverts the colours of the pages for night reading. The interface and your annotations keep their colours. The choice is remembered.
- **Find** button on the ribbon, next to Home (Ctrl+F still works).

### Changed
- Mouse wheel scrolling is 15% shorter, both with smooth scrolling on and off.
- File menu: **Reload** is now called **Refresh** (same as the Refresh button on the ribbon; Ctrl+R and F5 unchanged).

### Documentation
- README: the "Not implemented yet" section now lists only what is really missing; the feature details moved to "More details". New "What's new / updating" section.

## 2.1.1
### Fixed
- Saving no longer fails with "invalid key in dict" on damaged PDFs.
