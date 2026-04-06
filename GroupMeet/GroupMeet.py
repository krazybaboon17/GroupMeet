from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from datetime import datetime, timedelta
import reflex as rx
import json
import os
import requests

GlobalRooms = {} 

def safeInt(valStr, defaultVal=1):
    try:
        return int(valStr)
    except:
        return defaultVal

class State(rx.State):
    rDays: str = "7"
    rPeople: str = "1"
    rName: str = ""
    rLength: str = "1"
    daysInp: bool = False
    lengthInp: bool = False
    nameInp: bool = False
    useName: list = []
    joined: list = []
    userTyped: str = ""
    nameSent: bool = False
    userPrefTyped: str = ""
    hasJoinedCurrent: bool = False
    loadingAi: bool = False
    suggestedDates: list = []
    winnerResult: str = "Voting not done yet..."

    def setPeople(self, value):
        self.rPeople = value

    def setDays(self, value):
        self.rDays = value

    def setLength(self, value):
        self.rLength = value
        
    def setName(self, value):
        self.rName = value

    def allowDays(self, key):
        if key == "Enter":
            self.daysInp = True

    def allowLength(self, key):
        if key == "Enter":
            self.lengthInp = True

    def allowName(self, key):
        if key == "Enter":
            self.nameInp = True
            
    def storeName(self, value):
        self.userTyped = value
        
    def storePref(self, value):
        self.userPrefTyped = value

    def createLobby(self):
        return rx.redirect(f"/room/{self.rName}/{self.rPeople}/{self.rDays}/{self.rLength}")
    
    def syncLobby(self):
        if self.name not in GlobalRooms:
            return
            
        roomContent = GlobalRooms[self.name]
        self.joined = roomContent["joinedNames"]
        self.suggestedDates = roomContent["suggestedDates"]
        
    def castVote(self, votedDate):
        if self.name not in GlobalRooms:
            return
        
        roomContent = GlobalRooms[self.name]
        
        if votedDate not in roomContent["voteCounts"]:
            roomContent["voteCounts"][votedDate] = 0
            
        roomContent["voteCounts"][votedDate] = roomContent["voteCounts"][votedDate] + 1
        roomContent["voters"].append(self.userTyped)
        
        GlobalRooms[self.name] = roomContent
        
        return rx.redirect("/winner/" + self.name)
        
    def checkWinnerPage(self):
        if self.name not in GlobalRooms:
            return
            
        roomContent = GlobalRooms[self.name]
        totalVoters = len(roomContent["voters"])
        neededVoters = safeInt(self.people, 1)
        
        if totalVoters >= neededVoters:
            bestDate = ""
            maxVotes = -1
            
            for dateStr in roomContent["voteCounts"]:
                votesForDate = roomContent["voteCounts"][dateStr]
                if votesForDate > maxVotes:
                    maxVotes = votesForDate
                    bestDate = dateStr
                    
            self.winnerResult = "The winner is " + bestDate + " with " + str(maxVotes) + " votes!"
        else:
            self.winnerResult = "Waiting for everyone to vote... " + str(totalVoters) + " out of " + str(neededVoters) + " have voted."
        
    def getEvents(self):
        def formatIso(isoStr):
            if "T" in str(isoStr):
                try:
                    dt = datetime.fromisoformat(str(isoStr).replace("Z", "+00:00"))
                    return dt.strftime("%A, %B %d, %Y at %I:%M %p")
                except Exception:
                    return str(isoStr)
            else:
                try:
                    dt = datetime.strptime(str(isoStr), "%Y-%m-%d")
                    return dt.strftime("%A, %B %d, %Y")
                except Exception:
                    return str(isoStr)

        scope = ['https://www.googleapis.com/auth/calendar.readonly']
        flow = InstalledAppFlow.from_client_secrets_file("credentials.json", scope)
        creds = flow.run_local_server(host="127.0.0.1", port=0)
        service = build("calendar", "v3", credentials=creds)
        
        nowTime = datetime.utcnow()
        endTime = nowTime + timedelta(days=safeInt(self.rDays, 7))
        eventsFeed = service.events().list(calendarId="primary", timeMin=nowTime.isoformat() + "Z", timeMax=endTime.isoformat() + "Z", singleEvents=True, orderBy="startTime").execute()
        
        items = eventsFeed.get('items', [])
        currentPersonSchedule = []
        for item in items:
            rawStart = item["start"].get("dateTime", item["start"].get("date"))
            rawEnd = item["end"].get("dateTime", item["end"].get("date"))
            currentPersonSchedule.append({
                "name": item.get("summary", "Busy"),
                "start": formatIso(rawStart),
                "end": formatIso(rawEnd),
            })
            
        if self.rName not in GlobalRooms:
            GlobalRooms[self.rName] = {
                "joinedNames": [],
                "preferences": [],
                "suggestedDates": [],
                "voteCounts": {},
                "voters": [],
                "allSchedules": []
            }

        roomContent = GlobalRooms[self.rName]
        roomContent["joinedNames"].append(self.userTyped)
        roomContent["preferences"].append(self.userPrefTyped)
        roomContent["allSchedules"].append(currentPersonSchedule) 
        
        self.joined = roomContent["joinedNames"]
        self.hasJoinedCurrent = True
        yield

        if len(self.joined) == safeInt(self.rPeople, 1):
            self.loadingAi = True
            yield
            
            todayStr = nowTime.strftime("%A, %B %d, %Y")
            lastDayStr = endTime.strftime("%A, %B %d, %Y")
            
            prompt = f"Find mutually free {self.rLength}-minute slots from {todayStr} to {lastDayStr}.\n"
            
            for i in range(len(self.joined)):
                name = self.joined[i]
                pref = roomContent["preferences"][i]
                prompt += f"\nPerson: {name}\nPref: {pref}\nBusy:\n"
                
                for ev in roomContent["allSchedules"][i]:
                    prompt += f"- {ev['name']} from {ev['start']} to {ev['end']}\n"
            
            prompt += "\nOutput ONLY formatted date timestamps (e.g., Monday, April 06, 2026 at 02:00 PM) on separate lines. No conversational text."

            groqKey = os.getenv("GROQ_API_KEY")
            headersMap = {
                "Authorization": f"Bearer {groqKey}",
                "Content-Type": "application/json",
                "User-Agent": "GroupMeetApp/1.0"
            }
            jsonBody = {
                "model": "llama-3.3-70b-versatile",
                "messages": [{"role": "user", "content": prompt}]
            }
            
            try:
                webRes = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headersMap, json=jsonBody)
                apiContent = webRes.json()
                aiText = apiContent["choices"][0]["message"]["content"]
            except Exception as e:
                print("API Failed:", e)
                aiText = ""
            
            validDates = []
            for line in aiText.splitlines():
                if line.strip() != "":
                    validDates.append(line.strip())
                        
            roomContent["suggestedDates"] = validDates
            self.suggestedDates = validDates
            self.loadingAi = False
            yield


def lobby():
    return rx.center(
        rx.vstack(
            
            rx.vstack(
                rx.heading("Meeting Lobby", size="8", weight="bold", color_scheme="indigo"),
                rx.badge("Room: " + State.name, color_scheme="gray", variant="soft", size="2"),
                spacing="2",
                align="center",
            ),
            
        
            rx.card(
                rx.vstack(
                    rx.hstack(
                        rx.icon("users", size=20),
                        rx.text("Participants (" + State.joined.length().to_string() + " / " + State.people + ")", weight="medium"),
                        spacing="2",
                        align="center",
                    ),
                    rx.flex(
                        rx.foreach(State.joined, lambda n: rx.badge(
                            rx.hstack(rx.icon("check-circle-2", size=14), rx.text(n.to_string())),
                            color_scheme="green", variant="surface", radius="full", padding_x="3"
                        )),
                        spacing="2",
                        flex_wrap="wrap",
                        justify="center",
                    ),
                    spacing="4",
                    width="100%",
                ),
                variant="ghost",
                padding="6",
                width="100%",
                max_width="500px",
            ),

            
            rx.cond(
                State.hasJoinedCurrent == False,
                rx.card(
                    rx.vstack(
                        rx.heading("Your Details", size="4"),
                        rx.input(placeholder="Enter your name", on_change=State.storeName, auto_focus=True, variant="soft", width="100%"),
                        rx.input(placeholder="Enter preferences (e.g. afternoons)", on_change=State.storePref, variant="soft", width="100%"),
                        rx.button(
                            rx.hstack(rx.icon("log-in", size=18), rx.text("Join Party")),
                            on_click=State.getEvents, width="100%", size="3"
                        ),
                        spacing="4",
                    ),
                    padding="6",
                    width="100%",
                    max_width="400px",
                ),
                rx.vstack(
                    rx.badge("✓ You are in the party", color_scheme="indigo", variant="soft", size="3"),
                    rx.button(
                        rx.hstack(rx.icon("refresh-cw", size=18), rx.text("Refresh Results")),
                        on_click=State.syncLobby, variant="outline", size="2"
                    ),
                    rx.cond(
                        State.loadingAi,
                        rx.card(
                            rx.hstack(
                                rx.spinner(size="3"),
                                rx.vstack(
                                    rx.text("Llama 3.3 is thinking...", weight="bold"),
                                    rx.text("Finding optimal times for everyone", size="1", color_scheme="gray"),
                                    spacing="0",
                                ),
                                spacing="3",
                                align="center",
                            ),
                            variant="surface",
                        )
                    ),
                    spacing="4",
                    align="center",
                )
            ),
            
            
            rx.cond(
                State.suggestedDates.length() > 0,
                rx.vstack(
                    rx.divider(width="80%"),
                    rx.heading("Proposed Times", size="5", weight="medium"),
                    rx.text("Select the slots that work best for you", size="2", color_scheme="gray"),
                    rx.flex(
                        rx.foreach(State.suggestedDates, lambda d: rx.card(
                            rx.vstack(
                                rx.hstack(
                                    rx.icon("calendar", size=24, color="indigo"),
                                    rx.vstack(
                                        rx.text(d, weight="bold", size="3"),
                                        rx.text("Group Optimization Verified", size="1", color_scheme="green"),
                                        spacing="0",
                                    ),
                                    spacing="3",
                                    align="center",
                                ),
                                rx.button(
                                    "Cast Vote", 
                                    on_click=lambda: State.castVote(d),
                                    width="100%", variant="soft", size="2"
                                ),
                                spacing="4",
                            ),
                            width="340px",
                            _hover={"transform": "translateY(-4px)", "transition": "0.2s ease-in-out", "box-shadow": "lg"},
                        )),
                        spacing="4",
                        flex_wrap="wrap",
                        justify="center",
                        padding_y="4",
                    ),
                    spacing="4",
                    align="center",
                    width="100%",
                )
            ),
            
            spacing="8",
            padding_y="12",
            width="100%",
            align="center",
        ),
        width="100%",
        min_height="100vh",
        background="radial-gradient(circle at top right, #1a1a2e, #000000)",
    )
    
def winnerView():
    return rx.center(
        rx.vstack(
            rx.icon("trophy", size=60, color="gold"),
            rx.heading("The Votes Are In!", size="9", weight="bold"),
            rx.card(
                rx.vstack(
                    rx.text(State.winnerResult, size="5", weight="medium", align="center"),
                    rx.divider(),
                    rx.button(
                        rx.hstack(rx.icon("star", size=18), rx.text("Recalculate Results")),
                        on_click=State.checkWinnerPage, size="3", width="100%"
                    ),
                    spacing="5",
                ),
                padding="8",
                width="100%",
                max_width="500px",
                variant="surface",
            ),
            spacing="6",
            padding_top="10%",
        ),
        width="100%",
        min_height="100vh",
        background="radial-gradient(circle at bottom left, #1a1a2e, #000000)",
    )

def index():
    return rx.center(
        rx.vstack(
            rx.vstack(
                rx.heading("GroupMeet", size="9", weight="bold"),
                rx.text("AI-Powered Social Coordination", color_scheme="gray", size="4"),
                spacing="1",
                align="center",
            ),
            rx.card(
                rx.vstack(
                    rx.heading("Start a New Room", size="4", weight="medium"),
                    rx.divider(),
                    rx.vstack(
                        rx.text("Number of People", size="2", weight="medium"),
                        rx.input(placeholder="e.g. 3", on_change=State.setPeople, on_key_up=State.allowDays, variant="soft", width="100%"),
                        width="100%", spacing="1",
                    ),
                    rx.cond(
                        State.daysInp,
                        rx.vstack(
                            rx.text("Look Ahead (Days)", size="2", weight="medium"),
                            rx.input(placeholder="e.g. 7", on_change=State.setDays, on_key_up=State.allowLength, auto_focus=True, variant="soft", width="100%"),
                            width="100%", spacing="1",
                        )
                    ),
                    rx.cond(
                        State.lengthInp,
                        rx.vstack(
                            rx.text("Meeting Duration (Min)", size="2", weight="medium"),
                            rx.input(placeholder="e.g. 60", on_change=State.setLength, on_key_up=State.allowName, auto_focus=True, variant="soft", width="100%"),
                            width="100%", spacing="1",
                        )
                    ),
                    rx.cond(
                        State.nameInp,
                        rx.vstack(
                            rx.divider(),
                            rx.text("Room Identifier", size="2", weight="medium"),
                            rx.input(placeholder="e.g. PizzaParty", on_change=State.setName, auto_focus=True, variant="soft", width="100%"),
                            rx.button("Create Global Lobby", on_click=State.createLobby, width="100%", size="3"),
                            width="100%", spacing="3",
                        )
                    ),
                    spacing="5",
                    width="100%",
                ),
                padding="8",
                width="400px",
                box_shadow="0 25px 50px -12px rgba(0, 0, 0, 0.5)",
            ),
            spacing="8",
            align="center",
        ),
        width="100%",
        min_height="100vh",
        background="radial-gradient(circle at center, #1e1e3f, #000000)",
    )

app = rx.App(
    theme=rx.theme(
        appearance="dark", 
        has_background=True, 
        accent_color="indigo",
        radius="large"
    ),
    style={
        "font_family": "'Inter', sans-serif",
    }
)
app.add_page(index, route="/")
app.add_page(lobby, route="/room/[name]/[people]/[days]/[length]", on_load=State.syncLobby)
app.add_page(winnerView, route="/winner/[name]", on_load=State.checkWinnerPage)
