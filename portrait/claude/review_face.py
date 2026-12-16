"""사진 전체와 참고 그림, 실제 SVG를 등비로 비교한다."""
import argparse
from pathlib import Path

import cv2
import numpy as np

import face_lines as lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('photo', 'target', 'validation', 'output'):
        parser.add_argument(key, type=Path)
    lines.arguments(parser)
    args = parser.parse_args()
    target = cv2.imread(str(args.target))
    if target is None:
        parser.error('참고 그림을 읽을 수 없습니다')
    target = lines.panel(target, target.shape)
    for name, path in [('main',args.photo), ('check',args.validation)]:
        out = args.output/name
        board = lines.convert(path,out,args.width_mm,args.pen_mm,args.detail)
        if name == 'main':
            a,b = np.hsplit(board,2)
            board = np.hstack([a,target,b])
        cv2.imwrite(str(out/'full_board.png'),board)


if __name__ == '__main__':
    main()
