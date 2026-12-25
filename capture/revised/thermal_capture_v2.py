# Based on the Meridian Innovation MI48 example (C) Meridian Innovation Ltd. Hong Kong, 2020.
"""Thermal capture, version 2.

Changes from thermal_capture.py:
  1. A background thread reads the MI48 stream continuously and keeps only the
     NEWEST frame. The old script streamed 9 frames/s but read 1 frame/s, so
     frames piled up in the USB buffer and each saved frame could be seconds
     old. Now a saved frame is at most one stream frame old.
  2. STREAM_FPS lowered from 9 to 4: still fresh (<= 0.25 s old) and less work
     for the Pi. Set it back to 9 if you prefer.
  3. Every saved frame gets its own capture time in <clip>_frames.csv
     (wall-clock time, age when saved, the camera's own frame counter,
     whether the clock was NTP-synchronised).
  4. Frames are taken on a fixed 1 s schedule and each clip is named after the
     capture time of its first frame.
  5. Orientation: the old script flipped only the preview JPGs, so the saved
     data is mirrored left-right compared with RGB and ToF. The data is still
     saved unflipped (SAVE_FLIPPED = False) so it matches last season's data;
     set it to True for a new deployment if you want data and previews to match.

The .pickle (one 4960-value frame per pickle.dump), .txt (min,max,mid per
frame) and video/<clip>/<n>.jpg outputs are unchanged.
"""
import datetime
import logging
import os
import pickle
import signal
import subprocess
import sys
import threading
import time

import numpy as np
import serial

try:
    import cv2 as cv
except ImportError:
    print("Please install OpenCV (or link existing installation)")
    sys.exit(1)

from senxor.mi48 import MI48
from senxor.utils import data_to_frame
from senxor.interfaces import get_serial, USB_Interface

STREAM_FPS = 4           # camera stream rate; only the newest frame is kept
FPS_SAVE = 1             # frames saved per second
FRAMES_PER_CLIP = 10
STALL_SECONDS = 5.0      # no new frame for this long -> exit so the service restarts
SAVE_FLIPPED = False     # see note 5 above

logger = logging.getLogger(__name__)
logging.basicConfig(level=os.environ.get("LOGLEVEL", "INFO"))

mi48 = None


def signal_handler(sig, frame):
    logger.info("Exiting due to SIGINT or SIGTERM")
    if mi48 is not None:
        mi48.stop()
    sys.exit(0)


signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


def ntp_synced():
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
        return out or "unknown"
    except Exception:
        return "unknown"


class LatestThermal:
    """Reads the MI48 stream as fast as it arrives and keeps only the newest frame."""

    def __init__(self, cam):
        self.cam = cam
        self.lock = threading.Lock()
        self.data = None
        self.header = None
        self.t_wall = None
        self.t_mono = None
        self.count = 0
        self.last_ok = time.monotonic()
        self.failed = False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while True:
            try:
                data, header = self.cam.read()
            except Exception as e:
                logger.critical("Read error: %s", e)
                self.failed = True
                return
            if data is None:
                logger.critical("NONE data received instead of GFRA")
                self.failed = True
                return
            now_wall, now_mono = time.time(), time.monotonic()
            with self.lock:
                self.data, self.header = np.array(data, copy=True), header
                self.t_wall, self.t_mono = now_wall, now_mono
                self.count += 1
                self.last_ok = now_mono

    def latest(self):
        with self.lock:
            return self.data, self.header, self.t_wall, self.t_mono, self.count, self.last_ok


def main():
    global mi48
    time.sleep(10)                                   # at startup wait for 10 s (as before)
    try:
        ser = get_serial()
    except IndexError:
        try:
            ser = serial.Serial('/dev/ttyS4')
        except OSError:
            ser = serial.Serial('/dev/ttyS3')
    usb = USB_Interface(ser)
    mi48 = MI48([usb, usb])
    logger.info("Camera info: %s", mi48.get_camera_info())

    fps = int(sys.argv[1]) if len(sys.argv) == 2 else STREAM_FPS
    mi48.set_fps(fps)
    if int(mi48.fw_version[0]) >= 2:
        mi48.enable_filter(f1=True, f2=True)
        mi48.set_offset_corr(0.0)
    mi48.disable_low_netd()
    mi48.start(stream=True, with_header=True)

    try:
        subprocess.run(["touch", "/media/myUSB/record_file.txt"], check=False)
    except Exception:
        pass
    basepath = "/media/myUSB/thermal/" if os.path.exists('/media/myUSB/record_file.txt') else "/home/vivek/thermal_usb/"
    os.makedirs(basepath + "data", exist_ok=True)
    os.makedirs(basepath + "video", exist_ok=True)

    reader = LatestThermal(mi48)
    t0 = time.monotonic()
    while reader.latest()[0] is None and time.monotonic() - t0 < 10:
        time.sleep(0.1)

    next_slot = time.monotonic()
    while True:
        files = None
        last_count = -1
        try:
            for k in range(FRAMES_PER_CLIP):
                delay = next_slot - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                next_slot += 1.0 / FPS_SAVE

                data, header, t_wall, t_mono, count, last_ok = reader.latest()
                if reader.failed or data is None or time.monotonic() - last_ok > STALL_SECONDS:
                    logger.critical("Thermal stream stalled - exiting so the service restarts")
                    mi48.stop()
                    sys.exit(1)

                if files is None:
                    stamp = datetime.datetime.fromtimestamp(t_wall).strftime("%d-%m-%Y_%H-%M-%S")
                    name = basepath + "data/" + stamp
                    video_path = os.path.join(basepath + "video/", stamp)
                    os.makedirs(video_path, exist_ok=True)
                    files = (open(name + ".txt", "a"), open(name + ".pickle", "ab"), open(name + "_frames.csv", "w"))
                    files[2].write("frame,unix_time,iso_time,age_s,camera_frame_counter,repeat,ntp_synced\n")
                    synced = ntp_synced()

                img = data_to_frame(data, mi48.fpa_shape)
                to_save = np.fliplr(img).ravel() if SAVE_FLIPPED else data
                pickle.dump(to_save, files[1])
                if header is not None:
                    files[0].write(format(header['pixel_min'], ".2f") + "," + format(header['pixel_max'], ".2f") + ","
                                   + format((header['pixel_min'] + header['pixel_max']) / 2, ".2f") + "\n")
                cam_counter = header.get('frame_counter', '') if isinstance(header, dict) else ''
                age = time.monotonic() - t_mono
                iso = datetime.datetime.fromtimestamp(t_wall).isoformat(timespec="milliseconds")
                files[2].write(f"{k},{t_wall:.3f},{iso},{age:.3f},{cam_counter},{int(count == last_count)},{synced}\n")
                last_count = count

                img8u = cv.normalize(img.astype('uint8'), None, 255, 0, norm_type=cv.NORM_MINMAX, dtype=cv.CV_8U)
                cv.imwrite(video_path + "/" + str(k + 1) + ".jpg", cv.flip(img8u, 1))
        finally:
            if files is not None:
                for f in files:
                    f.close()


if __name__ == "__main__":
    main()
