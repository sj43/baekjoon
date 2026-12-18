import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    dp = [0] * 101
    dp[1] = 1
    dp[2] = 1
    dp[3] = 1
    dp[4] = 2
    dp[5] = 2
    
    for i in range(6, 101):
        dp[i] = dp[i-1] + dp[i-5]
    
    T = int(read())
    for _ in range(T):
        print(dp[int(read())])


main()
