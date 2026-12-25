# Low-cost multimodal wildlife monitoring node – capture scripts

Capture scripts for a battery-powered wildlife monitoring node built from two Raspberry Pi computers:

| Unit | Board | Sensors | Scripts |
|---|---|---|---|
| Unit 1 | Raspberry Pi 3 Model B+ | Arducam day/night USB camera (OV2710, 850 nm IR LEDs), Waveshare thermal camera (Meridian MI48, 80 × 62) | `rgb_capture*.py`, `thermal_capture*.py` |
| Unit 2 | Raspberry Pi 4 Model B | Arducam ToF camera (240 × 180, CSI) | `tof_capture*.py` |

These scripts accompany the paper *Low-Cost Multimodal Field Instrument for Wildlife Monitoring – Sensors, Power and Timing* (Lotlikar & Sharma, ICSCIS 2027).

## Folders

- `capture/original/` – scripts used for the field recordings (February–May 2025). `rgb_capture.py` was later edited (November 2026) and contains unused audio settings and imports (`sounddevice`, `soundfile`); install those packages or delete the unused lines to run it. The original scripts read one frame per second from each sensor's queue, so saved frames can be several seconds old (stale frames; see the paper, Section 4.2).
- `capture/revised/` – revised scripts (version 2), tested in the laboratory in November 2026. A background thread reads each sensor continuously and keeps only the newest frame; a separate loop saves that frame on a fixed 1 s schedule. Each clip gets a `<clip>_frames.csv` file with every frame's capture time, its age when saved, a frame counter and whether the system clock was NTP-synchronised. The header of each script lists all changes from the original.

## Per-frame timing file (revised scripts)

Each clip has a `<clip>_frames.csv` with one row per saved frame:

| Column | Meaning |
|---|---|
| `frame` | Frame number in the clip (0–9) |
| `unix_time`, `iso_time` | System-clock time at which the frame was received from the sensor |
| `age_s` | How old the frame was when saved (s) |
| `camera_frame_no` / `camera_frame_counter` / `frame_no` | Counter of frames received (RGB, ToF) or the camera's own frame counter (thermal) |
| `repeat` | 1 if the same frame was saved twice (sensor delivered no new frame in time) |
| `ntp_synced` | Clock synchronisation state (`yes`/`no`/`unknown`), checked when the clip starts |

## Settings (revised scripts)

| Setting | RGB | Thermal | ToF |
|---|---|---|---|
| Frames saved per second (`FPS_SAVE`) | 1 | 1 | 1 |
| Frames per clip (`FRAMES_PER_CLIP`) | 10 (10 s clips) | 10 | 10 |
| Sensor stream rate | camera default (MJPG, 640 × 480) | `STREAM_FPS = 4` | camera default |
| Stall timeout (`STALL_SECONDS`) | 3 s | 5 s | 5 s |
| Other | – | `SAVE_FLIPPED = False` (keeps 2025 data orientation) | range mode read from the camera |

## Output

Files are named by the capture time of the first frame in the clip, `dd-mm-YYYY_HH-MM-SS`. Data go to `/media/myUSB/<sensor>/` if a USB drive is mounted there, otherwise to a folder in the user's home directory.

- RGB: `video/<clip>.mp4` (10 frames, 1 fps) and `video/<clip>_frames.csv`
- Thermal: `data/<clip>.pickle` (one 80 × 62 frame of 4,960 values per `pickle.dump`), `data/<clip>.txt` (min, max, mid per frame), `data/<clip>_frames.csv`, `video/<clip>/<n>.jpg` previews
- ToF: `data/<clip>.pickle` (depth) and `data/<clip>_confidence.pickle` (one 240 × 180 frame per `pickle.dump`), `data/<clip>_frames.csv`, `video/<clip>/<n>.jpg` previews

The RGB and ToF scripts also write a heartbeat file (`Y`/`N`) that shows whether recording is running.

## Requirements

- Raspberry Pi OS, Python 3
- `opencv-python`, `numpy`
- Thermal: `pyserial` and Meridian Innovation's `senxor` Python package for the MI48
- ToF: Arducam's `ArducamDepthCamera` Python SDK

## Before use

- Change the home-directory paths and heartbeat file paths at the top of each script (they contain the original user name).
- The Raspberry Pi has no battery-backed real-time clock. Without network access, the clock is wrong after every power loss, and the error persists. Fit an RTC module or GPS receiver to each unit for unattended deployments; until then, use the `ntp_synced` column in `_frames.csv` to identify affected frames.
- The thermal camera's events trail RGB by about 1 s (internal filter); subtract this when aligning streams.

## Known issues (revised scripts, left as tested)

- If saving falls more than 1 s behind (for example, a slow drive), the next frames are saved back to back until the schedule catches up; such frames are marked by `repeat`.
- Thermal JPG previews are made after converting temperatures to whole degrees, so they are coarse; the saved `.pickle` data are not affected.
- ToF JPG previews wrap for depths beyond the range setting; the saved depth data are not affected.
- The ToF range mode is read from the camera but not written to `_frames.csv`; record it separately.
- With `SAVE_FLIPPED = False`, thermal data are mirrored left–right relative to the RGB and ToF images.

## Running

Run each script on its unit, for example `python3 capture/revised/rgb_capture_v2.py`. For unattended use, start the scripts at boot (for example as systemd services) so that they restart after a power loss.

## Licence and third-party code

`thermal_capture*.py` is based on the Meridian Innovation MI48 example code (© Meridian Innovation Ltd., Hong Kong, 2020); its original notice is kept in the file. Check Meridian's licence terms before redistributing that file. [Add your chosen licence for the remaining code here.]

## Citation

If you use these scripts, please cite the paper above. [Add the DOI once published.]
