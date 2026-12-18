# Recursion Method

# import sys
# from functools import lru_cache

# def main():
#     sys.setrecursionlimit(10**6)

#     read = sys.stdin.readline
#     write = sys.stdout.write
    
#     N, M = map(int, read().split())
#     graph = []
#     for _ in range(M):
#         graph.append(list(map(int, read().split())))
    
#     @lru_cache(None)
#     def solve(i, j):
#         if graph[i][j] == 0:
#             return False
#         if i == M-1 and j == N-1:
#             print("Yes")
#             exit(0)
#         ans = False
#         if i + 1 < M and graph[i+1][j] == 1:
#             ans = ans or solve(i+1, j)
#         if j + 1 < N and graph[i][j+1] == 1:
#             ans = ans or solve(i, j+1)
#         return ans
    
#     solve(0, 0)
#     print("No")
    
# main()



# Iterative Method

import sys


def main():
    read = sys.stdin.readline
    write = sys.stdout.write

    N, M = map(int, read().split())
    grid = [list(map(int, read().split())) for _ in range(M)]

    # reach[j]: 현재 행의 j열 칸에 도착할 수 있는가
    reach = [False] * N
    for i in range(M):
        row = grid[i]
        for j in range(N):
            if row[j] == 0:
                reach[j] = False
            elif i == 0 and j == 0:
                reach[j] = True
            else:
                reach[j] = reach[j] or (j > 0 and reach[j - 1])

    write("Yes\n" if reach[N - 1] else "No\n")


main()