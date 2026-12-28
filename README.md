# metrolist_arctis-pro

Shows what [Metrolist](https://github.com/MetrolistGroup/Metrolist) is playing on the screen of a SteelSeries Arctis Nova Pro base station. The base station's wheel skips songs and plays or pauses. It uses Metrolist's own remote API, so nothing else is needed.

This is an unofficial project by PearSlice. It is not made or endorsed by Metrolist or SteelSeries.

## Set up

1. Install [uv](https://docs.astral.sh/uv/).
2. In Metrolist (Android or desktop), open **Integrations > Remote API** and turn it on. If Metrolist runs on another device, also turn on **Allow other devices**.
3. Choose **Add client** and copy the token.
4. Run `uv run metrolist_arctis_pro.py setup` and enter the address, for example `http://192.168.1.20:8765`, and the token.
5. Run `uv run metrolist_arctis_pro.py`.

With the `.exe` you don't need uv: open it, and it asks for the settings the first time.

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

## Build the .exe and start it with Windows

GitHub builds the `.exe` on every push to `main`. To download it, open the latest run under **Actions** and choose `metrolist_arctis-pro` under **Artifacts**. To build it yourself instead:

1. Run `powershell -ExecutionPolicy Bypass -File build.ps1`. This makes `dist\metrolist_arctis-pro.exe`.
2. Move the `.exe` to a folder where it can stay, and open it once to enter the settings.
3. Run `metrolist_arctis-pro.exe startup-on` in that folder. It then starts minimized each time you sign in.

`startup-off` undoes step 3. Run `startup-on` again if you move the file. The `.exe` isn't signed, so Windows may warn people who download it.

## Good to know

- The normal screen comes back a minute after you pause, when nothing is loaded, and when you stop the program. It also shows for a few seconds when you change the volume.
- The wheel press and the back button send nothing to the computer. On the headset, the power button only reports noise cancelling and the microphone button only reports mute.
- If your model sends play/pause, next or previous as media keys, those also go to Metrolist while it has a song loaded.
- Tested on Windows with the Arctis Nova Pro Wireless (`1038:12e0`). The other Nova Pro models in the script are untested.
- `uv run metrolist_arctis_pro.py buttons` prints what your buttons send. `demo` draws a sample song over USB, and `demo --screen gg` draws one through GG.

The screen protocol comes from [ggoled](https://github.com/JerwuQu/ggoled).

## Tests

`uv run --with hidapi --with pillow python -m unittest`
