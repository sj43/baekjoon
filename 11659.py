import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    N, M = map(int, read().split())
    arr = list(map(int, read().split()))
    
    sum_arr = [0] * (N+1)
    for i in range(1, N+1):
        sum_arr[i] = sum_arr[i-1] + arr[i-1]
        
    ans = []
    for _ in range(M):
        i, j = map(int, read().split())
        ans.append(sum_arr[j] - sum_arr[i-1])    
    
    write('\n'.join(map(str, ans)))
main()
