# Android adapter — NOT IMPLEMENTED (shell)

Declared constraints (plan G-1 / proposal ب§18), binding for the future adapter:

- No unbounded background service. Long transfers use a typed foreground
  service with a persistent notification and battery-aware scheduling
  (Android 14+ FGS types); OEMs may still kill the process.
- Resume after reboot only through system-granted triggers
  (`BOOT_COMPLETED`, granted permissions, persistent SAF grants).
  Missing grants surface as Permission Denied with what is needed.
- Runtime permissions: Nearby devices / Bluetooth, notifications,
  storage via Storage Access Framework; Sharesheet intake.
- Status: NOT VERIFIED on any physical Android device/OEM in this batch.
  OFF-4 for Android remains open until a named device matrix is tested.
