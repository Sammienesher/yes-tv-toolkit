# TvOverlay API Reference

TvOverlay is an Android TV app that displays overlay notifications on top of TV content. It listens on port 5001.

## Base URL

```
http://<tv-ip>:5001
```

## Endpoints

### GET / — Status with full config
Returns device info, overlay state, notification settings, and MQTT config.

**Response example:**
```json
{
  "success": true,
  "message": "Info sent",
  "result": {
    "overlay": {
      "overlayVisibility": 0,
      "clockOverlayVisibility": 50,
      "hotCorner": "bottom_start"
    },
    "settings": {
      "deviceName": "yes parents",
      "remotePort": 5001,
      "displayDebug": false,
      "pixelShift": true
    },
    "mqtt": {
      "status": { "status": "NOT_SET" },
      "displayMqttStatusChange": false
    },
    "notifications": {
      "displayNotifications": true,
      "notificationLayoutName": "Default",
      "notificationDuration": 5,
      "displayFixedNotifications": true,
      "fixedNotificationsVisibility": -1
    },
    "status": {
      "id": -1094696701,
      "version": 10040,
      "permissionState": "GRANTED",
      "batteryOptimizationState": "SKIPPED",
      "isScreenOn": true
    }
  }
}
```

### GET /health — Health check
Returns `{"success": false, "message": "Could not find the specified value"}` on the parents' TV (seems like a bug, but works).

### POST /notify — Send notification

**Body (JSON):**
```json
{
  "title": "string",
  "message": "string",
  "duration": 8000   // ⚠️ BUG: DO NOT USE on parents' TV — causes sticky overlay
}
```

**Response:** `{"success": true, "message": "Notification received"}`

### POST /dismiss — Dismiss current notification (GET on parents' TV)
Parents' TV: use GET, POST with body returns 404.

### POST /clear — Clear all overlays (GET on parents' TV)
Same as dismiss.

## Known Issues

### ⚠️ Duration Bug (Parents' TV Only)
Sending **any value** in the `duration` field causes the overlay to stay on screen permanently. The overlay never auto-dismisses, even after changing channels or waiting.

**Workaround:** Omit `duration` entirely from the payload. The app falls back to its configured `notificationDuration` setting (default: 5 seconds).

This was confirmed via testing:
- Payload with `duration: 2000` → overlay stuck
- Payload with `duration: 8000` → overlay stuck
- Payload with `duration: 0` → overlay stuck
- Payload without duration → overlay auto-dismisses after ~5 seconds

**Not tested on home TV** — may or may not have the same bug.

## TV Inventory

| TV | IP | Device Name | App Version |
|----|----|-------------|-------------|
| Parents' | 100.110.31.103 | yes parents | 10040 |
| Home | hometv (alias for same IP?) | yes parents | Same (may be same device) |
