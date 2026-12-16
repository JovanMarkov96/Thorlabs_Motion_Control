# Screenshot Capture Tools

Automated scripts for capturing GUI screenshots for documentation.

## Scripts

### `capture_screenshots.py`
Full automated capture session - discovers devices, opens GUI, captures all major views.

```bash
cd tools/screenshot_capture
python capture_screenshots.py
```

### `capture_testing_screenshots.py`
Runs actual tests on connected devices and captures the testing tabs with real test results.

```bash
python capture_testing_screenshots.py
```

**Note:** This takes several minutes as it runs the full test suite on each device.

### `capture_kim101_config.py`
Captures the KIM101 configuration dialog with the channel dropdown properly expanded.

```bash
python capture_kim101_config.py
```

## Output

All screenshots are saved to:
```
~/.config/thorlabs-motion-control/screenshots/
```

## Requirements

- PyQt5
- Connected Thorlabs devices (KDC101, KBD101, TDC001, KIM101)
- GUI must be functional

Install the GUI extra first. Captures may contain hardware identifiers and must stay local.
