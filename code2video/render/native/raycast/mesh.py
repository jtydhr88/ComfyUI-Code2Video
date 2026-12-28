# Vendored from ComfyUI core (github.com/comfyanonymous/ComfyUI) at commit cc014b538a12637ed663c49939536cce9ffeb5be
# (branch feat/render-mesh-specular, PRs #18468 / #18534): functions of comfy_extras/nodes_mesh_postprocess.py,
# _compute_vertex_normals and _kitchen_op of comfy_extras/mesh3d/postprocess/qem_decimate.py, srgb_to_linear and
# linear_to_srgb of comfy_extras/nodes_images.py. GPL-3.0, as ComfyUI and this pack. Local changes and the source of
# every function: VENDORED.md.
import math

import torch

def srgb_to_linear(t: torch.Tensor) -> torch.Tensor:
    """Inverse sRGB EOTF (IEC 61966-2-1). Operates on RGB channels only;
    alpha (if present as the 4th channel) is passed through unchanged."""
    if t.shape[-1] == 4:
        rgb, alpha = t[..., :3], t[..., 3:]
        return torch.cat([srgb_to_linear(rgb), alpha], dim=-1)

    # Piecewise: linear toe below 0.04045, gamma curve above.
    low = t / 12.92
    high = ((t.clamp(min=0.0) + 0.055) / 1.055) ** 2.4
    return torch.where(t <= 0.04045, low, high)

def linear_to_srgb(t: torch.Tensor) -> torch.Tensor:
    """sRGB OETF (IEC 61966-2-1) of linear values clamped to [0, 1]."""
    t = t.clamp(0.0, 1.0)
    return torch.where(t <= 0.0031308, t * 12.92, 1.055 * t.clamp_min(1e-8) ** (1.0 / 2.4) - 0.055)

def _ck():
    try:
        import comfy_kitchen as ck
    except ImportError:
        return None
    if torch.version.cuda is None or tuple(map(int, str(torch.version.cuda).split(".")[:1])) < (13,):
        ck.registry.disable("cuda")
    return ck


def _kitchen_op(name: str, tensor: torch.Tensor):
    """comfy-kitchen's op `name` when its CUDA backend can run it on `tensor`, else None."""
    ck = _ck()
    if ck is None or not hasattr(ck, name) or not tensor.is_cuda:
        return None
    cuda = ck.list_backends().get("cuda", {})
    if not (cuda.get("available", False) and not cuda.get("disabled", True) and name in cuda.get("capabilities", ())):
        return None
    floor = ck.registry.get_constraints("cuda", name).min_compute_capability
    if floor is not None and torch.cuda.get_device_capability(tensor.device) < floor:
        return None
    return getattr(ck, name)

def _compute_vertex_normals(verts: torch.Tensor, faces: torch.Tensor, weld: bool = True) -> torch.Tensor:
    """Area-weighted vertex normals; `weld` gives coincident vertices (UV-seam duplicates) one shared normal."""
    if faces.numel() == 0:
        return torch.zeros_like(verts)
    faces_long = faces.to(torch.int64)
    i0, i1, i2 = faces_long[:, 0], faces_long[:, 1], faces_long[:, 2]
    v0, v1, v2 = verts[i0], verts[i1], verts[i2]
    fn = torch.cross(v1 - v0, v2 - v0, dim=-1)
    if weld and verts.shape[0]:
        # coincident = same position quantized to 1e-5 of the largest bbox extent
        lo = verts.min(0).values
        inv_tol = 1.0 / (float((verts.max(0).values - lo).max().clamp_min(1e-9)) * 1e-5)
        q = ((verts - lo) * inv_tol).round().to(torch.int64)
        _, group = torch.unique(q, dim=0, return_inverse=True)
        acc = torch.zeros((int(group.max()) + 1, 3), dtype=verts.dtype, device=verts.device)
        acc.scatter_add_(0, group[i0].unsqueeze(-1).expand_as(fn), fn)
        acc.scatter_add_(0, group[i1].unsqueeze(-1).expand_as(fn), fn)
        acc.scatter_add_(0, group[i2].unsqueeze(-1).expand_as(fn), fn)
        vn = acc[group]
    else:
        vn = torch.zeros_like(verts)
        vn.scatter_add_(0, i0.unsqueeze(-1).expand_as(fn), fn)
        vn.scatter_add_(0, i1.unsqueeze(-1).expand_as(fn), fn)
        vn.scatter_add_(0, i2.unsqueeze(-1).expand_as(fn), fn)
    return torch.nn.functional.normalize(vn, p=2, dim=-1, eps=1e-6)

def _msb_int64(x):
    """floor(log2(x)) elementwise for int64 x >= 1 (bit-search, no float)."""
    r = torch.zeros_like(x)
    xx = x.clone()
    for s in (32, 16, 8, 4, 2, 1):
        sh = xx >> s
        m = sh > 0
        r = torch.where(m, r + s, r)
        xx = torch.where(m, sh, xx)
    return r

def _morton_expand21(v):
    """Spread the low 21 bits of v across every 3rd bit (for a 63-bit Morton code)."""
    v = v & 0x1fffff
    v = (v | (v << 32)) & 0x1f00000000ffff
    v = (v | (v << 16)) & 0x1f0000ff0000ff
    v = (v | (v << 8))  & 0x100f00f00f00f00f
    v = (v | (v << 4))  & 0x10c30c30c30c30c3
    v = (v | (v << 2))  & 0x1249249249249249
    return v

def _build_triangle_bvh(tri):
    """BVH over `tri` [F,3,3] for the *_bvh queries: comfy-kitchen's ("ck", with its query ops) when its CUDA
    backend runs on `tri`, else pure torch."""
    ops = [_kitchen_op(name, tri) for name in ("mesh_bvh", "closest_point_on_mesh", "closest_hit_on_mesh")]
    if None not in ops:
        return {"ck": ops[0](tri.contiguous()), "closest_point": ops[1], "closest_hit": ops[2]}
    return _torch_triangle_bvh(tri)

def _torch_triangle_bvh(tri):
    """Linear BVH (Karras 2012) over triangle AABBs, pure torch, no external deps
    (the cuMesh approach, in torch). Internal nodes 0..T-2; leaves encoded LEAF+i,
    leaf i holds triangle order[i]. Returns dict(LEAF, left, right, nmin, nmax over
    2T entries, order, T)."""
    dev = tri.device
    T = tri.shape[0]
    amin = tri.amin(1)
    amax = tri.amax(1)
    cent = (amin + amax) * 0.5
    lo = cent.amin(0)
    hi = cent.amax(0)
    span = (hi - lo).clamp_min(1e-12)
    q = (((cent - lo) / span).clamp(0, 1) * float((1 << 21) - 1)).long()
    morton = (_morton_expand21(q[:, 0]) << 2 | _morton_expand21(q[:, 1]) << 1 | _morton_expand21(q[:, 2])).long()
    order_long = torch.argsort(morton)
    msort = morton[order_long]
    order = order_long.to(torch.int32)

    # delta(i,j): common-prefix length of (morton, index) keys of leaves i,j (index
    # breaks ties so duplicate codes still split); -1 if OOB.
    def delta(i, j):
        ok = (j >= 0) & (j < T)
        jj = j.clamp(0, T - 1)
        x = msort[i] ^ msort[jj]
        same = x == 0
        cp = torch.where(same, torch.full_like(x, 63), 62 - _msb_int64(x.clamp_min(1)))
        xi = i ^ jj
        cpi = torch.where(xi == 0, torch.full_like(x, 32), 31 - _msb_int64(xi.clamp_min(1)))
        return torch.where(ok, cp + torch.where(same, cpi, torch.zeros_like(cp)), torch.full_like(x, -1))

    I = torch.arange(T - 1, dtype=torch.int32, device=dev)
    dplus = delta(I, I + 1)
    dminus = delta(I, I - 1)
    direction = torch.where(dplus >= dminus, torch.ones_like(I), -torch.ones_like(I))
    dmin = torch.minimum(dplus, dminus)
    # range length: exponential probe then binary search
    lmax = torch.full_like(I, 2)
    while True:
        cond = delta(I, I + lmax * direction) > dmin
        if not bool(cond.any()):
            break
        lmax = torch.where(cond, lmax * 2, lmax)
        if int(lmax.max()) > 2 * T:
            break
    l = torch.zeros_like(I)
    t = lmax.clone()
    while True:
        t = t // 2
        if int(t.max()) == 0:
            break
        cond = delta(I, I + (l + t) * direction) > dmin
        l = torch.where(cond, l + t, l)
    j = I + l * direction
    first = torch.minimum(I, j)
    last = torch.maximum(I, j)
    # split position: binary search on delta within [first, last]
    dnode = delta(first, last)
    s = torch.zeros_like(I)
    div = torch.full_like(I, 2)
    rng = last - first
    while True:
        step = (rng + div - 1) // div
        cond = delta(first, (first + s + step).clamp(max=T - 1)) > dnode
        s = torch.where(cond, s + step, s)
        if int(step.max()) <= 1:
            cond1 = delta(first, (first + s + 1).clamp(max=T - 1)) > dnode
            s = torch.where(cond1, s + 1, s)
            break
        div = div * 2
    gamma = first + s
    LEAF = T
    left = torch.where(gamma == first, LEAF + gamma, gamma)
    right = torch.where(gamma + 1 == last, LEAF + gamma + 1, gamma + 1)

    del cent, lo, hi, span, q, morton, order_long
    del I, dplus, dminus, direction, dmin, lmax, cond, l, t, j
    del first, last, dnode, s, div, rng, step, cond1, gamma
    delta = None
    msort = None

    # node AABBs: leaves seeded, internal unioned bottom-up (~log2(T) passes; cap is a backstop).
    nmin = torch.empty((2 * T, 3), device=dev)
    nmax = torch.empty((2 * T, 3), device=dev)
    nmin[LEAF:] = amin[order]
    nmax[LEAF:] = amax[order]
    del amin, amax
    setm = torch.zeros(2 * T, dtype=torch.bool, device=dev)
    setm[LEAF:] = True
    for _ in range(128):
        need = ~setm[:T - 1]
        if not bool(need.any()):
            break
        idx = torch.nonzero(need, as_tuple=True)[0]
        ii = idx[setm[left[idx]] & setm[right[idx]]]
        if ii.numel() == 0:
            break
        nmin[ii] = torch.minimum(nmin[left[ii]], nmin[right[ii]])
        nmax[ii] = torch.maximum(nmax[left[ii]], nmax[right[ii]])
        setm[ii] = True
    return dict(LEAF=LEAF, left=left, right=right, nmin=nmin, nmax=nmax, order=order, T=T)

def _ray_tri_intersect(o, d, tri, tmin, tmax, cull_backface=False):
    """Möller-Trumbore per (ray, triangle) pair. Returns (hit [N], t [N]) where t is the ray
    parameter and hit means the meeting is in (tmin, tmax). With cull_backface, drops faces whose
    outward (winding) normal points along the ray — i.e. only keep surfaces facing the origin."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    e1, e2 = b - a, c - a
    p = torch.cross(d, e2, dim=-1)
    det = (e1 * p).sum(-1)
    inv = 1.0 / torch.where(det.abs() < 1e-20, torch.full_like(det, 1e-20), det)
    tvec = o - a
    u = (tvec * p).sum(-1) * inv
    q = torch.cross(tvec, e1, dim=-1)
    v = (d * q).sum(-1) * inv
    t = (e2 * q).sum(-1) * inv
    hit = (det.abs() > 1e-20) & (u >= 0) & (v >= 0) & (u + v <= 1) & (t > tmin) & (t < tmax)
    if cull_backface:
        hit = hit & ((torch.cross(e1, e2, dim=-1) * d).sum(-1) < 0)   # keep only front-facing
    return hit, t

def _closest_hit_rays_bvh(orig, dirs, tri, bvh, tmin=0.0, tmax=1e30, max_stack=64, cull_backface=False):
    """Nearest-hit ray cast over the BVH: comfy-kitchen's, else pure torch. Returns (t [N], face [N]
    long, -1 on miss; hit [N] bool) — the closest intersection in (tmin, tmax), pruning nodes past best_t."""
    if "ck" in bvh:
        t, face = bvh["closest_hit"](bvh["ck"], orig.contiguous(), dirs.contiguous(), tmin=float(tmin), tmax=float(tmax),
                                     cull_backface=cull_backface)
        return t, face, face >= 0
    dev = orig.device
    N = orig.shape[0]
    LEAF = bvh['LEAF']
    nmin, nmax = bvh['nmin'], bvh['nmax']
    left, right, order = bvh['left'], bvh['right'], bvh['order']
    inv = 1.0 / torch.where(dirs.abs() < 1e-20, torch.full_like(dirs, 1e-20), dirs)
    best_t = torch.full((N,), float(tmax), device=dev)
    best_f = torch.full((N,), -1, dtype=torch.long, device=dev)
    stack = torch.full((N, max_stack), -1, dtype=torch.int32, device=dev)
    sp = torch.ones(N, dtype=torch.long, device=dev)
    stack[:, 0] = 0
    active = torch.arange(N, device=dev)

    while active.numel() > 0:
        a = active
        node = stack[a, sp[a] - 1]
        sp[a] = sp[a] - 1
        t1 = (nmin[node] - orig[a]) * inv[a]
        t2 = (nmax[node] - orig[a]) * inv[a]
        tnear = torch.minimum(t1, t2).amax(-1)
        tfar = torch.maximum(t1, t2).amin(-1)
        within = (tfar >= tnear.clamp_min(tmin)) & (tfar >= tmin) & (tnear < best_t[a])   # prune past best
        isleaf = node >= LEAF
        lv = within & isleaf
        if bool(lv.any()):
            ga = a[lv]
            fidx = order[node[lv] - LEAF]
            h, t = _ray_tri_intersect(orig[ga], dirs[ga], tri[fidx], tmin, tmax, cull_backface)
            upd = h & (t < best_t[ga])
            gu = ga[upd]
            best_t[gu] = t[upd]
            best_f[gu] = fidx[upd].long()
        iv = within & ~isleaf
        if bool(iv.any()):
            gi = a[iv]
            s0 = sp[gi]
            stack[gi, s0.clamp(max=max_stack - 1)] = left[node[iv]].to(torch.int32)
            sp[gi] = (s0 + 1).clamp(max=max_stack)
            s1 = sp[gi]
            stack[gi, s1.clamp(max=max_stack - 1)] = right[node[iv]].to(torch.int32)
            sp[gi] = (s1 + 1).clamp(max=max_stack)
        active = a[sp[a] > 0]
    return best_t, best_f, best_f >= 0

def _onb(n):
    """Branchless orthonormal basis (t, b) around unit normals n [N,3]."""
    up = torch.where(n[..., 2:3].abs() < 0.999,
                     torch.tensor([0.0, 0.0, 1.0], device=n.device).expand_as(n),
                     torch.tensor([1.0, 0.0, 0.0], device=n.device).expand_as(n))
    t = torch.nn.functional.normalize(torch.cross(up, n, dim=-1), dim=-1, eps=1e-6)
    return t, torch.cross(n, t, dim=-1)

def _barycentric(p, tri):
    """Barycentric coords [N,3] of points p [N,3] wrt triangles tri [N,3,3] (per-pair)."""
    a, b, c = tri[:, 0], tri[:, 1], tri[:, 2]
    v0, v1, v2 = b - a, c - a, p - a
    d00 = (v0 * v0).sum(-1)
    d01 = (v0 * v1).sum(-1)
    d11 = (v1 * v1).sum(-1)
    d20 = (v2 * v0).sum(-1)
    d21 = (v2 * v1).sum(-1)
    denom = d00 * d11 - d01 * d01
    denom = torch.where(denom.abs() < 1e-20, torch.full_like(denom, 1e-20), denom)
    v = (d11 * d20 - d01 * d21) / denom
    w = (d00 * d21 - d01 * d20) / denom
    return torch.stack([1.0 - v - w, v, w], dim=-1)

def _pixel_rays(eye, f, r, u, fov, H, W, ortho_half, pixel):
    """(origins, unit dirs) [N,3] through the centres of the row-major pixel indices `pixel`, row 0 = +up.
    Perspective from `eye` with vertical `fov`, or with `ortho_half` parallel along `f` from the image plane
    at `eye`."""
    gy = (1.0 - ((pixel // W).float() + 0.5) / H * 2.0)[:, None]
    gx = (((pixel % W).float() + 0.5) / W * 2.0 - 1.0)[:, None]
    aspect = W / H
    if ortho_half is not None:
        o = eye + r * (gx * ortho_half * aspect) + u * (gy * ortho_half)
        return o, f[None, :].expand(pixel.shape[0], 3)
    tn = math.tan(0.5 * fov)
    d = torch.nn.functional.normalize(r * (gx * tn * aspect) + u * (gy * tn) + f, dim=-1, eps=1e-6)
    return eye[None, :].expand(pixel.shape[0], 3), d

def _view_rays(eye, f, r, u, fov, H, W, ortho_half=None, start=0, end=None):
    """_pixel_rays of the row-major pixels start..end (all H*W by default)."""
    pixel = torch.arange(start, H * W if end is None else end, device=eye.device)
    return _pixel_rays(eye, f, r, u, fov, H, W, ortho_half, pixel)

def _quad_neighbour_pixels(pixel, H, W):
    """The horizontal and vertical neighbours of each pixel in its 2x2 GPU quad (the previous pixel on an odd
    last row or column), the pixels dFdx and dFdy difference against."""
    row, col = pixel // W, pixel % W
    pair_col, pair_row = col ^ 1, row ^ 1
    pair_col = torch.where(pair_col < W, pair_col, (col - 1).clamp_min(0))
    pair_row = torch.where(pair_row < H, pair_row, (row - 1).clamp_min(0))
    return row * W + pair_col, pair_row * W + col

def _neighbour_barycentrics(corners, neighbour_rays):
    """Barycentrics, on each hit triangle's plane and extrapolated past its edges, of where each quad neighbour's
    ray meets that plane: the values a GPU evaluates the same triangle at for dFdx / dFdy."""
    face_normal = torch.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0], dim=-1)
    barycentrics = []
    for origin, direction in neighbour_rays:
        denom = (direction * face_normal).sum(-1)
        denom = torch.where(denom.abs() < 1e-12, torch.full_like(denom, 1e-12), denom)
        t = ((corners[:, 0] - origin) * face_normal).sum(-1) / denom
        barycentrics.append(_barycentric(origin + t[:, None] * direction, corners))
    return barycentrics

def _geometry_roughness(normal_at, normal, neighbour_barycentrics, view_basis):
    """three.js r186 geometryRoughness (lights_physical_fragment): the largest view-space component of
    max(abs(dFdx(n)), abs(dFdy(n))) of the non-perturbed normal, with the neighbours on the hit triangle
    (_neighbour_barycentrics)."""
    variation = torch.zeros_like(normal)
    for bary in neighbour_barycentrics:
        variation = torch.maximum(variation, ((normal_at(bary) - normal) @ view_basis.T).abs())
    return variation.amax(-1)

GLTF_CLAMP_TO_EDGE = 33071

GLTF_MIRRORED_REPEAT = 33648

def _wrap_texel(index, size, mode):
    """Texel indices addressed as GL does for a glTF wrap mode: REPEAT, CLAMP_TO_EDGE or MIRRORED_REPEAT; `size`
    is an int or a per-index tensor."""
    if mode == GLTF_CLAMP_TO_EDGE:
        return index.clamp_min(0).minimum(torch.as_tensor(size - 1, device=index.device))
    if mode == GLTF_MIRRORED_REPEAT:
        period = torch.remainder(index, 2 * size)
        return torch.where(period < size, period, 2 * size - 1 - period)
    return torch.remainder(index, size)

def _sample_texels(texels, offset, height, width, uv, mode="bilinear", wrap=None):
    """Bilinear or nearest sample at uv [K,2] of row-major images stored in `texels` [N, C] from `offset`, sized
    height x width (ints, or per-sample tensors to read each sample from its own mip level), [K,C]: every tap's
    texel index wrapped by the sampler's (wrapS, wrapT), so taps across an edge come from the opposite edge under
    REPEAT; clamped without a wrap."""
    wrap_s, wrap_t = wrap or (GLTF_CLAMP_TO_EDGE, GLTF_CLAMP_TO_EDGE)
    x, y = uv[:, 0] * width, uv[:, 1] * height
    if mode == "nearest":
        return texels[offset + _wrap_texel(y.floor().long(), height, wrap_t) * width
                      + _wrap_texel(x.floor().long(), width, wrap_s)]
    x, y = x - 0.5, y - 0.5
    x0, y0 = x.floor(), y.floor()
    fx, fy = (x - x0)[:, None], (y - y0)[:, None]
    x0, y0 = x0.long(), y0.long()
    left, right = _wrap_texel(x0, width, wrap_s), _wrap_texel(x0 + 1, width, wrap_s)
    top = offset + _wrap_texel(y0, height, wrap_t) * width
    bottom = offset + _wrap_texel(y0 + 1, height, wrap_t) * width
    upper = texels[top + left] * (1.0 - fx) + texels[top + right] * fx
    lower = texels[bottom + left] * (1.0 - fx) + texels[bottom + right] * fx
    return upper * (1.0 - fy) + lower * fy

def _sample_level(level, uv, mode="bilinear", wrap=None):
    """_sample_texels of one mip level (texels [H*W, C], H, W)."""
    texels, height, width = level
    return _sample_texels(texels, 0, height, width, uv, mode, wrap)

GLTF_NEAREST, GLTF_LINEAR = 9728, 9729
GLTF_NEAREST_MIPMAP_NEAREST, GLTF_LINEAR_MIPMAP_NEAREST = 9984, 9985
GLTF_NEAREST_MIPMAP_LINEAR, GLTF_LINEAR_MIPMAP_LINEAR = 9986, 9987
SAVE_GLB_FILTER = (GLTF_LINEAR, GLTF_LINEAR)

class _MipChain:
    """One texture's mip levels on `dev` (decoded to linear when `srgb`) as (texels [H*W, C], H, W), each built
    from the one above only when a sample first needs it."""

    DECODE_ROWS = 256

    def __init__(self, texture, dev, srgb):
        base = texture.to(dev)[..., :3]
        if srgb:
            decoded = torch.empty(base.shape, dtype=torch.float32, device=dev)
            for row in range(0, base.shape[0], self.DECODE_ROWS):
                rows = base[row:row + self.DECODE_ROWS].float().clamp(0.0, 1.0)
                decoded[row:row + self.DECODE_ROWS] = srgb_to_linear(rows)
            base = decoded
        else:
            base = base.float()
        height, width, channels = base.shape
        self.built = [(base.reshape(-1, channels).contiguous(), height, width)]
        self.count = int(math.floor(math.log2(max(height, width)))) + 1

    def __getitem__(self, index):
        while len(self.built) <= index:
            texels, height, width = self.built[-1]
            above = texels.reshape(height, width, -1).permute(2, 0, 1)[None]
            size = (max(height // 2, 1), max(width // 2, 1))
            level = torch.nn.functional.interpolate(above, size=size, mode="area")[0].permute(1, 2, 0)
            self.built.append((level.reshape(-1, level.shape[-1]).contiguous(), size[0], size[1]))
        return self.built[index]

    @property
    def channels(self):
        return self.built[0][0].shape[1]

    def packed(self):
        """Every level in one buffer: (texels [sum H*W, C], offsets [L], heights [L], widths [L]); the levels
        become views into it."""
        if getattr(self, "_packed", None) is None:
            levels = [self[index] for index in range(self.count)]
            texels = torch.cat([level[0] for level in levels])
            sizes = [level[0].shape[0] for level in levels]
            starts = [sum(sizes[:index]) for index in range(len(sizes))]
            self.built = [(texels[start:start + size], height, width)
                          for start, size, (_, height, width) in zip(starts, sizes, levels)]
            dev = texels.device
            self._packed = (texels, torch.tensor(starts, device=dev),
                            torch.tensor([level[1] for level in levels], device=dev),
                            torch.tensor([level[2] for level in levels], device=dev))
        return self._packed

    def __len__(self):
        return self.count

class _MipTextures:
    """Textures sampled as WebGL samples them with a glTF sampler's (minFilter, magFilter): a generateMipmap
    chain (each level the 2x2 average of the one above, down to 1 x 1), a level of detail log2 of the larger UV
    footprint of a pixel step in texels (GL spec 3.8.11), the magnification filter at or below level 0, and for
    the mipmap minification filters the nearest level or a blend of the two nearest. Without a filter, Save GLB's
    LINEAR / LINEAR. sRGB colour textures are decoded before mipmapping and filtering and sampled as linear, as
    WebGL does for three.js's SRGB8_ALPHA8 uploads. One instance serves every view of a render."""

    def __init__(self, dev):
        self.dev = dev
        self.chains = {}

    def levels(self, texture, srgb=False):
        key = (id(texture), srgb)
        if key not in self.chains:
            self.chains[key] = (texture, _MipChain(texture, self.dev, srgb))
        return self.chains[key][1]

    def sample(self, texture, uv, wrap=None, uv_grad=None, texture_filter=None, srgb=False):
        min_filter, mag_filter = texture_filter or SAVE_GLB_FILTER
        levels = self.levels(texture, srgb)
        coords = torch.nan_to_num(uv, nan=0.0, posinf=0.0, neginf=0.0)
        mag_mode = "nearest" if mag_filter == GLTF_NEAREST else "bilinear"
        if uv_grad is None or not _filter_varies_with_lod(texture_filter):
            return _sample_level(levels[0], coords, mag_mode, wrap)
        _, height, width = levels[0]
        texels = uv.new_tensor([width, height])
        footprint = torch.maximum((uv_grad[0] * texels).norm(dim=-1), (uv_grad[1] * texels).norm(dim=-1))
        lod = torch.nan_to_num(torch.log2(footprint.clamp_min(1e-12)), nan=0.0, posinf=len(levels) - 1.0)
        nearest_mipmaps = (GLTF_NEAREST_MIPMAP_NEAREST, GLTF_NEAREST_MIPMAP_LINEAR)
        min_mode = "nearest" if min_filter in (GLTF_NEAREST, *nearest_mipmaps) else "bilinear"
        if min_filter in (GLTF_NEAREST, GLTF_LINEAR):
            return torch.where((lod <= 0.0)[:, None], _sample_level(levels[0], coords, mag_mode, wrap),
                               _sample_level(levels[0], coords, min_mode, wrap))
        threshold = 0.5 if mag_filter != GLTF_NEAREST and min_filter in nearest_mipmaps else 0.0
        last = len(levels) - 1
        level = lod.clamp(0.0, float(last))
        mipmap_nearest = min_filter in (GLTF_NEAREST_MIPMAP_NEAREST, GLTF_LINEAR_MIPMAP_NEAREST)
        if mipmap_nearest:
            level = (torch.ceil(level + 0.5) - 1.0).clamp(0.0, float(last))
        base = level.floor().long()
        stored, offsets, heights, widths = levels.packed()
        minified = _sample_texels(stored, offsets[base], heights[base], widths[base], coords, min_mode, wrap)
        if not mipmap_nearest:
            above = (base + 1).clamp(max=last)
            far = _sample_texels(stored, offsets[above], heights[above], widths[above], coords, min_mode, wrap)
            minified = minified + (far - minified) * (level - base)[:, None]
        if mag_mode == min_mode and threshold == 0.0:
            return minified
        return torch.where((lod <= threshold)[:, None], _sample_level(levels[0], coords, mag_mode, wrap), minified)

def _filter_varies_with_lod(texture_filter):
    """True when a glTF (minFilter, magFilter) samples differently once minified, so UV derivatives matter."""
    min_filter, mag_filter = texture_filter or SAVE_GLB_FILTER
    return min_filter not in (GLTF_NEAREST, GLTF_LINEAR) or (min_filter == GLTF_NEAREST) != (mag_filter == GLTF_NEAREST)

def _sample_image01(img_hwc, uv01):
    """Bilinear-sample img [H,W,C] at uv01 [K,2] in [0,1] (u=x/col, v=y/row). Returns [K,C]."""
    g = (uv01 * 2.0 - 1.0).view(1, 1, -1, 2)
    s = torch.nn.functional.grid_sample(img_hwc.permute(2, 0, 1)[None].float(), g, mode="bilinear", align_corners=False, padding_mode="border")
    return s[0, :, 0, :].t()

def _sample_texture(texture, uv, dev, wrap=None, sampler=None, uv_grad=None, texture_filter=None, srgb=False):
    """texture [H,W,C] at uv, decoded to linear first when `srgb`: through `sampler` (_MipTextures) with the UV
    derivatives and glTF filters when given, else bilinear from the full-size image."""
    if sampler is not None:
        return sampler.sample(texture, uv, wrap, uv_grad, texture_filter, srgb)
    texel = _sample_image01(texture.to(dev).float()[..., :3], _wrap_uv(uv, wrap) if wrap else uv)
    return srgb_to_linear(texel) if srgb else texel

def _wrap_uv(uv, wrap):
    """uv addressed per axis by glTF sampler wrap modes (wrapS, wrapT): REPEAT, CLAMP_TO_EDGE, MIRRORED_REPEAT."""
    axes = []
    for axis, mode in enumerate(wrap):
        c = uv[:, axis]
        if mode == GLTF_CLAMP_TO_EDGE:
            c = c.clamp(0.0, 1.0)
        elif mode == GLTF_MIRRORED_REPEAT:
            c = 1.0 - (torch.remainder(c, 2.0) - 1.0).abs()
        else:
            c = c - torch.floor(c)
        axes.append(c)
    return torch.stack(axes, dim=-1)

def _factor_times_texture(factor, texture, uv, count, dev, wrap=None, sampler=None, uv_grad=None,
                          texture_filter=None):
    """Linear factor times an sRGB texture sampled at uv, addressed by the sampler `wrap` modes when given,
    [count, 3]."""
    color = torch.as_tensor(factor, dtype=torch.float32, device=dev)[:3].expand(count, 3)
    if texture is not None and uv is not None:
        color = color * _sample_texture(texture, uv, dev, wrap, sampler, uv_grad, texture_filter, srgb=True)
    return color

GLTF_REPEAT = (10497, 10497)

GLTF_MIPMAPPED = (GLTF_LINEAR_MIPMAP_LINEAR, GLTF_LINEAR)

def _metalness_roughness(metallic_factor, roughness_factor, texture, uv, count, dev, wrap, sampler=None,
                         uv_grad=None, texture_filter=None):
    """Metalness and roughness per hit: the factors times the metallicRoughness texture's B and G channels, as
    three.js metalnessmap_fragment / roughnessmap_fragment."""
    metalness = torch.full((count,), float(metallic_factor), device=dev)
    roughness = torch.full((count,), float(roughness_factor), device=dev)
    if texture is not None and uv is not None:
        texel = _sample_texture(texture, uv, dev, wrap, sampler, uv_grad, texture_filter)
        metalness = metalness * texel[:, 2]
        roughness = roughness * texel[:, 1]
    return metalness, roughness

def _tangent_space_normal(texture, scale, uv, count, dev, wrap, sampler=None, uv_grad=None, texture_filter=None):
    """The normal map's tangent-space normal texel * 2 - 1 with xy times the normal scale, as three.js
    normal_fragment_maps; +Z, which leaves the surface normal unchanged, without a map."""
    if texture is None or uv is None:
        return torch.tensor([0.0, 0.0, 1.0], device=dev).expand(count, 3)
    texel = _sample_texture(texture, uv, dev, wrap, sampler, uv_grad, texture_filter) * 2.0 - 1.0
    return torch.cat([texel[:, :2] * float(scale), texel[:, 2:]], dim=-1)

def _occlusion(texture, strength, uv, count, dev, wrap, sampler=None, uv_grad=None, texture_filter=None):
    """three.js aomap_fragment's ambient occlusion factor (R - 1) x strength + 1; 1 without a map."""
    if texture is None or uv is None:
        return torch.ones(count, device=dev)
    return (_sample_texture(texture, uv, dev, wrap, sampler, uv_grad, texture_filter)[:, 0] - 1.0) * float(strength) + 1.0

def _material_slot_surface(slots, slot_ids, uv, dev, sampler=None, uv_grad=None):
    """Per hit, from each hit face's material slot: linear base colour, unlit flag, emitted radiance (emissive
    factor x emissive strength x emissive texture, as three.js totalEmissiveRadiance), metalness, roughness,
    tangent-space normal and ambient occlusion."""
    count = slot_ids.shape[0]
    albedo = torch.ones((count, 3), device=dev)
    emission = torch.zeros((count, 3), device=dev)
    unlit = torch.zeros(count, dtype=torch.bool, device=dev)
    metalness = torch.ones(count, device=dev)
    roughness = torch.ones(count, device=dev)
    normal = torch.tensor([0.0, 0.0, 1.0], device=dev).repeat(count, 1)
    occlusion = torch.ones(count, device=dev)
    for index, slot in enumerate(slots):
        sel = slot_ids == index
        if not bool(sel.any()):
            continue
        hits = int(sel.sum())
        slot_uv = uv[sel] if uv is not None else None
        sampling = {"sampler": sampler, "uv_grad": [g[sel] for g in uv_grad] if uv_grad is not None else None}
        albedo[sel] = _factor_times_texture(slot["factor"], slot["texture"], slot_uv, hits, dev,
                                            slot.get("wrap", GLTF_REPEAT), **sampling,
                                            texture_filter=slot.get("filter", GLTF_MIPMAPPED))
        emissive_factor = torch.as_tensor(slot.get("emissive_factor", (0.0, 0.0, 0.0)), dtype=torch.float32)
        if bool(emissive_factor.any()):
            emission[sel] = _factor_times_texture(emissive_factor * float(slot.get("emissive_strength", 1.0)),
                                                  slot.get("emissive"), slot_uv, hits, dev,
                                                  slot.get("emissive_wrap", GLTF_REPEAT), **sampling,
                                                  texture_filter=slot.get("emissive_filter", GLTF_MIPMAPPED))
        unlit[sel] = bool(slot["unlit"])
        metalness[sel], roughness[sel] = _metalness_roughness(
            slot.get("metallic_factor", 1.0), slot.get("roughness_factor", 1.0), slot.get("metallic_roughness"),
            slot_uv, hits, dev, slot.get("metallic_roughness_wrap", GLTF_REPEAT), **sampling,
            texture_filter=slot.get("metallic_roughness_filter", GLTF_MIPMAPPED))
        normal[sel] = _tangent_space_normal(slot.get("normal_map"), slot.get("normal_scale", 1.0), slot_uv, hits,
                                            dev, slot.get("normal_wrap", GLTF_REPEAT), **sampling,
                                            texture_filter=slot.get("normal_filter", GLTF_MIPMAPPED))
        occlusion[sel] = _occlusion(slot.get("occlusion"), slot.get("occlusion_strength", 1.0), slot_uv, hits, dev,
                                    slot.get("occlusion_wrap", GLTF_REPEAT), **sampling,
                                    texture_filter=slot.get("occlusion_filter", GLTF_MIPMAPPED))
    return albedo, unlit, emission, metalness, roughness, normal, occlusion

def _derivative_tangent_frame(lv, lf, uv, fh, N):
    """three.js getTangentFrame (normalmap_pars_fragment) per hit face, from the face's edges and UV deltas in
    place of screen derivatives: T and B are the surface gradients of u and v around N, scaled together so the
    longer is unit length; B is negated because GLTFLoader flips normalScale.y for derivative tangents."""
    corners = lv[lf[fh]]
    uv_corners = uv[lf[fh]]
    q0, q1 = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    st0, st1 = uv_corners[:, 1] - uv_corners[:, 0], uv_corners[:, 2] - uv_corners[:, 0]
    orientation = torch.sign((N * torch.cross(q0, q1, dim=-1)).sum(-1, keepdim=True))
    q1perp = torch.cross(q1, N, dim=-1)
    q0perp = torch.cross(N, q0, dim=-1)
    T = (q1perp * st0[:, 0:1] + q0perp * st1[:, 0:1]) * orientation
    B = (q1perp * st0[:, 1:2] + q0perp * st1[:, 1:2]) * orientation
    det = torch.maximum((T * T).sum(-1), (B * B).sum(-1))
    scale = torch.where(det > 0.0, det.clamp_min(1e-30).rsqrt(), torch.zeros_like(det))[:, None]
    return T * scale, -B * scale
