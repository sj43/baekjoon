import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    N = int(read())
    S = []
    for i in range(N):
        S.append(list(map(int, read().split())))
    
    team = [False] * N
    team[0] = True
    ans = float('inf')
    
    def score(A):
        return sum(S[i][j] for i in A for j in A)
    
    def backtrack(cur, cnt):
        nonlocal ans
        if cnt == N//2:
            a = [x for x in range(N) if team[x]]
            b = [x for x in range(N) if not team[x]]
            ans = min(ans, abs(score(a)-score(b)))
            return
        for i in range(cur, N):
            team[i] = True
            backtrack(i+1, cnt+1)
            team[i] = False
    
    backtrack(1, 1)
    print(ans)


main()
