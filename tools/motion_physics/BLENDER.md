# Optional Blender sampling: test an actual saved armature

Use **trusted, self-contained** scenes only. This is a local, background sampler, not an add-on. It opens the saved file with script auto-execution disabled and never re-saves it. Factory startup and disabled scripts are **not** a sandbox. Work on copies; use a **new** output directory each time.

## Reproduce the controls

Run at the repository root with Python 3.12 and Blender 4.3.2. Set `ARK_BLENDER_EXE` or pass `--blender` if the executable is not on PATH. The fixture builder uses Blender 4.3's action F-curves API.

```powershell
python -B tools/motion_physics/blender_smoke.py --out ../ark-motion-blender
```

This generates original 13-bone test armatures, opens each saved `.blend` in a **fresh** Blender process, samples the evaluated pose and runs the [portable checker](README.md). The synthetic controls deliberately exaggerate the motion. They illustrate measurements, **not** believable anatomy, mesh deformation or an automatic repair solver.

| Take | Expected | Independent condition |
|---|---|---|
| `steady` | PASS | Planted, centred mass, clear forearm. |
| `crossing` | FAIL | All three integer poses are clear. At frame 10.5 the forearm and torso axes coincide, producing 15 cm of proxy overlap. |
| `short` | FAIL | A 20 cm Y detour still leaves about 5 cm of sampled penetration. |
| `corrected` | PASS | A 50 cm detour clears the requested 1 cm buffer. No locked sample or planted marker changed. |
| `loaded` | FAIL | Moving 20 kg to X = 0.8 m beside a centred 60 kg body shifts the COM to X = 0.2 m, 10 cm beyond support. No collision. |
| `slip` | FAIL | One planted sole moves 3 cm; drift limit is 5 mm. No collision or imbalance. |
| `stepped` | UNKNOWN | Discontinuous motion disagrees with the linear proxy. |
| `ease` | UNKNOWN | Symmetric Bézier easing agrees at the endpoints **and halfway** but differs by about 7.3 cm at the quarter probes. |

The generator reopens both detours and compares keyed channels with `crossing`: only `Forearm.L`'s local Z location at frame 11 changes (world Y for this bone). The checker compares each candidate against the original with `--baseline`. Frames 10 and 12 and the torso, load and both feet are locked. Two ordered four-corner sole patches are measured from the posed feet.

The smoke command exits 0 only if **all expected outcomes** and measured controls agree. It writes `manifest.json` last, binding the spec, scene, sample, source receipt and report hashes. Failure or timeout can leave partial files. Each Blender invocation has a 180-second limit. Generated scenes and JSON contain project data; inspect them before sharing.

## Sample another take

Start with `../ark-motion-blender/fixtures/profile.json` from the smoke run. The following commands repeat the successful candidate with the original crossing as baseline:

```powershell
blender -b --factory-startup --disable-autoexec -t 1 --python-exit-code 1 -P tools/motion_physics/blender_motion.py -- --blend ../ark-motion-blender/fixtures/corrected.blend --spec ../ark-motion-blender/fixtures/profile.json --out ../ark-take
python -B tools/motion_physics/run.py --input ../ark-take/clip.json --baseline ../ark-motion-blender/crossing/clip.json --report ../ark-take/report.json
```

For your own take, replace the paths and adapt the profile. Omit `--baseline` for the original; edit a copy, then sample again with the **same profile**. Use the original `clip.json` as the baseline. The extractor validates and measures; its success alone says **nothing** about the verdict. Require a top-level `PASS` from the checker and inspect the coverage, locks and source receipt.

- Save an active-view-layer armature object in Object Mode, Pose Position. Use Metric, unit scale 1, downward Z gravity, integer FPS (`fps_base = 1`) and no time remapping. Bake external or script-dependent motion first. Linked libraries and detected auto-execution failures are rejected.
- The UTF-8 spec has exactly these fields: `schema` = `ark.motion-physics-blender.v1`, `armature` (object name), inclusive `first` and `last` (2–600 frames inside the saved range), `interpolation` = `linear_world_endpoints`, `mass_segments`, `contacts`, `support_options`, `capsules`, `allowed_pairs`, `clearance_m`, `locked_frames`, `locked_bones`. Use empty arrays for unused pair/lock lists. Mass, limits and locks follow the [portable contract](README.md).
- A capsule supplies just `bone` and `radius_m`. Its direct parent is derived from the rig if also profiled. Radii are constant **world metres**; choose conservative values for the full motion and model scale. A contact supplies `id`, `start`, `end`, `bone`, and `markers_local_m`: ordered XYZ offsets in that bone's own axes, measured from its head (+Y towards the tail). The sampler applies the evaluated pose matrix and armature world matrix. Ground contact is declared, not inferred.
- Only the union of profiled masses, capsules, contact bones and locks is sampled. Limit this to 128 unique bones, 64 capsules, 600 contact intervals and 128 active markers per frame. Both the spec and resulting clip must fit the checker's 16 MiB input limit.

## Scope and provenance

`clip.json` holds integer-frame world positions in metres. `source.json` records Blender version, scene, gravity, SHA-256 of the exact scene/spec/clip bytes, measured halfway poses and deviation probes. Relative time is `(frame - first) / fps`: frame 10.5 in these files is 1/48 second after frame 10 at 24 FPS. Byte hashes do not authenticate the source or cover external caches.

**PASS only covers sampled static support and the declared straight-line endpoint paths.** Real Blender rotations, constraints and interpolation can curve away from those chords. At ¼, ½ and ¾ of each interval the sampler compares actual tracked endpoints and continuously active markers with their chords. A discrepancy above `1e-5` m sets `nonlinear_blender_subframes`, so the checker cannot certify the sweep. Agreement at the probes does **not** prove native linear motion. Inspect untested times, actual contact and the deformed surface independently. No dynamic simulation, mesh clearance, rendered quality or game-engine playback is certified.
