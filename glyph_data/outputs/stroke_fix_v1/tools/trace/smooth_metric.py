import numpy as np
def jitter(p):
    p = np.array(p)[:, :2]
    if len(p) < 3: return 0.0
    return float(np.hypot(*(p[1:-1] - (p[:-2] + p[2:]) / 2).T).max())
