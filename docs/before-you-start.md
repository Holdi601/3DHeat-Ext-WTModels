---
title: Before you start
nav_order: 1.5
---

# Before you start

New to the command line? This page takes you from nothing to a first run.
It takes about fifteen minutes, once. (The [standalone program](index.md#the-standalone-program-no-python-needed)
needs none of this: unpack it and start it.)

## 1. Install Python

This tool needs **Python 3.10 or later**.

- **Windows:** download Python from [python.org/downloads](https://www.python.org/downloads/)
  and run the installer. On its first screen, tick **Add python.exe to PATH**,
  then click **Install Now**.
- **macOS and Linux:** Python 3 is often there already. Where these pages say
  `python`, type `python3`.

## 2. Open a terminal

A terminal is a window where you type commands.

- **Windows:** press the Windows key, type `powershell` and press Enter.
- **macOS:** open **Terminal**. **Linux:** open your terminal program.

## 3. Install the tool

Type this and press Enter:

```bash
python -m pip install https://github.com/Holdi601/3DHeat-Ext-WTModels/archive/refs/tags/v0.6.0.zip
```

You should see, at the end: `Successfully installed heat3d-wt-models-...`
(and `heat3d-ext-warthunder-...`, the War Thunder reader, with it).

## 4. Check what is found

```bash
heat3d-wt-models check
```

You should see something like:

```text
War Thunder: D:\Games\Steam\steamapps\common\War Thunder
Oodle:       D:\Games\Steam\steamapps\common\War Thunder\<oodle library>
output:      C:\Users\<you>\AppData\Local\3DHeat\levels\model-packs\warthunder
```

A line starting with `MISSING` says what to fix (see below). Next:
[build the pack](build.md).

## How to read the commands on these pages

| You see | It means |
|---|---|
| `<unit>` | a placeholder: type your own value instead, without the `< >` |
| `[--force]` | optional: leave it out, or type it as shown |
| `# a note` | a comment for you: do not type it |
| `"C:\My Files\x"` | put a path that has spaces in quotes |

## When something goes wrong

| The message | What to do |
|---|---|
| `'python' is not recognized` | Python is not installed, or the PATH box was not ticked: install it again and tick it (or type `py` instead of `python`). |
| `'heat3d-wt-models' is not recognized` | Run step 3 again, or type `python -m heat3d_wt_models` instead of `heat3d-wt-models`: it does the same. |
| `MISSING  War Thunder: not found` | Give the game's folder (the one with `aces.vromfs.bin`): `--game "D:\Games\War Thunder"`, or set `HEAT3D_WT_GAME` to it. |
| `MISSING  Oodle: ...` | Some game data is Oodle-compressed; the game ships the library that decodes it. Set `HEAT3D_OODLE` to that file in your install. |
| `MISSING  output: ...` | Give `--out <folder>`, or set `HEAT3D_LEVELS` to your 3DHeat levels folder. |
| anything else | Read the last line of the message, then open an issue on GitHub with it. |

Every command ends with an **exit status**: 0 means it worked, 2 that the game,
the pack or the output folder was not found, 1 that something failed. To see
it, type `echo $LASTEXITCODE` in PowerShell or `echo $?` on macOS and Linux.
