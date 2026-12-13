import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    N = int(read())
    g = [[] for _ in range(N + 1)]
    for _ in range(N-1):
        a, b = map(int, read().split())
        g[a].append(b)
        g[b].append(a)
    
    parent = [0] * (N+1)
    parent[1] = 1
    
    level = [1]
    while level:
        next_level = []
        for cur in level:
            for nxt in g[cur]:
                if not parent[nxt]:
                    parent[nxt] = cur
                    next_level.append(nxt)
        level = next_level
    
    write('\n'.join(map(str, parent[2:])))
                
            


main()
