# YAACC - Yet Another Animal Company Copy [1.60 - 1.75, Steam + Quest]

Open source, Nakama-free private server backend for **Animal Company 1.60 - 1.75**.

Based on the [Xera Company Backend](https://github.com/Xera-Games-LLC/Xera-Company-Backend) by Juelz Irons, who did the reverse-engineering work and released it for free. Please star their repo!

## What YAACC adds

- **Friends:** requests, accepting, removing, blocking and online status
- **Notifications:** friend requests, gifts and announcements
- **Daily login rewards** that grow with your streak
- **Admin page** at `/admin`: ban and unban, voice mute, send gifts, make promo codes, announce, read and close player reports
- **Status page** at `/` with leaderboards, plus `/api/status` and `/api/leaderboard/<board>` (`streak`, `quests`, `hard`, `soft`, `research`, `fish`)
- **Economy switch:** unlimited money always, on weekends, or never
- **Security fixes:** signed login tokens, dev endpoints closed by default, private room permissions, no negative prices

---

## Table of Contents

- [Prerequisites](#prerequisites)
- [Overview](#overview)
- [1. Get the target APK](#1-get-the-target-apk)
- [2. Unpack the APK](#2-unpack-the-apk)
- [3. Patch the server URL](#3-patch-the-server-url)
- [4. Patch the Meta App ID](#4-patch-the-meta-app-id)
- [5. Change the package name](#5-change-the-package-name)
- [6. Repack and sign the APK](#6-repack-and-sign-the-apk)
- [7. Host the backend on PythonAnywhere](#7-host-the-backend-on-pythonanywhere)
- [Other hosts: Railway, Render, Fly.io or your own server](#other-hosts-railway-render-flyio-or-your-own-server)
- [8. Configure your server settings](#8-configure-your-server-settings)
- [9. Set up your Photon custom auth server](#9-set-up-your-photon-custom-auth-server)
- [10. Steam (PC) setup](#10-steam-pc-setup)
- [Root detector (Quest)](#root-detector-quest)
- [Anticheat](#anticheat)
- [Companion page](#companion-page)
- [Known limits](#known-limits)
- [Supporting other game versions](#supporting-other-game-versions)
- [Running the tests](#running-the-tests)
- [Troubleshooting](#troubleshooting)

---

## Prerequisites

| Tool | Purpose |
|---|---|
| [PythonAnywhere account](https://www.pythonanywhere.com/), or [another host](#other-hosts-railway-render-flyio-or-your-own-server) | Hosts the backend |
| [HxD](https://mh-nexus.de/en/hxd/) (or another hex editor) | Patches the APK's binary strings |
| A 16 digit Meta App ID | Meta stopped issuing new ones, so you'll need an older app that already has one |
| APKToolGUI (or similar) | Decompiles / re-signs the APK |
| [QuestAppVersionSwitcher](https://github.com/ComputerElite/QuestAppVersionSwitcher) | Grabs the specific APK version you need |

---

## Overview

**TL;DR:**
1. Use QuestAppVersionSwitcher to get the target APK version
2. Unpack it with APKToolGUI (or similar)
3. Patch the server URL
4. Patch the App ID
5. Change the package name
6. Repack and sign the APK
7. Host the backend on PythonAnywhere
8. Set up the Photon custom auth server

Each step is explained in detail below.

**On Steam?** Skip steps 1 to 6. Do steps 7 to 9 to get your server running, then go to [step 10](#10-steam-pc-setup).

---

## 1. Get the target APK

Use **QuestAppVersionSwitcher** to download the Animal Company APK version you want (1.60 - 1.75 are supported by this backend).

## 2. Unpack the APK

Open the APK in **APKToolGUI** (or your decompiler of choice) and unpack it so you can access and edit the raw asset files.

## 3. Patch the server URL

Open `assets/bin/Data/84ed4c5cf729c4b48880f9fdc0cbd072` in HxD and find this string:

```
https://animalcompany.us-east1.nakamacloud.io:443
```

Replace it with your own PythonAnywhere URL, padded with slashes so the byte length matches exactly:

```
https://your-name.pythonanywhere.com/////////////
```

> Important: the replacement string must be the exact same length as the original. The trailing slashes are just padding, they don't affect requests to your backend. If the length doesn't match, the client will fail to read the string correctly.

## 4. Patch the Meta App ID

Open `assets/bin/Data/bd67a80c08d994c8eb6ebcb4e1e67891` in HxD and find:

```
7190422614401072
```

Replace it with your own **16 digit** Meta App ID.

## 5. Change the package name

Update the app's package name (e.g. in `AndroidManifest.xml` via APKToolGUI) so it doesn't collide with the original installed app on your headset.

## 6. Repack and sign the APK

Repack the modified files back into an APK and sign it with APKToolGUI (or `apksigner`/`jarsigner`), then sideload it onto your Quest.

---

## 7. Host the backend on PythonAnywhere

1. **Create an account** at [pythonanywhere.com](https://www.pythonanywhere.com/).
2. **Go to your web apps page:** Navigate to `https://www.pythonanywhere.com/user/YOURUSERNAME/webapps` (replace `YOURUSERNAME` with your PythonAnywhere username).
3. **Delete your old webapp** (if you have one) to avoid conflicts.
4. **Add a new webapp:**
   - Click **"Add a new web app"**
   - Select **Flask** as the framework
   - Choose **Python 3.12** as the version
5. **Set the application path:** When prompted for the path, enter:
   ```
   /home/YOURUSERNAME/YAACC/backend.py
   ```
   Replace `YOURUSERNAME` with your actual PythonAnywhere username.
6. **Add the backend code:**
   - Go to the **Files** tab
   - Navigate to the path you set above (`/home/YOURUSERNAME/YAACC/`)
   - Open `backend.py` and paste the contents of `backend.py` from this repo
   - Add all the gamedata files and JSON files from the backend folder
7. **Install the requirements:** Open a Bash console and run `pip3.12 install --user -r /home/YOURUSERNAME/YAACC/requirements.txt`. File paths are worked out automatically, so there is nothing to edit.
8. **Reload the server:** Click the green **Reload** button on the Web tab to restart your app.
9. Your backend is now live at `https://your-name.pythonanywhere.com`, the URL you patched into the APK back in [Step 3](#3-patch-the-server-url).

> Note: on the free tier, PythonAnywhere apps go to sleep after a period of inactivity. Consider a paid tier (or your own VPS) if you want a server that's always on for other players.

## Other hosts: Railway, Render, Fly.io or your own server

The included `Dockerfile` works on any host that supports Docker. Two rules apply everywhere:

- **Attach a volume (also called a disk).** Without one, these hosts delete every account each time the server restarts or updates. `/admin` shows a warning if there isn't one.
- **Your URL can be at most 49 characters,** including `https://`, because it has to fit in the game. Pick a short name.

Run only one copy of the server. The database is a file, so several copies can't share it.

### Railway

1. Click **New Project**, then **Deploy from GitHub repo**, and pick your copy of this repo. In the service's **Settings**, check that it uses the right branch.
2. Right-click the service, choose **Attach volume**, and set the mount path to `/data`. The server finds it by itself.
3. Under **Variables**, add `YAACC_ADMIN_SECRET` and any other [settings](#8-configure-your-server-settings).
4. Under **Settings > Networking**, click **Generate Domain**. If it asks for a port, use the one in the deploy log, after `Listening at`.

### Render

1. Click **New > Blueprint** and pick your copy of this repo. `render.yaml` sets up the rest, including a disk, which needs a paid plan.
2. Find your generated `YAACC_ADMIN_SECRET` under **Environment**.

### Fly.io

1. Install [flyctl](https://fly.io/docs/flyctl/install/), then run `fly launch --copy-config` in this folder and choose a name.
2. Run `fly secrets set YAACC_ADMIN_SECRET="a long random password"`.
3. If it made two machines, run `fly scale count 1`.

### Your own server or VPS

You need Docker, a domain that points at the server, and ports 80 and 443 open.

1. Create a file called `.env` in this folder:
   ```
   DOMAIN=play.example.com
   YAACC_ADMIN_SECRET=a long random password
   ```
2. Run `docker compose up -d --build`. HTTPS is set up for you.

### Moving from PythonAnywhere

Copy `Data.db`, `discord_devs.db` and `.jwt_secret` into the new volume while both servers are stopped, then patch the new URL into the game and update your Photon URLs.

---

## 8. Configure your server settings

Edit the **SERVER CONFIG** section near the top of `Backend/backend.py`, or set these environment variables. On other hosts, add them on the **Variables** or **Environment** page. On PythonAnywhere, add them to the WSGI file (linked on the **Web** tab) above the line that imports the app:

```python
import os
os.environ["YAACC_ADMIN_SECRET"] = "a long random password"
```

| Setting | What it does |
|---|---|
| `YAACC_ADMIN_SECRET` | Password for `/admin`. Admin is off until you set it |
| `YAACC_OWNER_USERNAME` | Your username, shown with an `[OWNER]` tag |
| `YAACC_UNLIMITED_MODE` | `never` (default) makes players earn their money. `weekend` makes it unlimited on Saturday and Sunday (US Eastern), `always` all the time |
| `YAACC_PHOTON_APP_ID`, `YAACC_PHOTON_VOICE_APP_ID` | Your Photon app IDs |
| `YAACC_META_ACCESS_TOKEN` | Used for Meta attestation and the [root detector](#root-detector-quest) |
| `YAACC_TEST_MODE` | `1` skips Meta attestation and the root check, and gives new devices a random name. For testing your own APK only |
| `YAACC_ROOT_CHECK` | `log` (default) shows headset results on `/admin`. `block` also keeps rooted headsets out |
| `YAACC_ANTICHEAT` | `log` (default) lists suspicious players on `/admin`. `block` also refuses what they tried. `off` turns it off |
| `YAACC_MAX_GAIN_PER_HOUR` | Most a player can earn of each currency per hour before the anticheat steps in. Default 250000 |
| `YAACC_MAX_REQUESTS_PER_MINUTE` | Most requests per player per minute. Default 600 |
| `YAACC_DEV_IP` | The IP that gets the in-game dev menu. Empty means nobody |
| `YAACC_DEV_USERNAMES` | Comma separated names that get all research unlocked |
| `YAACC_BANNED_USERNAMES`, `YAACC_BANNED_IPS` | Comma separated permanent blocks |
| `YAACC_STEAM_LINK_BY_IP` | `1` (default) lets one person share progress between Quest and Steam. `0` gives Steam players their own accounts |
| `YAACC_DISCORD_DEV_SECRET` | Turns on `/AddUserToDevMenu` and `/RemoveUserFromDevMenu` |
| `YAACC_DEBUG_WEBHOOK_URL` | Discord webhook that gets a feed of requests from `YAACC_DEV_IP` |
| `YAACC_GAME_DATA_URL` | Only needed if you host `game-data-prod.zip` somewhere else |
| `YAACC_CAPTURE_PLAYER` | Your own username, only while working out a new game version. See [Supporting other game versions](#supporting-other-game-versions) |
| `YAACC_DATA_DIR` | Where the databases are kept. Defaults to the `Backend` folder, or your volume on Railway |
| `YAACC_CLIENT_IP_HEADER` | Header your host puts the player's IP in. Set automatically for the hosts in this guide |
| `YAACC_JWT_SECRET` | Signs logins. Generated and saved to `.jwt_secret` if not set |

The old `XERA_*` names still work. Login rewards (`LOGIN_REWARDS`) and scavenger hunt sizes (`SCAVENGER_HUNT_SIZES`) are lists in the same section.

> New players start with 100 soft currency, 5,000 hard currency and 10 research points. Soft currency goes back to 100 every Monday. Change the `WEEKDAY_STARTING_*` values to adjust this. While money is unlimited, the game always shows 9,999,999 of everything, so rewards and gifts are saved but not visible.

> Cosmetics cost hard currency. Ones that only come in a bundle are locked too, because the game sells bundles for real money. Hand those out with **Give bundle** on `/admin`. Anything not sold at all is free for everyone. Logging in while money is unlimited unlocks every cosmetic and all research, and players keep them.

Never share or commit `.jwt_secret` or the `.db` files.

---

## 9. Set up your Photon custom auth server

Photon can call out to your backend to validate every player before letting them into a room. This backend already ships with an auth endpoint, so you just need to point Photon at it.

1. Log into the [Photon Dashboard](https://dashboard.photonengine.com/) and open your app (the same App ID you set in `PHOTON_APP_ID`).
2. Go to your app's **Custom Authentication** settings.
3. Enable **Custom Authentication** and set the **Auth URL** to:
   ```
   https://your-name.pythonanywhere.com/v2/auth/photon
   ```
4. Save the settings.

If the game sends its login token, this endpoint gives Photon the player's real ID and turns away banned players. If it doesn't, the player is let in with a random ID, and the server log shows `[PHOTON] No login token found` with the names of the parameters the game did send.

### Voice mutes

You can mute and unmute players on the `/admin` page. **A mute only silences someone once Photon is set up to ask your server who is muted:**

1. Your Photon Voice app needs voice moderation. According to [Photon's docs](https://doc.photonengine.com/voice/current/reference/voice-moderation) that means the Premium Cloud plan plus an account with a provider such as GGWP.
2. Turn on Custom Authentication for the **Voice** app too, with the same Auth URL as above.
3. In the voice moderation plugin's settings, set `MutePollUrl` to:
   ```
   https://your-name.pythonanywhere.com/v2/voice/mutes
   ```

Photon then checks every few seconds (`MutePollInterval`). Banned players are silenced too. Mutes can't match players who were let in with a random ID, so check the log for the message above.

---

## 10. Steam (PC) setup

You need your own copy of Animal Company on Steam, [Python](https://www.python.org/downloads/) on your PC, and your server already running (steps 7 to 9).

1. **Check the version.** This backend supports 1.60 - 1.75. The Steam version came out in May 2026, around 1.75, and updates itself, so a normal install is now much newer and may not work.
2. **Find the game folder.** In Steam, right-click the game, then **Manage > Browse local files**. Copy the folder path.
3. **Close the game**, then run the patcher from this repo with your folder and your server URL:

   ```bash
   python Tools/patch_url.py "C:\Program Files (x86)\Steam\steamapps\common\YOUR GAME FOLDER" https://your-name.pythonanywhere.com
   ```

   It finds the official server URL in the game's files, backs up each file it changes, and swaps in yours. Your URL can be up to 49 characters.
4. **Start the game from Steam.** Your name should show up on your server's status page (`https://your-name.pythonanywhere.com/`).

**To go back to the official game**, run this, or use **Properties > Installed Files > Verify integrity of game files** in Steam:

```bash
python Tools/patch_url.py "C:\Program Files (x86)\Steam\steamapps\common\YOUR GAME FOLDER" --restore
```

Good to know:

- Steam updates undo the patch. Run it again afterwards, if the new version is still supported.
- Go back to the official game before playing on official servers.
- "The server URL wasn't found" means the folder is wrong, or that version stores the URL in a way the script can't patch.
- The patcher only changes the server address. It doesn't get around Steam ownership or anti-cheat, so if the game refuses to run with changed files, it won't help. SteamDB lists Easy Anti-Cheat for this game, so that may well happen.
- It also works on an unpacked Quest APK, in place of [step 3](#3-patch-the-server-url).

---

## Root detector (Quest)

Meta can tell your server whether a headset is trusted. The answer comes from Meta, not from the game, so players can't simply fake it.

1. Set `YAACC_META_ACCESS_TOKEN` to your Meta app's access token.
2. Play normally, then open `/admin` and click **Players**. Each player has a `headset` result (see below).
3. Once your own headset and your friends' show `ok`, set `YAACC_ROOT_CHECK` to `block`.

| `headset` | Meta's name | Meaning | With `block` |
|---|---|---|---|
| `ok` | `Advanced` | Locked bootloader, valid system, no signs of tampering | Allowed |
| `possibly rooted` | `Basic` | Valid system, but other checks failed, which can mean root | Blocked |
| `unlocked or modified system` | `NotTrusted` | Unlocked bootloader or invalid system | Blocked |
| `not checked` | | No result yet | Allowed |

If someone is blocked by mistake, use **Allow rooted headset** on `/admin`. A headset that later passes the check is let back in automatically.

What it can't do:

- It only works if the game sends its attestation while logged in. `not checked` means that hasn't happened. Those players are **not** blocked, so a modified game that skips the check gets through.
- It doesn't work for Steam players.
- It says nothing about whether the game itself was modified. Meta reports that too, but a repacked game always fails it, so it's ignored.

## Anticheat

The server watches for things a normal game shouldn't do:

- earning more than `YAACC_MAX_GAIN_PER_HOUR` of one currency in an hour
- buying a cosmetic for less than it costs, or adding cosmetics or research to their own inventory
- claiming a real-money pack, because the server can't tell if it was paid for
- sending more than `YAACC_MAX_REQUESTS_PER_MINUTE` requests in a minute

Open `/admin` and click **Cheat flags** to see who did what. Start on `log`, play normally for a while, and raise the limits if honest players show up. Then set `YAACC_ANTICHEAT` to `block`. It never bans anyone by itself.

Only the request limit runs while money is unlimited (see `YAACC_UNLIMITED_MODE`). The server can't see what happens inside a room, so flying, speed and spawning cheats aren't detected.

## Companion page

Players can open `/companion` on your server's address from their phone to see their money, login streak, friends and messages. It's view only.

They need a code, which works once and lasts 5 minutes. It comes from the phone linking screen in the game, or from **Make companion code** on `/admin`. This is YAACC's own page. The official Animal Company companion app is not supported.

## Known limits

- Logins trust the username the game sends, like the original backend. Someone with a modified client can log in as another player if they know the name, including anyone given the dev menu by username. Admin is not affected because it uses its own password.
- Steam logins are linked to the last account seen on the same IP, so two people in one house can end up sharing an account. Set `YAACC_STEAM_LINK_BY_IP` to `0` to keep Steam and Quest accounts fully separate, even when the names match. Steam accounts made before you switch start fresh.
- Bans and voice mutes only reach Photon if the game sends its login token to the Photon auth endpoint, which has not been confirmed. A ban also doesn't remove someone already in a room.

## Supporting other game versions

This backend was made for 1.60 - 1.75. Other versions may ask for things it doesn't have yet. To find out what:

1. Set `YAACC_CAPTURE_PLAYER` to your own username and reload. Unsupported requests from you are then saved in full. For everyone else, only field names are saved.
2. Play on the version you want to support, using every feature you can.
3. Open `/admin` and click **Game versions**. It shows which versions your players use, and every request the server didn't recognise.
4. To test what the game expects back, use **Set test reply** to choose the JSON an unsupported request answers with, then try again in the game. No code changes or reloads needed.
5. Clear `YAACC_CAPTURE_PLAYER` when you're done.

If a version needs its own game data, put it next to `backend.py` named after the version, like `game-data-1.98.zip`. Players on 1.98 and newer get that file, and older versions keep `game-data-prod.zip`. This needs the game to tell the server its version at login.

### What newer versions added

None of this is supported yet. It comes from Steam news, SteamDB and the fan wiki, so treat it as a guide.

| Version | What the server would need |
|---|---|
| 1.77 | Canopy weekly challenges |
| 1.81 | 28 new skill nodes |
| 1.84 | Canopy VIP season: XP and a reward track |
| 1.97 | BOSS membership |
| 1.98 | Pets: Prisms, hatching, trade-ins |
| 1.102 | Advent calendar, new Pet Shop |

**Pets (1.98 and newer) don't work yet.** What the game sends and expects for them isn't publicly known, so it has to be worked out with the steps above.

Those requests are the list of what to add. Requests the server does recognise can still behave differently between versions, so check that features really work in the game too.

Item, pack, skill and upgrade data is read from `game-data-prod.zip`, the same file players download, so the two always match.

## Running the tests

```bash
cd Backend
pip install -r requirements.txt pytest
python -m pytest
```

---

## Troubleshooting

- **App won't connect / times out:** double check the patched URL string in Step 3 is the exact same byte length as the original, and that your PythonAnywhere web app is actually running (check the **Web** tab for errors, and the **Error log**).
- **Meta attestation fails:** make sure `META_ACCESS_TOKEN` in `backend.py` is set correctly and your App ID is a valid 16 digit ID from an older app.
- **Can't join Photon rooms:** confirm the Custom Authentication URL in the Photon dashboard is set exactly as shown in Step 9, and that your PythonAnywhere app is awake and reachable.
- **500 errors on PythonAnywhere:** check the **Error log** on the Web tab, most issues are missing dependencies or a typo in the WSGI file path.

---

Credit for the original backend goes to Juelz Irons. Please star it:
https://github.com/Xera-Games-LLC/Xera-Company-Backend
