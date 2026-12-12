import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    N, M = map(int, read().split())
    
    ans = []
    def backtrack(cand):
        if len(cand) == M:
            ans.append(' '.join(map(str,cand)))    
            return
        for j in range(1,N+1):
            cand.append(j)
            backtrack(cand)
            cand.pop()
                
    backtrack([])
    
    write('\n'.join(ans))
main()
