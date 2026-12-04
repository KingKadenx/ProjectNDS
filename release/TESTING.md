# Acceptance test checklist

Record the OS, Python version, core version and SHA-256, ROM name/revision/hash, emulator frontend version, pass/fail, and notes. All game tests below are **not run**. Use legitimate game images; ROM hack tests require a compatible, already patched image. Do not treat successful boot as full compatibility.

| Game | Boot | Movement/battle | Normal save & reopen | State save/load | Longer session |
|---|---|---|---|---|---|
| Pokémon Diamond | Not run | Not run | Not run | Not run | Not run |
| Pokémon Pearl | Not run | Not run | Not run | Not run | Not run |
| Pokémon Platinum | Not run | Not run | Not run | Not run | Not run |
| Pokémon HeartGold | Not run | Not run | Not run | Not run | Not run |
| Pokémon SoulSilver | Not run | Not run | Not run | Not run | Not run |
| Pokémon Black | Not run | Not run | Not run | Not run | Not run |
| Pokémon White | Not run | Not run | Not run | Not run | Not run |
| Pokémon Black 2 | Not run | Not run | Not run | Not run | Not run |
| Pokémon White 2 | Not run | Not run | Not run | Not run | Not run |
| Boundless Black 2 | Not run | Not run | Not run | Not run | Not run |
| Renegade Platinum | Not run | Not run | Not run | Not run | Not run |
| Blaze Black 2 Redux | Not run | Not run | Not run | Not run | Not run |
| Volt White 2 Redux | Not run | Not run | Not run | Not run | Not run |

For each title: reach the title screen, begin a new game, check buttons, navigate touch menus, enter a battle and confirm EXP progression, test sound, save in-game, exit, relaunch and check persistence. Test both default layout and horizontal layout, then test state save/load and return to normal speed. Check for freezes during transitions and after 30–60 minutes. For hacks, verify any modified encounters or progression and the base ROM revision expected by the patch author. Multiplayer and peripheral-dependent content are out of scope for this build. Pokémon titles for GBA/3DS/Switch are different systems, not within this project's scope.

## Automated test performed in development

Run `python tests/test_core.py` in an environment with a C compiler (`cc`) on Linux. It creates a temporary synthetic libretro shared library, performs the adapter test and deletes all temporary files. The fake cartridge is not a real Nintendo game. `python -m py_compile app.py core.py setup_core.py` checks Python syntax. The Windows frontend and real melonDS core still require testing.

## If something fails

Open from the batch file rather than hiding its console. Save any console traceback, exact steps, ROM revision/hash and the core source/hash. Compare with standalone melonDS using the same legitimate ROM image and a separate backup of the save. If the standalone emulator works and this one fails, the frontend adapter likely needs changes. If both fail, check the ROM patch instructions and upstream compatibility issues. Do not overwrite your only save while troubleshooting.
