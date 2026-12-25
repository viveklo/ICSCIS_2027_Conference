"""ToF capture, version 2.

Changes from tof_capture.py:
  1. A background thread requests frames from the Arducam continuously and
     keeps only the NEWEST depth/confidence pair (copied before the frame is
     released). The old script took one frame per second from the SDK queue,
     which can return an older, queued frame.
  2. Every saved frame gets its own capture time in <clip>_frames.csv
     (wall-clock time, age when saved, frame number, whether the clock was
     NTP-synchronised).
  3. Frames are taken on a fixed 1 s schedule and each clip is named after the
     capture time of its first frame.
  4. If no frame arrives for a few seconds the clip is closed and the camera is
     reopened (instead of looping forever on a dead camera).

The .pickle / _confidence.pickle outputs (one frame per pickle.dump), the
video/<clip>/<n>.jpg previews and the heartbeat /home/vivek/tof_csi/tofrecord.txt
(Y/N) are unchanged.
"""
import datetime
import os
import pickle
import re
import subprocess
import threading
import time

import cv2
import numpy as np
import ArducamDepthCamera as ac

FPS_SAVE = 1
FRAMES_PER_CLIP = 10
STALL_SECONDS = 5.0
HEARTBEAT = "/home/vivek/tof_csi/tofrecord.txt"


def heartbeat(state):
    try:
        with open(HEARTBEAT, "w") as f:
            f.write(state + "\n")
    except Exception:
        pass


def ntp_synced():
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def find_camera_index():
    try:
        out = subprocess.run(['v4l2-ctl', '--list-devices'], stdout=subprocess.PIPE,
                             timeout=5).stdout.decode('utf-8')
    except Exception:
        return 2
    start = out.find("csi")
    if start == -1:
        return 2
    m = re.search(r"/dev/video(\d+)", out[start:])
    return int(m.group(1)) if m else 2


class LatestDepth:
    """Requests frames as fast as the camera delivers and keeps only the newest pair."""

    def __init__(self, cam):
        self.cam = cam
        self.lock = threading.Lock()
        self.depth = None
        self.conf = None
        self.t_wall = None
        self.t_mono = None
        self.count = 0
        self.last_ok = time.monotonic()
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while self.running:
            frame = self.cam.requestFrame(2000)
            if frame is None:
                continue
            if isinstance(frame, ac.DepthData):
                depth = np.array(frame.depth_data, copy=True)
                conf = np.array(frame.confidence_data, copy=True)
                now_wall, now_mono = time.time(), time.monotonic()
                with self.lock:
                    self.depth, self.conf = depth, conf
                    self.t_wall, self.t_mono = now_wall, now_mono
                    self.count += 1
                    self.last_ok = now_mono
            self.cam.releaseFrame(frame)

    def latest(self):
        with self.lock:
            return self.depth, self.conf, self.t_wall, self.t_mono, self.count, self.last_ok

    def stop(self):
        self.running = False
        self.thread.join(timeout=3)


def base_path():
    try:
        subprocess.run(["touch", "/media/myUSB/record_file.txt"], check=False)
    except Exception:
        pass
    if os.path.exists('/media/myUSB/record_file.txt'):
        return "/media/myUSB/tof/"
    return "/home/vivek/tof_csi/"


def record(reader, basepath, r):
    """Record clips until the camera stalls."""
    os.makedirs(basepath + "data", exist_ok=True)
    os.makedirs(basepath + "video", exist_ok=True)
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

                depth, conf, t_wall, t_mono, count, last_ok = reader.latest()
                if depth is None or time.monotonic() - last_ok > STALL_SECONDS:
                    print("ToF stalled - reopening camera")
                    return

                if files is None:
                    stamp = datetime.datetime.fromtimestamp(t_wall).strftime("%d-%m-%Y_%H-%M-%S")
                    name = basepath + "data/" + stamp
                    video_path = os.path.join(basepath + "video/", stamp)
                    os.makedirs(video_path, exist_ok=True)
                    files = (open(name + ".pickle", "ab"), open(name + "_confidence.pickle", "ab"),
                             open(name + "_frames.csv", "w"))
                    files[2].write("frame,unix_time,iso_time,age_s,frame_no,repeat,ntp_synced\n")
                    synced = ntp_synced()

                pickle.dump(depth, files[0])
                pickle.dump(conf, files[1])
                age = time.monotonic() - t_mono
                iso = datetime.datetime.fromtimestamp(t_wall).isoformat(timespec="milliseconds")
                files[2].write(f"{k},{t_wall:.3f},{iso},{age:.3f},{count},{int(count == last_count)},{synced}\n")
                last_count = count

                preview = cv2.applyColorMap((depth * (255.0 / r)).astype(np.uint8), cv2.COLORMAP_RAINBOW)
                cv2.imwrite(video_path + "/" + str(k + 1) + ".jpg", preview)
        finally:
            if files is not None:
                for f in files:
                    f.close()


def main():
    while True:
        heartbeat("N")
        time.sleep(10)                     # at startup wait for 10 s (as before)
        print("Arducam Depth Camera, SDK version:", ac.__version__)
        cam = ac.ArducamCamera()
        if cam.open(ac.Connection.CSI, find_camera_index()) != 0:
            print("Failed to open camera")
            continue
        if cam.start(ac.FrameType.DEPTH) != 0:
            print("Failed to start camera")
            cam.close()
            continue
        r = cam.getControl(ac.Control.RANGE)
        info = cam.getCameraInfo()
        print(f"Camera resolution: {info.width}x{info.height}")

        reader = LatestDepth(cam)
        t0 = time.monotonic()
        while reader.latest()[0] is None and time.monotonic() - t0 < 5:
            time.sleep(0.1)
        if reader.latest()[0] is None:
            print("No frames from ToF camera")
            reader.stop()
            cam.stop()
            cam.close()
            continue
        heartbeat("Y")
        try:
            record(reader, base_path(), r)
        finally:
            reader.stop()
            cam.stop()
            cam.close()


if __name__ == "__main__":
    main()
