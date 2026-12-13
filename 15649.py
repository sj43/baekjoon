import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    N, M = map(int, read().split())
    
    ans = []
    def backtrack(cand, cand_set):
        if len(cand) == M:
            ans.append(' '.join(map(str,cand)))    
            return
        for i in range(1,N+1):
            if i not in cand_set:
                cand_set.add(i)
                cand.append(i)
                backtrack(cand, cand_set)
                cand_set.remove(i)
                cand.pop()
                
    backtrack([], set())
    
    write('\n'.join(ans))
main()
