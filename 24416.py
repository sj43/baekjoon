import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write
    
    N = int(read())
    ans1, ans2 = 0, 0
    
    def fib(n):
        nonlocal ans1
        if (n == 1 or n == 2):
            ans1 += 1
            return 1  # 코드1
        else:
            return (fib(n - 1) + fib(n - 2))

    def fibonacci(n):
        nonlocal ans2
        f = [0]*(N+1)
        f[1] = 1
        f[2] = 1
        for i in range(3, n+1):
            ans2 += 1
            f[i] = f[i - 1] + f[i - 2]  # 코드2
        return f[n]
    
    fib(N)
    fibonacci(N)
    print(ans1, ans2)
    
main()
