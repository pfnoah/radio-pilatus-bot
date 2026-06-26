import time
import json
import logging
import os
from datetime import datetime, timedelta
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import NoSuchElementException, TimeoutException
import chromedriver_autoinstaller
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException
import random

# Testing the script
test = False
test_message = False

# Initialize logging
logging.basicConfig(filename='song_monitoring_errors.log', 
                    level=logging.ERROR, 
                    format='%(asctime)s - %(levelname)s - %(message)s')

# Set up Twilio client
chromedriver_path = chromedriver_autoinstaller.install()
account_sid = os.environ["TWILIO_ACCOUNT_SID"]
auth_token = os.environ["TWILIO_AUTH_TOKEN"]
twilio_from = os.environ.get("TWILIO_FROM", "whatsapp:+14155238886")
twilio_to = os.environ["TWILIO_TO"]
client = Client(account_sid, auth_token)

# Variable to track if the status message has already been sent for today
status_sent_today = False

# Function to send a WhatsApp message
def send_whatsapp_message(song, artist, time):
    try:
        message = client.messages.create(
            body=f"The song '{song}' by {artist} is playing again between 8 and 5. It was last played at {time}. Call the radio station: 0848 20 10 20",
            from_=twilio_from,
            to=twilio_to
        )
        print(f"Message sent: {message.sid}")
    except TwilioRestException as e:
        logging.error(f"Failed to send WhatsApp message: {e}")

# Function to send a generic message (for starting/stopping events)
def send_status_message(status):
    try:
        message = client.messages.create(
            body=f"Program status: {status} Confirm message with: join will-couple",
            from_=twilio_from,
            to=twilio_to
        )
        print(f"Status message sent: {message.sid}")
    except TwilioRestException as e:
        logging.error(f"Failed to send status message: {e}")

# Function to generate the file name based on the current date
def generate_filename():
    current_date = datetime.now().strftime('%Y-%m-%d')
    return f'song_data_{current_date}.json'

# Create song data
song_data = {}

# Set up the webdriver (ensure chromedriver is in your PATH)
options = webdriver.ChromeOptions()
options.add_argument('--headless')  # Run in headless mode

service = Service(executable_path=chromedriver_path)
driver = webdriver.Chrome(service=service, options=options)

# URL of the radio station
url = "https://www.radiopilatus.ch/"

# Global variable to keep track of the previous song
song_before = None

# Function to check the current song and update the data
def check_song():
    global song_before

    driver.get(url)
    time.sleep(3)  # Shorter initial wait for the JavaScript to load

    try:
        song = driver.find_element(By.CLASS_NAME, 'live__title').find_element(By.CLASS_NAME, 'text-container').text
        artist = driver.find_element(By.CLASS_NAME, 'live__interpret').find_element(By.CLASS_NAME, 'text-container').text
        
        current_time = datetime.now()
        current_hour = current_time.hour

        # Combine song and artist to form a unique key
        song_key = f"{song} by {artist}"

        if song_key == song_before:
            song_data[song_before]['last_played'] = current_time.isoformat()
            print(f"still playing...")
            return False  # Song hasn't changed
        else:
            # Update song_before to the current song
            song_before = song_key

            if song_key in song_data:
                song_data[song_key]['count'] += 1
                last_played_time = datetime.fromisoformat(song_data[song_key]['last_played']).strftime('%H:%M:%S')
                song_data[song_key]['last_played'] = current_time.isoformat()

                if song_data[song_key]['count'] == 2 and 8 <= current_hour < 17:
                    send_whatsapp_message(song, artist, last_played_time)
                    print(f"Song '{song}' by {artist} is playing again between 8 and 5.")
            else:
                song_data[song_key] = {'count': 1, 'last_played': current_time.isoformat()}
                print(f"Currently playing: {artist} - {song}")

        # Save updated song data
        filename = generate_filename()
        with open(filename, 'w') as file:
            json.dump(song_data, file)

        return True  # New song detected

    except NoSuchElementException as e:
        logging.error(f"Could not find the song element on the page: {e}")
    except TimeoutException as e:
        logging.error(f"Page load timeout: {e}")
    except TwilioRestException as e:
        logging.error(f"Twilio API error: {e}")
    except Exception as e:
        logging.error(f"An unexpected error occurred: {e}")

    return False  # Assume no change on error



# Main loop to check the song dynamically
while True:
    current_time = datetime.now()

    if 8 <= current_time.hour < 17 or test:

        # Send starting message only once per day
        if not status_sent_today:
            send_status_message("Program starting. Monitoring songs between 8 AM and 5 PM.")
            status_sent_today = True

        if test and test_message:
            test_song = "Test Song"
            test_artist = "Test Artist"
            test_last_played = datetime.fromisoformat(current_time.isoformat()).strftime('%H:%M:%S')
            send_whatsapp_message(test_song, test_artist, test_last_played)
            test_message = False

        song_changed = check_song()

        # Sleep time is short until a new song is detected
        if song_changed:
            sleep_time = random.uniform(80, 90)  # Longer wait if the song changed
        else:
            sleep_time = random.uniform(4, 6)  # Shorter wait if the song is still playing
        
        time.sleep(sleep_time)

    else:
        # Send "going to sleep" message only once
        if status_sent_today:
            send_status_message("Program going to sleep. Monitoring will resume at 8 AM.")
            status_sent_today = False

        # Sleep until 8 AM the next day
        if current_time.hour >= 17:
            next_check = datetime.combine(current_time.date() + timedelta(days=1), datetime.min.time()) + timedelta(hours=8)
        else:
            next_check = datetime.combine(current_time.date(), datetime.min.time()) + timedelta(hours=8)

        sleep_duration = (next_check - current_time).total_seconds()
        print(f"Outside the 8 AM - 5 PM window. Sleeping for {sleep_duration / 60:.2f} minutes until 8 AM.")
        
        song_data.clear()  # Clear the in-memory dictionary
        time.sleep(sleep_duration)

driver.quit()
