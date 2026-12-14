import time

import numpy as np
import scipy.sparse.linalg as spla
from skfem import BilinearForm, asm

from app.sim import fem, registry
from app.sim.fem import SimError
from app.sim.solvers import counts, eigen_modes, field, need_material, thermal_solve

MAX_FREQS = 400
MAX_STEPS = 2000


def run_harmonic(ctx):
    need_material(ctx, ("E", "nu", "rho"))
    started = time.time()
    o = ctx.options
    f0, f1 = float(o.get("f_min", 1.0)), float(o.get("f_max", 500.0))
    nf = int(o.get("steps", 100))
    zeta = float(o.get("damping", 0.02))
    nmodes = int(o.get("modes", 20))
    if not (0.0 <= f0 < f1) or not (2 <= nf <= MAX_FREQS) or not (0.0 < zeta < 1.0) or not (1 <= nmodes <= 60):
        raise SimError("Give a frequency range with f_min below f_max, 2 to %d steps, damping between 0 and 1 and 1 to 60 modes." % MAX_FREQS)
    ctx.progress(0.05, "Assembling")
    basis = fem.vector_basis(ctx.model)
    size = fem.check_size(basis.N, ctx.limits, "frequency response")
    K, _lam, _mu = fem.stiffness(ctx, basis)
    M = fem.mass_matrix(ctx, basis)
    f = fem.force_vector(ctx, basis)
    if not np.any(f):
        raise SimError("A frequency response needs a load to drive the part.")
    fixed, _values = fem.fixed_dofs(ctx, basis)
    if len(fixed) < 6:
        raise SimError("The part is not held: add a fixture.")
    free = fem.free_of(basis.N, fixed)
    if len(free) <= nmodes + 2:
        raise SimError("The mesh is too coarse for %d modes." % nmodes)
    ctx.progress(0.25, "Finding modes")
    vals, vecs = eigen_modes(K[free][:, free].tocsc(), M[free][:, free].tocsc(), nmodes, 0.0)
    w = np.sqrt(np.maximum(vals, 0.0))
    modal_f = vecs.T @ f[free]
    freqs = np.linspace(f0, f1, nf)
    om = 2 * np.pi * freqs
    amp = modal_f[None, :] / (w[None, :] ** 2 - om[:, None] ** 2 + 2j * zeta * w[None, :] * om[:, None])
    nv = ctx.model.nodes_mm.shape[0]
    ctx.progress(0.6, "Sweeping frequencies")
    resp = np.zeros(nf)
    for i in range(nf):
        x = vecs @ amp[i]
        resp[i] = float(np.max(np.abs(x)))
    peak = int(np.argmax(resp))
    xp = np.zeros(basis.N, complex)
    xp[free] = vecs @ amp[peak]
    disp = np.abs(fem.nodal_vector(basis, xp.real, nv) + 1j * fem.nodal_vector(basis, xp.imag, nv))
    mag = np.linalg.norm(disp, axis=1)
    hot = int(np.argmax(mag))
    curve = []
    for i in range(nf):
        x = np.zeros(basis.N, complex)
        x[free] = vecs @ amp[i]
        d = fem.nodal_vector(basis, x.real, nv)[hot] + 1j * fem.nodal_vector(basis, x.imag, nv)[hot]
        curve.append([float(freqs[i]), float(np.linalg.norm(np.abs(d)))])
    static = np.zeros(basis.N)
    static[free] = vecs @ (modal_f / np.maximum(w ** 2, 1e-30))
    fields = {"disp": disp, "disp_mag": mag}
    meta = [field("disp", "m", "node", 3, label="Displacement amplitude at the peak"), field("disp_mag", "m", "node", 1, label="Amplitude at the peak")]
    summary = {"natural_frequencies_hz": [float(x) for x in w / (2 * np.pi)], "peak_frequency_hz": float(freqs[peak]), "peak_amplitude_m": float(mag.max()),
               "dynamic_amplification": float(mag.max() / max(float(np.max(np.abs(static))), 1e-300)), "response_curve": curve, "damping": zeta,
               "solver": {"method": "modal superposition", "modes": nmodes}, "size": size, "counts": counts(ctx, basis), "seconds": round(time.time() - started, 3)}
    return registry.Outcome(fields, summary, {"fields": meta, "basis": "vector_p2"})


def run_transient_thermal(ctx):
    need_material(ctx, ("k", "rho", "cp"))
    started = time.time()
    o = ctx.options
    total = float(o.get("duration", 600.0))
    steps = int(o.get("steps", 60))
    t0 = float(o.get("t_initial", 293.15))
    if not (total > 0 and 1 <= steps <= MAX_STEPS):
        raise SimError("Give a positive duration and 1 to %d time steps." % MAX_STEPS)
    ctx.progress(0.05, "Assembling")
    basis = fem.scalar_basis(ctx.model)
    size = fem.check_size(basis.N, ctx.limits, "transient thermal")
    _T, K, f, _flows = thermal_solve(ctx, basis)
    rc = float(ctx.material["rho"]) * float(ctx.material["cp"])
    C = asm(BilinearForm(lambda u, v, w: rc * u.value * v.value), basis)
    fixed_ids, fixed_vals = [], []
    for fx in ctx.fixtures:
        if fx.get("type") == "temperature":
            ids = basis.get_dofs(fem.facets_of(ctx.model, "fix:" + fx["id"])).all()
            fixed_ids.append(ids)
            fixed_vals.append(np.full(len(ids), float(fx.get("value", 293.15))))
    D = np.concatenate(fixed_ids) if fixed_ids else np.zeros(0, np.int64)
    free = fem.free_of(basis.N, D)
    dt = total / steps
    A = (C / dt + K).tocsr()
    lu = spla.splu(A[free][:, free].tocsc())
    T = np.full(basis.N, t0)
    if len(D):
        T[D] = np.concatenate(fixed_vals)
    nv = ctx.model.nodes_mm.shape[0]
    nodal = basis.nodal_dofs[0, :nv]
    history = [[0.0, float(T[nodal].min()), float(T[nodal].max()), float(T[nodal].mean())]]
    Cc = C.tocsr()
    for i in range(steps):
        ctx.check()
        rhs = Cc @ T / dt + f
        rhs_f = rhs[free] - (A[free][:, D] @ T[D] if len(D) else 0.0)
        T[free] = lu.solve(rhs_f)
        history.append([round(dt * (i + 1), 6), float(T[nodal].min()), float(T[nodal].max()), float(T[nodal].mean())])
        if i % max(1, steps // 10) == 0:
            ctx.progress(0.1 + 0.85 * (i + 1) / steps, "Step %d of %d" % (i + 1, steps))
    fields = {"T": T, "temperature": T[nodal]}
    meta = [field("temperature", "K", "node", 1, label="Temperature at the end")]
    summary = {"duration_s": total, "time_step_s": dt, "history": history, "final_min_k": history[-1][1], "final_max_k": history[-1][2], "final_mean_k": history[-1][3],
               "solver": {"method": "backward Euler"}, "size": size, "counts": counts(ctx, basis), "seconds": round(time.time() - started, 3)}
    return registry.Outcome(fields, summary, {"fields": meta, "basis": "scalar_p2"})


registry.register("harmonic", "Frequency response", run_harmonic, needs=("material", "loads", "fixtures"),
                  options={"f_min": {"default": 1.0, "unit": "Hz"}, "f_max": {"default": 500.0, "unit": "Hz"}, "steps": {"default": 100, "min": 2, "max": MAX_FREQS},
                           "damping": {"default": 0.02}, "modes": {"default": 20, "min": 1, "max": 60}}, order=25)
registry.register("transient_thermal", "Transient thermal", run_transient_thermal, needs=("material",),
                  options={"duration": {"default": 600.0, "unit": "s"}, "steps": {"default": 60, "min": 1, "max": MAX_STEPS}, "t_initial": {"default": 293.15, "unit": "K"}}, order=31)
