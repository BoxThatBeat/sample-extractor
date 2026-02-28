"""Terminal display rendering: waveform, status, and help text."""

import numpy as np
from blessed import Terminal

from audio import AppState, TARGET_SAMPLE_RATE

# Unicode block characters for waveform rendering (9 levels: silent to full)
BLOCKS = " \u2581\u2582\u2583\u2584\u2585\u2586\u2587\u2588"


def format_time(seconds: float) -> str:
    """Format seconds as M:SS.mmm or S.mmm depending on length."""
    if seconds >= 60:
        minutes = int(seconds // 60)
        secs = seconds % 60
        return f"{minutes}:{secs:06.3f}"
    return f"{seconds:.3f}s"


def format_duration(seconds: float) -> str:
    """Format a duration as Xm XXs."""
    if seconds >= 60:
        minutes = int(seconds // 60)
        secs = int(seconds % 60)
        return f"{minutes}m {secs:02d}s"
    return f"{seconds:.1f}s"


def render_waveform(
    data: np.ndarray,
    width: int,
    window_start: int,
    window_length: int,
    total_frames: int,
    hits: np.ndarray | None = None,
) -> tuple[str, str, str]:
    """
    Render an ASCII waveform overview, a marker line, and a hit tick line.

    Returns:
        (waveform_string, marker_string, hits_string)
    """
    if width <= 0 or total_frames <= 0:
        return ("", "", "")

    # Mix to mono for display if stereo
    if data.ndim > 1:
        mono = np.mean(data, axis=1)
    else:
        mono = data

    # Compute peak amplitude per column
    chunk_size = max(1, total_frames // width)
    num_cols = min(width, total_frames)
    peaks = np.zeros(num_cols)

    for i in range(num_cols):
        start = i * chunk_size
        end = min(start + chunk_size, total_frames)
        chunk = mono[start:end]
        if len(chunk) > 0:
            peaks[i] = np.max(np.abs(chunk))

    max_peak = np.max(peaks) if np.max(peaks) > 0 else 1.0
    num_levels = len(BLOCKS) - 1  # 8 levels (index 0 = silent)

    waveform_chars = []
    for p in peaks:
        level = int(p / max_peak * num_levels)
        level = min(level, num_levels)
        waveform_chars.append(BLOCKS[level])

    waveform = "".join(waveform_chars).ljust(width)

    # Hit tick marks line: show ^ at each detected hit position
    hit_chars = [" "] * num_cols
    if hits is not None and len(hits) > 0:
        for hit_frame in hits:
            col = int(hit_frame / total_frames * num_cols)
            if 0 <= col < num_cols:
                hit_chars[col] = "^"
    hits_line = "".join(hit_chars)

    # Marker line: show [====] under the sample window
    start_col = int(window_start / total_frames * num_cols) if total_frames > 0 else 0
    end_col = (
        int((window_start + window_length) / total_frames * num_cols)
        if total_frames > 0
        else 0
    )

    # Ensure at least 1 char wide
    marker_width = max(1, end_col - start_col)
    start_col = min(start_col, num_cols - 1)

    if marker_width <= 2:
        marker_segment = "|"
    else:
        marker_segment = "[" + "=" * (marker_width - 2) + "]"

    marker = " " * start_col + marker_segment
    marker = marker[:width].ljust(width)

    return waveform, marker, hits_line


def render_screen(term: Terminal, state: AppState) -> None:
    """Render the full screen display."""
    width = term.width
    height = term.height

    filename = state.file_path.split("/")[-1]

    # --- Header ---
    title = f"Drum Sample Extractor - {filename}"
    file_info = (
        f"{state.sample_rate} Hz | {state.subtype} | "
        f"{'Stereo' if state.channels == 2 else 'Mono'} | "
        f"Duration: {format_duration(state.total_duration)}"
    )

    # --- Waveform ---
    waveform_width = width - 4  # 2 chars padding each side
    waveform, marker, hits_line = render_waveform(
        state.data,
        waveform_width,
        state.window_start,
        state.window_length,
        state.total_frames,
        hits=state.hits,
    )

    # --- Status ---
    position_str = format_time(state.position_seconds)
    length_str = f"{state.length_ms:.1f}ms"
    end_str = format_time(state.end_seconds)

    status_line1 = (
        f"Position: {position_str}  |  Length: {length_str}  |  End: {end_str}"
    )
    status_line2 = (
        f"Source: {state.sample_rate} Hz  |  "
        f"Output: {TARGET_SAMPLE_RATE} Hz  |  "
        f"Saved: {state.sample_count} samples"
    )

    step_small_ms = state.small_step / state.sample_rate * 1000
    step_large_ms = state.large_step / state.sample_rate * 1000
    hits_count = len(state.hits) if state.hits is not None else 0
    status_line3 = (
        f"Step: {step_small_ms:.0f}ms  |  Shift Step: {step_large_ms:.0f}ms  |  "
        f"Hits: {hits_count} detected"
    )

    # --- Controls ---
    controls1 = "Space=Play  s=Save  g=Go to  n/b=Next/Prev Hit  q=Quit"
    controls2 = (
        "\u2190/h \u2192/l=Move  \u2191/k \u2193/j=Resize  Hold Shift=Large Step"
    )

    # --- Build the display ---
    lines = []
    lines.append("")
    lines.append(f"  {term.bold(title)}")
    lines.append(f"  {file_info}")
    lines.append("")
    lines.append(f"  {waveform}")
    lines.append(f"  {term.cyan(marker)}")
    lines.append(f"  {term.dim}{hits_line}{term.normal}")
    lines.append("")
    lines.append(f"  {term.yellow(status_line1)}")
    lines.append(f"  {status_line2}")
    lines.append(f"  {status_line3}")
    lines.append("")

    # Status message (save confirmation, errors, etc.)
    if state.status_message:
        lines.append(f"  {term.green(state.status_message)}")
    else:
        lines.append("")

    lines.append("")
    lines.append(f"  {term.dim}{controls1}{term.normal}")
    lines.append(f"  {term.dim}{controls2}{term.normal}")

    # Render everything
    output = term.home + term.clear
    for i, line in enumerate(lines):
        output += term.move_yx(i, 0) + line + term.clear_eol
    print(output, end="", flush=True)


def render_save_prompt(term: Terminal, current_input: str, row: int) -> None:
    """Render the save prompt input line."""
    prompt = f"  Enter sample name: {current_input}\u2588"
    line = term.move_yx(row, 0) + term.bold_white(prompt) + term.clear_eol
    print(line, end="", flush=True)


def render_save_cancel(term: Terminal, row: int) -> None:
    """Render save cancellation message."""
    msg = "  Save cancelled."
    line = term.move_yx(row, 0) + term.yellow(msg) + term.clear_eol
    print(line, end="", flush=True)


def render_goto_prompt(term: Terminal, current_input: str, row: int,
                       total_duration: float) -> None:
    """Render the go-to time prompt input line."""
    prompt = (
        f"  Go to (0-{total_duration:.1f}s): {current_input}\u2588"
    )
    line = term.move_yx(row, 0) + term.bold_white(prompt) + term.clear_eol
    print(line, end="", flush=True)
