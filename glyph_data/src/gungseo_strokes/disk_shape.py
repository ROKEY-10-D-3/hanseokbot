"""Experimental shape extraction only. Requires opencv-contrib-python."""
import cv2
import numpy as np


def disk_fields(font, c):
    """Return padded ink, distance, thinned axis and extra ridge candidates."""
    bitmap = font.getmask(c,mode='L')
    ink = np.pad(np.array(bitmap,dtype=np.uint8).reshape(bitmap.size[::-1])>127,8).astype(np.uint8)
    dist = cv2.distanceTransform(ink, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)
    axis = cv2.ximgproc.thinning(ink*255)>0

    # Pixel centres, half-pixel boundary correction. Negative Laplacian
    # finds additional ridges where the thinned axis misses broad terminals.
    ridge = (cv2.Laplacian(dist,cv2.CV_32F)<-0.45) & (dist>=4)
    return ink, dist, axis, ridge


def extract_disks(font, c):
    """Return v2 and v3 unordered (x,y,radius) arrays in 1000/em, NOT stroke widths."""
    _, dist, axis, ridge = disk_fields(font, c)
    x0, y0 = font.getbbox(c, anchor='ls')[:2]

    def points(select, offset):
        y,x = np.where(select)
        return np.column_stack((x+x0-8+offset,y+y0-8+offset,dist[y,x].astype(float)-offset))* (1000/font.size)

    return points(axis, 0), points(axis | ridge, .5)
