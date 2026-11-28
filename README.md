# e-Vaskeri (Nortec) — Home Assistant Custom Integration

Monitor your building's shared Nortec **e-Vaskeri** washing machines, tumble dryers, bookings, booking calendar, account balance, and building notices directly in Home Assistant.

## Features

- **Email & password setup** via the Home Assistant UI — automatically authenticates and refreshes sessions transparently in the background.
- **Live machine monitoring** (`Location/Live5`, default every 60s):
  - Per-machine **Status** sensor (`Fri`, `Optaget`, etc.)
  - Per-machine **Remaining time** sensor (minutes)
  - Per-machine **Estimated finish** timestamp sensor
  - Per-machine **Running** binary sensor
  - Laundry room summary sensors: **Available machines**, **Available washers**, **Available dryers**, and **Any machine available** binary sensor
- **Personal bookings** (`User/Bookings5`, default every 5 min):
  - **My bookings** calendar entity
  - **Next booking** timestamp sensor & **Active bookings** count sensor
- **Building booking schedule** (`Location/Calendar5`, default every 5 min):
  - **Building booking calendar** entity showing occupied/partially booked time slots
  - **Next free slot** timestamp sensor (with remaining booking quota & upcoming free slots in attributes)
- **Account & wash history** (`User/Statement5`, default every 5 min):
  - **Account balance** monetary sensor (e.g. `DKK`) with recent wash history attributes
  - **Last wash** sensor
- **Building notices** (`User/Messages1`, default every 5 min):
  - **Latest message** sensor with full message text and recent message list in attributes
- **Options, Reauth & Reconfigure flows**, English & Danish translations, and secret-redacted diagnostics.

## Installation

### Option 1: HACS (Custom Repository)
1. Open **HACS** → **Integrations** → **⋮** → **Custom repositories**.
2. Add `https://github.com/SimeDev42/homeassistant-evaskeri` with category **Integration**.
3. Install **e-Vaskeri (Nortec)** and restart Home Assistant.

### Option 2: Manual Installation
1. Copy `custom_components/e_vaskeri` into your Home Assistant `<config>/custom_components/e_vaskeri` directory.
2. Restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for **e-Vaskeri (Nortec)**.
3. Enter your e-Vaskeri **Email** and **Password**.
4. *(Optional)* Click **Configure** on the integration entry to adjust polling intervals for live machine status (30–600s) and secondary data (60–3600s).

## Example Automation: Notify When a Washer Finishes

```yaml
automation:
  - alias: "Notify when Washing Machine 1 finishes"
    trigger:
      - platform: state
        entity_id: binary_sensor.vaskemaskine_1_running
        from: "on"
        to: "off"
    action:
      - service: notify.mobile_app_your_phone
        data:
          title: "Laundry Ready"
          message: "Vaskemaskine 1 is now free!"
```

## Development & Testing

```bash
python3 -m unittest discover -s tests -v
```
