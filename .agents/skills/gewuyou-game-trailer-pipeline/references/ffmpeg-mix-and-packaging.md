# FFmpeg Beat-Synced Mixing & Multi-Platform Packaging Guide

Production-verified FFmpeg filter chains, duration-lock fixes, and Pillow visual packaging rules for multi-variant game trailers.

## 1. Frame-Exact Trim & Zero Duration Drift

Two subtle FFmpeg defaults silently shave seconds off stitched trailers if omitted:

1. **Static overlay PNG framerate**: `-loop 1 -i overlay.png` defaults to `25 fps`. Always pass `-framerate <fps>` alongside `-loop 1` (e.g., `-loop 1 -framerate 60 -t <dur> -i overlay.png`), otherwise `overlay=shortest=1` or `-t` introduces per-clip frame drift.
2. **Audio trim timestamp offset**: Placing `-ss <start_sec>` *after* `-i frame.wav` or chaining `atrim=0:<dur>` without resetting timestamps clips `start_sec` off the start of each SFX segment. Always place `-ss <start_sec>` **before** `-i <wav>` and reset PTS:
   ```text
   -ss <start_sec> -i frame.wav -t <dur_sec>
   -af "aresample=48000,asetpts=PTS-STARTPTS,apad=whole_dur=<dur_sec>,atrim=0:<dur_sec>"
   -ar 48000 -ac 2 -c:a pcm_s16le
   ```

## 2. Continuous Multi-Stem BGM + Pure SFX Ducking

Avoid abrupt music cuts between gameplay clips by assembling one uninterrupted music master from the game's audio stems:

1. **Stem crossfades (`acrossfade`)**: Resample all stems to `48000 Hz` stereo, trim each section to align with the storyboard's BPM bar boundaries (plus crossfade overlap `d=0.8`), and join with `acrossfade=d=0.8:c1=tri:c2=tri` (or `c2=exp` entering combat climax).
2. **Climax surge layer (`adelay` + `amix`)**: Delay an intensity/percussion stem to enter exactly on the climax beat (`adelay=<ms>|<ms>`), fade in/out cleanly, and blend via `amix=inputs=2:duration=first:normalize=0`.
3. **Sidechain ducking + broadcast loudness**:
   ```text
   [sfx_raw]aresample=48000,aformat=channel_layouts=stereo,atrim=0:<total>,asetpts=PTS-STARTPTS,
   volume=1.12,asplit=2[sfx_sc][sfx_mix];
   [0:a][sfx_sc]sidechaincompress=threshold=0.04:ratio=3.0:attack=20:release=260:makeup=1.0[bgm_duck];
   [bgm_duck][sfx_mix]amix=inputs=2:duration=first:normalize=0,
   loudnorm=I=-14:TP=-1.5:LRA=9[master]
   ```
   Verify the final muxed MP4 with `ffmpeg -af volumedetect` (`mean_volume` typically `-22..-14 dB`, `max_volume <= -0.1 dB`, zero clipping).

## 3. Deliverable Specifications & Bitrate Budgeting

| Variant | Resolution / FPS | Video / Audio | Key Rule |
| :--- | :--- | :--- | :--- |
| **16:9 Master** | `1920x1080 @ 60fps` | `libx264 -crf 18 -pix_fmt yuv420p`, `aac 192k 48kHz`, `+faststart` | One per target locale; master archive quality |
| **Chat / Mobile Share (`<= 20 MB`)** | `1920x1080 @ 30fps` | Two-pass `libx264`, `aac 128k 48kHz`, `+faststart` | Budget `video_kbps = int((target_mb * 8192) / duration) - audio_kbps` with `target_mb = 17.5` to guarantee `< 20 MB` |
| **9:16 Portrait** | `1080x1920 @ 60fps` | `libx264 -crf 19 -pix_fmt yuv420p`, `aac 192k 48kHz`, `+faststart` | Never center-crop UI/HUD shots (see rule below) |

## 4. 9:16 Portrait Anti-Clipping Framing

Center-cropping `1920x1080` to 9:16 slices menus, HUD panels, and sidebars:

- **UI / HUD / Menu shots (`locale_sensitive=true`)**: Fit full 16:9 width cleanly into a **`1080x608`** sharp central window (`overlay=0:636`) over a blurred, darkened ambient fill (`scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,gblur=sigma=24,eq=brightness=-0.18:saturation=0.85`), framed by branded top/bottom chrome bands.
- **HUD-off combat climax shots (`locale_sensitive=false`)**: Use an expanded **`1080x960`** central combat window (`crop=1215:1080:(iw-1215)/2:0,scale=1080:960:flags=lanczos`, `overlay=0:460`) to maximize battlefield punch without cutting any text.

## 5. Procedural Overlays, Covers & Copy Hygiene

- **2x supersampling**: Render captions, portrait chrome, and end-cards at `2x` logical size (`3840x2160` / `2160x3840`) with the game's own bundled fonts and palette, then downsample via `Image.Resampling.LANCZOS`.
- **Cover composition**: Pick a clean peak-action hero frame, shift it horizontally away from the typography column, apply a seamless full-height directional scrim (avoid abrupt box edges or horizontal seams), and add subtle text drop shadows for small-thumbnail legibility.
- **Player-facing copy hygiene**: Keep end-cards, portrait footers, and covers focused on game identity, core pillars, and modes. Omit engine/framework/technical recording disclaimers unless the user explicitly asks for them.
