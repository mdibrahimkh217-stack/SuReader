# Troubleshooting

## Intermittent 25-second startup delay on Linux Mint 20 (Cinnamon) with the `gtk2` Qt theme

**Status:** a local, environment-specific problem found on one machine. It is *not* a SuReader bug, and the
fix below is deliberately **not** built into the app. Treat it as a tentative workaround, not a verified root cause.

### Symptom
- SuReader normally opens in about 1.5-3 s, but sometimes takes about 28 s (25 s extra). Sometimes 31, 42 or even
  55 s, as if the 25 s wait happened more than once.
- It is random: on the test PC roughly 3-8 starts out of 10 were slow.
- CPU use stays almost zero during the wait. Deleting SuReader's config folder, moving the PDF off its drive,
  or changing fonts makes no difference.

### Where it happens
A faulthandler dump taken during a slow start showed the main thread inside `app = QApplication(sys.argv)`,
before any SuReader window, session or thumbnail code runs. A minimal script that only creates a
`QApplication` shows the same delay, so the app code is not involved:

| Environment | Result |
|---|---|
| `QT_QPA_PLATFORMTHEME=gtk2` (Mint default) | 3 of 8 starts delayed by exactly ~25.2 s |
| `QT_QPA_PLATFORMTHEME=` (empty) | always 0.1-0.2 s |

`strace -f -r` of a slow start shows a thread opening a new connection to the D-Bus session bus
(`/run/user/<uid>/bus`), finishing authentication, and then waiting in `poll(..., 25000)` until it times out.
25 s is the default D-Bus call timeout. (The GVfs/GIO side of the stall is an inference, see below.)

### What did NOT help (10 starts each, all still had delays)
`NO_AT_BRIDGE=1`, `GTK_MODULES=`, `QT_ACCESSIBILITY=0`, `GTK_USE_PORTAL=0`, `GSETTINGS_BACKEND=memory`.

### What helped
```
GIO_USE_VFS=local
```
30 starts in a row, 0 delays (1.5-1.8 s each, one cold first start 3.7 s), **with the gtk2 theme still active**
(system colours and accent kept).
`GIO_USE_VFS=local` stops GIO from loading its GVfs modules (which talk to `gvfsd` over D-Bus). We have **not
proven** that GVfs is the real cause; we only observed that this variable removes the delay.

### Tentative fix: run SuReader with the variable
Terminal:
```
GIO_USE_VFS=local sureader
```
Per-user launcher (menu, file manager, browser "Open with"):
```
mkdir -p ~/.local/share/applications
sed 's/^Exec=sureader %f/Exec=env GIO_USE_VFS=local sureader %f/' \
    /usr/share/applications/sureader.desktop > ~/.local/share/applications/sureader.desktop
update-desktop-database ~/.local/share/applications 2>/dev/null
```
(If you made an earlier copy that contains `env -u QT_QPA_PLATFORMTHEME`, replace that line. It makes the
delay go away too, but by switching off the system theme, so the app looks like plain Qt.)

Optional: make every way of starting SuReader (terminal, browser, any `.desktop`) get the variable, without
touching other programs, by wrapping the launcher:
```
sudo mv /usr/bin/sureader /usr/bin/sureader.real
sudo tee /usr/bin/sureader >/dev/null <<'WRAP'
#!/bin/sh
export GIO_USE_VFS=local
exec /usr/bin/sureader.real "$@"
WRAP
sudo chmod +x /usr/bin/sureader
```
A package update replaces the wrapper; run it again. To undo: move `sureader.real` back to `sureader`.

### Trade-offs
`GIO_USE_VFS=local` applies only to the SuReader process. Inside it, GIO knows only local files, so
`smb://`, `sftp://`, MTP phones and `trash://` locations are not available to GTK/GIO file dialogs. Files on local
or mounted drives (including `/mnt/...` and paths under `/run/user/<uid>/gvfs/`) are opened as usual.
Setting the variable for the whole session (`~/.profile`, `/etc/environment`) also switches GVfs off for Nemo and
other programs, so it is not recommended.

### Why it is not in the code
It is likely tied to old packages (Mint 20 / Ubuntu 20.04: GLib 2.64.6, GTK2 2.24.32, Qt 5.12.8, Python 3.8.10)
and may disappear after a distribution upgrade. Setting it in the app would change behaviour for everybody,
for ever. After upgrading, start SuReader 10-20 times without the variable; if there is no delay, drop it.

### Checking whether you have the same problem
```
for i in $(seq 10); do /usr/bin/time -f "%e s" env QT_QPA_PLATFORMTHEME=gtk2 sureader; done   # close each window
for i in $(seq 10); do /usr/bin/time -f "%e s" env GIO_USE_VFS=local QT_QPA_PLATFORMTHEME=gtk2 sureader; done
```
Delays of about 28 s (or 3 s normally) in the first loop only point to this issue. To look closer:
```
QT_QPA_PLATFORMTHEME=gtk2 strace -f -r -s 512 -o ~/strace.log sureader
awk '$2+0 > 10 {print NR": "$0}' ~/strace.log | head   # lines with a >10 s gap, then read the lines before
```
If the variable does not help you, please open an issue with your distribution, `apt policy libglib2.0-0
libgtk2.0-0` output and the lines around the gap.
