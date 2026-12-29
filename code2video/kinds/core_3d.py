from __future__ import annotations

from pathlib import Path

from ..schema.registry import Param as P, register
from ..schema.validate import register_fields

SCRIPT = "kinds/scene3d.js"
ENGINES = ("pygfx", "raycast", "blender")
TONE_MAPPING = ("none", "linear", "reinhard", "cineon", "aces", "agx", "neutral")
SHADOWS = ("off", "basic", "pcf", "vsm")
RAY_SHADOWS = ("auto", "on", "off")
SHAPES_3D = ("box", "sphere", "plane", "cylinder", "cone", "torus", "text", "svg")
MATERIALS = ("standard", "basic", "shadow", "toon")
SHADINGS = ("file", "pbr", "toon", "unlit")
BLENDS = ("auto", "straight", "premultiplied")
SURFACES = ("none", "brushed", "scratched", "concrete", "noise")
MODEL_SURFACES = ("none", "marble", "stone")
LAYOUTS = ("grid", "random", "ring", "list")
GEOMETRY = ("size", "segments", "tube", "text", "font", "weight", "text_size", "depth", "bevel", "path", "radius")
GROUPED = ("model", "primitive", "group", "instances", "emitter")
EMITTER_SHAPES = ("point", "box", "sphere", "disc")
BLENDER_EXT = (".blend", ".abc", ".usd", ".usda", ".usdc", ".usdz", ".vdb")
MODEL_EXT = (".glb", ".gltf", *BLENDER_EXT, ".fbx", ".obj", ".stl", ".ply")
ENV_FOLDER = Path(__file__).resolve().parents[1] / "data" / "env"
ENV_PRESETS = ("none", "studio", "window", "overcast", "sunny", "sunset", "street_night", "indoor_lamps")
BLENDER_ONLY = "drawn by engine blender only"
LIGHT_TYPES = ("ambient", "hemisphere", "directional", "point", "spot", "rectArea")


def names(only) -> list[str]:
    return [str(n).strip() for n in (only.split(",") if isinstance(only, str) else only or []) if str(n).strip()]


def _placement(scale_doc: str = "Uniform scale.") -> list[P]:
    return [
        P("position", "vec3", [0.0, 0.0, 0.0], "Position, scene units."),
        P("rotation", "vec3", [0.0, 0.0, 0.0], "Rotation, degrees about X, Y, Z (applied in that order, after "
          "quaternion)."),
        P("quaternion", "json", None, "Base orientation [x, y, z, w] (as LOAD3D_MODEL_INFO); null = none.",
          animatable=False),
        P("scale", "number", 1.0, scale_doc, unit="times"),
        P("scale_xyz", "vec3", [1.0, 1.0, 1.0], "Per-axis scale, multiplied with scale."),
        P("pivot", "vec3", [0.0, 0.0, 0.0], "Point the rotations and scales turn about, from the position in the "
          "object's own units: parts of one thing (a phone's screen, a box face, a wing at its hinge) share a pivot "
          "and turn together."),
        P("visible", "bool", True, "Show the object."),
        P("opacity", "number", 1.0, "Multiplies the material opacity.", min=0, max=1, unit="share"),
        P("cast_shadow", "bool", True, "Casts shadows (when the scene has shadows on).", animatable=False),
        P("receive_shadow", "bool", True, "Receives shadows.", animatable=False),
        P("name", "string", "", "Name for the 3D Scene's anchors: an Anchor on the scene layer with anchor <name> "
          "measures the object's projected box, <name>/<part> a model part's, <name>@x,y,z a point in its own units.",
          animatable=False),
    ]


def _toon() -> list[P]:
    return [
        P("shade_color", "color", "#999999", "Toon: the shade colour, multiplied with the base colour and texture where "
          "the surface turns from a light or lies in a received shadow."),
        P("shade_threshold", "number", 0.0, "Toon: where light turns to shade, as the cosine between the surface and "
          "the light (-1 to 1; 0 = the terminator, above 0 more shade).", min=-1, max=1, unit="share"),
        P("shade_softness", "number", 0.05, "Toon: half width of the step from light to shade in that cosine (0.01 a "
          "hard edge, 0.5 soft).", min=0, max=1, unit="share"),
        P("rim_color", "color", "#ffffff", "Toon: rim light colour, added at grazing angles."),
        P("rim_width", "number", 0.3, "Toon: how far the rim reaches in from the silhouette (0-1).", min=0, max=1, unit="share"),
        P("rim_strength", "number", 0.0, "Toon: rim light strength; 0 = none.", min=0, unit="times"),
        P("rim_alpha", "number", 0.0, "Toon: opacity added at grazing angles (gauze reads denser at its edges); 0 = "
          "none.", min=0, max=1, unit="share"),
        P("matcap", "media", None, "Toon: a matcap image (a lit sphere) added by the surface's view-space normal: "
          "lacquer, foil, metal sheen.", animatable=False),
        P("matcap_strength", "number", 1.0, "Toon: strength of the matcap.", min=0, unit="times"),
        P("outline_width", "number", 0.0, "Outline width, fraction of the layer height (0.002 is about 2 px at 1080p), "
          "drawn as an inverted hull behind the surface; any material; 0 = none.", min=0, unit="lh"),
        P("outline_color", "color", "#1a1a1a", "Outline colour (unlit)."),
        P("blend", "enum", "auto", "Transparency: auto (as the material or file says), straight or premultiplied "
          "(the colour is already multiplied by alpha, blended One / OneMinusSrcAlpha, as game hair and gauze). With "
          "straight or premultiplied the surface draws twice: alpha at or above alpha_cutoff in depth order, the rest "
          "after it, sorted by object.", options=BLENDS, animatable=False),
        P("alpha_cutoff", "number", 0.5, "With blend straight or premultiplied: alpha from which a fragment is drawn in "
          "the depth-ordered pass.", min=0, max=1, animatable=False, unit="share"),
    ]


def _finish() -> list[P]:
    return [
        P("clearcoat", "number", 0.0, "A clear varnish over the surface, with highlights of its own (car paint, lacquer): 0 = none, 1 = whole.",
          min=0, max=1, unit="share"),
        P("clearcoat_roughness", "number", 0.03, "How dull that varnish is, 0-1.", min=0, max=1, unit="share"),
        P("subsurface", "number", 0.0, "Engine blender: the share of light that enters the surface and comes out beside (skin, wax, milk, "
          "marble, leaves), 0-1.", min=0, max=1, unit="share"),
        P("subsurface_radius", "number", 0.05, "How far that light spreads inside, scene units.", min=0, unit="scene"),
        P("subsurface_color", "color", "#ff7c59", "Which colours spread farthest: red for skin, white for all alike."),
        P("sheen", "number", 0.0, "Soft light at grazing angles, as velvet, felt and dusty cloth have it, 0-1.", min=0, max=1, unit="share"),
        P("sheen_roughness", "number", 0.5, "How wide that light reaches in from the edges, 0-1.", min=0, max=1, unit="share"),
        P("sheen_color", "color", "#ffffff", "Its colour."),
        P("anisotropy", "number", 0.0, "Draws highlights out into streaks, as on brushed or turned metal, 0-1.", min=0, max=1, unit="share"),
        P("anisotropy_rotation", "number", 0.0, "Direction of the streaks, degrees from the width of the texture.", unit="deg"),
        P("displacement", "number", 0.0, "Engine blender: raises the shape by the relief of surface, by up to this height from its lowest to its "
          "highest point, scene units; needs a surface.", min=0, unit="scene"),
        P("edge_wear", "number", 0.0, "Engine blender: edges worn bare and smooth, 0-1: single chips at 0.25, a broken ragged line at 0.6, spreading onto the faces at 1.", min=0, max=1, unit="share"),
        P("dust", "number", 0.0, "Engine blender: dust on what faces up and in the corners, 0-1.", min=0, max=1, unit="share"),
        P("marks", "number", 0.0, "Engine blender: fingerprints and fine scratches, 0-1.", min=0, max=1, unit="share"),
        P("roughness_variation", "number", 0.0, "Engine blender: uneven shine, patches duller and glossier than roughness says, 0-1.",
          min=0, max=1, unit="share"),
    ]


FINISH = {q.name: q.default for q in _finish()}


def _light_path() -> list[P]:
    return [
        P("seen_by_camera", "bool", True, "Engine blender: off = the camera does not see the object; it still blocks light, casts its "
          "shadow and shows in mirrors and glass.", animatable=False),
        P("cast_caustics", "bool", False, "Engine blender: light of a lamp with caustics on goes through this glass and gathers into a "
          "patch behind it.", animatable=False),
        P("receive_caustics", "bool", False, "Engine blender: such patches of light fall on this object.", animatable=False),
    ]


register("layer", "scene3d", [
    P("objects", "object3d_list", [], "Models, primitives, cameras and lights (OBJECT3D).", animatable=False),
    P("width", "number", 1.0, "Width, fraction of the canvas width.", min=0, unit="w"),
    P("height", "number", 1.0, "Height, fraction of the canvas height.", min=0, unit="h"),
    P("background", "color", "", "Colour behind the 3D scene; empty = transparent, the layers below show through."),
    P("camera", "int", 0, "Which of the connected cameras shows the scene, 0 = the first connected. Keyframes with hold on "
      "params.camera cut between cameras.", min=0),
    P("antialias", "bool", True, "Smooth the edges of the objects.", animatable=False),
    P("supersample", "number", 1.0, "Draws the scene this many times larger and scales it down: finer edges and "
      "textures, slower.", min=1, max=4,
      animatable=False, unit="times"),
    P("tone_mapping", "enum", "neutral", "How very bright light is brought into the range of the picture: neutral "
      "keeps the colours, aces, agx and cineon look like film, none cuts off at white.", options=TONE_MAPPING, animatable=False),
    P("exposure", "number", 1.0, "Brightness of the whole 3D scene; 1 = unchanged.", min=0, unit="times"),
    P("shadows", "enum", "off", "Shadow maps: off, basic (hard), pcf (filtered), vsm (soft).", options=SHADOWS,
      animatable=False),
    P("shadow_map_size", "int", 2048, "Sharpness of the shadows: a higher number gives finer shadow edges and takes "
      "longer.", min=256, max=8192, animatable=False),
    P("typefaces", "json", {}, "Written before rendering: glyph files for 3D text outside the shipped set, "
      "{\"family:weight\": media reference}.", animatable=False),
    P("ray_traced_shadows", "enum", "auto", "Exact shadows drawn ray by ray: auto uses them when a moving character "
      "or a cut-out texture (leaves, hair) casts a shadow, on always, off never. Works with shadows switched on.", options=RAY_SHADOWS, animatable=False),
    P("engine", "enum", "pygfx", "Native backend's 3D renderer: pygfx (raster, fast), raycast (ComfyUI core's ray "
      "caster, as Render Mesh draws the Load 3D viewer's scene) or blender (Cycles path tracing by the Blender installed "
      "on this machine: things mirror and light each other). The Chrome backend draws with three.js either way.",
      options=ENGINES, animatable=False),
    P("samples", "int", 128, "Engine blender: Cycles samples, the most light paths drawn for a pixel; more gives cleaner "
      "glass, soft shadows and blur, and takes longer.", min=1, max=65536, animatable=False),
    P("bounces", "int", 12, "Engine blender: how many times light goes on from surface to surface or through glass; too few and "
      "glass behind glass turns black. Glossy and matt surfaces take a third of it.", min=0, max=1024, animatable=False),
    P("clamp", "number", 10.0, "Engine blender: the brightest one path of bounced light may add to a pixel; lower takes out single "
      "white dots and dims bounced light, 0 = no limit.", min=0, animatable=False),
    P("volume_bounces", "int", 8, "Engine blender: how many times light goes on inside fog, smoke and other volumes of the models; each time makes "
      "them brighter and softer. Thick white clouds take 32 and more, 0 = only light straight from the lamps and the surroundings.",
      min=0, max=1024, animatable=False),
    P("noise_threshold", "number", 0.015, "Engine blender: a pixel is finished before it has all its samples once its noise is below this; lower keeps "
      "fog and dark places exact and takes longer, 0 = every pixel takes all samples.", min=0, max=1, animatable=False),
    P("fog", "color", "", "Colour of the fog; empty = no fog. Objects fade into it between fog_near and fog_far."),
    P("fog_near", "number", 5.0, "Distance where the fog starts.", min=0, unit="scene"),
    P("fog_far", "number", 30.0, "Distance where the fog is complete.", min=0, unit="scene"),
    P("ambient_occlusion", "number", 0.0, "Darkens creases, corners and the places where things touch, 0-1; 0 = off.",
      min=0, max=1, unit="share"),
    P("ao_radius", "number", 0.25, "How far that darkening reaches, scene units.", min=0, unit="scene"),
    P("bloom", "number", 0.0, "How strongly bright places glow: glowing materials, sparks, highlights; 0 = no glow.", min=0, unit="times"),
    P("bloom_threshold", "number", 1.0, "How bright a place has to be to glow; 1 = white, lower makes more of the "
      "scene glow.", min=0, unit="times"),
    P("bloom_radius", "number", 0.04, "Reach of the glow, fraction of the layer height.", min=0, unit="lh"),
], "A three.js scene as one layer: its own WebGL canvas, transparent by default.", script=SCRIPT)

register("object3d", "model", [
    P("src", "media", None, "Model file: GLB, GLTF (with its files beside it), BLEND, ABC (Alembic), USD, USDA, USDC, USDZ or VDB (OpenVDB, the first file of a "
      "numbered sequence stands for all of it), opened with the Blender installed on the machine, FBX, OBJ, STL or PLY.",
      required=True, animatable=False),
    *_placement(),
    P("fit", "number", 0.0, "0 = the file's own size and origin; > 0 = centred on the origin and scaled so its "
      "bounding sphere has this diameter.", min=0, animatable=False, unit="scene"),
    P("animation", "string", "", "Embedded animation clip: its name or index (\"0\"); empty = none, and for a file opened with Blender whose shapes or "
      "materials change over time everything in it, as Blender plays it.",
      animatable=False),
    P("animation_speed", "number", 1.0, "Clip seconds per layer second.", unit="times"),
    P("animation_offset", "number", 0.0, "Clip time at the layer start, seconds.", unit="s"),
    P("animation_loop", "bool", True, "Loop the clip; off = hold its last pose.", animatable=False),
    P("animation_time", "number", -1.0, "Clip time in seconds, wins over speed / offset when >= 0 (animate it to map "
      "time freely).", unit="s"),
    P("animation2", "string", "", "A second clip of the same file mixed with the first by animation_mix; empty = none.",
      animatable=False),
    P("animation2_offset", "number", 0.0, "The second clip's time at the layer start, seconds (it runs at "
      "animation_speed and loops or holds as the first).", unit="s"),
    P("animation_mix", "number", 0.0, "How much of the second animation is mixed in, 0-1 (animate 0 -> 1 over a time to cross-fade).",
      min=0, max=1, unit="share"),
    P("tint", "color", "", "Multiplies every material colour; empty = none."),
    P("metalness", "number", 1.0, "Multiplies the materials' metalness.", min=0, unit="times"),
    P("roughness", "number", 1.0, "Multiplies the materials' roughness.", min=0, unit="times"),
    P("wireframe", "bool", False, "Draw edges only."),
    P("surface", "enum", "none", "A generated stone surface for a GLB, needing no UVs: marble (light with grey veins) "
      "or stone (dark, mottled, faint light veins) as vertex colours from 3D noise in the model's own space, under "
      "tint, plus a roughness map box-projected on it; made before rendering.", options=MODEL_SURFACES,
      animatable=False),
    P("surface_strength", "number", 1.0, "Vein contrast and roughness variation of the surface.", min=0,
      animatable=False, unit="times"),
    P("parts", "json", [], "Changes to named parts of a glTF model: [{name, visible, opacity, color, tint, emissive, "
      "metalness, roughness, position, rotation, scale, explode, pivot, clearcoat, clearcoat_roughness, subsurface, subsurface_radius, "
      "subsurface_color, sheen, sheen_roughness, sheen_color, anisotropy, anisotropy_rotation, edge_wear, dust, marks, roughness_variation, "
      "surface, surface_strength, surface_repeat, displacement}, ...]; name matches a node, mesh or material "
      "name (* wildcards). position moves the part in the model's own units, rotation (degrees about x, y, z) and "
      "scale turn it about its centre (pivot 'origin': its own origin; a skeleton joint always turns about its "
      "origin), on top of the clip's pose; explode multiplies the model's explode for it. The material fields from clearcoat to displacement are those of a "
      "3D Primitive; surface (brushed, scratched, concrete, noise) needs no UVs, surface_repeat is how many tiles of it go across the part. The material entries also take "
      "shading, blend, alpha_cutoff and the toon params (shade_color ... outline_color; not matcap). Values animate "
      "(keyframes); shading, blend and alpha_cutoff are read at the layer start."),
    P("explode", "number", 0.0, "Exploded view: every part moves away from the model's centre by this multiple of its "
      "own offset from it (0 = assembled).", unit="times"),
    P("markers", "json", {}, "Named points for scene queries: {name: {point: [x, y, z], facing: [x, y, z], up: [x, y, "
      "z], size, part}} in the model file's coordinates (facing: where the feature looks; size: its height; part: a "
      "node it moves with); the agent's scene view takes name@marker. Not drawn.", animatable=False),
    P("shading", "enum", "file", "file (as the glTF says: PBR, KHR_materials_unlit unlit, VRMC_materials_mtoon "
      "toon with the file's values), pbr, toon (cel shading by the lights with the toon params below) or unlit for "
      "every material; parts entries set it per material.", options=SHADINGS, animatable=False),
    *_toon(),
    *_light_path(),
], "A model file.", script=SCRIPT, targets=("object3d",))

_MATERIAL = [
    P("material", "enum", "standard", "standard (PBR, lit), basic (unlit, flat colour), shadow (a shadow catcher: "
      "only the shadows it receives are drawn, black at its opacity, over the layers below) or toon (cel shading "
      "by the lights, see the toon params).", options=MATERIALS, animatable=False),
    P("color", "color", "#ffffff", "Base colour (multiplies the texture)."),
    P("metalness", "number", 0.0, "0-1.", min=0, max=1, unit="share"),
    P("roughness", "number", 0.5, "0-1.", min=0, max=1, unit="share"),
    P("emissive", "color", "#000000", "Emitted colour."),
    P("emissive_intensity", "number", 1.0, "Emission strength.", min=0),
    P("wireframe", "bool", False, "Draw edges only."),
    P("side", "enum", "front", "Faces drawn: front or both sides.", options=("front", "double"), animatable=False),
    P("flat_shading", "bool", False, "Faceted shading.", animatable=False),
    P("texture", "media", None, "Colour texture (an image).", animatable=False),
    P("video", "media", None, "Video texture, frame-exact like a video layer; wins over texture.", animatable=False),
    P("video_speed", "number", 1.0, "Video seconds per layer second.", min=0, animatable=False, unit="times"),
    P("video_trim_start", "number", 0.0, "Seconds skipped at the start of the video.", min=0, animatable=False, unit="s"),
    P("video_loop", "bool", True, "Loop the video.", animatable=False),
    P("layer", "layer", None, "A layer shown on the surface in place of a texture, laid out on it as its canvas (positions and sizes are "
      "fractions of the surface); its clock is the 3D scene's.", animatable=False),
    P("layer_background", "color", "#000000", "What is behind that layer.", animatable=False),
    P("texture_region", "json", None, "The part of the texture or video shown, [x0, y0, x1, y1] as fractions of the "
      "image (y down); null = all of it.", animatable=False),
    P("texture_repeat", "vec2", [1.0, 1.0], "Tiles of every map across a face (box, plane, sphere...), or per scene "
      "unit on text and svg; above 1 the maps repeat.", animatable=False),
    P("texture_offset", "vec2", [0.0, 0.0], "Shift of every map, in tiles.", animatable=False),
    P("roughness_map", "media", None, "Roughness map (its green channel multiplies roughness).", animatable=False),
    P("metalness_map", "media", None, "Metalness map (its blue channel multiplies metalness).", animatable=False),
    P("normal_map", "media", None, "Tangent-space normal map.", animatable=False),
    P("normal_scale", "number", 1.0, "Strength of the normal map.", min=0, unit="times"),
    P("surface", "enum", "none", "A generated surface: brushed or scratched metal, concrete or noise, as roughness "
      "and normal maps made before rendering (a map given above wins); tile it with texture_repeat.",
      options=SURFACES, animatable=False),
    P("surface_strength", "number", 1.0, "Relief and roughness variation of the generated surface.", min=0,
      animatable=False, unit="times"),
    P("transmission", "number", 0.0, "Glass: the share of light that passes through (0-1). Reflections and "
      "highlights stay, the body colour fades and what is behind shows through.", min=0, max=1, unit="share"),
    P("ior", "number", 1.5, "Index of refraction of the glass (1.5 glass, 1.33 water), as three.js "
      "MeshPhysicalMaterial.ior and glTF KHR_materials_ior.", min=1, max=2.333),
    P("thickness", "number", 0.0, "Glass thickness in scene units, as three.js MeshPhysicalMaterial.thickness and glTF "
      "KHR_materials_volume: above 0 what is behind is refracted (bent through the glass), 0 = thin glass, no bending.",
      min=0, unit="scene"),
    *_toon(),
    *_light_path(),
    *_finish(),
]

register("object3d", "primitive", [
    P("shape", "enum", "box", "box, sphere, plane, cylinder, cone, torus, text (extruded) or svg (an extruded SVG "
      "path).", options=SHAPES_3D, animatable=False),
    P("size", "vec3", [1.0, 1.0, 1.0], "Width, height, depth in scene units (sphere, cylinder, cone, torus: "
      "diameter x height x diameter; plane: width x height; svg: the box the path is fitted into)."),
    P("segments", "int", 48, "Curve segments.", min=3, max=512, animatable=False),
    P("tube", "number", 0.15, "Torus tube radius.", min=0, unit="scene"),
    P("text", "text", "", "Text for shape text; \\n breaks lines; keyframes hold each text until the next."),
    P("font", "string", "Inter", "Font for text: a bundled font, a font installed on the rendering machine, or input:<file>.",
      animatable=False),
    P("weight", "int", 400, "Font weight.", min=100, max=900, animatable=False),
    P("text_size", "number", 0.5, "Font size (em) in scene units.", min=0, unit="scene"),
    P("depth", "number", 0.1, "Extrusion depth of text and svg.", min=0, unit="scene"),
    P("bevel", "number", 0.0, "Bevel size of text and svg.", min=0, unit="scene"),
    P("path", "path", "", "SVG path data for shape svg (y down as in SVG)."),
    P("radius", "number", 0.0, "Corner radius of box and plane, scene units: rounded corners in x / y (a phone body, "
      "a screen); the texture spans the whole rounded face.", min=0, unit="scene"),
    *_MATERIAL,
    *[q for q in _placement() if q.name != "scale"],
], "A primitive or extruded text / SVG with a material. Centred on the origin.", script=SCRIPT,
    targets=("object3d",))

register("object3d", "group", [
    P("objects", "object3d_list", [], "Models, primitives, instances and groups moved, turned, scaled and faded as one; "
      "each keeps its own placement and animation inside the group.", animatable=False),
    *_placement(),
], "A group of objects with its own placement: an assembly that moves as a whole while its parts move in it.",
    script=SCRIPT, targets=("object3d",))

register("object3d", "instances", [
    P("template", "object3d_list", [], "The primitive repeated: a list of one OBJECT3D of kind primitive.",
      required=True, animatable=False),
    P("layout", "enum", "grid", "grid (grid x spacing), random (count in a box of size), ring (count on a circle of "
      "diameter size x) or list (the instances given in list).", options=LAYOUTS, animatable=False),
    P("count", "int", 100, "Instances for random and ring.", min=0, max=100000, animatable=False),
    P("grid", "vec3", [10.0, 10.0, 1.0], "Columns, rows and layers of the grid.", animatable=False),
    P("spacing", "vec3", [1.0, 1.0, 1.0], "Distance between grid cells.", animatable=False),
    P("size", "vec3", [10.0, 10.0, 10.0], "Box of the random layout; size x is the ring's diameter.",
      animatable=False),
    P("list", "json", [], "For layout list: [{position, rotation, scale, color, region}, ...] (scale a number or "
      "[x, y, z], region [x0, y0, x1, y1] of the template's texture). Keyframes of whole lists, alike in length and "
      "fields, move every instance on its own."),
    P("seed", "int", 1, "Random seed.", animatable=False),
    P("jitter", "number", 0.0, "Random position offset, fraction of the spacing (grid) or of the size (ring).", min=0,
      animatable=False, unit="share"),
    P("scale_range", "vec2", [1.0, 1.0], "Random scale between these two.", animatable=False),
    P("turn", "vec3", [0.0, 0.0, 0.0], "Random rotation up to these degrees about x, y, z.", animatable=False),
    P("colors", "json", [], "Colours picked at random per instance (multiply the template's colour); [] = none.",
      animatable=False),
    P("tiles", "json", None, "[columns, rows]: instance i shows tile i (row by row) of the template's texture, as a "
      "photo cut into pieces; null = the whole texture.", animatable=False),
    P("wave_amplitude", "number", 0.0, "Height of a travelling wave over x / z (a surface of particles).", unit="scene"),
    P("wave_length", "number", 4.0, "Wavelength of the wave.", min=0.001, unit="scene"),
    P("wave_speed", "number", 1.0, "Wave speed, units per second.", unit="scene"),
    P("spin", "number", 0.0, "Turning speed of each instance, degrees per second about its own random axis.", unit="deg"),
    P("reveal", "number", 1.0, "Share of the instances shown (0-1): each one grows from nothing in turn.", min=0,
      max=1, unit="share"),
    P("reveal_order", "enum", "index", "Order the instances appear in: index, random, or center (nearest to the "
      "centre first).", options=("index", "random", "center"), animatable=False),
    *_placement(),
], "Many copies of one primitive in one object: grids of tiles, particle fields, rings; per instance position, "
   "rotation, scale, colour and texture tile, a wave, spin and a staggered reveal.", script=SCRIPT,
    targets=("object3d",))

register("object3d", "emitter", [
    P("shape", "enum", "box", "Where particles are born: point, box (extent), sphere (an ellipsoid of extent) or disc "
      "(an ellipse of extent x by z, flat in y).", options=EMITTER_SHAPES, animatable=False),
    P("extent", "vec3", [1.0, 1.0, 1.0], "Size of the emitter volume, scene units.", animatable=False),
    P("seed", "int", 1, "Another number gives another arrangement of the particles; the same number always gives "
      "the same one.", animatable=False),
    P("rate", "number", 100.0, "Particles born per second; rate x lifetime are alive at once.", min=0,
      animatable=False, unit="rate"),
    P("prewarm", "number", 0.0, "Seconds the emitter had already run at the layer start (the air already full).",
      min=0, animatable=False, unit="s"),
    P("lifetime", "number", 3.0, "Seconds a particle lives.", min=0.01, animatable=False, unit="s"),
    P("lifetime_var", "number", 0.3, "Random spread of the lifetime, fraction.", min=0, max=1, animatable=False, unit="share"),
    P("velocity", "vec3", [0.0, 1.0, 0.0], "Direction and speed the particles start with, scene units per second.", animatable=False),
    P("speed_var", "number", 0.3, "Random spread of the speed, fraction.", min=0, max=1, animatable=False, unit="share"),
    P("spread", "number", 30.0, "Width of the cone of start directions around velocity, degrees (360 = every "
      "direction).", min=0, max=360, animatable=False, unit="deg"),
    P("gravity", "vec3", [0.0, 0.0, 0.0], "Constant pull on the particles: 0, -9.8, 0 lets them fall, a positive y "
      "makes them rise (embers, smoke).", animatable=False),
    P("drag", "number", 0.0, "How quickly the air slows the particles down; 0 = not at all.", min=0, animatable=False, unit="freq"),
    P("turbulence", "number", 0.0, "How far the particles are blown about, scene units; 0 = they fly straight.", min=0, animatable=False, unit="scene"),
    P("turbulence_scale", "number", 1.0, "Size of the swirls that blow them about, scene units.", min=0.001, animatable=False, unit="scene"),
    P("turbulence_speed", "number", 0.3, "How fast these swirls change.", min=0,
      animatable=False, unit="freq"),
    P("size", "number", 0.05, "Particle diameter at birth, scene units.", min=0, animatable=False, unit="scene"),
    P("size_end", "number", -1.0, "Diameter at the end of life; -1 = the same as size.", min=-1, animatable=False, unit="scene"),
    P("size_var", "number", 0.3, "Random spread of the size, fraction.", min=0, max=1, animatable=False, unit="share"),
    P("color", "color", "#ffb050", "Emitted colour at birth."),
    P("color_end", "color", "", "Emitted colour at the end of life; empty = the same."),
    P("intensity", "number", 4.0, "Brightness of the particles; above the 3D Scene's bloom_threshold they glow.", min=0, unit="times"),
    P("fade_in", "number", 0.1, "Fade in over this fraction of the life.", min=0, max=1, animatable=False, unit="share"),
    P("fade_out", "number", 0.4, "Fade out over this fraction of the life.", min=0, max=1, animatable=False, unit="share"),
    P("flicker", "number", 0.0, "Flicker depth 0-1: each particle's brightness wavers at its own phase.", min=0, max=1,
      animatable=False, unit="share"),
    P("flicker_speed", "number", 6.0, "Flickers per second.", min=0, animatable=False, unit="freq"),
    P("softness", "number", 0.6, "Softness of each particle's edge: 0 a hard disc, 1 a soft spot.", min=0, max=1,
      animatable=False, unit="share"),
    *[q for q in _placement() if q.name not in ("cast_shadow", "receive_shadow", "opacity")],
    P("time_offset", "number", 0.0, "Starts the particles as if they had already run this many seconds. For a scene "
      "cut into several shots: give each shot its start time in the film and the particles run on.", animatable=False, unit="s"),
    P("min_size", "number", 0.0, "Smallest size a far particle is drawn at, so distant ones stay visible as points "
      "of light; 0 = off.", min=0, animatable=False, unit="lh"),
], "Glowing particles (sparks, embers, fireflies, dust motes in light): round sprites facing the camera, born in a "
   "volume, moved by velocity, gravity, drag and turbulence, with size, colour and fade over their life and flicker. "
   "Each particle is a closed-form function of seed, birth and age, so any frame renders alone. They emit light "
   "(added, unlit), are hidden by the scene's surfaces, fog and depth of field reach them; they move with the emitter.",
    script=SCRIPT, targets=("object3d",))

register("object3d", "camera", [
    P("position", "vec3", [0.0, 0.0, 5.0], "Position."),
    P("target", "vec3", [0.0, 0.0, 0.0], "Look-at point."),
    P("up", "vec3", [0.0, 1.0, 0.0], "Up direction for look-at."),
    P("roll", "number", 0.0, "Roll about the view axis, degrees.", unit="deg"),
    P("quaternion", "json", None, "World rotation [x, y, z, w]; used instead of target when set."),
    P("fov", "number", 50.0, "Vertical field of view, degrees: up to 179 in perspective, up to 360 with a fisheye.",
      min=0.1, max=360, unit="deg"),
    P("near", "number", 0.1, "Near plane.", min=0, unit="scene"),
    P("far", "number", 1000.0, "Far plane.", min=0, unit="whole"),
    P("projection", "enum", "perspective", "perspective, orthographic, or fisheye: an equidistant fisheye lens, distance "
      "from the picture's centre proportional to the angle from the view axis.",
      options=("perspective", "orthographic", "fisheye"), animatable=False),
    P("ortho_height", "number", 0.0, "Orthographic view height; 0 = what the perspective view shows at the target.",
      min=0, unit="scene"),
    P("image_circle", "number", 0.0, "Fisheye: the angle the lens covers, degrees; the picture is black outside that "
      "circle. 0 = the same as fov, a circle as high as the layer; wider than fov fills the frame.", min=0, max=360, unit="deg"),
    P("keys", "json", [], "Camera keys [{t, position, target, up, roll, quaternion, fov, near, far, ortho_height, "
      "image_circle, easing}, ...], t in layer seconds: fields given in keys win over the params above; position, target and "
      "the numbers interpolate, quaternions slerp, easing shapes the segment that starts at a key.",
      animatable=False),
    P("dof", "bool", False, "Depth of field (bokeh post-process).", animatable=False),
    P("focus", "number", 0.0, "Focus distance; 0 = the distance to the target.", min=0, unit="scene"),
    P("aperture", "number", 0.02, "How fast the blur grows away from the focus plane: disc radius = 0.4 x layer width x this x "
      "distance in scene units, up to max_blur.", min=0),
    P("max_blur", "number", 0.01, "The largest blur: disc radius = 0.4 x layer width x this. 0.01 is 8 px at 1920.", min=0, unit="share"),
], "A camera; fields as LOAD3D_CAMERA. Several keys make a camera move.", script=SCRIPT, targets=("object3d",))

register("object3d", "lights", [
    P("lights", "json", [], "Lights: {type (ambient, hemisphere, directional, point, "
      "spot, rectArea), color, intensity, position, target, range, inner_cone_angle, outer_cone_angle (degrees), "
      "ground_color, width, height, cast_shadow, radius, volume, caustics, only}; radius (as core's lights) is the light's size for "
      "soft shadows, the sun's angular diameter in degrees for directional, the bulb's radius in scene units for "
      "point and spot (0 = hard); volume (spot lights, 0 = none) makes the cone visible in the air, a light shaft "
      "of that density; rectArea casts no shadow on the pygfx and raycast engines. Engine blender: caustics (true) "
      "gathers the lamp's light behind the glass with cast_caustics, on the objects with receive_caustics; only is a list of "
      "names of objects and groups (* for any letters), the lamp lights nothing else."),
    P("environment", "json", None, "Sky and ground {color, ground_color, intensity}: hemisphere "
      "(ambient without ground_color) light."),
    P("env_map", "media", None, "Equirectangular image used as environment (reflections and image-based light).",
      animatable=False),
    P("env_maps", "json", [], "Surroundings that change over time, in place of env_map: [{t, src, easing}, ...], t in layer seconds. Each map goes "
      "over into the next as light, the first holds before its time and the last after it; easing shapes the way from a map to the next.",
      animatable=False),
    P("env_preset", "enum", "none", "Ready-made surroundings that metal, glass and glossy things reflect: studio = "
      "a white photo studio with soft boxes, window = a room lit by one window, overcast = grey sky, sunny = sun and "
      "clouds, sunset = low warm sun, street_night = street lamps at night, indoor_lamps = warm lamps in a wooden room. "
      "A connected environment picture takes its place.",
      options=ENV_PRESETS, animatable=False),
    P("env_intensity", "number", 1.0, "Environment map strength.", min=0, unit="times"),
    P("env_rotation", "number", 0.0, "Environment map turn about Y, degrees.", unit="deg"),
    P("env_background", "bool", False, "Show the environment map behind the scene.", animatable=False),
], "Lights and environment.", script=SCRIPT, targets=("object3d",))

register_fields("lights", "lights", ("type", "color", "intensity", "position", "target", "range", "inner_cone_angle",
                                     "outer_cone_angle", "ground_color", "width", "height", "cast_shadow", "shadow_area", "radius", "volume",
                                     "caustics", "only"))
register_fields("lights", "environment", ("color", "ground_color", "intensity"))
register_fields("lights", "env_maps", ("t", "src", "easing"))
register_fields("camera", "keys", ("t", "position", "target", "up", "roll", "quaternion", "fov", "near", "far", "ortho_height", "image_circle",
                                    "easing"))
register_fields("model", "parts", ("name", "visible", "opacity", "color", "tint", "emissive", "metalness", "roughness", "position",
                                   "rotation", "scale", "explode", "pivot", "surface", "surface_strength", "surface_repeat", *FINISH, "shading", *(q.name for q in _toon() if q.name != "matcap")))
register_fields("model", "markers", ("point", "facing", "up", "size", "part"))
register_fields("instances", "list", ("position", "rotation", "scale", "color", "region"))
