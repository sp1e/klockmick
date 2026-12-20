# Klockmick

Use a Galaxy Watch as the microphone for [Wispr Flow](https://wisprflow.ai) on a Windows PC. Hold the button on the
watch, talk, let go. Wispr types the text where your cursor is.

I built it to dictate away from the laptop without sending my voice unencrypted across the wifi. It has two parts: a watch app in plain Java (29 kB, no Gradle, no libraries) and a
receiver in Python that uses nothing outside the standard library once the watch is paired.

The app, the code comments and the prompts are in Swedish. The Swedish user guide is [LÄS MIG.md](L%C3%84S%20MIG.md).
This README covers the same ground in English.

## Contents

- [How it works](#how-it-works)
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

1. Double-click `Starta Klockmick.cmd` and leave the window open.
2. Put the cursor where you want the text.
3. Open Klockmick on the watch. Hold the button until the watch vibrates, talk, and let go.

One dictation can last just under two minutes. To dictate with the PC's own microphone, switch microphone in Wispr and
switch back afterwards.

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
| Audio is kept | Neither side writes audio to disk. If the connection drops, the dictation is over. |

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
| `0x01` | Watch to PC | Start a dictation |
| `0x02` | Watch to PC | 640 bytes of audio, 20 ms of 16-bit PCM |
| `0x03` | Watch to PC | Stop |
| `0x05` | Watch to PC | Ping, every two seconds |
| `0x10` | PC to watch | Welcome, sent once the watch's key is verified |
| `0x11` | PC to watch | Pong |
| `0x13` | PC to watch | Result: sent, locked, no cable, no Wispr, busy, time limit, connection lost or error |

The receiver closes the connection on an unknown type, a wrong length, or audio that arrives faster than real time.

UDP port 47811 answers discovery, for when the PC has a new address. The watch broadcasts 16 random bytes with an
HMAC-SHA256, and the PC replies with its port and an HMAC over the same random bytes. An address found this way still has
to pass the TLS check.

## Commands

| Command | What it does |
|---|---|
| `python pc\klockmick.py` | Starts the receiver |
| `python pc\klockmick.py installera` | Installs the watch app and pairs it |
| `python pc\klockmick.py kontroll` | Checks Wispr, shortcut, cable, pairing and network. Presses no keys |
| `python pc\klockmick.py nät` | Approves the network you are on |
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

59 tests run the receiver over real TLS on localhost, with simulated keys and audio. They cover a fake PC, a fake watch, a
relay that flips a byte, a slow handshake, malformed frames, a screen that locks mid-sentence and a lost connection. They
press no keys and open no microphone. The watch app has no unit tests.

## Project layout

| Path | Content |
|---|---|
| `pc/klockmick.py` | Entry point and commands |
| `pc/server.py` | TLS server, frame parser and discovery replies |
| `pc/diktering.py` | One dictation: shortcut down, audio out, shortcut up |
| `pc/win.py` | Windows calls through `ctypes`: keys, audio out, lock state, DPAPI |
| `pc/natverk.py` | Network approval and signed discovery |
| `pc/identitet.py` | Keys, certificates and pairing |
| `pc/installera.py` | Guided installation over adb |
| `klocka/` | The watch app |
| `test/` | Tests and a simulated PC |

## Status and limitations

- Works since 20 December 2026 on my own setup: Windows 11, Galaxy Watch8, Wispr Flow and VB-CABLE.
- Windows only.
- Wispr listens to one microphone at a time, so you switch by hand between the watch and the PC's microphone.
- Klockmick has to be open on the watch, and the receiver window has to be open on the PC.

The idea comes from [WristMic](https://github.com/deeeeeboy415/wristmic) (MIT). The code here is written from scratch.
Klockmick has no connection to Wispr, Samsung or VB-Audio.

## Licence

I have not chosen an open source licence, so ordinary copyright applies. You are welcome to read the code. Ask me before
you reuse it.
