import os
import json
import time
import logging
import random
import threading
from datetime import datetime, timedelta, date
from zoneinfo import ZoneInfo

# --- Selenium ---
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import NoSuchElementException, TimeoutException, WebDriverException
import chromedriver_autoinstaller

# --- Twilio ---
from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

# --- GUI ---
import tkinter as tk
from tkinter import ttk, messagebox

# =========================
# Config
# =========================
ZTZ = ZoneInfo("Europe/Zurich")

# Twilio configuration is read from environment variables.
TWILIO_ACCOUNT_SID = os.environ["TWILIO_ACCOUNT_SID"]
TWILIO_AUTH_TOKEN  = os.environ["TWILIO_AUTH_TOKEN"]
TWILIO_FROM        = os.getenv("TWILIO_FROM", "whatsapp:+14155238886")
TWILIO_TO          = os.environ["TWILIO_TO"]

# URLs
URL_NOW_PLAYING   = "https://www.radiopilatus.ch/"
URL_ZULETZT       = "https://www.radiopilatus.ch/zuletzt-gespielt"

# Contest hours
HOUR_START = 8
HOUR_END   = 17

# Testing mode (set to True to monitor 24/7 for testing)
TEST_MODE = False

# âš¡ OPTIMIZED: Faster timing for maximum speed
SLEEP_STILL_PLAYING = (2, 3)     # âš¡ Reduced: seconds while same song (was 4-6)
SLEEP_AFTER_CHANGE  = (60, 70)   # âš¡ Reduced: seconds right after new song detected (was 80-90)

# =========================
# Utilities & Model
# =========================
def daily_json_filename(d: date | None = None) -> str:
    if d is None:
        d = datetime.now(ZTZ).date()
    return f"song_data_{d.isoformat()}.json"

def load_json() -> dict:
    fn = daily_json_filename()
    if os.path.exists(fn):
        try:
            with open(fn, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            logging.exception("Failed to load JSON; starting new.")
    return {}

def save_json(data: dict):
    fn = daily_json_filename()
    try:
        with open(fn, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:
        logging.exception("Failed to save JSON.")

# =========================
# Selenium setup
# =========================
def make_driver(headless: bool = True):
    # âš¡ OPTIMIZED: Enhanced driver setup for maximum speed
    driver_path = chromedriver_autoinstaller.install()
    options = webdriver.ChromeOptions()
    if headless:
        options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-gpu")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1200,900")
    # âš¡ Speed optimizations
    options.add_argument("--disable-images")        # Skip image loading
    options.add_argument("--disable-extensions")    # No extensions
    options.add_argument("--disable-plugins")       # No plugins
    options.add_argument("--no-first-run")         # Skip first run setup
    options.add_argument("--disable-background-timer-throttling")  # Prevent JS throttling
    options.add_argument("--disable-backgrounding-occluded-windows")
    options.add_argument("--disable-renderer-backgrounding")
    # If Chrome is installed in a nonstandard path, you could set:
    # options.binary_location = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

    service = Service(driver_path)
    drv = webdriver.Chrome(service=service, options=options)
    drv.set_page_load_timeout(15)  # âš¡ Reduced timeout (was 25 seconds)
    return drv

# =========================
# Now-playing scraping (fast detection) â€” same approach as v2
# =========================
def read_now_playing(driver) -> tuple[str, str]:
    """
    Returns (song, artist) from the live banner.
    Raises NoSuchElementException if not found.
    """
    driver.get(URL_NOW_PLAYING)
    time.sleep(2)  # âš¡ OPTIMIZED: Reduced wait for JS (was 3 seconds)

    # Keep your original selectors; adjust if site changes:
    song = driver.find_element(By.CLASS_NAME, 'live__title') \
                 .find_element(By.CLASS_NAME, 'text-container').text
    artist = driver.find_element(By.CLASS_NAME, 'live__interpret') \
                   .find_element(By.CLASS_NAME, 'text-container').text
    return song.strip(), artist.strip()

# =========================
# Enhanced parsing methods: Apollo state + HTML elements
# =========================
def parse_apollo_state_songs(driver, target_date: date) -> list[tuple[str, str, datetime]]:
    """
    Extract song data from Apollo GraphQL state in window.__APOLLO_STATE__.
    Returns list of (title, artist, playtime_datetime) tuples.
    OPTIMIZED: Direct JavaScript execution for maximum speed.
    """
    songs = []
    try:
        # Optimized: Extract only StreamData objects in one go
        stream_data_script = """
        var result = [];
        if (window.__APOLLO_STATE__) {
            for (var key in window.__APOLLO_STATE__) {
                var obj = window.__APOLLO_STATE__[key];
                if (obj && obj.__typename === 'StreamData' && obj.title && obj.interpret && obj.playtime) {
                    result.push({
                        title: obj.title.trim(),
                        artist: obj.interpret.trim(),
                        playtime: obj.playtime
                    });
                }
            }
        }
        return result;
        """
        
        apollo_songs = driver.execute_script(stream_data_script)
        
        for song_data in apollo_songs:
            try:
                title = song_data['title']
                artist = song_data['artist']
                playtime_str = song_data['playtime']
                
                # Parse ISO datetime string
                playtime = datetime.fromisoformat(playtime_str.replace('Z', '+00:00'))
                
                # Only include songs from target date and monitoring hours
                if (playtime.date() == target_date and 
                    (TEST_MODE or HOUR_START <= playtime.hour < HOUR_END)):
                    songs.append((title, artist, playtime))
                    
            except Exception as e:
                logging.debug(f"Error parsing song data: {e}")
                continue
                
        logging.info(f"Apollo state: found {len(songs)} songs")
        return songs
        
    except Exception as e:
        logging.debug(f"Failed to extract Apollo state: {e}")
        return songs

def parse_html_element_songs(driver, target_date: date) -> list[tuple[str, str, datetime]]:
    """
    Extract song data from HTML article elements with CSS classes.
    Returns list of (title, artist, playtime_datetime) tuples.
    OPTIMIZED: Single JavaScript execution for maximum speed.
    """
    songs = []
    try:
        # Optimized: Extract all song data in one JavaScript call
        extract_script = """
        var result = [];
        var selectors = [
            'article.StyledPlayableStoerer-sc-cqxrpq-0',
            'article[class*="StyledPlayableStoerer"]',
            'li article[class*="playable"]',
            'ul li article'
        ];
        
        var articles = [];
        for (var i = 0; i < selectors.length; i++) {
            articles = document.querySelectorAll(selectors[i]);
            if (articles.length > 0) break;
        }
        
        for (var j = 0; j < articles.length; j++) {
            try {
                var article = articles[j];
                var h3 = article.querySelector('h3');
                var desc = article.querySelector('.playable-stoerer-description');
                var time = article.querySelector('time[datetime]');
                
                if (h3 && desc && time) {
                    result.push({
                        title: h3.textContent.trim(),
                        artist: desc.textContent.trim(),
                        datetime: time.getAttribute('datetime')
                    });
                }
            } catch (e) {
                // Skip invalid entries
            }
        }
        return result;
        """
        
        html_songs = driver.execute_script(extract_script)
        
        for song_data in html_songs:
            try:
                title = song_data['title']
                artist = song_data['artist']
                datetime_str = song_data['datetime']
                
                if title and artist and datetime_str:
                    # Parse ISO datetime string
                    playtime = datetime.fromisoformat(datetime_str.replace('Z', '+00:00'))
                    
                    # Only include songs from target date and monitoring hours
                    if (playtime.date() == target_date and 
                        (TEST_MODE or HOUR_START <= playtime.hour < HOUR_END)):
                        songs.append((title, artist, playtime))
                        
            except Exception as e:
                logging.debug(f"Error parsing HTML song data: {e}")
                continue
                
        logging.info(f"HTML elements: found {len(songs)} songs")
        return songs
        
    except Exception as e:
        logging.debug(f"Failed to parse HTML elements: {e}")
        return songs

def extract_songs_dual_method(driver, target_date: date) -> list[tuple[str, str, datetime]]:
    """âš¡ OPTIMIZED: Fast dual-method extraction with optimized JavaScript calls"""
    try:
        # Priority 1: Apollo State (fastest and most reliable)
        apollo_songs = parse_apollo_state_songs(driver, target_date)
        if apollo_songs:
            logging.info(f"âš¡ Apollo extraction: {len(apollo_songs)} songs found")
            return apollo_songs
        
        # Priority 2: HTML Elements (reliable fallback)
        html_songs = parse_html_element_songs(driver, target_date)
        if html_songs:
            logging.info(f"âš¡ HTML extraction: {len(html_songs)} songs found")
            return html_songs
        
        # Skip text parsing fallback for speed
        logging.warning("âš¡ Both primary methods failed, skipping text fallback for speed")
        return []
        
    except Exception as e:
        logging.error(f"âš¡ Dual extraction error: {e}")
        return []

# =========================
# One-time seed: scrape "Zuletzt gespielt" to add today's >=08:00 fully played
# =========================
def seed_from_history(driver, data: dict):
    """
    Scrape the history page hourly segments from 08:00 to current hour using optimized methods:
    1. Apollo GraphQL state extraction
    2. HTML element parsing
    3. Fallback to text parsing
    Add any entries that STARTED today at or after 08:00 to JSON as fully played.
    """
    songs_found = 0
    try:
        logging.info("Seeding from history using optimized dual-method approach...")
        today = datetime.now(ZTZ).date()
        current_hour = datetime.now(ZTZ).hour
        
        # Generate URLs for all hours from 08:00 to current hour
        base_url = "https://www.radiopilatus.ch/zuletzt-gespielt/radiopilatus.main"
        
        # Determine which hours to scrape based on when we're starting
        start_hour = HOUR_START  # 8
        
        if TEST_MODE:
            # In test mode: always scrape 8-17 regardless of current time
            end_hour = HOUR_END - 1  # 16 (since HOUR_END is 17)
            logging.info("Test mode: scraping full monitoring window (08:00-16:00)")
        else:
            # Normal mode: only scrape if we're currently in the monitoring window
            if not (HOUR_START <= current_hour < HOUR_END):
                logging.info(f"Started outside monitoring window ({current_hour:02d}:00). Skipping history seeding.")
                return
            # Scrape from 8 AM to current hour
            end_hour = current_hour
            logging.info(f"Started during monitoring window: scraping 08:00 to {current_hour:02d}:00")
            
        logging.info(f"Scraping hourly segments from {start_hour:02d}:00 to {end_hour:02d}:00")
        
        for hour in range(start_hour, end_hour + 1):
            try:
                # Format: 2025-09-30T08:00:00
                url = f"{base_url}/{today.isoformat()}T{hour:02d}:00:00"
                logging.info(f"Scraping hour {hour:02d}:00 from {url}")
                
                driver.get(url)
                time.sleep(2)  # Reduced wait time for faster processing
                
                # Use optimized dual-method extraction
                songs_this_hour = extract_songs_dual_method(driver, today)
                
                if songs_this_hour:
                    # Process extracted songs
                    for title, artist, playtime in songs_this_hour:
                        song_key = f"{title} by {artist}"
                        
                        if song_key not in data:
                            data[song_key] = {"count": 1, "last_played": playtime.isoformat()}
                            songs_found += 1
                            logging.info(f"Added from history: {song_key} at {playtime.strftime('%H:%M')}")
                        else:
                            existing_time = datetime.fromisoformat(data[song_key]["last_played"])
                            if playtime > existing_time:
                                data[song_key]["count"] = int(data[song_key].get("count", 1)) + 1
                                data[song_key]["last_played"] = playtime.isoformat()
                                logging.info(f"Updated from history: {song_key} (count now {data[song_key]['count']}) at {playtime.strftime('%H:%M')}")
                else:
                    # Fast fallback: only try if really necessary
                    logging.warning(f"Dual method failed for hour {hour:02d}:00, skipping fallback for speed")
                        
            except Exception as e:
                logging.warning(f"Error scraping hour {hour}: {e}")
                continue

        save_json(data)
        logging.info(f"âš¡ OPTIMIZED: History seeding complete in {end_hour - start_hour + 1} hourly segments: {songs_found} songs added")

    except Exception:
        logging.exception("Seeding from history failed (continuing anyway).")

# =========================
# Twilio notifier
# =========================
class Notifier:
    def __init__(self):
        self.client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

    def send_status(self, text: str):
        try:
            msg = self.client.messages.create(
                body=f"Program status: {text} Confirm message with: join will-couple",
                from_=TWILIO_FROM,
                to=TWILIO_TO
            )
            logging.info("Status SID=%s", msg.sid)
        except TwilioRestException:
            logging.exception("Failed to send status message.")

    def send_duplicate(self, song: str, artist: str, last_time_hms: str):
        try:
            body = (f"The song '{song}' by {artist} is playing again between 8 and 5. "
                    f"It was last played at {last_time_hms}. Call the radio station: 0848 20 10 20")
            msg = self.client.messages.create(body=body, from_=TWILIO_FROM, to=TWILIO_TO)
            logging.info("Alert SID=%s", msg.sid)
        except TwilioRestException:
            logging.exception("Failed to send duplicate alert.")

    def send_test(self, status_info: str = ""):
        try:
            body = f"Testnachricht âœ… (Radio Pilatus Monitor)\n{status_info}" if status_info else "Testnachricht âœ… (Radio Pilatus Monitor)"
            msg = self.client.messages.create(
                body=body,
                from_=TWILIO_FROM,
                to=TWILIO_TO
            )
            logging.info("Test SID=%s", msg.sid)
            return True
        except TwilioRestException:
            logging.exception("Failed to send test message.")
            return False

# =========================
# Monitor thread (fast â€œnow-playingâ€ loop like v2)
# =========================
class Monitor(threading.Thread):
    def __init__(self, ui_callback_rows, ui_set_status, ui_set_light):
        super().__init__(daemon=True)
        self._stop_ev = threading.Event()          # <â€” fixed name (no clash with Thread._stop)
        self.ui_callback_rows = ui_callback_rows
        self.ui_set_status = ui_set_status
        self.ui_set_light = ui_set_light
        self.notifier = Notifier()
        self.data = load_json()
        self.driver = None
        self.song_before = None
        self.status_sent_today = False
        self.current_status = "Initializing..."

    def stop(self):
        self._stop_ev.set()
    
    def get_status_info(self) -> str:
        """Get current program status for display/messaging"""
        return getattr(self, 'current_status', 'Unknown status')

    def within_window(self, dt: datetime) -> bool:
        if TEST_MODE:
            return True  # Always monitor in test mode
        return HOUR_START <= dt.hour < HOUR_END

    def _safe_refresh_ui(self):
        try:
            rows = self._snapshot_rows()
            self.ui_callback_rows(rows)
            timestamp = datetime.now(ZTZ).strftime('%Y-%m-%d %H:%M:%S')
            full_status = f"{self.current_status} | Last update: {timestamp}"
            self.ui_set_status(full_status)
        except Exception:
            logging.exception("UI refresh failed.")

    def _snapshot_rows(self):
        rows = []
        for k, v in self.data.items():
            # Format timestamp for display
            last_played_iso = v.get("last_played", "")
            formatted_time = ""
            if last_played_iso:
                try:
                    dt = datetime.fromisoformat(last_played_iso)
                    formatted_time = dt.strftime("%Y-%m-%d %H:%M:%S")
                except (ValueError, AttributeError):
                    formatted_time = last_played_iso
            
            rows.append((k, formatted_time, v.get("count", 1)))  # Removed empty column, added formatting
        rows.sort(key=lambda r: r[1], reverse=True)
        return rows

    def run(self):
        logging.info("Monitor starting.")
        self.current_status = "Starting up..."
        self.driver = make_driver(headless=True)

        # Seed once from history (uses same driver)
        self.current_status = "Loading historical data..."
        seed_from_history(self.driver, self.data)
        self._safe_refresh_ui()

        try:
            while not self._stop_ev.is_set():
                now = datetime.now(ZTZ)

                if self.within_window(now):
                    if TEST_MODE:
                        self.current_status = f"ðŸ§ª TEST MODE - Monitoring 24/7"
                    else:
                        self.current_status = f"ðŸŽµ Monitoring active ({HOUR_START:02d}:00-{HOUR_END:02d}:00)"
                    
                    if not self.status_sent_today:
                        self.notifier.send_status("Program starting. Monitoring songs between 8 AM and 5 PM.")
                        self.status_sent_today = True

                    # Fast check (now-playing)
                    try:
                        song, artist = read_now_playing(self.driver)
                    except (NoSuchElementException, TimeoutException, WebDriverException):
                        logging.exception("Now-playing read failed.")
                        if TEST_MODE:
                            self.current_status = f"âš ï¸ Connection error - retrying... (TEST MODE)"
                        else:
                            self.current_status = f"âš ï¸ Connection error - retrying... ({HOUR_START:02d}:00-{HOUR_END:02d}:00)"
                        self._safe_refresh_ui()
                        time.sleep(random.uniform(*SLEEP_STILL_PLAYING))
                        continue

                    song_key = f"{song} by {artist}"

                    if song_key == self.song_before:
                        # still same song â€” just update last_played timestamp
                        self.data.setdefault(song_key, {"count": 1, "last_played": now.isoformat()})
                        self.data[song_key]["last_played"] = now.isoformat()
                        save_json(self.data)
                        self.current_status = f"ðŸŽµ Listening: {song[:30]}{'...' if len(song) > 30 else ''}"
                        self._safe_refresh_ui()
                        time.sleep(random.uniform(*SLEEP_STILL_PLAYING))
                        continue

                    # New song detected
                    self.song_before = song_key
                    if song_key in self.data:
                        prev_last_iso = self.data[song_key]["last_played"]
                        self.data[song_key]["count"] = int(self.data[song_key].get("count", 1)) + 1
                        self.data[song_key]["last_played"] = now.isoformat()
                        save_json(self.data)

                        if self.within_window(now):
                            last_hms = datetime.fromisoformat(prev_last_iso).strftime("%H:%M:%S") if prev_last_iso else "unknown"
                            self.notifier.send_duplicate(song, artist, last_hms)
                            self.current_status = f"ðŸš¨ DUPLICATE DETECTED: {song[:25]}{'...' if len(song) > 25 else ''}"
                    else:
                        self.data[song_key] = {"count": 1, "last_played": now.isoformat()}
                        save_json(self.data)
                        self.current_status = f"ðŸ†• New song: {song[:30]}{'...' if len(song) > 30 else ''}"

                    self._safe_refresh_ui()
                    time.sleep(random.uniform(*SLEEP_AFTER_CHANGE))

                else:
                    if self.status_sent_today:
                        self.notifier.send_status("Program going to sleep. Monitoring will resume at 8 AM.")
                        self.status_sent_today = False

                    # Sleep until 08:00 local
                    if now.hour >= HOUR_END:
                        next_check = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=ZTZ) \
                                     .replace(hour=HOUR_START)
                    else:
                        next_check = datetime.combine(now.date(), datetime.min.time(), tzinfo=ZTZ) \
                                     .replace(hour=HOUR_START)

                    sleep_s = max(5.0, (next_check - now).total_seconds())
                    sleep_hours = sleep_s / 3600
                    sleep_until = next_check.strftime("%H:%M")
                    
                    self.current_status = f"ðŸ˜´ Sleeping until {sleep_until} ({sleep_hours:.1f}h remaining)"
                    
                    self.data.clear()
                    self.song_before = None
                    self._safe_refresh_ui()
                    until = time.time() + sleep_s
                    while time.time() < until and not self._stop_ev.is_set():
                        # Update remaining sleep time every minute
                        remaining_s = until - time.time()
                        if remaining_s > 0:
                            remaining_hours = remaining_s / 3600
                            self.current_status = f"ðŸ˜´ Sleeping until {sleep_until} ({remaining_hours:.1f}h remaining)"
                            self._safe_refresh_ui()
                        time.sleep(30)  # âš¡ OPTIMIZED: Faster GUI updates (was 60 seconds)

        finally:
            try:
                if self.driver:
                    self.driver.quit()
            except Exception:
                pass
            self.current_status = "Stopped"
            logging.info("Monitor stopped.")

# =========================
# GUI
# =========================
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Radio Pilatus â€“ Kein Song doppelt Monitor")
        self.geometry("800x550")  # Reduced window size from 980x620

        logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

        # Top bar
        top = ttk.Frame(self, padding=10)
        top.pack(side=tk.TOP, fill=tk.X)

        self.light = tk.Canvas(top, width=20, height=20, highlightthickness=0)
        self.light.pack(side=tk.LEFT, padx=(0,8))
        self._set_light(False)

        self.btn_start = ttk.Button(top, text="Start", command=self.on_start)
        self.btn_start.pack(side=tk.LEFT)

        self.btn_stop = ttk.Button(top, text="Stop", command=self.on_stop, state=tk.DISABLED)
        self.btn_stop.pack(side=tk.LEFT, padx=(8,0))

        self.btn_test = ttk.Button(top, text="Send Test", command=self.on_test)
        self.btn_test.pack(side=tk.LEFT, padx=(16,0))

        # Reset button
        self.btn_reset = ttk.Button(top, text="Reset Data", command=self.on_reset)
        self.btn_reset.pack(side=tk.LEFT, padx=(8,0))

        # Test mode toggle
        self.test_mode_var = tk.BooleanVar(value=TEST_MODE)
        self.btn_test_mode = ttk.Checkbutton(top, text="Test Mode (24/7)", 
                                           variable=self.test_mode_var, 
                                           command=self.on_test_mode_toggle)
        self.btn_test_mode.pack(side=tk.LEFT, padx=(16,0))

        self.lbl_status = ttk.Label(top, text="Idle", anchor="w")
        self.lbl_status.pack(side=tk.LEFT, padx=16)

        # Table
        cols = ("song", "last", "count")  # Removed "first" column
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=22)
        self.tree.heading("song", text="Song (Title by Artist)")
        self.tree.heading("last", text="Last played")
        self.tree.heading("count", text="Count")
        self.tree.column("song", width=460)  # Reduced from 620 to fit smaller window
        self.tree.column("last", width=160, anchor="center")
        self.tree.column("count", width=60, anchor="e")
        self.tree.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=10, pady=10)

        yscroll = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)
        yscroll.place(in_=self.tree, relx=1.0, rely=0, relheight=1.0, x=-2)

        # Monitor
        self.monitor: Monitor | None = None

        # Fill table with today's JSON if exists
        self._refresh_rows(self._load_rows_from_disk())

        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def _format_timestamp(self, iso_timestamp: str) -> str:
        """Format ISO timestamp to display only date and time up to seconds"""
        if not iso_timestamp:
            return ""
        try:
            # Parse ISO timestamp and format to YYYY-MM-DD HH:MM:SS
            dt = datetime.fromisoformat(iso_timestamp)
            return dt.strftime("%Y-%m-%d %H:%M:%S")
        except (ValueError, AttributeError):
            return iso_timestamp  # Return original if parsing fails

    def _load_rows_from_disk(self):
        data = load_json()
        rows = []
        for k, v in data.items():
            formatted_time = self._format_timestamp(v.get("last_played", ""))
            rows.append((k, formatted_time, v.get("count",1)))  # Format timestamp for display
        rows.sort(key=lambda r: r[1], reverse=True)  # Sort by last_played (now index 1)
        return rows

    def _refresh_rows(self, rows):
        for i in self.tree.get_children():
            self.tree.delete(i)
        for row in rows:
            self.tree.insert("", tk.END, values=row)

    def _set_status(self, text: str):
        self.lbl_status.config(text=text)

    def _set_light(self, running: bool):
        self.light.delete("all")
        color = "#34c759" if running else "#ff3b30"
        self.light.create_oval(2,2,18,18, fill=color, outline=color)

    # Callbacks passed into Monitor
    def ui_callback_rows(self, rows):
        self.after(0, lambda: self._refresh_rows(rows))

    def ui_set_status(self, text):
        self.after(0, lambda: self._set_status(text))

    def ui_set_light(self, running):
        self.after(0, lambda: self._set_light(running))

    # Buttons
    def on_start(self):
        if self.monitor and self.monitor.is_alive():
            return
        self.monitor = Monitor(self.ui_callback_rows, self.ui_set_status, self.ui_set_light)
        self.monitor.start()
        self._set_light(True)
        self.btn_start.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)
        self._set_status("Running...")

    def on_stop(self):
        if self.monitor:
            self.monitor.stop()
            self.monitor.join(timeout=5)
            self.monitor = None
        self._set_light(False)
        self.btn_start.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self._set_status("Stopped.")

    def on_test(self):
        try:
            # Get current status from monitor if running
            status_info = ""
            if self.monitor and self.monitor.is_alive():
                status_info = f"\nCurrent Status: {self.monitor.get_status_info()}"
            else:
                status_info = "\nCurrent Status: Monitor not running"
            
            ok = Notifier().send_test(status_info)
            if ok:
                messagebox.showinfo("Test", "Test message sent âœ…")
            else:
                messagebox.showerror("Test", "Failed to send test message.\n\nCheck TWILIO_* env vars.")
        except Exception as e:
            logging.exception("Test message error.")
            messagebox.showerror("Test", f"Error: {e}")
    
    def on_test_mode_toggle(self):
        global TEST_MODE
        TEST_MODE = self.test_mode_var.get()
        if self.monitor and self.monitor.is_alive():
            messagebox.showinfo("Test Mode", 
                              f"Test mode {'enabled' if TEST_MODE else 'disabled'}.\n"
                              "Restart monitoring for changes to take effect.")
        else:
            messagebox.showinfo("Test Mode", 
                              f"Test mode {'enabled' if TEST_MODE else 'disabled'}.")

    def on_reset(self):
        """Reset the JSON data file with confirmation dialog."""
        try:
            # First confirmation dialog
            result = messagebox.askyesno(
                "Reset Data - Confirmation", 
                "âš ï¸ WARNING âš ï¸\n\n"
                "This will permanently delete all song data from today's file.\n"
                "This action cannot be undone!\n\n"
                "Are you sure you want to continue?",
                icon='warning'
            )
            
            if not result:
                return
            
            # Second confirmation dialog
            result2 = messagebox.askyesno(
                "Reset Data - Final Confirmation", 
                "ðŸ”¥ FINAL WARNING ðŸ”¥\n\n"
                "You are about to delete ALL song tracking data!\n"
                f"File: {daily_json_filename()}\n\n"
                "This will reset all counts and timestamps.\n"
                "Are you ABSOLUTELY sure?",
                icon='warning'
            )
            
            if not result2:
                return
            
            # Perform the reset
            filename = daily_json_filename()
            
            # Stop monitoring if running
            was_running = False
            if self.monitor and self.monitor.is_alive():
                was_running = True
                self.on_stop()
                time.sleep(1)  # Give it a moment to stop
            
            # Delete the file if it exists
            if os.path.exists(filename):
                os.remove(filename)
                logging.info(f"Reset: Deleted {filename}")
            
            # Create new empty file
            save_json({})
            logging.info("Reset: Created new empty data file")
            
            # Clear the GUI table
            self._refresh_rows([])
            
            # Show success message
            messagebox.showinfo(
                "Reset Complete", 
                f"âœ… Data reset successful!\n\n"
                f"File {filename} has been reset.\n"
                "You can now start monitoring again."
            )
            
            # Restart monitoring if it was running
            if was_running:
                messagebox.showinfo("Auto-restart", "Restarting monitoring...")
                self.on_start()
                
        except Exception as e:
            logging.exception("Error during reset")
            messagebox.showerror("Reset Error", f"Failed to reset data:\n{e}")

    def on_close(self):
        try:
            if self.monitor and self.monitor.is_alive():
                self.monitor.stop()
                self.monitor.join(timeout=5)
        finally:
            self.destroy()

# =========================
# Main
# =========================
if __name__ == "__main__":
    logging.basicConfig(
        level=logging.DEBUG,  # Changed to DEBUG to see more details
        format="%(asctime)s [%(levelname)s] %(message)s"
    )
    
    logging.info("ðŸš€ OPTIMIZED Radio Pilatus Scraper v3 - Maximum Speed Edition")
    logging.info("âš¡ Performance optimizations:")
    logging.info("   â€¢ JavaScript execution for data extraction")
    logging.info("   â€¢ Reduced page load times (15s timeout)")
    logging.info("   â€¢ Faster polling intervals (2-3s same song, 60-70s after change)")
    logging.info("   â€¢ Optimized Chrome options (no images, extensions, plugins)")
    logging.info("   â€¢ Streamlined dual-method parsing")
    logging.info("   â€¢ GUI reset functionality with double confirmation")
    
    app = App()
    app.mainloop()
