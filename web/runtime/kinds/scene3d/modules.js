(() => {
  'use strict';
  c2v.scene3d = {};

  const RUNTIME = new URL('../..', document.currentScript.src).href;
  const ADDONS = {
    gltf: 'loaders/GLTFLoader.js', fbx: 'loaders/FBXLoader.js', obj: 'loaders/OBJLoader.js', stl: 'loaders/STLLoader.js',
    ply: 'loaders/PLYLoader.js', font: 'loaders/FontLoader.js', text: 'geometries/TextGeometry.js', svg: 'loaders/SVGLoader.js', hdr: 'loaders/HDRLoader.js',
    composer: 'postprocessing/EffectComposer.js', renderPass: 'postprocessing/RenderPass.js', bokeh: 'postprocessing/BokehPass.js',
    output: 'postprocessing/OutputPass.js', rect: 'lights/RectAreaLightUniformsLib.js', room: 'environments/RoomEnvironment.js', pass: 'postprocessing/Pass.js',
  };
  const mods = {};
  const addon = n => mods[n] || (mods[n] = import('three/addons/' + ADDONS[n]));
  let threeP = null;
  const three = () => threeP || (threeP = import('three'));
  const lensModule = () => mods.lens || (mods.lens = import(RUNTIME + 'kinds/scene3dLens.js'));
  let lensUniforms = null;
  const lensU = T => lensUniforms || (lensUniforms = { c2vLens: { value: new T.Vector2() }, c2vTurn: { value: new T.Matrix3() } });
  const jsonCache = new Map();
  const fetchJson = url => {
    if (!jsonCache.has(url)) jsonCache.set(url, fetch(url).then(r => { if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`); return r.json(); }));
    return jsonCache.get(url);
  };

  Object.assign(c2v.scene3d, { RUNTIME, addon, three, lensModule, lensU, fetchJson });
})();
