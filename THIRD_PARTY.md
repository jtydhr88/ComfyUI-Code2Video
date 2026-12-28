# Third-party code and files

Code2Video is GPL-3.0. The code and files below were copied or ported from projects under licences that allow it.
Ported files keep their origin in a header comment; vendored files keep their licence beside them. All licence texts
are also in `licenses/`. Downloads were plain HTTP requests from the source given; archives were unpacked only.

## Shipped unchanged

| Name | Version | Files | Source | Licence |
|---|---|---|---|---|
| lottie-web (light build: SVG renderer, no expressions) | 5.13.0 | `web/runtime/vendor/lottie/lottie_light.min.js`, `LICENSE.md` | https://registry.npmjs.org/lottie-web/-/lottie-web-5.13.0.tgz (`build/player/`) | MIT (`licenses/lottie-web-MIT.md`) |
| three.js | 0.187.0 | `web/runtime/vendor/three/three.core.js`, `three.module.js`, `LICENSE` | https://registry.npmjs.org/three/-/three-0.187.0.tgz (`build/`) | MIT (`licenses/three.js-MIT.txt`) |
| three.js addons | 0.187.0 | `web/runtime/vendor/three/addons/` (loaders GLTF, FBX, OBJ, STL, PLY, HDR, Font, SVG; geometries/TextGeometry; postprocessing EffectComposer, Pass, RenderPass, ShaderPass, MaskPass, BokehPass, OutputPass; shaders Copy, Bokeh, Output; lights RectAreaLightUniformsLib, RectAreaLightTexturesLib; environments/RoomEnvironment, which `code2video/render/native/three_d/studio.py` computes for the native renderer; utils BufferGeometryUtils, SkeletonUtils; curves NURBSCurve, NURBSUtils), paths as in the package | same tarball (`examples/jsm/`) | MIT (`licenses/three.js-MIT.txt`) |
| fflate (as shipped inside three.js) | 0.8.3 | `web/runtime/vendor/three/addons/libs/fflate.module.js` | same tarball (`examples/jsm/libs/`) | MIT (header in the file; `licenses/fflate-MIT.txt`) |
| Inter (variable, latin and latin-ext) | @fontsource-variable/inter 5.3.2 | `web/runtime/fonts/inter-*.woff2`, `OFL-Inter.txt` | https://registry.npmjs.org/@fontsource-variable/inter/-/inter-5.3.2.tgz | SIL OFL 1.1 (`licenses/OFL-Inter.txt`) |
| Bebas Neue (latin and latin-ext) | @fontsource/bebas-neue 5.3.1 | `web/runtime/fonts/bebas-neue-*.woff2`, `OFL-BebasNeue.txt` | https://registry.npmjs.org/@fontsource/bebas-neue/-/bebas-neue-5.3.1.tgz | SIL OFL 1.1 (`licenses/OFL-BebasNeue.txt`) |
| JetBrains Mono (variable, latin and latin-ext) | @fontsource-variable/jetbrains-mono 5.3.1 | `web/runtime/fonts/jetbrains-mono-*.woff2`, `OFL-JetBrainsMono.txt` | https://registry.npmjs.org/@fontsource-variable/jetbrains-mono/-/jetbrains-mono-5.3.1.tgz | SIL OFL 1.1 (`licenses/OFL-JetBrainsMono.txt`) |
| EB Garamond (variable, latin and latin-ext) | @fontsource-variable/eb-garamond 5.3.1 | `web/runtime/fonts/eb-garamond-*.woff2`, `OFL-EBGaramond.txt` | https://registry.npmjs.org/@fontsource-variable/eb-garamond/-/eb-garamond-5.3.1.tgz | SIL OFL 1.1 (`licenses/OFL-EBGaramond.txt`) |
| Nunito (variable, latin and latin-ext) | @fontsource-variable/nunito 5.3.1 | `web/runtime/fonts/nunito-*.woff2`, `OFL-Nunito.txt` | https://registry.npmjs.org/@fontsource-variable/nunito/-/nunito-5.3.1.tgz | SIL OFL 1.1 (`licenses/OFL-Nunito.txt`) |
| Montserrat (variable, latin and latin-ext) | @fontsource-variable/montserrat 5.3.1 | `web/runtime/fonts/montserrat-*.woff2`, `OFL-Montserrat.txt` | https://registry.npmjs.org/@fontsource-variable/montserrat/-/montserrat-5.3.1.tgz | SIL OFL 1.1 (`licenses/OFL-Montserrat.txt`) |
| Kaushan Script (latin and latin-ext) | @fontsource/kaushan-script 5.3.1 | `web/runtime/fonts/kaushan-script-*.woff2`, `OFL-KaushanScript.txt` | https://registry.npmjs.org/@fontsource/kaushan-script/-/kaushan-script-5.3.1.tgz | SIL OFL 1.1 (`licenses/OFL-KaushanScript.txt`) |
| Noto Sans SC (variable, subset) | google/fonts main, 2026-12-18 | `web/runtime/fonts/NotoSansSC-GB2312.woff2` (saved as WOFF2 with the glyph tables untransformed, which unpacks in 0.1 s), `OFL-NotoSansSC.txt` | https://github.com/google/fonts/raw/main/ofl/notosanssc/NotoSansSC%5Bwght%5D.ttf | SIL OFL 1.1 (`licenses/OFL-NotoSansSC.txt`) |
| Noto Serif SC (variable, subset) | google/fonts main, 2026-12-20 (from notofonts/noto-cjk commit 985fa52); git blob eab063f, sha256 050080d9255a86808f2945bffac582b31ef32bc36411ce29563b4961670c66f9 | `web/runtime/fonts/NotoSerifSC-GB2312-8105.woff2` (saved as WOFF2 with the glyph tables untransformed, which unpacks in 0.1 s), `OFL-NotoSerifSC.txt` | https://github.com/google/fonts/raw/main/ofl/notoserifsc/NotoSerifSC%5Bwght%5D.ttf | SIL OFL 1.1 (`licenses/OFL-NotoSerifSC.txt`) |
| Long Cang | 2.001, google/fonts main, 2026-12-25; sha256 e5bf2c3f24ef2327c6f136d8f73e2f9dfdf44896fdbeb35a9515f44777bb91bc | `web/runtime/fonts/LongCang-Regular.woff2` (saved as WOFF2 with the glyph tables untransformed, which unpacks in 0.1 s; every character kept), `OFL-LongCang.txt` | https://github.com/google/fonts/raw/main/ofl/longcang/LongCang-Regular.ttf | SIL OFL 1.1 (`licenses/OFL-LongCang.txt`) |
| Sculta (WebAssembly engine, run by 3D Script Model through wasmtime) | 0.4.7 | `code2video/vendor/sculta/sculta.wasm`; its source: `code2video/vendor/sculta/sculta-0.4.7-src.tar.gz` (the Rust workspace: `Cargo.toml`, `Cargo.lock`, `LICENSE`, `package.json`, `crates/`; build: `npm run build:wasm` in package.json, Rust crates from crates.io at the `Cargo.lock` versions) | https://registry.npmjs.org/sculta-3d/-/sculta-3d-0.4.7.tgz (`wasm/sculta.wasm`); source https://github.com/wrong-nebula/sculta/tree/v0.4.7 (commit 72f85d5). Versions and sha256: `code2video/vendor/sculta/manifest.json` | GPL-3.0-or-later (`LICENSE`); Rust crates inside it: MIT (`licenses/sculta-crates-MIT.txt`) |
| QuickJS (quickjs-ng, the JavaScript engine of the Code Layer on the native backend), compiled here to WebAssembly and run through wasmtime | 0.18.0 | `code2video/vendor/quickjs/quickjs.wasm`; its source: `code2video/vendor/quickjs/quickjs-ng-0.18.0-src.tar.gz` (`quickjs-amalgam.c`, `quickjs.h`, `LICENSE`, and `glue.c`, written for this pack, also beside it) | https://github.com/quickjs-ng/quickjs/releases/tag/v0.18.0 (`quickjs-amalgam.zip`). Compiler, build command (run on the files of the source archive) and sha256: `code2video/vendor/quickjs/manifest.json` | MIT (`licenses/quickjs-ng-MIT.txt`); the parts of wasi-libc and musl the compiler links in: MIT, Apache-2.0 with LLVM exceptions, BSD-2-Clause (`licenses/wasi-libc.txt`) |
| Natural Earth Admin 0 countries (modified: see below) | 5.1.2 | `code2video/data/ne_admin_0_countries.geojson.gz` (421 KB; sha256 660252a7ef32f9e9db0add460fe6a0c2c015f3b0a4cf2e32fcd8c454153174c3) | https://github.com/nvkelso/natural-earth-vector/tree/v5.1.2/geojson (1:10m Admin 0 countries, 13.2 MB; git blob 464406c, sha256 a13bf5f310fde87bc0a5f994f8ce9bd706cc198d8ee37d221e61c2546b945372) | Public domain (`licenses/NaturalEarth-public-domain.md`, the repository's `LICENSE.md` at v5.1.2) |
| Poly Haven HDRIs: the surroundings of `env_preset` | 1k Radiance HDR, 2026-12-28 | `code2video/data/env/*.hdr` (six files, unchanged) | https://polyhaven.com; page, download address and sha256 of each: `code2video/data/env/SOURCES.md` | CC0 1.0 (https://polyhaven.com/license) |
| jieba dictionary (modified: every single Chinese character, and the words of 2 to 4 characters with counts of 20 and more, with their counts) | 0.42.1 | `code2video/data/zh_words.txt.gz` (639 KB; sha256 3c41bd19f06b3f757e3bee08f0497c7a47291cb9538d492c32128481d08cd86b) | https://github.com/fxsjy/jieba/blob/master/extra_dict/dict.txt.big (8.6 MB, sha256 b16011275c42955ccd81fc1adecc93a59dbb7926af69d93fc95d4943d40f6aad) | MIT (`licenses/jieba-MIT.txt`) |
| jieba new-word model (modified: how often each of 14631 characters begins, continues, ends or is a word, rounded to 2 decimals) | 0.42.1 | `code2video/data/zh_places.txt.gz` (98 KB; sha256 fb0fa1a61e56c3d97b9cc498598b11ae8df4636caadd48e4c01a98a49e72897a) | https://github.com/fxsjy/jieba/blob/v0.42.1/jieba/finalseg/prob_emit.py (1.3 MB, sha256 27d46b1c9efe4dd148fde8be042a21be40e3562d0c7f1273f9de7abae12ebb8d); start and step values from `prob_start.py` and `prob_trans.py` beside it, in `code2video/zh_words.py` | MIT (`licenses/jieba-MIT.txt`) |
| Libraries bundled in the editors' script: @floating-ui/core 1.8.1, @floating-ui/dom 1.8.1, @floating-ui/utils 0.2.13, @floating-ui/vue 2.0.2, @intlify/core-base 9.14.5, @intlify/message-compiler 9.14.5, @intlify/shared 9.14.5, vue-i18n 9.14.5, @vue/reactivity 3.5.48, @vue/runtime-core 3.5.48, @vue/runtime-dom 3.5.48, @vue/shared 3.5.48, @vueuse/core 14.4.0, @vueuse/shared 14.4.0, aria-hidden 1.2.6, clsx 2.1.1, defu 6.1.7, ohash 2.0.12, reka-ui 2.12.0, tailwind-merge 3.7.3, tailwindcss 4.3.2 | in the names | `web/js/main.js` (built with `npm run build` from `src/`; versions in `package-lock.json`) | https://registry.npmjs.org | MIT (`licenses/web-js-MIT.txt`) |
| gl-transitions: 60 transitions, copied with their author and licence headers; `ClockWipe.glsl` has the soft edge of `RadialWipe.glsl` (by Xaychru, MIT) added | commit fb93ad3 (2026-12-12) | `web/runtime/fx/transitions/<Name>.glsl` (capitalised) | https://github.com/gl-transitions/gl-transitions, `transitions/*.glsl` | MIT per file (each header says `License: MIT`; `licenses/gl-transitions-MIT.txt`) |

`web/runtime/fonts/typeface/*.json` are glyph outlines of the bundled Inter, Bebas Neue, JetBrains Mono and Noto Sans SC
(three.js typeface format, made by `python -m code2video.typeface` with fontTools), covered by the same OFL licence
files.

Noto Sans SC is a modified version (subset) as the OFL allows: the 17.8 MB variable TTF cut with fontTools to ASCII,
the 6763 GB2312 hanzi with the GB2312 symbols, CJK punctuation (U+3000-303F) and full-width forms (U+FF00-FFEF), all
weights kept, saved as WOFF2 (2.0 MB). Characters outside the subset fall back to a system font.

Noto Serif SC is a modified version (subset) the same way: the 25.1 MB variable TTF cut with fontTools to ASCII, GB2312
(hanzi and symbols), the 8105 hanzi of the Table of General Standard Chinese Characters (Unihan `kTGH`, Unicode 18.0
`Unihan_OtherMappings.txt`), U+3000-303F and U+FF00-FFEF: 9177 characters, weights 200-900 kept, the OpenType
features of the Noto Sans SC subset plus `halt kern mark palt vhal vkrn vpal`, saved as WOFF2 (3.3 MB).

The Natural Earth countries are simplified together with shapely `coverage_simplify` (tolerance 0.045, so neighbouring
countries keep one shared border), rounded to 0.01 degrees (repeated points dropped; a country that would vanish keeps
0.001 degrees) and keep four properties: `iso_a3` (ISO_A3, or ADM0_A3 where ISO_A3 is -99), `iso_a2` (ISO_A2, or
ISO_A2_EH), `name` (NAME_EN) and `name_local` (NAME); saved as gzip-compressed JSON (1.41 MB unpacked).

## Ported

| What | From | Version | Licence | Where here |
|---|---|---|---|---|
| WebGL effect shaders (42) and the multi-pass compositor approach (ping-pong framebuffers, `u_originalTexture`, uniform naming, shader helper functions) | VideoFlow, https://github.com/ybouane/VideoFlow, `src/renderer-browser/effects/presets.ts`, `WebGLEffectCompositor.ts` | commit d6d01b8 (2026-09-16) | Apache-2.0 (`licenses/Apache-2.0.txt`) | `web/runtime/fx/effects/*.glsl` (headers name the effect), `web/runtime/kinds/effects/compositor.js`, `code2video/render/native/gl/fx.py` (Python port of the same wrapper) |
| Transition presets `noiseDissolve`, `burnDissolve`, `wipeReveal`, `scanReveal`, `lightSweepReveal`, `glitchResolve`, `blurResolve`, `rgbSplitSnap`, rebuilt as two-scene shaders from VideoFlow's effect masks | VideoFlow, `src/renderer-browser/transitions/presets.ts` | commit d6d01b8 | Apache-2.0 | `web/runtime/fx/transitions/<name>.glsl` (lower-case first letter) |
| Ray caster, lighting and glTF posing of the raycast engine | ComfyUI, https://github.com/comfyanonymous/ComfyUI, `comfy_extras/mesh3d/`, `nodes_mesh_postprocess.py`, `nodes_images.py` | commit cc014b5 (pull requests 18468 and 18534) | GPL-3.0 (`LICENSE`) | `code2video/render/native/raycast/` (file list and changes: `VENDORED.md`) |
| Clearcoat under rect area lamps and the sheen terms of the pygfx engine (WGSL) | three.js, https://github.com/mrdoob/three.js, `src/renderers/shaders/ShaderChunk/lights_physical_pars_fragment.glsl.js` | 0.187.0 | MIT (`licenses/three.js-MIT.txt`) | `code2video/render/native/three_d/coat_wgsl.py`, which reads the lookup tables from the vendored `RectAreaLightTexturesLib.js` |
| Effect names, fields, ranges and choices of the seven effect packs (shaders written here) | OpenKatana, https://github.com/rk0neki/OpenKatana, `openkatana/fx_*.py`, `openkatana/web/fx_*.js`. Copyright 2026 OpenKatana contributors (`licenses/OpenKatana-NOTICE.txt`) | commit 3f82379 (2026-12-17) | Apache-2.0 | `web/runtime/effects.json` (entries whose origin names OpenKatana), `web/runtime/fx/effects/*.glsl` (headers say so) |

## Programs of your own that the pack starts

Blender (https://www.blender.org/, GPL-3.0-or-later) draws 3D scenes with `engine: blender` and opens `.blend` models. It is the Blender you installed on your computer; the pack starts it as a
separate program and distributes no part of it. The scripts it runs there, in `code2video/render/blender/`, belong to this pack and have its licence.

## Test data

| What | From | Licence |
|---|---|---|
| Lottie files of the repository, `tests/native/data/lottie/*.json` (unchanged copies) | airbnb/lottie-web (`demo/`, `test/animations/`), airbnb/lottie-android (`snapshot-tests/.../Tests/`), google/skia (`resources/skottie/`) | MIT, Apache-2.0, BSD-3-Clause (`tests/native/data/lottie/SOURCES.txt`) |

Not taken from other projects: the shader presets in `web/runtime/shaders/`, the chart, captions and counter code are
written for this pack. The uniform names of the shader layer follow ComfyUI's core GLSL Shader node
(`comfy_extras/nodes_glsl.py`, GPL-3.0) by name only, so shaders move between the two.

The sample media in `examples/media/` is made for this pack; `licenses/sample-media.md` lists how each file was made and
names the machine-generated ones.
