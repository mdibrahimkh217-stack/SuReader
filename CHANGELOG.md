# Changelog

All notable changes to SuReader. The newest version is on top; the same notes appear on the
[Releases page](https://github.com/mdibrahimkh217-stack/SuReader/releases).

## 2.3.0
### Improved
- **One memory limit for the whole app.** All open documents together now never use more than a quarter of the memory that is free, no matter how many tabs are open, how big the documents are or how far you zoom in. Tabs in the background keep only a small part (about 5 %); the tab you are reading gets the rest. When memory is free and only a light document is open, SuReader prepares more pages ahead so scrolling back is instant. When another program needs memory (a browser, for example), SuReader gives its pages back at once. Only the pages on the screen are always kept. There is no setting for this.

- **Zooming in far can no longer freeze the computer.** Drawing one page needs about three times the size of the finished picture for a moment. SuReader now checks the free memory right before drawing and never lets one page take more than a quarter of it. If a page would need more (a very big zoom on a computer with little free memory), it is drawn less sharp instead, with a short note on the screen, and becomes sharp again when memory is free. Pages that are not on screen are not prepared ahead in that case.

### Fixed
- **Pages you had already seen stayed in memory.** SuReader forgot a page's sharp picture when you moved away from it, but a second copy of the picture was never released, so the memory used was higher than intended. Both copies are now released together.

## 2.2.2
### Improved
- **Mouse wheel scrolling now follows how fast you turn the wheel.**
  - **Turn it slowly** (reading): each click glides a short, gentle way, easy on the eyes.
  - **Turn it faster:** each click goes further and the glide gets shorter, up to the same distance as with smooth scrolling off, so you can cross a long book quickly.
  - **No sudden switch.** Version 2.2.1 changed style after a fixed number of clicks or a 0.1 s pause, so the same movement of the hand could land on a different page from one try to the next. The change from gentle to fast is now gradual, so the same movement gives the same result.
  - **It learns your hand.** What counts as "fast" adjusts to the way you turn the wheel, so a new mouse, a free-spinning wheel or a different person settles in within a few spins.
  - Touchpads, the keyboard and smooth scrolling switched off are unchanged. For tinkerers, the values are the `sm_rate_*` and `sm_wheel_scale` entries in `SMOOTH_DEFAULTS` in `sureader.py`.

## 2.2.1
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
