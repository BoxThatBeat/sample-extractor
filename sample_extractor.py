#!/usr/bin/env python3
"""
Drum Sample Extractor

Interactive console app for extracting drum samples from a WAV recording.
Navigate through the audio, preview samples, and save them as 48kHz WAV files.
"""

import argparse
import sys
from pathlib import Path

from blessed import Terminal

from audio import (
    check_ffmpeg,
    create_state,
    detect_hits,
    get_sample,
    jump_to_next_hit,
    jump_to_prev_hit,
    move_window,
    play_sample,
    resize_window,
    resolve_output_path,
    save_sample_48k,
    stop_playback,
)
from display import (
    render_goto_prompt,
    render_save_cancel,
    render_save_prompt,
    render_screen,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract drum samples from a WAV recording.",
        epilog="Navigate with arrow keys or hjkl. Space to play, s to save, q to quit.",
    )
    parser.add_argument(
        "input",
        help="Path to the input WAV file",
    )
    parser.add_argument(
        "--output-dir",
        default=None,
        help="Directory to save extracted samples (default: current directory)",
    )
    parser.add_argument(
        "--step",
        type=float,
        default=10.0,
        help="Small step size in milliseconds (default: 10)",
    )
    parser.add_argument(
        "--shift-step",
        type=float,
        default=100.0,
        help="Large step size in milliseconds for Shift+key (default: 100)",
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=8.0,
        help="Hit detection threshold as a multiple of median onset strength. "
        "Higher = fewer hits detected, lower = more sensitive (default: 8.0)",
    )
    return parser.parse_args()


def validate_input(args: argparse.Namespace) -> tuple[str, str]:
    """Validate CLI arguments and return (input_path, output_dir)."""
    input_path = Path(args.input)
    if not input_path.exists():
        sys.exit(f"Error: Input file not found: {input_path}")
    if not input_path.is_file():
        sys.exit(f"Error: Not a file: {input_path}")
    if input_path.suffix.lower() != ".wav":
        sys.exit(f"Error: Input must be a .wav file, got: {input_path.suffix}")

    output_dir = args.output_dir if args.output_dir else str(Path.cwd())
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    return str(input_path.resolve()), str(output_path.resolve())


def handle_save(term: Terminal, state) -> None:
    """Handle the save flow: prompt for name, save the sample."""
    stop_playback()

    # Determine which row to show the prompt on
    prompt_row = 11

    # Collect input character by character
    name_input = ""
    render_save_prompt(term, name_input, prompt_row)

    while True:
        key = term.inkey(timeout=None)  # Block until key pressed

        if key.name == "KEY_ESCAPE":
            render_save_cancel(term, prompt_row)
            state.status_message = ""
            return

        if key.name == "KEY_ENTER" or key == "\n" or key == "\r":
            break

        if key.name == "KEY_BACKSPACE" or key == "\x7f" or key.name == "KEY_DELETE":
            if name_input:
                name_input = name_input[:-1]
        elif key.is_sequence:
            # Ignore other special keys during input
            continue
        else:
            # Regular character
            char = str(key)
            # Filter out problematic filesystem characters
            if char and char not in r'<>:"/\|?*' and ord(char) >= 32:
                name_input += char

        render_save_prompt(term, name_input, prompt_row)

    # Validate name
    name = name_input.strip()
    if not name:
        state.status_message = "Save cancelled (empty name)."
        return

    # Get the sample and save it
    try:
        clip = get_sample(state)
        output_path = resolve_output_path(state.output_dir, name)
        save_sample_48k(clip, state.sample_rate, state.subtype, output_path)
        state.sample_count += 1
        filename = Path(output_path).name
        state.status_message = f"Saved: {filename} ({state.length_ms:.0f}ms)"
    except Exception as e:
        state.status_message = f"Save failed: {e}"


def handle_goto(term: Terminal, state) -> None:
    """Handle the go-to flow: prompt for a time in seconds, jump there."""
    stop_playback()

    prompt_row = 11
    time_input = ""
    render_goto_prompt(term, time_input, prompt_row, state.total_duration)

    while True:
        key = term.inkey(timeout=None)

        if key.name == "KEY_ESCAPE":
            state.status_message = "Jump cancelled."
            return

        if key.name == "KEY_ENTER" or key == "\n" or key == "\r":
            break

        if key.name == "KEY_BACKSPACE" or key == "\x7f" or key.name == "KEY_DELETE":
            if time_input:
                time_input = time_input[:-1]
        elif key.is_sequence:
            continue
        else:
            char = str(key)
            # Only allow digits and decimal point
            if char and (char.isdigit() or char == "."):
                time_input += char

        render_goto_prompt(term, time_input, prompt_row, state.total_duration)

    # Parse and validate
    time_str = time_input.strip()
    if not time_str:
        state.status_message = "Jump cancelled (empty input)."
        return

    try:
        target_seconds = float(time_str)
    except ValueError:
        state.status_message = f"Invalid time: {time_str}"
        return

    # Clamp to valid range
    target_seconds = max(0.0, min(target_seconds, state.total_duration))
    target_frame = int(target_seconds * state.sample_rate)
    target_frame = min(target_frame, state.total_frames - 1)

    state.window_start = target_frame
    state.status_message = f"Jumped to {target_seconds:.3f}s"


def handle_key(key, term: Terminal, state) -> bool:
    """
    Process a keypress and update state.

    Returns True if the app should continue, False to quit.
    """
    key_name = key.name if key.is_sequence else None
    key_char = str(key) if not key.is_sequence else ""

    # --- Quit ---
    if key_char == "q":
        return False

    # --- Play ---
    if key_char == " ":
        clip = get_sample(state)
        play_sample(clip, state.sample_rate)
        state.status_message = (
            f"Playing: {state.position_seconds:.3f}s - "
            f"{state.end_seconds:.3f}s ({state.length_ms:.0f}ms)"
        )
        return True

    # --- Save ---
    if key_char == "s":
        handle_save(term, state)
        return True

    # --- Go to time ---
    if key_char == "g":
        handle_goto(term, state)
        return True

    # --- Next/Previous hit ---
    if key_char == "n":
        state.status_message = jump_to_next_hit(state)
        return True
    if key_char == "b":
        state.status_message = jump_to_prev_hit(state)
        return True

    # --- Navigation: Move window ---
    # Right / l = forward, Left / h = backward
    # Shift variants = large step

    # Arrow keys
    if key_name == "KEY_RIGHT":
        move_window(state, state.small_step)
        state.status_message = ""
    elif key_name == "KEY_SRIGHT":  # Shift+Right
        move_window(state, state.large_step)
        state.status_message = ""
    elif key_name == "KEY_LEFT":
        move_window(state, -state.small_step)
        state.status_message = ""
    elif key_name == "KEY_SLEFT":  # Shift+Left
        move_window(state, -state.large_step)
        state.status_message = ""

    # Arrow keys: resize
    elif key_name == "KEY_UP":
        resize_window(state, state.small_step)
        state.status_message = ""
    elif key_name == "KEY_SUP":  # Shift+Up
        resize_window(state, state.large_step)
        state.status_message = ""
    elif key_name == "KEY_DOWN":
        resize_window(state, -state.small_step)
        state.status_message = ""
    elif key_name == "KEY_SDOWN":  # Shift+Down
        resize_window(state, -state.large_step)
        state.status_message = ""

    # Vim keys: move
    elif key_char == "l":
        move_window(state, state.small_step)
        state.status_message = ""
    elif key_char == "L":  # Shift+l
        move_window(state, state.large_step)
        state.status_message = ""
    elif key_char == "h":
        move_window(state, -state.small_step)
        state.status_message = ""
    elif key_char == "H":  # Shift+h
        move_window(state, -state.large_step)
        state.status_message = ""

    # Vim keys: resize
    elif key_char == "k":
        resize_window(state, state.small_step)
        state.status_message = ""
    elif key_char == "K":  # Shift+k
        resize_window(state, state.large_step)
        state.status_message = ""
    elif key_char == "j":
        resize_window(state, -state.small_step)
        state.status_message = ""
    elif key_char == "J":  # Shift+j
        resize_window(state, -state.large_step)
        state.status_message = ""

    return True


def main() -> None:
    args = parse_args()

    # Pre-flight checks
    check_ffmpeg()
    input_path, output_dir = validate_input(args)

    # Load audio and create state
    print(f"Loading {input_path}...")
    try:
        state = create_state(
            file_path=input_path,
            output_dir=output_dir,
            default_length_ms=200.0,
            small_step_ms=args.step,
            large_step_ms=args.shift_step,
        )
    except Exception as e:
        sys.exit(f"Error loading audio: {e}")

    print(
        f"Loaded: {state.sample_rate} Hz, {state.subtype}, "
        f"{'stereo' if state.channels == 2 else 'mono'}, "
        f"{state.total_duration:.1f}s"
    )

    # Detect drum hits
    print("Detecting drum hits...")
    state.hits = detect_hits(
        state.data, state.sample_rate, threshold_factor=args.threshold
    )
    print(f"Detected {len(state.hits)} drum hits (threshold: {args.threshold}x)")

    term = Terminal()

    with term.fullscreen(), term.cbreak(), term.hidden_cursor():
        running = True
        while running:
            render_screen(term, state)
            key = term.inkey(timeout=0.05)

            if key:
                running = handle_key(key, term, state)

    # Clean exit
    stop_playback()
    print(f"Saved {state.sample_count} sample(s) to {state.output_dir}")


if __name__ == "__main__":
    main()
