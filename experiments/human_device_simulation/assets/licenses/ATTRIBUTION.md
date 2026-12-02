# Attribution

Third-party material used by the human–device simulation pipeline. Licence texts are in this folder.
The machine-readable registry with checksums and permission status is `config/assets.yaml`; the generated
audit is `outputs/human_device_simulation/reports/asset_audit.md`.

| Material | Author / source | Licence | Used for |
|---|---|---|---|
| Blender 4.5.14 LTS | Blender Foundation, blender.org | GPL-3.0-or-later (tool) | scene assembly, animation, rendering |
| MPFB 2.0.17 | MakeHuman Community, extensions.blender.org/add-ons/mpfb | GPL-3.0-or-later (code) | human mesh generation and rigging |
| MakeHuman system assets | MakeHuman Community, static.makehumancommunity.org | CC0 1.0 | base mesh, eyes, eyebrows, eyelashes, skin `young_caucasian_male`, clothes `male_casualsuit02` and `shoes05` (the worn outfit) |
| MakeHuman clothes packs pants01 / shirts01 / shoes01 | MakeHuman asset repository contributors | CC0 1.0 | downloaded and unpacked as alternatives; not worn by the production human |
| Microwave MJCF model Microwave032 (Microwave011/031 audited, not used) | NVIDIA PhysicalAI-Robotics-Manipulation-Objects-Kitchen-MJCF, distributed with RoboCasa | CC BY 4.0 | microwave device (visual meshes, textures, joints, collision shapes) |
| Generic desktop printer | this project (`blender/build_printer.py`, procedural) | project work; no third-party material | printer device |
| MuJoCo 3.5.0 | Google DeepMind | Apache-2.0 (tool) | contact dynamics of selected device parts |
| FFmpeg 4.4 | FFmpeg developers | LGPL/GPL (tool) | encoding and inspection |

Required attribution line for published videos and the gallery:

> Microwave model: NVIDIA PhysicalAI-Robotics-Manipulation-Objects-Kitchen-MJCF (CC BY 4.0), via RoboCasa.
> Human character: MakeHuman / MPFB (assets CC0). Rendered with Blender 4.5 LTS; contact dynamics with MuJoCo.

Not used: PartNet-Mobility (gated dataset, licence not accepted on the user's behalf).
