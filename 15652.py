import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    N, M = map(int, read().split())
    
    ans = []
    def backtrack(cand, i):
        if len(cand) == M:
            ans.append(' '.join(map(str,cand)))    
            return
        for j in range(i,N+1):
            cand.append(j)
            backtrack(cand, j)
            cand.pop()
                
    backtrack([], 1)
    
    write('\n'.join(ans))
main()
