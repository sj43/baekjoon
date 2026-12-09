from collections import deque
import sys

def main():
    read = sys.stdin.readline
    write = sys.stdout.write

    def D(n): return 2 * n % 10000
    def S(n): return (n - 1) % 10000
    def L(n): return n % 1000 * 10 + n // 1000
    def R(n): return n % 10 * 1000 + n // 10    
    def bfs(start, end):
        prev[start] = -2
        cmd[start] = ""
        q = deque([start])
        while q:
            cur = q.popleft()
            if cur == end:
                return
            for nxt, letter in ([(D(cur), "D"), (S(cur), "S"), (L(cur), "L"), (R(cur), "R")]):
                if prev[nxt]==-1:
                    prev[nxt] = cur
                    cmd[nxt] = letter
                    q.append(nxt)
    
    T = int(read())
    for _ in range(T):
        A, B = list(map(int, read().split()))
        prev = [-1]*10000
        cmd = [-1]*10000
        bfs(A, B)
        ans = []
        while A!=B:
            ans.append(cmd[B])
            B = prev[B]
        write(''.join(reversed(ans))+'\n')
        
main()
