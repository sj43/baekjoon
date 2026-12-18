import sys
import collections

def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    N,M = map(int, read().split())
    arr = list(map(int, read().split()))
    S = [0] * (N+1)
    for i in range(1, N+1):
        S[i] = S[i-1] + arr[i-1]
    
    SR = collections.defaultdict(int)
    for i in range(N+1):
        SR[S[i]%M] += 1
    
    ans = 0
    for i in range(M):
        c = SR[i]
        ans += (c * (c-1) // 2)
    print(ans)
main()
