"""RGB capture, version 2.

Changes from rgb_capture.py:
  1. A background thread reads the camera continuously and keeps only the
     NEWEST frame. The recorder takes that frame once per second, so a saved
     frame is at most one camera frame old (about 0.03 s), instead of being
     the oldest frame waiting in the OpenCV/V4L2 queue.
  2. Every saved frame gets its own capture time in <clip>_frames.csv
     (wall-clock time, how old the frame was when saved, frame counter,
     whether the clock was NTP-synchronised).
  3. Frames are taken on a fixed 1 s schedule (no slow drift), and each clip
     is named after the capture time of its first frame.
  4. If the camera stops delivering frames, the current clip is closed
     properly (no more unreadable .mp4 files) and the camera is reopened.
  5. The camera index from v4l2-ctl is actually used (the old script reset it
     to 0 on line 48). Works the same on a Raspberry Pi 5 with a USB camera.

Folder layout, file names (dd-mm-YYYY_HH-MM-SS.mp4) and the heartbeat file
/home/vivek/rgb_usb/rgbrecord.txt (Y/N) are unchanged.
"""
import cv2
import datetime
import os
import re
import subprocess
import threading
import time

FPS_SAVE = 1             # frames saved per second
FRAMES_PER_CLIP = 10     # 10 frames = one 10 s clip
FRAME_SIZE = (640, 480)
STALL_SECONDS = 3.0      # no new frame for this long -> treat camera as failed
HEARTBEAT = "/home/vivek/rgb_usb/rgbrecord.txt"


def heartbeat(state):
    try:
        with open(HEARTBEAT, "w") as f:
            f.write(state + "\n")
    except Exception:
        pass


def ntp_synced():
    """'yes' / 'no' / 'unknown' - written into every clip's CSV."""
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"],
                             capture_output=True, text=True, timeout=2).stdout.strip()
        return out or "unknown"
    except Exception:
        return "unknown"


def find_camera_index():
    try:
        out = subprocess.run(["v4l2-ctl", "--list-devices"], stdout=subprocess.PIPE,
                             timeout=5).stdout.decode("utf-8")
    except Exception:
        return 0
    start = out.find("USB Camera")
    if start == -1:
        return 0
    m = re.search(r"/dev/video(\d+)", out[start:])
    return int(m.group(1)) if m else 0


class LatestFrame:
    """Reads the camera as fast as it delivers and keeps only the newest frame."""

    def __init__(self, cap):
        self.cap = cap
        self.lock = threading.Lock()
        self.frame = None
        self.t_wall = None
        self.t_mono = None
        self.count = 0
        self.last_ok = time.monotonic()
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def _run(self):
        while self.running:
            ok, frame = self.cap.read()
            if ok and frame is not None:
                now_wall, now_mono = time.time(), time.monotonic()
                with self.lock:
                    self.frame, self.t_wall, self.t_mono = frame, now_wall, now_mono
                    self.count += 1
                    self.last_ok = now_mono
            else:
                time.sleep(0.05)

    def latest(self):
        with self.lock:
            f = None if self.frame is None else self.frame.copy()
            return f, self.t_wall, self.t_mono, self.count, self.last_ok

    def stop(self):
        self.running = False
        self.thread.join(timeout=2)


def base_path():
    try:
        subprocess.run(["touch", "/media/myUSB/record_file.txt"], check=False)
    except Exception:
        pass
    if os.path.exists("/media/myUSB/record_file.txt"):
        return "/media/myUSB/rgb/"
    return "/home/vivek/rgb_usb/"


def record(reader, basepath):
    """Record clips until the camera stalls. Returns when the camera must be reopened."""
    fourcc = cv2.VideoWriter_fourcc(*"mp4v")
    os.makedirs(basepath + "video", exist_ok=True)
    next_slot = time.monotonic()
    while True:
        writer, csv, last_count = None, None, -1
        try:
            for k in range(FRAMES_PER_CLIP):
                # wait for the next 1 s slot
                delay = next_slot - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
                next_slot += 1.0 / FPS_SAVE

                frame, t_wall, t_mono, count, last_ok = reader.latest()
                if frame is None or time.monotonic() - last_ok > STALL_SECONDS:
                    print("Camera stalled - reopening")
                    return
                if (frame.shape[1], frame.shape[0]) != FRAME_SIZE:
                    frame = cv2.resize(frame, FRAME_SIZE)

                if writer is None:
                    # name the clip after the capture time of its first frame
                    stamp = datetime.datetime.fromtimestamp(t_wall).strftime("%d-%m-%Y_%H-%M-%S")
                    name = basepath + "video/" + stamp
                    writer = cv2.VideoWriter(name + ".mp4", fourcc, FPS_SAVE, FRAME_SIZE)
                    csv = open(name + "_frames.csv", "w")
                    csv.write("frame,unix_time,iso_time,age_s,camera_frame_no,repeat,ntp_synced\n")
                    synced = ntp_synced()
                    print("Writing File", name + ".mp4")

                writer.write(frame)
                age = time.monotonic() - t_mono
                iso = datetime.datetime.fromtimestamp(t_wall).isoformat(timespec="milliseconds")
                csv.write(f"{k},{t_wall:.3f},{iso},{age:.3f},{count},{int(count == last_count)},{synced}\n")
                last_count = count
        finally:
            # always close the clip so the .mp4 stays readable
            if writer is not None:
                writer.release()
            if csv is not None:
                csv.close()


def main():
    while True:
        heartbeat("N")
        time.sleep(10)                       # at startup wait for 10 s (as before)
        idx = find_camera_index()
        print("Camera index", idx)
        cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)
        if not cap.isOpened():
            print("Could not open camera")
            continue
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, FRAME_SIZE[0])
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, FRAME_SIZE[1])
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # keep the driver queue short as well

        reader = LatestFrame(cap)
        t0 = time.monotonic()
        while reader.latest()[0] is None and time.monotonic() - t0 < 5:
            time.sleep(0.1)
        time.sleep(1.0)                      # let auto-exposure settle (replaces "ignore 10 frames")
        if reader.latest()[0] is None:
            print("No frames from camera")
            reader.stop()
            cap.release()
            continue

        heartbeat("Y")
        try:
            record(reader, base_path())
        finally:
            reader.stop()
            cap.release()


if __name__ == "__main__":
    main()
