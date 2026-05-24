# coreml-people-count

A Swift script that counts the maximum number of people visible in a video file using Apple's Vision framework (which runs CoreML under the hood). Includes a test harness.

## Requirements

- macOS 13 or later (uses async AVFoundation APIs)
- Xcode Command Line Tools (`swift`, `swiftc`)
- Python 3 (for the test harness only)

No external models, no Python packages, no Homebrew dependencies.

## Usage

```sh
swift count_people.swift <video> [--fps <rate>] [--upper-body-only]
```

Or compile once and reuse the binary:

```sh
swiftc -O count_people.swift -o count_people
./count_people my_clip.mp4 --fps 2
```

### Arguments

| Flag | Default | Meaning |
| --- | --- | --- |
| `<video>` (positional) | — | Path to the video file. Anything `AVURLAsset` can open: `.mp4`, `.mov`, `.m4v`, etc. |
| `--fps <rate>` | `1.0` | How many frames per second to sample. `0.5` = every 2 seconds; `30` = effectively every frame on standard footage. Higher rates are more accurate but linearly slower. |
| `--upper-body-only` | off | Switches Vision's detector to upper-body mode. Better recall in crowded/seated scenes; worse on full-body shots from a distance. |

### Output

JSON is printed to stdout. Example:

```json
{
  "at_frame_time_seconds" : 12.5,
  "max_count" : 4,
  "sample_fps" : 1,
  "sampled_frames" : 30,
  "source" : "mall.mp4",
  "video_duration_seconds" : 30.04
}
```

| Field | Meaning |
| --- | --- |
| `source` | The input path as given. |
| `max_count` | Highest simultaneous person count seen across all sampled frames. |
| `at_frame_time_seconds` | Timestamp (seconds from start) of the frame where the peak was found. |
| `sampled_frames` | Number of frames actually inspected. May be lower than `duration * fps` if some frames failed to decode. |
| `sample_fps` | The sample rate used. |
| `video_duration_seconds` | Source duration, as reported by AVFoundation. |

Exit codes: `0` success, `1` runtime error (e.g. file not found, asset load failed), `2` argument error.

## How it works

1. `AVURLAsset` opens the video and reports its duration.
2. `AVAssetImageGenerator` is configured with `requestedTimeToleranceBefore/After = .zero` so we land on specific timestamps rather than the nearest keyframe.
3. The script walks timestamps from `0` to `duration` in steps of `1 / fps`, pulling a `CGImage` for each.
4. Each frame goes through `VNDetectHumanRectanglesRequest`. The number of returned observations is the person count for that frame.
5. The peak count and the time at which it occurred are tracked, then emitted as JSON.

## Limitations

- Vision's built-in human detector is fast and zero-dependency, but it's not state-of-the-art. Small, distant, heavily-occluded, or unusually-oriented people can be missed. For higher recall, swap in a YOLO CoreML model — only the `VNDetectHumanRectanglesRequest` block needs to change to a `VNCoreMLRequest` filtered on the `person` class.
- A person who appears for less than `1 / fps` seconds can be missed entirely. Raise `--fps` if that matters.
- The "max count" is the maximum *simultaneous* count, not unique-person count. Two people walking past the camera one after another count as 1, not 2.

## Test harness

```sh
python3 tests/run.py
```

The harness:

1. Compiles `count_people.swift` to a temp binary (so 14 invocations don't each pay Swift JIT startup).
2. Runs CLI tests: no args, missing file, bad/negative/zero `--fps`, unknown flag, `--help`.
3. Generates a synthetic blank-frame video into `tests/fixtures/_synthetic_blank.mp4` on first run if none exists, and uses it for schema + determinism + perf-baseline checks.
4. Walks every real fixture in `tests/fixtures/` and runs accuracy + performance + determinism checks against it.
5. Writes per-fixture wall-clock timings to `tests/baseline.json`. On subsequent runs, fails any fixture that is more than 2× slower than its baseline.

Exit codes: `0` all pass, `1` at least one failure, `2` harness error.

### Adding real fixtures

Drop a video into `tests/fixtures/` plus a sidecar JSON:

```
tests/fixtures/mall.mp4
tests/fixtures/mall.expected.json
```

The expected file:

```json
{
  "max_count": 4,
  "tolerance": 1,
  "notes": "busy shot around 0:12"
}
```

- `max_count` — what you expect the script to report (eyeball the busiest frame).
- `tolerance` — accept anything within `±tolerance` of `max_count`. Defaults to `0`. Use this for fixtures where the detector's accuracy is known to wobble by ±1 or so.
- `notes` — ignored by the harness; for humans.

Re-run `python3 tests/run.py`. The fixture will get accuracy, performance, and determinism checks.

## Layout

```
count_people.swift          # the script
tests/
  run.py                    # test harness
  gen_sample.swift          # generates the synthetic blank-frame fixture
  fixtures/                 # user-supplied + auto-generated test videos
  baseline.json             # per-fixture wall-clock timings (regenerated each run)
```
