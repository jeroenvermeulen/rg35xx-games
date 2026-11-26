# RG35XX games

Small games for the Anbernic RG35XX-2024 running [Knulli](https://knulli.org).

## Neon Bricks

A neon brick-breaker written in Python with pygame. It installs as a game of Knulli's **Pygame** system, which already includes pygame, so there's nothing to compile.

- 8 hand-made levels, then endless generated ones
- Bricks: cyan = 1 hit, pink = 2 hits, gold = 3 hits, steel can't be broken, red explosive bricks chain-react
- Combos raise a score multiplier (x2 to x5)
- Power-ups: **W**ide, **M**ulti-ball, **L**aser, **C**atch, **S**low, **+** extra life
- Extra life every 10,000 points; the high score is saved on the device
- All sound effects are generated at startup, so there are no asset files

| Action | Handheld | Keyboard |
|---|---|---|
| Move paddle | D-pad / stick | Arrow keys |
| Move faster | Hold L1 / R1 | Hold Shift |
| Launch ball / fire laser / confirm | A | Space / Z |
| Pause menu | Start | Enter / Esc |
| Quit | Select + Start (or Knulli's exit hotkey) | Backspace + Enter |

### Install

With SSH enabled on the device (Knulli: Network Settings):

```sh
./deploy.sh                                  # root@knulli.local
KNULLI_HOST=root@192.168.0.192 ./deploy.sh   # or use a specific host
```

The script copies the game to `/userdata/roms/pygame/neonbricks/neonbricks.pygame`. It then renders a cover image, adds the game to the Pygame `gamelist.xml` (backing it up to `gamelist.xml.before-neonbricks` first) and asks EmulationStation to reload its game list. Look for the game under **Pygame**.

Knulli's Pygame system also turns controller buttons into key presses (Select becomes Space, Start becomes Enter, and so on). While a controller is connected the game ignores the keyboard, except for Alt+F4, Knulli's exit hotkey, so presses don't count twice.

If the device doesn't have your SSH key, the script asks for the password. To use `sshpass` instead, run `export SSHPASS=...` first.

### Develop

```sh
python3 neonbricks/neonbricks.pygame --windowed                             # needs pygame 2
python3 neonbricks/neonbricks.pygame --headless --autoplay --frames 20000   # smoke test, no display needed
python3 neonbricks/neonbricks.pygame --screenshot shot.png
```

When the game is started from EmulationStation, its errors go to `/userdata/system/logs/es_launch_stderr.log` on the device.
