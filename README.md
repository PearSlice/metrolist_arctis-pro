# metrolist_arctis-pro

Shows what [Metrolist](https://github.com/MetrolistGroup/Metrolist) is playing on the screen of a SteelSeries Arctis Nova Pro base station. The base station's wheel skips songs and plays or pauses. It uses Metrolist's own remote API, so nothing else is needed.

This is an unofficial project by PearSlice. It is not made or endorsed by Metrolist or SteelSeries.

## Set up

First, get a token from Metrolist (Android or desktop):

1. Open **Integrations > Remote API** and turn it on. If Metrolist runs on another device, also turn on **Allow other devices**.
2. Choose **Add client** and copy the token.

### With the .exe (recommended)

1. Download `metrolist_arctis-pro.exe` from the [latest release](https://github.com/PearSlice/metrolist_arctis-pro/releases/latest) and put it in a folder where it can stay.
2. Open it. The first time, it asks for Metrolist's address, for example `http://192.168.1.20:8765`, and the token.

The `.exe` isn't signed, so Windows may warn you before it opens.

To start it minimized each time you sign in to Windows, open a terminal in that folder and run `.\metrolist_arctis-pro.exe startup-on`. `startup-off` undoes this. Run `startup-on` again if you move the file.

### With uv

1. Install [uv](https://docs.astral.sh/uv/) and download this repository.
2. Run `uv run metrolist_arctis_pro.py setup` and enter the address and the token.
3. Run `uv run metrolist_arctis_pro.py`.

The commands below work both ways: write them after `.\metrolist_arctis-pro.exe` or `uv run metrolist_arctis_pro.py`.

### Settings

The settings are saved in `.metrolist_arctis-pro.toml` in your home folder. The token is stored there as plain text, and Metrolist's API is plain HTTP, so use it only on a network you trust.

## Choose how to draw

Setup asks whether to draw over USB or through SteelSeries GG. To change it later, run `setup` again and press Enter to keep the rest, or set `screen = "usb"` or `screen = "gg"` in the settings file. `--screen usb` or `--screen gg` overrides it for one run.

| | USB (default) | SteelSeries GG |
|---|---|---|
| Needs GG running | No | Yes |
| Listed in GG as Metrolist | No | Yes |
| Shows | Title, artist, play/pause, time, progress bar | Artist, larger title, thin progress bar |
| Scrolling | Smoother | About 9 pictures a second |

If GG isn't running, the song is drawn over USB until GG answers. The wheel always uses USB. GG doesn't tell the program whether it shows the song, so if nothing appears, check that Metrolist is turned on in GG's list of apps.

## Use the wheel

Press the wheel to switch it from volume to ChatMix, then turn it:

- **Right:** next song
- **Left:** play or pause

One turn counts once, however many notches it has. Press the wheel again to go back to volume.

This replaces the wheel's game/chat balance while Metrolist has a song loaded, and may conflict with ChatMix in SteelSeries Sonar. To keep the balance, answer no in the setup or set `wheel = false` in the settings file. Stop the program with Ctrl+C or by closing its window. Ending it in Task Manager can leave ChatMix mode on until the next run.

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
