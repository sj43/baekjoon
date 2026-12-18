import sys


def main():
    data = sys.stdin.buffer.read().split()
    it = iter(data)
    write = sys.stdout.write

    N, M = int(next(it)), int(next(it))
    g = [[int(next(it)) for _ in range(N)] for _ in range(N)]   # g[r][c], 0-indexed

    # S[i][j] = (1, 1)부터 (i, j)까지 직사각형의 합 (1-indexed, 0행/0열은 0)
    S = [[0] * (N + 1) for _ in range(N + 1)]
    for i in range(1, N + 1):
        for j in range(1, N + 1):
            S[i][j] = S[i-1][j] + S[i][j-1] + g[i-1][j-1] - S[i-1][j-1]

    def solve(x1, y1, x2, y2):
        return S[x2][y2] - S[x2][y1-1] - S[x1-1][y2] + S[x1-1][y1-1]

    out = []
    for _ in range(M):
        x1, y1, x2, y2 = int(next(it)), int(next(it)), int(next(it)), int(next(it))
        out.append(str(solve(x1, y1, x2, y2)))
    write('\n'.join(out) + '\n')


main()
