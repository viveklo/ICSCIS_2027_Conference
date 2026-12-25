import cv2
import numpy as np
import time
import datetime
import os
import subprocess

import sounddevice as sd
import soundfile as sf

# -------- AUDIO CONFIG --------
RATE = 16000
CHANNELS = 1          # force mono
DTYPE = 'int16'
FRAMES_PER_SECOND = RATE
# ------------------------------

while True:

    try:
        e = subprocess.run("echo N>/home/vivek/rgb_usb/rgbrecord.txt", shell=True,  check=False)
    except Exception:
        pass

    # at startup wait for 10 secs
    time.sleep(10)

    #get index 
    out_string = subprocess.run(['v4l2-ctl', '--list-devices'], stdout=subprocess.PIPE).stdout.decode('utf-8')

    print (out_string)
    cam_index = 0
    start_index = out_string.find("USB Camera ")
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
        cam_index = 0


    cam_index = 0
    # Create a video capture object
    cap = cv2.VideoCapture(cam_index)

    # Check if the camera opened successfully
    if not cap.isOpened():
        print("Could not open camera")
        #exit()
        try:
            #e = subprocess.run(["echo N>/home/vivek/rgb_usb/rgbrecord.txt"], shell=True,  check=False)
            e = subprocess.run("echo N>/home/vivek/rgb_usb/rgbrecord.txt", shell=True,  check=False)
        except Exception:
            pass 
        continue

    #ignore initial frames
    for x in range(10):
      cap.read()

    ret, frame1 = cap.read() #Read the first frame
    if not ret:
        try:
            #e = subprocess.run(["echo N>/home/vivek/rgb_usb/rgbrecord.txt"], shell=True, check=False)
            e = subprocess.run("echo N>/home/vivek/rgb_usb/rgbrecord.txt", shell=True, check=False)
        except Exception:
            pass 
        continue
 
    try:
        #e = subprocess.run(["echo Y>/home/vivek/rgb_usb/rgbrecord.txt"], shell=True, check=False)
        e = subprocess.run("echo Y>/home/vivek/rgb_usb/rgbrecord.txt", shell=True, check=False)
    except Exception:
        pass 

    #setup audio
    #sd.default.device = 1
    #sd.default.channels = CHANNELS
    #sd.default.samplerate = RATE


    #stream = sd.InputStream(
    #dtype=DTYPE,
    #blocksize=FRAMES_PER_SECOND
    #) 
    #stream.start()

    grayImage_F1 = cv2.cvtColor(frame1, cv2.COLOR_BGR2GRAY)  # Convert to gray

    kernal = np.ones((20,20),np.uint8) #form a 5x5 matrix with all ones range is 8-bit

    #fourcc = cv2.VideoWriter_fourcc(*'XVID')
    fourcc = cv2.VideoWriter_fourcc(*'mp4v')

    # Create a background subtractor object
    bg_subtractor = cv2.createBackgroundSubtractorMOG2()

    # Initialize the minimum motion size
    min_motion_size = 2000
    motion_detected = 0

    try:
        e = subprocess.run(["touch", "/media/myUSB/record_file.txt"], check=False)
    except Exception:
        pass 

    #set the paths
    if(os.path.exists('/media/myUSB/record_file.txt')):
        basepath = "/media/myUSB/rgb/"
    else:
        basepath = "/home/vivek/rgb_usb/"

    # Loop over the video frames
    while True:

        # Capture the next frame
        ret, frame = cap.read()
        if not ret:
            break

        # Apply background subtraction
        #fg_mask = bg_subtractor.apply(frame)

        grayImage_F2 = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

        diffImage = cv2.absdiff(grayImage_F1,grayImage_F2) #get the differance --this is cool

        blurImage = cv2.GaussianBlur(diffImage, (5,5), 0)
        _, thresholdImage = cv2.threshold(blurImage, 20,255,cv2.THRESH_BINARY)
        dilatedImage = cv2.dilate(thresholdImage,kernal,iterations=5)

        # Find contours in the foreground mask
        #contours, hierarchy = cv2.findContours(fg_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        contours, hierarchy = cv2.findContours(dilatedImage, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        # Loop over the contours
        for contour in contours:

            # Calculate the area of the contour
            area = cv2.contourArea(contour)

            # If the area is greater than the minimum motion size, draw a rectangle around the contour
            if area > min_motion_size and area <300000:
                x, y, w, h = cv2.boundingRect(contour)
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 0, 255), 2)
                #check if water movement specific check
                if (x > 200 ) and (y > 160) and (x + w < 420) and (y + h < 350):
                   continue
                motion_detected = 1
                print("Motion Detetcted")

        # Display the frame
        #cv2.imshow('Frame', frame)

        #continuous recording
        motion_detected = 1
        if (motion_detected):
           #open a new file
           now = datetime.datetime.now()
           #filename = now.strftime("%d-%m-%Y_%H-%M-%S") + ".mp4"
           filename = now.strftime(basepath + "video/" + "%d-%m-%Y_%H-%M-%S") + ".mp4"
           audiofilename = now.strftime(basepath + "video/" + "%d-%m-%Y_%H-%M-%S") + ".wav"
           audio_buffer = []
           out = cv2.VideoWriter(filename, fourcc, 1, (640, 480))
 
           print("Writing File", filename)
           out.write(frame)
           start_time = time.time()
           while time.time() - start_time < 10:
              #capture frame
              ret, frame = cap.read()
              out.write(frame) 
              
              # capture audio
              #audio_chunk, _ = stream.read(FRAMES_PER_SECOND)
              #audio_buffer.append(audio_chunk)
              time.sleep(1)
           out.release()
           #full_audio = np.concatenate(audio_buffer, axis=0)
           #sf.write(audiofilename, full_audio, RATE)
           print("Writing End")
        # Press 'q' to quit
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

        motion_detected = 0
        #grayImage_F1 = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)  # Convert to gray
    # Release the video capture object
    cap.release()

    # release audio objects
    #stream.stop()
    #stream.close()
    # Close all windows
    cv2.destroyAllWindows()
