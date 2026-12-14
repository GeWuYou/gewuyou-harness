# Audio Recipe & Engine Manifest Schema

## 1. Recipe File (`audio_recipes.json`)

```json
{
  "sampleRate": 24000,
  "peakCeilingDb": -1.0,
  "highpassHz": 40.0,
  "lowpassHz": 8500.0,
  "cues": [
    {
      "id": "UiClick",
      "category": "ui",
      "durationMs": 75,
      "variants": 2,
      "loop": false,
      "voiceGroup": "Interface",
      "priority": 0,
      "minIntervalMsec": 45,
      "maxConcurrentSameCue": 2,
      "gainDb": -3.0,
      "pitchJitter": 0.03,
      "volumeJitterDb": 0.6,
      "bus": "UI",
      "seed": 1001,
      "layers": [
        {
          "type": "modal",
          "delayMs": 0,
          "gain": 0.65,
          "partials": [
            { "freq": 1320, "gain": 1.0, "decayMs": 26, "dropHz": 90 },
            { "freq": 2480, "gain": 0.45, "decayMs": 18 }
          ]
        },
        {
          "type": "noise",
          "color": "white",
          "delayMs": 0,
          "durationMs": 14,
          "gain": 0.25,
          "filter": { "type": "bandpass", "freq": 2800, "q": 1.8 },
          "env": { "attackMs": 0.8, "decayMs": 12 }
        }
      ]
    }
  ]
}
```

### Supported Layer Types

| Type | Key Fields | Purpose |
| :--- | :--- | :--- |
| `osc` | `waveform` (`sine`/`square`/`saw`/`triangle`), `freqStart`, `freqEnd`, `curve` (`linear`/`exp`/`sqrt`), `delayMs`, `durationMs`, `gain`, `env`, `filter` | Sub-body thumps, UI tones, sweeps, alarms |
| `fm` | `carrierHz`, `carrierEndHz`, `modHz`, `modIndex`, `modDecayMs`, `delayMs`, `durationMs`, `gain`, `env`, `filter` | Sci-fi energy, metallic chimes, bells, shields |
| `modal` | `partials`: `[{ freq, gain, decayMs, dropHz? }]`, `delayMs`, `gain`, `attackMs` | Physically plausible metal, brass, stone, glass, wood impacts |
| `noise` | `color` (`white`/`pink`/`crackle`), `delayMs`, `durationMs`, `gain`, `env`, `filter`, `flutterMs` | Air bursts, blasts, wind, sparks, grit, flame roar |
| `pluck` | `freq`, `damping` (`0.90..0.998`), `brightness`, `delayMs`, `durationMs`, `gain` | Karplus-Strong plucked strings, tension snaps, resonant pings |
| `sample` | `source` (file or `archive.zip::inner/path`), `offsetMs`, `speed`, `delayMs`, `durationMs`, `gain`, `attackMs`, `filter`, `variantSources` | Screened CC0 foley/impact recordings sliced and layered |

### Category Loudness Targets (dBFS RMS)

| Category | Target RMS (dBFS) | Audit Allowed Band (dBFS) | Typical Use |
| :--- | :--- | :--- | :--- |
| `explosion` | `-20.0` | `-24.0 .. -16.0` | Heavy blasts, artillery, boss shockwaves |
| `impact` | `-23.0` | `-28.0 .. -18.0` | Weapon shots, melee hits, metal/stone strikes |
| `skill` | `-24.0` | `-29.0 .. -19.0` | Abilities, spells, alerts, stingers |
| `ui` | `-25.0` | `-32.0 .. -20.0` | Hover, click, confirm, back, build/upgrade |
| `loop` | `-28.0` | `-34.0 .. -23.0` | Held beams, charge loops, machinery hums |
| `ambient` | `-32.0` | `-40.0 .. -26.0` | Wind, rain, dungeon/frontier ambient beds |

## 2. Engine Manifest (`audio_manifest.json`)

Consumed directly by runtime audio catalogs (`AudioCueCatalog.LoadFromJson`):

```json
{
  "schemaVersion": 1,
  "sampleRate": 24000,
  "cues": [
    {
      "cueId": "UiClick",
      "category": "ui",
      "loop": false,
      "variants": [
        "res://assets/audio/sfx/UiClick.wav",
        "res://assets/audio/sfx/UiClick_2.wav"
      ],
      "voiceGroup": "Interface",
      "priority": 0,
      "minIntervalMsec": 45,
      "maxConcurrentSameCue": 2,
      "gainDb": -3.0,
      "pitchJitter": 0.03,
      "volumeJitterDb": 0.6,
      "bus": "UI"
    }
  ]
}
```
