# Drum Sample Extractor

Interactive console app for extracting drum samples from a WAV recording. Navigate through the audio with a sliding sample window, preview sounds, and save selected regions as 48kHz WAV files.

```
  Drum Sample Extractor - drums.wav
  44100 Hz | PCM_16 | Stereo | Duration: 3m 24s

      ▁▂▃▅▇█▇▅▃▂▁▁▂▅▇█▇▅▃▁▁▁▂▃▅▇█▇▅▃▂▁▁▂▃▅▇█▇▅▃▂▁▁▂▃▅▇
               [====]
        ^     ^  ^  ^     ^   ^  ^    ^ ^  ^  ^    ^  ^

  Position: 1.250s  |  Length: 200.0ms  |  End: 1.450s
  Source: 44100 Hz  |  Output: 48000 Hz  |  Saved: 3 samples
  Step: 10ms  |  Shift Step: 100ms  |  Hits: 247 detected

  Space=Play  s=Save  g=Go to  n/b=Next/Prev Hit  q=Quit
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

# Adjust hit detection sensitivity (higher = fewer hits, lower = more)
python sample_extractor.py drums.wav --threshold 8.0
```

### CLI Flags

| Flag | Default | Description |
|------|---------|-------------|
| `--output-dir` | Current directory | Full path to save extracted samples |
| `--step` | `10` | Small step size in milliseconds |
| `--shift-step` | `100` | Large step size in milliseconds (Shift+key) |
| `--threshold` | `8.0` | Hit detection sensitivity (multiple of median onset strength). Higher = fewer hits, lower = more sensitive |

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
| Next drum hit | `n` | `n` |
| Previous drum hit | `b` | `b` |
| Quit | `q` | `q` |

## Workflow

1. Run the tool with your WAV file — drum hits are auto-detected at startup
2. Press `n` to jump to the next detected drum hit, or `b` to go back
3. Press `g` to jump to a specific time (in seconds) in the recording
4. Use arrow keys or `h`/`l` to fine-tune the sample window position
5. Use `Up`/`Down` or `k`/`j` to adjust the sample length
6. Press `Space` to preview the sound
7. Hold `Shift` for larger jumps when navigating or resizing
8. Press `s` to save - you'll be prompted for a name
9. Repeat for each sample you want to extract
10. Press `q` to quit

If too many or too few hits are detected, adjust with `--threshold` (default 8.0).
Higher values detect only louder hits; lower values are more sensitive.

## How It Works

- **Audio loading**: The entire WAV file is loaded into memory as a numpy array via `soundfile`
- **Hit detection**: At startup, computes a short-time RMS energy envelope, takes the half-wave rectified first difference (onset strength), and uses `scipy.signal.find_peaks` to locate drum transients. Detected hits are shown as `^` markers below the waveform.
- **Playback**: Uses `sounddevice` for non-blocking audio playback directly from numpy arrays
- **Display**: `blessed` provides the terminal UI with non-blocking keyboard input at 20Hz
- **Waveform**: ASCII visualization using Unicode block characters, with a `[====]` marker showing the current sample window and `^` ticks marking detected hits
- **Saving**: Samples are written at the source sample rate via `soundfile`, then resampled to 48kHz using `ffmpeg` via subprocess. Bit depth and channel count are preserved from the original file.
- **Click prevention**: A 2ms fade in/out is applied to each sample to prevent audio clicks at slice boundaries

## Output Format

All saved samples are:
- WAV format
- 48000 Hz sample rate (resampled via ffmpeg if source differs)
- Same bit depth as the source file (PCM_16, PCM_24, etc.)
- Same channel count as the source file (mono/stereo)
