# Changelog

All notable changes to SuReader. The newest version is on top; the same notes appear on the
[Releases page](https://github.com/mdibrahimkh217-stack/SuReader/releases).

## 2.7.0
### Added
- **Settings > Tab view**: List view, or Dynamic thumbnail view (3 x 3 live pages).
- Drag a tab inside the Tabs list to reorder it; drop it outside the list to open it in a new window.

### Fixed
- Saving on NTFS / exFAT drives no longer leaves `.fuse_hidden` files behind.
- The Tabs list no longer has an empty strip on the right with 20 tabs or fewer.

## 2.6.2
### Improved
- **Invert color also inverts the thumbnails.** With Settings > Invert color ticked, the pictures in the Thumbnails panel and the bookmark thumbnails are now inverted like the pages, so there are no bright white pictures beside a dark page. Unticking it brings the normal colours back at once. The book covers on the Home page keep their normal colours.

### Fixed
- **Zoom buttons:** + and − could differ in size and look out of line, and some themes did not join them into one group. Both now have exactly the same size as the rotate buttons (↺ ↻).
- **Toolbar with Kvantum themes:** the zoom buttons and the rotate buttons are two separate groups instead of being merged.
- **Smooth scrolling with the mouse wheel** did nothing on some systems with Qt 6 on X11 (for example Xubuntu 26), because the wheel was taken for a touchpad.

## 2.6.0
### Docs
- New `docs/TROUBLESHOOTING.md`: a tentative workaround for an occasional 25 s startup delay seen on Linux Mint 20 with the gtk2 Qt theme (not a SuReader bug, not built into the app).

### New
- **A text box can be turned itself.** While you type in a text box, the bar above it has two new buttons, ↺ and ↻. Each press turns the box by 90° (it is shown turned on the page, like a note written along the margin) and finishes typing. Double-click a turned box to change its text: the typing box is upright, and the box is turned again when you are done. The turn is saved inside the PDF as part of the box, so other PDF readers show it the same way, and it is one undo step ("Turn text box").
- **Text boxes on a turned page.** A new text box on a turned page looks upright to you, whatever the turn of the page, and it can be edited again later. If you turn the page afterwards, the boxes turn with it.

## 2.5.0
### New
- **Rotate a page.** Two arrow buttons (↺ left, ↻ right) sit next to the zoom buttons, and **View > Rotate left / Rotate right** do the same (Ctrl+Shift+− and Ctrl+Shift++). They turn the page you are looking at by 90° each time. The turn is written into the PDF, so it stays when you open the file again, it is an undoable step like an annotation (Edit > Undo), and the file counts as changed: closing it asks whether to save. Text selection, search, highlights, notes and drawing all work on a turned page. Text boxes cannot be added or edited on a turned page yet.

### Fixed
- Selecting and searching text on pages that were already rotated in the PDF (for example scans of landscape pages) now works with the undo history on.

## 2.4.0
### Improved
- **The Tabs list works with many tabs.** It still shows 60 tabs at once in three columns, and now it has a strip at the bottom: **Previous page**, **Close all** and **Next page**, with the page number (for example page 1/2). Turning the mouse wheel over the list moves one page for each click. Every line has its own **✕** button on the left, so you can close a tab right from the list; the list stays open and updates. **Close all** asks first, and a document with unsaved changes asks what to do with them before it is closed.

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
