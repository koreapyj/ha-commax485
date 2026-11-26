from __future__ import annotations

DOMAIN = "commax485"

CONF_DEVICES = "devices"
CONF_POLL = "poll"

BAUDRATE = 9600

# The wallpad polls on a fixed grid of roughly 96 ms slots and never adapts
# to collisions, so an exchange we start (up to about 80 ms including the
# device's ack) has to fit in a gap. A frame opens a transmit window once
# the median time until the next frame reaches WINDOW_MIN_GAP seconds.
# Typical gaps: 0.048 after an answered poll, 0.095 after an unanswered one,
# 0.143 after the last thermostat reply. Raise to 0.12 to use only the
# widest window if commands need many retries.
WINDOW_MIN_GAP = 0.075
WINDOW_SAMPLES = 9
WINDOW_MIN_SAMPLES = 3
WINDOW_MAX_GAP = 0.4

ACK_TIMEOUT = 0.096
MAX_ATTEMPTS = 10
FALLBACK_AFTER = 4.5
SILENT_BUS_AFTER = 1.0
QUEUE_LIMIT = 32
TICK_INTERVAL = 0.05
# Slightly under one wallpad polling cycle, so each of our own polls goes
# out about once per cycle.
POLL_INTERVAL = 3.5

# About three polling cycles of 3.8 s, so two missed replies are tolerated.
AVAILABILITY_TIMEOUT = 12.0
AVAILABILITY_CHECK_INTERVAL = 1.0
RECONNECT_UNAVAILABLE_RATIO = 0.7
RECONNECT_MIN_INTERVAL = 60.0
RECONNECT_DELAY = 30.0

CLIMATE_MIN_TEMP = 5
CLIMATE_MAX_TEMP = 40
