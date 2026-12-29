# Changelog

## 0.7.0

- **Manjaro and Arch Linux:** every release now has a `pacman` package, with the same files as the `.deb`.
- Messages that suggest an optional package name it for the distribution in use.

## 0.6.0

- **AI assistant** in "Not printing?" (optional, with your own OpenRouter key or any OpenAI-compatible service,
  local models included): checks the printer, fixes what it can, prints a test label, asks what came out and
  concludes, in the language you write in. Its limits are enforced by the service, and the text of the labels is masked.
- `settings.json` is readable only by its user.

## 0.5.0

- **"Not printing?" page** in the viewer: automatic checks of a printer with buttons to fix what can be fixed
  from there, a test label with advice depending on what came out, and a report to copy.
- **`zebra-print-bridge-ctl mcp`:** MCP server so an AI assistant can diagnose a printer. Optional; the text of
  the labels is masked.
- `diagnose` lists the latest jobs (without their content), and no longer reports a working network printer as
  unreachable when the service holds its only connection.
- Virtual printers leave pause mode with `~PS` and stop asking for calibration with `~JC`.

## 0.4.0 — first public release

- **Browser Print protocol:** `/default`, `/available`, `/config`, `/write` (`send`, `sendFile`, `sendUrl`),
  `/read`, `/convert` (images and PDF to ZPL: print, return, store), CORS and Chrome's private network preflight.
- **Printers:** USB (`usblp`), network (TCP 9100, mDNS discovery), raw CUPS queues and virtual printers
  that answer `~HQES`, `~HI` and SGD `getvar` with the status you choose.
- **Website approval** like Browser Print, with pre-approved `allowed_origins`.
- **Viewer** at `http://127.0.0.1:9100/ui` in English, Spanish, Brazilian Portuguese, French and German:
  live printer status and SGD details, every job with the printer's answer, encoding warnings, ZPL editor,
  optional Labelary preview, test label, settings page.
- **Configuration** in `/etc/zebra-print-bridge/config.json` (organization) and
  `~/.config/zebra-print-bridge/config.json` (user), checked at startup with readable errors.
- **Desktop:** `zebra-print-bridge-ctl open|start|stop|status|autostart|diagnose`, top-bar icon, application
  menu entry, per-user start at login.
- **`zebra-print-bridge-ctl diagnose`:** what the bridge sees and why a printer may not work.
- **Packaging:** `.deb` (systemd user service, udev rule) and wheel; `install.sh` for source installs.
