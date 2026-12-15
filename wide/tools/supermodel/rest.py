"""Rest-pose world matrices of a model's joints (row-vector convention, as NNS: v_world = v_local . L_child . ... . L_root)."""
import numpy as np
import nsbmd as N

def node_local(nd):
    f = nd['flag']; R = np.eye(3); T = np.zeros(3); S = np.ones(3)
    if 't' in nd: T = np.array(nd['t'], float) / 4096
    if 'pivot' in nd:
        A, B = nd['pivot'][0] / 4096, nd['pivot'][1] / 4096
        piv = (f >> 4) & 15; one = -1.0 if f & 0x100 else 1.0; C = -B if f & 0x200 else B; D = -A if f & 0x400 else A
        R = np.zeros((3, 3)); R[piv // 3, piv % 3] = one
        rr = [k for k in range(3) if k != piv // 3]; cc = [k for k in range(3) if k != piv % 3]
        R[rr[0], cc[0]] = A; R[rr[0], cc[1]] = B; R[rr[1], cc[0]] = C; R[rr[1], cc[1]] = D
    elif 'rot' in nd:
        v = [nd['m00']] + list(nd['rot']); R = np.array(v, float).reshape(3, 3) / 4096
    if 's' in nd: S = np.array(nd['s'][0:3], float) / 4096
    L = np.eye(4); L[:3, :3] = np.diag(S) @ R; L[3, :3] = T
    return L

def world(m):
    par = {}
    for i, c, b in m.sbc_cmds:
        if c in (0x06, 0x26, 0x46, 0x66) and b[1] not in par: par[b[1]] = b[2]
    W = {}
    def w(k):
        if k in W: return W[k]
        L = node_local(m.nodes[k]); p = par.get(k, k)
        W[k] = L if p == k else L @ w(p)
        return W[k]
    for k in range(len(m.nodes)): w(k)
    return W, par
