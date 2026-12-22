"""Install or update the dashboard: files and boot service on the Pi, first push, Windows scheduled task here.
Safe to run again. install.py --task-only registers just the task (disabled). --config FILE as in collector.py."""
import io, json, os, sys, tarfile
import collector as c

TASK = "Pi e-ink dashboard"
PS = r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe"
REG = r"""
$ErrorActionPreference='Stop'
$a = New-ScheduledTaskAction -Execute '%s' -Argument '"%s" --config "%s"' -WorkingDirectory '%s'
$t = New-ScheduledTaskTrigger -Once -At (Get-Date).Date -RepetitionInterval (New-TimeSpan -Minutes 10)
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -Priority 5 -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName '%s' -Action $a -Trigger $t -Settings $s -Description 'Pushes dashboard data to the Pi e-ink display. See README.md in the working folder' -Force | Out-Null
%s-ScheduledTask -TaskName '%s' | Out-Null
"""
def task(enable):
    if os.name != "nt":
        print(f"not Windows: add this to cron yourself:\n*/10 * * * * {sys.executable} {os.path.join(c.HERE, 'collector.py')} --config {c.CONFIG}")
        return
    pythonw = c.CFG.get("task_python") or os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    paths = [p.replace("'", "''") for p in (pythonw, os.path.join(c.HERE, "collector.py"), c.CONFIG, c.HERE)]
    c.run([PS, "-NoProfile", "-NonInteractive", "-Command",
           REG % (*paths, TASK, "Enable" if enable else "Disable", TASK)], 60)
    print("scheduled task registered,", "enabled" if enable else "disabled")

def bundle():
    """The files for the Pi. Of the config, only its `display` part goes there."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        for n in ("dashboard.py", "qr.png", "eink-dashboard.service", "fonts"):
            t.add(os.path.join(c.HERE, "pi", n), n)
        s = json.dumps(c.CFG.get("display", {}), ensure_ascii=False).encode()
        info = tarfile.TarInfo("settings.json")
        info.size, info.mode = len(s), 0o644
        t.addfile(info, io.BytesIO(s))
    return buf.getvalue()

def main():
    c.setup()
    if "--task-only" in sys.argv: task(False); return
    print(c.run(c.ssh_pi() + [f"set -e; D={c.REMOTE}; mkdir -p $D; tar -xf - -C $D --no-same-owner; "
        "python3 -c 'import PIL'; find /opt/eink/e-Paper -name epd2in13_V4.py | grep -q .; "
        "cp $D/eink-dashboard.service /etc/systemd/system/; systemctl daemon-reload; systemctl enable eink-dashboard; echo files copied"],
        180, bundle()).strip())
    if c.main() != 0: sys.exit(f"first push failed, see {c.state('collector.log')}")
    print(c.run(c.ssh_pi() + ["systemctl restart eink-dashboard; sleep 25; systemctl is-active eink-dashboard; journalctl -u eink-dashboard -n 8 --no-pager"], 90))
    task(True)

if __name__ == "__main__": main()
