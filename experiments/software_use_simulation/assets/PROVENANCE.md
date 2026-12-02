# Initial files of the four Blender tasks

Copied from the DigitalCoach dataset (https://huggingface.co/datasets/berkeley-hci/digital-coach, CC-BY-4.0): the first 10-second file
snapshot of coach C3's sessions, i.e. the file the learner started from. Saved by Blender 5.0.119; re-saved by Blender 4.5.14 LTS on
2026-11-23 with the render engine set to EEVEE so they open without a report (geometry, modifiers, materials and actions unchanged).

| file | dataset path | contents |
|---|---|---|
| donut_base_start.blend | 0201/C3L3/files/<first>.blend | Camera only ("empty file") |
| donut_materials_start.blend | 0202/C3L3/files/<first>.blend | Camera, Torus.001 (donut, 768 verts), Torus.002 (icing, 1263 verts, Solidify) |
| donut_fall_start.blend | 0203/C3L3/files/<first>.blend | + Sun light, materials donut-base / frosting assigned |
| donut_sprinkles_start.blend | 0204/C3L3/files/<first>.blend | + Torus.002 at z = 2.35 with the falling action Torus.002Action |
| blank_layout.blend | — | the factory start-up layout with the scene emptied (Blender 4.5.14); the server starts on it, so no splash screen shows |
