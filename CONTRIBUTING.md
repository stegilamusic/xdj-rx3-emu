# Taking part

Thank you for wanting to help. English or Italian, as you prefer.

## What must never be here

Not in an issue, a pull request, a screenshot or a log:

- the firmware, any file taken out of it, or a link to a copy of it
- the key, whole or in part. The [README](README.md#firmware-and-key) says how each person gets their own
- music you do not have the rights to

Issues that ask for them are closed, and files are removed.

## Reporting a problem

Use the [bug report form](https://github.com/stegilamusic/xdj-rx3-emu/issues/new?template=bug.yml). The *Firmware log*, in the toolbar, often says what
happened. Read it before you post it: it can contain the names of your tracks and folders.

## Changing the code

[docs/architecture.md](docs/architecture.md) explains the parts and how to build them. The firmware is not needed for the build or the tests:

```
pip install cryptography pillow
python3 -m unittest tests.test_provision -v           # the first start, with a made-up update file
sudo python3 -m unittest tests.test_usb -v            # writing to USB drives; Linux, needs overlayfs
```

GitHub runs both on every pull request, and builds the engine and the installers for Windows and Linux.

- Keep a pull request to one subject, and say what you tried it on: system, browser, sound card.
- Anything that writes to a USB drive needs a test. People's cue points are on those drives.
- A comment says why, not what.

## Adding a language

All the text of the interface is in [`bridge/i18n.js`](bridge/i18n.js): one block for each language, with the English sentence as the key. Copy the
`it` block, translate the right-hand side, and open the console with `?lang=` and your code to see it. The names printed on the console are not
translated, because they are not on the real one.
