# Commax RS485

A Home Assistant custom integration for the RS485 bus of a Commax wallpad. It reads device state from the bus and sends commands to it over a serial port.

## Supported devices

Any device seen answering on the bus is added automatically.

| Device | Entities |
|---|---|
| Light | Light (on/off) |
| Floor-heating thermostat | Climate (heat/off, away preset, 5–40 °C), room temperature sensor |
| Ventilator (heat-recovery unit) | Fan (3 speeds; auto, manual, sleep, bypass and heat presets) |
| Standby-power outlet | Switch, cutoff mode (auto/manual), cutoff threshold (W), power sensor |

## Requirements

- Home Assistant 2026.10 or newer
- An RS485 serial port that Home Assistant can access (for example a USB-RS485 adapter), 9600 8N1
- No other program using the same port at the same time

## Installation

### HACS

1. In HACS, open the menu in the top right, choose **Custom repositories**, and add this repository's URL with the type **Integration**.
2. Download "Commax RS485" and restart Home Assistant.

### Manual

Copy the `custom_components/commax485` folder into `custom_components/` in your Home Assistant configuration directory, then restart.

## Setup

Go to **Settings → Devices & services → Add integration**, choose "Commax RS485" and select the serial port. The entry is created once Commax traffic is seen on the port, and devices appear within a minute or two.

### Devices the wallpad does not poll

Some installations have devices that are wired to the bus but that the wallpad never asks for their state, so they do not show up. Open **Configure** on the integration and enter their device numbers per type; the integration then polls them itself, about once per round, and they are added like any other device.

## How it works

The wallpad is the only master on the bus and polls every device in turn; a full round takes a few seconds. This integration learns device state by listening to the replies to those polls.

The wallpad does not detect collisions and keeps polling on a fixed schedule, so commands are sent only when the bus stays quiet for long enough. Those moments are learned by watching the traffic, which takes about 12 seconds after startup. The silence after a poll that no device answers is one example. Each command is retried up to 10 times until the device acknowledges it.

Entities are shown as unavailable while the serial port is closed, and after it is opened until the device is first heard.

## Troubleshooting

- If commands fail often, use **Download diagnostics** on the integration and look at `retries` and `commands_failed` under `stats`, and at `transmit_windows_ms`.
- For detailed logs, add this to `configuration.yaml`:

  ```yaml
  logger:
    logs:
      custom_components.commax485: debug
  ```

## License

Copyright (C) 2026 Yoonji Park <koreapyj@dcmys.kr>

This program is free software: you can redistribute it and/or modify it under the terms of the GNU Affero General Public License as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the [GNU Affero General Public License](LICENSE) for more details.
