import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    # input
    N = int(read())
    lines = []
    for _ in range(N):
        a, b = map(int, read().split())
        lines.append((a, b))
    
    # sort based on A
    lines.sort(key = lambda x: x[0])
    
    # take only B
    arr = []
    for i in range(N):
        arr.append(lines[i][1])
    
    #LIS - DP
    dp = [1] * N
    for i in range(N-2, -1, -1):
        for j in range(i+1, N):
            if arr[i] < arr[j]:
                dp[i] = max(dp[i], dp[j]+1)
    
    print(N-max(dp))
    
main()
