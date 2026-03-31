from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from datetime import datetime, timedelta
import reflex as rx

scope = ['https://www.googleapis.com/auth/calendar.readonly']

class State(rx.State):
    days: int = 7
    events: list = []
    
    def getEvents(self):
        flow = InstalledAppFlow.from_client_secrets_file(
        "credentials.json",  
        scope
        )
        days = self.days
        creds = flow.run_local_server(port=8080)
        service = build("calendar", "v3", credentials = creds)
        now = datetime.utcnow()
        end = now + timedelta(days = days)
        timeMin = now.isoformat() + "Z"
        timeMax = end.isoformat() + "Z"

        events = service.events().list(calendarId="primary", timeMin=timeMin, timeMax = timeMax, singleEvents=True, orderBy="startTime").execute()

        raw = events.get('items', [])

        clean = []
        for event in raw:
            clean.append({
                "name": event.get("summary", "Untitled"),
                "location": event.get("location", "N/A"),
                "start": event["start"].get("dateTime", event["start"].get("date")),
                "end": event["end"].get("dateTime", event["end"].get("date")),
            })

        print(clean)

        f = open("events.txt", "w")
        for event in clean:
            f.write(event["name"] + "\n")
            f.write(event["location"] + "\n")
            f.write(event["start"] + "\n")
            f.write(event["end"] + "\n")
            f.write("\n")
        f.close()
def index():
    return rx.vstack(
        rx.heading("GroupMeet", size="7"),
        rx.button("Get Events", on_click=State.getEvents),
    )

app = rx.App()
app.add_page(index)
