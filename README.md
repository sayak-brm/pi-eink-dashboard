# Pi Zero e-ink dashboard

A small always-on dashboard for a Raspberry Pi Zero W with a Waveshare 2.13 inch e-paper display. It shows what is
waiting on you, the weather, your AI usage limits and your deadlines, one screen at a time.

| | |
|---|---|
| ![Waiting on you](docs/waiting1.png) | ![Weather](docs/weather1.png) |
| ![AI limits](docs/limits1.png) | ![Deadlines](docs/deadlines1.png) |

All screenshots use made-up data.

## How it works

1. A computer runs `collector.py` every 10 minutes. It asks each source, writes one `data.json` and pushes it to the
   Pi over ssh.
2. On the Pi, `eink-dashboard.service` runs `pi/dashboard.py`, which draws that file.

The Pi holds no credentials and makes no network calls of its own. All keys stay on the computer.

## Hardware and software

- Raspberry Pi Zero W (another Pi with the same header should work) with Wi-Fi as `wlan0` and SPI turned on.
- Waveshare 2.13 inch e-Paper HAT **V4** (250 x 122, black and white).
- On the Pi: Python 3 with Pillow, `spidev`, `gpiozero` and `lgpio`.
- The [Waveshare library](https://github.com/waveshareteam/e-Paper), installed separately. The service looks for
  `epd2in13_V4.py` anywhere under `/opt/eink/e-Paper`:
  `git clone --depth 1 https://github.com/waveshareteam/e-Paper /opt/eink/e-Paper`
- On the computer: Python 3.11 or newer and an ssh client. Only `sheet.py`, the previews and the tests need Pillow.
  The installer makes a Windows scheduled task; on other systems it prints a cron line instead (not tested there).

## Setup

1. Set up the Pi as above, and an ssh key that can log in as root without a prompt. Connect once by hand to accept
   the host key.
2. Copy `config.example.json` to `config.json` and edit it. Git ignores `config.json`.
3. Check the sources: `python collector.py --dry-run`, then look at `state/data.json`.
4. Deploy: `python install.py`. It copies the files, starts the service, pushes once and registers the task.

The config can live elsewhere: pass `--config FILE` or set `EINK_CONFIG`. The installer puts the path in the task.

## Config

Relative paths start at the config file's folder. **Leave a section out to skip that source**; a screen with no source is
left out too. API keys are never written in the config, only the paths of the files that hold them.

| Section | What it does |
|---|---|
| `state_dir` | Folder for `data.json`, the log and `FAILED.txt`. Default `state`. |
| `task_python` | Optional `pythonw.exe` for the scheduled task. Default: next to the Python that runs the installer. |
| `pi` | `host` (`user@address`) and an optional `key_file`. |
| `display` | `title` (boot screen), `utc_offset`, `tz_name` (used in the log), `hidden_accounts` (name prefixes left off the AI limits). This is the only section copied to the Pi, so run `install.py` after changing it. The offset is fixed: change it yourself for summer time. |
| `waiting` | A Markdown task list in the format of [examples/tasks.md](examples/tasks.md). `kinds` is a pattern for the Kind column, `owner` must appear in the Owner column, and rows matching `exclude` never leave the computer. `pinned` rows go first, `labels` gives short names, `replace` shortens words. |
| `weather` | `weatherunion` (local station, needs a key) and `openmeteo` (forecast, and the current weather when there is no station reading). Use coarse coordinates. The `openmeteo` time zone must match `utc_offset`. |
| `paseo` | The `paseo` command, for waiting agent prompts and stuck agents. |
| `quota` | AI limits from an OmniRoute server and from `paseo usage` on one or more hosts. See below. |
| `deadlines` | A hand-kept list of `label` and `date`. |
| `services` | Port checks. `internet` hosts are tried on port 443 and one answer is enough. |
| `backup` | A systemd timer and service pair on a server you can reach with `ssh host`. `count_from` stands in for the last run of a new timer. |

### AI limits

`quota.py` lists every OmniRoute connection plus what `paseo usage` reports. One account counts once, and Paseo's live
value wins. If several hosts report one account, the last host in the list wins. `flag_missing: false` keeps a host's
failure off the screen. Labels are provider, number and plan tier; emails, names and ids never reach the Pi.

- **Pace** is the last column: used % minus elapsed % of the window, measured when the value was read. Plus means you use it
  faster than time passes.
- **Total** is in `data.json` but not on a screen: the average per provider and window type, then the plain average of those.
  It leaves out windows with no length or reset time, old or already reset readings, and per-model limits.
- `weights` changes the weight inside a row, e.g. `{"codex/plus": 2, "openrouter": 0}`. 0 leaves it out; the default is 1.
- `plans` names the plan of an account no source reports.
- Only OmniRoute's cached GETs are used. Never call `GET /api/usage/{id}`: it can refresh login tokens.

## Screens

Each screen stays 30 seconds, and "waiting on you" comes back between the others. An alert bar at the bottom shows services
that are down, backup trouble and stuck agents.

| | |
|---|---|
| ![Boot screen](docs/splash.png) | **Boot.** Stays 5 seconds, or up to a minute while Wi-Fi joins. |
| ![No network](docs/nonetwork.png) | **No network.** Drawn once, then the panel sleeps until Wi-Fi is back. |
| ![Stale](docs/stale.png) | **Stale.** After 25 minutes without data: its age in 15 minute steps, the Pi's IP address and a QR code to this repository. |

The panel gets one full refresh, then 15 partial ones, then a full one again. The picture is turned by 180 degrees; set
`ROTATE_180 = False` in `pi/dashboard.py` if yours is upside down.

## Preview without the Pi

```
python pi/dashboard.py --png preview --data examples/data.json --settings config.example.json --now 2027-03-15T10:23 --scale 2
```

`python sheet.py` draws the pages from your last collected data on one sheet, `test-render.png` in the state folder.

## When something fails

- `state/collector.log` lists each push and each source that failed. A failed source shows as "no data".
- `state/FAILED.txt` exists while pushes fail. Windows shows one notification after 3 failures in a row.
- On the Pi: `journalctl -u eink-dashboard`.
- Pause: `Disable-ScheduledTask 'Pi e-ink dashboard'` on the computer and `systemctl disable --now eink-dashboard` on the Pi.
- Remove: `.\remove.ps1` (add `-Config FILE` if the config lives elsewhere).

## For agents: how to change the screens

You probably came here from the QR code on the stale screen. That screen means no data has arrived for 25 minutes, so first
check that the computer is on and read `state/collector.log`.

1. Work in the owner's checkout on the computer, not on the Pi: `install.py` overwrites the files there.
2. **Text, deadlines, labels, sources:** edit the owner's `config.json`. Only `display` changes need a deploy.
3. **Layout:** edit `pi/dashboard.py`. Each screen is a `page_...` function (`limit_pages` returns a list) that gets
   `data.json` and the time, and returns a 250 x 122 one-bit image. Handle `None`, which means the source failed.
4. **New screen:** add the function to `PAGES` and its `data.json` key to `KEYS`. Add the source to `collect()` in
   `collector.py`, and skip it when it is not configured.
5. Run `python -B test_quota.py` and `python -B test_collector.py`, render the preview above and **look at the images**. Check
   long text and the alert bar, which covers the bottom 17 pixels.
6. Ask the owner before you deploy with `python install.py`. It restarts the service.
7. Never commit `config.json`, `state/`, keys, or screenshots of real data. Use `examples/data.json` for screenshots.
8. If you change the QR text, run `python make_qr.py` (needs `pip install segno`) and scan the result.

Keep the refresh counts and the panel sleep as they are unless asked: too many refreshes wear the panel out.

## License

[Apache-2.0](LICENSE). The DejaVu fonts in `pi/fonts` have [their own license](pi/fonts/LICENSE_DEJAVU).
