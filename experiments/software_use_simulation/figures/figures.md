# software_use_simulation: pipeline figures

**Scope:** the simulator of step 1.

## Figure 1. The whole simulator: a sentence in, a frame and a scene graph out
![Figure 1](fig1-overview.svg)
*Source: swsim/engine.py; blender/server.py; blender/ui.py*

Read it top to bottom. A sentence from the user agent (in step 1 the fake user that replays a task) is parsed against the listed forms; anything else comes back as a refusal with the forms. A parsed sentence is bound to the open file (which object `the icing` is) and expanded into a short UI program: the cursor travels, a menu pops, an operator runs. One step runs per tick of 1.2 s.
Inside Blender a small server executes the steps on the real window, lets it redraw, and copies the virtual display's framebuffer into a PNG with the cursor drawn in. The same tick returns the scene graph: every object with its vertices, modifiers, materials and keyframes, plus the window's workspace, shading and mode. Sub-goals are conditions on that graph and are re-checked every tick.

## Figure 2. From a sentence to UI steps: the parser, the binding, the plan
![Figure 2](fig2-sentence.svg)
*Source: swsim/actions.py; blender/ui.py; config/families/blender.yaml; config/ui_anchors.yaml*

The sentence is matched against the families' templates in table order, then the aliases; a slot such as <modifier> accepts only the listed words, so the arguments come out typed. The object word is resolved on the current scene graph: a role from the program (the donut = Torus.001), an exact name (torus.002), a base name when it is unique, or the camera by type; an ambiguous or unknown word is refused with the names that exist.
The plan is a list of whole-tick steps. Every plan starts with a warp: the cursor travels to an anchor measured on the factory layout (the wrench tab, the Add Modifier button) or computed live (an object's projected position, an outliner row, a frame on the timeline). Menus really pop open; moving the cursor away closes them. When the object is not yet active, two steps come first: the cursor goes to its outliner row and clicks it, because the properties editor shows the active object's tabs.

## Figure 3. One tick inside Blender: run the step, redraw, capture, read the state
![Figure 3](fig3-tick.svg)
*Source: blender/server.py; blender/execute.py; blender/capture.py; blender/state.py*

The client sends `tick`. In the next timer callback the server runs the due step with the right editor as context (the 3D viewport, the properties editor, the node editor) and tags every area for redraw. A quarter of a second later, after the window has redrawn, it reads the virtual display's framebuffer file, draws the cursor arrow at the last warp, writes the PNG and serialises the scene graph. Blender's own screenshot operator is black under software OpenGL, which is why the framebuffer file is read instead.
A step that cannot run (a modifier on the camera, an extrude outside edit mode) raises with the reason; the rest of that action's steps are dropped and the action is reported failed with the reason, exactly like a refused sentence.

## Figure 4. The state as a scene graph, and a sub-goal on it
![Figure 4](fig4-graph.svg)
*Source: blender/state.py; swsim/graph.py; config/programs/blender_donut_materials.yaml*

Every tick the file is serialised into nodes with attributes: one node per object (type, vertex count, location, scale, smooth shading, the modifiers by type with their settings, the materials and the first base colour, the keyframes, the instances the geometry nodes produce), one per material, and a `blender` node for the window (workspace, shading, mode, frame, the active object). A sub-goal is a conjunction of conditions on these attributes; a node that does not exist yet, or a modifier that is absent, makes the condition false rather than an error.
Because the graph is re-read every tick, a sub-goal can go true and false again; the record keeps when it was first true and last true. The example is the materials task's second sub-goal; the last two graph rows are from the fall and sprinkles tasks.
