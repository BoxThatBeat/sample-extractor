# Drum Sample Extractor

Interactive console app for extracting drum samples from a WAV recording. Navigate through the audio with a sliding sample window, preview sounds, and save selected regions as 48kHz WAV files.

```
  Drum Sample Extractor - drums.wav
  44100 Hz | PCM_16 | Stereo | Duration: 3m 24s

      ▁▂▃▅▇█▇▅▃▂▁▁▂▅▇█▇▅▃▁▁▁▂▃▅▇█▇▅▃▂▁▁▂▃▅▇█▇▅▃▂▁▁▂▃▅▇
               [====]

  Position: 1.250s  |  Length: 200.0ms  |  End: 1.450s
  Source: 44100 Hz  |  Output: 48000 Hz  |  Saved: 3 samples
  Step: 10ms  |  Shift Step: 100ms

  Space=Play  s=Save  g=Go to  q=Quit
  <-/h ->/l=Move  ^/k v/j=Resize  Hold Shift=Large Step
```

## Requirements

- Python 3.10+
- ffmpeg (for 48kHz resampling on save)
- libportaudio2 (for audio playback)

### System dependencies (Debian/Ubuntu)

```bash
sudo apt install ffmpeg libportaudio2
```

### System dependencies (Arch Linux)

```bash
sudo pacman -S ffmpeg portaudio
```

## Installation

```bash
git clone <repo-url>
cd sample-extractor
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Usage

```bash
python sample_extractor.py <input.wav> [options]
```

### Examples

```bash
# Basic usage - saves to current directory
python sample_extractor.py drums.wav

# Specify output directory
python sample_extractor.py drums.wav --output-dir ~/samples/kicks

# Custom step sizes
python sample_extractor.py drums.wav --step 5 --shift-step 50
```

### CLI Flags

| Flag | Default | Description |
|------|---------|-------------|
| `--output-dir` | Current directory | Full path to save extracted samples |
| `--step` | `10` | Small step size in milliseconds |
| `--shift-step` | `100` | Large step size in milliseconds (Shift+key) |

## Keybindings

Both arrow keys and vim-style keys are supported:

| Action | Arrow Keys | Vim Keys |
|--------|-----------|----------|
| Play current sample | `Space` | `Space` |
| Move window forward | `Right` | `l` |
| Move window backward | `Left` | `h` |
| Move window forward (large) | `Shift+Right` | `L` |
| Move window backward (large) | `Shift+Left` | `H` |
| Grow sample length | `Up` | `k` |
| Shrink sample length | `Down` | `j` |
| Grow sample length (large) | `Shift+Up` | `K` |
| Shrink sample length (large) | `Shift+Down` | `J` |
| Save sample | `s` | `s` |
| Jump to time | `g` | `g` |
| Quit | `q` | `q` |

## Workflow

1. Run the tool with your WAV file
2. Press `g` to jump to a specific time (in seconds) in the recording
3. Use arrow keys or `h`/`l` to fine-tune the sample window position
4. Use `Up`/`Down` or `k`/`j` to adjust the sample length
5. Press `Space` to preview the sound
6. Hold `Shift` for larger jumps when navigating or resizing
7. Press `s` to save - you'll be prompted for a name
8. Repeat for each sample you want to extract
9. Press `q` to quit

## How It Works

- **Audio loading**: The entire WAV file is loaded into memory as a numpy array via `soundfile`
- **Playback**: Uses `sounddevice` for non-blocking audio playback directly from numpy arrays
- **Display**: `blessed` provides the terminal UI with non-blocking keyboard input at 20Hz
- **Waveform**: ASCII visualization using Unicode block characters, with a `[====]` marker showing the current sample window
- **Saving**: Samples are written at the source sample rate via `soundfile`, then resampled to 48kHz using `ffmpeg` via subprocess. Bit depth and channel count are preserved from the original file.
- **Click prevention**: A 2ms fade in/out is applied to each sample to prevent audio clicks at slice boundaries

## Output Format

All saved samples are:
- WAV format
- 48000 Hz sample rate (resampled via ffmpeg if source differs)
- Same bit depth as the source file (PCM_16, PCM_24, etc.)
- Same channel count as the source file (mono/stereo)
