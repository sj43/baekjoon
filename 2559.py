import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    N, K = map(int, read().split())
    arr = list(map(int, read().split()))
    
    S = [0] * (N+1)
    
    for i in range(1, N+1):
        S[i] = S[i-1] + arr[i-1]

    ans = float('-inf')
    i = 0
    j = i+K
    while j < N+1:
        ans = max(ans, S[j]-S[i]) 
        i += 1
        j += 1
        
    print(ans)
main()
