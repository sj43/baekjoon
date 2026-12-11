import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write

    ans = []
    for _ in range(int(read())):
        N, M = map(int, read().split())
        valid = [(m, m.bit_count()) for m in range(1 << M) if not m & (m << 1)]

        dp = {0: 0}
        for _ in range(N):
            avail = int(read().strip().replace('.', '1').replace('x', '0'), 2)
            new = {}
            for cur, cnt in valid:
                if cur & ~avail:
                    continue
                blocked = cur << 1 | cur >> 1
                new[cur] = cnt + max(v for p, v in dp.items() if not p & blocked)
            dp = new
        ans.append(max(dp.values()))

    write('\n'.join(map(str, ans)) + '\n')


main()
