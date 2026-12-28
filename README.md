# Word and Site Guard for Kali

A standalone Python desktop app that sets up a locally generated,
toolbar-button-free browser guard in your regular Brave profile. It does not
modify the existing `block/` project.

## Requirements

- Python 3
- Tkinter (`python3-tk` on Kali, if `import tkinter` fails)
- Brave

## One-time setup

Run this from a terminal:

```bash
bash /home/test/personal/word-site-guard-kali/install.sh
```

The installer registers a per-user background service and one desktop-menu
entry. It does not need `sudo`. It expects a systemd user session and Tkinter
to be installed. Open **Word and Site Guard**, click **Set up normal Brave**,
then complete the one-time **Developer mode → Load unpacked** step using the
folder shown by the app. This adds the extension to your existing Brave profile
without replacing your browser data or other extensions.

The installed app code lives under `~/.local/lib/word-site-guard-kali/`.
Its settings and extension files are stored under:

```text
~/.local/share/word-site-guard-kali/
```

The browser extension has no toolbar popup or button. Manage terms in the
Python app. New list changes are synchronized to open pages within about one
minute; each newly loaded page fetches the latest list before it is revealed.
The extension blocks matching text as it is typed or pasted in webpage fields,
checks search form submissions, and blocks address-bar searches when the
submitted search URL contains the term. It cannot inspect or stop text while
it is being typed into Brave's built-in address bar.
When a page is blocked, the extension shows a brief, supportive pause screen;
it does not display the matched term or the page's content.
The background user service starts at login, independently of the Python
settings window, and keeps the local list endpoint available.

## Removal delay

Adding a term blocks it immediately. Removing a term requires scheduling a
request and confirming it on the displayed calendar date, seven days later.
If that date is missed, the next confirmation date is scheduled after a
14-day wait; subsequent missed dates increase the wait by seven days (21, 28,
and so on). A pending request can be cancelled at any time. Until removal is
confirmed, the term remains blocked.

This is a deliberate self-control delay, not tamper-proof security: the device
owner can still stop the user service, disable the extension, use another
browser/profile, or edit the app's local files.

## Uninstall

```bash
bash /home/test/personal/word-site-guard-kali/uninstall.sh
```

Uninstalling preserves the block list and generated extension files. The
uninstaller tells you where they are stored if you later decide to remove them.

## Page scanning and limits

The extension blocks matching HTTP/HTTPS URLs before navigation when the
browser has the corresponding rules installed. For page text, it hides each supported page at document start, fetches the
current block list while the page loads, scans the title and document text,
and reveals it only if the scan passes. It also prevents matching terms being
typed or pasted into webpage fields and blocks matching search form submits.

This scans **after download and page scripts may already have run**, but before
the page is made visible. It is not a network proxy or a system-wide keyboard
filter. Images, video, text added after the scan, and browser-protected pages
are not scanned. Sites and scripts can run while the page is hidden. The guard
applies only to the Brave profile where the extension is installed; other
browsers and Kali applications are not covered. Brave requires the one-time
manual **Load unpacked** step because browser extensions cannot be silently
installed this way.

The extension contacts only a loopback HTTP endpoint on `127.0.0.1:38493` to
fetch the local list. The endpoint binds to loopback and has no list-editing
route. The list is stored locally in the app state file and extension storage.

## Tests

Run the standard-library tests with:

```bash
python3 -m unittest discover -s word-site-guard-kali/tests -v
```
