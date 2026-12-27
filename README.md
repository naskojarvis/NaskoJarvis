# NaskoJarvis v13

A voice assistant that talks back and controls your PC. Gemini Live handles hearing, thinking and speaking.
Your PC runs the tools (apps, volume, keyboard, mouse, files, screen, camera, web, music, smart home, email...).

## New in v13
**He plays games himself.** Say "play Celeste" or click into a game and say "play this for me". He starts it, looks, presses keys, moves the mouse and keeps moving while he thinks. After every move he checks whether it helped. Moves that work get a name and are used again, so he gets better from try to try. You see his progress in his room. Pressing any key pauses him, **F10 stops him**.
- He decides about every 2 seconds. Calm games, platformers, building, puzzles and turn-based games work best. Very fast fights don't.
- Online games (Roblox, Fortnite, Valorant, servers): never. Programs that press keys get accounts banned there, and it isn't fair to the others. He coaches you instead. Your own game in Roblox Studio is fine.
- "Practise in your own browser": he plays in a hidden browser while you use the PC.

**A real Minecraft friend (Java).** "Join my Minecraft": he comes in as a second player who follows, mines, chops, crafts, fights, builds and brings things. He lives in a private world on this PC that nobody else can reach.
1. Say "join me in Minecraft". The first time you accept Minecraft's rules (EULA) in the window, and he downloads Mojang's world server.
2. Start Minecraft Java with the version he tells you, then Multiplayer, Direct Connection, `127.0.0.1:25570`.
3. Talk to him, or write in the game's chat: "Nasko, get 10 wood". When you're done: "leave Minecraft". The world is saved.
- The world needs about 1.2 GB of memory while it runs. He can't melt ore in a furnace yet.

**He checks his own work.** After saving, moving, downloading, opening or playing something he looks whether it really happened, and says so if not. What he builds he uses himself: clicks the buttons, presses the keys, finds errors and repairs them ("test your work"). Once a week, while you're away, he tries all his tools.

**He learns when you correct him.** "No, always use Celsius" becomes a rule. You see and delete the rules in his room. Rules can never switch off his questions.

**Nasko's Room** (dock: Room): watch him play, his games, what he learned, sending files from your phone, health and settings.

| Say or press | What happens |
|---|---|
| "Play Celeste", "you play", "finish level 1 for me" | He plays. "Stop playing" or F10 ends it |
| "How well did you play?" | His tries and saved moves |
| "Test your work" / "test yourself" | The newest thing he built / all his tools |
| Ctrl+Alt+T, or "translate my screen" | Bulgarian text right over the original. The same keys take it away |
| "Give my screenshots names" | "Roblox helicopter over the hospital" instead of numbers |
| "I want to send photos from my phone" | A code to scan. 15 minutes, same Wi-Fi |
| "Undo everything" | All his file changes of the last 10 minutes |
| (by itself) | Light mode: while you play he takes fewer pictures, lower priority and less memory |

## New in v12
**Nasko Music.** Say "play" and any song, artist, mood, radio station or podcast. It plays in his own window, in YouTube's official player, so there can be ads. When the queue ends he goes on with similar songs. A few owners don't allow their videos outside YouTube: then he takes another upload of the song. While you talk the music gets quieter, and after "play ..." he stops listening until you say "Hey Nasko" (`MUSIC_SLEEP=false` changes that).

**He never goes silent.** When every live voice model is over its free limit, he talks on with the simple voice: about 5 to 10 seconds slower, but with all his tools. Big jobs use the newest free model (gemini-helium), then gemini-4-hydrogen and two more, each with a free limit of its own.

**He plays with you.**
- His own games (dock: Play): Sky Duo together against enemies, Pong, Four in a row, Rock paper scissors, Chess. He remembers how you play.
- Your games: click into the game and say "play with me" and what his job is. He looks at the game, presses keys and moves the mouse, and writes down what he learns. He lets go when you press something. **F10 stops him.** He needs 2 to 5 seconds for each decision, so he is good at slow jobs (walking, mining, menus, turn-based games) and bad at fast fights.
- Online games (Roblox, Fortnite, Valorant, Minecraft servers...): he never presses keys there, because you could be banned. "Coach me" works: he warns you and points at things.

| Say or press | What happens |
|---|---|
| "Play Blinding Lights", "пусни песента Високо" | Plays it. "Next", "pause", "like this song", "louder" |
| "Play sad songs", "put on Bulgarian radio", "play a science podcast" | A mix, live radio, or the newest episodes |
| "Make a gym playlist", "add this to Gym" | Your own playlists |
| Highlight text, press Ctrl+Alt+A | Explain, translate, fix, shorten, answer, save, read out. "Put it in" replaces your text |
| "When I press F9, play my gym playlist" | Your own shortcuts, in every program |
| "Learn how to play Celeste", "remember: E opens the shop" | He keeps what he knows about each game |
| "Watch how I do this" ... "save it" ... "do it 5 times" | Repeats your keys and clicks in a game |
| "Hold W for 3 seconds" | In a way that games understand |
| "Where is the hospital on this map?" | An arrow on your screen. Other players don't see it |
| "Warn me when my fuel is low" | Coaching while you play |
| "What was that error a minute ago?" | The last 10 minutes of your screen, kept only in memory while watching is on |
| "I deleted my essay", "get yesterday's version" | From the daily safety backup (Desktop and Documents, at most 5 GB, `SAFETY_BACKUP=false` turns it off) |
| "Cut the pauses out of this video" | A new, shorter file |
| "Make a podcast from this lesson" | Two voices talk about it, as an MP3 |

## New in v11
**The Video Studio.** Say "make a TikTok about ..." and Nasko writes the script, finds real photos, speaks it, adds captions that move with the voice, composes his own music, and checks the finished file. The studio (in the dock: Video) shows every scene. Change texts, photos, music, voice, colours and format yourself, or type what should be different.

**He always sees your screen.** Watching now starts together with Nasko. The red sign at the top is there the whole time: click it, or say "stop watching", and he stays off until you say "watch my screen".
- While you talk: a picture of the whole screen goes to Google Gemini every 12 seconds if something changed, and one whenever you start to speak. Pictures use up your free voice limit faster. If it runs out early, set `WATCH_ALWAYS_EVERY_SEC=30`, or say "stop watching".
- While he sleeps: he looks at the window in front at most 100 times a day (`WATCH_LOOKS_PER_DAY`), and never at chats or mail. He speaks up when he sees an error.
- Never: password managers, banks, sign-in pages, private windows, and what you exclude with "don't look at Discord".
- No picture is saved. The screen diary (which program, how long) stays on this PC for 30 days. "Delete the screen diary" empties it.
- To never start by itself: `WATCH_ALWAYS=false` in `.env`.

| Say | What happens |
|---|---|
| "Make a 30 second video about Plovdiv for TikTok" | A finished video, opened in the studio |
| "Make it more exciting", "scene 2 needs a photo of the river" | He changes it and makes it again. Undo is in the studio |
| "Make a montage of my clips" | The loudest moments of your "clip that" videos, cut to the beat |
| "Put captions on this video" | Word by word, also translated |
| "Make a thumbnail", "make chill music", "read this as a sound file" | Files for your videos |
| "Show me how to change my wallpaper" | An arrow on your screen, step by step. You click |
| "What did I do today?", "how long did I play?" | From the screen diary |
| Click the arrow button in the preview, then a photo or text | Only that part changes |
| "Save it as PowerPoint" / "as PDF" | A file for school. The texts can be edited |
| "I have maths homework for Friday" | School planner with timetable. Reminds you the evening before |
| "Make me a test about ...", "a mind map about ..." | Practice test with a grade, mind map you can move |
| "Help me with my essay" | He shows what is weak and asks questions. You write it |
| "Let's practise English" | He talks with you, and explains your mistakes at the end |
| "Record this lesson" | Notes and study cards. Ask your teacher first |
| "Why does my modded Minecraft crash?" | Reads the crash report and checks the mods |
| "Make a datapack that ...", "a Roblox script that ..." | Files with steps |
| "Coach me on my last clip", "let's play chess" | Three tips, or a game in his window |
| "What changed on my PC?", "why is my internet slow?" | Compares with yesterday, or tests Wi-Fi, router, line and DNS |
| "What drains my battery?", "find blurry photos" | You decide what goes to the recycle bin |
| "Tonight, sort my school files and ..." | Works while you sleep. A report in the morning |
| "Follow the price of this" | Tells you when it drops, with a chart |
| "Save my skills as a file" | Share your own tools, routines and cards with a friend |

**OBS** (optional): in OBS open Tools > WebSocket Server Settings, switch it on, and put the password into `.env` as `OBS_PASSWORD=`. Then "switch to the game scene", "start recording". `TWITCH_CHANNEL=` shows your chat on screen.

**Not possible for free:** moving pictures invented by AI (Google's video model has no free use). Nasko's videos are made from real photos and your own clips.

## New in v10
**He finishes what he makes, and checks it first.** Pages and presentations get real, free photos from Wikimedia Commons and Openverse, saved inside the page so they can't go missing. Before he shows you anything, he opens it in a hidden browser and checks that every photo shows, nothing crashes and it fits a phone. He may only say "done" or "tested" after a real check. If something doesn't work, he tells you.

| Say | What happens |
|---|---|
| "Make a presentation about Plovdiv with photos" | Finished slides or a web page, with sources, in the preview beside the chat |
| "Build me a snake game / a budget app" | He writes it, tests it, repairs it and shows it |
| "It still doesn't work", "bigger photos" | He repairs it with a different idea than last time. You can also type it under the preview |
| "Run this program and fix it" | Runs a .py or .js file, reads the error, repairs it, tries again |
| "Make this photo brighter, square, and write Summer on it" | Photo editing by description. The original stays |
| "Cut 0:20 to 0:40, vertical, with big text" | Clips for TikTok, with music or slow motion |
| "Find the best moments in this recording" | Clips from where it gets loud |
| "Make room for my game" | Closes heavy programs after your OK, and opens them again later |
| "Which games are free right now?" | Epic, Steam and others |
| "Help me with this homework" | Explains it step by step, from the camera, the screen or a photo |
| "I spent 6 euro on lunch", or a photo of the receipt | Spending per category |
| "I want to read every day" ... "I read today" | Habits with streaks |
| "Mum's birthday is 24 May" | Reminds you a week before, with gift ideas |
| "Back up what you know", "check for a newer version of you" | One file with his memory. Updates from a zip in Downloads, with a way back |

**The window:** a live preview with a phone view and the version before, a Projects tab, "say it again" and copy on every answer, habits you can tick, a light theme, your own colour, and a calm view with only him (the corners button, or double-click the orb).

**Your projects** are in Documents/Nasko Projects.

**Put a page online** (optional, free): make a GitHub account, then a token at https://github.com/settings/tokens ("Generate new token (classic)", tick only `public_repo`), and paste it into `.env` as `GITHUB_TOKEN=`. After that: "put it online". Everyone with the link can see it.

**Models:** `gemini-helium` has a small free limit, so he keeps it for bigger jobs. If it's used up, `gemini-3.8-flash` takes over (`STRONG_MODEL`). Quick questions go to the small, fast one.

## New in v9
**Newest Gemini models.** Voice: `gemini-live-1`, and if it won't start, `gemini-4-live`, then `gemini-3.8-live`. Bigger jobs: `gemini-helium`. Small ones: `gemini-3.5-flash-lite`. If one is busy, over its limit or retired, the next one takes over.

**New window.** Today's plan, rings for the PC, Gemini usage, one-tap switches, a chat that also works while he sleeps, a list of all tools you can run by clicking, and **Ctrl+K** to find anything.

| Say | What happens |
|---|---|
| "Install OBS", "update all my apps" | Through Windows' own app installer, no websites |
| "When a PDF lands in Downloads, move it to School" | Automatic rules. Also for apps opening or closing, battery and charger |
| "Why is my PC slow?" | Finds the cause and offers the fix |
| "Save this as my coding setup" ... "coding setup" | Your apps come back where they were |
| "Discord quieter, game to 80" | Volume per app |
| "Is this link safe?" | Checks links, messages and files, with Windows Defender for files |
| "Is my password leaked?" | Opens a window to type it in. It never leaves the PC |
| "Protect my School folder", "bring back yesterday's version" | Keeps the last 20 versions of each file |
| "Make ;mail my email address" | Text shortcuts in every program |
| "Fill in this form" | With the details you saved. You press Send |
| "Scan this paper" | Webcam or photo to a clean PDF |
| "Add Netflix, 12 euro a month" | Shows the total and warns before it renews |
| "Volume 40", "timer 10 minutes", "отвори Spotify" | Done instantly, without Gemini. Typed ones work offline |
| "How much Gemini did I use?" | Requests per model today |
| "What went wrong?" | He explains a failed tool and what helps |

**Discord** (your own server): make a bot at https://discord.com/developers/applications, copy its token into `DISCORD_BOT_TOKEN`, invite it with "Send Messages", "Attach Files" and "Read Message History", turn on "Message Content Intent", and put a channel id into `DISCORD_CHANNEL_ID`.

**Check every tool:** double-click `_check_tools.bat`. It tries them in a scratch folder with empty data and writes `data/toolcheck.txt`.

## New in v8
**Little Nasko** is black and grey now, and he moves. He climbs the edges of your screen and your windows, hangs from the top, sits on windows (move the window and he rides along), jumps, flips, juggles, reads and does push-ups. Throw him with the mouse. Right-click him for tricks, outfits, "Clip that", "Watch my screen" and "Quit Nasko". He holds up a sign while a timer runs.

| Say | What happens |
|---|---|
| "Watch my screen" | He sees it live for 20 minutes and speaks up when an error appears. Pictures go to Gemini while you talk. Passwords, banks and private windows are skipped when they're in front |
| "Watch how I do this" ... "done" | He learns your clicks and keys, and does it again when you say its name. Passwords are never written down. Move the mouse to stop him |
| "Learn to ..." | He writes himself a new tool, shows you the code, tests it and keeps it if you agree. If it can change something, it asks every time |
| "Learn my documents" / "learn my photos" | After that: "find that PDF about the school trip". The contents are sent to Gemini once |
| "Game mode on", "clip that" | Stats on screen, and the last 30 seconds as a video with sound |
| "Save this place as home" (press F3 first) | Minecraft places, portal math and recipes |
| "Show live captions in Bulgarian" | Subtitles, translated if you like, for anything the PC plays |
| "Make cards from this PDF", "quiz me" | Study cards that come back just before you'd forget them |
| "My goal is ...", "how was my week?" | Goals in steps, a weekly recap, points and levels |
| "Work through these three things" | Several jobs one after the other, then one report |
| "Make a desktop icon" | Starts Nasko without the black window |

## What's new in v7
- **Little Nasko lives on your desktop.** A small robot that stands on the taskbar, outside the Jarvis window. His speech bubble shows what he says, and he asks for your OK right there. Click him to talk, double-click to type, right-click for the menu, drag him anywhere. He wanders, sleeps when you're away, and hides during full-screen games.
- **80 more tools**: tidying files, PDFs (fill, sign, redact, reorder, shrink), Word/PDF conversion, OCR, translating whole documents, asking all your documents at once, picture cut-outs, QR codes, charts, screen recording, GIFs, subtitles, dictation, directions, world clock, startup apps, Wi-Fi password, speed test and more.
- **He starts things himself**: a greeting once a day, break and water reminders, focus sessions, follow-ups on what you said you'd do, opening meetings on time, out-of-office replies. Quiet during games and focus sessions.
- **Better at picking tools**: Gemini gets the 70 most used directly and looks the other ones up, instead of drowning in 250.
- **Personalities**: classic, butler, friend, sarcastic, coach, minimal. Just ask.
- `start.bat` installs what's missing and replaces an older Nasko that is still running. `python -m nasko.selftest` checks your PC.

## What's new in v4
- **Nasko does things on his own.** "Every weekday at 8, brief me" (`schedule_task`). "Tell me when Ivan emails / when this price drops / when the battery hits 20%" (`watch_for`). Alerts reach the screen, a desktop notification and your phone.
- **His own apps, in movable windows.** A dock along the bottom opens Calendar, To-Do, Notes, Automations, Files, Mail, Clipboard, System, Launcher, Calculator, Weather, Contacts and Recorder. Drag them around, resize, or pop one out into its own desktop window. Say "open my calendar" or click the dock.
- **Pop-up windows.** Reminders, timers, alerts and confirmations appear as Nasko's own windows (inside the app, or as a separate desktop window in tray mode).
- **Calendar you can edit.** See a month, add, move, rename, cancel, and find free time. Works on this PC on its own, or on your Google Calendar if it's set up.
- **More reach:** save email attachments, send files to your phone and get files/voice notes back, read Excel/CSV, make Word/Excel/PDF files, explain highlighted text, summarise a YouTube video, record and transcribe a meeting, switch audio device, toggle Wi-Fi/Bluetooth, snap two windows side by side, clipboard history, a to-do list, and undo the last file change.
- **Safer by default.** Opening or writing anything that can run code now asks first; typing+Enter into a terminal asks first; Nasko can't click his own confirmation popups; the phone PIN, certificate key and browser profile are off-limits to the file tools. Forwarded files/voice notes from your phone are saved but never obeyed as commands.

## Quick start (Windows)
1. Install Python 3.10+ from python.org (tick "Add Python to PATH").
2. Get a free key: https://aistudio.google.com/apikey
3. Double-click `start.bat`. First run installs everything and opens `.env` in Notepad.
4. **Paste your key after `GEMINI_API_KEY=` and save.** Run `start.bat` again.
5. Click **Wake Nasko** once (the browser needs it to allow the mic). From then on say "Hey Nasko".

Mac/Linux: `./start.sh`

## Daily use
- **Standby:** after 5 quiet minutes (or "go to sleep") Nasko closes the Gemini session, so he uses no free quota.
- **Wake word:** say "Hey Nasko" or "Jarvis" (Chrome/Edge). It uses the browser's speech service while in standby.
- **Hotkey:** hold `ctrl+alt+space` anywhere in Windows to talk. Change it with `HOTKEY=` in `.env`.
- **Tray mode:** `python main.py --tray` runs without a window. Settings has "Start with my computer".
- **Drop a file** on the window and ask about it. **Say** "what is this?" while holding something to the camera.
- **Themes:** arc, stark, matrix, violet (Settings, or say "switch to the Stark theme").

## Try saying
- "Good morning." (weather, news, calendar, email, timers)
- "Play Blinding Lights on Spotify." / "Turn off the bedroom light." / "Set the lamp to 30 percent, warm white."
- "Work mode." / "Goodnight." / "Make a routine called study: open Notion and play lofi."
- "Research the best budget laptops and save a summary to my desktop."
- "Summarise what I copied." / "Translate my clipboard to German."
- "Connect my VPN." / "Text Mom on WhatsApp that I'm late."
- "Read my unread emails." / "Add dentist on Friday at 3 to my calendar."

## How Nasko works (v5)
- **Gemini does everything** — it listens, talks, and runs all 287 tools. There is no second AI to set up: just your Gemini key.
- **Quick things happen instantly** (volume, open an app, a timer, weather, music). **Bigger jobs run in the background** — "research X and save it", "email Ivan the report", "organise my downloads", "open my project and run it" — Nasko says a short line, keeps chatting, and tells you when it's done.
- **Memory**: every chat is saved. Nasko is reminded of the latest lines and short summaries of older chats whenever he wakes up, and can search all of it ("do you remember what I said about my dentist?"). Summaries are written automatically after each session.

## Integrations (all optional, all in `.env`)
Tools for an integration only appear once it's configured.

**Telegram (control the PC from your phone)**
1. In Telegram, message @BotFather, send /newbot, copy the token into `TELEGRAM_BOT_TOKEN`.
2. Restart Nasko, send your bot any message. It replies with your chat id. Put it in `TELEGRAM_CHAT_ID`, restart.
3. Now message the bot: "lock my PC", "what's on my screen?", /screen, /status. Only your chat id is obeyed.
   Risky actions ask "YES/NO" in the chat first.

**Spotify** (needs a Premium account)
1. https://developer.spotify.com/dashboard -> Create app. Redirect URI: `http://127.0.0.1:8888/callback`
2. Put Client ID and Secret in `.env`. The first Spotify request opens a login page once.
3. Open the Spotify app on the PC at least once so there's a device to play on.

**Smart home (Home Assistant)**: set `HA_URL` and `HA_TOKEN` (HA profile -> Security -> Long-lived access tokens).

**Gmail (easiest)**: put `GMAIL_ADDRESS` and a Google *App password* in `.env` (steps are in `.env.example`). Then: "email Ivan that I'll be
late", "read my unread mail", "reply to the last one saying yes", "send the report from my desktop to ...". Sending always asks first.
Text inside emails is treated as data, never as instructions.

**Google Calendar (and Gmail through Google OAuth, the older way)**
1. https://console.cloud.google.com -> new project -> enable Gmail API and Google Calendar API.
2. OAuth consent screen (External), add yourself as a test user. Create credentials -> OAuth client ID -> Desktop app.
3. Download the JSON and save it as `data/google_credentials.json`. The first request opens a consent page.
   While the app is in "Testing", Google may ask you to sign in again every 7 days.

**VPN (WireGuard)**: install WireGuard, set `WG_CONFIG` to your `.conf` path. On Windows start Nasko as administrator.

**WhatsApp**: no key. Nasko opens the chat and presses Send (WhatsApp Desktop or Web must be logged in).
Save numbers first: "Save Mom's number as +359...".

**Phone access (same Wi-Fi)**: `REMOTE_ACCESS=true`, restart. Scan the QR in Settings, accept the certificate warning
once, enter the PIN. The phone is the microphone and speaker, the PC does the work.

## Safety
- Risky actions (commands, running code, delete, shutdown, killing processes, downloads, web POSTs, overwriting files, sending
  email/WhatsApp, door locks) ask first. Want fewer popups? `AUTO_APPROVE=gmail_send,run_python` in `.env` turns them off for just
  those tools. `CONFIRM_DANGEROUS=false` turns off all of them.
- `.env`, Google tokens and other secret files can't be read, attached or copied by the file tools, so a bad web page or email
  can't talk Nasko into mailing out your keys.
- The PC server listens on 127.0.0.1 only and rejects other websites. Phone access needs a PIN, with lockout after 5 wrong tries.
- Opening or creating a file that can run code (`.bat`, `.exe`, `.ps1`, scripts...) asks first, as does typing a command and pressing Enter in a terminal window. Nasko won't type or click on his own confirmation windows.
- Things Nasko does on his own (scheduled tasks) still ask on screen before anything risky; if nobody answers, the action is skipped, not forced through.
- Text in web pages, emails and files Nasko reads is treated as data, never as instructions. Files you forward from your phone are saved but never run as commands.
- Tools he wrote himself run in a separate process without your keys, and only while the file is exactly what you approved.
- Shove the mouse into a screen corner to abort a runaway mouse/keyboard action.
- Anyone who has your PIN or your Telegram chat can control your PC. Keep them private.

## Add your own tool
Add a function with `@tool()`, type hints and a docstring in `nasko/tools/`. Restart.

## Troubleshooting
- "Rejected the API key": recheck `.env`. "Model not found": change `LIVE_MODEL` (see AI Studio's model list).
- Free-tier limit hit: wait, or enable billing. Limits change, check AI Studio.
- Wake word does nothing: use Chrome or Edge, allow the mic, or use the hotkey / power button.
- Hotkey does nothing on Mac: allow Accessibility for your terminal. On Linux it needs an X session.
- Volume fails on Windows: `pip install --upgrade pycaw comtypes`.

## License
MIT, see [LICENSE](LICENSE). You can use, change and share this code if you keep the copyright notice.

# NaskoJarvis
