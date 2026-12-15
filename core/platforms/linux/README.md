# Linux desktop adapter — simulation host for this batch

This host (Linux, this machine) runs two daemon processes simulating two
devices for OFF-1..OFF-10. That proves queue/resume/recovery logic and the
LAN-segment behaviour inside an isolated network namespace (OFF-5), but it
is not a shipped desktop app: no GUI, no OS-keystore integration yet
(device keys are `0600` files in the device data dir — see
docs/IMPLEMENTATION_STATUS.md), no Wi-Fi Direct/BLE hardware paths.
