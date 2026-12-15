import sys, struct, numpy as np, nsbmd as N
from vtx import verts
from ankles import sim
from PIL import Image, ImageDraw
def model_from_blob(path):
    b = open(path, 'rb').read(); n = struct.unpack_from('<I', b, 12)[0]; return b[16:16 + n]
def world_pts(d, mo=0):
    m = N.parse_model(bytearray(d), mo, 'x')
    # rest world translation per node: walk parents from SBC node descriptions
    par = {}
    for i, c, bb in m.sbc_cmds:
        if c in (0x06, 0x26, 0x46, 0x66): par[bb[1]] = bb[2]
    def wpos(k):
        p = np.array(m.nodes[k].get('t', [0, 0, 0]), float) / 4096
        return p + (wpos(par[k]) if k in par and par[k] != k else 0)
    out = []
    for shp, mat, s2n, cur in sim(m.sbc_cmds):
        for i, sl, x, y, z in verts(m.shps[shp]['dl']):
            node = cur if sl is None else s2n.get(sl)
            if node is None: continue
            out.append((np.array([x, y, z]) / 4096 + wpos(node), m.mats[mat]['name']))
    return out
def draw(pts, img, ox, col):
    d = ImageDraw.Draw(img)
    for p, mn in pts:
        X = ox + p[2] * 40; Y = 380 - p[1] * 40
        d.point((X, Y), fill=(255, 0, 0) if 'foot' in mn else col)
if __name__ == '__main__':
  img = Image.new('RGB', (900, 420), 'white')
  stage = N.File(open(sys.argv[1], 'rb').read())
  draw(world_pts(stage.d, stage.models[0].ofs), img, 150, (0, 0, 0))
  draw(world_pts(model_from_blob(sys.argv[2])), img, 450, (0, 0, 160))
  ex = N.File(open(sys.argv[3], 'rb').read())
  draw(world_pts(ex.d, ex.models[0].ofs), img, 750, (0, 120, 0))
  img.save(sys.argv[4])
