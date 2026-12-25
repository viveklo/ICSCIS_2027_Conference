import cv2
import numpy as np
import ArducamDepthCamera as ac

import time
import datetime
import pickle
import os
import subprocess

class UserRect:
    def __init__(self) -> None:
        self.start_x = 0
        self.start_y = 0
        self.end_x = 0
        self.end_y = 0

    @property
    def rect(self):
        return (
            self.start_x,
            self.start_y,
            self.end_x - self.start_x,
            self.end_y - self.start_y,
        )

    @property
    def slice(self):
        return (slice(self.start_y, self.end_y), slice(self.start_x, self.end_x))

    @property
    def empty(self):
        return self.start_x == self.end_x and self.start_y == self.end_y


confidence_value = 30
selectRect, followRect = UserRect(), UserRect()


def getPreviewRGB(preview: np.ndarray, confidence: np.ndarray) -> np.ndarray:
    preview = np.nan_to_num(preview)
    preview[confidence < confidence_value] = (0, 0, 0)
    return preview


def on_mouse(event, x, y, flags, param):
    global selectRect, followRect

    if event == cv2.EVENT_LBUTTONDOWN:
        pass

    elif event == cv2.EVENT_LBUTTONUP:
        selectRect.start_x = x - 4
        selectRect.start_y = y - 4
        selectRect.end_x = x + 4
        selectRect.end_y = y + 4
    else:
        followRect.start_x = x - 4
        followRect.start_y = y - 4
        followRect.end_x = x + 4
        followRect.end_y = y + 4


def on_confidence_changed(value):
    global confidence_value
    confidence_value = value


def usage(argv0):
    print("Usage: python " + argv0 + " [options]")
    print("Available options are:")
    print(" -d        Choose the video to use")


def main():

    while True:
        try:
            e = subprocess.run("echo N>/home/vivek/tof_csi/tofrecord.txt", shell=True,  check=False)
        except Exception:
            pass

        #at startup wait for 10 sec
        time.sleep(10)
        print("Arducam Depth Camera Demo.")
        print("  SDK version:", ac.__version__)

        #get index
        out_string = subprocess.run(['v4l2-ctl', '--list-devices'], stdout=subprocess.PIPE).stdout.decode('utf-8')

        print (out_string)
        cam_index = 2
        start_index = out_string.find("csi")
        if start_index != -1:
            # Extract the substring
            substring = out_string[start_index:]
            video_index = substring.find("video")
            if video_index != -1:
                video_string = substring[video_index:]
                print("Camera Index is - ")
                print(int(video_string[5]))
                cam_index = int(video_string[5])

        else:
            cam_index = 2

        cam = ac.ArducamCamera()
        cfg_path = "/home/user/Downloads/Configuration/SIF2618RM_Tof_4_Modes/SIF2618RM_Tof_4_Modes_MIPI_2Lane_RAW12_8b_640x4810.cfg"
        # cfg_path = "/home/user/workspace/arducamusb3.0privariety/result/TOF/0_TOF_MIPI_2Lane_RAW12_8b_240x180_60FPS.cfg"
        black_color = (0, 0, 0)
        white_color = (255, 255, 255)

        ret = 0
        cfg_path = None
        if cfg_path is not None:
            ret = cam.openWithFile(cfg_path, 0)
        else:
            ret = cam.open(ac.Connection.CSI, cam_index)
        if ret != 0:
            print("Failed to open camera. Error code:", ret)
            try:
                e = subprocess.run("echo N>/home/vivek/tof_csi/tofrecord.txt", shell=True,  check=False)
            except Exception:
                pass
            continue

        ret = cam.start(ac.FrameType.DEPTH)
        if ret != 0:
            print("Failed to start camera. Error code:", ret)
            cam.close()
            try:
                e = subprocess.run("echo N>/home/vivek/tof_csi/tofrecord.txt", shell=True,  check=False)
            except Exception:
                pass
            continue

        r = cam.getControl(ac.Control.RANGE)

        info = cam.getCameraInfo()
        print(f"Camera resolution: {info.width}x{info.height}")

        #cv2.namedWindow("preview", cv2.WINDOW_AUTOSIZE)
        #cv2.setMouseCallback("preview", on_mouse)

        #if info.device_type == ac.DeviceType.VGA:
            # Only VGA support confidence
            #cv2.createTrackbar(
            #    "confidence", "preview", confidence_value, 255, on_confidence_changed
            #)

        try:
            subprocess.run(["touch", "/media/myUSB/record_file.txt"], check=False)
        except Exception:
            pass

        #set the paths
        print(os.path.exists('media/myUSB'))
        if os.path.exists('/media/myUSB/record_file.txt'):
            basepath = "/media/myUSB/tof/"
        else:
            basepath = "/home/vivek/tof_csi/"

        try:
            e = subprocess.run("echo Y>/home/vivek/tof_csi/tofrecord.txt", shell=True,  check=False)
        except Exception:
            pass

        while True:

            now = datetime.datetime.now()
            filename = now.strftime(basepath + "/data/%d-%m-%Y_%H-%M-%S")
            filename_pickle = open((filename + ".pickle"), "ab")
            filename_confidence = open((filename + "_confidence" + ".pickle"), "ab")

            directory = now.strftime("%d-%m-%Y_%H-%M-%S")
            video_path = os.path.join(basepath + "video/" , directory)
            os.mkdir(video_path)

            i = 1
            start_time = time.time()
            while time.time() - start_time < 10:

                frame = cam.requestFrame(2000)
                if frame is not None and isinstance(frame, ac.DepthData):

                    depth_buf = frame.depth_data
                    pickle.dump(depth_buf, filename_pickle)
                    print(depth_buf)
                    confidence_buf = frame.confidence_data
                    print(confidence_buf)
                    pickle.dump(confidence_buf, filename_confidence)

                    result_image = (depth_buf * (255.0 / r)).astype(np.uint8)
                    result_image = cv2.applyColorMap(result_image, cv2.COLORMAP_RAINBOW)
                    #result_image = getPreviewRGB(result_image, confidence_buf)

                    cv2.imwrite(video_path+"/"+str(i)+".jpg", result_image)

                    normalized_image = cv2.normalize(confidence_buf, confidence_buf, 1, 0, cv2.NORM_MINMAX)
                    #cv2.imwrite(video_path+"/"+str(i)+"_c.jpg", normalized_image)
  

                    cam.releaseFrame(frame)
                    i = i + 1
                    time.sleep(1)

            filename_pickle.close()
            filename_confidence.close()

                #cv2.imshow("preview_confidence", confidence_buf)

                #cv2.rectangle(result_image, followRect.rect, white_color, 1)
                #if not selectRect.empty:
                    #cv2.rectangle(result_image, selectRect.rect, black_color, 2)
                    #print("select Rect distance:", np.mean(depth_buf[selectRect.slice]))

                #cv2.imshow("preview", result_image)
    
            #key = cv2.waitKey(1)
            #if key == ord("q"):
            #    break

        cam.stop()
        cam.close()


if __name__ == "__main__":
    main()
