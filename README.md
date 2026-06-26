# Radio Pilatus Bot

Automation project for monitoring Radio Pilatus song plays and sending WhatsApp notifications for contest-related events. The project evolved across three versions, ending in a Tkinter desktop app with Selenium-based scraping, local JSON persistence, and Twilio WhatsApp messaging.

## What This Project Shows

- Web automation with Selenium and ChromeDriver.
- Parsing live and historical radio-play data.
- Local persistence of daily song data as JSON.
- WhatsApp notifications via Twilio.
- Tkinter GUI for controlling and monitoring the bot.
- Iterative development across `v1`, `v2`, and `v3`.

## Repository Structure

```text
.
+-- v1/
|   `-- radio_script.py
+-- v2/
|   `-- radio_script_v2.py
`-- v3/
    `-- radio_script_v3.py
```

## How to Use

The newest implementation is in `v3/radio_script_v3.py`.

Install the expected Python packages in a virtual environment:

```bash
pip install selenium chromedriver-autoinstaller twilio
```

Set Twilio configuration through environment variables. `.env.example` shows the required variable names with placeholder values.

```bash
set TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
set TWILIO_AUTH_TOKEN=twilio_auth_token
set TWILIO_FROM=whatsapp:+14155238886
set TWILIO_TO=whatsapp:+41000000000
python v3/radio_script_v3.py
```

Use PowerShell syntax for environment variables if running from PowerShell.

## Configuration Note

The scripts require Twilio credentials through environment variables. Runtime credentials are kept in the local environment instead of source code.

## Tech Stack

Python, Selenium, chromedriver-autoinstaller, Twilio, Tkinter, JSON.
