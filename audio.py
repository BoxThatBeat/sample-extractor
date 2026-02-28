"""Audio loading, slicing, playback, and saving with ffmpeg resampling."""

import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from scipy.signal import find_peaks

TARGET_SAMPLE_RATE = 48000

# Map soundfile subtypes to ffmpeg codecs to preserve bit depth
SUBTYPE_TO_CODEC = {
    "PCM_16": "pcm_s16le",
    "PCM_24": "pcm_s24le",
    "PCM_32": "pcm_s32le",
    "FLOAT": "pcm_f32le",
    "DOUBLE": "pcm_f64le",
}

# Subtypes that soundfile can write into a WAV container.
# Anything not in this set (e.g. MPEG_LAYER_III) gets remapped to a default.
WRITABLE_SUBTYPES = set(SUBTYPE_TO_CODEC.keys())


def _writable_subtype(subtype: str) -> str:
    """Return a WAV-writable subtype, falling back to PCM_16 for unsupported encodings."""
    if subtype in WRITABLE_SUBTYPES:
        return subtype
    return "PCM_16"


@dataclass
class AppState:
    """Holds the entire application state."""

    file_path: str
    output_dir: str
    data: np.ndarray
    sample_rate: int
    subtype: str
    channels: int
    total_frames: int

    # Sample window (in frames)
    window_start: int = 0
    window_length: int = 0  # Set from default_length_ms at init

    # Step sizes (in frames)
    small_step: int = 0
    large_step: int = 0

    # Detected drum hits (sorted array of frame indices)
    hits: np.ndarray = field(default_factory=lambda: np.array([], dtype=int))

    # Saved sample counter
    sample_count: int = 0

    # Status message (shown briefly after actions)
    status_message: str = ""

    @property
    def window_end(self) -> int:
        return min(self.window_start + self.window_length, self.total_frames)

    @property
    def position_seconds(self) -> float:
        return self.window_start / self.sample_rate

    @property
    def length_seconds(self) -> float:
        return self.window_length / self.sample_rate

    @property
    def length_ms(self) -> float:
        return self.window_length / self.sample_rate * 1000

    @property
    def end_seconds(self) -> float:
        return self.window_end / self.sample_rate

    @property
    def total_duration(self) -> float:
        return self.total_frames / self.sample_rate


def check_ffmpeg() -> None:
    """Verify ffmpeg is available on the system."""
    if shutil.which("ffmpeg") is None:
        raise SystemExit(
            "Error: ffmpeg not found on PATH.\n"
            "Install it with: sudo apt install ffmpeg"
        )


def load_audio(path: str) -> tuple[np.ndarray, int, str, int]:
    """
    Load a WAV file into a numpy array.

    Returns:
        (data, sample_rate, subtype, channels)
    """
    info = sf.info(path)
    data, sr = sf.read(path)  # Returns float64 by default
    return data, sr, info.subtype, info.channels


def create_state(
    file_path: str,
    output_dir: str,
    default_length_ms: float = 200.0,
    small_step_ms: float = 10.0,
    large_step_ms: float = 100.0,
) -> AppState:
    """Load audio and create the initial application state."""
    data, sr, subtype, channels = load_audio(file_path)
    total_frames = len(data)

    # Convert ms values to frame counts
    window_length = int(default_length_ms * sr / 1000)
    small_step = int(small_step_ms * sr / 1000)
    large_step = int(large_step_ms * sr / 1000)

    # Ensure minimum values
    window_length = max(window_length, small_step)
    min_length_frames = int(10 * sr / 1000)  # 10ms minimum
    window_length = max(window_length, min_length_frames)

    return AppState(
        file_path=file_path,
        output_dir=output_dir,
        data=data,
        sample_rate=sr,
        subtype=subtype,
        channels=channels,
        total_frames=total_frames,
        window_start=0,
        window_length=window_length,
        small_step=small_step,
        large_step=large_step,
    )


def detect_hits(
    data: np.ndarray,
    sr: int,
    frame_ms: float = 10.0,
    threshold_factor: float = 3.0,
    min_gap_ms: float = 50.0,
) -> np.ndarray:
    """
    Detect drum hit positions using energy-based onset detection.

    Computes a short-time RMS energy envelope, takes its first-order
    difference (onset strength), and finds peaks above a threshold.

    Args:
        data: Audio data as numpy array.
        sr: Sample rate in Hz.
        frame_ms: Analysis frame size in milliseconds.
        threshold_factor: Peak height threshold as a multiple of the
            median onset strength. Higher = fewer hits detected.
        min_gap_ms: Minimum gap between detected hits in milliseconds.

    Returns:
        Sorted numpy array of frame indices where hits were detected.
    """
    # Mix to mono if stereo
    if data.ndim > 1:
        mono = np.mean(data, axis=1)
    else:
        mono = data

    frame_size = int(frame_ms * sr / 1000)
    hop_size = frame_size // 2

    if frame_size <= 0 or hop_size <= 0 or len(mono) < frame_size:
        return np.array([], dtype=int)

    # Compute RMS energy per frame
    n_frames = (len(mono) - frame_size) // hop_size + 1
    energy = np.zeros(n_frames)
    for i in range(n_frames):
        start = i * hop_size
        frame = mono[start : start + frame_size]
        energy[i] = np.sqrt(np.mean(frame**2))

    # Onset strength: half-wave rectified first-order difference
    # This detects sudden increases in energy (attacks), not sustained loudness
    onset_strength = np.diff(energy, prepend=0)
    onset_strength = np.maximum(0, onset_strength)

    if np.max(onset_strength) == 0:
        return np.array([], dtype=int)

    # Peak detection
    min_distance = max(1, int(min_gap_ms * sr / 1000 / hop_size))

    # Use median of nonzero onset values as baseline, since most frames
    # have zero onset strength (silence or sustained energy).
    nonzero = onset_strength[onset_strength > 0]
    if len(nonzero) == 0:
        return np.array([], dtype=int)
    threshold = np.median(nonzero) * threshold_factor

    # Only consider peaks above the threshold
    peaks, _ = find_peaks(
        onset_strength,
        height=threshold,
        distance=min_distance,
    )

    # Convert frame indices to sample indices
    hit_frames = peaks * hop_size
    return hit_frames


def get_sample(state: AppState) -> np.ndarray:
    """
    Extract the current sample window from the audio data.

    Applies a short fade in/out (2ms) to prevent clicks.
    """
    end = state.window_end
    clip = state.data[state.window_start : end].copy()

    if len(clip) == 0:
        return clip

    # Apply 2ms fade to prevent clicks
    fade_samples = int(0.002 * state.sample_rate)
    fade_samples = min(fade_samples, len(clip) // 2)

    if fade_samples > 0:
        fade_in = np.linspace(0, 1, fade_samples)
        fade_out = np.linspace(1, 0, fade_samples)

        if clip.ndim == 1:
            # Mono
            clip[:fade_samples] *= fade_in
            clip[-fade_samples:] *= fade_out
        else:
            # Stereo / multi-channel
            clip[:fade_samples] *= fade_in[:, np.newaxis]
            clip[-fade_samples:] *= fade_out[:, np.newaxis]

    return clip


def play_sample(clip: np.ndarray, sr: int) -> None:
    """Play a numpy audio array through the speakers (non-blocking)."""
    sd.stop()
    if len(clip) > 0:
        sd.play(clip, samplerate=sr)


def stop_playback() -> None:
    """Stop any currently playing audio."""
    sd.stop()


def save_sample_48k(
    clip: np.ndarray, sr: int, subtype: str, output_path: str
) -> None:
    """
    Save an audio clip as a 48kHz WAV file.

    If the source is already 48kHz, saves directly via soundfile.
    Otherwise, writes a temp file at native rate and resamples with ffmpeg.
    """
    subtype = _writable_subtype(subtype)

    if sr == TARGET_SAMPLE_RATE:
        # No resampling needed
        sf.write(output_path, clip, sr, subtype=subtype)
        return

    codec = SUBTYPE_TO_CODEC.get(subtype, "pcm_s16le")

    # Write slice at native sample rate to temp file
    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".wav")
    try:
        sf.write(tmp_path, clip, sr, subtype=subtype)

        # Resample to 48kHz via ffmpeg
        cmd = [
            "ffmpeg",
            "-y",
            "-loglevel",
            "error",
            "-i",
            tmp_path,
            "-ar",
            str(TARGET_SAMPLE_RATE),
            "-c:a",
            codec,
            output_path,
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)

        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg resampling failed: {result.stderr}")
    finally:
        Path(tmp_path).unlink(missing_ok=True)


def resolve_output_path(output_dir: str, name: str) -> str:
    """
    Build the output file path, handling duplicate names.

    If 'name.wav' already exists, appends _1, _2, etc.
    """
    base = Path(output_dir)
    base.mkdir(parents=True, exist_ok=True)

    # Strip .wav extension if the user included it
    if name.lower().endswith(".wav"):
        name = name[:-4]

    candidate = base / f"{name}.wav"
    if not candidate.exists():
        return str(candidate)

    # Find next available suffix
    counter = 1
    while True:
        candidate = base / f"{name}_{counter}.wav"
        if not candidate.exists():
            return str(candidate)
        counter += 1


# --- Navigation helpers ---


def move_window(state: AppState, frames: int) -> None:
    """Shift the sample window by `frames` (positive = forward, negative = back)."""
    new_start = state.window_start + frames
    new_start = max(0, new_start)
    new_start = min(new_start, state.total_frames - 1)
    state.window_start = new_start


def resize_window(state: AppState, frames: int) -> None:
    """
    Grow or shrink the sample window by `frames`.

    Positive = grow, negative = shrink.
    Enforces a minimum length of 10ms.
    """
    min_length = int(0.010 * state.sample_rate)  # 10ms minimum
    new_length = state.window_length + frames
    new_length = max(min_length, new_length)
    # Don't let it exceed remaining audio from current position
    max_length = state.total_frames - state.window_start
    new_length = min(new_length, max_length)
    state.window_length = new_length


def jump_to_next_hit(state: AppState) -> str:
    """
    Jump the window to the next detected hit after the current position.

    Returns a status message string.
    """
    if len(state.hits) == 0:
        return "No hits detected"

    # Find first hit that is strictly after current position
    idx = int(np.searchsorted(state.hits, state.window_start, side="right"))

    if idx >= len(state.hits):
        return "Last hit"

    state.window_start = int(state.hits[idx])
    return f"Hit {idx + 1}/{len(state.hits)} at {state.position_seconds:.3f}s"


def jump_to_prev_hit(state: AppState) -> str:
    """
    Jump the window to the previous detected hit before the current position.

    Returns a status message string.
    """
    if len(state.hits) == 0:
        return "No hits detected"

    # Find last hit that is strictly before current position
    idx = int(np.searchsorted(state.hits, state.window_start, side="left")) - 1

    if idx < 0:
        return "First hit"

    state.window_start = int(state.hits[idx])
    return f"Hit {idx + 1}/{len(state.hits)} at {state.position_seconds:.3f}s"
