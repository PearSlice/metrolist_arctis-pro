# Changelog

## 0.3.0 - 2026-12-28

- The `.exe` can update itself from GitHub at each start. Setup asks whether it should. If you already have settings, this stays off until you run `setup` again.
- Messages and crash details are also written to a log file, next to the settings.
- The `.exe` shows its version when it starts.
- The `.exe` is about 5 MB smaller.
- The README covers updates, the log file, and how to remove the program.

Version 0.2.0 and older can't update themselves, so download this version by hand.

## 0.2.0 - 2026-12-28

- Shows the time of day at the top right.
- The `.exe` has its own icon.
- The `.exe` shows PearSlice, its version and a description in its file properties.
- The README explains the warning that Windows shows for the `.exe`, and where the settings are stored.

## 0.1.0 - 2026-12-28

First release.

- Shows the song that Metrolist is playing on the base station's screen, using Metrolist's remote API.
- Draws over USB, or through SteelSeries GG with its own layout. Falls back to USB when GG isn't running.
- The base station's wheel skips to the next song, and plays or pauses.
- Windows `.exe` that needs neither Python nor uv, and can start with Windows.
- Tested with the Arctis Nova Pro Wireless only.
