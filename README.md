# metrolist_arctis-pro

Shows what [Metrolist](https://github.com/MetrolistGroup/Metrolist) is playing on the screen of a SteelSeries Arctis Nova Pro base station. The base station's wheel skips songs and plays or pauses. It uses Metrolist's own remote API, so nothing else is needed.

This is an unofficial project by PearSlice. It is not made or endorsed by Metrolist or SteelSeries.

## Set up

First, get a token from Metrolist (Android or desktop):

1. Open **Integrations > Remote API** and turn it on. If Metrolist runs on another device, also turn on **Allow other devices**.
2. Choose **Add client** and copy the token.

### With the .exe (recommended)

1. Download `metrolist_arctis-pro.exe` from the [latest release](https://github.com/PearSlice/metrolist_arctis-pro/releases/latest) and put it in a folder where it can stay.
2. Open it. The first time, it asks for Metrolist's address, for example `http://192.168.1.20:8765`, and the token. It also asks whether to use the wheel, how to draw, and whether to [update itself](#updates).

**If Windows shows a warning:** the `.exe` isn't signed, because a certificate costs money, so Windows says "Windows protected your PC" and "Unknown publisher". If you downloaded it from the release page above, choose **More info**, then **Run anyway**. Some PCs block unsigned programs completely, for example with Smart App Control. On those, use uv instead of turning the protection off.

To start it minimized each time you sign in to Windows, open a terminal in that folder and run `.\metrolist_arctis-pro.exe startup-on`. `startup-off` undoes this. Run `startup-on` again if you move the file.

### With uv

1. Install [uv](https://docs.astral.sh/uv/) and download this repository.
2. Run `uv run metrolist_arctis_pro.py setup` and enter the address and the token.
3. Run `uv run metrolist_arctis_pro.py`.

The commands below work both ways: write them after `.\metrolist_arctis-pro.exe` or `uv run metrolist_arctis_pro.py`.

## Choose how to draw

Setup asks whether to draw over USB or through SteelSeries GG. To change it later, run `setup` again and press Enter to keep the rest, or set `screen = "usb"` or `screen = "gg"` in the settings file. `--screen usb` or `--screen gg` overrides it for one run.

| | USB (default) | SteelSeries GG |
|---|---|---|
| Needs GG running | No | Yes |
| Listed in GG as Metrolist | No | Yes |
| Shows | Title, time of day, artist, play/pause, song time, progress bar | Artist, time of day, larger title, thin progress bar |
| Scrolling | Smoother | About 9 pictures a second |

If GG isn't running, the song is drawn over USB until GG answers. The wheel always uses USB. GG doesn't tell the program whether it shows the song, so if nothing appears, check that Metrolist is turned on in GG's list of apps.

## Use the wheel

Press the wheel to switch it from volume to ChatMix, then turn it:

- **Right:** next song
- **Left:** play or pause

One turn counts once, however many notches it has. Press the wheel again to go back to volume.

This replaces the wheel's game/chat balance while Metrolist has a song loaded, and may conflict with ChatMix in SteelSeries Sonar. To keep the balance, answer no in the setup or set `wheel = false` in the settings file. Stop the program with Ctrl+C or by closing its window. Ending it in Task Manager can leave ChatMix mode on until the next run.

## Updates

Setup asks whether the `.exe` should update itself. To change this later, run `setup` again or set `update` in the settings file. If it's on, it asks GitHub for the latest release each time it starts. If there is a newer one, it downloads it, compares it with the checksum on GitHub, checks that it starts, and then continues with the new version. The folder must allow changes, so don't put the `.exe` in `Program Files`.

If GitHub can't be reached or anything goes wrong, the current version just runs. The previous version stays beside it as `metrolist_arctis-pro.old.exe` until the next start.

Version 0.2.0 and older can't update themselves, so download 0.3.0 or later by hand once, then run `setup` to turn updates on. With uv, download this repository again.

## Where the settings are stored

Setup saves them in one file in your home folder, for the `.exe` and for uv alike:

`C:\Users\<your name>\.metrolist_arctis-pro.toml`

To open it, run `notepad $HOME\.metrolist_arctis-pro.toml` in PowerShell. Restart the program after a change.

| Setting | Meaning | If left out |
|---|---|---|
| `url` | Address of Metrolist | `"http://127.0.0.1:8765"` |
| `token` | Client token from Metrolist | Required |
| `wheel` | `true` if the wheel controls Metrolist | `true` |
| `screen` | `"usb"` or `"gg"` | `"usb"` |
| `update` | `true` if the `.exe` updates itself | `false` |

The token is stored as plain text, so don't share this file. Metrolist's API is plain HTTP, so use it only on a network you trust.

## Log file

While it runs, the program writes its messages with the time to `C:\Users\<your name>\.metrolist_arctis-pro.log`, next to the settings. If it crashes, the details are there too. It keeps at most about 1 MB: at 500 KB the file becomes `.metrolist_arctis-pro.log.1`, which replaces the one before.

The log can contain Metrolist's address, but not the token or the songs you play. To follow it, run `Get-Content $HOME\.metrolist_arctis-pro.log -Wait -Tail 20` in PowerShell.

## Remove the program

1. If it starts with Windows, run `.\metrolist_arctis-pro.exe startup-off`.
2. Stop it and delete the `.exe`, and `metrolist_arctis-pro.old.exe` if it's there.
3. In your home folder, delete `.metrolist_arctis-pro.toml`, `.metrolist_arctis-pro.log` and `.metrolist_arctis-pro.log.1`.
4. In Metrolist, remove the client under **Integrations > Remote API**. In GG, remove Metrolist from the list of apps.

## Good to know

- The normal screen comes back a minute after you pause, when nothing is loaded, and when you stop the program. It also shows for a few seconds when you change the volume.
- The wheel press and the back button send nothing to the computer. On the headset, the power button only reports noise cancelling and the microphone button only reports mute.
- If your model sends play/pause, next or previous as media keys, those also go to Metrolist while it has a song loaded.
- Tested on Windows with the Arctis Nova Pro Wireless (`1038:12e0`). The other Nova Pro models in the script are untested.
- `buttons` prints what your buttons send. `demo` draws a sample song over USB, and `demo --screen gg` draws one through GG.

The screen protocol comes from [ggoled](https://github.com/JerwuQu/ggoled).

## Development

- **Tests:** `uv run --with hidapi --with pillow python -m unittest`
- **Build the `.exe`:** `powershell -ExecutionPolicy Bypass -File build.ps1`, which puts it in `dist`. GitHub also builds it on every push to `main`, under **Actions**.
- **Release:** add a section for the version to [CHANGELOG.md](CHANGELOG.md), then push a tag such as `v0.2.0`. GitHub publishes the release.

## License

You may use this software and change it for yourself, but not distribute it. It comes without any warranty, and you use it at your own risk. See [LICENSE](LICENSE).
