# For agents: how to change the screens

You probably came here from the QR code on the stale screen. That screen means no data has arrived for 25 minutes, so first
check that the computer is on and read `state/collector.log`.

1. Work in the owner's checkout on the computer, not on the Pi: `install.py` overwrites the files there.
2. **Text, deadlines, labels, sources:** edit the owner's `config.json`. Only `display` changes need a deploy.
3. **Layout:** edit `pi/dashboard.py`. Each screen is a `page_...` function (`limit_pages` returns a list) that gets
   `data.json` and the time, and returns a 250 x 122 one-bit image. Handle `None`, which means the source failed.
4. **New screen:** add the function to `PAGES` and its `data.json` key to `KEYS`. Add the source to `collect()` in
   `collector.py`, and skip it when it is not configured.
5. Run `python -B test_quota.py` and `python -B test_collector.py`, render a preview (see [README](README.md#preview-without-the-pi)) and **look at the images**. Check
   long text and the alert bar, which covers the bottom 17 pixels.
6. Ask the owner before you deploy with `python install.py`. It restarts the service.
7. Never commit `config.json`, `state/`, keys, or screenshots of real data. Use `examples/data.json` for screenshots.
8. If you change the QR text, run `python make_qr.py` (needs `pip install segno`) and scan the result.

Keep the refresh counts and the panel sleep as they are unless asked: too many refreshes wear the panel out.
