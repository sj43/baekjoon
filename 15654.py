import sys
from itertools import permutations

def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    N, M = map(int, read().split())
    ans = []
    for line in permutations(sorted(list(map(int, read().split()))), M):
        ans.append(' '.join(map(str, line)))
    write('\n'.join(ans))
main()
