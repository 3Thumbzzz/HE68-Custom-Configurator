# HE68 Pro configurator 

The ATOM HE68 PRO by Fantech is a really good and amazing keyboard for a budget, Although the configurator is not unleashed to it's full potential.

This started out because I found out that using FN + CTRL to switch to the F keys is really annoying and time consuming, So I started to patch their configurator to unlock the features, Like the FN Layer.

I don't know if i will be able to unlock more features, But the time will come.

## Files and rights

The bundled application is proprietary vendor code and remains the property of
its respective owners. This project is unofficial and makes no claim to that
code's copyright. Confirm redistribution permission before publishing the bundled
site. No license granting rights to vendor code is supplied here.

`tools/build_pages.py` documents the path, routing and privacy changes applied
to the separate local archive. It expects `../he68pro-offline/site` when building
a fresh copy; the generated docs/ directory is standalone for hosting.

For a local preview, serve this repository with `python3 -m http.server 8769`
and open `http://127.0.0.1:8769/docs/`. Direct file:// opening is unsupported.

## Desktop app (exe)

`dist/HE68-Configurator.exe` bundles `docs/` with a small launcher
(`launcher/he68_launcher.py`). It serves the site on `http://127.0.0.1:47268/`
and opens it in a dedicated Microsoft Edge (or Chrome) app window, because
WebHID needs a Chromium browser. Saved profiles persist in
`%LOCALAPPDATA%\HE68Configurator`. Closing the window stops the launcher.

Build it with `py -3 tools/build_exe.py` (PyInstaller and Pillow are installed
on demand).

### Updating

The exe shows an **Update** button in the bottom-right corner. It checks the
latest GitHub release. If a newer version exists, it downloads
`HE68-Configurator.exe`, closes, swaps the file, and reopens. Version 1.0.0 has
no updater, so get 1.1.0 from the Releases page once by hand.

To publish a release:

1. Bump `APP_VERSION` in `launcher/he68_launcher.py`.
2. Run `py -3 tools/build_exe.py`.
3. Create a GitHub release tagged `vX.Y.Z`. Attach `dist/HE68-Configurator.exe`
   (keep that exact file name).

Update steps are logged to `%LOCALAPPDATA%\HE68Configurator\launcher.log`.

## Functional lighting

Lighting → **Functional** keeps all keys dark. While Fn is held, the number row
lights up (F1–F12 on the Fn layer). Caps lights while Caps Lock is on. The color
picker sets the highlight color.

The keyboard firmware has no Fn-aware effect, so the app drives this mode. It
puts the board in custom per-key mode, watches Fn through the keyboard's
key-travel stream, and rewrites the color map when Fn or Caps Lock changes.
It works only while the app is open (minimized is fine). It pauses on the
Performance, Key test and Settings pages. Picking any other effect turns it off
and restores your own custom per-key colors.

If Fn isn't detected, run
`localStorage.setItem('he68-functional-lighting', JSON.stringify({...JSON.parse(localStorage.getItem('he68-functional-lighting')||'{}'), detect:'poll'}))`
in DevTools to switch to polling, then reload.
