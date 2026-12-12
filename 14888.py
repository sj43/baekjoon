# 원래 풀이
# import sys
#
#
# def main():
#     read = sys.stdin.readline
#     write = sys.stdout.write
#
#     N = int(read())
#     A = list(map(int, read().split()))
#     O = list(map(int, read().split()))
#
#     ans = [-10**18, 10**18]
#
#     def backtrack(operators, cur, i, ans):
#
#         if i == N:
#             ans[0] = max(ans[0], cur)
#             ans[1] = min(ans[1], cur)
#             return
#
#         if operators[0]>=1:
#             operators[0]-=1
#             backtrack(operators, cur+A[i], i+1, ans)
#             operators[0]+=1
#         if operators[1]>=1:
#             operators[1]-=1
#             backtrack(operators, cur-A[i], i+1, ans)
#             operators[1]+=1        
#         if operators[2]>=1:
#             operators[2]-=1
#             backtrack(operators, cur*A[i], i+1, ans)
#             operators[2]+=1
#         if operators[3]>=1:
#             operators[3]-=1
#             backtrack(operators, int(cur / A[i]), i+1, ans)
#             operators[3]+=1
#
#     backtrack(O, A[0], 1, ans)
#     write('\n'.join(map(str, ans)))
#
# main()


# 깔끔한 풀이
import sys


def main():
    read = sys.stdin.readline

    n = int(read())
    a = list(map(int, read().split()))
    add, sub, mul, div = map(int, read().split())

    hi, lo = -10**18, 10**18

    def dfs(i, cur, add, sub, mul, div):
        nonlocal hi, lo
        if i == n:
            hi = max(hi, cur)
            lo = min(lo, cur)
            return
        x = a[i]
        if add: dfs(i + 1, cur + x, add - 1, sub, mul, div)
        if sub: dfs(i + 1, cur - x, add, sub - 1, mul, div)
        if mul: dfs(i + 1, cur * x, add, sub, mul - 1, div)
        if div: dfs(i + 1, -(-cur // x) if cur < 0 else cur // x, add, sub, mul, div - 1)

    dfs(1, a[0], add, sub, mul, div)
    print(hi)
    print(lo)


main()
