# Klockmick

Use a Galaxy Watch as the microphone for [Wispr Flow](https://wisprflow.ai) on a Windows PC. Hold the button on the
watch, talk, let go. Wispr types the text where your cursor is. The same button can save a note, talk to a
local assistant or ask it about your screen, and one tap mutes the PC's microphone.

I built it to dictate away from the laptop without sending my voice unencrypted across the wifi. It has two parts: a watch app in plain Java (44 kB, no Gradle, no libraries) and a
receiver in Python that uses nothing outside the standard library once the watch is paired.

The app, the code comments and the prompts are in Swedish. The Swedish user guide is [LÄS MIG.md](L%C3%84S%20MIG.md).
This README covers the same ground in English.

## Contents

- [How it works](#how-it-works)
- [The five modes](#the-five-modes)
- [Requirements](#requirements)
- [Setup](#setup)
- [Daily use](#daily-use)
- [Security](#security)
- [Protocol](#protocol)
- [Commands](#commands)
- [Build and test](#build-and-test)
- [Project layout](#project-layout)
- [Status and limitations](#status-and-limitations)
- [Licence](#licence)

## How it works

```mermaid
flowchart LR
    A["Watch<br/>hold the button"] -- "TLS 1.3 over wifi<br/>16 kHz mono PCM" --> B["Receiver on the PC"]
    B -- "holds down Wispr's shortcut" --> C["Wispr Flow"]
    B -- "plays the audio" --> D["Virtual audio cable"]
    D -- "acts as a microphone" --> C
    C -- "types the text" --> E["The window in focus"]
```

1. The watch opens its microphone after you have held the button for 180 ms. A shorter touch does nothing.
2. The receiver checks that the PC is unlocked, that Wispr is running and that the audio cable exists. If something is
   wrong, the watch tells you what.
3. The receiver holds down Wispr's push-to-talk shortcut, read from Wispr's own settings, and waits until Windows reports
   that Wispr has opened the microphone. Your first words wait in a queue meanwhile.
4. It plays your voice into the virtual cable in real time.
5. You let go. The receiver plays the rest of the queue, releases the shortcut and the watch shows **Skickat** (sent).

## The five modes

Tap one of the five icons under the button, or turn the bezel.

| Mode | On the watch | On the PC |
|---|---|---|
| Dictate | Hold and talk | Wispr types where the cursor is. On a locked PC the dictation becomes a note. |
| Screen | Hold and ask, then confirm the text | The receiver takes a screenshot when you let go and sends it to HK-47 with your question. The watch shows and reads out the answer. |
| Note | Hold and talk | The text is added to one Markdown file per day. Works on a locked PC. |
| HK-47 | Hold and ask, then confirm the text | The question goes to my own assistant, and the watch shows and reads out the answer. |
| PC microphone | Tap | Mutes or unmutes every physical microphone on the PC. The watch shows which one it is. |

HK-47 is a private server on `127.0.0.1` that turns speech into text, answers questions and reads the answers out loud. It is not
in this repository. Without it, the HK-47 and screen modes say so and notes wait as encrypted audio. `pc/hk47.py` is about 130
lines, so you can point it at an assistant of your own.

**The voice.** The watch plays the MP3 as it comes, so the receiver asks HK-47 to bake its droid filter into the file.

**Fixed sounds.** The watch can play a short clip of your own at seven moments: when you pick the HK-47 or screen mode, when
a question has gone off (with or without a screenshot), when HK-47 fails, when a note is saved, when the watch finds the PC
and when you mute the PC from the watch. Put `.wav` or `.mp3` files of at most 400 kB in `~/.klockmick/ljud/<moment>/`. No audio ships with
Klockmick. If you own Knights of the Old Republic, `python pc\klockmick.py ljud` copies twelve of HK-47's lines from your
installed game into those folders. The watch stays silent on vibrate, during a recording and while the answer is read out.

**Both microphones.** Wispr listens to one microphone, and here that is the virtual cable. When you press Wispr's shortcut on the
keyboard, the receiver opens the PC's own microphone and passes it into the cable. It opened in 21 to
37 ms in my tests, and in 170 to 644 ms over 13 dictations in daily use.

## Requirements

- Windows 10 or 11 with Python 3.10 or later. Pairing also needs the packages `cryptography` and `cffi`.
- Wispr Flow on the PC.
- A Wear OS watch with Android 13 (API 33) or later. I have used it on one watch, a Galaxy Watch8 (SM-L330).
- [VB-CABLE](https://vb-audio.com/Cable/), a virtual audio cable. It installs a driver and needs administrator rights.
  VB-CABLE is donationware, and VB-Audio [asks for a licence](https://vb-audio.com/Services/licensing.htm) for professional use.
- `adb`, for the installation only: `winget install Google.PlatformTools`.
- The PC and the watch on the same wifi network.

## Setup

1. Install VB-CABLE and restart the PC. The installer may make the cable your default device in Windows. Change it back
   in the sound settings if it does.
2. On the watch, open **Settings > About watch > Software information** and tap **Software version** five times.
3. On the watch, open **Settings > Developer options** and turn on **ADB debugging**, **Wireless debugging** and
   **Turn off automatic Wi-Fi**.
4. On the PC, double-click `Installera på klockan.cmd` and follow the prompts. You approve your home network and type two
   addresses and a six-digit code from the watch.
5. The watch shows 16 digits. Type them on the PC before you touch the watch. A one-second press clears them for good, and
   then you have to run the installer again.
6. Hold a finger on the digits for a second and allow the microphone.
7. Turn off all three developer settings on the watch.
8. In Wispr Flow, open **Settings > General > Microphone > Change** and choose **CABLE Output (VB-Audio Virtual Cable)**.

**The PC can't reach the watch?** Compare the network names. `Home 5` and `Home 2.4` are two networks. With both devices
on 5 GHz my PC never got an answer from the watch, and moving the PC to 2.4 GHz solved it at once.

## Daily use

The receiver starts with Windows and sits as an icon in the notification area. The first time, double-click
`Starta Klockmick.cmd`.

1. Put the cursor where you want the text.
2. Open Klockmick on the watch. Hold the button until the watch vibrates, talk, and let go.

One dictation can last just under two minutes. The icon's menu has the microphone switch, the notes, the log, pause, autostart and a
check that everything is in place.

When the PC has a newer version of the watch app, the watch offers to install it. That needs no developer settings.

## Security

| Risk | What Klockmick does |
|---|---|
| Someone on the network listens in | All traffic after discovery runs over TLS 1.3. |
| A fake PC collects your voice | The watch accepts one certificate, compared byte for byte, before it sends anything. |
| A stranger's watch types on your PC | The PC accepts one client certificate. The private key is generated in Android Keystore and cannot be exported. |
| Another device poses as the watch during setup | You compare a 16-digit code derived from both certificates and a shared key. The PC stores no watch until the code matches. |
| The port is open on a café network | The PC listens only on networks you have approved, recognised by the router's MAC address and the subnet. |
| The microphone stays on | It is open only while you hold the button, for two minutes at most. The dictation ends when the screen turns off. |
| Text lands on a locked PC | The receiver refuses to start, or stops, when the screen is locked. |
| Your voice comes out of the speakers | The receiver plays only into devices it recognises as virtual cables. |
| Audio is kept | Dictations are never written to disk. A note is saved as audio only when it can't be turned into text at once. It is then encrypted with DPAPI and deleted after the text is written. |
| The PC's microphone is opened behind your back | The receiver opens it only while Wispr's shortcut is down or Wispr is listening, and plays it only into the cable. |
| The PC's microphone stays muted after a crash | The receiver remembers which microphones it muted and unmutes them at the next start. |
| A question is sent by mistake | Nothing goes to HK-47 until you have read the text on the watch and confirmed it. |
| A screenshot shows more than you meant to share | The watch says that a screenshot comes along before you confirm. Until then it exists only in the receiver's memory, and it is dropped if you discard the question. After you confirm, everything on that screen goes to the assistant, which here means Claude, and HK-47 keeps the image with its chat. |
| A fake update | The watch downloads only from the paired PC and compares a SHA-256. Android accepts only an app signed with the same key. |

The PC's private key is encrypted with a random password, and that password is protected by Windows DPAPI for your user
account. Keys and pairing live in `~/.klockmick`, outside this folder.

**What it does not protect against:** someone who already controls your Windows account, and someone on your wifi who
floods the port so that the watch can't connect. Wispr treats the audio as it treats any microphone. If you switch window
while you talk, Wispr types in the new window. If the PC locks halfway through a dictation, Wispr may type what you had
said so far when you unlock it.

I designed and tested this for my own use. Nobody outside the project has audited it.

## Protocol

TCP port 47810 carries the session. Every frame is one type byte, a two-byte length and the data.

| Type | Direction | Meaning |
|---|---|---|
| `0x01` | Watch to PC | Start recording, with the mode as an optional byte |
| `0x02` | Watch to PC | 640 bytes of audio, 20 ms of 16-bit PCM |
| `0x03` | Watch to PC | Stop |
| `0x05` | Watch to PC | Ping, every two seconds |
| `0x06` | Watch to PC | Hello, with the app's version |
| `0x07` | Watch to PC | Microphone on or off |
| `0x08`, `0x09`, `0x0B` | Watch to PC | Send, discard or read out the HK-47 text with this number |
| `0x0A` | Watch to PC | Ask for an app version |
| `0x0C` | Watch to PC | The HK-47 or screen mode was picked |
| `0x10` | PC to watch | Welcome, sent once the watch's key is verified |
| `0x11` | PC to watch | Pong |
| `0x13` | PC to watch | Result: sent, locked, no cable, no Wispr, busy, time limit, connection lost, error, no screenshot and a few more |
| `0x14` | PC to watch | State: locked, microphone, HK-47, offered app version |
| `0x15` | PC to watch | HK-47 text: what it heard, with or without a screenshot, waiting, answer or error |
| `0x16` | PC to watch | The answer as MP3, in pieces |
| `0x17`, `0x18` | PC to watch | App size and SHA-256, then the app in pieces |
| `0x19` | PC to watch | A fixed sound, in pieces |

The PC sends `0x14` and up only to a watch that has said hello, so version 1.0 of the watch app still works. Version 1.1 of the
watch app needs the 1.1 receiver, so update the PC first. Screen mode needs version 1.2 on both, because older watch apps
don't tell you that a screenshot comes along. Fixed sounds need version 1.3 on both.

The receiver closes the connection on an unknown type, a wrong length, or audio that arrives faster than real time.

UDP port 47811 answers discovery, for when the PC has a new address. The watch broadcasts 16 random bytes with an
HMAC-SHA256, and the PC replies with its port and an HMAC over the same random bytes. An address found this way still has
to pass the TLS check.

## Commands

| Command | What it does |
|---|---|
| `pythonw pc\klockmick.py bakgrund` | Starts the receiver as an icon |
| `python pc\klockmick.py` | Starts it in the window, with the log on screen. If you log out of Windows with the microphones muted, this mode unmutes them at the next start |
| `python pc\klockmick.py autostart` | Starts it with Windows. `autostart av` turns that off |
| `python pc\klockmick.py installera` | Installs the watch app and pairs it |
| `python pc\klockmick.py kontroll` | Checks Wispr, shortcut, cable, microphones, HK-47, pairing and network. Presses no keys |
| `python pc\klockmick.py nät` | Approves the network you are on |
| `python pc\klockmick.py ljud [game folder]` | Copies HK-47's lines from your own Knights of the Old Republic into `~/.klockmick/ljud` |
| `python pc\klockmick.py glöm` | Deletes the pairing, the PC's keys and the approved networks |

## Build and test

`Klockmick.apk` is included and signed with my key. To build it yourself you need JDK 17 or later (`JAVA_HOME`) and the
Android SDK with `platforms/android-36` and build-tools 36 (`ANDROID_HOME`):

```powershell
python bygg.py
```

The script calls `aapt2`, `javac`, `d8`, `zipalign` and `apksigner` directly and downloads nothing. The first build creates
your own signing key in `~/.klockmick/signering`. An app signed with another key can't be updated in place, so uninstall
the old one first.

The tests need `pytest` and `cryptography`:

```powershell
python -m pytest test
```

157 tests run the receiver over real TLS on localhost, with simulated keys and audio. They cover a fake PC, a fake watch, a
relay that flips a byte, a slow handshake, malformed frames, a screen that locks mid-sentence, a lost connection, a crash
with the microphone muted and an assistant that never answers. They press no keys and open no microphone. The watch app has no unit tests.

## Project layout

| Path | Content |
|---|---|
| `pc/klockmick.py` | Entry point and commands |
| `pc/server.py` | TLS server, frame parser and discovery replies |
| `pc/diktering.py` | One dictation: shortcut down, audio out, shortcut up |
| `pc/mottagare.py`, `pc/ikon.py`, `pc/autostart.py` | The running receiver, its icon and menu, start with Windows |
| `pc/nav.py` | Sends each mode to the right place and tells the watch how the PC is doing |
| `pc/genomslapp.py` | Passes the PC's microphone into the cable |
| `pc/mikrofon.py`, `pc/com.py` | Mutes microphones through Core Audio, with COM through `ctypes` |
| `pc/hk47.py`, `pc/anteckningar.py` | The assistant client and the notes |
| `pc/klipp.py` | Fixed sounds: picks a clip for a moment and copies the lines from the game |
| `pc/skarmbild.py` | Screenshot of the monitor with the active window, as PNG through GDI |
| `pc/uppdatering.py` | The app version the PC offers the watch |
| `pc/win.py` | Windows calls through `ctypes`: keys, audio, lock state, DPAPI |
| `pc/natverk.py` | Network approval and signed discovery |
| `pc/identitet.py` | Keys, certificates and pairing |
| `pc/installera.py` | Guided installation over adb |
| `klocka/` | The watch app |
| `test/` | Tests and a simulated PC |

## Status and limitations

- Works since 20 December 2026 on my own setup: Windows 11, Galaxy Watch8, Wispr Flow and VB-CABLE.
- Windows only.
- Version 1.2 has been on my watch since 22 December 2026. The watch updated itself from 1.1. Dictation and screen mode
  work there. Notes, the HK-47 mode and the microphone switch have so far run only in an Android emulator and in the tests.
- Version 1.3 adds the fixed sounds and the droid filter. It has been on my watch since 22 December 2026, and the fixed sound
  plays there when I open the HK-47 mode. The other six occasions have so far run only in an Android emulator and in the tests.
- Screen mode used Wispr Lens in version 1.1 and never worked on Flow Basic, where Wispr refuses Lens. Version 1.2 asks HK-47
  instead.
- With several monitors, the screenshot shows the one with the active window.
- Klockmick has to be open on the watch.
- Passing the PC's microphone to Wispr requires a running receiver. Quit it, and Wispr only hears the watch.

The idea comes from [WristMic](https://github.com/deeeeeboy415/wristmic) (MIT). The code here is written from scratch.
Klockmick has no connection to Wispr, Samsung or VB-Audio.

## Licence

I have not chosen an open source licence, so ordinary copyright applies. You are welcome to read the code. Ask me before
you reuse it.
