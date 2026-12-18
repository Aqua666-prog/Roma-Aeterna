# Roma Aeterna 5.0 — Imperium Android

## Alpha 01: foundation

Native Kotlin / Jetpack Compose application with an embedded Python 3.12 runtime
(Chaquopy 17.0). The original desktop files remain the single source of game rules.
The build packages root Python/Lua/JSON files and game data/assets/audio into a
versioned archive, extracted into private app storage. No Termux, Pydroid,
server or network permission is required for the foundation.

### Build

JDK 17, Gradle 8.9, Android SDK 35 and host Python 3.12:
```sh
gradle -p android :app:assembleDebug
python -m unittest discover -s android/tests -v
```

The Android workflow builds debug APKs for arm64-v8a and x86_64.
Minimum Android API: 24. There is no release signing configuration yet.

### Architecture and scope

- One Python worker owns the active Player; the Compose UI polls a JSON snapshot.
- The existing character creation flow and main dispatcher are reused.
- Intermediate decisions are represented as prompts with unique request IDs.
- The native home/dashboard exposes the original menu and additional dispatcher entries.
- Legacy subsections are transitional text reports with choice buttons, not finished native screens.
- New private, atomic JSON campaign save (schema 1); no old save migration.
  One active slot initially. Completed actions are saved automatically.
- The legacy balance, turn sequence, content and runtime validation are retained.
- Python Lua fallback is currently used if lupa is unavailable; content parity is not yet demonstrated.
- Audio assets are bundled but Android-native audio playback is not implemented yet.
- A first graphical atlas is now available: native Compose gestures, original
  projected province paths, original coloring modes, city inspection. Map actions
  still open the transitional province menu.
- Dedicated subsystem screens, multiple save slots, import/export,
  lifecycle/turn interruption recovery, device tests and performance validation remain open.

### Acceptance gates before a stable release

1. Build and launch an APK on a physical Android device.
2. Complete original character creation and multiple turns with interactive events.
3. Establish deterministic comparison of desktop/mobile states for equivalent decisions.
4. Replace transitional text reports with native screens for every reachable mechanic.
5. Verify all region, city, technology, building, dynasty and military content.
6. Implement native audio, test rotation, app death, atomic save recovery and large campaigns.
7. Provide a reproducible signed release APK.

Desktop main remains untouched. Do not merge this draft as a completed port.

### Rendering dependencies

- [AndroidSVG](https://github.com/BigBadaboom/androidsvg), Apache-2.0,
  pinned Maven artifact `com.caverock:androidsvg-aar:1.4`. Renders locally generated SVG into a bitmap.
- [AndroidX](https://github.com/androidx/androidx), Apache-2.0: Compose and path hit testing.
- Original `roma_map` and `map_data` in this repository: geometry, Mercator projection,
  game-state overlays and map colors. Geometry is stylized, not historical GIS.
- No remote tile server or modern political borders are used. MapLibre and Vico are
  candidates only, not current dependencies.
