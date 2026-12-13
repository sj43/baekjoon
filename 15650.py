import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    N, M = map(int, read().split())
    
    ans = []
    def backtrack(cand, cand_set, i):
        if len(cand) == M:
            ans.append(' '.join(map(str,cand)))    
            return
        for j in range(i,N+1):
            if j not in cand_set:
                cand_set.add(j)
                cand.append(j)
                backtrack(cand, cand_set, j)
                cand_set.remove(j)
                cand.pop()
                
    backtrack([], set(), 1)
    
    write('\n'.join(ans))
main()
