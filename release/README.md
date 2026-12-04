# Project NDS

A custom, editable Nintendo DS emulator frontend for a university project. The CPU, memory, GPU, audio generation and cartridge emulation are provided by the **melonDS DS libretro core** (Jesse Talavera and the upstream melonDS contributors). This project is not an original implementation of those hardware components. The custom work is the frontend, native core adapter, frame scheduling, display layouts, input mapping, sound buffering, save management and setup.

## Release numbering

Stable releases are displayed as v1.0, v1.1, …, v1.9, v2.0, and so on. The `VERSION` file, GitHub tags and update manifests retain three numeric components (for example, `1.0.0` / `v1.0.0`) for compatibility with existing automatic updaters. Nonzero patch versions, if needed, are displayed in full. Earlier 0.2.x releases remain unchanged.

## Start on Windows 10/11 x64

1. Extract the entire ZIP to a writable local directory (not Program Files).
2. Install **64-bit Python 3.11 or 3.12** from https://www.python.org/downloads/windows/ if Python is not already installed. Enable the Python launcher in its installer.
3. Double-click `START_WINDOWS.bat`. Internet access is needed on the first run to install pygame-ce and NumPy and download the melonDS DS core from the official Libretro buildbot. A downloaded core is kept in `cores/` and not silently updated. `cores/download.txt` records its source URL and hash for reproducibility (not an independently authenticated checksum).
4. Click Open and choose your own legally obtained `.nds` game image, or drag it into the application. Already-patched ROM hacks are opened the same way as other ROMs. No ROMs or proprietary BIOS images are included. If required by the game, put your own dumped BIOS/firmware in `system/` per the upstream documentation.

If the automatic core download fails, get the Windows x86-64 release from https://github.com/JesseTG/melonds-ds/releases or https://buildbot.libretro.com/nightly/windows/x86_64/latest/ and extract **melondsds_libretro.dll** into `cores/`. Reopen the batch file. If DLL dependencies are missing, install the current Microsoft Visual C++ x64 redistributable or follow the release instructions.

Linux x86-64 developer setup (untested GUI): `python3 -m venv .venv`, `source .venv/bin/activate`, `pip install -r requirements.txt`, `python setup_core.py`, `python app.py`. A working Tk and graphical environment are required.

## Controls

| DS | Default keyboard |
|---|---|
| A/B | X/Z |
| X/Y | S/A |
| L/R | Q/W |
| Start/Select | Enter/Backspace |
| D-pad | Arrow keys |
| Touch | Left mouse button on lower screen |
| Open ROM | F1 |
| Pause/resume | Tab |
| Save/load state | F5/F8 |
| Layout | F6 |
| Fast-forward | F7 (2×, audio muted) |
| Fullscreen | F11 |
| Reload theme/key mapping | F12 |

The toolbar also exposes these actions plus Reset. Saves are raw cartridge save RAM (`saves/*.srm`) written atomically, periodically and on a clean exit. Use the game's normal Save command and exit normally. Each save name contains the ROM SHA-256 prefix, preventing ROM hacks with different content from accidentally sharing the same save. State files live in `states/`; state load may rewind in-game save RAM. Back up your files first. State compatibility between core versions is not promised. A save with a conflicting size is preserved rather than overwritten. This is not a save converter.

## Mixed-device bindings

Settings → Controls lists two interchangeable bindings for each DS button, stylus tap, emulator hotkey, and each of the ten individual save and load slots. Click either binding to record a keyboard key/chord or controller input. Right-click to clear or choose a controller input by name. Existing keyboard and controller assignments migrate into the two slots; existing Shift/Ctrl (or customized modifier) save/load chords are preserved as individually editable shortcuts. Hotkeys trigger once per press, including when the game is paused. Shared inputs are highlighted; remove an existing DS assignment if you want a controller button exclusively for a hotkey. By default the directional bindings combine the left stick and D-pad, and the right stick remains the virtual stylus.

## Controller touchscreen

With a mapped dual-stick controller connected, the left stick and D-pad send Nintendo DS directional buttons. The right stick moves a virtual stylus on the touch display; click R3 to tap or hold it while moving to drag. Settings → Controls allows disabling the stylus, adjusting its speed/dead zone, and rebinding either Stylus tap slot. The cursor is independent of the Windows mouse and follows rotated/custom layouts. SDL controller mappings identify the actual stick axes and R3; unrecognized six-axis devices may need a supported SDL controller mapping.

### DualSense touchpad halves

Controller mappings include Touchpad Left and Touchpad Right, which respond to finger contact without pressing the physical button. A finger stays assigned to its initial half until lifted; quick taps are retained for input polling. Touchpad Click remains a separate physical button when SDL exposes it. Click a binding to record a half, or right-click it to select its name. To assign the physical click, choose Touchpad Click in the controller input menu. If Bluetooth contact events do not register, enable Bluetooth touchpad support under Controls and restart; this can temporarily affect other DirectInput games until the controller is power-cycled. USB is a useful alternative. Virtual Xbox controllers may not expose touchpad data.

## Customization

- `theme.json`: title/subtitle, palette, screen spacing, initial window size, scaling filter, key mappings, volume, and initial core option overrides. Change colors/text/key bindings and press **F12** while running. Window size and audio/core options apply when the relevant window or game is restarted. JSON must remain valid.
- `app.py`: all toolbar, layout, gameplay drawing, input and audio code. The default layout expects stacked 256×192 displays from the core; layouts are rearranged in the frontend. The software renderer is used for straightforward integration. Edit this file and restart the program for structural changes.
- `core.py`: standalone libretro C ABI adapter using ctypes. It exposes native frames, audio, button and pointer callbacks, core options, RAM and state functions. It does not contain a Nintendo CPU interpreter. It should not need GUI changes.
- `core_options_available.json`: generated on successful ROM load, describes the core's actual option keys and valid values. Add desired values to `theme.json` under `core_options` and reopen the game. Keep core geometry at the default stacked-screen layout and software rendering for the custom screen layout and touch mapping. Other core layouts are not supported by the custom touchscreen mapping.
- `setup_core.py`: downloader. To pin a version for submission, retain the exact tested DLL and record the upstream release and checksum; do not rely on a fresh nightly for the final evaluation.

## Architecture

```
User interface (app.py) <--> Core adapter (core.py) <--> melonDS DS DLL
   keyboard / pointer         libretro callbacks          ARM7 / ARM9
   layout / scaling           ROM loading                  memory / GPU
   frame pacing / audio       saves / states               cartridge / sound
```

The frontend uses the core-reported native frame rate and requests frames at that rate, usually ~59.898 Hz. The core supplies the pixel buffer and PCM samples; the frontend converts 15/16/32-bit pixel formats into RGB and scales the image. The 2× speed control requests double the native number of frames and mutes audio. This is not an FPS-unlock patch for games.

## Verification and limitations

This is a prototype, **not a flawless or gameplay-verified release**. The development environment has no access to the actual core binary, pygame, Windows GUI or game ROMs. Python syntax and a compiled native mock-core integration test have passed. The mock verifies ROM handoff, core option negotiation, callbacks for video/audio/input, save RAM persistence and state serialization; it cannot verify emulation or Windows UI. See `TESTING.md` for actual acceptance tests. The project does not yet implement hardware-rendered upscaling, controller support, networking, microphone input, trading, DSi mode configuration, IPS/xdelta patching, or the full libretro optional interface. Software audio buffering, touch mapping and actual core compatibility must be tested on the target PC. If the custom frontend fails with a title, verify the same ROM in official standalone melonDS before diagnosing this frontend. An upstream bug cannot be fixed solely by changing the GUI.

## Attribution and academic honesty

This is a custom frontend for an existing emulator core, not a claim that the student wrote Nintendo DS emulation from scratch. Confirm that using an existing core and AI-assisted frontend code is permitted by the university. The project source is offered under GPL-3.0-or-later, consistent with the upstream core. The core is downloaded separately and is GPLv3; retain its upstream notices and provide corresponding source in accordance with the GPL if redistributing a binary. The upstream projects are not affiliated with this school project. No commercial games, ROM patches or Nintendo firmware are distributed.

References:
- https://github.com/JesseTG/melonds-ds — libretro port, source and releases
- https://github.com/melonDS-emu/melonDS — upstream emulator, source and license
- https://docs.libretro.com/library/melonds_ds/ — core documentation
- https://github.com/libretro/RetroArch/blob/master/libretro-common/include/libretro.h — ABI definitions
- https://mgba-emu.github.io/gbatek/ — Nintendo DS hardware documentation
