# 3D Script Model: the Sculta-Pipe language (Sculta 0.4.7)

`C2V_3DScriptModel` builds a glTF model from a Sculta-Pipe script with the Sculta engine bundled in the pack
(`code2video/vendor/sculta/`, version in its `manifest.json`). Its output is a C2V_OBJECT3D like 3D Model's, so it goes
into 3D Scene, 3D Group and Anchor the same way, and it takes 3D Model's placement inputs (`position_*`, `rotation_*`,
`scale`, `fit`, `name`, `parts_json`, `explode`, materials overrides).

Use it for hard-surface objects that primitives cannot make: lenses and barrels (revolve), threaded and knurled parts,
casings with cut-outs, machined brackets, gears, circuit boards with parts, pipes and cables (tube, sweep).

```json
{
  "box": {"class_type": "C2V_3DScriptModel", "inputs": {"script": "units(\"mm\")\nbody = box(40, 20, 6) | bevel(vertical, 2, segs=3) | mat(\"case\", color=(0.2,0.2,0.22), metallic=0.8, roughness=0.35)\nlid = box(36, 16, 1, at=(0,0,6.5)) | mat(\"lid\", color=(0.9,0.9,0.9))\npivot(\"center\")", "fit": 2.0, "name": "box", "parts_json": "[{\"name\": \"lid\"}]"}},
  "up": {"class_type": "C2V_Keyframes", "inputs": {"keys": "1: [0, 0, 0]\n2: [0, 0.4, 0]"}},
  "box_opens": {"class_type": "C2V_Animate", "inputs": {"target": ["box", 0], "property": "parts.0.position", "value": ["up", 0]}}
}
```

## What reaches the model

- Every named part (`name = expr`) becomes a glTF node with that name: the names for `parts_json`, `explode` and
  Anchor's `model/part`. Names starting with `_` stay local helpers and are not exported.
- `group("a/b", ["p", "q"])` (or `p = ... | group("a/b")`) nests parts under parent nodes `a` and `b`; `parts_json` can
  move `b` as a whole.
- `pivot("center")` on its own line puts every part's origin at its own centre, so `parts_json` rotations turn a part
  in place. `| pivot((x,y,z))` on one part, or `group(..., pivot=(x,y,z))`, sets a hinge point; turn it with
  `"pivot": "origin"` in `parts_json`.
- `inst(proto, at=[...], name="bolt")` makes parts `bolt_0`, `bolt_1`, ... sharing one mesh.
- `mat(name, color=, metallic=, roughness=, alpha=, emissive=, transmission=, double_sided=)` becomes a glTF PBR
  material with that name (transmission as `KHR_materials_transmission`, drawn as glass like 3D Primitive's
  `transmission`; Sculta writes no `KHR_materials_volume`, so its glass is thin and does not refract).
  Colours are sRGB 0-1.
- Axes: scripts are Z-up; the GLB is Y-up. Script (x, y, z) is model (x, z, -y). `units("mm")` (or cm, in, ...) scales
  to metres in the GLB; use `fit` to size the model in the scene.
- The GLB has no UVs, images, cameras, lights or animation. Labels and printed logos go on 3D Primitive cards in front
  of the part; motion comes from Animate on `explode`, on a field of an entry of `parts_json` (`parts.0.position`) and from the 3D nodes.

## Language reference

One statement per line; a statement may continue on lines starting with `|`. `#` starts a comment, `//` is floor
division. Lengths are metres unless `units()` says otherwise. Scalars and `def f(a=1)=expr` persist between lines.

Primitives (all take `at=(x,y,z)` or a list of positions, `z0=`, `rot=(rx,ry,rz)` in degrees):
`box(sx,sy,sz)`, `cyl(r,h,segs=32,axis=z)`, `cone(r0,r1,h)`, `sphere(r,segs=32)`, `icosphere(r,subdiv=1)`,
`torus(R,r)`, `pipe(ro,ri,h)`, `revolve([(r,z),...],segs=32)`, `extrude2d([(x,y),...],z0,z1,holes=[[...]])`,
`loft([(z,[(x,y),...]),...])`, `sheet([[(x,y,z),...],...],t=0.02)`, `gear(z,m=,h=,bore=)`,
`arc_tube(center=,rx=,rz=,start=,end=,r=)`, `tube([(x,y,z),...],r=)`, `thread(r0,r1,pitch,turns)` (a solid screw),
`text3d("T",height=,depth=)` (block letters, upper case).

Curves: `bezier([(x,y,z),...])`, `nurbs([...],degree=3)` give paths for `tube()` and
`sweep(profile2d, path3d, scale_end=1, twist=0)`.

Operations (`mesh | op(...)` or `op(mesh, ...)`):
`add(b,at=)`, `cut(b,at=)`, `intersect(b)`, `mirror(x|y|z)`, `array(n,step)`, `radial(n,r=,axis=z)`,
`shell(t,open_top=true)`, `subsurf(levels=1)`, `bevel(edges,w,segs=1)` with edges `vertical`, `top_rim`,
`bottom_rim`, `outer_rim`, `sharp`, `seam`, `all`; `extrude(faces,d)`, `inset(faces,amt,depth=0)` with faces `top`,
`bottom`, `sides`, `all`; `move(x,y,z)`, `rot(rx,ry,rz)`, `scale(sx,sy,sz)`, `align(axis,min|center|max,val)`,
`on(base)`, `align_z0(z)`; `smooth(angle=35)`, `flat()`, `mat(...)`, `color(r,g,b)`, `pivot(...)`, `group(path)`.

Expressions: `+ - * / // %`, `sqrt sin cos tan asin acos atan atan2 abs pi` (degrees for `rot`, radians for the
trig functions), `len()`, `sum()`, `range(n)`, list comprehensions `[e for i in range(n)]`, `[e for (x,z) in pairs]`,
list concatenation `[..] + [..]`, strings joined with `+` (`"tile_" + i`). A list of meshes piped into an operation
acts as their union: `[box(1,1,1, at=(i,0,0)) for i in range(4)] | mat("m")`.

## Errors and limits in 0.4.7

- Errors name the line: `line 2: pipe into 'mat': expected mesh`. The node fails with that message.
- A list of meshes assigned straight to a name exports nothing (`a = [box(...), sphere(...)]` gives "cannot export
  empty scene"); pipe it into an operation (`| mat(...)`, `| move(0,0,0)`) or `add()` the items.
- No nested comprehensions (`for i ... for j ...`); build the inner list with a `def` or concatenate lists.
- `inst()` returns instances, not a mesh: put `mat()` on the prototype before `inst()`.
- `load()` / `import()` of files and URLs are refused; every model is built from the script alone.
